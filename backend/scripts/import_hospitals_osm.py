"""Import hospitals (with coordinates) from OpenStreetMap via the free Overpass API.

    python scripts/import_hospitals_osm.py                 # Dhaka + Savar
    python scripts/import_hospitals_osm.py --bbox 24.70,90.35,24.80,90.45 --district Mymensingh

Imported rows are marked source=osm, verified=false. An admin should check
names and positions before marking them verified. Map data © OpenStreetMap
contributors (ODbL).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.models import Hospital  # noqa: E402

# Public, free Overpass endpoints; tried in order (the main one is often busy).
OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
DEFAULT_BBOX = "23.65,90.20,23.95,90.52"  # Dhaka city + Savar


def fetch(bbox: str) -> list[dict]:
    q = f"""[out:json][timeout:60];
    (node["amenity"="hospital"]({bbox}); way["amenity"="hospital"]({bbox}); relation["amenity"="hospital"]({bbox}););
    out center tags;"""
    last: Exception | None = None
    for url in OVERPASS_MIRRORS:
        try:
            r = httpx.post(url, data={"data": q}, timeout=90, headers={"User-Agent": "RoktoLoop-student-project/0.1"})
            r.raise_for_status()
            return r.json()["elements"]
        except (httpx.HTTPError, ValueError) as e:  # try the next mirror
            print(f"  {url} failed: {e.__class__.__name__}; trying next mirror")
            last = e
    raise SystemExit(f"All Overpass mirrors failed: {last}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", default=DEFAULT_BBOX, help="south,west,north,east")
    ap.add_argument("--district", default="Dhaka")
    a = ap.parse_args()
    init_db()
    els = fetch(a.bbox)
    added = updated = 0
    with SessionLocal() as db:
        for e in els:
            t = e.get("tags", {})
            name_en = t.get("name:en") or t.get("name")
            if not name_en:
                continue
            lat = e.get("lat") or e.get("center", {}).get("lat")
            lon = e.get("lon") or e.get("center", {}).get("lon")
            if lat is None or lon is None:
                continue
            osm_id = f"{e['type']}/{e['id']}"
            h = db.scalar(select(Hospital).where(Hospital.osm_id == osm_id))
            if h is None:
                h = Hospital(osm_id=osm_id, source="osm", verified=False, lat=lat, lon=lon, name_en=name_en)
                db.add(h)
                added += 1
            else:
                updated += 1
            h.name_en, h.lat, h.lon = name_en[:200], lat, lon
            h.name_bn = (t.get("name:bn") or (t.get("name") if t.get("name") != name_en else "") or "")[:200]
            h.area = (t.get("addr:suburb") or t.get("addr:city") or t.get("addr:district") or "")[:120]
            h.district = a.district
            h.address = ", ".join(x for x in (t.get("addr:street"), t.get("addr:city")) if x)[:300]
            h.phone = (t.get("phone") or t.get("contact:phone") or "")[:40]
            short = name_en.replace("College", "").replace("Hospital", "").replace("  ", " ").strip()
            h.aliases = sorted({short, name_en.split(",")[0]} - {name_en})
        db.commit()
    print(f"OpenStreetMap: {len(els)} elements, {added} hospitals added, {updated} updated")


if __name__ == "__main__":
    main()
