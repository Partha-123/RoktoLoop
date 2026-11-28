"""AI-2 (scoped down): transparent, rule-based donor ordering.

No machine learning. Each factor is visible, and the reasons are returned as
translation-ready codes so volunteers can see why a donor is ranked first.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .policy_types import Candidate, RankedCandidate


@dataclass(frozen=True)
class OrderingWeights:
    eta_per_minute: float = 1.0         # lower ETA is better (main factor)
    exact_group_bonus: float = 10.0     # save O- for when it is truly needed
    verified_bonus: float = 8.0
    response_history_bonus: float = 20.0  # scaled by smoothed positive rate
    recently_alerted_penalty: float = 15.0  # fairness: spread load
    recent_window_hours: float = 72.0
    registry_bonus: float = 15.0        # rare-donor registry members, only if group verified
    unverified_rare_penalty: float = 10.0  # rare-group claim not yet backed by a donation or admin check


def _smoothed_positive_rate(c: Candidate, prior: float = 0.1, weight: float = 5.0) -> float:
    return (c.past_positive + prior * weight) / (c.past_alerts + weight)


def rank_candidates(
    candidates: list[Candidate],
    *,
    requested_group: str,
    now: datetime,
    weights: OrderingWeights = OrderingWeights(),
) -> list[RankedCandidate]:
    """Lower score = alert sooner. Ties broken by least-recently alerted, then id."""
    ranked: list[RankedCandidate] = []
    for c in candidates:
        reasons = [f"ETA_MIN:{round(c.eta_minutes)}"]
        score = c.eta_minutes * weights.eta_per_minute
        if c.blood_group == requested_group:
            score -= weights.exact_group_bonus
            reasons.append("EXACT_GROUP")
        if c.verified:
            score -= weights.verified_bonus
            reasons.append("VERIFIED_DONOR")
        if c.registry and c.group_verified:
            score -= weights.registry_bonus
            reasons.append("RARE_REGISTRY")
        elif c.registry:
            score += weights.unverified_rare_penalty
            reasons.append("RARE_GROUP_UNVERIFIED")
        if c.pool:
            reasons.append("PLAN_POOL")
        rate = _smoothed_positive_rate(c)
        if c.past_alerts >= 3 and rate > 0.2:
            reasons.append("RESPONDS_OFTEN")
        score -= weights.response_history_bonus * rate
        if c.last_alerted_at is not None:
            hours = (now - c.last_alerted_at).total_seconds() / 3600
            if hours < weights.recent_window_hours:
                score += weights.recently_alerted_penalty * (1 - hours / weights.recent_window_hours)
                reasons.append("RECENTLY_ALERTED")
        ranked.append(RankedCandidate(candidate=c, score=round(score, 3), reasons=tuple(reasons)))

    ranked.sort(key=lambda r: (r.score, r.candidate.last_alerted_at or datetime.min, r.candidate.donor_id))
    return ranked
