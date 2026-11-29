"""Build data/locations.csv and data/locations_osm.csv from downloaded open datasets.

    python scripts/build_locations.py --src <folder>

<folder> layout (URLs and licences are in docs/LOCATIONS.md):
  nuhil/  divisions, districts, upazilas, unions, city_corporations, postcodes .csv, bbs_admin4_points.csv
  iqbal/bangladesh-geo.json      pourashavas
  hdxg/bgd_admin3.geojson        BBS/UN OCHA upazila + city corporation polygons
  osm/r1.json                    Overpass: place=* nodes in Bangladesh

Nothing is invented: every row comes from one of these files and names its source.
OpenStreetMap rows are kept in their own file because they stay under the ODbL.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from roktoloop_core.hospitals import fold, skeleton  # noqa: E402
from roktoloop_core.locations import Polygons  # noqa: E402

FIELDS = ["id", "level", "parent_id", "name_en", "name_bn", "aliases", "lat", "lon", "postcode", "source", "source_ref",
          "verification"]
# Spelling used everywhere else in RoktoLoop; the source spelling becomes an alias.
RENAME = {"Chapainababganj": "Chapai Nawabganj", "Netrakona": "Netrokona"}
OLD = {"Chattogram": ["Chittagong"], "Cumilla": ["Comilla"], "Jashore": ["Jessore"], "Bogura": ["Bogra"],
       "Barishal": ["Barisal"], "Chapai Nawabganj": ["Chapainawabganj"], "Jhalokati": ["Jhalakathi"],
       "Cox's Bazar": ["Coxsbazar", "Coxs Bazar"]}
# BBS ward points are 2011 census. Dhaka was renumbered when it was split into two city
# corporations, so its old numbers would be wrong today and are left out.
WARD_CITIES = {"BD1006": "BD10065000", "BD2015": "BD20151600", "BD4047": "BD40473300", "BD5081": "BD50816600",
               "BD6091": "BD60915000"}
BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def norm(s: str) -> str:
    s = re.sub(r"\b(municipality|pou?rashava|paurashava|sadar)\b", " ", fold(s))
    s = " ".join(s.split())
    for a, b in (("gonj", "ganj"), ("shw", "sw"), ("oo", "u"), ("ee", "i"), ("sh", "s"), ("th", "t"), ("o", "a")):
        s = s.replace(a, b)
    return s


def like(a: str, b: str) -> float:
    return max(SequenceMatcher(None, norm(a), norm(b)).ratio(), 0.97 * SequenceMatcher(None, skeleton(a), skeleton(b)).ratio())


def rows(p: Path) -> list[list[str]]:
    return list(csv.reader(p.open(encoding="utf-8")))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    a = ap.parse_args()
    s, out, osm, notes = a.src, [], [], Counter()

    def add(into, id, level, parent, en, bn="", aliases=(), lat="", lon="", postcode="", source="", ref="", ver="official"):
        into.append({"id": id, "level": level, "parent_id": parent, "name_en": en.strip(), "name_bn": bn.strip(),
                     "aliases": "|".join(dict.fromkeys(x for x in aliases if x and x != en)), "lat": lat, "lon": lon,
                     "postcode": postcode, "source": source, "source_ref": ref, "verification": ver})

    dv = {r[0]: r for r in rows(s / "nuhil/divisions.csv")}
    for r in dv.values():
        add(out, r[4], "division", "", r[1], r[2], OLD.get(r[1], ()), r[5], r[6], "", "bbs", r[4])
    ds = {r[0]: r for r in rows(s / "nuhil/districts.csv")}
    for r in ds.values():
        name = RENAME.get(r[2], r[2])
        add(out, r[7], "district", dv[r[1]][4], name, r[3], [r[2], *OLD.get(name, [])], r[4], r[5], "", "bbs", r[7])
    up = {r[0]: r for r in rows(s / "nuhil/upazilas.csv")}
    for r in up.values():
        add(out, r[5], "upazila", ds[r[1]][7], r[2], r[3], (), r[6], r[7], "", "bbs", r[5])
    cc = {r[0]: r for r in rows(s / "nuhil/city_corporations.csv")}
    for r in cc.values():
        add(out, r[6], "city_corporation", ds[r[2]][7], r[3], r[4], (), r[7], r[8], "", "bbs", r[6])
    seen = set()
    for r in rows(s / "nuhil/unions.csv"):
        if (r[1], fold(r[2]), r[3]) in seen:
            notes["duplicate_unions_skipped"] += 1
            continue
        seen.add((r[1], fold(r[2]), r[3]))
        # A BBS code means the union was matched to the official list; without one it is "compiled".
        add(out, f"un-{r[0]}", "union", up[r[1]][5], r[2], r[3], (), r[6], r[7], "", "portal", r[5] or r[4],
            "official" if r[5] else "compiled")

    polys = Polygons.load(s / "hdxg/bgd_admin3.geojson", "adm3_pcode")
    adm3 = {r[5] for r in up.values()}
    pts = list(csv.DictReader((s / "nuhil/bbs_admin4_points.csv").open(encoding="utf-8")))
    thanas, wards = defaultdict(list), defaultdict(list)
    for p in pts:
        if p["kind"] == "ward" and re.match(r"Ward No", p["name"]):
            if p["v03_adm3_pcode"] not in adm3:
                thanas[p["v03_adm3_pcode"], p["adm3_name"], p["adm2_pcode"]].append((float(p["lat"]), float(p["lon"])))
            city = WARD_CITIES.get(p["adm2_pcode"])
            m = re.match(r"Ward No-(\d+)", p["name"])
            if city and m and "rest" not in p["name"].lower():
                wards[city, int(m[1])].append((float(p["lat"]), float(p["lon"])))
            elif m:
                notes["dhaka_old_wards_left_out"] += 1
    cities = {r[6] for r in cc.values()}
    for (code, name, dist), pp in sorted(thanas.items()):
        inside = Counter(c for c in (polys.find(*x) for x in pp) if c in cities)
        lat, lon = (round(sum(v) / len(pp), 6) for v in zip(*pp))
        add(out, f"th-{code}", "thana", inside.most_common(1)[0][0] if inside else dist, name, "", (), lat, lon, "", "bbs", code)
    for (city, no), pp in sorted(wards.items()):
        lat, lon = (round(sum(v) / len(pp), 6) for v in zip(*pp))
        add(out, f"wd-{city}-{no:02d}", "ward", city, f"Ward No. {no}", f"ওয়ার্ড নং {str(no).translate(BN)}", (), lat, lon,
            "", "bbs", f"{city} ward {no} (2011)")

    bbs_muni = defaultdict(list)
    for p in pts:
        if p["kind"] == "paurashava":
            bbs_muni[p["v03_adm3_pcode"]].append(p)
    covered = set()
    for d in (x for v in json.loads((s / "iqbal/bangladesh-geo.json").read_text()) for x in v["districts"]):
        dist = max(ds.values(), key=lambda r: max(like(r[2], d["name"]), *(like(o, d["name"]) for o in OLD.get(RENAME.get(r[2], r[2]), ["-"]))))
        cand = [r for r in up.values() if r[1] == dist[0]]
        for u in d["upazilas"]:
            for m in u["pourashavas"]:
                best = max(cand, key=lambda r: (fold(r[2]) == fold(u["name"])) + max(like(r[2], u["name"]), like(r[3], u["bn_name"])))
                if max(like(best[2], u["name"]), like(best[3], u["bn_name"])) < 0.7:
                    notes["pourashava_upazila_not_matched"] += 1
                    print("  unmatched:", d["name"], u["name"], m["name"], "best", best[2])
                    continue
                hits = [p for p in bbs_muni[best[5]] if p["name"] == "Paurashava" or like(p["name"], m["name"]) >= 0.75]
                h = hits[0] if hits else None
                covered.add(best[5])
                add(out, f"mu-{best[5]}-{re.sub('[^a-z0-9]+', '-', m['name'].lower()).strip('-')}", "municipality", best[5],
                    f"{m['name']} Municipality", f"{m['bn_name']} পৌরসভা", (f"{m['name']} Pourashava",),
                    h["lat"] if h else "", h["lon"] if h else "", "", "compiled", h["pcode"] if h else "",
                    "official" if h else "compiled")
    names = {r["id"]: r for r in out}
    for code, ps in bbs_muni.items():
        if code in names and code not in covered:
            for p in ps:
                nm = names[code]["name_en"] if p["name"] == "Paurashava" else re.sub(r"\s*Paurashava$", "", p["name"])
                add(out, f"mu-{p['pcode']}", "municipality", code, f"{nm} Municipality", "", (f"{nm} Pourashava",), p["lat"],
                    p["lon"], "", "bbs", p["pcode"])
    for r in rows(s / "nuhil/postcodes.csv"):
        parent = up[r[3]][5] if r[3] else cc[r[4]][6] if r[4] else ds[r[2]][7]
        add(out, f"po-{r[0]}", "post_office", parent, r[6].replace("TSO", " TSO").replace("  ", " "), "", (r[5],), r[8], r[9], r[7],
            "geonames", r[0], "compiled")

    kinds = {"village": "village", "hamlet": "village", "suburb": "area", "neighbourhood": "area", "quarter": "area"}
    seen = set()
    for e in json.loads((s / "osm/r1.json").read_text())["elements"]:
        t = e["tags"]
        kind = kinds.get(t["place"])
        if not kind:
            continue
        en, nm = t.get("name:en", ""), t["name"]
        bn = t.get("name:bn") or (nm if re.search("[ঀ-৿]", nm) else "")
        en = en or (nm if not re.search("[ঀ-৿]", nm) else "") or bn
        parent = polys.find(e["lat"], e["lon"])
        if not parent:
            notes["osm_outside_every_upazila"] += 1
            continue
        if (parent, kind, fold(en)) in seen:
            notes["osm_same_name_same_upazila"] += 1
            continue
        seen.add((parent, kind, fold(en)))
        add(osm, f"osm-n{e['id']}", kind, parent, en[:120], bn[:120], [x.strip() for x in t.get("alt_name", "").split(";")],
            round(e["lat"], 5), round(e["lon"], 5), t.get("postal_code", ""), "osm", f"node/{e['id']}", "osm")
    ids = Counter(r["id"] for r in out + osm)
    dups = [k for k, v in ids.items() if v > 1]
    if dups:
        raise SystemExit(f"duplicate ids: {dups[:20]}")
    if bad := [r["id"] for r in out + osm if r["parent_id"] and r["parent_id"] not in ids]:
        raise SystemExit(f"missing parents: {bad[:20]}")
    a.out.mkdir(exist_ok=True)
    for name, data in (("locations.csv", out), ("locations_osm.csv", osm)):
        with (a.out / name).open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(data)
    print(dict(Counter((r["level"], r["verification"]) for r in out + osm)), dict(notes))


if __name__ == "__main__":
    main()
