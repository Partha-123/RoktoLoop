"""Admin: locations, user-typed places, adding hospitals, bulk import. Admins only; every write is audited."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from roktoloop_core.locations import ANCESTORS, ancestors, can_contain

from ..db import get_db
from ..models import AuditLog, CustomLocation, Hospital, ImportBatch, Location, User, uid, utcnow
from ..security import api_error, require_csrf, require_roles
from ..services import bulk, directory
from ..services import locations as loc
from ..services.requests import iso
from .admin_extra import place_fields
from .locations import SOURCES
from .public import hospital_out

router = APIRouter(prefix="/api/admin", tags=["admin-places"], dependencies=[Depends(require_csrf)])
admin_only = require_roles("admin")


@router.get("/locations-coverage")
def coverage(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    pend = db.scalar(select(func.count()).select_from(CustomLocation).where(CustomLocation.status == "pending"))
    return loc.coverage(db) | {"sources": SOURCES, "pending_custom": pend}


@router.get("/locations")
def listing(q: str = Query("", max_length=80), level: str = "", inactive: bool = False, offset: int = Query(0, ge=0),
            user: User = Depends(admin_only), db: Session = Depends(get_db)):
    stmt = select(Location).where(Location.is_active.is_(not inactive))
    if level:
        stmt = stmt.where(Location.level == level)
    if q.strip():
        from roktoloop_core.hospitals import fold
        stmt = stmt.where(Location.search_key.like(f"%{loc.like_escape(fold(q))}%", escape="\\") | (Location.id == q.strip()))
    rows = list(db.scalars(stmt.order_by(Location.name_en, Location.id).offset(offset).limit(51)))
    items = [d | {"is_active": x.is_active, "locked": x.locked, "aliases": x.aliases, "lat": x.lat, "lon": x.lon}
             for d, x in zip(loc.with_paths(db, rows[:50]), rows)]
    return {"items": items, "has_more": len(rows) > 50}


class LocationIn(BaseModel):
    level: str
    parent_id: str
    name_en: str = Field(min_length=2, max_length=120)
    name_bn: str = Field(default="", max_length=120)
    postcode: str = Field(default="", pattern=r"^(\d{4})?$")
    lat: float | None = Field(default=None, ge=20.5, le=26.7)
    lon: float | None = Field(default=None, ge=88.0, le=92.7)
    source_ref: str = Field(min_length=3, max_length=80)  # where the admin checked it


@router.post("/locations")
def create(body: LocationIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    p = db.get(Location, body.parent_id)
    if p is None or not can_contain(p.level, body.level):
        raise api_error(422, "LOCATION_BAD_PARENT")
    from roktoloop_core.hospitals import fold
    if any(fold(x.name_en) == fold(body.name_en) for x in db.scalars(select(Location).where(
            Location.parent_id == p.id, Location.level == body.level))):
        raise api_error(409, "LOCATION_DUPLICATE")
    now, lid = utcnow(), f"ad-{uid()}"
    x = Location(id=lid, aliases=[], source="admin", verification="approved", locked=True, created_at=now, updated_at=now,
                 **body.model_dump(), **ancestors(body.level, lid, {f"{a}_id": getattr(p, f"{a}_id") for a in ANCESTORS}))
    loc.refresh_key(x)
    db.add(x)
    db.add(AuditLog(actor_id=user.id, action="location_create", target=f"location:{lid}"[:80], detail=body.model_dump()))
    db.commit()
    return loc.with_paths(db, [x])[0]


class LocationEdit(BaseModel):
    name_en: str | None = Field(default=None, min_length=2, max_length=120)
    name_bn: str | None = Field(default=None, max_length=120)
    aliases: list[str] | None = Field(default=None, max_length=20)
    postcode: str | None = Field(default=None, pattern=r"^(\d{4})?$")
    is_active: bool | None = None


@router.patch("/locations/{lid}")
def edit(lid: str, body: LocationEdit, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    x = db.get(Location, lid)
    if x is None:
        raise api_error(404, "NOT_FOUND")
    ch = body.model_dump(exclude_none=True)
    if ch.get("is_active") is False and x.level in ANCESTORS:
        raise api_error(409, "LOCATION_PROTECTED")  # the official skeleton is never hidden from the web page
    for k, v in ch.items():
        setattr(x, k, v)
    x.locked, x.updated_at = True, utcnow()  # later dataset updates keep the admin's version
    loc.refresh_key(x)
    db.add(AuditLog(actor_id=user.id, action="location_edit", target=f"location:{lid}"[:80], detail=ch))
    db.commit()
    return loc.with_paths(db, [x])[0]


@router.get("/custom-locations")
def custom(status: str = "pending", user: User = Depends(admin_only), db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(CustomLocation).where(CustomLocation.status == status).order_by(CustomLocation.created_at).limit(100)):
        d = loc.custom_out(db, c) | {"created_at": iso(c.created_at)}  # the submitter's identity is not needed to review a place
        p = db.get(Location, c.parent_id)
        d["similar"] = loc.search(db, q=c.name, levels=[c.level], under=p.district_id, limit=5)["items"]
        if p.level == "district":  # needs a real parent before it can become a place
            d["parent_choices"] = [{"id": x.id, "name_en": x.name_en, "name_bn": x.name_bn} for x in db.scalars(
                select(Location).where(Location.district_id == p.id, Location.level.in_(("upazila", "city_corporation")))
                .order_by(Location.name_en))]
        out.append(d)
    return out


class CustomReview(BaseModel):
    action: str = Field(pattern="^(approve|link|reject)$")
    location_id: str = ""
    parent_id: str = ""
    name_bn: str = Field(default="", max_length=120)


@router.post("/custom-locations/{cid}")
def review(cid: str, body: CustomReview, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    c = db.get(CustomLocation, cid)
    if c is None:
        raise api_error(404, "NOT_FOUND")
    loc.review_custom(db, c, user, action=body.action, location_id=body.location_id, parent_id=body.parent_id,
                      name_bn=body.name_bn, now=utcnow())
    db.commit()
    return loc.custom_out(db, c)


class HospitalIn(BaseModel):
    name_en: str = Field(min_length=3, max_length=200)
    name_bn: str = Field(default="", max_length=200)
    facility_type: str
    ownership: str = Field(default="", pattern="^(government|private|ngo|other)?$")
    district_id: str
    upazila_id: str | None = None
    city_corporation_id: str | None = None
    address: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=40)
    lat: float = Field(ge=20.5, le=26.7)
    lon: float = Field(ge=88.0, le=92.7)
    force: bool = False


@router.post("/facilities")
def add_hospital(body: HospitalIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    from roktoloop_core.hospitals import is_duplicate
    if body.facility_type not in directory.facility_types():
        raise api_error(422, "INVALID_FACILITY_TYPE")
    near = directory.search(db, near=(body.lat, body.lon), limit=50)["items"]
    dup = next((h for h in near if is_duplicate(body.name_en, body.lat, body.lon, h["name_en"], h["lat"], h["lon"])[0]), None)
    if dup and not body.force:
        raise api_error(409, "HOSPITAL_DUPLICATE", name=dup["name_en"], id=dup["id"])
    d = body.model_dump(exclude={"force", "district_id", "upazila_id", "city_corporation_id"})
    h = Hospital(**d, **place_fields(db, body.model_dump()), source="admin", verification="verified", verified=True,
                 created_at=utcnow(), updated_at=utcnow())
    directory.refresh_key(h)
    db.add(h)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="hospital_create", target=f"hospital:{h.id}", detail={"name": h.name_en}))
    db.commit()
    return hospital_out(h)


class ImportIn(BaseModel):
    format: str = Field(pattern="^(csv|json)$")
    content: str = Field(min_length=2, max_length=1_500_000)
    source: str = Field(default="", max_length=200)


@router.get("/imports/columns")
def columns(user: User = Depends(admin_only)):
    return bulk.COLUMNS | {"max_rows": bulk.MAX_ROWS, "facility_types": list(directory.facility_types())}


@router.post("/imports/{kind}/preview")
def preview(kind: str, body: ImportIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """Checks every row and writes nothing."""
    if kind not in bulk.COLUMNS:
        raise api_error(404, "NOT_FOUND")
    return bulk.summary(bulk.check(db, kind, bulk.parse(body.format, body.content)))


@router.post("/imports/{kind}")
def run_import(kind: str, body: ImportIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    if kind not in bulk.COLUMNS:
        raise api_error(404, "NOT_FOUND")
    if len(body.source.strip()) < 3:
        raise api_error(422, "IMPORT_SOURCE_REQUIRED")
    b = bulk.apply(db, kind, bulk.check(db, kind, bulk.parse(body.format, body.content)), user, body.source.strip(), utcnow())
    db.commit()
    return {"id": b.id, "summary": b.summary}


@router.get("/imports")
def imports(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"id": b.id, "kind": b.kind, "source": b.source, "summary": b.summary, "created_at": iso(b.created_at),
             "rolled_back_at": iso(b.rolled_back_at)}
            for b in db.scalars(select(ImportBatch).order_by(ImportBatch.created_at.desc()).limit(50))]


@router.post("/imports/{bid}/rollback")
def rollback(bid: str, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    b = db.get(ImportBatch, bid)
    if b is None:
        raise api_error(404, "NOT_FOUND")
    res = bulk.rollback(db, b, user, utcnow())
    db.commit()
    return res
