"""Donor-side features: eligibility per donation type, donation history,
badges, public profile, rare donor registry, recurring-patient pools."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.contributions import ContributionError
from roktoloop_core.cooldown import dhaka_date

from ..db import get_db
from ..models import (
    BloodRequest, DonationRecord, DonorAlert, DonorProfile, Location, PlanCycle, PoolMember, RecurringPlan, User, UserProfile, utcnow,
)
from ..security import api_error, current_user, rate_limit, require_csrf
from ..services import donations as dn
from ..services import eligibility as elig
from ..services import policy as pol
from ..services import recurring as rec
from ..services.requests import iso

router = APIRouter(prefix="/api", tags=["donor-extras"], dependencies=[Depends(require_csrf)])


def _profile(db: Session, user: User) -> DonorProfile:
    p = db.get(DonorProfile, user.id)
    if p is None:
        raise api_error(404, "CONTRIB_NO_DONOR_PROFILE")
    return p


# ------------------------------------------------------------------ eligibility
@router.get("/donor/eligibility")
def eligibility(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _profile(db, user)
    names = elig.product_names(db)
    sts = elig.status_for(db, user.id)
    out = []
    for code, st in sts.items():
        en, bn = names.get(code, (code, code))
        opted = code in (p.products or ["whole_blood"])
        out.append({"product": code, "name_en": en, "name_bn": bn, "opted_in": opted, "eligible": st.eligible,
                    "next_eligible": st.next_eligible.isoformat() if st.next_eligible and not st.eligible else None,
                    "days_left": st.days_left, "because_of": st.blocking_product,
                    "receiving_alerts": opted and st.eligible and p.available and p.alerts_enabled})
    return {"products": out, "remind_when_eligible": p.remind_when_eligible, "today": dhaka_date(utcnow()).isoformat(),
            "rules_reviewed": False}


class PrefsIn(BaseModel):
    products: list[str] | None = Field(default=None, min_length=1, max_length=5)
    remind_when_eligible: bool | None = None
    badge_visibility: str | None = Field(default=None, pattern="^(all|milestones|hidden)$")


@router.patch("/donor/preferences")
def preferences(body: PrefsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _profile(db, user)
    if body.products is not None:
        active = set(elig.active_products(db))
        if not set(body.products) <= active:
            raise api_error(422, "UNKNOWN_DONATION_TYPE")
        p.products = sorted(set(body.products), reverse=True)
    if body.remind_when_eligible is not None:
        p.remind_when_eligible = body.remind_when_eligible
    if body.badge_visibility is not None:
        p.badge_visibility = body.badge_visibility
    db.commit()
    return {"products": p.products, "remind_when_eligible": p.remind_when_eligible,
            "badge_visibility": p.badge_visibility, "public_id": p.public_id}


# ------------------------------------------------------------------ donations
@router.get("/donor/donations")
def my_donations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    names = elig.product_names(db)
    rows = db.scalars(select(DonationRecord).where(DonationRecord.donor_id == user.id)
                      .order_by(DonationRecord.donated_at.desc()).limit(100)).all()
    return [dn.record_out(db, r, names) for r in rows]


class PastDonationIn(BaseModel):
    donation_type: str = "whole_blood"
    date: date
    note: str = Field(default="", max_length=200)


@router.post("/donor/donations", dependencies=[Depends(rate_limit("self_report", 10, 3600))])
def add_past_donation(body: PastDonationIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A past donation the donor tells us about. Counts for cooldowns only,
    never for badges (it is not verified)."""
    _profile(db, user)
    r = dn.add_self_reported(db, user, body.donation_type, body.date, utcnow(), body.note)
    db.commit()
    return dn.record_out(db, r, elig.product_names(db))


def _own_self_reported(db: Session, rid: str, user: User) -> DonationRecord:
    r = db.get(DonationRecord, rid)
    if r is None or r.donor_id != user.id:
        raise api_error(404, "NOT_FOUND")
    if r.source != "self_reported":
        raise api_error(409, "DONATION_NOT_EDITABLE")
    return r


@router.patch("/donor/donations/{rid}")
def edit_past_donation(rid: str, body: PastDonationIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _own_self_reported(db, rid, user)
    now = utcnow()
    if body.date > dhaka_date(now):
        raise api_error(422, "DONATION_DATE_IN_FUTURE")
    if body.donation_type not in elig.active_products(db):
        raise api_error(422, "UNKNOWN_DONATION_TYPE")
    from datetime import datetime
    r.donation_type, r.donated_at, r.note, r.updated_at = (body.donation_type,
                                                           datetime.combine(body.date, datetime.min.time()),
                                                           body.note, now)
    elig.sync_last_donation(db, user.id)  # eligibility is recomputed from records on every read
    db.commit()
    return dn.record_out(db, r, elig.product_names(db))


@router.delete("/donor/donations/{rid}")
def delete_past_donation(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _own_self_reported(db, rid, user)
    r.verification, r.updated_at = "revoked", utcnow()  # kept for history, ignored everywhere
    elig.sync_last_donation(db, user.id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ badges
@router.get("/me/badges")
def my_badges(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(DonorProfile, user.id)
    out = dn.badges_view(db, user.id)
    out["visibility"] = p.badge_visibility if p else "hidden"
    out["public_id"] = p.public_id if p else None
    out["donor_since"] = iso(user.created_at)
    return out


@router.post("/me/badges/seen")
def badges_seen(user: User = Depends(current_user), db: Session = Depends(get_db)):
    dn.mark_seen(db, user.id)
    db.commit()
    return {"ok": True}


@router.get("/badges/definitions")
def badge_definitions(db: Session = Depends(get_db)):
    return [{"code": d.code, "kind": d.kind, "threshold": d.threshold, "name_en": d.name_en, "name_bn": d.name_bn,
             "icon": d.icon} for d in dn.badge_defs(db)]


@router.get("/donors/{public_id}/profile")
def public_profile(public_id: str, response: Response, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """For logged-in users only. Never returns phone, email, exact location or
    full name; the district, bio and photo only if the owner switched them on. Respects the donor's visibility choice."""
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    p = db.scalar(select(DonorProfile).where(DonorProfile.public_id == public_id))
    if p is None or (p.badge_visibility == "hidden" and p.user_id != user.id):
        raise api_error(404, "PROFILE_NOT_AVAILABLE")
    owner = db.get(User, p.user_id)
    if owner is None or not owner.is_active:
        raise api_error(404, "PROFILE_NOT_AVAILABLE")
    view = dn.badges_view(db, p.user_id, include_hospitals=p.badge_visibility == "all", include_locked=False)
    up = db.get(UserProfile, owner.id)
    dist = db.get(Location, up.district_id) if up and up.show_district and up.district_id else None
    extra = {"has_photo": bool(up and up.show_photo and up.photo_type), "bio": up.bio if up and up.show_bio else "",
             "district": {"name_en": dist.name_en, "name_bn": dist.name_bn} if dist else None}  # only if the owner allows it
    return extra | {"display_name": owner.full_name.split()[0], "blood_group": None, "donor_since": iso(owner.created_at),
            "verified_donations": view["verified_donations"], "milestones": view["milestones"],
            "hospitals": view.get("hospitals"), "visibility": p.badge_visibility, "is_me": p.user_id == user.id}


# ------------------------------------------------------------------ rare donor registry
class RegistryIn(BaseModel):
    consent: bool
    radius_km: float = Field(default=40, ge=5, le=300)
    emergency_only: bool = False
    contact_channel: str = Field(default="app", pattern="^(app|push|email)$")


@router.get("/donor/registry")
def registry_get(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _profile(db, user)
    rare = p.blood_group in elig.programme(db)["rare_groups"]
    group_verified = p.verified or bool(db.scalar(select(DonationRecord.id).where(
        DonationRecord.donor_id == user.id, DonationRecord.verification == "verified").limit(1)))
    return {"eligible_group": rare, "blood_group": p.blood_group, "member": p.rare_registry,
            "since": iso(p.rare_registry_since), "radius_km": p.rare_radius_km, "emergency_only": p.rare_emergency_only,
            "contact_channel": p.rare_contact_channel, "group_verified": group_verified}


@router.put("/donor/registry")
def registry_put(body: RegistryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _profile(db, user)
    if not body.consent:
        raise api_error(422, "REGISTRY_CONSENT_REQUIRED")
    if p.blood_group not in elig.programme(db)["rare_groups"]:
        raise api_error(422, "REGISTRY_GROUP_NOT_RARE")
    if not p.rare_registry:
        p.rare_registry, p.rare_registry_since = True, utcnow()
    p.rare_radius_km, p.rare_emergency_only, p.rare_contact_channel = body.radius_km, body.emergency_only, \
        body.contact_channel
    db.commit()
    return registry_get(user, db)


@router.delete("/donor/registry")
def registry_leave(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _profile(db, user)
    p.rare_registry, p.rare_registry_since, p.rare_emergency_only = False, None, False
    db.commit()
    return {"member": False}


@router.get("/registry/summary")
def registry_summary(district: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Aggregate only. Counts below the minimum are shown as 'fewer than N' so a
    small area never reveals individual donors."""
    from ..services import registry
    return registry.summary(db, district, int(pol.load(db)["registry_min_aggregate"]))


# ------------------------------------------------------------------ recurring-plan pools (donor side)
@router.get("/me/pools")
def my_pools(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """'Patients I regularly help': privacy-safe (alias, hospital, group, units, dates)."""
    out = []
    names = elig.product_names(db)
    for m in db.scalars(select(PoolMember).where(PoolMember.donor_id == user.id,
                                                 PoolMember.status.in_(("active", "paused")))):
        plan = db.get(RecurringPlan, m.plan_id)
        if plan is None:
            continue
        cyc = db.scalar(select(PlanCycle).where(PlanCycle.plan_id == plan.id, PlanCycle.request_id.is_not(None))
                        .order_by(PlanCycle.cycle_no.desc()).limit(1))
        current = None
        if cyc is not None:
            r = db.get(BloodRequest, cyc.request_id)
            if r is not None and r.status in ("open", "partially_matched", "matched", "escalated"):
                alert = db.scalar(select(DonorAlert).where(DonorAlert.request_id == r.id,
                                                           DonorAlert.donor_id == user.id))
                current = {"request_id": r.id, "due": cyc.due_date.date().isoformat(), "alert_id": alert.id if alert else None,
                           "alert_state": alert.state if alert else None,
                           "remaining": max(0, r.required_units - r.confirmed_units - r.pending_units)}
        nxt = rec.cycle_due_dates(plan.start_date.date(), plan.interval_days,
                                  plan.end_date.date() if plan.end_date else None,
                                  until=dhaka_date(utcnow()) + timedelta(days=plan.interval_days * 2))
        upcoming = [d.isoformat() for _, d in nxt if d >= dhaka_date(utcnow())][:2]
        en, bn = names.get(plan.product_type, (plan.product_type, plan.product_type))
        out.append({"plan_id": plan.id, "patient": rec.patient_label(plan), "blood_group": plan.blood_group,
                    "units": plan.units_per_cycle, "product": plan.product_type, "product_en": en, "product_bn": bn,
                    "hospital": {"id": plan.hospital.id, "name_en": plan.hospital.name_en,
                                 "name_bn": plan.hospital.name_bn},
                    "plan_status": plan.status, "my_status": m.status, "paused_until": iso(m.paused_until),
                    "next_due": upcoming, "current_cycle": current})
    return out


class PoolActionIn(BaseModel):
    action: str = Field(pattern="^(pause|resume|leave)$")
    days: int | None = Field(default=None, ge=1, le=180)


@router.post("/me/pools/{plan_id}")
def pool_action(plan_id: str, body: PoolActionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = rec.member_action(db, plan_id, user, body.action, body.days, utcnow())
    db.commit()
    return {"status": m.status, "paused_until": iso(m.paused_until)}


@router.get("/pools/join/{code}")
def join_preview(code: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = db.scalar(select(RecurringPlan).where(RecurringPlan.invite_code == code))
    if plan is None or plan.status in ("ended", "suspended"):
        raise api_error(404, "PLAN_NOT_FOUND")
    m = db.get(PoolMember, (plan.id, user.id))
    names = elig.product_names(db)
    return {"patient": rec.patient_label(plan), "blood_group": plan.blood_group, "units": plan.units_per_cycle,
            "product": plan.product_type, "product_en": names.get(plan.product_type, ("", ""))[0],
            "product_bn": names.get(plan.product_type, ("", ""))[1], "interval_days": plan.interval_days,
            "hospital": {"name_en": plan.hospital.name_en, "name_bn": plan.hospital.name_bn,
                         "district": plan.hospital.district},
            "already_member": bool(m and m.status in ("active", "paused")), "is_requester": plan.requester_id == user.id}


@router.post("/pools/join/{code}", dependencies=[Depends(rate_limit("pool_join", 10, 3600))])
def join(code: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        m = rec.join_by_code(db, code, user, utcnow())
    except ContributionError as e:
        raise api_error(404 if e.code == "PLAN_NOT_FOUND" else 422, e.code)
    db.commit()
    return {"status": m.status, "plan_id": m.plan_id}
