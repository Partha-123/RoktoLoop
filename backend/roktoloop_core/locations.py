"""Bangladesh location hierarchy rules (pure).

There is no single chain from division to village. A place has a level, one parent,
and the ancestors it inherits. What can hang under what is listed in CHILDREN.
"""
from __future__ import annotations

import json
from pathlib import Path

CHILDREN = {
    "": ("division",),
    "division": ("district",),
    "district": ("upazila", "city_corporation", "thana", "post_office"),
    "upazila": ("municipality", "union", "thana", "ward", "village", "area", "post_office"),
    "city_corporation": ("thana", "ward", "area", "village", "post_office"),
    "thana": ("ward", "area", "post_office"),
    "municipality": ("ward", "area", "village"),
    "union": ("ward", "village", "area"),
    "ward": ("area", "village"),
    "village": ("area",),
    "area": (),
    "post_office": (),
}
LEVELS = tuple(k for k in CHILDREN if k)
# Profile fields, in display order. Each stores the id of a place of that level.
SLOTS = ("division", "district", "upazila", "city_corporation", "thana", "municipality", "union", "ward", "village", "area")
# Never together: a home is in an upazila or a city corporation, and in a union or a municipality.
EXCLUSIVE = (("upazila", "city_corporation"), ("union", "municipality"), ("city_corporation", "union"),
             ("city_corporation", "municipality"))
ANCESTORS = ("division", "district", "upazila", "city_corporation")
BD_LAT, BD_LON = (20.5, 26.7), (88.0, 92.7)


def can_contain(parent_level: str, level: str) -> bool:
    return level in CHILDREN.get(parent_level, ())


def ancestors(level: str, own_id: str, parent: dict | None) -> dict:
    """{division_id, district_id, upazila_id, city_corporation_id} of a place, itself included."""
    out = {f"{a}_id": (parent or {}).get(f"{a}_id") for a in ANCESTORS}
    if level in ANCESTORS:
        out[f"{level}_id"] = own_id
    return out


class Polygons:
    """Point-in-polygon over GeoJSON features (pure Python, bounding boxes first)."""

    def __init__(self, items: list[tuple[str, list]]):
        self.items = [(k, min(y for p in ps for _, y in p[0]), max(y for p in ps for _, y in p[0]),
                       min(x for p in ps for x, _ in p[0]), max(x for p in ps for x, _ in p[0]), ps) for k, ps in items]

    @classmethod
    def load(cls, path: Path, key: str) -> "Polygons":
        items = []
        for f in json.loads(Path(path).read_text(encoding="utf-8"))["features"]:
            g = f["geometry"]
            ps = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            items.append((f["properties"][key], [[[(x[0], x[1]) for x in ring] for ring in p] for p in ps]))
        return cls(items)

    @staticmethod
    def _in(ring: list, lat: float, lon: float) -> bool:
        inside, j = False, len(ring) - 1
        for i in range(len(ring)):
            (xi, yi), (xj, yj) = ring[i], ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
        return inside

    def find(self, lat: float, lon: float) -> str | None:
        for k, a, b, c, d, ps in self.items:
            if a <= lat <= b and c <= lon <= d:
                for p in ps:
                    if self._in(p[0], lat, lon) and not any(self._in(h, lat, lon) for h in p[1:]):
                        return k
        return None
