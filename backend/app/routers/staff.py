"""Hospital staff: a member asks to work for one hospital, an admin approves or rejects, and approved staff see
the requests at their own hospital. Asking gives no rights at all: the member stays a member until an admin
approves, and staff never get rights to edit hospitals, other users or site content."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, BloodRequest, Contribution, Hospital, StaffRequest, User, utcnow
from ..security import api_error, current_user, rate_limit, require_csrf, require_roles
from ..services.notify import notify
from ..services.requests import iso, public_request

router = APIRouter(prefix="/api", tags=["staff"], dependencies=[Depends(require_csrf)])
admin_only = require_roles("admin")
staff_only = require_roles("hospital_staff")
USABLE = ("imported", "suggested", "verified")  # a hospital someone can work at (not rejected / merged)
OPEN = ("open", "partially_matched", "matched", "escalated")


def hospital_brief(h: Hospital | None) -> dict | None:
    if h is None:
        return None
    return {"id": h.id, "name_en": h.name_en, "name_bn": h.name_bn, "district": h.district,
            "verification": h.verification, "is_active": h.is_active}


def request_out(s: StaffRequest, with_user: bool = False) -> dict:
    d = {"id": s.id, "status": s.status, "job_title": s.job_title, "note": s.note, "review_note": s.review_note,
         "created_at": iso(s.created_at), "reviewed_at": iso(s.reviewed_at), "hospital": hospital_brief(s.hospital)}
    if with_user:
        u = s.user
        d["user"] = {"id": u.id, "full_name": u.full_name, "email": u.email, "role": u.role}
    return d


def latest(db: Session, user_id: str) -> StaffRequest | None:
    """The open request if there is one, else the newest (requests made in the same second sort pending first)."""
    return db.scalar(select(StaffRequest).where(StaffRequest.user_id == user_id)
                     .order_by(case((StaffRequest.status == "pending", 0), else_=1), StaffRequest.created_at.desc())
                     .limit(1))


# ------------------------------------------------------------------ the member's side
@router.get("/staff/me")
def my_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = latest(db, user.id)
    return {"role": user.role,
            "hospital": hospital_brief(db.get(Hospital, user.hospital_id)) if user.role == "hospital_staff" else None,
            "request": request_out(s) if s else None,
            "can_apply": user.role == "member" and not (s and s.status == "pending")}


class StaffApply(BaseModel):
    hospital_id: str = Field(min_length=1, max_length=36)
    job_title: str = Field(min_length=2, max_length=80)
    note: str = Field(default="", max_length=300)


@router.post("/staff/request", dependencies=[Depends(rate_limit("staff_request", 5, 86400))])
def apply(body: StaffApply, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role == "hospital_staff":
        raise api_error(409, "ALREADY_STAFF")
    if user.role != "member":  # admins and volunteers would lose their own role
        raise api_error(409, "STAFF_ROLE_CONFLICT")
    s = latest(db, user.id)
    if s and s.status == "pending":
        raise api_error(409, "STAFF_REQUEST_PENDING")
    h = db.get(Hospital, body.hospital_id)
    if h is None or not h.is_active or h.verification not in USABLE:
        raise api_error(422, "UNKNOWN_HOSPITAL")
    s = StaffRequest(user_id=user.id, hospital_id=h.id, job_title=body.job_title.strip(), note=body.note.strip())
    db.add(s)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="staff_request", target=f"staff_request:{s.id}",
                    detail={"hospital": h.id}))
    for (aid,) in db.execute(select(User.id).where(User.role == "admin", User.is_active.is_(True))):
        notify(db, aid, "STAFF_REQUEST_NEW", None, name=user.full_name, hospital=h.name_en)
    db.commit()
    return request_out(s)


@router.post("/staff/request/cancel")
def cancel(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = latest(db, user.id)
    if s is None or s.status != "pending":
        raise api_error(409, "NO_PENDING_STAFF_REQUEST")
    s.status = "cancelled"
    db.add(AuditLog(actor_id=user.id, action="staff_request_cancel", target=f"staff_request:{s.id}"))
    db.commit()
    return request_out(s)


# ------------------------------------------------------------------ approved staff
@router.get("/staff/requests")
def at_my_hospital(show: str = Query("open", pattern="^(open|all)$"), limit: int = Query(30, ge=1, le=50),
                   user: User = Depends(staff_only), db: Session = Depends(get_db)):
    """Blood requests at the staff member's own hospital, soonest deadline first."""
    if not user.hospital_id:
        raise api_error(409, "HOSPITAL_REQUIRED_FOR_STAFF")
    stmt = select(BloodRequest).where(BloodRequest.hospital_id == user.hospital_id)
    if show == "open":
        stmt = stmt.where(BloodRequest.status.in_(OPEN), BloodRequest.deadline > utcnow())
        stmt = stmt.order_by(BloodRequest.deadline)
    else:
        stmt = stmt.order_by(BloodRequest.created_at.desc())
    rows = db.scalars(stmt.limit(limit)).all()
    waiting = dict(db.execute(select(Contribution.request_id, func.count()).where(
        Contribution.request_id.in_([r.id for r in rows]), Contribution.status == "pending")
        .group_by(Contribution.request_id)).all()) if rows else {}
    return {"hospital": hospital_brief(db.get(Hospital, user.hospital_id)),
            "items": [public_request(r) | {"pledges_to_confirm": waiting.get(r.id, 0), "verified": r.verified}
                      for r in rows]}


# ------------------------------------------------------------------ admin review
@router.get("/admin/staff-requests")
def list_requests(status: str = Query("pending", pattern="^(pending|approved|rejected|cancelled|all)$"),
                  _: User = Depends(admin_only), db: Session = Depends(get_db)):
    stmt = select(StaffRequest)
    if status != "all":
        stmt = stmt.where(StaffRequest.status == status)
    return [request_out(s, with_user=True) for s in db.scalars(stmt.order_by(StaffRequest.created_at.desc()).limit(100))]


class StaffDecision(BaseModel):
    note: str = Field(default="", max_length=200)


def pending_or_404(db: Session, sid: str) -> StaffRequest:
    s = db.get(StaffRequest, sid)
    if s is None:
        raise api_error(404, "NOT_FOUND")
    if s.status != "pending":
        raise api_error(409, "STAFF_REQUEST_DECIDED")
    return s


@router.post("/admin/staff-requests/{sid}/approve")
def approve(sid: str, body: StaffDecision, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    s = pending_or_404(db, sid)
    u, h = s.user, s.hospital
    if u.role not in ("member", "hospital_staff"):
        raise api_error(409, "STAFF_ROLE_CONFLICT")
    if not h.is_active or h.verification not in USABLE:
        raise api_error(422, "UNKNOWN_HOSPITAL")
    before = {"role": u.role, "hospital_id": u.hospital_id}
    u.role, u.hospital_id = "hospital_staff", h.id
    s.status, s.review_note, s.reviewed_by, s.reviewed_at = "approved", body.note.strip(), admin.id, utcnow()
    db.add(AuditLog(actor_id=admin.id, action="staff_request_approve", target=f"user:{u.id}",
                    detail={"before": before, "after": {"role": u.role, "hospital_id": h.id}, "request": s.id}))
    notify(db, u.id, "STAFF_REQUEST_APPROVED", None, hospital=h.name_en, hospital_bn=h.name_bn or h.name_en)
    db.commit()
    return request_out(s, with_user=True)


@router.post("/admin/staff-requests/{sid}/reject")
def reject(sid: str, body: StaffDecision, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    s = pending_or_404(db, sid)
    s.status, s.review_note, s.reviewed_by, s.reviewed_at = "rejected", body.note.strip(), admin.id, utcnow()
    db.add(AuditLog(actor_id=admin.id, action="staff_request_reject", target=f"user:{s.user_id}",
                    detail={"request": s.id}))
    notify(db, s.user_id, "STAFF_REQUEST_REJECTED", None, hospital=s.hospital.name_en,
           hospital_bn=s.hospital.name_bn or s.hospital.name_en)
    db.commit()
    return request_out(s, with_user=True)
