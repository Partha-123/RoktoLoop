"""Rare donor registry statistics. Aggregate only: counts under the minimum
are never returned as numbers, so a small district cannot reveal a person."""
from __future__ import annotations

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.geo import haversine_km

from ..models import DonorProfile, Hospital, User
from . import eligibility as elig
from .matching import bbox


def district_of(db: Session, lat: float, lon: float) -> str:
    """District of the nearest listed hospital within 30 km (donor locations
    are stored as a ~500 m grid cell, never the exact point)."""
    for km in (5, 15, 30):
        a, b, c, d = bbox(lat, lon, km)
        rows = db.execute(select(Hospital.district, Hospital.lat, Hospital.lon).where(
            Hospital.is_active.is_(True), Hospital.district != "", Hospital.lat.between(a, b),
            Hospital.lon.between(c, d))).all()
        if rows:
            return min(rows, key=lambda r: haversine_km(lat, lon, r[1], r[2]))[0]
    return ""


def counts(db: Session) -> Counter:
    """(district, group) -> registry members (active users)."""
    out: Counter = Counter()
    for p in db.scalars(select(DonorProfile).join(User, User.id == DonorProfile.user_id).where(
            DonorProfile.rare_registry.is_(True), User.is_active.is_(True))):
        out[(district_of(db, p.lat, p.lon), p.blood_group)] += 1
    return out


def masked(n: int, floor: int) -> dict:
    return {"count": n, "fewer_than": None} if n >= floor else {"count": None, "fewer_than": floor}


def summary(db: Session, district: str, floor: int) -> dict:
    c = counts(db)
    groups = elig.programme(db)["rare_groups"]
    out = []
    for g in groups:
        n = sum(v for (d, gg), v in c.items() if gg == g and (not district or d == district))
        out.append({"group": g, **masked(n, floor)})
    return {"district": district or None, "min_shown": floor, "groups": out}


def gaps(db: Session) -> list[dict]:
    """Districts (that have hospitals) with no registered donor for a rare group."""
    c = counts(db)
    groups = elig.programme(db)["rare_groups"]
    districts = sorted({d for (d,) in db.execute(select(Hospital.district).where(
        Hospital.is_active.is_(True), Hospital.district != "").distinct())})
    return [{"district": d, "missing_groups": [g for g in groups if c.get((d, g), 0) == 0]}
            for d in districts if any(c.get((d, g), 0) == 0 for g in groups)]
