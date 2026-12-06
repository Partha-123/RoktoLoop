"""Admin (and volunteer) tools. Every write is audited."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from roktoloop_core.contributions import Role

from ..db import get_db
from ..models import (
    AuditLog, BloodRequest, Contribution, ContributionEvent, DonorAlert, DonorProfile, Hospital, Notification, User,
    utcnow,
)
from ..security import api_error, mask_phone, require_csrf, require_roles
from ..services import policy as pol
from ..services.requests import iso, public_request
from .public import hospital_out
from .requests import funnel, service

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_csrf)])
admin_only = require_roles("admin")
staff = require_roles("admin", "volunteer")


@router.get("/overview")
def overview(user: User = Depends(staff), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=30)
    by_status = dict(db.execute(select(BloodRequest.status, func.count()).group_by(BloodRequest.status)).all())
    return {
        "users": db.scalar(select(func.count()).select_from(User)),
        "donors": db.scalar(select(func.count()).select_from(DonorProfile)),
        "hospitals": db.scalar(select(func.count()).select_from(Hospital)),
        "requests_by_status": by_status,
        "needs_review": db.scalar(select(func.count()).select_from(BloodRequest).where(
            BloodRequest.review_state == "needs_review")),
        "alerts_30d": db.scalar(select(func.count()).select_from(DonorAlert).where(DonorAlert.sent_at >= since)),
        "bags_confirmed_30d": db.scalar(select(func.coalesce(func.sum(Contribution.units), 0)).where(
            Contribution.status.in_(("confirmed", "completed")), Contribution.created_at >= since)),
        "notifications_undelivered": db.scalar(select(func.count()).select_from(Notification).where(
            Notification.dispatched_at.is_(None))),
    }


@router.get("/requests")
def requests(review: str = "", status: str = "", limit: int = Query(50, le=200),
             user: User = Depends(staff), db: Session = Depends(get_db)):
    stmt = select(BloodRequest)
    if review:
        stmt = stmt.where(BloodRequest.review_state == review)
    if status:
        stmt = stmt.where(BloodRequest.status == status)
    return [{**public_request(r), "risk_level": r.risk_level, "risk_reasons": r.risk_reasons,
             "duplicate_of": r.duplicate_of, "review_state": r.review_state, "qdpa_reason": r.qdpa_reason,
             "waves_sent": r.waves_sent, "requester": r.requester.full_name, "phone": mask_phone(r.contact_phone)}
            for r in db.scalars(stmt.order_by(BloodRequest.created_at.desc()).limit(limit))]


class ReviewIn(BaseModel):
    action: str = Field(pattern="^(clear|verify|cancel)$")
    note: str = Field(default="", max_length=200)


@router.post("/requests/{rid}/review")
def review(rid: str, body: ReviewIn, user: User = Depends(staff), db: Session = Depends(get_db)):
    """Humans decide. 'cancel' is admin-only and notifies active donors."""
    r = db.get(BloodRequest, rid)
    if r is None:
        raise api_error(404, "NOT_FOUND")
    if body.action == "cancel":
        if user.role != "admin":
            raise api_error(403, "FORBIDDEN")
        service(db).close_request(request_id=rid, actor=user, role=Role.ADMIN, now=utcnow(), cancel=True)
    else:
        r.review_state = "cleared"
        if body.action == "verify":
            r.verified, r.verified_by = True, user.id
    db.add(AuditLog(actor_id=user.id, action=f"review_{body.action}", target=f"request:{rid}",
                    detail={"note": body.note}))
    db.commit()
    return {"ok": True}


@router.get("/requests/{rid}/fulfilment")
def fulfilment(rid: str, user: User = Depends(staff), db: Session = Depends(get_db)):
    r = db.get(BloodRequest, rid)
    if r is None:
        raise api_error(404, "NOT_FOUND")
    svc = service(db)
    from ..services.contributions import progress_of
    p = progress_of(db, r, svc.policy)
    rows = db.scalars(select(Contribution).where(Contribution.request_id == rid).order_by(Contribution.created_at)).all()
    return {
        "request": public_request(r), "request_status": r.status, "progress": p.as_dict(), "funnel": funnel(db, rid),
        "counter_drift": (r.confirmed_units, r.pending_units, r.completed_units) != (p.confirmed, p.pending, p.completed),
        "donors": len({c.donor_id for c in rows}),
        "cancelled_units": sum(c.units for c in rows if c.status in ("cancelled", "rejected", "expired")),
        "contributions": [{"id": c.id, "donor_id": c.donor_id, "donor": c.donor.full_name,
                           "phone": mask_phone(c.donor.phone), "units": c.units, "status": c.status,
                           "reason": c.status_reason, "created_at": iso(c.created_at)} for c in rows],
        "history": [{"action": e.action, "actor_role": e.actor_role, "from": e.from_status, "to": e.to_status,
                     "units_before": e.units_before, "units_after": e.units_after, "note": e.note, "at": iso(e.at)}
                    for e in db.scalars(select(ContributionEvent).where(ContributionEvent.request_id == rid)
                                        .order_by(ContributionEvent.id))],
    }


@router.post("/requests/{rid}/recalculate")
def recalculate(rid: str, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    out = service(db).recalculate(request_id=rid, admin=user, now=utcnow())
    db.commit()
    return out


@router.get("/users")
def users(q: str = "", role: str = "", user: User = Depends(admin_only), db: Session = Depends(get_db)):
    stmt = select(User)
    if q:
        stmt = stmt.where(or_(User.full_name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    if role:
        stmt = stmt.where(User.role == role)
    rows = db.scalars(stmt.order_by(User.created_at.desc()).limit(200)).all()
    ids = {u.hospital_id for u in rows if u.hospital_id}
    names = dict(db.execute(select(Hospital.id, Hospital.name_en).where(Hospital.id.in_(ids))).all()) if ids else {}
    return [{"id": u.id, "full_name": u.full_name, "email": u.email, "phone": mask_phone(u.phone), "role": u.role,
             "hospital_id": u.hospital_id,
             "hospital_name": names.get(u.hospital_id), "profession": u.profession,
             "is_active": u.is_active, "is_demo": u.is_demo, "created_at": iso(u.created_at),
             "is_donor": u.donor is not None} for u in rows]


class UserPatch(BaseModel):
    role: str | None = Field(default=None, pattern="^(member|hospital_staff|volunteer|admin)$")
    is_active: bool | None = None
    hospital_id: str | None = None


@router.patch("/users/{uid}")
def patch_user(uid: str, body: UserPatch, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None:
        raise api_error(404, "NOT_FOUND")
    if u.id == user.id and (body.role not in (None, "admin") or body.is_active is False):
        raise api_error(409, "CANNOT_DEMOTE_SELF")
    before = {"role": u.role, "is_active": u.is_active, "hospital_id": u.hospital_id}
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.hospital_id is not None:
        if body.hospital_id and db.get(Hospital, body.hospital_id) is None:
            raise api_error(422, "UNKNOWN_HOSPITAL")
        u.hospital_id = body.hospital_id or None
    if u.role == "hospital_staff" and not u.hospital_id:
        raise api_error(422, "HOSPITAL_REQUIRED_FOR_STAFF")
    db.add(AuditLog(actor_id=user.id, action="update_user", target=f"user:{uid}",
                    detail={"before": before, "after": body.model_dump(exclude_none=True)}))
    db.commit()
    return {"ok": True}


class HospitalIn(BaseModel):
    name_en: str = Field(min_length=3, max_length=200)
    name_bn: str = Field(default="", max_length=200)
    area: str = Field(default="", max_length=120)
    district: str = Field(default="", max_length=80)
    address: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=40)
    lat: float = Field(ge=20.5, le=26.7)
    lon: float = Field(ge=88.0, le=92.7)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    has_blood_bank: bool = False
    verified: bool = False


@router.post("/hospitals")
def add_hospital(body: HospitalIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    from ..services.directory import refresh_key
    h = Hospital(**body.model_dump(), source="admin", verification="verified" if body.verified else "imported")
    refresh_key(h)
    db.add(h)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="add_hospital", target=f"hospital:{h.id}"))
    db.commit()
    return hospital_out(h)


@router.patch("/hospitals/{hid}")
def edit_hospital(hid: str, body: HospitalIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    h = db.get(Hospital, hid)
    if h is None:
        raise api_error(404, "NOT_FOUND")
    for k, v in body.model_dump().items():
        setattr(h, k, v)
    from ..services.directory import refresh_key
    if h.verification in ("imported", "suggested", "verified"):
        h.verification = "verified" if h.verified else ("imported" if h.verification == "verified" else h.verification)
    refresh_key(h)
    h.updated_at = utcnow()
    db.add(AuditLog(actor_id=user.id, action="edit_hospital", target=f"hospital:{hid}"))
    db.commit()
    return hospital_out(h)


@router.get("/policy")
def get_policy(user: User = Depends(staff), db: Session = Depends(get_db)):
    return {"values": pol.load(db), "defaults": pol.defaults(),
            "limits": {k: list(v) for k, v in pol.NUMERIC_LIMITS.items()}}


@router.patch("/policy")
def set_policy(changes: dict, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    try:
        values = pol.save(db, changes)
    except ValueError as e:
        raise api_error(422, "INVALID_POLICY", message=str(e))
    db.add(AuditLog(actor_id=user.id, action="update_policy", target="policy", detail=changes))
    db.commit()
    return {"values": values}


@router.get("/audit")
def audit(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"actor_id": a.actor_id, "action": a.action, "target": a.target, "detail": a.detail, "at": iso(a.at)}
            for a in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(200))]
