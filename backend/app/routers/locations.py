"""Public read-only location directory + user-typed places."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from roktoloop_core.locations import LEVELS

from ..db import get_db
from ..models import CustomLocation, Location, User, utcnow
from ..security import api_error, current_user, rate_limit, require_csrf
from ..services import locations as loc

router = APIRouter(prefix="/api", tags=["locations"])
CACHE = "public, max-age=300, s-maxage=3600"
SOURCES = [
    {"code": "bbs", "name": "Bangladesh Bureau of Statistics, published by UN OCHA (COD-AB)", "licence": "CC BY 3.0 IGO",
     "url": "https://data.humdata.org/dataset/cod-ab-bgd"},
    {"code": "portal", "name": "Bangladesh National Portal union list, compiled by nuhil/bangladesh-geocode", "licence": "MIT",
     "url": "https://github.com/nuhil/bangladesh-geocode"},
    {"code": "compiled", "name": "Municipality list compiled by iqbalhasandev/bangladesh-geo-json", "licence": "MIT",
     "url": "https://github.com/iqbalhasandev/bangladesh-geo-json"},
    {"code": "geonames", "name": "GeoNames postal codes", "licence": "CC BY 4.0", "url": "https://www.geonames.org"},
    {"code": "osm", "name": "© OpenStreetMap contributors (villages, neighbourhoods)", "licence": "ODbL 1.0",
     "url": "https://www.openstreetmap.org/copyright"},
]


@router.get("/locations")
def search(resp: Response, q: str = Query("", max_length=80), level: str = "", parent: str = "", under: str = "",
           offset: int = Query(0, ge=0, le=20000), limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    levels = [x for x in level.split(",") if x]
    if any(x not in LEVELS for x in levels):
        raise api_error(422, "LOCATION_UNKNOWN")
    if not (q.strip() or parent or under or levels):
        raise api_error(422, "LOCATION_UNKNOWN")
    resp.headers["Cache-Control"] = CACHE
    return loc.search(db, q=q, levels=levels, parent=parent, under=under, offset=offset, limit=limit)


@router.get("/locations/coverage")
def coverage(resp: Response, db: Session = Depends(get_db)):
    """Honest counts and sources of what the directory holds."""
    resp.headers["Cache-Control"] = CACHE
    c = loc.coverage(db)
    return c | {"sources": SOURCES, "complete_levels": ["division", "district", "upazila"],
                "partial_levels": ["union", "municipality", "city_corporation", "thana", "ward", "village", "area", "post_office"]}


@router.get("/locations/{lid}")
def one(lid: str, resp: Response, db: Session = Depends(get_db)):
    x = db.get(Location, lid)
    if x is None or not x.is_active:
        raise api_error(404, "NOT_FOUND")
    resp.headers["Cache-Control"] = CACHE
    return loc.with_paths(db, [x])[0] | {"child_levels": loc.child_levels(db, lid)}


class CustomIn(BaseModel):
    level: str
    name: str = Field(min_length=2, max_length=120)
    parent_id: str = Field(max_length=80)
    postcode: str = Field(default="", pattern=r"^(\d{4})?$")


@router.post("/locations/custom", dependencies=[Depends(require_csrf), Depends(rate_limit("custom_location", 10, 86400))])
def submit(body: CustomIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """'Can't find your location?' Stored apart from the official list, for an admin to review."""
    c = loc.submit_custom(db, user, level=body.level, name=body.name, parent_id=body.parent_id, postcode=body.postcode,
                          now=utcnow())
    db.commit()
    return loc.custom_out(db, db.get(CustomLocation, c.id))
