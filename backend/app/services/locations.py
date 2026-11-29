"""Bangladesh location directory: search, hierarchy checks, dataset upsert, user-typed places."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from roktoloop_core.contributions import ContributionError
from roktoloop_core.hospitals import query_terms, search_key
from roktoloop_core.locations import ANCESTORS, CHILDREN, EXCLUSIVE, SLOTS, ancestors, can_contain

from ..models import AuditLog, CustomLocation, Location, User, UserProfile
from .notify import notify

ORDER = {lv: i for i, lv in enumerate(CHILDREN)}


def like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def refresh_key(x: Location) -> None:
    x.search_key = search_key(x.name_en or "", x.name_bn or "", *(x.aliases or []))[:600]


def out(x: Location, names: dict[str, Location] | None = None) -> dict:
    d = {"id": x.id, "level": x.level, "parent_id": x.parent_id, "name_en": x.name_en, "name_bn": x.name_bn,
         "postcode": x.postcode, "verification": x.verification, "source": x.source}
    d |= {f"{a}_id": getattr(x, f"{a}_id") for a in ANCESTORS}
    if names is not None:
        path = [names.get(getattr(x, f"{a}_id") or "") for a in ("city_corporation", "upazila", "district", "division")]
        d["path"] = [{"id": p.id, "level": p.level, "name_en": p.name_en, "name_bn": p.name_bn} for p in path if p and p.id != x.id]
    return d


def by_ids(db: Session, ids) -> dict[str, Location]:
    ids = {i for i in ids if i}
    return {x.id: x for x in db.scalars(select(Location).where(Location.id.in_(ids)))} if ids else {}


def with_paths(db: Session, rows: list[Location]) -> list[dict]:
    names = by_ids(db, (getattr(x, f"{a}_id") for x in rows for a in ANCESTORS))
    return [out(x, names) for x in rows]


def search(db: Session, *, q: str = "", levels: list[str] = (), parent: str = "", under: str = "", offset: int = 0,
           limit: int = 50) -> dict:
    stmt = select(Location).where(Location.is_active.is_(True))
    if levels:
        stmt = stmt.where(Location.level.in_(levels))
    if parent:
        stmt = stmt.where(Location.parent_id == parent)
    if under:
        p = db.get(Location, under)
        if p is None:
            raise ContributionError("LOCATION_UNKNOWN")
        if p.level in ANCESTORS:  # indexed ancestor column
            stmt = stmt.where(getattr(Location, f"{p.level}_id") == under, Location.id != under)
        else:
            stmt = stmt.where(Location.parent_id == under)
    if q.strip():
        folded, skel = query_terms(q)
        if not folded:
            return {"items": [], "has_more": False}
        conds = [Location.search_key.like(f"%{like_escape(folded)}%", escape="\\")]
        if len(skel.replace(" ", "")) >= 2:
            conds.append(Location.search_key.like(f"%{like_escape(skel)}%", escape="\\"))
        if folded.isdigit():
            conds.append(Location.postcode.like(f"{folded}%"))
        starts = Location.search_key.like(f"{like_escape(folded)}%", escape="\\")
        has = Location.search_key.like(f"%{like_escape(folded)}%", escape="\\")
        stmt = stmt.where(or_(*conds)).order_by(~starts, ~has, func.length(Location.name_en))
    stmt = stmt.order_by(Location.name_en, Location.id)
    rows = list(db.scalars(stmt.offset(offset).limit(limit + 1)))
    return {"items": with_paths(db, rows[:limit]), "has_more": len(rows) > limit}


def child_levels(db: Session, parent: str) -> dict[str, int]:
    """Which levels really exist under this place (the form only shows those)."""
    p = db.get(Location, parent)
    if p is None:
        raise ContributionError("LOCATION_UNKNOWN")
    cond = getattr(Location, f"{p.level}_id") == parent if p.level in ANCESTORS else Location.parent_id == parent
    rows = db.execute(select(Location.level, func.count()).where(cond, Location.id != parent, Location.is_active.is_(True))
                      .group_by(Location.level)).all()
    return dict(sorted(((a, b) for a, b in rows), key=lambda r: ORDER[r[0]]))


def validate_slots(db: Session, given: dict[str, str | None]) -> dict[str, str | None]:
    """Check a set of {slot: location id}: each exists, has that level, and everything lies inside everything above it."""
    ids = {s: (given.get(f"{s}_id") or None) for s in SLOTS}
    rows = by_ids(db, ids.values())
    for s, i in ids.items():
        if i and (i not in rows or rows[i].level != s or not rows[i].is_active):
            raise ContributionError("LOCATION_UNKNOWN", field=f"{s}_id")
    for a, b in EXCLUSIVE:
        if ids[a] and ids[b]:
            raise ContributionError("LOCATION_EXCLUSIVE", field=f"{b}_id")
    for s, i in ids.items():
        if not i:
            continue
        x = rows[i]
        for a in ANCESTORS:
            have = getattr(x, f"{a}_id")
            if a == s or not have:
                continue
            if ids[a] is None:
                if any(ids[u] for u, v in EXCLUSIVE if v == a) or any(ids[v] for u, v in EXCLUSIVE if u == a):
                    raise ContributionError("LOCATION_MISMATCH", field=f"{s}_id")
                ids[a] = have  # fill the parents in from the chosen place
            elif ids[a] != have:
                raise ContributionError("LOCATION_MISMATCH", field=f"{s}_id")
        # A place that hangs under a union, ward, thana or municipality must hang under the chosen one.
        p = x.parent_id and db.get(Location, x.parent_id)
        if p and p.level in SLOTS and p.level not in ANCESTORS and ids[p.level] and ids[p.level] != p.id:
            raise ContributionError("LOCATION_MISMATCH", field=f"{s}_id")
        # A place known only down to the district cannot be tied to a different upazila or city by mistake.
        if s not in ANCESTORS and s != "post_office":
            for a in ("upazila", "city_corporation"):
                if ids[a] and not getattr(x, f"{a}_id") and not (s == "thana" and x.parent_id == ids["district"]):
                    raise ContributionError("LOCATION_MISMATCH", field=f"{s}_id")
    return {f"{s}_id": i for s, i in ids.items()}


def centre(db: Session, slots: dict[str, str | None]) -> tuple[float, float] | None:
    """Reference point of the most specific chosen place that has one (upazila or city at least)."""
    for s in ("area", "village", "ward", "union", "municipality", "thana", "city_corporation", "upazila"):
        x = db.get(Location, slots[f"{s}_id"]) if slots.get(f"{s}_id") else None
        if x and x.lat is not None and x.lon is not None:
            return x.lat, x.lon
    return None


# ------------------------------------------------------------------ dataset upsert
def upsert(db: Session, rows: list[dict], now: datetime, *, batch_id: str | None = None) -> dict:
    """Insert/refresh dataset rows (parents before children). Admin-edited rows are never overwritten; nothing is deleted."""
    have = {x.id: x for x in db.scalars(select(Location))}
    parents = {k: {f"{a}_id": getattr(x, f"{a}_id") for a in ANCESTORS} | {"level": x.level} for k, x in have.items()}
    stats = {"added": 0, "updated": 0, "unchanged": 0, "locked": 0, "rejected": 0}
    created, rejected = [], []
    for r in sorted(rows, key=lambda r: ORDER.get(r["level"], 99)):
        pid = r.get("parent_id") or None
        par = parents.get(pid) if pid else None
        if (pid and par is None) or not can_contain(par["level"] if par else "", r["level"]):
            stats["rejected"] += 1
            rejected.append(r["id"])
            continue
        al = r.get("aliases") or []
        f = dict(level=r["level"], parent_id=pid, name_en=r["name_en"][:120], name_bn=(r.get("name_bn") or "")[:120],
                 aliases=[x for x in (al.split("|") if isinstance(al, str) else al) if x][:20],
                 lat=float(r["lat"]) if r.get("lat") not in (None, "") else None,
                 lon=float(r["lon"]) if r.get("lon") not in (None, "") else None, postcode=(r.get("postcode") or "")[:10],
                 source=r["source"], source_ref=(r.get("source_ref") or "")[:80], verification=r["verification"],
                 **ancestors(r["level"], r["id"], par))
        parents[r["id"]] = {f"{a}_id": f[f"{a}_id"] for a in ANCESTORS} | {"level": r["level"]}
        x = have.get(r["id"])
        if x is None:
            x = Location(id=r["id"], created_at=now, updated_at=now, batch_id=batch_id, **f)
            refresh_key(x)
            db.add(x)
            have[x.id] = x
            created.append(x.id)
            stats["added"] += 1
        elif x.locked:
            stats["locked"] += 1
        elif any(getattr(x, k) != v for k, v in f.items()):
            for k, v in f.items():
                setattr(x, k, v)
            refresh_key(x)
            x.updated_at = now
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1
        if len(created) % 2000 == 1999:
            db.flush()
    db.flush()
    return {**stats, "created_ids": created, "rejected_ids": rejected}


def coverage(db: Session) -> dict:
    base = select(Location.level, Location.source, Location.verification, func.count()).where(Location.is_active.is_(True))
    rows = db.execute(base.group_by(Location.level, Location.source, Location.verification)).all()
    by_level: dict[str, int] = {}
    for lv, _, _, n in rows:
        by_level[lv] = by_level.get(lv, 0) + n
    return {"by_level": dict(sorted(by_level.items(), key=lambda r: ORDER[r[0]])),
            "detail": [{"level": a, "source": b, "verification": c, "count": n} for a, b, c, n in sorted(rows)],
            "total": sum(by_level.values())}


# ------------------------------------------------------------------ user-typed places
CUSTOM_LEVELS = ("thana", "municipality", "union", "ward", "village", "area")


def submit_custom(db: Session, user: User, *, level: str, name: str, parent_id: str, postcode: str, now: datetime) -> CustomLocation:
    parent = db.get(Location, parent_id)
    if parent is None or not parent.is_active or level not in CUSTOM_LEVELS:
        raise ContributionError("LOCATION_UNKNOWN")
    if parent.district_id is None or not (can_contain(parent.level, level) or parent.level == "district"):
        raise ContributionError("LOCATION_BAD_PARENT")
    c = CustomLocation(user_id=user.id, level=level, name=" ".join(name.split()), parent_id=parent_id, postcode=postcode,
                       created_at=now)
    db.add(c)
    db.flush()
    return c


def custom_out(db: Session, c: CustomLocation | None) -> dict | None:
    if c is None:
        return None
    p = db.get(Location, c.parent_id)
    return {"id": c.id, "level": c.level, "name": c.name, "postcode": c.postcode, "status": c.status,
            "parent_id": c.parent_id, "parent": with_paths(db, [p])[0] if p else None, "location_id": c.location_id}


def review_custom(db: Session, c: CustomLocation, admin: User, *, action: str, location_id: str = "", name_bn: str = "",
                  parent_id: str = "", now: datetime) -> CustomLocation:
    if c.status != "pending":
        raise ContributionError("INVALID_ACTION")
    if action == "approve":
        parent = db.get(Location, parent_id or c.parent_id)
        if parent is None or not can_contain(parent.level, c.level):
            raise ContributionError("LOCATION_BAD_PARENT")
        x = Location(id=f"cm-{c.id}", level=c.level, parent_id=parent.id, name_en=c.name, name_bn=name_bn, aliases=[],
                     postcode=c.postcode, source="community", source_ref=c.id, verification="approved", locked=True,
                     created_at=now, updated_at=now,
                     **ancestors(c.level, f"cm-{c.id}", {f"{a}_id": getattr(parent, f"{a}_id") for a in ANCESTORS}))
        refresh_key(x)
        db.add(x)
        db.flush()
        c.status, c.location_id = "approved", x.id
    elif action == "link":
        x = db.get(Location, location_id)
        if x is None or x.level != c.level or not x.is_active:
            raise ContributionError("LOCATION_UNKNOWN")
        c.status, c.location_id = "linked", x.id
    elif action == "reject":
        c.status = "rejected"
    else:
        raise ContributionError("INVALID_ACTION")
    c.reviewed_by, c.reviewed_at = admin.id, now
    if c.location_id:  # move the submitter's profile to the structured place, if it still fits their address
        p = db.get(UserProfile, c.user_id)
        if p and p.custom_location_id == c.id:
            slots = {f"{s}_id": getattr(p, f"{s}_id") for s in SLOTS}
            try:
                new = validate_slots(db, slots | {f"{c.level}_id": c.location_id})
                for k, v in new.items():
                    setattr(p, k, v)
                p.custom_location_id = None
            except ContributionError:
                pass
    db.add(AuditLog(actor_id=admin.id, action=f"custom_location_{c.status}", target=f"custom_location:{c.id}",
                    detail={"name": c.name, "location_id": c.location_id}))
    notify(db, c.user_id, "LOCATION_REVIEWED", None, place=c.name, result=c.status)
    return c
