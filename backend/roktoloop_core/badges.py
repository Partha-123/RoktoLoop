"""Badge rules (pure): what a donor has earned from verified donations, and
how a hospital's generated badge looks.

Only VERIFIED donations count. Self-reported or unverified donations never
earn a badge (they still count for cooldowns, see cooldown.py).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class BadgeDef:
    code: str
    kind: str          # milestone | regular
    threshold: int


@dataclass(frozen=True)
class VerifiedDonation:
    hospital_id: str | None
    via_plan: bool = False


DEFAULT_MILESTONES = (1, 3, 5, 10, 25, 50)
DEFAULT_REGULAR = 3      # verified donations through recurring-patient plans


def entitlements(donations: list[VerifiedDonation], defs: list[BadgeDef]) -> dict[str, int]:
    """Badge key -> count. Keys: 'm:<code>' (count 1), 'r:<code>' (count 1),
    'h:<hospital_id>' (number of verified donations there). Pure and
    idempotent: the same donations always give the same result."""
    total = len(donations)
    plan = sum(1 for d in donations if d.via_plan)
    out: dict[str, int] = {}
    for b in defs:
        if b.kind == "milestone" and total >= b.threshold:
            out[f"m:{b.code}"] = 1
        elif b.kind == "regular" and plan >= b.threshold:
            out[f"r:{b.code}"] = 1
    for d in donations:
        if d.hospital_id:
            out[f"h:{d.hospital_id}"] = out.get(f"h:{d.hospital_id}", 0) + 1
    return out


def diff(current: dict[str, int], wanted: dict[str, int]) -> tuple[dict[str, int], dict[str, tuple[int, int]], list[str]]:
    """(new awards, changed counts {key: (old, new)}, revoked keys)."""
    new = {k: v for k, v in wanted.items() if k not in current}
    changed = {k: (current[k], v) for k, v in wanted.items() if k in current and current[k] != v}
    revoked = [k for k in current if k not in wanted]
    return new, changed, revoked


def next_milestone(total: int, defs: list[BadgeDef]) -> tuple[BadgeDef | None, int]:
    """The next milestone not yet reached and how many donations are missing."""
    ahead = sorted((b for b in defs if b.kind == "milestone" and b.threshold > total), key=lambda b: b.threshold)
    if not ahead:
        return None, 0
    return ahead[0], ahead[0].threshold - total


# --------------------------------------------------------------- hospital badge look
_GENERIC = {"the", "and", "of", "hospital", "hospitals", "medical", "college", "clinic", "ltd", "limited", "pvt",
            "private", "general", "centre", "center", "health", "complex", "diagnostic", "&", "specialized",
            "specialised", "institute", "and", "unit", "bangladesh"}
PATTERNS = ("rings", "stripes", "dots", "chevrons", "grid", "waves")


def monogram(name: str) -> str:
    """Up to 3 initials from the distinctive words of a hospital name."""
    words = [w for w in re.split(r"[^\w]+", name) if w]
    keep = [w for w in words if w.lower() not in _GENERIC] or words
    letters = "".join(w[0] for w in keep[:3]).upper()
    return letters or "H"


@dataclass(frozen=True)
class BadgeLook:
    monogram: str
    hue: int           # 0-359
    pattern: str
    accent_hue: int


def hospital_look(hospital_id: str, name: str) -> BadgeLook:
    """Deterministic: the same hospital always gets the same colours and pattern,
    and different hospitals almost always differ (hash of the id)."""
    h = hashlib.sha256(hospital_id.encode()).digest()
    hue = int.from_bytes(h[:2], "big") % 360
    return BadgeLook(monogram=monogram(name), hue=hue, pattern=PATTERNS[h[2] % len(PATTERNS)],
                     accent_hue=(hue + 150 + h[3] % 60) % 360)
