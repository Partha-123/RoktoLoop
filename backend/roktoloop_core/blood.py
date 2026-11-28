"""Blood group compatibility and donor eligibility rules.

All values here are configurable guidance, not medical clearance. Final
compatibility and fitness are decided by hospital staff (cross-match, screening).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")

# Red-cell (whole blood) compatibility: recipient -> donor groups that can give.
_RBC_DONORS: dict[str, tuple[str, ...]] = {
    "O-": ("O-",),
    "O+": ("O+", "O-"),
    "A-": ("A-", "O-"),
    "A+": ("A+", "A-", "O+", "O-"),
    "B-": ("B-", "O-"),
    "B+": ("B+", "B-", "O+", "O-"),
    "AB-": ("AB-", "A-", "B-", "O-"),
    "AB+": BLOOD_GROUPS,
}


def normalize_group(value: str) -> str:
    """Return canonical group like 'A+' or raise ValueError."""
    v = value.strip().upper().replace(" ", "")
    v = v.replace("POSITIVE", "+").replace("NEGATIVE", "-").replace("POS", "+").replace("NEG", "-")
    v = v.replace("+VE", "+").replace("-VE", "-")
    v = v.replace("−", "-").replace("–", "-")
    if v not in BLOOD_GROUPS:
        raise ValueError(f"Unknown blood group: {value!r}")
    return v


def compatible_donor_groups(recipient_group: str, exact_first: bool = True) -> tuple[str, ...]:
    """Donor groups compatible with the recipient. Exact match is listed first."""
    g = normalize_group(recipient_group)
    groups = _RBC_DONORS[g]
    if exact_first and g in groups:
        return (g,) + tuple(x for x in groups if x != g)
    return groups


@dataclass(frozen=True)
class EligibilityRules:
    """Configurable defaults. 120 days follows common Bangladeshi guidance
    (every 4 months); confirm with supervisor before relying on it."""
    min_interval_days: int = 120
    min_age: int = 18
    max_age: int = 60
    min_weight_kg_male: float = 48.0
    min_weight_kg_female: float = 45.0


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    next_eligible_date: date | None
    reasons: tuple[str, ...]  # translation-ready codes


def check_eligibility(
    *,
    today: date,
    last_donation: date | None,
    birth_date: date | None,
    weight_kg: float | None = None,
    sex: str | None = None,
    rules: EligibilityRules = EligibilityRules(),
) -> EligibilityResult:
    reasons: list[str] = []
    next_date: date | None = None

    if last_donation is not None:
        next_date = last_donation + timedelta(days=rules.min_interval_days)
        if today < next_date:
            reasons.append("ELIG_INTERVAL_NOT_REACHED")

    if birth_date is not None:
        age = today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))
        if age < rules.min_age:
            reasons.append("ELIG_TOO_YOUNG")
        elif age > rules.max_age:
            reasons.append("ELIG_TOO_OLD")

    if weight_kg is not None:
        limit = rules.min_weight_kg_female if (sex or "").lower().startswith("f") else rules.min_weight_kg_male
        if weight_kg < limit:
            reasons.append("ELIG_UNDER_WEIGHT")

    return EligibilityResult(eligible=not reasons, next_eligible_date=next_date, reasons=tuple(reasons))


def as_date(value: date | datetime) -> date:
    return value.date() if isinstance(value, datetime) else value
