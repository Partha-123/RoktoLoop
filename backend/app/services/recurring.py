"""Recurring-patient plans: create/manage plans, the donor pool, and the
idempotent cycle generator (a free-tier friendly scheduled job).

Cycle generation is idempotent because every cycle is a row keyed by
(plan_id, cycle_no) with a UNIQUE constraint, and generation runs per plan
under a row lock. Running the job twice, or from the in-process worker and
an external cron at the same time, cannot create a duplicate. A run that was
missed is caught up on the next run: cycles still in the future (or due
today) are created; cycles whose due date already passed are recorded as
'missed' and the requester is told, never skipped silently.
"""
from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from roktoloop_core.blood import normalize_group
from roktoloop_core.contributions import ContributionError
from roktoloop_core.cooldown import dhaka_date, wait_days
from roktoloop_core.pool import PoolDonor, cycle_due_dates, forecast, min_pool_size, recommended_pool_size

from ..models import (
    AuditLog, BloodRequest, DonationRecord, DonorProfile, Hospital, PlanCycle, PoolMember, RecurringPlan, User,
)
from ..security import normalize_phone, phone_hash
from . import eligibility as elig
from . import policy as pol
from .notify import notify
from .requests import BD_OFFSET

DEADLINE_HOUR_BD = 10  # cycle requests are due at 10:00 Dhaka time on the due date


def as_day(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def create_plan(db: Session, user: User, *, blood_group: str, units: int, product: str, hospital_id: str,
                interval_days: int, start: date, end: date | None, lead_days: int, alias: str, condition: str,
                instructions: str, contact_phone: str, now: datetime) -> RecurringPlan:
    try:
        group = normalize_group(blood_group)
    except ValueError as e:
        raise ContributionError("INVALID_BLOOD_GROUP") from e
    p = pol.load(db)
    if not 1 <= units <= 4:
        raise ContributionError("INVALID_UNITS")
    if not 7 <= interval_days <= 180:
        raise ContributionError("PLAN_INTERVAL_OUT_OF_RANGE")
    if not 1 <= lead_days <= 10 or lead_days >= interval_days:
        raise ContributionError("PLAN_LEAD_OUT_OF_RANGE")
    today = dhaka_date(now)
    if start < today or start > today + timedelta(days=180):
        raise ContributionError("PLAN_START_OUT_OF_RANGE")
    if end is not None and end <= start:
        raise ContributionError("PLAN_END_BEFORE_START")
    if product not in elig.active_products(db):
        raise ContributionError("UNKNOWN_DONATION_TYPE")
    h = db.get(Hospital, hospital_id)
    if h is None or not h.is_active:
        raise ContributionError("UNKNOWN_HOSPITAL")
    phone = normalize_phone(contact_phone)
    if phone is None:
        raise ContributionError("INVALID_PHONE")
    active = db.scalar(select(func.count()).select_from(RecurringPlan).where(
        RecurringPlan.requester_id == user.id, RecurringPlan.status.in_(("active", "paused")))) or 0
    if active >= int(p["plan_max_active_per_requester"]):
        raise ContributionError("PLAN_LIMIT_REACHED", limit=int(p["plan_max_active_per_requester"]))
    plan = RecurringPlan(requester_id=user.id, patient_alias=alias.strip()[:40], condition_label=condition.strip()[:60],
                         blood_group=group, units_per_cycle=units, product_type=product, hospital_id=hospital_id,
                         interval_days=interval_days, start_date=as_day(start), end_date=as_day(end) if end else None,
                         lead_days=lead_days, instructions=instructions.strip()[:300], contact_phone=phone,
                         phone_hash=phone_hash(phone), invite_code=secrets.token_urlsafe(9)[:12],
                         created_at=now, updated_at=now)
    db.add(plan)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="plan_create", target=f"plan:{plan.id}",
                    detail={"interval_days": interval_days, "units": units}))
    return plan


def patient_label(plan: RecurringPlan) -> str:
    return plan.patient_alias or ""


# ------------------------------------------------------------------ scheduler
def _cycle_request(db: Session, plan: RecurringPlan, due: date, now: datetime, p: dict) -> BloodRequest:
    deadline = as_day(due) + timedelta(hours=DEADLINE_HOUR_BD) - BD_OFFSET
    if deadline < now + timedelta(hours=2):  # due today and already late: give donors a few hours
        deadline = now + timedelta(hours=6)
    fallback_at = deadline - timedelta(hours=float(p["plan_fallback_hours"]))
    pool_until = min(now + timedelta(hours=float(p["pool_first_hours"])), max(now + timedelta(hours=1), fallback_at))
    req = BloodRequest(requester_id=plan.requester_id, hospital_id=plan.hospital_id, blood_group=plan.blood_group,
                       required_units=plan.units_per_cycle, urgency="normal", deadline=deadline,
                       contact_phone=plan.contact_phone, phone_hash=plan.phone_hash,
                       patient_note=plan.instructions[:300], source_text="", language="plan",
                       product_type=plan.product_type, visibility="restricted", plan_id=plan.id,
                       pool_phase_until=pool_until, risk_level="low", risk_reasons=[], duplicate_of=[],
                       review_state="none", created_at=now, updated_at=now, next_check_at=now)
    db.add(req)
    db.flush()
    return req


def generate_for_plan(db: Session, plan_id: str, now: datetime) -> list[str]:
    plan = db.scalar(select(RecurringPlan).where(RecurringPlan.id == plan_id).with_for_update())
    if plan is None or plan.status != "active":
        return []
    p = pol.load(db)
    today = dhaka_date(now)
    have = {n for (n,) in db.execute(select(PlanCycle.cycle_no).where(PlanCycle.plan_id == plan.id))}
    out = []
    end = plan.end_date.date() if plan.end_date else None
    for n, due in cycle_due_dates(plan.start_date.date(), plan.interval_days, end,
                                  until=today + timedelta(days=plan.lead_days)):
        if n in have:
            continue
        if due < today:
            db.add(PlanCycle(plan_id=plan.id, cycle_no=n, due_date=as_day(due), state="missed", created_at=now))
            notify(db, plan.requester_id, "PLAN_CYCLE_MISSED", None, due=due.isoformat())
            out.append(f"missed:{n}")
            continue
        req = _cycle_request(db, plan, due, now, p)
        db.add(PlanCycle(plan_id=plan.id, cycle_no=n, due_date=as_day(due), request_id=req.id, created_at=now))
        notify(db, plan.requester_id, "PLAN_CYCLE_CREATED", req.id, due=due.isoformat())
        out.append(f"created:{n}")
    if end is not None and today > end:
        plan.status = "ended"
    plan.updated_at = now
    db.flush()
    return out


def run_scheduler(session_factory, now: datetime) -> dict:
    """Generate due cycles for every active plan (one transaction per plan), then
    send 'you can donate again' reminders. Safe to run as often as you like."""
    with session_factory() as db:
        ids = [i for (i,) in db.execute(select(RecurringPlan.id).where(RecurringPlan.status == "active"))]
    created, errors = [], 0
    for pid in ids:
        db = session_factory()
        try:
            created += [f"{pid}:{x}" for x in generate_for_plan(db, pid, now)]
            db.commit()
        except IntegrityError:  # another run created the same cycle first: nothing to do
            db.rollback()
        except Exception:
            db.rollback()
            errors += 1
        finally:
            db.close()
    with session_factory() as db:
        reminded = remind_eligible(db, now)
        db.commit()
    return {"plans": len(ids), "cycles": created, "reminders": reminded, "errors": errors}


def remind_eligible(db: Session, now: datetime) -> int:
    """Opt-in, exactly one message per cooldown end (per product)."""
    from roktoloop_core.cooldown import all_status
    today = dhaka_date(now)
    profs = db.scalars(select(DonorProfile).where(DonorProfile.remind_when_eligible.is_(True))).all()
    dons = elig.donations_of(db, [p.user_id for p in profs])
    rule_map, products = elig.rules(db), elig.active_products(db)
    n = 0
    for prof in profs:
        sts = all_status(dons.get(prof.user_id, []), products, rule_map, today)
        sent = dict(prof.reminded_for or {})
        for prod in prof.products or ["whole_blood"]:
            st = sts.get(prod)
            if st is None or st.next_eligible is None or not st.eligible:
                continue
            if st.next_eligible < today - timedelta(days=7):  # long past: no point now
                continue
            key = st.next_eligible.isoformat()
            if sent.get(prod) == key:
                continue
            notify(db, prof.user_id, "COOLDOWN_ENDED", None, product=prod)
            sent[prod] = key
            n += 1
        if sent != (prof.reminded_for or {}):
            prof.reminded_for = sent
    return n


# ------------------------------------------------------------------ pool
def pool_health(db: Session, plan: RecurringPlan, now: datetime, cycles: int = 6) -> dict:
    cooldown = wait_days(elig.rules(db), plan.product_type, plan.product_type)
    members = db.scalars(select(PoolMember).where(PoolMember.plan_id == plan.id,
                                                  PoolMember.status.in_(("active", "paused")))).all()
    ids = [m.donor_id for m in members]
    dons = elig.donations_of(db, ids)
    from roktoloop_core.cooldown import product_status
    rule_map, today = elig.rules(db), dhaka_date(now)
    pd = []
    for m in members:
        if m.status != "active":
            continue
        st = product_status(dons.get(m.donor_id, []), plan.product_type, rule_map, today)
        last = max((d.on for d in dons.get(m.donor_id, [])), default=None)
        pd.append(PoolDonor(m.donor_id, None if st.eligible else st.next_eligible, last, m.alerted))
    end = plan.end_date.date() if plan.end_date else None
    start = max(plan.start_date.date(), today)
    upcoming = [(n, d) for n, d in cycle_due_dates(plan.start_date.date(), plan.interval_days, end,
                                                   until=start + timedelta(days=plan.interval_days * cycles))
                if d >= today][:cycles]
    fc = forecast(pd, upcoming, plan.units_per_cycle, cooldown)
    need = min_pool_size(plan.units_per_cycle, plan.interval_days, cooldown)
    rec = recommended_pool_size(plan.units_per_cycle, plan.interval_days, cooldown)
    return {"active_members": len(pd), "paused_members": sum(1 for m in members if m.status == "paused"),
            "cooldown_days": cooldown, "min_pool": need, "recommended_pool": rec,
            "too_small": len(pd) < need, "below_recommended": len(pd) < rec,
            "forecast": [{"cycle": f.cycle, "due": f.due.isoformat(), "eligible": f.eligible, "needed": f.needed,
                          "short": f.short} for f in fc]}


def join_by_code(db: Session, code: str, donor: User, now: datetime) -> PoolMember:
    plan = db.scalar(select(RecurringPlan).where(RecurringPlan.invite_code == code))
    if plan is None or plan.status in ("ended", "suspended"):
        raise ContributionError("PLAN_NOT_FOUND")
    if plan.requester_id == donor.id:
        raise ContributionError("CONTRIB_OWN_REQUEST")
    if db.get(DonorProfile, donor.id) is None:
        raise ContributionError("CONTRIB_NO_DONOR_PROFILE")
    m = db.get(PoolMember, (plan.id, donor.id))
    if m is None:
        m = PoolMember(plan_id=plan.id, donor_id=donor.id, status="active", joined_at=now, updated_at=now)
        db.add(m)
    elif m.status in ("left", "declined", "invited", "requested"):
        m.status, m.joined_at, m.updated_at, m.paused_until = "active", now, now, None
    db.add(AuditLog(actor_id=donor.id, action="pool_join", target=f"plan:{plan.id}"))
    notify(db, plan.requester_id, "POOL_DONOR_JOINED", None, donor=donor.full_name.split()[0])
    return m


def member_action(db: Session, plan_id: str, donor: User, action: str, days: int | None, now: datetime) -> PoolMember:
    m = db.get(PoolMember, (plan_id, donor.id))
    if m is None or m.status == "left":
        raise ContributionError("POOL_NOT_MEMBER")
    if action == "pause":
        m.status, m.paused_until = "paused", now + timedelta(days=max(1, min(days or 14, 180)))
    elif action == "resume":
        m.status, m.paused_until = "active", None
    elif action == "leave":
        m.status, m.paused_until = "left", None
    else:
        raise ContributionError("INVALID_ACTION")
    m.updated_at = now
    db.add(AuditLog(actor_id=donor.id, action=f"pool_{action}", target=f"plan:{plan_id}"))
    return m


def wake_paused(db: Session, now: datetime) -> None:
    for m in db.scalars(select(PoolMember).where(PoolMember.status == "paused", PoolMember.paused_until <= now)):
        m.status, m.paused_until, m.updated_at = "active", None, now


def abuse_flags(db: Session, plan: RecurringPlan) -> list[str]:
    flags = []
    if plan.interval_days < 14:
        flags.append("SHORT_INTERVAL")
    n = db.scalar(select(func.count()).select_from(RecurringPlan).where(
        RecurringPlan.requester_id == plan.requester_id)) or 0
    if n >= 3:
        flags.append("MANY_PLANS_SAME_REQUESTER")
    same_phone = db.scalar(select(func.count()).select_from(RecurringPlan).where(
        RecurringPlan.phone_hash == plan.phone_hash, RecurringPlan.requester_id != plan.requester_id)) or 0
    if same_phone:
        flags.append("PHONE_USED_BY_OTHER_ACCOUNT")
    if plan.units_per_cycle * 30 / plan.interval_days > 6:
        flags.append("HIGH_MONTHLY_VOLUME")
    return flags


def plan_donations(db: Session, plan_id: str) -> dict[str, int]:
    return dict(db.execute(select(DonationRecord.donor_id, func.count()).where(
        DonationRecord.plan_id == plan_id, DonationRecord.verification == "verified")
        .group_by(DonationRecord.donor_id)).all())
