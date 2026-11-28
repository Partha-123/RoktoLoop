"""Unauthenticated endpoints: health, real platform counts, hospitals."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from roktoloop_core.blood import compatible_donor_groups

from ..config import settings
from ..db import get_db
from ..models import BloodRequest, Contribution, DonorProfile, Hospital, User
from ..security import api_error
from ..services import policy as pol
from ..services.matching import donors_near

router = APIRouter(prefix="/api", tags=["public"])


def hospital_out(h: Hospital) -> dict:
    return {"id": h.id, "name_en": h.name_en, "name_bn": h.name_bn, "area": h.area, "district": h.district,
            "address": h.address, "phone": h.phone, "lat": h.lat, "lon": h.lon, "verified": h.verified,
            "has_blood_bank": h.has_blood_bank, "source": h.source}


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"ok": True}


@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    p = pol.load(db)
    return {"demo_mode": settings.demo_mode, "vapid_public_key": settings.vapid_public or None,
            "max_units_per_contribution": int(p["max_units_per_contribution"]),
            "email_enabled": bool(settings.smtp_host), "push_enabled": bool(settings.vapid_public)}


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    """Real counts from the database. In demo mode the UI labels them as demo data."""
    return {
        "donors": db.scalar(select(func.count()).select_from(DonorProfile).join(User).where(User.is_active.is_(True))),
        "hospitals": db.scalar(select(func.count()).select_from(Hospital)),
        "open_requests": db.scalar(select(func.count()).select_from(BloodRequest).where(
            BloodRequest.status.in_(("open", "partially_matched", "escalated")))),
        "bags_confirmed": db.scalar(select(func.coalesce(func.sum(Contribution.units), 0)).where(
            Contribution.status.in_(("confirmed", "completed")))),
        "demo_mode": settings.demo_mode,
    }


@router.get("/hospitals")
def hospitals(q: str = "", district: str = "", limit: int = Query(50, le=200), db: Session = Depends(get_db)):
    stmt = select(Hospital)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Hospital.name_en.ilike(like), Hospital.name_bn.ilike(like), Hospital.area.ilike(like)))
    if district:
        stmt = stmt.where(Hospital.district.ilike(district))
    return [hospital_out(h) for h in db.scalars(stmt.order_by(Hospital.verified.desc(), Hospital.name_en).limit(limit))]


@router.get("/hospitals/{hid}")
def hospital(hid: str, db: Session = Depends(get_db)):
    h = db.get(Hospital, hid)
    if h is None:
        raise api_error(404, "NOT_FOUND")
    open_reqs = db.scalar(select(func.count()).select_from(BloodRequest).where(
        BloodRequest.hospital_id == hid, BloodRequest.status.in_(("open", "partially_matched", "escalated"))))
    return {**hospital_out(h), "open_requests": open_reqs}


@router.get("/donors/availability")
def availability(hospital_id: str, blood_group: str, db: Session = Depends(get_db)):
    """'Find donors': how many compatible, available donors live near a hospital,
    grouped by distance band. Never returns identities or locations."""
    h = db.get(Hospital, hospital_id)
    if h is None:
        raise api_error(404, "NOT_FOUND")
    try:
        groups = compatible_donor_groups(blood_group)
    except ValueError:
        raise api_error(422, "INVALID_BLOOD_GROUP")
    found = donors_near(db, lat=h.lat, lon=h.lon, radius_km=20, groups=groups)
    bands = {"<2 km": 0, "2–5 km": 0, "5–10 km": 0, "10–20 km": 0}
    exact = 0
    for f in found:
        if not (f.profile.available and f.profile.alerts_enabled):
            continue
        key = "<2 km" if f.km < 2 else "2–5 km" if f.km < 5 else "5–10 km" if f.km < 10 else "10–20 km"
        bands[key] += 1
        exact += f.profile.blood_group == blood_group
    return {"hospital_id": hospital_id, "blood_group": blood_group,
            "compatible_groups": list(groups), "bands": bands, "total": sum(bands.values()), "exact_group": exact}
