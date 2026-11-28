"""Donation types, cooldown rules and per-donor eligibility (database side).

Single source of truth for "can this donor give product X now?". It is used:
  * by matching (QDPA waves, pool waves), in one batched query per run,
  * by ContributionService.submit (direct-link pledges),
  * again at notification-send time (dispatch_pending), so an alert queued
    before a donation can never go out during the cooldown.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.badges import DEFAULT_MILESTONES, DEFAULT_REGULAR
from roktoloop_core.blood import compatible_donor_groups
from roktoloop_core.cooldown import (
    DEFAULT_RULES, DEFAULT_TYPES, WHOLE_BLOOD, Donation, ProductStatus, all_status, dhaka_date, product_status,
)

from ..models import BadgeDefinition, CooldownRule, DonationRecord, DonationType, DonorProfile, Setting, utcnow

COUNTS_FOR_COOLDOWN = ("verified", "pending", "needs_review", "self_reported")
PROGRAMME_KEY = "programme"
PROGRAMME_DEFAULTS = {
    # Groups treated as rare by default. The project owner confirms the final list.
    "rare_groups": ["A-", "B-", "AB-", "O-"],
    # Platelets: 'exact' = same ABO and RhD only (conservative default), 'compatible' = red-cell table.
    "platelet_groups": "exact",
}
MILESTONE_NAMES = {1: ("First drop", "প্রথম ফোঁটা"), 3: ("Three lives", "তিন জীবন"), 5: ("Steady giver", "নিয়মিত দাতা"),
                   10: ("Ten-time hero", "দশবারের নায়ক"), 25: ("Lifeline", "জীবনরেখা"), 50: ("Legend", "কিংবদন্তি")}


def seed_reference_data(db: Session) -> None:
    """Idempotent: insert default types, cooldown rules and badge definitions
    if missing (fresh databases created without Alembic, e.g. tests)."""
    for code, en, bn in DEFAULT_TYPES:
        if db.get(DonationType, code) is None:
            db.add(DonationType(code=code, name_en=en, name_bn=bn, active=True))
    db.flush()
    for (a, b), d in DEFAULT_RULES.items():
        if db.get(CooldownRule, (a, b)) is None:
            db.add(CooldownRule(from_type=a, to_type=b, days=d))
    for n in DEFAULT_MILESTONES:
        code = f"donations_{n}"
        if db.get(BadgeDefinition, code) is None:
            en, bn = MILESTONE_NAMES[n]
            db.add(BadgeDefinition(code=code, kind="milestone", threshold=n, name_en=en, name_bn=bn))
    if db.get(BadgeDefinition, "regular_donor") is None:
        db.add(BadgeDefinition(code="regular_donor", kind="regular", threshold=DEFAULT_REGULAR,
                               name_en="Regular donor", name_bn="নিয়মিত সঙ্গী", icon="loop"))
    db.flush()


def programme(db: Session) -> dict:
    row = db.get(Setting, PROGRAMME_KEY)
    return {**PROGRAMME_DEFAULTS, **({k: v for k, v in row.value.items() if k in PROGRAMME_DEFAULTS} if row else {})}


def save_programme(db: Session, changes: dict) -> dict:
    clean = {}
    if "rare_groups" in changes:
        groups = changes["rare_groups"]
        if not isinstance(groups, list) or any(g not in ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
                                               for g in groups):
            raise ValueError("rare_groups must be a list of blood groups")
        clean["rare_groups"] = sorted(set(groups))
    if "platelet_groups" in changes:
        if changes["platelet_groups"] not in ("exact", "compatible"):
            raise ValueError("platelet_groups must be 'exact' or 'compatible'")
        clean["platelet_groups"] = changes["platelet_groups"]
    unknown = set(changes) - set(PROGRAMME_DEFAULTS)
    if unknown:
        raise ValueError(f"unknown setting {sorted(unknown)[0]}")
    row = db.get(Setting, PROGRAMME_KEY)
    if row is None:
        row = Setting(key=PROGRAMME_KEY, value={})
        db.add(row)
    row.value = {**row.value, **clean}
    row.updated_at = utcnow()
    return programme(db)


def active_products(db: Session) -> list[str]:
    return [c for (c,) in db.execute(select(DonationType.code).where(DonationType.active.is_(True))
                                     .order_by(DonationType.code.desc()))] or [WHOLE_BLOOD]


def product_names(db: Session) -> dict[str, tuple[str, str]]:
    return {t.code: (t.name_en, t.name_bn) for t in db.scalars(select(DonationType))}


def rules(db: Session) -> dict[tuple[str, str], int]:
    return {(r.from_type, r.to_type): r.days for r in db.scalars(select(CooldownRule))} or dict(DEFAULT_RULES)


def donor_groups_for(db: Session, recipient_group: str, product: str) -> tuple[str, ...]:
    if product != WHOLE_BLOOD and programme(db)["platelet_groups"] == "exact":
        return (recipient_group,)
    return compatible_donor_groups(recipient_group)


def donations_of(db: Session, donor_ids: list[str]) -> dict[str, list[Donation]]:
    out: dict[str, list[Donation]] = defaultdict(list)
    for i in range(0, len(donor_ids), 500):
        chunk = donor_ids[i:i + 500]
        for donor, kind, at in db.execute(select(DonationRecord.donor_id, DonationRecord.donation_type,
                                                 DonationRecord.donated_at).where(
                DonationRecord.donor_id.in_(chunk), DonationRecord.verification.in_(COUNTS_FOR_COOLDOWN))):
            out[donor].append(Donation(kind, dhaka_date(at)))
    return out


def today_bd(now: datetime | None = None) -> date:
    return dhaka_date(now or utcnow())


def status_for(db: Session, donor_id: str, now: datetime | None = None) -> dict[str, ProductStatus]:
    return all_status(donations_of(db, [donor_id]).get(donor_id, []), active_products(db), rules(db), today_bd(now))


def check_donor(db: Session, prof: DonorProfile, product: str, now: datetime | None = None,
                donations: list[Donation] | None = None, rule_map: dict | None = None) -> tuple[bool, str | None, ProductStatus]:
    """(can give, reason code, status). Reasons: PRODUCT_NOT_OPTED_IN, COOLDOWN."""
    dons = donations if donations is not None else donations_of(db, [prof.user_id]).get(prof.user_id, [])
    st = product_status(dons, product, rule_map or rules(db), today_bd(now))
    if product not in (prof.products or [WHOLE_BLOOD]):
        return False, "PRODUCT_NOT_OPTED_IN", st
    if not st.eligible:
        return False, "COOLDOWN", st
    return True, None, st


def sync_last_donation(db: Session, donor_id: str) -> None:
    """Keep the legacy donor_profiles.last_donation column as a cache of the
    latest non-revoked donation (any type). Eligibility never reads it."""
    prof = db.get(DonorProfile, donor_id)
    if prof is None:
        return
    db.flush()
    latest = db.scalar(select(DonationRecord.donated_at).where(
        DonationRecord.donor_id == donor_id, DonationRecord.verification.in_(COUNTS_FOR_COOLDOWN))
        .order_by(DonationRecord.donated_at.desc()).limit(1))
    prof.last_donation = latest
