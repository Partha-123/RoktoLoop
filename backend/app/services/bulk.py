"""Admin bulk import (CSV or JSON): validate, show every problem, then import only if it is safe.
Nothing is written by a preview. Each import is one transaction, recorded so it can be rolled back."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.contributions import ContributionError
from roktoloop_core.hospitals import FACILITY_TYPES, OWNERSHIP, fold, is_duplicate, search_key
from roktoloop_core.locations import BD_LAT, BD_LON, LEVELS, can_contain

from ..models import AuditLog, BloodRequest, CustomLocation, DonationRecord, Hospital, ImportBatch, Location, RecurringPlan, User, UserProfile
from . import locations as loc
from .matching import bbox

MAX_ROWS = 2000
COLUMNS = {
    "locations": ["level", "parent_id", "name_en", "name_bn", "aliases", "lat", "lon", "postcode", "source_ref"],
    "hospitals": ["name_en", "name_bn", "facility_type", "ownership", "district", "upazila", "address", "postcode", "phone",
                  "emergency_phone", "website", "lat", "lon", "opening_hours", "has_emergency", "has_blood_bank"],
}


def parse(fmt: str, content: str) -> list[dict]:
    try:
        rows = json.loads(content) if fmt == "json" else list(csv.DictReader(io.StringIO(content.lstrip("﻿"))))
    except (ValueError, csv.Error):
        raise ContributionError("IMPORT_UNREADABLE")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ContributionError("IMPORT_UNREADABLE")
    if len(rows) > MAX_ROWS:
        raise ContributionError("IMPORT_TOO_LARGE", limit=MAX_ROWS)
    return [{str(k).strip(): ("" if v is None else str(v).strip()) for k, v in r.items() if k} for r in rows]


def _coords(r: dict, errs: list[str], required: bool) -> tuple[float | None, float | None]:
    if not r.get("lat") and not r.get("lon") and not required:
        return None, None
    try:
        lat, lon = float(r["lat"]), float(r["lon"])
        if not (math.isfinite(lat) and BD_LAT[0] <= lat <= BD_LAT[1] and BD_LON[0] <= lon <= BD_LON[1]):
            raise ValueError
        return lat, lon
    except (KeyError, ValueError):
        errs.append("COORDINATES_INVALID")
        return None, None


def _flag(v: str) -> bool | None:
    return {"yes": True, "true": True, "1": True, "no": False, "false": False, "0": False}.get(v.lower())


def check(db: Session, kind: str, rows: list[dict]) -> list[dict]:
    """[{row, errors, duplicate_of, data}] for every row."""
    out, unknown = [], set(rows[0]) - set(COLUMNS[kind])
    if kind == "locations":
        parents = loc.by_ids(db, (r.get("parent_id") for r in rows))
        sib = {}
        for x in db.scalars(select(Location).where(Location.parent_id.in_(list(parents)))):
            for n in (x.name_en, x.name_bn, *(x.aliases or [])):
                sib[x.parent_id, x.level, fold(n)] = x.name_en
        for i, r in enumerate(rows, 1):
            errs = ["UNKNOWN_COLUMN:" + c for c in sorted(unknown)] if i == 1 else []
            if not 2 <= len(r.get("name_en", "")) <= 120:
                errs.append("NAME_INVALID")
            p = parents.get(r.get("parent_id", ""))
            if r.get("level") not in LEVELS or r["level"] in ("division", "district"):
                errs.append("LEVEL_INVALID")
            elif p is None:
                errs.append("PARENT_UNKNOWN")
            elif not can_contain(p.level, r["level"]):
                errs.append("PARENT_LEVEL_INVALID")
            lat, lon = _coords(r, errs, False)
            if r.get("postcode") and not (r["postcode"].isdigit() and len(r["postcode"]) == 4):
                errs.append("POSTCODE_INVALID")
            key = (r.get("parent_id"), r.get("level"), fold(r.get("name_en", "")))
            dup = sib.get(key)
            sib.setdefault(key, f"row {i}")
            rid = "ad-" + hashlib.sha256("|".join(map(str, key)).encode()).hexdigest()[:20]
            out.append({"row": i, "name": r.get("name_en", ""), "errors": errs, "duplicate_of": dup, "data": {
                "id": rid, "level": r.get("level"), "parent_id": r.get("parent_id"), "name_en": r.get("name_en", ""),
                "name_bn": r.get("name_bn", ""), "aliases": r.get("aliases", ""), "lat": lat, "lon": lon,
                "postcode": r.get("postcode", ""), "source": "admin", "source_ref": r.get("source_ref", ""),
                "verification": "compiled"}})
        return out
    dists = {fold(n): x for x in db.scalars(select(Location).where(Location.level == "district"))
             for n in (x.name_en, x.name_bn, *(x.aliases or [])) if n}
    upz: dict[tuple, Location] = {}
    for x in db.scalars(select(Location).where(Location.level == "upazila")):
        for n in (x.name_en, x.name_bn, *(x.aliases or [])):
            upz[x.district_id, fold(n)] = x
    accepted: list[tuple[str, float, float]] = []
    for i, r in enumerate(rows, 1):
        errs = ["UNKNOWN_COLUMN:" + c for c in sorted(unknown)] if i == 1 else []
        if not 3 <= len(r.get("name_en", "")) <= 200:
            errs.append("NAME_INVALID")
        if r.get("facility_type") not in FACILITY_TYPES:
            errs.append("FACILITY_TYPE_INVALID")
        if r.get("ownership") and r["ownership"] not in OWNERSHIP:
            errs.append("OWNERSHIP_INVALID")
        d = dists.get(fold(r.get("district", "")))
        u = upz.get((d.id, fold(r["upazila"]))) if d and r.get("upazila") else None
        if d is None:
            errs.append("DISTRICT_UNKNOWN")
        elif r.get("upazila") and u is None:
            errs.append("UPAZILA_NOT_IN_DISTRICT")
        lat, lon = _coords(r, errs, True)
        if r.get("website") and not r["website"].startswith(("http://", "https://")):
            errs.append("WEBSITE_INVALID")
        if r.get("postcode") and not (r["postcode"].isdigit() and len(r["postcode"]) == 4):
            errs.append("POSTCODE_INVALID")
        for k in ("has_emergency", "has_blood_bank"):
            if r.get(k) and _flag(r[k]) is None:
                errs.append(f"{k.upper()}_INVALID")
        dup = None
        if lat is not None and not errs:
            a, b, c, e = bbox(lat, lon, 1.1)
            near = [(h.name_en, h.lat, h.lon) for h in db.scalars(select(Hospital).where(
                Hospital.is_active.is_(True), Hospital.lat.between(a, b), Hospital.lon.between(c, e)))]
            dup = next((n for n, la, lo in near + accepted if is_duplicate(r["name_en"], lat, lon, n, la, lo)[0]), None)
            if not dup:
                accepted.append((r["name_en"], lat, lon))
        out.append({"row": i, "name": r.get("name_en", ""), "errors": errs, "duplicate_of": dup, "data": dict(
            name_en=r.get("name_en", ""), name_bn=r.get("name_bn", "")[:200], facility_type=r.get("facility_type"),
            ownership=r.get("ownership", ""), district=d.name_en if d else "", upazila=u.name_en if u else "",
            division_id=d.division_id if d else None, district_id=d.id if d else None, upazila_id=u.id if u else None,
            address=r.get("address", "")[:300], postcode=r.get("postcode", ""), phone=r.get("phone", "")[:40],
            emergency_phone=r.get("emergency_phone", "")[:40], website=r.get("website", "")[:200], lat=lat, lon=lon,
            opening_hours=r.get("opening_hours", "")[:200], has_emergency=_flag(r.get("has_emergency", "")),
            has_blood_bank=bool(_flag(r.get("has_blood_bank", ""))))})
    return out


def summary(checked: list[dict]) -> dict:
    bad = [c for c in checked if c["errors"]]
    dup = [c for c in checked if not c["errors"] and c["duplicate_of"]]
    return {"rows": len(checked), "valid": len(checked) - len(bad) - len(dup), "duplicates": len(dup), "invalid": len(bad),
            "problems": [{k: c[k] for k in ("row", "name", "errors", "duplicate_of")} for c in (bad + dup)[:200]],
            "sample": [c["name"] for c in checked if not c["errors"] and not c["duplicate_of"]][:10]}


def apply(db: Session, kind: str, checked: list[dict], admin: User, source: str, now: datetime) -> ImportBatch:
    """Invalid rows stop the whole import; duplicates are skipped and reported."""
    s = summary(checked)
    if s["invalid"]:
        raise ContributionError("IMPORT_HAS_ERRORS", invalid=s["invalid"])
    good = [c["data"] for c in checked if not c["duplicate_of"]]
    b = ImportBatch(kind=kind, actor_id=admin.id, source=source, created_at=now)
    db.add(b)
    db.flush()
    if kind == "locations":
        ids = loc.upsert(db, good, now, batch_id=b.id)["created_ids"]
    else:
        ids = []
        for d in good:
            h = Hospital(**d, division="", source="admin", verification="imported", licence=source[:60], created_at=now,
                         updated_at=now, search_key=search_key(d["name_en"], d["name_bn"]))
            div = db.get(Location, d["division_id"]) if d["division_id"] else None
            h.division = div.name_en if div else ""
            db.add(h)
            db.flush()
            ids.append(h.id)
    b.created_ids, b.summary = ids, {k: s[k] for k in ("rows", "duplicates")} | {"imported": len(ids)}
    db.add(AuditLog(actor_id=admin.id, action=f"import_{kind}", target=f"import:{b.id}", detail=b.summary | {"source": source}))
    return b


def rollback(db: Session, b: ImportBatch, admin: User, now: datetime) -> dict:
    """Hide what the import added. Rows already used by people are kept and reported."""
    if b.rolled_back_at:
        raise ContributionError("INVALID_ACTION")
    used: set[str] = set()
    ids = list(b.created_ids)
    for i in range(0, len(ids), 400):
        part = ids[i:i + 400]
        if b.kind == "hospitals":
            cols = (BloodRequest.hospital_id, DonationRecord.hospital_id, RecurringPlan.hospital_id, User.hospital_id)
        else:
            cols = tuple(getattr(UserProfile, f"{s}_id") for s in loc.SLOTS) + (
                CustomLocation.parent_id, Hospital.upazila_id, Hospital.city_corporation_id, Hospital.thana_id)
        for c in cols:
            used |= {v for (v,) in db.execute(select(c).where(c.in_(part)).distinct())}
        model = Hospital if b.kind == "hospitals" else Location
        for x in db.scalars(select(model).where(model.id.in_(part))):
            if x.id not in used:
                x.is_active, x.updated_at = False, now
    b.rolled_back_at = now
    res = {"hidden": len(ids) - len(used), "kept_in_use": len(used)}
    db.add(AuditLog(actor_id=admin.id, action="import_rollback", target=f"import:{b.id}", detail=res))
    return res
