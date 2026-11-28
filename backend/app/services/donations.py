"""Donation records and badges.

Verification policy (docs/BADGES.md):
  * A contribution marked COMPLETED by the requester, the hospital's staff or
    an admin creates a VERIFIED record. Donors can never mark their own
    donation completed (see roktoloop_core.contributions.TRANSITIONS).
  * If the donor already has another donation inside the cooldown window for
    that product, the new record is NEEDS_REVIEW instead (likely duplicate or
    farming) and earns nothing until an admin verifies it.
  * Self-reported donations (profile / "add a past donation") count for
    cooldowns only and never for badges.
  * Admins can verify or revoke any record. Every change re-computes the
    donor's badges in the same transaction and is written to the audit log.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from roktoloop_core.badges import BadgeDef, VerifiedDonation, diff, entitlements, hospital_look, next_milestone
from roktoloop_core.contributions import ContributionError
from roktoloop_core.cooldown import dhaka_date, wait_days

from ..models import (
    AuditLog, BadgeAward, BadgeDefinition, BloodRequest, Contribution, DonationRecord, DonorAlert, Hospital, User,
)
from . import eligibility as elig
from .notify import notify

OPEN_STATES = ("open", "partially_matched", "matched", "escalated")
PENDING_ALERT_STATES = ("sent", "delivered", "viewed", "interested")


def lock_user(db: Session, user_id: str) -> User:
    """Serialises badge work per donor (row lock on Postgres, BEGIN IMMEDIATE on SQLite)."""
    u = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if u is None:
        raise ContributionError("DONOR_NOT_FOUND")
    return u


def _too_close(db: Session, donor_id: str, product: str, at: datetime, exclude: str | None = None) -> bool:
    rule_map = elig.rules(db)
    for rid, kind, when in db.execute(select(DonationRecord.id, DonationRecord.donation_type, DonationRecord.donated_at)
                                      .where(DonationRecord.donor_id == donor_id,
                                             DonationRecord.verification.in_(elig.COUNTS_FOR_COOLDOWN))):
        if rid == exclude:
            continue
        gap = abs((dhaka_date(at) - dhaka_date(when)).days)
        if gap < wait_days(rule_map, kind, product):
            return True
    return False


def record_from_contribution(db: Session, con: Contribution, req: BloodRequest, actor: User, now: datetime) -> DonationRecord:
    lock_user(db, con.donor_id)
    existing = db.scalar(select(DonationRecord).where(DonationRecord.contribution_id == con.id))
    if existing:
        return existing  # idempotent
    status = "needs_review" if _too_close(db, con.donor_id, req.product_type, now) else "verified"
    rec = DonationRecord(donor_id=con.donor_id, request_id=req.id, contribution_id=con.id, hospital_id=req.hospital_id,
                         plan_id=req.plan_id, donation_type=req.product_type, donated_at=now, verification=status,
                         verified_by=actor.id if status == "verified" else None,
                         verified_at=now if status == "verified" else None, source="contribution",
                         created_at=now, updated_at=now)
    db.add(rec)
    db.flush()
    db.add(AuditLog(actor_id=actor.id, action=f"donation_{status}", target=f"donation:{rec.id}",
                    detail={"donor": con.donor_id, "request": req.id, "type": req.product_type}))
    elig.sync_last_donation(db, con.donor_id)
    withdraw_blocked_alerts(db, con.donor_id, now)
    if status == "verified":
        notify(db, con.donor_id, "DONATION_VERIFIED", req.id)
        recompute_badges(db, con.donor_id, now, actor_id=actor.id)
    else:
        for (uid_,) in db.execute(select(User.id).where(User.role == "admin", User.is_active.is_(True))):
            notify(db, uid_, "DONATION_NEEDS_REVIEW", req.id)
    return rec


def withdraw_blocked_alerts(db: Session, donor_id: str, now: datetime) -> int:
    """After a donation, take back the donor's unanswered alerts for products
    they now have to wait for (other open requests)."""
    from .eligibility import check_donor
    from ..models import DonorProfile
    prof = db.get(DonorProfile, donor_id)
    if prof is None:
        return 0
    n = 0
    for a in db.scalars(select(DonorAlert).where(DonorAlert.donor_id == donor_id,
                                                 DonorAlert.state.in_(PENDING_ALERT_STATES))):
        ok, _, _ = check_donor(db, prof, a.request.product_type, now)
        if not ok:
            a.state = "withdrawn"
            n += 1
    return n


def set_verification(db: Session, rec: DonationRecord, to: str, actor: User, now: datetime, note: str = "") -> DonationRecord:
    if to not in ("verified", "revoked"):
        raise ContributionError("INVALID_ACTION")
    if rec.source == "self_reported" and to == "verified":
        raise ContributionError("SELF_REPORTED_CANNOT_EARN_BADGES")
    if rec.donor_id == actor.id:
        raise ContributionError("CANNOT_VERIFY_OWN_DONATION")
    lock_user(db, rec.donor_id)
    before = rec.verification
    rec.verification, rec.updated_at, rec.note = to, now, (note or rec.note)[:200]
    if to == "verified":
        rec.verified_by, rec.verified_at = actor.id, now
    db.add(AuditLog(actor_id=actor.id, action=f"donation_{to}", target=f"donation:{rec.id}",
                    detail={"from": before, "note": note, "donor": rec.donor_id}))
    elig.sync_last_donation(db, rec.donor_id)
    notify(db, rec.donor_id, "DONATION_VERIFIED" if to == "verified" else "DONATION_REVOKED", rec.request_id)
    recompute_badges(db, rec.donor_id, now, actor_id=actor.id)
    return rec


# ------------------------------------------------------------------ badges
def badge_defs(db: Session, active_only: bool = True) -> list[BadgeDefinition]:
    q = select(BadgeDefinition)
    if active_only:
        q = q.where(BadgeDefinition.active.is_(True))
    return list(db.scalars(q.order_by(BadgeDefinition.kind, BadgeDefinition.threshold)))


def verified_donations(db: Session, donor_id: str) -> list[VerifiedDonation]:
    return [VerifiedDonation(h, p is not None) for h, p in db.execute(
        select(DonationRecord.hospital_id, DonationRecord.plan_id).where(
            DonationRecord.donor_id == donor_id, DonationRecord.verification == "verified"))]


def recompute_badges(db: Session, donor_id: str, now: datetime, actor_id: str = "system") -> list[str]:
    """Idempotent. Caller holds the donor lock (lock_user). Returns new keys."""
    db.flush()
    defs = [BadgeDef(d.code, d.kind, d.threshold) for d in badge_defs(db)]
    wanted = entitlements(verified_donations(db, donor_id), defs)
    rows = {a.key: a for a in db.scalars(select(BadgeAward).where(BadgeAward.user_id == donor_id))}
    current = {k: a.count for k, a in rows.items() if a.revoked_at is None}
    new, changed, revoked = diff(current, wanted)
    names = {f"{p}:{d.code}": (d.name_en, d.name_bn) for d in badge_defs(db, False) for p in ("m", "r")}
    for key, count in new.items():
        a = rows.get(key)
        if a is None:
            a = BadgeAward(user_id=donor_id, key=key, count=count, awarded_at=now, updated_at=now)
            db.add(a)
        else:
            a.count, a.revoked_at, a.updated_at, a.seen = count, None, now, False
        db.add(AuditLog(actor_id=actor_id, action="badge_award", target=f"user:{donor_id}",
                        detail={"badge": key, "count": count}))
        en, bn = names.get(key) or _hospital_badge_name(db, key)
        notify(db, donor_id, "BADGE_EARNED", None, badge=en, badge_bn=bn)
    for key, (old, cnt) in changed.items():
        rows[key].count, rows[key].updated_at = cnt, now
        db.add(AuditLog(actor_id=actor_id, action="badge_count", target=f"user:{donor_id}",
                        detail={"badge": key, "from": old, "to": cnt}))
    for key in revoked:
        rows[key].count, rows[key].revoked_at, rows[key].updated_at = 0, now, now
        db.add(AuditLog(actor_id=actor_id, action="badge_revoke", target=f"user:{donor_id}", detail={"badge": key}))
    db.flush()
    return list(new)


def _hospital_badge_name(db: Session, key: str) -> tuple[str, str]:
    h = db.get(Hospital, key[2:]) if key.startswith("h:") else None
    if h is None:
        return key, key
    return h.name_en, h.name_bn or h.name_en


def hospital_badge(h: Hospital, count: int) -> dict:
    look = hospital_look(h.id, h.name_en)
    return {"hospital_id": h.id, "name_en": h.name_en, "name_bn": h.name_bn or h.name_en, "count": count,
            "district": h.district, "monogram": look.monogram, "hue": look.hue, "accent_hue": look.accent_hue,
            "pattern": look.pattern, "logo_url": h.logo_url or None}


def badges_view(db: Session, donor_id: str, include_hospitals: bool = True, include_locked: bool = True) -> dict:
    awards = {a.key: a for a in db.scalars(select(BadgeAward).where(BadgeAward.user_id == donor_id,
                                                                     BadgeAward.revoked_at.is_(None)))}
    total = len(verified_donations(db, donor_id))
    defs = badge_defs(db)
    milestones = []
    for d in defs:
        a = awards.get(f"{'m' if d.kind == 'milestone' else 'r'}:{d.code}")
        if a is None and not include_locked:
            continue
        milestones.append({"code": d.code, "kind": d.kind, "threshold": d.threshold, "name_en": d.name_en,
                           "name_bn": d.name_bn, "icon": d.icon, "earned": a is not None,
                           "awarded_at": a.awarded_at.isoformat() + "Z" if a else None,
                           "new": bool(a and not a.seen)})
    nxt, missing = next_milestone(total, [BadgeDef(d.code, d.kind, d.threshold) for d in defs])
    out = {"verified_donations": total, "milestones": milestones,
           "next": {"code": nxt.code, "missing": missing} if nxt else None}
    if include_hospitals:
        hb = []
        for key, a in awards.items():
            if key.startswith("h:"):
                h = db.get(Hospital, key[2:])
                if h is not None:
                    hb.append({**hospital_badge(h, a.count), "new": not a.seen,
                               "awarded_at": a.awarded_at.isoformat() + "Z"})
        out["hospitals"] = sorted(hb, key=lambda x: (-x["count"], x["name_en"]))
    return out


def mark_seen(db: Session, donor_id: str) -> None:
    db.execute(update(BadgeAward).where(BadgeAward.user_id == donor_id, BadgeAward.seen.is_(False))
               .values(seen=True))


def add_self_reported(db: Session, donor: User, product: str, on_date, now: datetime, note: str = "") -> DonationRecord:
    if product not in elig.active_products(db):
        raise ContributionError("UNKNOWN_DONATION_TYPE")
    if on_date > dhaka_date(now):
        raise ContributionError("DONATION_DATE_IN_FUTURE")
    if (dhaka_date(now) - on_date).days > 365 * 3:
        raise ContributionError("DONATION_DATE_TOO_OLD")
    rec = DonationRecord(donor_id=donor.id, donation_type=product,
                         donated_at=datetime.combine(on_date, datetime.min.time()),
                         verification="self_reported", source="self_reported", note=note[:200],
                         created_at=now, updated_at=now)
    db.add(rec)
    db.flush()
    elig.sync_last_donation(db, donor.id)
    withdraw_blocked_alerts(db, donor.id, now)
    return rec


def record_out(db: Session, r: DonationRecord, names: dict) -> dict:
    h = db.get(Hospital, r.hospital_id) if r.hospital_id else None
    en, bn = names.get(r.donation_type, (r.donation_type, r.donation_type))
    return {"id": r.id, "donation_type": r.donation_type, "type_en": en, "type_bn": bn,
            "date": dhaka_date(r.donated_at).isoformat(), "verification": r.verification, "source": r.source,
            "hospital": {"id": h.id, "name_en": h.name_en, "name_bn": h.name_bn} if h else None,
            "request_id": r.request_id, "editable": r.source == "self_reported" and r.verification != "revoked",
            "counts_for_badges": r.verification == "verified"}
