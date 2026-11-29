"""Blood requests and multi-donor contributions."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from roktoloop_core.blood import EligibilityRules
from roktoloop_core.contributions import ContributionStatus as CS, Role

from ..db import get_db
from ..models import AuditLog, BloodRequest, Contribution, DonorAlert, DonorProfile, User, utcnow
from ..security import api_error, current_user, optional_user, rate_limit, require_csrf
from ..services import eligibility as elig
from ..services import policy as pol
from ..services.contributions import OPEN, ContributionService, lock_request, progress_of
from ..services.requests import create_request, extract, iso, public_request

router = APIRouter(prefix="/api", tags=["requests"], dependencies=[Depends(require_csrf)])


def service(db: Session) -> ContributionService:
    p = pol.load(db)
    return ContributionService(db, pol.contribution_policy(p),
                               EligibilityRules(min_interval_days=int(p["eligibility_interval_days"])))


def now() -> datetime:
    return utcnow()


# ------------------------------------------------------------------ AI-1
class ExtractIn(BaseModel):
    text: str = Field(min_length=3, max_length=1000)


@router.post("/requests/extract", dependencies=[Depends(rate_limit("extract", 30, 600))])
def extract_request(body: ExtractIn, db: Session = Depends(get_db)):
    return extract(db, body.text, now())


# ------------------------------------------------------------------ create / list / detail
class RequestIn(BaseModel):
    blood_group: str
    units: int = Field(ge=1, le=10)
    hospital_id: str
    deadline: datetime  # ISO 8601; client sends UTC (with Z)
    urgency: str = Field(default="urgent", pattern="^(normal|urgent|critical)$")
    contact_phone: str
    note: str = Field(default="", max_length=300)
    source_text: str = Field(default="", max_length=1000)
    language: str = Field(default="", max_length=10)
    confirm_not_duplicate: bool = False
    product_type: str = Field(default="whole_blood", max_length=20)


@router.post("/requests", dependencies=[Depends(rate_limit("create_request", 6, 3600))])
def create(body: RequestIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    dl = body.deadline.replace(tzinfo=None) if body.deadline.tzinfo is None else \
        (body.deadline - body.deadline.utcoffset()).replace(tzinfo=None)
    req = create_request(db, user=user, blood_group=body.blood_group, units=body.units, hospital_id=body.hospital_id,
                         deadline=dl, urgency=body.urgency, contact_phone=body.contact_phone, note=body.note,
                         source_text=body.source_text, language=body.language, now=now(),
                         confirm_not_duplicate=body.confirm_not_duplicate, product_type=body.product_type)
    db.commit()
    from ..services.tick import after_create
    after_create()
    return {**public_request(req), "risk_level": req.risk_level, "review_state": req.review_state}


@router.get("/requests")
def list_open(blood_group: str = "", district: str = "", limit: int = Query(30, le=100),
              db: Session = Depends(get_db)):
    # Recurring-patient cycles are 'restricted': never listed publicly.
    stmt = select(BloodRequest).where(BloodRequest.status.in_(("open", "partially_matched", "escalated")),
                                      BloodRequest.deadline > now(), BloodRequest.visibility == "public")
    if blood_group:
        stmt = stmt.where(BloodRequest.blood_group == blood_group)
    out = [public_request(r) for r in db.scalars(stmt.order_by(BloodRequest.deadline).limit(limit))]
    if district:
        out = [r for r in out if r["hospital"]["district"].lower() == district.lower()]
    return out


@router.get("/requests/{rid}")
def detail(rid: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    r = db.get(BloodRequest, rid)
    if r is None or not can_see(db, r, user):
        raise api_error(404, "NOT_FOUND")
    svc = service(db)
    d = public_request(r)
    d["progress"] = progress_of(db, r, svc.policy).as_dict()
    d["viewer"] = {"is_requester": False, "can_contribute": False, "reason": "AUTH_REQUIRED", "contribution": None,
                   "can_verify": False, "alert_id": None}
    if user:
        v = d["viewer"]
        v["is_requester"] = r.requester_id == user.id
        v["can_verify"] = user.role in ("admin", "volunteer") or (user.role == "hospital_staff"
                                                                  and user.hospital_id == r.hospital_id)
        mine = db.scalar(select(Contribution).where(Contribution.request_id == r.id, Contribution.donor_id == user.id)
                         .order_by(Contribution.created_at.desc()))
        if mine:
            v["contribution"] = {"id": mine.id, "units": mine.units, "status": mine.status,
                                 "actions": svc.donor_actions(mine.status)}
        alert = db.scalar(select(DonorAlert).where(DonorAlert.request_id == r.id, DonorAlert.donor_id == user.id))
        v["alert_id"] = alert.id if alert else None
        prof = db.get(DonorProfile, user.id)
        reason = None
        if v["is_requester"]:
            reason = "CONTRIB_OWN_REQUEST"
        elif r.status not in OPEN or r.deadline <= now():
            reason = "REQUEST_CLOSED"
        elif prof is None:
            reason = "CONTRIB_NO_DONOR_PROFILE"
        elif prof.blood_group not in elig.donor_groups_for(db, r.blood_group, r.product_type):
            reason = "CONTRIB_INCOMPATIBLE_GROUP"
        elif (chk := elig.check_donor(db, prof, r.product_type))[1] == "PRODUCT_NOT_OPTED_IN":
            reason = "CONTRIB_PRODUCT_NOT_OPTED_IN"
        elif not chk[0]:
            reason = "CONTRIB_DONOR_IN_COOLDOWN"
            v["next_eligible"] = chk[2].next_eligible.isoformat() if chk[2].next_eligible else None
            v["days_left"] = chk[2].days_left
        elif mine and mine.status in ("pending", "confirmed"):
            reason = "CONTRIB_DUPLICATE"
        elif d["progress"]["open_capacity"] <= 0:
            reason = "CONTRIB_REQUEST_FULLY_COMMITTED"
        v["can_contribute"], v["reason"] = reason is None, reason
        if v["is_requester"] or v["can_verify"]:
            d["contact_phone"] = r.contact_phone
    return d


def can_see(db: Session, r: BloodRequest, user: User | None) -> bool:
    """Public requests: anyone. Recurring-plan cycles: the requester, staff,
    that hospital's staff, alerted donors, pool members and contributors only."""
    if r.visibility == "public":
        return True
    if user is None:
        return False
    if r.requester_id == user.id or user.role in ("admin", "volunteer"):
        return True
    if user.role == "hospital_staff" and user.hospital_id == r.hospital_id:
        return True
    from ..models import PoolMember
    if r.plan_id and db.get(PoolMember, (r.plan_id, user.id)) is not None:
        return True
    return bool(db.scalar(select(DonorAlert.id).where(DonorAlert.request_id == r.id, DonorAlert.donor_id == user.id))
                or db.scalar(select(Contribution.id).where(Contribution.request_id == r.id,
                                                           Contribution.donor_id == user.id)))


@router.get("/me/requests")
def my_requests(user: User = Depends(current_user), db: Session = Depends(get_db)):
    svc = service(db)
    out = []
    for r in db.scalars(select(BloodRequest).where(BloodRequest.requester_id == user.id)
                        .order_by(BloodRequest.created_at.desc())).all():
        out.append({**public_request(r), "progress": progress_of(db, r, svc.policy).as_dict(),
                    "funnel": funnel(db, r.id), "review_state": r.review_state, "qdpa_reason": r.qdpa_reason})
    return out


def funnel(db: Session, rid: str) -> dict:
    alerts = db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid)).all()
    return {"alerted": len(alerts), "delivered": sum(1 for a in alerts if a.delivered_at),
            "viewed": sum(1 for a in alerts if a.viewed_at),
            "interested": sum(1 for a in alerts if a.state == "interested"),
            "unavailable": sum(1 for a in alerts if a.state == "unavailable"),
            # Every donor with a live or completed pledge, whether they came from an alert or found the request.
            "committed": db.scalar(select(func.count(func.distinct(Contribution.donor_id))).where(
                Contribution.request_id == rid, Contribution.status.in_(("pending", "confirmed", "completed")))) or 0,
            "waves": max((a.wave for a in alerts), default=0)}


@router.post("/requests/{rid}/cancel")
def cancel(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    role = Role.ADMIN if user.role == "admin" else Role.REQUESTER
    out = service(db).close_request(request_id=rid, actor=user, role=role, now=now(), cancel=True)
    db.commit()
    return out


@router.post("/requests/{rid}/verify")
def verify(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = lock_request(db, rid)
    if not (user.role in ("admin", "volunteer") or (user.role == "hospital_staff" and user.hospital_id == r.hospital_id)):
        raise api_error(403, "FORBIDDEN")
    r.verified, r.verified_by = True, user.id
    if r.review_state == "needs_review":
        r.review_state = "cleared"
    db.add(AuditLog(actor_id=user.id, action="verify_request", target=f"request:{rid}"))
    db.commit()
    return {"verified": True}


# ------------------------------------------------------------------ contributions
class ContributeIn(BaseModel):
    units: int
    allow_adjust: bool = False


@router.post("/requests/{rid}/contributions", dependencies=[Depends(rate_limit("contribute", 20, 600))])
def contribute(rid: str, body: ContributeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = service(db).submit(request_id=rid, donor=user, units=body.units, now=now(), allow_adjust=body.allow_adjust)
    db.commit()
    return out


class UnitsIn(BaseModel):
    units: int


@router.patch("/contributions/{cid}")
def change_units(cid: str, body: UnitsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = service(db).change_units(contribution_id=cid, donor=user, units=body.units, now=now())
    db.commit()
    return out


class StatusIn(BaseModel):
    to: CS
    reason: str | None = Field(default=None, max_length=200)
    as_role: Role | None = None  # which hat the actor wears for this action


@router.post("/contributions/{cid}/status", dependencies=[Depends(rate_limit("contrib_status", 60, 3600))])
def change_status(cid: str, body: StatusIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(Contribution, cid)
    if c is None:
        raise api_error(404, "NOT_FOUND")
    role = body.as_role
    if role is None:
        if c.donor_id == user.id:
            role = Role.DONOR
        elif c.request.requester_id == user.id:
            role = Role.REQUESTER
        elif user.role == "hospital_staff":
            role = Role.HOSPITAL
        elif user.role == "admin":
            role = Role.ADMIN
        else:
            raise api_error(403, "CONTRIB_FORBIDDEN")
    if role is Role.SYSTEM:
        raise api_error(403, "CONTRIB_FORBIDDEN")
    out = service(db).transition(contribution_id=cid, actor=user, role=role, to=body.to, now=now(), reason=body.reason)
    db.commit()
    return out


@router.get("/requests/{rid}/contributions")
def request_contributions(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Requester / hospital staff of that hospital / admin. Phones only while the
    donor is actively committed (they consented by committing)."""
    r = db.get(BloodRequest, rid)
    if r is None:
        raise api_error(404, "NOT_FOUND")
    allowed = r.requester_id == user.id or user.role == "admin" or \
        (user.role == "hospital_staff" and user.hospital_id == r.hospital_id)
    if not allowed:
        raise api_error(403, "CONTRIB_FORBIDDEN")
    svc = service(db)
    rows = db.scalars(select(Contribution).where(Contribution.request_id == rid).order_by(Contribution.created_at)).all()
    return {
        "progress": progress_of(db, r, svc.policy).as_dict(),
        "funnel": funnel(db, rid),
        "contributions": [{
            "id": c.id, "donor": c.donor.full_name.split()[0], "units": c.units, "status": c.status,
            "phone": c.donor.phone if c.status in ("pending", "confirmed") else None,
            "responded_at": iso(c.created_at), "confirmed_at": iso(c.confirmed_at), "completed_at": iso(c.completed_at),
        } for c in rows],
    }


@router.get("/requests/{rid}/progress")
def progress(rid: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    r = db.get(BloodRequest, rid)
    if r is None or not can_see(db, r, user):
        raise api_error(404, "NOT_FOUND")
    p = progress_of(db, r, service(db).policy)
    return {"required": p.required, "confirmed": p.confirmed, "pending": p.pending, "remaining": p.remaining,
            "can_commit": p.open_capacity, "status": p.status.value, "request_status": r.status}
