"""Nationwide hospital & health-facility import from OpenStreetMap (Overpass API).

    python scripts/import_hospitals_osm.py                       # all of Bangladesh
    python scripts/import_hospitals_osm.py --cache ../logs/osm   # reuse/save the raw downloads
    python scripts/import_hospitals_osm.py --dry-run             # report only, write nothing

Repeatable and non-destructive:
  * rows are matched by OSM id and updated; nothing is ever deleted (a place
    missing from a later extract is only reported, an admin decides);
  * admin-entered and community rows are never overwritten, only empty fields
    (Bangla name, district) are filled when OSM has them;
  * near-duplicates (fuzzy name + distance) are merged into one row and the
    other spelling is kept as an alias.
Every row records source=osm and the licence. Coordinates and names come only
from OSM; nothing is invented. Division / district / upazila come from the
OSM administrative boundary the facility lies in.

Data © OpenStreetMap contributors, available under the Open Database Licence
(ODbL 1.0). Attribution is shown on the map and in the hospital directory.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import Hospital  # noqa: E402
from app.services.directory import admin_edits  # noqa: E402
from roktoloop_core.hospitals import classify, is_duplicate, search_key  # noqa: E402

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
LICENCE = "ODbL-1.0 (© OpenStreetMap contributors)"
AREA = 'area["ISO3166-1"="BD"][admin_level=2]->.bd;'
SELECT = ('(nwr["amenity"~"^(hospital|clinic)$"](area.X);'
          'nwr["healthcare"~"^(hospital|clinic|blood_donation|laboratory|centre)$"](area.X););')
FACILITIES_Q = f'[out:json][timeout:600];{AREA}{SELECT.replace("X", "bd")}out center tags;'
AREAS_Q = (f'[out:json][timeout:900];{AREA}rel(area.bd)["boundary"="administrative"]["admin_level"~"^(4|5|6)$"];'
           f'map_to_area->.as;foreach.as->.a(.a out tags;{SELECT.replace("X", "a")}out ids;);')
SUFFIXES = (" Division", " District", " Upazila", " Upazilla", " Subdistrict", " Zila", " Hill District", " Hill")
SPELLING = {"Chittagong": "Chattogram", "Comilla": "Cumilla", "Jessore": "Jashore", "Bogra": "Bogura",
            "Barisal": "Barishal", "Chapainawabganj": "Chapai Nawabganj", "Khagrachari": "Khagrachhari",
            "Jhalokathi": "Jhalokati"}


def overpass(query: str, label: str) -> dict:
    last: Exception | None = None
    for url in OVERPASS_MIRRORS:
        try:
            print(f"  fetching {label} from {url} ...")
            r = httpx.post(url, data={"data": query}, timeout=1000,
                           headers={"User-Agent": "RoktoLoop-student-project/0.2 (hospital directory import)"})
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            print(f"  {url} failed: {e.__class__.__name__}; trying next mirror")
            last = e
    raise SystemExit(f"All Overpass mirrors failed: {last}")


def load(cache: Path | None, name: str, query: str) -> dict:
    if cache and (cache / name).exists():
        print(f"  using cached {cache / name}")
        return json.loads((cache / name).read_text())
    data = overpass(query, name)
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / name).write_text(json.dumps(data))
    return data


def clean_area(name: str) -> str:
    for s in SUFFIXES:
        if name.endswith(s):
            name = name[: -len(s)]
    return SPELLING.get(name.strip(), name.strip())


def area_map(areas: dict) -> dict[str, dict[int, tuple[str, str]]]:
    """'node/123' -> {4: (division_en, bn), 5: (district..), 6: (upazila..)}."""
    out: dict[str, dict[int, tuple[str, str]]] = defaultdict(dict)
    level, cur = None, None
    for e in areas["elements"]:
        if e["type"] == "area":
            t = e.get("tags", {})
            level = int(t.get("admin_level", 0))
            cur = (clean_area(t.get("name:en") or t.get("name") or ""), t.get("name:bn", ""))
            continue
        if level and cur:
            out[f"{e['type']}/{e['id']}"][level] = cur
    return out


def import_elements(db, facilities: list[dict], admin: dict, now: datetime) -> Counter:
    """Insert/refresh hospitals from OSM elements. Pure database work, no network
    (tested in tests/test_features.py)."""
    stats: Counter = Counter()
    edited = admin_edits(db)
    existing = list(db.scalars(select(Hospital)))
    by_osm = {h.osm_id: h for h in existing if h.osm_id}
    grid: dict[tuple[int, int], list[Hospital]] = defaultdict(list)  # ~1 km buckets for duplicate checks
    for h in existing:
        if h.is_active:
            grid[(int(h.lat * 100), int(h.lon * 100))].append(h)
    seen: set[str] = set()

    def nearby(lat: float, lon: float) -> list[Hospital]:
        gy, gx = int(lat * 100), int(lon * 100)
        return [h for dy in (-1, 0, 1) for dx in (-1, 0, 1) for h in grid.get((gy + dy, gx + dx), [])]

    for e in facilities:
        t = e.get("tags", {})
        name_en = (t.get("name:en") or t.get("name") or "").strip()
        lat = e.get("lat") or e.get("center", {}).get("lat")
        lon = e.get("lon") or e.get("center", {}).get("lon")
        if not name_en:
            stats["skipped_no_name"] += 1
            continue
        if lat is None or lon is None:
            stats["skipped_no_coordinates"] += 1
            continue
        osm_id = f"{e['type']}/{e['id']}"
        seen.add(osm_id)
        name_bn = (t.get("name:bn") or (t.get("name") if t.get("name") != name_en else "") or "").strip()
        if name_bn and not any("ঀ" <= ch <= "৿" for ch in name_bn):
            name_bn = ""  # only keep real Bangla script as the Bangla name
        areas = admin.get(osm_id, {})
        division, district, upazila = (areas.get(4, ("", ""))[0], areas.get(5, ("", ""))[0],
                                       areas.get(6, ("", ""))[0])
        if not district and t.get("addr:district"):
            district = clean_area(t["addr:district"])
        fields = dict(
            name_en=name_en[:200], name_bn=name_bn[:200], lat=lat, lon=lon, facility_type=classify(t),
            division=division, district=district, upazila=upazila[:80],
            area=(t.get("addr:suburb") or t.get("addr:city") or upazila or "")[:120],
            address=", ".join(x for x in (t.get("addr:full") or t.get("addr:street"), t.get("addr:city")) if x)[:300],
            phone=(t.get("phone") or t.get("contact:phone") or "")[:40],
            website=(t.get("website") or t.get("contact:website") or "")[:200],
            has_blood_bank=t.get("healthcare") == "blood_donation" or "blood bank" in name_en.lower(),
        )
        h = by_osm.get(osm_id)
        if h is not None:  # refresh an earlier OSM import
            for k, v in fields.items():
                if k in ("name_en", "lat", "lon") and h.verification == "verified":
                    continue  # an admin checked this row: keep their name and position
                if k in edited.get(h.id, ()):
                    continue  # an admin corrected this value
                setattr(h, k, v)
            h.licence, h.updated_at = LICENCE, now
            h.search_key = search_key(h.name_en, h.name_bn, *(h.aliases or []))
            stats["updated"] += 1
            continue
        dup = None
        for other in nearby(lat, lon):
            same, _, _ = is_duplicate(name_en, lat, lon, other.name_en, other.lat, other.lon)
            if same:
                dup = other
                break
        if dup is not None:  # same place mapped twice (or already entered by an admin)
            if name_en.lower() != dup.name_en.lower():
                dup.aliases = list(dict.fromkeys([*(dup.aliases or []), name_en]))[:30]
            for k in ("name_bn", "district", "division", "upazila", "phone", "website"):
                if not getattr(dup, k) and fields[k] and k not in edited.get(dup.id, ()):
                    setattr(dup, k, fields[k])
            dup.search_key = search_key(dup.name_en, dup.name_bn, *(dup.aliases or []))
            stats["duplicates_merged"] += 1
            continue
        h = Hospital(osm_id=osm_id, source="osm", verification="imported", verified=False, licence=LICENCE,
                     created_at=now, updated_at=now, **fields)
        h.search_key = search_key(h.name_en, h.name_bn)
        db.add(h)
        grid[(int(lat * 100), int(lon * 100))].append(h)
        by_osm[osm_id] = h
        stats["added"] += 1
    stats["previous_osm_rows_not_in_this_extract"] = sum(1 for k in by_osm if k not in seen)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=None, help="directory to save/reuse raw Overpass JSON")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path, default=Path(__file__).resolve().parents[2] / "logs")
    a = ap.parse_args()
    from app.db import init_db
    init_db()

    facilities = load(a.cache, "facilities.json", FACILITIES_Q)["elements"]
    admin = area_map(load(a.cache, "areas.json", AREAS_Q))
    print(f"  {len(facilities)} OSM facilities, {len(admin)} with an administrative area")

    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    with SessionLocal() as db:
        stats = import_elements(db, facilities, admin, now)
        if a.dry_run:
            db.rollback()
            print("  dry run: nothing written")
        else:
            db.commit()
        from app.services.directory import coverage
        cov = coverage(db)

    print("  " + ", ".join(f"{k}={v}" for k, v in sorted(stats.items())))
    report = [f"# Hospital directory coverage ({now:%Y-%m-%d %H:%M} UTC)", "",
              "Source: OpenStreetMap via Overpass API, © OpenStreetMap contributors, ODbL 1.0.", "",
              "| Import step | Count |", "| --- | --- |", f"| OSM facilities fetched | {len(facilities)} |"]
    report += [f"| {k.replace('_', ' ')} | {v} |" for k, v in sorted(stats.items())]
    report += ["", f"**Listed in the directory now: {cov['total']}** "
               f"({cov['districts_with_data']} of 64 districts have at least one).", "",
               "| Check | Count |", "| --- | --- |",
               f"| Missing Bangla name | {cov['missing_bangla_name']} |",
               f"| Missing district | {cov['missing_district']} |",
               f"| Approximate location (community suggestion without a pin) | {cov['approximate_location']} |", "",
               "| Facility type | Count |", "| --- | --- |"]
    report += [f"| {k} | {v} |" for k, v in sorted(cov["by_type"].items(), key=lambda x: -x[1])]
    report += ["", "| Division | Count |", "| --- | --- |"]
    report += [f"| {k} | {v} |" for k, v in sorted(cov["by_division"].items())]
    report += ["", "| Division | District | Count |", "| --- | --- | --- |"]
    report += [f"| {r['division'] or '?'} | {r['district'] or '?'} | {r['count']} |" for r in cov["by_district"]]
    a.report.mkdir(parents=True, exist_ok=True)
    out = a.report / f"hospital-coverage-{now:%Y-%m-%d}.md"
    out.write_text("\n".join(report) + "\n")
    print(f"  coverage report: {out}")


if __name__ == "__main__":
    main()
