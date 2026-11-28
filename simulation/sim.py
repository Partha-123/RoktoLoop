"""Experiment 1 — QDPA alerting-policy simulation (RQ1–RQ3).

Runs a synthetic 30-day month of blood requests over a synthetic donor
population and compares four alerting policies:

  P0 broadcast  — alert every eligible compatible donor within 5 km at once
  P1 rings      — alert 0–2 km, then 2–5 km at +15 min, then 5–10 km at +30 min
  P2 qdpa       — QDPA with no per-donor fatigue budget
  P3 qdpa+fat   — QDPA with the fatigue budget (proposed)

All policies stop at units+1 confirmations and withdraw outstanding alerts.
QDPA policies call the SAME `roktoloop_core.qdpa.decide` used by the backend.

EVERYTHING HERE IS SIMULATED. Donor behaviour parameters are assumptions,
swept over ranges. Report results as "simulation results under stated
assumptions", never as real-world performance.

Usage:  python simulation/sim.py --seeds 5 --out simulation/results.csv
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import sys
import time as _time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from roktoloop_core.blood import compatible_donor_groups  # noqa: E402
from roktoloop_core.fatigue import DonorAlertHistory, DonorAlertPrefs, FatigueConfig, can_alert, quiet_hours_end  # noqa: E402
from roktoloop_core.geo import TravelModel  # noqa: E402
from roktoloop_core.ordering import rank_candidates  # noqa: E402
from roktoloop_core.policy_types import Candidate, RequestSnapshot, Urgency  # noqa: E402
from roktoloop_core.qdpa import Action, QDPAConfig, decide  # noqa: E402

# ASSUMPTION: approximate ABO/Rh shares for Bangladesh; replace with a cited
# distribution before the final report.
GROUP_SHARES = {"B+": 0.32, "O+": 0.30, "A+": 0.23, "AB+": 0.09, "B-": 0.02, "O-": 0.02, "A-": 0.015, "AB-": 0.005}
START = datetime(2026, 1, 1, 0, 0)
NO_QUIET_WAIT = False  # --no-quiet-wait: ablation of the quiet-hours wait (escalate instead)
NO_FATIGUE = FatigueConfig(max_alerts_24h=10_000, max_alerts_30d=10_000, min_gap_minutes=0)
STALE_AFTER = timedelta(minutes=60)  # unanswered alert stops counting as "pending"


@dataclass(frozen=True)
class Area:
    name: str
    donors: int
    radius_km: float          # donors placed uniformly in this disk
    requests_per_day: float
    hospitals: tuple[tuple[float, float], ...]  # (x_km, y_km) offsets from centre


AREAS = {
    "dhaka": Area("dhaka", 3000, 12.0, 15.0, ((0, 0), (2.5, 1.0), (-3.0, 2.0), (1.0, -4.0))),
    "town": Area("town", 700, 12.0, 2.0, ((0, 0),)),
}


@dataclass
class Behaviour:
    p_confirm: float            # base P(confirm | viewed, at 0 km, no fatigue)
    fatigue_strength: float     # confirm multiplier exp(-s * alerts_last_30d)
    p_view_day: float = 0.7
    p_view_night: float = 0.35
    view_delay_mean_min: float = 20.0
    distance_scale_km: float = 10.0


@dataclass
class Donor:
    id: str
    group: str
    x: float
    y: float
    last_donation: datetime | None
    prefs: DonorAlertPrefs
    history: DonorAlertHistory = field(default_factory=DonorAlertHistory)
    alerts_total: int = 0


@dataclass
class ReqResult:
    filled: bool
    t_first: float | None
    t_fill: float | None
    alerts: int
    confirms: int
    units: int
    waves: int
    escalated: bool


def build_world(area: Area, rng: random.Random) -> list[Donor]:
    groups, weights = zip(*GROUP_SHARES.items())
    donors = []
    for i in range(area.donors):
        r = area.radius_km * math.sqrt(rng.random())
        a = rng.random() * 2 * math.pi
        last = START - timedelta(days=rng.randint(0, 400)) if rng.random() < 0.6 else None
        prefs = DonorAlertPrefs(alerts_enabled=rng.random() < 0.9, allow_critical_at_night=rng.random() < 0.3)
        donors.append(Donor(f"d{i}", rng.choices(groups, weights)[0], r * math.cos(a), r * math.sin(a), last, prefs))
    return donors


def build_requests(area: Area, rng: random.Random, days: int = 30):
    reqs = []
    t = START
    end = START + timedelta(days=days)
    groups, weights = zip(*GROUP_SHARES.items())
    while True:
        t += timedelta(minutes=rng.expovariate(area.requests_per_day / 1440))
        if t >= end:
            break
        units = rng.choices([1, 2, 3], [0.6, 0.3, 0.1])[0]
        urg = rng.choices([Urgency.NORMAL, Urgency.URGENT, Urgency.CRITICAL], [0.4, 0.45, 0.15])[0]
        hours = {Urgency.CRITICAL: rng.uniform(2, 6), Urgency.URGENT: rng.uniform(4, 14), Urgency.NORMAL: rng.uniform(10, 24)}[urg]
        hosp = rng.choice(area.hospitals)
        reqs.append((t, rng.choices(groups, weights)[0], units, urg, t + timedelta(hours=hours), hosp))
    return reqs


def eligible(d: Donor, now: datetime) -> bool:
    return d.last_donation is None or now - d.last_donation >= timedelta(days=120)


class Simulator:
    def __init__(self, area: Area, policy: str, beh: Behaviour, seed: int):
        self.area, self.policy, self.beh = area, policy, beh
        self.rng = random.Random(seed)
        self.donors = build_world(area, self.rng)
        self.requests = build_requests(area, self.rng)
        self.travel = TravelModel()
        self.fatigue = FatigueConfig() if policy == "qdpa+fat" else NO_FATIGUE
        self.qcfg = QDPAConfig()

    # -- donor response model ------------------------------------------------
    def respond(self, d: Donor, sent: datetime, km: float, deadline: datetime):
        """Return (view_time|None, confirms: bool, answer_time|None)."""
        b = self.beh
        night = sent.hour >= 22 or sent.hour < 7
        if self.rng.random() > (b.p_view_night if night else b.p_view_day):
            return None, False, None
        view = sent + timedelta(minutes=self.rng.expovariate(1 / b.view_delay_mean_min))
        recent = d.history.count_since(sent - timedelta(days=30))
        p = b.p_confirm * math.exp(-km / b.distance_scale_km) * math.exp(-b.fatigue_strength * recent)
        eta = self.travel.eta_minutes(km, view)
        ok = self.rng.random() < p and view + timedelta(minutes=eta) <= deadline
        return view, ok, view + timedelta(minutes=self.rng.uniform(1, 5))

    def _pool(self, group: str, hosp, cap_km: float):
        key = (group, hosp, cap_km)
        cache = self.__dict__.setdefault("_pool_cache", {})
        if key not in cache:
            ok_groups = set(compatible_donor_groups(group))
            pool = []
            for d in self.donors:
                if d.group in ok_groups:
                    km = math.hypot(d.x - hosp[0], d.y - hosp[1])
                    if km <= cap_km:
                        pool.append((d, km))
            pool.sort(key=lambda x: x[1])
            cache[key] = pool
        return cache[key]

    def candidates(self, group: str, hosp, now: datetime, urg: Urgency, cap_km: float, use_fatigue: bool, limit: int | None = None):
        out = []
        for d, km in self._pool(group, hosp, cap_km):
            if not eligible(d, now):
                continue
            allowed, _ = can_alert(now=now, urgency=urg, prefs=d.prefs, history=d.history,
                                   cfg=self.fatigue if use_fatigue else NO_FATIGUE)
            if not allowed:
                continue
            out.append(Candidate(d.id, d.group, km, self.travel.eta_minutes(km, now),
                                 last_alerted_at=d.history.last(), past_alerts=d.alerts_total))
            if limit and len(out) >= limit:
                break  # pool is distance-sorted; QDPA never needs more than this per step
        return out

    # -- one request -----------------------------------------------------------
    def run_request(self, created, group, units, urg, deadline, hosp) -> ReqResult:
        by_id = {d.id: d for d in self.donors}
        sent: dict[str, datetime] = {}
        outcome: dict[str, tuple] = {}  # id -> (view, confirms, answer_time)
        target = units  # multi-donor model: stop at required units, no over-commit
        waves = 0
        escalated = False

        def send(ids_km, t):
            for did, km in ids_km:
                d = by_id[did]
                sent[did] = t
                d.history.alert_times.append(t)
                d.alerts_total += 1
                outcome[did] = self.respond(d, t, km, deadline)

        def confirms_by(t):
            return sorted(a for (v, ok, a) in outcome.values() if ok and a is not None and a <= t)

        def stop_time():
            c = confirms_by(deadline)
            return c[target - 1] if len(c) >= target else deadline

        if self.policy in ("broadcast", "rings"):
            rings = [(0, 5.0, 0)] if self.policy == "broadcast" else [(0, 2.0, 0), (2.0, 5.0, 15), (5.0, 10.0, 30)]
            morning = None
            for lo, hi, delay in rings:
                t = created + timedelta(minutes=delay)
                # Fair comparison: a baseline stage that falls in quiet hours also waits for the
                # morning (same rule QDPA gets), shifted by the same delay after 07:00.
                if not NO_QUIET_WAIT:
                    if morning is None:
                        morning = quiet_hours_end(created, NO_FATIGUE)
                    if morning is not None:
                        t = morning + timedelta(minutes=delay)
                if t >= stop_time() or t >= deadline:
                    break
                cs = [c for c in self.candidates(group, hosp, t, urg, hi, False) if c.distance_km > lo and c.donor_id not in sent]
                send([(c.donor_id, c.distance_km) for c in cs], t)
                waves += 1
        else:
            snap = RequestSnapshot("r", units, urg, deadline, created)
            t = created
            for _ in range(60):
                done = confirms_by(t)
                snap.confirmed_units = len(done)
                snap.positive_responses = len(done)
                snap.viewed = sum(1 for (v, ok, a) in outcome.values() if v is not None and v <= t)
                snap.pending = sum(1 for did, st in sent.items()
                                   if (outcome[did][2] is None or outcome[did][2] > t) and t - st < STALE_AFTER)
                snap.alerted_donor_ids = set(sent)
                cap = self.qcfg.for_urgency(urg).radius_cap_km
                ranked = rank_candidates(self.candidates(group, hosp, t, urg, cap, True, limit=300), requested_group=group, now=t)
                # Same as the app: if donors are only held back by quiet hours, QDPA waits until morning.
                held = None if NO_QUIET_WAIT else quiet_hours_end(t, self.fatigue)
                dec = decide(snap, ranked, t, self.qcfg, held_until=held)
                if dec.action is Action.SEND_WAVE:
                    send([(r.candidate.donor_id, r.candidate.distance_km) for r in dec.donors], t)
                    snap.waves_sent += 1
                    snap.last_wave_at = t
                    snap.current_radius_km = dec.radius_km
                    snap.alerts_sent = len(sent)
                    waves += 1
                elif dec.action is Action.STOP:
                    break
                elif dec.action is Action.ESCALATE:
                    escalated = True
                    break
                # next evaluation: earliest of policy's check time or next answer
                future = [a for (v, ok, a) in outcome.values() if a is not None and a > t]
                nxt = min([x for x in (dec.next_check_at, min(future) if future else None) if x is not None], default=None)
                if nxt is None or nxt >= deadline:
                    break
                t = max(nxt, t + timedelta(minutes=1))

        end = stop_time()
        c = confirms_by(end)
        filled = len(c) >= units
        # donors who confirmed and were used donate -> ineligible for 120 days
        for did, (v, ok, a) in outcome.items():
            if ok and a is not None and a <= end and a in c[:units]:
                by_id[did].last_donation = a
        mins = lambda x: (x - created).total_seconds() / 60  # noqa: E731
        return ReqResult(filled, mins(c[0]) if c else None, mins(c[units - 1]) if filled else None,
                         len(sent), len(c), units, waves, escalated)

    def run(self):
        res = [self.run_request(*r) for r in self.requests]
        loads = sorted(d.alerts_total for d in self.donors if d.prefs.alerts_enabled)
        return res, loads


def gini(xs):
    xs = sorted(xs)
    n, s = len(xs), sum(xs)
    if n == 0 or s == 0:
        return 0.0
    return (2 * sum((i + 1) * x for i, x in enumerate(xs)) / (n * s)) - (n + 1) / n


def summarize(res, loads):
    filled = [r for r in res if r.filled]
    nz = [x for x in loads if x > 0]
    return {
        "requests": len(res),
        "fill_rate": round(len(filled) / len(res), 3),
        "median_min_first": round(sorted(r.t_first for r in res if r.t_first is not None)[len([r for r in res if r.t_first is not None]) // 2], 1) if any(r.t_first is not None for r in res) else None,
        "mean_min_to_fill": round(mean(r.t_fill for r in filled), 1) if filled else None,
        "alerts_per_request": round(mean(r.alerts for r in res), 1),
        "alerts_per_filled": round(sum(r.alerts for r in res) / max(1, len(filled)), 1),
        "redundant_confirms": round(mean(max(0, r.confirms - r.units) for r in res), 2),
        "mean_waves": round(mean(r.waves for r in res), 2),
        "escalated_share": round(mean(r.escalated for r in res), 3),
        "donor_alerts_mean": round(mean(loads), 2),
        "donor_alerts_p95": loads[int(0.95 * (len(loads) - 1))],
        "donor_alerts_max": loads[-1],
        "gini_alert_load": round(gini(loads), 3),
        "share_donors_alerted": round(len(nz) / len(loads), 3),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--areas", default="dhaka,town")
    ap.add_argument("--p", default="0.05,0.15")
    ap.add_argument("--fatigue", default="0.0,0.03")
    ap.add_argument("--out", default=str(Path(__file__).with_name("results.csv")))
    ap.add_argument("--no-quiet-wait", action="store_true", help="ablation: escalate instead of waiting out quiet hours")
    a = ap.parse_args(argv)
    global NO_QUIET_WAIT
    NO_QUIET_WAIT = a.no_quiet_wait
    policies = ["broadcast", "rings", "qdpa", "qdpa+fat"]
    rows = []
    t0 = _time.time()
    for area in a.areas.split(","):
        for p in map(float, a.p.split(",")):
            for fs in map(float, a.fatigue.split(",")):
                for pol in policies:
                    sums = []
                    for seed in range(a.seeds):
                        sim = Simulator(AREAS[area], pol, Behaviour(p, fs), seed)
                        sums.append(summarize(*sim.run()))
                    row = {"area": area, "p_confirm": p, "fatigue_strength": fs, "policy": pol, "seeds": a.seeds}
                    for k in sums[0]:
                        vals = [s[k] for s in sums if s[k] is not None]
                        row[k] = round(mean(vals), 3) if vals else None
                    rows.append(row)
                    print(f"{area:6} p={p:.2f} fat={fs:.2f} {pol:10} fill={row['fill_rate']:.2f} "
                          f"alerts/filled={row['alerts_per_filled']:>6} first={row['median_min_first']} "
                          f"p95load={row['donor_alerts_p95']} max={row['donor_alerts_max']}", flush=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {a.out} in {_time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
