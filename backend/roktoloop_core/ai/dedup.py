"""AI-3 — duplicate and suspicious request detection (explainable rules).

Outputs are advisory. A flagged request still runs (at normal priority) until a
volunteer, hospital staff member or admin reviews it. Nothing here bans,
blocks or rejects anyone automatically.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from enum import Enum

from .extraction import normalize


class Risk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class RequestRecord:
    id: str
    phone_hash: str
    blood_group: str
    hospital_id: str
    units: int
    created_at: datetime
    deadline: datetime
    text: str = ""
    patient_ref_hash: str | None = None  # optional hashed patient initials+age, never raw
    open: bool = True


@dataclass(frozen=True)
class DedupConfig:
    window_hours: float = 48.0
    text_similarity_threshold: float = 0.8
    duplicate_score_threshold: float = 0.6
    max_requests_per_phone_24h: int = 3
    max_hospitals_per_phone_24h: int = 2
    max_units: int = 6


@dataclass
class DuplicateMatch:
    other_id: str
    score: float
    reasons: list[str]


@dataclass
class TrustAssessment:
    duplicates: list[DuplicateMatch] = field(default_factory=list)
    risk: Risk = Risk.LOW
    reasons: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return self.risk is not Risk.LOW


def hash_phone(phone: str, salt: str) -> str:
    """Store and compare phones only as salted hashes."""
    digits = "".join(c for c in phone if c.isdigit())[-11:]
    return hashlib.sha256((salt + digits).encode()).hexdigest()


def _text_sim(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, normalize(a).lower(), normalize(b).lower()).ratio()


def find_duplicates(new: RequestRecord, recent: list[RequestRecord], cfg: DedupConfig = DedupConfig()) -> list[DuplicateMatch]:
    out: list[DuplicateMatch] = []
    window = timedelta(hours=cfg.window_hours)
    for r in recent:
        if r.id == new.id or not r.open or abs(new.created_at - r.created_at) > window:
            continue
        score, reasons = 0.0, []
        if r.phone_hash == new.phone_hash:
            score += 0.35; reasons.append("SAME_PHONE")
        if r.hospital_id == new.hospital_id:
            score += 0.25; reasons.append("SAME_HOSPITAL")
        if r.blood_group == new.blood_group:
            score += 0.2; reasons.append("SAME_BLOOD_GROUP")
        if new.patient_ref_hash and new.patient_ref_hash == r.patient_ref_hash:
            score += 0.3; reasons.append("SAME_PATIENT_REF")
        sim = _text_sim(new.text, r.text)
        if sim >= cfg.text_similarity_threshold:
            score += 0.2; reasons.append(f"SIMILAR_TEXT:{sim:.2f}")
        # same group + same hospital is the strongest signal of "same patient"
        if "SAME_HOSPITAL" in reasons and "SAME_BLOOD_GROUP" in reasons:
            score = max(score, 0.6)
        if score >= cfg.duplicate_score_threshold:
            out.append(DuplicateMatch(r.id, round(min(score, 1.0), 2), reasons))
    return sorted(out, key=lambda d: -d.score)


def assess(new: RequestRecord, recent: list[RequestRecord], now: datetime, cfg: DedupConfig = DedupConfig()) -> TrustAssessment:
    a = TrustAssessment(duplicates=find_duplicates(new, recent, cfg))
    points = 0

    same_phone_24h = [r for r in recent if r.phone_hash == new.phone_hash and now - r.created_at <= timedelta(hours=24) and r.id != new.id]
    if len(same_phone_24h) + 1 > cfg.max_requests_per_phone_24h:
        points += 2; a.reasons.append("MANY_REQUESTS_SAME_PHONE")
    hospitals = {r.hospital_id for r in same_phone_24h} | {new.hospital_id}
    if len(hospitals) > cfg.max_hospitals_per_phone_24h:
        points += 2; a.reasons.append("MANY_HOSPITALS_SAME_PHONE")
    if new.units > cfg.max_units:
        points += 1; a.reasons.append("UNUSUAL_UNITS")
    if new.deadline <= now:
        points += 1; a.reasons.append("DEADLINE_IN_PAST")
    if any(d.score >= 0.8 for d in a.duplicates):
        points += 1; a.reasons.append("LIKELY_DUPLICATE")

    a.risk = Risk.HIGH if points >= 3 else Risk.MEDIUM if points >= 1 else Risk.LOW
    return a


def should_expire(rec: RequestRecord, now: datetime) -> bool:
    """Requests close at their deadline; stale posts must not keep circulating."""
    return rec.open and now >= rec.deadline
