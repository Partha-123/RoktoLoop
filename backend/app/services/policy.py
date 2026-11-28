"""Admin-editable policy values (QDPA, fatigue, contributions, matching).

Defaults come from roktoloop_core; admins override individual fields through
/admin/policy. Overrides are stored in the `settings` table and audited.
"""
from __future__ import annotations

from dataclasses import asdict, fields, replace
from datetime import timedelta

from sqlalchemy.orm import Session

from roktoloop_core.contributions import ContributionPolicy
from roktoloop_core.fatigue import FatigueConfig
from roktoloop_core.policy_types import Urgency
from roktoloop_core.qdpa import QDPAConfig, UrgencyPolicy

from ..models import Setting, utcnow

KEY = "policy"

# Flat, editable view of the policy. Keys are what the admin UI shows.
NUMERIC_LIMITS = {
    "margin": (0.0, 3.0), "max_wave_size": (1, 200), "max_waves": (1, 30), "prior_weight": (1, 100),
    "min_confirm_rate": (0.005, 0.5), "expected_units_per_donor": (1.0, 2.0),
    "fatigue_max_alerts_24h": (1, 10), "fatigue_max_alerts_30d": (1, 60), "fatigue_min_gap_minutes": (0, 1440),
    "max_units_per_contribution": (1, 4), "pending_hold_minutes": (15, 720),
    "eligibility_interval_days": (56, 365),
    # Rare / scarce groups ("rare_group" profile)
    "rare_initial_radius_km": (1, 100), "rare_radius_cap_km": (5, 300), "rare_wave_multiplier": (1.0, 5.0),
    "scarce_threshold": (0, 100), "registry_min_aggregate": (3, 50),
    # Recurring-patient plans
    "pool_first_hours": (1, 120), "pool_overask": (1, 5), "plan_fallback_hours": (6, 240),
    "plan_max_active_per_requester": (1, 10),
}
for u in ("normal", "urgent", "critical"):
    NUMERIC_LIMITS |= {f"{u}_initial_radius_km": (0.5, 50), f"{u}_radius_step_km": (0.5, 20),
                       f"{u}_radius_cap_km": (1, 100), f"{u}_prior_confirm_rate": (0.01, 0.9),
                       f"{u}_min_interval_min": (1, 240), f"{u}_max_interval_min": (1, 720)}


def defaults() -> dict:
    q = QDPAConfig()
    f = FatigueConfig()
    c = ContributionPolicy()
    out = {"margin": q.margin, "max_wave_size": q.max_wave_size, "max_waves": q.max_waves,
           "prior_weight": q.prior_weight, "min_confirm_rate": q.min_confirm_rate,
           "expected_units_per_donor": q.expected_units_per_donor,
           "fatigue_max_alerts_24h": f.max_alerts_24h, "fatigue_max_alerts_30d": f.max_alerts_30d,
           "fatigue_min_gap_minutes": f.min_gap_minutes,
           "max_units_per_contribution": c.max_units_per_contribution,
           "pending_hold_minutes": int(c.pending_hold.total_seconds() // 60),
           "eligibility_interval_days": 120,
           "rare_initial_radius_km": 10, "rare_radius_cap_km": 40, "rare_wave_multiplier": 2.0,
           "scarce_threshold": 5, "registry_min_aggregate": 5,
           "pool_first_hours": 24, "pool_overask": 2, "plan_fallback_hours": 48,
           "plan_max_active_per_requester": 3}
    for u, up in q.by_urgency.items():
        for k, v in asdict(up).items():
            out[f"{u.value}_{k}"] = v
    return out


def load(db: Session) -> dict:
    row = db.get(Setting, KEY)
    merged = defaults()
    if row:
        merged.update({k: v for k, v in row.value.items() if k in merged})
    return merged


def validate(changes: dict) -> dict:
    clean = {}
    for k, v in changes.items():
        if k not in NUMERIC_LIMITS:
            raise ValueError(f"unknown setting {k}")
        lo, hi = NUMERIC_LIMITS[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
        clean[k] = v
    return clean


def save(db: Session, changes: dict) -> dict:
    clean = validate(changes)
    row = db.get(Setting, KEY)
    if row is None:
        row = Setting(key=KEY, value={})
        db.add(row)
    row.value = {**row.value, **clean}
    row.updated_at = utcnow()
    return load(db)


def qdpa_config(p: dict) -> QDPAConfig:
    by = {}
    for u in Urgency:
        by[u] = UrgencyPolicy(**{f.name: p[f"{u.value}_{f.name}"] for f in fields(UrgencyPolicy)})
    return QDPAConfig(by_urgency=by, margin=p["margin"], max_wave_size=int(p["max_wave_size"]),
                      max_waves=int(p["max_waves"]), prior_weight=p["prior_weight"],
                      min_confirm_rate=p["min_confirm_rate"], expected_units_per_donor=p["expected_units_per_donor"])


def fatigue_config(p: dict) -> FatigueConfig:
    return replace(FatigueConfig(), max_alerts_24h=int(p["fatigue_max_alerts_24h"]),
                   max_alerts_30d=int(p["fatigue_max_alerts_30d"]), min_gap_minutes=int(p["fatigue_min_gap_minutes"]))


def contribution_policy(p: dict) -> ContributionPolicy:
    return ContributionPolicy(max_units_per_contribution=int(p["max_units_per_contribution"]),
                              pending_hold=timedelta(minutes=p["pending_hold_minutes"]))


def rare_config(p: dict, base: QDPAConfig) -> QDPAConfig:
    """The 'rare_group' profile: a wider first ring, a higher cap and bigger
    waves. Used for rare groups and whenever eligible donors are scarce."""
    by = {}
    for u, up in base.by_urgency.items():
        by[u] = replace(up, initial_radius_km=max(up.initial_radius_km, p["rare_initial_radius_km"]),
                        radius_cap_km=max(up.radius_cap_km, p["rare_radius_cap_km"]),
                        radius_step_km=max(up.radius_step_km, (p["rare_radius_cap_km"] - p["rare_initial_radius_km"]) / 3))
    m = float(p["rare_wave_multiplier"])
    return replace(base, by_urgency=by, margin=base.margin * m, max_wave_size=int(round(base.max_wave_size * m)))
