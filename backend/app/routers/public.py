"""Unauthenticated endpoints: health, real platform counts, hospitals."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from roktoloop_core.blood import compatible_donor_groups

from ..config import settings
from ..db import get_db
from ..models import BloodRequest, Contribution, DonorProfile, Hospital, User
from ..security import api_error, current_user, rate_limit, require_csrf
from pydantic import BaseModel, Field
from ..services import policy as pol
from ..services.matching import donors_near

router = APIRouter(prefix="/api", tags=["public"])


def hospital_out(h: Hospital) -> dict:
    from roktoloop_core.badges import hospital_look
    look = hospital_look(h.id, h.name_en)
    return {"id": h.id, "name_en": h.name_en, "name_bn": h.name_bn, "area": h.area, "district": h.district,
            "division": h.division, "upazila": h.upazila, "type": h.facility_type, "website": h.website,
            "address": h.address, "phone": h.phone, "lat": h.lat, "lon": h.lon,
            "verified": h.verification == "verified", "verification": h.verification, "is_active": h.is_active,
            "coords_approx": h.coords_approx, "has_blood_bank": h.has_blood_bank, "source": h.source,
            "ownership": h.ownership, "postcode": h.postcode, "emergency_phone": h.emergency_phone, "ward": h.ward,
            "opening_hours": h.opening_hours, "has_emergency": h.has_emergency, "description": h.description,
            "division_id": h.division_id, "district_id": h.district_id, "upazila_id": h.upazila_id,
            "city_corporation_id": h.city_corporation_id, "thana_id": h.thana_id,
            "updated_at": h.updated_at.date().isoformat() if h.updated_at else None,
            "licence": h.licence, "aliases": h.aliases or [],
            "badge": {"monogram": look.monogram, "hue": look.hue, "accent_hue": look.accent_hue,
                      "pattern": look.pattern, "logo_url": h.logo_url or None}}


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"ok": True}


@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    p = pol.load(db)
    from ..services import eligibility as elig
    names = elig.product_names(db)
    return {"demo_mode": settings.demo_mode, "vapid_public_key": settings.vapid_public or None,
            "rare_groups": elig.programme(db)["rare_groups"],
            "products": [{"code": c, "name_en": names[c][0], "name_bn": names[c][1]} for c in elig.active_products(db)],
            "max_units_per_contribution": int(p["max_units_per_contribution"]),
            "email_enabled": bool(settings.smtp_host), "push_enabled": bool(settings.vapid_public)}


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    """Real counts from the database. In demo mode the UI labels them as demo data."""
    return {
        "donors": db.scalar(select(func.count()).select_from(DonorProfile).join(User).where(User.is_active.is_(True))),
        "hospitals": db.scalar(select(func.count()).select_from(Hospital).where(
            Hospital.is_active.is_(True), Hospital.verification.in_(("imported", "suggested", "verified")))),
        "open_requests": db.scalar(select(func.count()).select_from(BloodRequest).where(
            BloodRequest.status.in_(("open", "partially_matched", "escalated")))),
        "bags_confirmed": db.scalar(select(func.coalesce(func.sum(Contribution.units), 0)).where(
            Contribution.status.in_(("confirmed", "completed")))),
        "demo_mode": settings.demo_mode,
    }


@router.get("/hospitals")
def hospitals(q: str = "", district: str = "", division: str = "", upazila: str = "", type: str = "",
              location: str = "", ownership: str = "", kind: str = "", blood_bank: bool = False, emergency: bool = False,
              verified: bool = False, sort: str = Query("", pattern="^(name|updated)?$"),
              near_lat: float | None = None, near_lon: float | None = None, ids: str = "",
              offset: int = Query(0, ge=0, le=5000), limit: int = Query(20, ge=1, le=50),
              paged: bool = False, db: Session = Depends(get_db)):
    """Typeahead + filters + 'near me' + recently used (ids=a,b,c). Small
    payloads; `paged=true` returns {items, has_more} for infinite lists."""
    from ..services import directory
    near = (near_lat, near_lon) if near_lat is not None and near_lon is not None else None
    res = directory.search(db, q=q[:80], division=division, district=district, upazila=upazila, facility_type=type,
                           near=near, offset=offset, limit=limit, location=location, ownership=ownership, kind=kind,
                           blood_bank=blood_bank, emergency=emergency, verified=verified, sort=sort, ids=[i for i in ids.split(",") if i] or None)
    return res if paged else res["items"]


@router.get("/hospitals/areas")
def hospital_areas(db: Session = Depends(get_db)):
    from ..services import directory
    return directory.areas(db)


@router.get("/hospitals/coverage")
def hospital_coverage(db: Session = Depends(get_db)):
    """Honest numbers: what the directory actually holds."""
    from ..services import directory
    c = directory.coverage(db)
    return {k: c[k] for k in ("total", "by_type", "by_division", "districts_with_data", "missing_bangla_name",
                              "approximate_location", "by_source")} | {
        "sources": [{"name": "OpenStreetMap", "licence": "ODbL-1.0", "attribution": "© OpenStreetMap contributors",
                     "url": "https://www.openstreetmap.org/copyright"},
                    {"name": "Community suggestions (reviewed by admins)", "licence": "RoktoLoop users"}]}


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
    # (Counts only. Cooldown/product filters apply when alerts are actually sent.)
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


SMALL = 5  # counts below this are never shown exactly


@router.get("/donors/by-area", dependencies=[Depends(rate_limit("by_area", 60, 600))])
def by_area(location_id: str, blood_group: str, expand_km: float = Query(0, ge=0, le=100), db: Session = Depends(get_db)):
    """How many available, compatible donors live in a place. Only that place is counted unless the
    caller asks to expand. Never identities, never positions, and small counts are hidden so nobody
    can be singled out."""
    from ..models import Location, UserProfile, utcnow
    from ..services import locations as loc
    x = db.get(Location, location_id)
    if x is None or x.level == "post_office":
        raise api_error(422, "LOCATION_UNKNOWN")
    try:
        groups = compatible_donor_groups(blood_group)
    except ValueError:
        raise api_error(422, "INVALID_BLOOD_GROUP")
    ready = (User.is_active.is_(True), DonorProfile.available.is_(True), DonorProfile.alerts_enabled.is_(True),
             (DonorProfile.paused_until.is_(None)) | (DonorProfile.paused_until <= utcnow()), DonorProfile.blood_group.in_(groups))
    col = getattr(UserProfile, f"{x.level}_id")
    base = (select(func.count()).select_from(DonorProfile).join(User, User.id == DonorProfile.user_id)
            .join(UserProfile, UserProfile.user_id == DonorProfile.user_id).where(col == x.id, *ready))

    def show(n: int) -> dict:
        return {"count": n if n >= SMALL or n == 0 else None, "fewer_than": SMALL if 0 < n < SMALL else None}
    res = {"location": loc.with_paths(db, [x])[0], "blood_group": blood_group, "compatible_groups": list(groups),
           "total": show(db.scalar(base)), "exact_group": show(db.scalar(base.where(DonorProfile.blood_group == blood_group))),
           "breakdown": [], "expanded": None}
    child = {"division": "district", "district": "upazila"}.get(x.level)
    if child:
        c = getattr(UserProfile, f"{child}_id")
        rows = dict(db.execute(base.with_only_columns(c, func.count()).where(c.is_not(None)).group_by(c)).all())
        names = loc.by_ids(db, rows)
        res["breakdown"] = [{"id": k, "name_en": names[k].name_en, "name_bn": names[k].name_bn, "count": n}
                            for k, n in sorted(rows.items(), key=lambda r: -r[1]) if n >= SMALL and k in names]
    if expand_km and x.lat is not None and x.lon is not None:
        near = [f for f in donors_near(db, lat=x.lat, lon=x.lon, radius_km=expand_km, groups=groups)
                if f.profile.available and f.profile.alerts_enabled
                and not (f.profile.paused_until and f.profile.paused_until > utcnow())]
        res["expanded"] = {"km": expand_km, **show(len(near))}
    return res


class SuggestIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    name_bn: str = Field(default="", max_length=200)
    district: str = Field(min_length=2, max_length=80)
    lat: float | None = Field(default=None, ge=20.5, le=26.7)
    lon: float | None = Field(default=None, ge=88.0, le=92.7)


@router.post("/hospitals/suggest", dependencies=[Depends(require_csrf), Depends(rate_limit("suggest_hospital", 5, 86400))])
def suggest_hospital(body: SuggestIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """'My hospital is not listed'. Usable at once on a request, shown as
    unverified, and queued for admin review."""
    from ..models import utcnow
    from ..services import directory
    h = directory.suggest(db, user=user, name=body.name, name_bn=body.name_bn, district=body.district,
                          lat=body.lat, lon=body.lon, now=utcnow())
    db.commit()
    return hospital_out(h)
