"""Recurring-patient plans (requester side) and the scheduler trigger."""
from __future__ import annotations

import hmac
from datetime import date

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal, get_db
from ..models import AuditLog, BloodRequest, PlanCycle, PoolMember, RecurringPlan, User, utcnow
from ..security import api_error, current_user, rate_limit, require_csrf
from ..services import eligibility as elig
from ..services import recurring as rec
from ..services.contributions import progress_of
from ..services.requests import iso
from .requests import service

router = APIRouter(prefix="/api", tags=["plans"])


class PlanIn(BaseModel):
    blood_group: str
    units: int = Field(ge=1, le=4)
    product: str = "whole_blood"
    hospital_id: str
    interval_days: int = Field(ge=7, le=180)   # "set according to your doctor's advice"
    start_date: date
    end_date: date | None = None
    lead_days: int = Field(default=5, ge=1, le=10)
    patient_alias: str = Field(default="", max_length=40)
    condition_label: str = Field(default="", max_length=60)  # optional, never shown to donors
    instructions: str = Field(default="", max_length=300)
    contact_phone: str


def _own_plan(db: Session, pid: str, user: User) -> RecurringPlan:
    plan = db.get(RecurringPlan, pid)
    if plan is None or (plan.requester_id != user.id and user.role != "admin"):
        raise api_error(404, "PLAN_NOT_FOUND")
    return plan


def plan_out(db: Session, plan: RecurringPlan, full: bool = False) -> dict:
    names = elig.product_names(db)
    en, bn = names.get(plan.product_type, (plan.product_type, plan.product_type))
    d = {"id": plan.id, "patient_alias": plan.patient_alias, "blood_group": plan.blood_group,
         "units": plan.units_per_cycle, "product": plan.product_type, "product_en": en, "product_bn": bn,
         "interval_days": plan.interval_days, "start_date": plan.start_date.date().isoformat(),
         "end_date": plan.end_date.date().isoformat() if plan.end_date else None, "lead_days": plan.lead_days,
         "status": plan.status, "instructions": plan.instructions,
         "hospital": {"id": plan.hospital.id, "name_en": plan.hospital.name_en, "name_bn": plan.hospital.name_bn,
                      "district": plan.hospital.district}}
    if full:
        now = utcnow()
        d["condition_label"] = plan.condition_label
        d["contact_phone"] = plan.contact_phone
        d["invite_code"] = plan.invite_code
        d["health"] = rec.pool_health(db, plan, now)
        svc = service(db)
        cycles = []
        for c in db.scalars(select(PlanCycle).where(PlanCycle.plan_id == plan.id).order_by(PlanCycle.cycle_no.desc())
                            .limit(24)):
            r = db.get(BloodRequest, c.request_id) if c.request_id else None
            cycles.append({"cycle": c.cycle_no, "due": c.due_date.date().isoformat(), "state": c.state,
                           "request_id": c.request_id, "request_status": r.status if r else None,
                           "progress": progress_of(db, r, svc.policy).as_dict() if r else None})
        d["cycles"] = cycles
        donated = rec.plan_donations(db, plan.id)
        d["members"] = [{"name": db.get(User, m.donor_id).full_name.split()[0], "status": m.status,
                         "paused_until": iso(m.paused_until), "joined_at": iso(m.joined_at),
                         "verified_donations": donated.get(m.donor_id, 0), "member_id": m.donor_id}
                        for m in db.scalars(select(PoolMember).where(PoolMember.plan_id == plan.id,
                                                                     PoolMember.status != "left"))]
    return d


@router.post("/plans", dependencies=[Depends(require_csrf), Depends(rate_limit("plan_create", 5, 86400))])
def create(body: PlanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = rec.create_plan(db, user, blood_group=body.blood_group, units=body.units, product=body.product,
                           hospital_id=body.hospital_id, interval_days=body.interval_days, start=body.start_date,
                           end=body.end_date, lead_days=body.lead_days, alias=body.patient_alias,
                           condition=body.condition_label, instructions=body.instructions,
                           contact_phone=body.contact_phone, now=utcnow())
    db.commit()
    rec.generate_for_plan(db, plan.id, utcnow())  # first cycle may already be inside the lead time
    db.commit()
    return plan_out(db, plan, full=True)


@router.get("/plans", dependencies=[Depends(require_csrf)])
def mine(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [plan_out(db, p) for p in db.scalars(select(RecurringPlan).where(RecurringPlan.requester_id == user.id)
                                                 .order_by(RecurringPlan.created_at.desc()))]


@router.get("/plans/{pid}", dependencies=[Depends(require_csrf)])
def detail(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return plan_out(db, _own_plan(db, pid, user), full=True)


class PlanPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(active|paused|ended)$")
    instructions: str | None = Field(default=None, max_length=300)
    end_date: date | None = None


@router.patch("/plans/{pid}", dependencies=[Depends(require_csrf)])
def patch(pid: str, body: PlanPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = _own_plan(db, pid, user)
    if plan.status == "suspended" and user.role != "admin":
        raise api_error(409, "PLAN_SUSPENDED")
    if plan.status == "ended":
        raise api_error(409, "PLAN_ENDED")
    now = utcnow()
    if body.status:
        plan.status = body.status
    if body.instructions is not None:
        plan.instructions = body.instructions.strip()
    if body.end_date is not None:
        if body.end_date <= plan.start_date.date():
            raise api_error(422, "PLAN_END_BEFORE_START")
        plan.end_date = rec.as_day(body.end_date)
    plan.updated_at = now
    db.add(AuditLog(actor_id=user.id, action="plan_update", target=f"plan:{pid}",
                    detail=body.model_dump(exclude_none=True, mode="json")))
    db.commit()
    return plan_out(db, plan, full=True)


@router.post("/plans/{pid}/members/{donor_id}/remove", dependencies=[Depends(require_csrf)])
def remove_member(pid: str, donor_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = _own_plan(db, pid, user)
    m = db.get(PoolMember, (plan.id, donor_id))
    if m is None:
        raise api_error(404, "NOT_FOUND")
    m.status, m.updated_at = "left", utcnow()
    db.add(AuditLog(actor_id=user.id, action="pool_remove", target=f"plan:{pid}", detail={"donor": donor_id}))
    db.commit()
    return {"ok": True}


@router.post("/plans/{pid}/invite-code", dependencies=[Depends(require_csrf)])
def new_code(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Replace the invitation code (old links stop working)."""
    import secrets
    plan = _own_plan(db, pid, user)
    plan.invite_code = secrets.token_urlsafe(9)[:12]
    db.commit()
    return {"invite_code": plan.invite_code}


@router.get("/internal/tick")
@router.post("/internal/tick")
def tick(authorization: str = Header(default=""), x_cron_secret: str = Header(default="")):
    """One pass of the background worker, for hosts without a long-running process."""
    given = authorization[7:] if authorization.startswith("Bearer ") else x_cron_secret
    if not settings.cron_secret or not hmac.compare_digest(given.encode(), settings.cron_secret.encode()):
        raise api_error(404, "NOT_FOUND")
    from ..services.tick import run_tick
    return run_tick()


@router.post("/internal/scheduler")
def scheduler(x_cron_secret: str = Header(default="")):
    """For a free external cron (e.g. cron-job.org) when the in-process worker
    may be asleep. Disabled unless CRON_SECRET is set. Idempotent."""
    if not settings.cron_secret or not hmac.compare_digest(x_cron_secret, settings.cron_secret):
        raise api_error(404, "NOT_FOUND")
    return rec.run_scheduler(SessionLocal, utcnow())
