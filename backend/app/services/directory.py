"""Nationwide hospital directory: search, community suggestions, admin review,
merge, coverage statistics. Every screen (request form, hospital pages, map,
QDPA, admin) reads hospitals through here or the same table.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from roktoloop_core.contributions import ContributionError
from roktoloop_core.geo import haversine_km
from roktoloop_core.hospitals import FACILITY_TYPES, NOT_HOSPITALS, query_terms, search_key

from ..models import (
    AuditLog, BadgeAward, BloodRequest, DonationRecord, Hospital, Location, RecurringPlan, User,
)
from .matching import bbox
from .notify import notify

LISTED = ("imported", "suggested", "verified")
OSM_LICENCE = "ODbL-1.0 (© OpenStreetMap contributors)"


def listed():
    return (Hospital.is_active.is_(True), Hospital.verification.in_(LISTED))


def refresh_key(h: Hospital) -> None:
    h.search_key = search_key(h.name_en or "", h.name_bn or "", *(h.aliases or []))


def card(h: Hospital, km: float | None = None) -> dict:
    """Small payload for typeahead and lists (slow networks)."""
    d = {"id": h.id, "name_en": h.name_en, "name_bn": h.name_bn, "area": h.area, "district": h.district,
         "upazila": h.upazila, "division": h.division, "type": h.facility_type, "verification": h.verification,
         "verified": h.verification == "verified", "lat": round(h.lat, 5), "lon": round(h.lon, 5),
         "coords_approx": h.coords_approx, "ownership": h.ownership, "has_blood_bank": h.has_blood_bank,
         "has_emergency": h.has_emergency, "phone": h.phone, "address": h.address, "source": h.source}
    if km is not None:
        d["distance_km"] = round(km, 1)
    return d


def search(db: Session, *, q: str = "", division: str = "", district: str = "", upazila: str = "",
           facility_type: str = "", near: tuple[float, float] | None = None, offset: int = 0,
           limit: int = 20, ids: list[str] | None = None, location: str = "", ownership: str = "", kind: str = "",
           blood_bank: bool = False, emergency: bool = False, verified: bool = False, sort: str = "") -> dict:
    stmt = select(Hospital).where(*listed())
    if ids is not None:
        stmt = stmt.where(Hospital.id.in_(ids[:20]))
    if q.strip():
        folded, skel = query_terms(q)
        conds = [Hospital.search_key.like(f"%{folded}%")]
        if len(skel.replace(" ", "")) >= 2:
            conds.append(Hospital.search_key.like(f"%{skel}%"))
        stmt = stmt.where(or_(*conds, Hospital.area.ilike(f"%{q.strip()}%")))
    for col, val in ((Hospital.division, division), (Hospital.district, district), (Hospital.upazila, upazila)):
        if val:
            stmt = stmt.where(col == val)
    if location:
        x = db.get(Location, location)
        if x is None or x.level not in ("division", "district", "upazila", "city_corporation", "thana"):
            return {"items": [], "has_more": False, "total": 0}
        stmt = stmt.where(getattr(Hospital, f"{x.level}_id") == location)
    if ownership:
        stmt = stmt.where(Hospital.ownership == ownership)
    if kind == "hospital":
        stmt = stmt.where(Hospital.facility_type.not_in(NOT_HOSPITALS))
    elif kind == "other":
        stmt = stmt.where(Hospital.facility_type.in_(NOT_HOSPITALS))
    if blood_bank:
        stmt = stmt.where(Hospital.has_blood_bank.is_(True))
    if emergency:
        stmt = stmt.where(Hospital.has_emergency.is_(True))
    if verified:
        stmt = stmt.where(Hospital.verification == "verified")
    if facility_type:
        stmt = stmt.where(Hospital.facility_type == facility_type)
    if near:
        lat, lon = near
        rows: list[tuple[Hospital, float]] = []
        for km in (5, 15, 40, 120):  # widen until enough results
            a, b, c, d = bbox(lat, lon, km)
            rows = [(h, haversine_km(lat, lon, h.lat, h.lon)) for h in db.scalars(
                stmt.where(Hospital.lat.between(a, b), Hospital.lon.between(c, d)))]
            rows = [r for r in rows if r[1] <= km]
            if len(rows) >= offset + limit:
                break
        rows.sort(key=lambda r: r[1])
        page = rows[offset:offset + limit]
        return {"items": [card(h, km) for h, km in page], "has_more": len(rows) > offset + limit, "total": len(rows)}
    order = [Hospital.verification != "verified"]
    if q.strip():  # names that start with the query, then shorter (more specific) names first
        order.append(~Hospital.search_key.like(f"{query_terms(q)[0]}%"))
        order.append(func.length(Hospital.name_en))
    if sort == "name":
        order = []
    elif sort == "updated":
        order = [Hospital.updated_at.desc()]
    order += [Hospital.facility_type == "clinic", Hospital.name_en, Hospital.id]
    if sort == "name":
        order = [Hospital.name_en, Hospital.id]
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    page = list(db.scalars(stmt.order_by(*order).offset(offset).limit(limit + 1)))
    return {"items": [card(h) for h in page[:limit]], "has_more": len(page) > limit, "total": total}


def areas(db: Session) -> list[dict]:
    rows = db.execute(select(Hospital.division, Hospital.district, Hospital.upazila, func.count())
                      .where(*listed()).group_by(Hospital.division, Hospital.district, Hospital.upazila)).all()
    out: dict[str, dict] = {}
    for div, dis, upa, n in rows:
        dv = out.setdefault(div or "", {"division": div or "", "count": 0, "districts": {}})
        dv["count"] += n
        ds = dv["districts"].setdefault(dis or "", {"district": dis or "", "count": 0, "upazilas": {}})
        ds["count"] += n
        if upa:
            ds["upazilas"][upa] = ds["upazilas"].get(upa, 0) + n
    return [{"division": d["division"], "count": d["count"],
             "districts": [{"district": s["district"], "count": s["count"],
                            "upazilas": [{"upazila": u, "count": c} for u, c in sorted(s["upazilas"].items())]}
                           for s in sorted(d["districts"].values(), key=lambda x: x["district"])]}
            for d in sorted(out.values(), key=lambda x: x["division"])]


def coverage(db: Session) -> dict:
    base = select(func.count()).select_from(Hospital).where(*listed())
    by_type = dict(db.execute(select(Hospital.facility_type, func.count()).where(*listed())
                              .group_by(Hospital.facility_type)).all())
    by_ver = dict(db.execute(select(Hospital.verification, func.count()).where(Hospital.is_active.is_(True))
                             .group_by(Hospital.verification)).all())
    by_source = dict(db.execute(select(Hospital.source, func.count()).where(*listed())
                                .group_by(Hospital.source)).all())
    by_div = dict(db.execute(select(Hospital.division, func.count()).where(*listed())
                             .group_by(Hospital.division)).all())
    by_dis = db.execute(select(Hospital.division, Hospital.district, func.count()).where(*listed())
                        .group_by(Hospital.division, Hospital.district)).all()
    return {
        "total": db.scalar(base),
        "by_type": by_type, "by_verification": by_ver, "by_source": by_source,
        "by_division": {k or "unknown": v for k, v in by_div.items()},
        "districts_with_data": len({d for _, d, _ in by_dis if d}),
        "by_district": [{"division": a or "", "district": b or "", "count": c} for a, b, c in
                        sorted(by_dis, key=lambda r: (r[0] or "", r[1] or ""))],
        "missing_bangla_name": db.scalar(base.where(Hospital.name_bn == "")),
        "approximate_location": db.scalar(base.where(Hospital.coords_approx.is_(True))),
        "missing_district": db.scalar(base.where(Hospital.district == "")),
        "pending_suggestions": by_ver.get("suggested", 0),
    }


def district_centre(db: Session, district: str) -> tuple[float, float] | None:
    row = db.execute(select(func.avg(Hospital.lat), func.avg(Hospital.lon)).where(
        Hospital.district == district, Hospital.coords_approx.is_(False), *listed())).first()
    if row is None or row[0] is None:
        return None
    return float(row[0]), float(row[1])


def suggest(db: Session, *, user: User, name: str, district: str, lat: float | None, lon: float | None,
            name_bn: str = "", now: datetime) -> Hospital:
    name = " ".join(name.split())
    if len(name) < 3:
        raise ContributionError("HOSPITAL_NAME_TOO_SHORT")
    known = {d for (d,) in db.execute(select(Hospital.district).where(Hospital.district != "").distinct())}
    if district not in known:
        raise ContributionError("UNKNOWN_DISTRICT")
    approx = lat is None or lon is None
    if approx:
        centre = district_centre(db, district)
        if centre is None:
            raise ContributionError("LOCATION_REQUIRED")
        lat, lon = centre
    division = db.scalar(select(Hospital.division).where(Hospital.district == district, Hospital.division != "")
                         .limit(1)) or ""
    loc = db.scalar(select(Location).where(Location.level == "district", Location.name_en == district))
    h = Hospital(district_id=loc.id if loc else None, division_id=loc.parent_id if loc else None, name_en=name[:200], name_bn=name_bn[:200], district=district, division=division, lat=lat, lon=lon,
                 source="community", verification="suggested", verified=False, coords_approx=approx,
                 suggested_by=user.id, created_at=now, updated_at=now, facility_type="hospital")
    refresh_key(h)
    db.add(h)
    db.flush()
    db.add(AuditLog(actor_id=user.id, action="suggest_hospital", target=f"hospital:{h.id}",
                    detail={"name": name, "district": district, "pin": not approx}))
    for (uid_,) in db.execute(select(User.id).where(User.role == "admin", User.is_active.is_(True))):
        notify(db, uid_, "HOSPITAL_SUGGESTED", None, hospital=h.name_en)
    return h


def review(db: Session, h: Hospital, action: str, admin: User, now: datetime, note: str = "") -> Hospital:
    if action == "approve":
        h.verification, h.verified = "verified", True
    elif action == "reject":
        h.verification, h.verified, h.is_active = "rejected", False, False
    elif action == "deactivate":
        h.is_active = False
    elif action == "activate":
        h.is_active = True
    else:
        raise ContributionError("INVALID_ACTION")
    h.updated_at = now
    db.add(AuditLog(actor_id=admin.id, action=f"hospital_{action}", target=f"hospital:{h.id}", detail={"note": note}))
    if h.suggested_by and action in ("approve", "reject"):
        notify(db, h.suggested_by, "HOSPITAL_SUGGESTION_" + ("APPROVED" if action == "approve" else "REJECTED"),
               None, hospital=h.name_en)
    return h


def merge(db: Session, src: Hospital, dst: Hospital, admin: User, now: datetime) -> dict:
    """Move everything that points at `src` to `dst`, keep `src` as a hidden
    'merged' row (history), and re-compute badges of affected donors."""
    if src.id == dst.id:
        raise ContributionError("MERGE_SAME_HOSPITAL")
    if dst.verification in ("merged", "rejected") or not dst.is_active:
        raise ContributionError("MERGE_TARGET_INACTIVE")
    moved = {}
    moved["requests"] = db.execute(update(BloodRequest).where(BloodRequest.hospital_id == src.id)
                                   .values(hospital_id=dst.id)).rowcount
    moved["plans"] = db.execute(update(RecurringPlan).where(RecurringPlan.hospital_id == src.id)
                                .values(hospital_id=dst.id)).rowcount
    moved["staff"] = db.execute(update(User).where(User.hospital_id == src.id).values(hospital_id=dst.id)).rowcount
    donors = [d for (d,) in db.execute(select(DonationRecord.donor_id).where(DonationRecord.hospital_id == src.id)
                                       .distinct())]
    moved["donations"] = db.execute(update(DonationRecord).where(DonationRecord.hospital_id == src.id)
                                    .values(hospital_id=dst.id)).rowcount
    dst.aliases = list(dict.fromkeys([*(dst.aliases or []), src.name_en, *(src.aliases or [])]))[:30]
    if not dst.name_bn and src.name_bn:
        dst.name_bn = src.name_bn
    refresh_key(dst)
    src.verification, src.is_active, src.merged_into_id, src.updated_at = "merged", False, dst.id, now
    dst.updated_at = now
    db.add(AuditLog(actor_id=admin.id, action="hospital_merge", target=f"hospital:{src.id}",
                    detail={"into": dst.id, **moved}))
    from .donations import lock_user, recompute_badges
    for d in donors:  # old hospital badge rows are revoked, counts move to the target hospital
        lock_user(db, d)
        recompute_badges(db, d, now, actor_id=admin.id)
    db.execute(update(BadgeAward).where(BadgeAward.key == f"h:{src.id}", BadgeAward.revoked_at.is_(None))
               .values(revoked_at=now, count=0))
    return moved


def admin_edits(db: Session) -> dict[str, set[str]]:
    """Fields an admin changed by hand, per hospital (from the audit log). Imports must not overwrite them."""
    out: dict[str, set[str]] = {}
    for target, detail in db.execute(select(AuditLog.target, AuditLog.detail).where(AuditLog.action == "edit_hospital")):
        out.setdefault(target.removeprefix("hospital:"), set()).update(detail or {})
    return out


def facility_types() -> tuple[str, ...]:
    return FACILITY_TYPES
