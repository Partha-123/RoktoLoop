"""QDPA runner: turns `roktoloop_core.qdpa.decide` into real alerts.

Called by the worker every few seconds for requests whose next_check_at is
due. Each request is processed under its row lock, so a donor's commitment and
a new wave can never interleave.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from roktoloop_core.blood import EligibilityRules
from roktoloop_core.contributions import FulfillmentStatus
from roktoloop_core.fatigue import quiet_hours_end
from roktoloop_core.geo import distance_band
from roktoloop_core.ordering import rank_candidates
from roktoloop_core.policy_types import RequestSnapshot, RequestStatus, Urgency
from roktoloop_core.qdpa import Action, decide

from ..models import BloodRequest, Contribution, DonorAlert, DonorProfile, User, utcnow
from . import policy as pol
from .contributions import OPEN, ContributionService, lock_request
from .matching import eligible_candidates
from .notify import notify
from .requests import BD_OFFSET

log = logging.getLogger("roktoloop.qdpa")
STALE_ALERT = timedelta(minutes=60)


def snapshot(db: Session, req: BloodRequest, now: datetime) -> RequestSnapshot:
    alerts = db.scalars(select(DonorAlert).where(DonorAlert.request_id == req.id)).all()
    pending = sum(1 for a in alerts if a.state in ("sent", "delivered", "viewed", "interested")
                  and now - a.sent_at < STALE_ALERT)
    positives = db.scalar(select(func.count(func.distinct(Contribution.donor_id))).where(
        Contribution.request_id == req.id, Contribution.status != "rejected")) or 0
    return RequestSnapshot(
        request_id=req.id, units_needed=req.required_units, urgency=Urgency(req.urgency), deadline=req.deadline,
        created_at=req.created_at, status=RequestStatus(req.status), confirmed_units=req.confirmed_units,
        pending_units=req.pending_units, positive_responses=positives, pending=pending,
        viewed=sum(1 for a in alerts if a.viewed_at is not None), alerts_sent=len(alerts),
        waves_sent=req.waves_sent, current_radius_km=req.current_radius_km, last_wave_at=req.last_wave_at,
        alerted_donor_ids={a.donor_id for a in alerts})


def run_request(db: Session, request_id: str, now: datetime) -> str:
    p = pol.load(db)
    cfg, fat = pol.qdpa_config(p), pol.fatigue_config(p)
    elig = EligibilityRules(min_interval_days=int(p["eligibility_interval_days"]))
    svc = ContributionService(db, pol.contribution_policy(p), elig)
    req = lock_request(db, request_id)
    if req.status not in OPEN:
        req.next_check_at = None
        return "closed"
    if now >= req.deadline:
        svc.close_request(request_id=req.id, actor=None, role=_system(), now=now, cancel=False)
        return "expired"
    svc.expire_holds(req, now)
    svc.apply_progress(req, now)
    if req.fulfillment_status == FulfillmentStatus.FULFILLED.value:
        req.next_check_at = None
        return "fulfilled"

    snap = snapshot(db, req, now)
    h = req.hospital
    cap = cfg.for_urgency(snap.urgency).radius_cap_km
    cands, skipped = eligible_candidates(
        db, lat=h.lat, lon=h.lon, cap_km=cap, blood_group=req.blood_group, urgency=snap.urgency, now=now,
        exclude_user=req.requester_id, already_alerted=snap.alerted_donor_ids, fatigue=fat, eligibility=elig,
        local_now=now + BD_OFFSET)
    ranked = rank_candidates(cands, requested_group=req.blood_group, now=now)
    held_until = None
    if skipped.get("FATIGUE_QUIET_HOURS"):
        end_local = quiet_hours_end(now + BD_OFFSET, fat)
        held_until = end_local - BD_OFFSET if end_local else None
    d = decide(snap, ranked, now, cfg, held_until=held_until)
    req.qdpa_reason = d.reason

    if d.action is Action.SEND_WAVE:
        wave = req.waves_sent + 1
        for r in d.donors:
            c = r.candidate
            db.add(DonorAlert(request_id=req.id, donor_id=c.donor_id, wave=wave, distance_km=c.distance_km,
                              reasons=list(r.reasons), sent_at=now))
            prof = db.get(DonorProfile, c.donor_id)
            prof.past_alerts += 1
            notify(db, c.donor_id, "ALERT_NEW", req.id, group=req.blood_group, hospital=h.name_en,
                   hospital_bn=h.name_bn or h.name_en, distance=distance_band(c.distance_km),
                   units=req.required_units - req.confirmed_units - req.pending_units)
        req.waves_sent, req.last_wave_at, req.current_radius_km = wave, now, d.radius_km
        req.next_check_at = d.next_check_at
        log.info("request %s wave %s: %s donors (radius %.1f km, p̂=%.3f)", req.id, wave, len(d.donors),
                 d.radius_km or 0, d.estimated_confirm_rate or 0)
        return f"wave:{len(d.donors)}"
    if d.action is Action.WAIT:
        req.next_check_at = d.next_check_at or now + timedelta(minutes=5)
        return "wait"
    if d.action is Action.ESCALATE:
        if req.status != RequestStatus.ESCALATED.value:
            req.status = RequestStatus.ESCALATED.value
            for (uid_,) in db.execute(select(User.id).where(User.role.in_(("volunteer", "admin")),
                                                            User.is_active.is_(True))):
                notify(db, uid_, "REQUEST_ESCALATED", req.id, group=req.blood_group, hospital=h.name_en)
        req.next_check_at = now + timedelta(minutes=30)  # new donors may register; check quietly
        return "escalated"
    req.next_check_at = None
    return "stop"


def run_due(session_factory, now: datetime | None = None, limit: int = 25) -> list[tuple[str, str]]:
    now = now or utcnow()
    with session_factory() as db:
        ids = [i for (i,) in db.execute(select(BloodRequest.id).where(
            BloodRequest.next_check_at.is_not(None), BloodRequest.next_check_at <= now,
            BloodRequest.status.in_(tuple(OPEN))).order_by(BloodRequest.next_check_at).limit(limit))]
    out = []
    for rid in ids:  # one transaction per request: a failure in one never blocks others
        db = session_factory()
        try:
            out.append((rid, run_request(db, rid, now)))
            db.commit()
        except Exception:
            db.rollback()
            log.exception("QDPA run failed for %s", rid)
        finally:
            db.close()
    return out


def _system():
    from roktoloop_core.contributions import Role
    return Role.SYSTEM
