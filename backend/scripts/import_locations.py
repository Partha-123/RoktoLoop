"""Load data/locations*.csv into the database. Repeatable: rows are matched by id, admin edits are kept,
nothing is deleted. With --polygons and --osm-hospitals it also places hospitals in the hierarchy.

    python scripts/import_locations.py --dry-run
    python scripts/import_locations.py --polygons <bgd_admin3.geojson> --osm-hospitals ../logs/osm/facilities.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import Hospital, Location, utcnow  # noqa: E402
from app.services.locations import coverage, upsert  # noqa: E402
from app.services.directory import admin_edits  # noqa: E402
from roktoloop_core.hospitals import classify, ownership  # noqa: E402
from roktoloop_core.locations import Polygons  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "data"


def read() -> list[dict]:
    out = []
    for f in ("locations.csv", "locations_osm.csv"):
        out += list(csv.DictReader((DATA / f).open(encoding="utf-8")))
    return out


def place_hospitals(db, polys: Polygons | None, tags: dict[str, dict]) -> Counter:
    """Structured location from the official polygons (never guessed from the name), and the
    OSM facts the first importer did not store. Rows an admin verified keep their own values."""
    st: Counter = Counter()
    locs = {x.id: x for x in db.scalars(select(Location).where(Location.level.in_(
        ("division", "district", "upazila", "city_corporation"))))}
    edits = admin_edits(db)
    for h in db.scalars(select(Hospital)):
        mine = edits.get(h.id, set())  # values an admin corrected by hand stay
        code = polys.find(h.lat, h.lon) if polys and not h.coords_approx else None
        x = locs.get(code) if code else None
        if polys and x is None:
            st["outside_every_polygon"] += 1
        if x and not mine & {"district_id", "upazila_id", "city_corporation_id", "thana_id"} and (h.verification != "verified" or not h.district_id):
            if h.district and locs[x.district_id].name_en != h.district:
                st["district_corrected"] += 1
            h.division_id, h.district_id = x.division_id, x.district_id
            h.upazila_id, h.city_corporation_id = x.upazila_id, x.city_corporation_id
            h.division, h.district = locs[x.division_id].name_en, locs[x.district_id].name_en
            if x.level == "upazila":
                h.upazila = x.name_en
            st["placed"] += 1
        t = tags.get(h.osm_id or "")
        if t and h.source == "osm" and h.verification != "verified":
            kind = classify(t)
            st["type_changed"] += kind != h.facility_type
            for k, v in dict(facility_type=kind, ownership=ownership(t, kind), postcode=(t.get("addr:postcode") or "")[:10],
                             opening_hours=(t.get("opening_hours") or "")[:200],
                             has_emergency={"yes": True, "no": False}.get(t.get("emergency", "")),
                             emergency_phone=(t.get("emergency:phone") or t.get("contact:emergency") or "")[:40]).items():
                if k not in mine:
                    setattr(h, k, v)
            st["facts_updated"] += 1
    return st


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--polygons", type=Path)
    ap.add_argument("--osm-hospitals", type=Path)
    a = ap.parse_args()
    with SessionLocal() as db:
        s = upsert(db, read(), utcnow())
        print({k: v for k, v in s.items() if k != "created_ids"})
        if a.polygons:
            tags = {}
            if a.osm_hospitals:
                tags = {f"{e['type']}/{e['id']}": e.get("tags", {}) for e in json.loads(a.osm_hospitals.read_text())["elements"]}
            print("hospitals:", dict(place_hospitals(db, Polygons.load(a.polygons, "adm3_pcode"), tags)))
        db.flush()
        print(coverage(db)["by_level"])
        if a.dry_run:
            db.rollback()
            print("dry run: nothing written")
        else:
            db.commit()


if __name__ == "__main__":
    main()
