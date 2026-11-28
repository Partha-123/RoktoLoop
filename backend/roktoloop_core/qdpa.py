"""QDPA — Quota- and Deadline-Aware Phased Donor Alerting.

A *pure* policy: given a snapshot of a request and the ranked candidates around
its hospital, decide what to do next. No database, no clock, no I/O, so the
live worker and the offline simulator run exactly the same code.

Decision logic (see docs/QDPA.md), all in blood UNITS (bags):
  open  = required - confirmed_units - pending_units         # bags nobody holds yet
  p_hat = (positive_responses + prior * w) / (viewed + w)    # smoothed commit rate
  N     = min(max_wave, ceil(open * (1 + margin) / (p_hat * units_per_donor)) - pending_alerts)
Pending contributions reserve bags (so waves shrink) but never count as fulfilled.
  T     = clamp((time_to_deadline - median_eta) / waves_left, T_min, T_max)
Radius starts at the urgency's initial radius and grows by radius_step up to the
urgency's cap when the current ring has too few unalerted candidates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from statistics import median

from .policy_types import RankedCandidate, RequestSnapshot, RequestStatus, TERMINAL_STATUSES, Urgency


class Action(str, Enum):
    SEND_WAVE = "send_wave"
    WAIT = "wait"
    STOP = "stop"
    ESCALATE = "escalate"


@dataclass(frozen=True)
class UrgencyPolicy:
    initial_radius_km: float
    radius_step_km: float
    radius_cap_km: float
    prior_confirm_rate: float      # assumption; sweep it in the simulator
    min_interval_min: float
    max_interval_min: float


@dataclass(frozen=True)
class QDPAConfig:
    by_urgency: dict[Urgency, UrgencyPolicy] = field(default_factory=lambda: {
        Urgency.NORMAL:   UrgencyPolicy(5.0, 3.0, 10.0, 0.10, 30.0, 120.0),
        Urgency.URGENT:   UrgencyPolicy(5.0, 3.0, 15.0, 0.10, 15.0, 60.0),
        Urgency.CRITICAL: UrgencyPolicy(5.0, 5.0, 20.0, 0.10, 8.0, 30.0),
    })
    margin: float = 0.5            # over-ask factor on units still needed
    expected_units_per_donor: float = 1.0  # conservative: a committing donor brings 1 bag
    max_wave_size: int = 25
    min_wave_size: int = 1
    max_waves: int = 8
    prior_weight: float = 10.0     # how strongly p_hat sticks to the prior
    min_confirm_rate: float = 0.02 # never assume below this (avoids huge waves)

    def for_urgency(self, u: Urgency) -> UrgencyPolicy:
        return self.by_urgency[u]


@dataclass(frozen=True)
class Decision:
    action: Action
    donors: tuple[RankedCandidate, ...] = ()
    radius_km: float | None = None
    next_check_at: datetime | None = None
    estimated_confirm_rate: float | None = None
    target_wave_size: int = 0
    reason: str = ""


def open_units(snap: RequestSnapshot) -> int:
    return max(0, snap.units_needed - snap.confirmed_units - snap.pending_units)


def estimate_confirm_rate(snap: RequestSnapshot, cfg: QDPAConfig) -> float:
    prior = cfg.for_urgency(snap.urgency).prior_confirm_rate
    p = (snap.positive_responses + prior * cfg.prior_weight) / (snap.viewed + cfg.prior_weight)
    return max(cfg.min_confirm_rate, min(1.0, p))


def wave_size(snap: RequestSnapshot, cfg: QDPAConfig, p_hat: float) -> int:
    k_r = open_units(snap)
    if k_r <= 0:
        return 0
    wanted = math.ceil(k_r * (1 + cfg.margin) / (p_hat * cfg.expected_units_per_donor)) - snap.pending
    return max(0, min(cfg.max_wave_size, wanted))


def pacing_interval(snap: RequestSnapshot, cfg: QDPAConfig, now: datetime, median_eta_min: float) -> timedelta:
    up = cfg.for_urgency(snap.urgency)
    minutes_left = (snap.deadline - now).total_seconds() / 60 - median_eta_min
    waves_left = max(1, cfg.max_waves - snap.waves_sent)
    t = minutes_left / waves_left
    return timedelta(minutes=max(up.min_interval_min, min(up.max_interval_min, t)))


def decide(
    snap: RequestSnapshot,
    ranked: list[RankedCandidate],
    now: datetime,
    cfg: QDPAConfig = QDPAConfig(),
    held_until: datetime | None = None,
    scarce: bool = False,
) -> Decision:
    """`ranked` = all fatigue-checked candidates within the urgency's radius cap,
    already ordered (best first). Already-alerted donors are skipped here.

    `held_until`: when some compatible donors were held back only for a temporary
    reason (quiet hours), the time they become alertable again. If nobody else
    can be alerted, QDPA waits until then instead of escalating, provided that
    is before the deadline.

    `scarce`: fewer eligible donors around than bags still needed (or a rare
    group). The radius then jumps straight to the cap instead of growing step
    by step, so the few suitable donors further away are reached sooner."""
    # 1. Terminal / deadline / quota checks
    if snap.status in TERMINAL_STATUSES:
        return Decision(Action.STOP, reason="REQUEST_CLOSED")
    if now >= snap.deadline:
        return Decision(Action.STOP, reason="DEADLINE_PASSED")
    if snap.confirmed_units >= snap.units_needed:
        return Decision(Action.STOP, reason="QUOTA_MET")

    up = cfg.for_urgency(snap.urgency)
    radius = snap.current_radius_km or up.initial_radius_km
    fresh = [r for r in ranked if r.candidate.donor_id not in snap.alerted_donor_ids]
    p_hat = estimate_confirm_rate(snap, cfg)

    # 2. Every bag is held by confirmed or pending commitments: alert nobody new.
    #    If a pending hold expires or is cancelled, the next check reopens alerting.
    if open_units(snap) == 0:
        nxt = now + timedelta(minutes=up.min_interval_min)
        return Decision(Action.WAIT, radius_km=radius, next_check_at=nxt,
                        estimated_confirm_rate=p_hat, reason="FULLY_COMMITTED_AWAITING_CONFIRMATION")

    # 3. Pacing: do not fire a new wave before the interval has elapsed.
    etas = [r.candidate.eta_minutes for r in fresh[:20]] or [30.0]
    interval = pacing_interval(snap, cfg, now, median(etas))
    if snap.last_wave_at is not None and now < snap.last_wave_at + interval:
        return Decision(Action.WAIT, radius_km=radius, next_check_at=snap.last_wave_at + interval,
                        estimated_confirm_rate=p_hat, reason="PACING")

    n = wave_size(snap, cfg, p_hat)
    if n == 0:
        return Decision(Action.WAIT, radius_km=radius, next_check_at=now + interval,
                        estimated_confirm_rate=p_hat, reason="ENOUGH_PENDING")

    if snap.waves_sent >= cfg.max_waves:
        return _exhausted(snap, radius, p_hat, "MAX_WAVES_REACHED")

    # 4. Expand radius until the ring holds enough fresh candidates (or hits the cap).
    def ring(rad: float) -> list[RankedCandidate]:
        return [r for r in fresh if r.candidate.distance_km <= rad or r.candidate.always_in_ring]

    in_ring = ring(radius)
    start_radius = radius
    while len(in_ring) < n and radius < up.radius_cap_km:
        radius = up.radius_cap_km if scarce else min(up.radius_cap_km, radius + up.radius_step_km)
        in_ring = ring(radius)

    chosen = tuple(in_ring[:n])
    if not chosen:
        if held_until is not None and held_until < snap.deadline:
            return Decision(Action.WAIT, radius_km=radius, next_check_at=held_until,
                            estimated_confirm_rate=p_hat, reason="DONORS_IN_QUIET_HOURS")
        return _exhausted(snap, radius, p_hat, "NO_CANDIDATES_LEFT")

    return Decision(
        Action.SEND_WAVE,
        donors=chosen,
        radius_km=radius,
        next_check_at=now + interval,
        estimated_confirm_rate=p_hat,
        target_wave_size=n,
        reason=("SCARCE_WIDENING" if scarce and radius > start_radius
                else "WAVE" if len(chosen) == n else "WAVE_PARTIAL_POOL"),
    )


def _exhausted(snap: RequestSnapshot, radius: float, p_hat: float, reason: str) -> Decision:
    # Still waiting on answers? Keep waiting; escalate only when nothing is pending.
    if snap.pending > 0:
        return Decision(Action.WAIT, radius_km=radius, estimated_confirm_rate=p_hat,
                        reason=reason + "_WAITING_PENDING")
    return Decision(Action.ESCALATE, radius_km=radius, estimated_confirm_rate=p_hat, reason=reason)


def status_after(snap: RequestSnapshot) -> RequestStatus:
    """Derive the request status from counts (terminal states are kept)."""
    if snap.status in TERMINAL_STATUSES or snap.status is RequestStatus.ESCALATED:
        return snap.status
    if snap.confirmed_units >= snap.units_needed:
        return RequestStatus.MATCHED
    if snap.confirmed_units > 0:
        return RequestStatus.PARTIALLY_MATCHED
    return RequestStatus.OPEN
