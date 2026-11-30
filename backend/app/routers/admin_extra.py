"""Admin tools for the directory, donations/badges, cooldowns, rare registry and
recurring plans. Every write and every access to registry member details is
written to the audit log."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    AuditLog, BadgeAward, BadgeDefinition, CooldownRule, DonationRecord, DonationType, DonorProfile, Hospital,
    PoolMember, RecurringPlan, User, utcnow,
)
from ..security import api_error, mask_phone, require_csrf, require_roles
from ..services import directory
from ..services import donations as dn
from ..services import eligibility as elig
from ..services import policy as pol
from ..services import recurring as rec
from ..services import registry
from ..services.requests import iso
from .public import hospital_out

router = APIRouter(prefix="/api/admin", tags=["admin-extra"], dependencies=[Depends(require_csrf)])
admin_only = require_roles("admin")
staff = require_roles("admin", "volunteer")


# ------------------------------------------------------------------ hospital directory
@router.get("/hospitals")
def list_hospitals(status: str = "", q: str = "", district: str = "", offset: int = Query(0, ge=0),
                   limit: int = Query(50, le=200), user: User = Depends(admin_only), db: Session = Depends(get_db)):
    stmt = select(Hospital)
    if status == "inactive":
        stmt = stmt.where(Hospital.is_active.is_(False))
    elif status:
        stmt = stmt.where(Hospital.verification == status)
    if q:
        stmt = stmt.where(Hospital.search_key.like(f"%{q.strip().lower()}%") | Hospital.name_en.ilike(f"%{q}%"))
    if district:
        stmt = stmt.where(Hospital.district == district)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Hospital.verification != "suggested", Hospital.updated_at.desc())
                      .offset(offset).limit(limit)).all()
    out = []
    for h in rows:
        d = hospital_out(h)
        if h.suggested_by:
            u = db.get(User, h.suggested_by)
            d["suggested_by"] = u.full_name if u else None
            # Possible duplicates nearby help the admin decide approve vs merge.
            near = directory.search(db, q=h.name_en.split()[0], near=(h.lat, h.lon), limit=5)["items"]
            d["possible_duplicates"] = [n for n in near if n["id"] != h.id][:3]
        d["logo_permission_note"] = h.logo_permission_note
        out.append(d)
    return {"total": total, "items": out}


class ReviewIn(BaseModel):
    action: str = Field(pattern="^(approve|reject|deactivate|activate)$")
    note: str = Field(default="", max_length=200)


@router.post("/hospitals/{hid}/review")
def review_hospital(hid: str, body: ReviewIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    h = db.get(Hospital, hid)
    if h is None:
        raise api_error(404, "NOT_FOUND")
    directory.review(db, h, body.action, user, utcnow(), body.note)
    db.commit()
    return hospital_out(h)


class MergeIn(BaseModel):
    into: str


@router.post("/hospitals/{hid}/merge")
def merge_hospital(hid: str, body: MergeIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    src, dst = db.get(Hospital, hid), db.get(Hospital, body.into)
    if src is None or dst is None:
        raise api_error(404, "NOT_FOUND")
    moved = directory.merge(db, src, dst, user, utcnow())
    db.commit()
    return {"moved": moved, "into": hospital_out(dst)}


def place_fields(db: Session, ids: dict) -> dict:
    """Checked structured location + the matching display names."""
    from ..services import locations as loc
    s = loc.validate_slots(db, {k: ids.get(k) for k in ("division_id", "district_id", "upazila_id", "city_corporation_id", "thana_id")})
    out = {k: s[k] for k in ("division_id", "district_id", "upazila_id", "city_corporation_id", "thana_id")}
    rows = loc.by_ids(db, out.values())

    def name(k):
        return rows[out[k]].name_en if out[k] else ""
    return out | {"division": name("division_id"), "district": name("district_id"), "upazila": name("upazila_id")}


class HospitalEdit(BaseModel):
    name_en: str | None = Field(default=None, min_length=3, max_length=200)
    name_bn: str | None = Field(default=None, max_length=200)
    facility_type: str | None = None
    division: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=80)
    upazila: str | None = Field(default=None, max_length=80)
    area: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=40)
    website: str | None = Field(default=None, max_length=200)
    lat: float | None = Field(default=None, ge=20.5, le=26.7)
    lon: float | None = Field(default=None, ge=88.0, le=92.7)
    has_blood_bank: bool | None = None
    aliases: list[str] | None = Field(default=None, max_length=20)
    ownership: str | None = Field(default=None, pattern="^(government|private|ngo|other)?$")
    postcode: str | None = Field(default=None, pattern=r"^(\d{4})?$")
    emergency_phone: str | None = Field(default=None, max_length=40)
    opening_hours: str | None = Field(default=None, max_length=200)
    has_emergency: bool | None = None
    ward: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=600)
    district_id: str | None = None
    upazila_id: str | None = None
    city_corporation_id: str | None = None
    thana_id: str | None = None
    logo_url: str | None = Field(default=None, max_length=300)
    logo_permission_note: str | None = Field(default=None, max_length=300)


@router.patch("/hospitals/{hid}/details")
def edit_details(hid: str, body: HospitalEdit, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    h = db.get(Hospital, hid)
    if h is None:
        raise api_error(404, "NOT_FOUND")
    ch = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump(exclude_none=True).items()}
    if len(ch.get("name_en", "xxx")) < 3:
        raise api_error(422, "VALIDATION_ERROR")
    if "has_emergency" in body.model_fields_set and body.has_emergency is None:
        ch["has_emergency"] = None  # back to "unknown"
    if "facility_type" in ch and ch["facility_type"] not in directory.facility_types():
        raise api_error(422, "INVALID_FACILITY_TYPE")
    if ch.get("logo_url"):
        if not ch["logo_url"].startswith("https://"):
            raise api_error(422, "LOGO_URL_MUST_BE_HTTPS")
        if not (ch.get("logo_permission_note") or h.logo_permission_note).strip():
            # Real logos only with the hospital's permission (see docs/BADGES.md).
            raise api_error(422, "LOGO_PERMISSION_REQUIRED")
    # One chain of places, sent together: a missing one means "none".
    if {"district_id", "upazila_id", "city_corporation_id", "thana_id"} & body.model_fields_set:
        ch |= place_fields(db, ch)
    if ch.get("website") and not ch["website"].startswith(("https://", "http://")):
        raise api_error(422, "WEBSITE_INVALID")
    for k, v in ch.items():
        setattr(h, k, v)
    if "lat" in ch or "lon" in ch:
        h.coords_approx = False
    directory.refresh_key(h)
    h.updated_at = utcnow()
    db.add(AuditLog(actor_id=user.id, action="edit_hospital", target=f"hospital:{hid}", detail=ch))
    db.commit()
    return hospital_out(h)


@router.get("/hospitals-coverage")
def coverage(user: User = Depends(staff), db: Session = Depends(get_db)):
    return directory.coverage(db)


# ------------------------------------------------------------------ donations & badges
@router.get("/donations")
def donations(status: str = "needs_review", donor_id: str = "", user: User = Depends(admin_only),
              db: Session = Depends(get_db)):
    q = select(DonationRecord)
    if status:
        q = q.where(DonationRecord.verification == status)
    if donor_id:
        q = q.where(DonationRecord.donor_id == donor_id)
    names = elig.product_names(db)
    out = []
    for r in db.scalars(q.order_by(DonationRecord.created_at.desc()).limit(200)):
        d = dn.record_out(db, r, names)
        u = db.get(User, r.donor_id)
        d |= {"donor": u.full_name if u else None, "donor_id": r.donor_id, "verified_by": r.verified_by,
              "note": r.note}
        out.append(d)
    return out


class DonationAction(BaseModel):
    action: str = Field(pattern="^(verify|revoke)$")
    note: str = Field(default="", max_length=200)


@router.post("/donations/{rid}")
def donation_action(rid: str, body: DonationAction, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    r = db.get(DonationRecord, rid)
    if r is None:
        raise api_error(404, "NOT_FOUND")
    dn.set_verification(db, r, "verified" if body.action == "verify" else "revoked", user, utcnow(), body.note)
    db.commit()
    return dn.record_out(db, r, elig.product_names(db))


@router.get("/users/{uid}/badges")
def user_badges(uid: str, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    view = dn.badges_view(db, uid)
    view["history"] = [{"key": a.key, "count": a.count, "awarded_at": iso(a.awarded_at),
                        "revoked_at": iso(a.revoked_at)} for a in
                       db.scalars(select(BadgeAward).where(BadgeAward.user_id == uid))]
    return view


@router.get("/badges")
def badge_defs(user: User = Depends(staff), db: Session = Depends(get_db)):
    awarded = dict(db.execute(select(BadgeAward.key, func.count()).where(BadgeAward.revoked_at.is_(None))
                              .group_by(BadgeAward.key)).all())
    return [{"code": d.code, "kind": d.kind, "threshold": d.threshold, "name_en": d.name_en, "name_bn": d.name_bn,
             "active": d.active, "awarded": awarded.get(f"{'m' if d.kind == 'milestone' else 'r'}:{d.code}", 0)}
            for d in dn.badge_defs(db, False)]


class BadgeDefIn(BaseModel):
    threshold: int | None = Field(default=None, ge=1, le=1000)
    name_en: str | None = Field(default=None, min_length=2, max_length=60)
    name_bn: str | None = Field(default=None, min_length=2, max_length=60)
    active: bool | None = None


@router.patch("/badges/{code}")
def edit_badge(code: str, body: BadgeDefIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    d = db.get(BadgeDefinition, code)
    if d is None:
        raise api_error(404, "NOT_FOUND")
    ch = body.model_dump(exclude_none=True)
    for k, v in ch.items():
        setattr(d, k, v)
    db.add(AuditLog(actor_id=user.id, action="edit_badge_definition", target=f"badge:{code}", detail=ch))
    db.commit()
    return {"ok": True, "note": "Existing awards are re-checked the next time each donor's donations change."}


# ------------------------------------------------------------------ cooldowns + programme settings
@router.get("/cooldowns")
def cooldowns(user: User = Depends(staff), db: Session = Depends(get_db)):
    return {"types": [{"code": t.code, "name_en": t.name_en, "name_bn": t.name_bn, "active": t.active}
                      for t in db.scalars(select(DonationType))],
            "rules": [{"from": r.from_type, "to": r.to_type, "days": r.days, "updated_at": iso(r.updated_at)}
                      for r in db.scalars(select(CooldownRule))],
            "reviewed": False,
            "warning": "Defaults must be reviewed against official Bangladesh / WHO guidance before real use."}


class CooldownIn(BaseModel):
    from_type: str
    to_type: str
    days: int = Field(ge=0, le=730)


@router.put("/cooldowns")
def set_cooldown(body: CooldownIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    if db.get(DonationType, body.from_type) is None or db.get(DonationType, body.to_type) is None:
        raise api_error(422, "UNKNOWN_DONATION_TYPE")
    r = db.get(CooldownRule, (body.from_type, body.to_type))
    before = r.days if r else None
    if r is None:
        r = CooldownRule(from_type=body.from_type, to_type=body.to_type, days=body.days)
        db.add(r)
    r.days, r.updated_at = body.days, utcnow()
    db.add(AuditLog(actor_id=user.id, action="edit_cooldown", target=f"cooldown:{body.from_type}->{body.to_type}",
                    detail={"from": before, "to": body.days}))
    db.commit()
    return cooldowns(user, db)


@router.get("/programme")
def get_programme(user: User = Depends(staff), db: Session = Depends(get_db)):
    return elig.programme(db)


@router.patch("/programme")
def set_programme(changes: dict, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    try:
        out = elig.save_programme(db, changes)
    except ValueError as e:
        raise api_error(422, "INVALID_SETTING", message=str(e))
    db.add(AuditLog(actor_id=user.id, action="edit_programme", target="programme", detail=changes))
    db.commit()
    return out


# ------------------------------------------------------------------ rare donor registry
@router.get("/registry/stats")
def registry_stats(user: User = Depends(staff), db: Session = Depends(get_db)):
    """Aggregate by default (per district and group, small numbers masked)."""
    floor = int(pol.load(db)["registry_min_aggregate"])
    c = registry.counts(db)
    groups = elig.programme(db)["rare_groups"]
    by_group = {g: sum(v for (_, gg), v in c.items() if gg == g) for g in groups}
    by_district = {}
    for (d, g), v in c.items():
        by_district.setdefault(d or "unknown", {})[g] = registry.masked(v, floor)
    return {"total": sum(c.values()), "by_group": by_group, "by_district": by_district, "min_shown": floor,
            "gaps": registry.gaps(db)}


@router.get("/registry/members")
def registry_members(group: str = "", reason: str = Query(min_length=5, max_length=200),
                     user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """Named list: admins only, a reason is required, and every access is audited."""
    db.add(AuditLog(actor_id=user.id, action="registry_members_viewed", target="registry",
                    detail={"group": group, "reason": reason}))
    q = select(DonorProfile).where(DonorProfile.rare_registry.is_(True))
    if group:
        q = q.where(DonorProfile.blood_group == group)
    out = []
    for p in db.scalars(q.limit(500)):
        u = db.get(User, p.user_id)
        gv = p.verified or bool(db.scalar(select(DonationRecord.id).where(
            DonationRecord.donor_id == p.user_id, DonationRecord.verification == "verified").limit(1)))
        out.append({"user_id": p.user_id, "name": u.full_name, "phone": mask_phone(u.phone), "group": p.blood_group,
                    "district": registry.district_of(db, p.lat, p.lon), "radius_km": p.rare_radius_km,
                    "emergency_only": p.rare_emergency_only, "group_verified": gv, "since": iso(p.rare_registry_since)})
    db.commit()
    return out


@router.post("/donors/{uid}/verify-group")
def verify_group(uid: str, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """Admin check of a donor's blood group (e.g. from a hospital card)."""
    p = db.get(DonorProfile, uid)
    if p is None:
        raise api_error(404, "NOT_FOUND")
    p.verified = True
    db.add(AuditLog(actor_id=user.id, action="verify_blood_group", target=f"user:{uid}", detail={"group": p.blood_group}))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ recurring plans
@router.get("/plans")
def plans(user: User = Depends(staff), db: Session = Depends(get_db)):
    out = []
    for p in db.scalars(select(RecurringPlan).order_by(RecurringPlan.created_at.desc()).limit(200)):
        members = db.scalar(select(func.count()).select_from(PoolMember).where(
            PoolMember.plan_id == p.id, PoolMember.status == "active")) or 0
        req = db.get(User, p.requester_id)
        out.append({"id": p.id, "requester": req.full_name if req else None, "blood_group": p.blood_group,
                    "units": p.units_per_cycle, "product": p.product_type, "interval_days": p.interval_days,
                    "status": p.status, "hospital": p.hospital.name_en, "members": members,
                    "flags": rec.abuse_flags(db, p), "created_at": iso(p.created_at),
                    "health": rec.pool_health(db, p, utcnow(), cycles=3)})
    by_status = dict(db.execute(select(RecurringPlan.status, func.count()).group_by(RecurringPlan.status)).all())
    return {"stats": by_status, "items": out}


class PlanModIn(BaseModel):
    action: str = Field(pattern="^(suspend|reactivate)$")
    note: str = Field(min_length=3, max_length=200)


@router.post("/plans/{pid}")
def moderate_plan(pid: str, body: PlanModIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    p = db.get(RecurringPlan, pid)
    if p is None:
        raise api_error(404, "NOT_FOUND")
    p.status = "suspended" if body.action == "suspend" else "active"
    p.updated_at = utcnow()
    db.add(AuditLog(actor_id=user.id, action=f"plan_{body.action}", target=f"plan:{pid}", detail={"note": body.note}))
    db.commit()
    return {"status": p.status}
