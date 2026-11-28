"""Recurring-patient plans (pure): cycle dates, pool health and rotation.

The plan's interval is whatever the requester enters ("set according to your
doctor's advice"). RoktoLoop never decides transfusion intervals.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta


def cycle_due_dates(start: date, interval_days: int, end: date | None, until: date) -> list[tuple[int, date]]:
    """(cycle number from 1, due date) for every cycle due on or before `until`."""
    out, n = [], 1
    while True:
        d = start + timedelta(days=(n - 1) * interval_days)
        if d > until or (end is not None and d > end):
            return out
        out.append((n, d))
        n += 1


def min_pool_size(units_per_cycle: int, interval_days: int, cooldown_days: int) -> int:
    """Smallest pool that can cover every cycle if everyone always says yes:
    a donor who gives in one cycle can give again only after the cooldown, so
    each bag needs ceil(cooldown / interval) donors taking turns."""
    return units_per_cycle * max(1, math.ceil(cooldown_days / interval_days))


def recommended_pool_size(units_per_cycle: int, interval_days: int, cooldown_days: int,
                          margin: float = 0.5) -> int:
    """People are sometimes ill, away or busy: add a margin (default 50%)."""
    return math.ceil(min_pool_size(units_per_cycle, interval_days, cooldown_days) * (1 + margin))


@dataclass(frozen=True)
class PoolDonor:
    donor_id: str
    next_eligible: date | None     # for the plan's product
    last_donated: date | None
    alerted: int = 0               # pool alerts for this plan so far
    donated: int = 0               # verified donations for this plan


@dataclass(frozen=True)
class CycleForecast:
    cycle: int
    due: date
    eligible: int
    needed: int

    @property
    def short(self) -> bool:
        return self.eligible < self.needed


def forecast(donors: list[PoolDonor], due_dates: list[tuple[int, date]], units: int,
             cooldown_days: int) -> list[CycleForecast]:
    """Simulate turn-taking: each cycle, the `units` donors who have rested
    longest give, then wait out the cooldown. Optimistic (assumes they say yes),
    so a shortfall here is a real warning."""
    nxt = {d.donor_id: d.next_eligible for d in donors}
    last = {d.donor_id: d.last_donated for d in donors}
    out = []
    for n, due in due_dates:
        ready = [i for i, e in nxt.items() if e is None or e <= due]
        out.append(CycleForecast(n, due, len(ready), units))
        ready.sort(key=lambda i: (last[i] or date.min, i))
        for i in ready[:units]:
            last[i], nxt[i] = due, due + timedelta(days=cooldown_days)
    return out


def rotation(donors: list[PoolDonor], due: date) -> list[tuple[PoolDonor, tuple[str, ...]]]:
    """Order eligible pool donors for a cycle. Transparent rules, no ML:
    1. eligible on the due date (others are skipped),
    2. rested longest (oldest last donation first; never donated counts as rested),
    3. reliability: smoothed share of plan alerts that ended in a verified donation."""
    ranked = []
    for d in donors:
        if d.next_eligible is not None and d.next_eligible > due:
            continue
        rel = (d.donated + 0.5) / (d.alerted + 1)
        reasons = ["POOL_ELIGIBLE", "POOL_RESTED" if d.last_donated is None or (due - d.last_donated).days >= 60
                   else "POOL_RECENT"]
        if d.alerted >= 2 and rel >= 0.5:
            reasons.append("POOL_RELIABLE")
        ranked.append(((d.last_donated or date.min, -rel, d.donor_id), d, tuple(reasons)))
    ranked.sort(key=lambda x: x[0])
    return [(d, r) for _, d, r in ranked]
