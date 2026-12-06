"""Hospital staff and professions.

* A member asks to work for one hospital and attaches a photo of their staff ID card; an admin approves or
  rejects. Asking gives no rights at all, and staff never get rights to edit hospitals, other users or site
  content.
* The profession on a profile is set only by admins: directly, or by approving the user's request.
* An ID card can be read only by the person who sent it and by admins; every admin view is audited. The user
  can't delete it: they ask, and only an admin's approval removes it.
* Signing up as hospital staff (auth.register) needs the ID card too; without it no account is created.
"""
from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, BloodRequest, Contribution, Hospital, StaffRequest, User, utcnow
from ..security import api_error, current_user, rate_limit, require_csrf, require_roles
from ..services.notify import notify
from ..services.requests import iso, public_request
from .profile import sniff

router = APIRouter(prefix="/api", tags=["staff"], dependencies=[Depends(require_csrf)])
admin_only = require_roles("admin")
staff_only = require_roles("hospital_staff")
USABLE = ("imported", "suggested", "verified")  # a hospital someone can work at (not rejected / merged)
OPEN = ("open", "partially_matched", "matched", "escalated")
ID_CARD_MAX = 700_000  # bytes; the app shrinks the picture to at most 1600 px before sending


def hospital_brief(h: Hospital | None) -> dict | None:
    if h is None:
        return None
    return {"id": h.id, "name_en": h.name_en, "name_bn": h.name_bn, "district": h.district,
            "verification": h.verification, "is_active": h.is_active}


def request_out(s: StaffRequest, with_user: bool = False) -> dict:
    d = {"id": s.id, "kind": s.kind, "status": s.status, "job_title": s.job_title, "note": s.note,
         "review_note": s.review_note, "created_at": iso(s.created_at), "reviewed_at": iso(s.reviewed_at),
         "hospital": hospital_brief(s.hospital), "has_id_card": bool(s.id_card_type)}
    if with_user:
        u = s.user
        d["user"] = {"id": u.id, "full_name": u.full_name, "email": u.email, "role": u.role, "profession": u.profession}
    return d


def latest(db: Session, user_id: str, kind: str) -> StaffRequest | None:
    """The open request of that kind if there is one, else the newest (same-second requests: pending first)."""
    return db.scalar(select(StaffRequest).where(StaffRequest.user_id == user_id, StaffRequest.kind == kind)
                     .order_by(case((StaffRequest.status == "pending", 0), else_=1), StaffRequest.created_at.desc())
                     .limit(1))


def id_card_bytes(data: str) -> tuple[bytes, str]:
    if not data:
        raise api_error(422, "ID_CARD_REQUIRED")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise api_error(422, "ID_CARD_INVALID")
    kind = sniff(raw)
    if kind is None or len(raw) > ID_CARD_MAX:
        raise api_error(422, "ID_CARD_INVALID")
    # Camera pictures carry the GPS position; the app re-encodes them, so anything with metadata is refused.
    if b"Exif\x00\x00" in raw or b"eXIf" in raw or b"EXIF" in raw or b"http://ns.adobe.com/xap" in raw:
        raise api_error(422, "PHOTO_HAS_METADATA")
    return raw, kind


def tell_admins(db: Session, kind: str, **payload) -> None:
    for (aid,) in db.execute(select(User.id).where(User.role == "admin", User.is_active.is_(True))):
        notify(db, aid, kind, None, **payload)


def usable_hospital(db: Session, hid: str) -> Hospital:
    h = db.get(Hospital, hid)
    if h is None or not h.is_active or h.verification not in USABLE:
        raise api_error(422, "UNKNOWN_HOSPITAL")
    return h


def card_holder(db: Session, user_id: str) -> StaffRequest | None:
    """The user's newest request that still holds an ID card picture."""
    return db.scalar(select(StaffRequest).where(StaffRequest.user_id == user_id, StaffRequest.id_card_type != "")
                     .order_by(StaffRequest.created_at.desc()).limit(1))


def create_join_request(db: Session, user: User, body, card: tuple[bytes, str]) -> StaffRequest:
    """Used by the staff page and by sign-up. `body` has hospital_id or new_hospital, job_title, note."""
    from ..services import directory
    if getattr(body, "hospital_id", None):
        h = usable_hospital(db, body.hospital_id)
    else:
        n = body.new_hospital
        h = directory.suggest(db, user=user, name=n.name, name_bn=n.name_bn, district=n.district, lat=n.lat,
                              lon=n.lon, now=utcnow())
    raw, ctype = card
    s = StaffRequest(kind="join", user_id=user.id, hospital_id=h.id, job_title=body.job_title.strip(),
                     note=body.note.strip(), id_card=raw, id_card_type=ctype)
    db.add(s)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="staff_request", target=f"staff_request:{s.id}",
                    detail={"hospital": h.id}))
    tell_admins(db, "STAFF_REQUEST_NEW", name=user.full_name, hospital=h.name_en)
    return s


# ------------------------------------------------------------------ the user's side
@router.get("/staff/me")
def my_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = latest(db, user.id, "join")
    p = latest(db, user.id, "profession")
    r = latest(db, user.id, "card_removal")
    card = card_holder(db, user.id)
    return {"role": user.role, "profession": user.profession,
            "hospital": hospital_brief(db.get(Hospital, user.hospital_id)) if user.role == "hospital_staff" else None,
            "request": request_out(s) if s else None,
            "profession_request": request_out(p) if p else None,
            "id_card_request_id": card.id if card else None,
            "removal_request": request_out(r) if r else None,
            "can_apply": user.role == "member" and not (s and s.status == "pending")}


class StaffApply(BaseModel):
    hospital_id: str = Field(min_length=1, max_length=36)
    job_title: str = Field(min_length=2, max_length=80)
    note: str = Field(default="", max_length=300)
    id_card: str = Field(default="", max_length=ID_CARD_MAX * 4 // 3 + 100)  # base64, no data: prefix


@router.post("/staff/request", dependencies=[Depends(rate_limit("staff_request", 5, 86400))])
def apply(body: StaffApply, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role == "hospital_staff":
        raise api_error(409, "ALREADY_STAFF")
    if user.role != "member":  # admins and volunteers would lose their own role
        raise api_error(409, "STAFF_ROLE_CONFLICT")
    s = latest(db, user.id, "join")
    if s and s.status == "pending":
        raise api_error(409, "STAFF_REQUEST_PENDING")
    usable_hospital(db, body.hospital_id)
    s = create_join_request(db, user, body, id_card_bytes(body.id_card))
    db.commit()
    return request_out(s)


class CardIn(BaseModel):
    id_card: str = Field(default="", max_length=ID_CARD_MAX * 4 // 3 + 100)


@router.post("/staff/id-card", dependencies=[Depends(rate_limit("id_card_add", 5, 86400))])
def add_card(body: CardIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Add an ID card when there is none (staff who were approved earlier, or a request sent without one).
    It can't replace a card: once added, only an admin can remove it."""
    if card_holder(db, user.id) is not None:
        raise api_error(409, "ID_CARD_EXISTS")
    raw, ctype = id_card_bytes(body.id_card)
    s = db.scalar(select(StaffRequest).where(StaffRequest.user_id == user.id, StaffRequest.kind == "join",
                                             StaffRequest.status.in_(("pending", "approved")))
                  .order_by(case((StaffRequest.status == "pending", 0), else_=1), StaffRequest.created_at.desc()).limit(1))
    if s is None:
        if user.role != "hospital_staff" or not user.hospital_id:
            raise api_error(409, "NO_STAFF_REQUEST")
        # Staff whose role an admin gave directly: keep the card with a record of that role.
        s = StaffRequest(kind="join", status="approved", user_id=user.id, hospital_id=user.hospital_id,
                         job_title=(user.profession or "")[:80], note="ID card added after the staff role was given")
        db.add(s)
    s.id_card, s.id_card_type = raw, ctype
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="id_card_added", target=f"staff_request:{s.id}"))
    db.commit()
    return request_out(s)


class RemovalAsk(BaseModel):
    note: str = Field(min_length=3, max_length=300)  # why it should be removed


@router.post("/staff/id-card/removal", dependencies=[Depends(rate_limit("card_removal", 5, 86400))])
def ask_removal(body: RemovalAsk, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Users can't delete their ID card picture themselves; they ask, and an admin decides."""
    if card_holder(db, user.id) is None:
        raise api_error(409, "NO_ID_CARD")
    r = latest(db, user.id, "card_removal")
    if r and r.status == "pending":
        raise api_error(409, "ID_CARD_REMOVAL_PENDING")
    r = StaffRequest(kind="card_removal", user_id=user.id, hospital_id=user.hospital_id, job_title="",
                     note=body.note.strip())
    db.add(r)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="id_card_removal_request", target=f"staff_request:{r.id}"))
    tell_admins(db, "ID_CARD_REMOVAL_NEW", name=user.full_name)
    db.commit()
    return request_out(r)


class ProfessionAsk(BaseModel):
    profession: str = Field(min_length=2, max_length=80)
    note: str = Field(default="", max_length=300)


@router.post("/staff/profession", dependencies=[Depends(rate_limit("profession_request", 5, 86400))])
def ask_profession(body: ProfessionAsk, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Ask an admin to change the profession on your profile. Nothing changes until an admin approves."""
    p = latest(db, user.id, "profession")
    if p and p.status == "pending":
        raise api_error(409, "PROFESSION_REQUEST_PENDING")
    new = body.profession.strip()
    if new == user.profession:
        raise api_error(422, "PROFESSION_UNCHANGED")
    p = StaffRequest(kind="profession", user_id=user.id, hospital_id=user.hospital_id, job_title=new,
                     note=body.note.strip())
    db.add(p)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="profession_request", target=f"staff_request:{p.id}"))
    tell_admins(db, "PROFESSION_REQUEST_NEW", name=user.full_name, profession=new)
    db.commit()
    return request_out(p)


@router.post("/staff/request/cancel")
def cancel(kind: str = Query("join", pattern="^(join|profession|card_removal)$"), user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    s = latest(db, user.id, kind)
    if s is None or s.status != "pending":
        raise api_error(409, "NO_PENDING_STAFF_REQUEST")
    s.status = "cancelled"
    db.add(AuditLog(actor_id=user.id, action="staff_request_cancel", target=f"staff_request:{s.id}"))
    db.commit()
    return request_out(s)


@router.get("/staff/requests/{sid}/id-card")
def id_card(sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Only the person who sent it, and admins. Never cached; every admin view goes to the audit log."""
    s = db.get(StaffRequest, sid)
    if s is None or not s.id_card_type or not (s.user_id == user.id or user.role == "admin"):
        raise api_error(404, "NOT_FOUND")  # same answer whether it exists or not
    if s.user_id != user.id:
        db.add(AuditLog(actor_id=user.id, action="view_id_card", target=f"user:{s.user_id}",
                        detail={"request": s.id}))
        db.commit()
    return Response(s.id_card, media_type=s.id_card_type, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'", "X-Robots-Tag": "noindex"})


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
    out = []
    for s in db.scalars(stmt.order_by(StaffRequest.created_at.desc()).limit(100)):
        d = request_out(s, with_user=True)
        if s.kind == "card_removal":
            card = card_holder(db, s.user_id)
            d["card_request_id"] = card.id if card else None
        out.append(d)
    return out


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
    u = s.user
    before = {"role": u.role, "hospital_id": u.hospital_id, "profession": u.profession}
    if s.kind == "profession":
        u.profession = s.job_title
        action, kind, extra = "profession_approve", "PROFESSION_APPROVED", {"profession": s.job_title}
    elif s.kind == "card_removal":
        for old in db.scalars(select(StaffRequest).where(StaffRequest.user_id == u.id, StaffRequest.id_card_type != "")):
            old.id_card, old.id_card_type = None, ""
        action, kind, extra = "id_card_removed", "ID_CARD_REMOVED", {}
    else:
        h = s.hospital
        if not s.id_card_type:
            raise api_error(409, "ID_CARD_REQUIRED")  # asked before ID cards were required
        if u.role not in ("member", "hospital_staff"):
            raise api_error(409, "STAFF_ROLE_CONFLICT")
        if h is None or not h.is_active or h.verification not in USABLE:
            raise api_error(422, "UNKNOWN_HOSPITAL")
        u.role, u.hospital_id, u.profession = "hospital_staff", h.id, s.job_title
        action, kind, extra = "staff_request_approve", "STAFF_REQUEST_APPROVED", {
            "hospital": h.name_en, "hospital_bn": h.name_bn or h.name_en}
    s.status, s.review_note, s.reviewed_by, s.reviewed_at = "approved", body.note.strip(), admin.id, utcnow()
    db.add(AuditLog(actor_id=admin.id, action=action, target=f"user:{u.id}",
                    detail={"before": before, "after": {"role": u.role, "hospital_id": u.hospital_id,
                                                        "profession": u.profession}, "request": s.id}))
    notify(db, u.id, kind, None, **extra)
    db.commit()
    return request_out(s, with_user=True)


@router.post("/admin/staff-requests/{sid}/reject")
def reject(sid: str, body: StaffDecision, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    s = pending_or_404(db, sid)
    s.status, s.review_note, s.reviewed_by, s.reviewed_at = "rejected", body.note.strip(), admin.id, utcnow()
    action = {"profession": "profession_reject", "card_removal": "id_card_removal_reject"}.get(s.kind, "staff_request_reject")
    db.add(AuditLog(actor_id=admin.id, action=action, target=f"user:{s.user_id}", detail={"request": s.id}))
    if s.kind == "profession":
        notify(db, s.user_id, "PROFESSION_REJECTED", None, profession=s.job_title)
    elif s.kind == "card_removal":
        notify(db, s.user_id, "ID_CARD_REMOVAL_REJECTED", None)
    else:
        notify(db, s.user_id, "STAFF_REQUEST_REJECTED", None, hospital=s.hospital.name_en,
               hospital_bn=s.hospital.name_bn or s.hospital.name_en)
    db.commit()
    return request_out(s, with_user=True)
