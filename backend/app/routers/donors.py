"""Donor profile, incoming alerts, responses, contribution history."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.blood import BLOOD_GROUPS, EligibilityRules, check_eligibility
from roktoloop_core.geo import distance_band, snap_to_grid

from ..db import get_db
from ..models import BloodRequest, Contribution, DonorAlert, DonorProfile, User, utcnow
from ..security import api_error, current_user, require_csrf
from ..services import policy as pol
from ..services.contributions import ContributionService, progress_of
from ..services.requests import iso, public_request

router = APIRouter(prefix="/api", tags=["donor"], dependencies=[Depends(require_csrf)])

# Bangladesh bounding box: reject locations outside the country
BD_LAT, BD_LON = (20.5, 26.7), (88.0, 92.7)


class ProfileIn(BaseModel):
    blood_group: str
    lat: float
    lon: float
    area_label: str = Field(default="", max_length=120)
    last_donation: date | None = None
    available: bool = True
    alerts_enabled: bool = True
    allow_critical_at_night: bool = False
    max_alerts_24h: int | None = Field(default=None, ge=1, le=10)
    max_alerts_30d: int | None = Field(default=None, ge=1, le=60)
    pause_days: int | None = Field(default=None, ge=0, le=180)


def profile_out(p: DonorProfile, db: Session) -> dict:
    rules = EligibilityRules(min_interval_days=int(pol.load(db)["eligibility_interval_days"]))
    el = check_eligibility(today=utcnow().date(),
                           last_donation=p.last_donation.date() if p.last_donation else None, birth_date=None,
                           rules=rules)
    return {"blood_group": p.blood_group, "area_label": p.area_label, "lat": p.lat, "lon": p.lon,
            "last_donation": p.last_donation.date().isoformat() if p.last_donation else None,
            "available": p.available, "alerts_enabled": p.alerts_enabled,
            "allow_critical_at_night": p.allow_critical_at_night, "max_alerts_24h": p.max_alerts_24h,
            "max_alerts_30d": p.max_alerts_30d, "paused_until": iso(p.paused_until), "verified": p.verified,
            "eligible": el.eligible, "eligibility_reasons": list(el.reasons),
            "next_eligible_date": el.next_eligible_date.isoformat() if el.next_eligible_date else None,
            "interval_days": rules.min_interval_days}


@router.get("/donor/profile")
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(DonorProfile, user.id)
    return profile_out(p, db) if p else None


@router.put("/donor/profile")
def put_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.blood_group not in BLOOD_GROUPS:
        raise api_error(422, "INVALID_BLOOD_GROUP")
    if not (BD_LAT[0] <= body.lat <= BD_LAT[1] and BD_LON[0] <= body.lon <= BD_LON[1]):
        raise api_error(422, "LOCATION_OUTSIDE_BANGLADESH")
    if body.last_donation and body.last_donation > date.today():
        raise api_error(422, "LAST_DONATION_IN_FUTURE")
    lat, lon = snap_to_grid(body.lat, body.lon, 500)  # never store the exact point
    p = db.get(DonorProfile, user.id)
    if p is None:
        p = DonorProfile(user_id=user.id, blood_group=body.blood_group, lat=lat, lon=lon)
        db.add(p)
    p.blood_group, p.lat, p.lon, p.area_label = body.blood_group, lat, lon, body.area_label.strip()
    p.last_donation = datetime.combine(body.last_donation, datetime.min.time()) if body.last_donation else None
    p.available, p.alerts_enabled = body.available, body.alerts_enabled
    p.allow_critical_at_night = body.allow_critical_at_night
    p.max_alerts_24h, p.max_alerts_30d = body.max_alerts_24h, body.max_alerts_30d
    if body.pause_days is not None:
        p.paused_until = utcnow() + timedelta(days=body.pause_days) if body.pause_days else None
    db.commit()
    return profile_out(p, db)


@router.delete("/donor/profile")
def delete_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Stop being a donor. Contribution history is kept for the requester's records."""
    p = db.get(DonorProfile, user.id)
    if p:
        db.delete(p)
        db.commit()
    return {"ok": True}


@router.get("/donor/alerts")
def my_alerts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(DonorAlert).where(DonorAlert.donor_id == user.id)
                      .order_by(DonorAlert.sent_at.desc()).limit(50)).all()
    out = []
    for a in rows:
        r = a.request
        out.append({"id": a.id, "state": a.state, "sent_at": iso(a.sent_at), "distance_band": distance_band(a.distance_km),
                    "request": public_request(r)})
    return out


class RespondIn(BaseModel):
    response: str = Field(pattern="^(interested|unavailable)$")


def _own_alert(db: Session, alert_id: str, user: User) -> DonorAlert:
    a = db.get(DonorAlert, alert_id)
    if a is None or a.donor_id != user.id:
        raise api_error(404, "NOT_FOUND")
    return a


@router.post("/alerts/{alert_id}/delivered")
def alert_delivered(alert_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_alert(db, alert_id, user)
    if a.delivered_at is None:
        a.delivered_at = utcnow()
        if a.state == "sent":
            a.state = "delivered"
        db.commit()
    return {"state": a.state}


@router.post("/alerts/{alert_id}/viewed")
def alert_viewed(alert_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own_alert(db, alert_id, user)
    if a.viewed_at is None:
        a.viewed_at = utcnow()
        a.delivered_at = a.delivered_at or a.viewed_at
        if a.state in ("sent", "delivered"):
            a.state = "viewed"
        db.commit()
    return {"state": a.state}


@router.post("/alerts/{alert_id}/respond")
def alert_respond(alert_id: str, body: RespondIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """'Interested — need more info' or 'Unavailable'. Declining never lowers a donor's rank.
    'I can donate' goes through POST /requests/{id}/contributions."""
    a = _own_alert(db, alert_id, user)
    if a.state in ("withdrawn", "can_donate"):
        raise api_error(409, "ALERT_CLOSED")
    a.state, a.responded_at = body.response, utcnow()
    a.viewed_at = a.viewed_at or a.responded_at
    db.commit()
    return {"state": a.state}


@router.get("/me/contributions")
def my_contributions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = pol.load(db)
    svc = ContributionService(db, pol.contribution_policy(p), EligibilityRules())
    out = []
    for c in db.scalars(select(Contribution).where(Contribution.donor_id == user.id)
                        .order_by(Contribution.created_at.desc())).all():
        r: BloodRequest = c.request
        out.append({"contribution_id": c.id, "units": c.units, "status": c.status, "responded_at": iso(c.created_at),
                    "confirmed_at": iso(c.confirmed_at), "completed_at": iso(c.completed_at),
                    "actions": svc.donor_actions(c.status) if r.status not in ("cancelled", "expired", "completed") else [],
                    "progress": progress_of(db, r, svc.policy).as_dict(), "request": public_request(r)})
    return out
