"""Location directory, profiles, privacy, donor search by area, hospital filters, admin tools, bulk import."""
from __future__ import annotations

import base64
import csv
import io
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import AuditLog, CustomLocation, DonorProfile, Hospital, ImportBatch, Location, User, UserProfile, utcnow
from app.security import limiter
from app.services.locations import upsert
from roktoloop_core.hospitals import classify, ownership
from roktoloop_core.locations import CHILDREN, Polygons, can_contain
from test_api import client, fresh_db, make_admin, make_donor, register  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
DATA = Path(__file__).resolve().parents[1] / "data"


def dataset(*files):
    return [r for f in files for r in csv.DictReader((DATA / f).open(encoding="utf-8"))]


ALL = dataset("locations.csv", "locations_osm.csv")
DHAKA, TANGAIL, SADAR, MIRZAPUR, DNCC = "BD30", "BD3093", "BD30930095", "BD30930066", "BD30262500"


@pytest.fixture()
def places(fresh_db):  # noqa: F811
    """Real rows: all divisions and districts, everything in Tangail and Dhaka districts."""
    keep = [r for r in ALL if r["level"] in ("division", "district") or any(
        r["id"].startswith(p) or r["parent_id"].startswith(p) for p in ("BD3093", "BD3026"))]
    ids = {r["id"] for r in keep}
    keep += [r for r in ALL if r["parent_id"] in ids and r["id"] not in ids]
    with SessionLocal() as db:
        s = upsert(db, keep, utcnow())
        db.commit()
    assert not s["rejected"]
    return s


def union_of(upazila):
    return next(r["id"] for r in ALL if r["level"] == "union" and r["parent_id"] == upazila)


def body(**kw):
    return {"full_name": "Rahim Uddin", "phone": "01711111111", **kw}


def member(email="m@test.bd", phone="01711111111"):
    c = client()
    register(c, email, phone)
    return c


# ------------------------------------------------------------------ the dataset itself
def test_dataset_is_consistent():
    by = {r["id"]: r for r in ALL}
    assert len(by) == len(ALL)
    n = {lv: sum(r["level"] == lv for r in ALL) for lv in CHILDREN if lv}
    assert (n["division"], n["district"], n["upazila"], n["city_corporation"]) == (8, 64, 495, 12)
    assert n["union"] > 4500 and n["municipality"] > 300 and n["village"] > 4000
    for r in ALL:
        assert can_contain(by[r["parent_id"]]["level"] if r["parent_id"] else "", r["level"]), r["id"]
        assert r["source"] and r["verification"] in ("official", "compiled", "osm")
        if r["level"] in ("division", "district", "upazila", "city_corporation", "union"):
            assert r["name_bn"], r["id"]
        if r["lat"]:
            assert 20.5 <= float(r["lat"]) <= 26.7 and 88.0 <= float(r["lon"]) <= 92.7, r["id"]
    assert not [r for r in ALL if r["level"] == "ward" and r["parent_id"].startswith("BD3026")]  # old Dhaka numbers


def test_upsert_is_repeatable_and_keeps_admin_edits(places):
    with SessionLocal() as db:
        x = db.get(Location, SADAR)
        x.name_bn, x.locked = "নতুন নাম", True
        db.commit()
        rows = [r for r in ALL if r["level"] in ("division", "district") or r["id"] == SADAR]
        s = upsert(db, rows, utcnow())
        assert s["added"] == 0 and s["locked"] == 1 and db.get(Location, SADAR).name_bn == "নতুন নাম"
        bad = upsert(db, [dict(id="x", level="district", parent_id=TANGAIL, name_en="X", source="t", verification="osm")], utcnow())
        assert bad["rejected_ids"] == ["x"]


def test_point_in_polygon_with_hole_and_multipolygon(tmp_path):
    sq = lambda a, b: [[a, a], [b, a], [b, b], [a, b], [a, a]]  # noqa: E731
    f = tmp_path / "p.geojson"
    f.write_text(json.dumps({"features": [
        {"properties": {"k": "A"}, "geometry": {"type": "Polygon", "coordinates": [sq(0, 10), sq(4, 6)]}},
        {"properties": {"k": "B"}, "geometry": {"type": "MultiPolygon", "coordinates": [[sq(20, 21)], [sq(30, 31)]]}}]}))
    p = Polygons.load(f, "k")
    assert (p.find(1, 1), p.find(5, 5), p.find(20.5, 20.5), p.find(30.5, 30.5), p.find(50, 50)) == ("A", None, "B", "B", None)


# ------------------------------------------------------------------ cascade and search
def test_cascade_only_shows_children_of_the_parent(places):
    c = client()
    divs = c.get("/api/locations?level=division").json()["items"]
    assert len(divs) == 8
    ups = c.get(f"/api/locations?under={TANGAIL}&level=upazila&limit=200").json()["items"]
    assert len(ups) == 12 and all(u["district_id"] == TANGAIL for u in ups)
    un = c.get(f"/api/locations?under={SADAR}&level=union,municipality&limit=200").json()["items"]
    assert un and all(u["upazila_id"] == SADAR for u in un)
    assert {u["level"] for u in un} == {"union", "municipality"}
    assert set(c.get(f"/api/locations/{TANGAIL}").json()["child_levels"]) >= {"upazila", "union", "municipality"}
    assert "upazila" not in c.get(f"/api/locations/{DNCC}").json()["child_levels"]


@pytest.mark.parametrize("q", ["Tangail Sadar", "tangail sad", "টাঙ্গাইল সদর"])
def test_search_in_english_and_bangla(places, q):
    items = client().get("/api/locations", params={"q": q, "level": "upazila"}).json()["items"]
    assert items and items[0]["id"] == SADAR
    assert [p["name_en"] for p in items[0]["path"]] == ["Tangail", "Dhaka"]


def test_search_is_safe_and_bounded(places):
    c = client()
    assert c.get("/api/locations", params={"q": "%"}).json()["items"] == []
    assert c.get("/api/locations", params={"q": "_" * 5, "level": "union"}).json()["items"] == []
    assert c.get("/api/locations").status_code == 422
    assert c.get("/api/locations?level=planet").status_code == 422
    assert c.get("/api/locations?under=nope").status_code == 422
    assert c.get("/api/locations?level=union&limit=500").status_code == 422
    assert c.get("/api/locations/nope").status_code == 404
    r = c.get("/api/locations?level=union&limit=5")
    assert len(r.json()["items"]) == 5 and r.json()["has_more"] and "public" in r.headers["cache-control"]
    cov = c.get("/api/locations/coverage").json()
    assert cov["by_level"]["district"] == 64 and "village" in cov["partial_levels"]


# ------------------------------------------------------------------ profile
def test_profile_create_edit_and_persist(places):
    c = member()
    assert c.get("/api/profile").json()["completion"]["percent"] < 50
    un = union_of(SADAR)
    r = c.put("/api/profile", json=body(username="rahim_1", birth_date="1999-05-02", gender="male", bio="Hi", union_id=un,
                                        postcode="1900", donor={"blood_group": "O-", "status": "available", "last_donation": "2026-01-05"}))
    assert r.status_code == 200, r.text
    p = client_again(c).get("/api/profile").json()
    assert p["location"]["division_id"] == DHAKA and p["location"]["district_id"] == TANGAIL  # parents filled in
    assert p["location"]["upazila_id"] == SADAR and p["location"]["union_id"] == un
    assert p["donor"]["blood_group"] == "O-" and p["donor"]["status"] == "available" and p["donor"]["loc_from_area"]
    assert p["donor"]["last_donation"] == "2026-01-05" and p["birth_date"] == "1999-05-02" and p["postcode"] == "1900"
    assert p["donor"]["area_label"] == "Tangail Sadar, Tangail"
    r = c.put("/api/profile", json=body(upazila_id=SADAR, donor={"blood_group": "A+", "status": "paused", "pause_days": 7}))
    assert r.json()["donor"]["status"] == "paused" and r.json()["donor"]["blood_group"] == "A+" and r.json()["location"]["union_id"] is None
    r = c.put("/api/profile", json=body(upazila_id=SADAR, donor={"blood_group": "A+", "status": "not_donating"}))
    assert r.json()["donor"]["status"] == "not_donating"
    r = c.put("/api/profile", json=body(upazila_id=SADAR, donor={"blood_group": "A+", "status": "available"}))
    assert r.json()["donor"]["status"] == "available" and r.json()["donor"]["paused_until"] is None


def client_again(c):
    d = client()
    d.cookies.update(c.cookies)
    return d


@pytest.mark.parametrize("change,code", [
    ({"upazila_id": SADAR, "district_id": "BD3026"}, "LOCATION_MISMATCH"),
    ({"division_id": "BD60", "district_id": TANGAIL}, "LOCATION_MISMATCH"),
    ({"upazila_id": MIRZAPUR, "union_id": "UNION_SADAR"}, "LOCATION_MISMATCH"),
    ({"upazila_id": SADAR, "city_corporation_id": DNCC}, "LOCATION_EXCLUSIVE"),
    ({"union_id": "UNION_SADAR", "municipality_id": "mu-BD30930095-tangail"}, "LOCATION_EXCLUSIVE"),
    ({"city_corporation_id": DNCC, "village_id": "VILLAGE_TANGAIL"}, "LOCATION_MISMATCH"),
    ({"district_id": SADAR}, "LOCATION_UNKNOWN"), ({"union_id": "nope"}, "LOCATION_UNKNOWN"),
    ({"phone": "123"}, "INVALID_PHONE"), ({"birth_date": "2999-01-01"}, "INVALID_BIRTH_DATE"),
    ({"username": "A B"}, "VALIDATION_ERROR"), ({"postcode": "19x"}, "VALIDATION_ERROR"), ({"full_name": "   "}, "NAME_TOO_SHORT"),
    ({"donor": {"blood_group": "Z+", "status": "available"}, "upazila_id": SADAR}, "INVALID_BLOOD_GROUP"),
    ({"donor": {"blood_group": "A+", "status": "available"}}, "LOCATION_NEEDED_FOR_DONOR"),
    ({"donor": {"blood_group": "A+", "status": "available"}, "district_id": TANGAIL}, "LOCATION_NEEDED_FOR_DONOR"),
    ({"donor": {"blood_group": "A+", "status": "available", "last_donation": "2999-01-01"}, "upazila_id": SADAR}, "LAST_DONATION_IN_FUTURE"),
])
def test_bad_profiles_are_refused_and_nothing_is_saved(places, change, code):
    sub = {"UNION_SADAR": union_of(SADAR),
           "VILLAGE_TANGAIL": next(r["id"] for r in ALL if r["level"] == "village" and r["parent_id"].startswith("BD3093"))}
    c = member()
    before = c.get("/api/profile").json()
    r = c.put("/api/profile", json=body() | {k: sub.get(v, v) if isinstance(v, str) else v for k, v in change.items()})
    assert r.status_code == 422 and r.json()["detail"]["code"] == code, r.text
    assert c.get("/api/profile").json() == before


def test_urban_address_without_upazila_or_union(places):
    th = next(r["id"] for r in ALL if r["level"] == "thana" and r["parent_id"] == DNCC)
    r = member().put("/api/profile", json=body(thana_id=th))
    assert r.status_code == 200, r.text
    assert r.json()["location"]["city_corporation_id"] == DNCC and r.json()["location"]["upazila_id"] is None


def test_username_is_unique(places):
    assert member().put("/api/profile", json=body(username="same")).status_code == 200
    r = member("n@test.bd", "01722222222").put("/api/profile", json=body(username="same", phone="01722222222"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "USERNAME_TAKEN"


def test_pin_follows_the_address_only_when_it_came_from_it(places):
    c = make_donor("pin@test.bd", "01733333333", lat=23.85, lon=90.26)
    d0 = c.get("/api/donor/profile").json()
    r = c.put("/api/profile", json=body(upazila_id=SADAR))
    assert (r.json()["donor"]["lat"], r.json()["donor"]["lon"]) == (d0["lat"], d0["lon"])  # own pin kept
    r = c.put("/api/profile", json=body(upazila_id=MIRZAPUR, move_pin=True))
    assert r.json()["donor"]["loc_from_area"] and r.json()["donor"]["lat"] != d0["lat"]
    lat = r.json()["donor"]["lat"]
    r = c.put("/api/profile", json=body(upazila_id=SADAR))  # now it follows
    assert r.json()["donor"]["lat"] != lat
    c.put("/api/donor/profile", json={"blood_group": "A+", "lat": 23.85, "lon": 90.26})
    assert not c.get("/api/profile").json()["donor"]["loc_from_area"]


def test_changing_blood_group_drops_verification(places):
    c = make_donor("v@test.bd", "01733333333")
    with SessionLocal() as db:
        db.scalar(select(DonorProfile)).verified = True
        db.commit()
    c.put("/api/profile", json=body(upazila_id=SADAR, donor={"blood_group": "B+", "status": "available"}))
    assert c.get("/api/profile").json()["donor"]["verified"] is False


# ------------------------------------------------------------------ privacy
def test_profile_needs_login_and_is_only_ones_own(places):
    c = client()
    for m, u in (("get", "/api/profile"), ("get", "/api/profile/photo"), ("put", "/api/profile"), ("put", "/api/profile/photo"),
                 ("delete", "/api/profile/photo"), ("post", "/api/locations/custom")):
        r = getattr(c, m)(u, **({"json": body()} if m in ("put", "post") else {}))
        assert r.status_code in (401, 422) and r.status_code == 401 or r.json()["detail"]["code"] == "AUTH_REQUIRED", (m, u, r.text)


JPEG = b"\xff\xd8\xff\xdb" + b"\x00" * 200 + b"\xff\xd9"


def b64(b):
    return {"data": base64.b64encode(b).decode()}


def test_photo_rules(places):
    c = member()
    assert c.put("/api/profile/photo", json=b64(JPEG)).status_code == 200
    r = c.get("/api/profile/photo")
    assert r.content == JPEG and r.headers["content-type"] == "image/jpeg" and "no-store" in r.headers["cache-control"]
    for bad in (b"<svg onload=alert(1)>", b"<html>", b"GIF89a....", JPEG + b"x" * 200_001):
        assert c.put("/api/profile/photo", json=b64(bad)).status_code == 422
    r = c.put("/api/profile/photo", json=b64(JPEG[:4] + b"\xff\xe1Exif\x00\x00GPS" + JPEG[4:]))
    assert r.json()["detail"]["code"] == "PHOTO_HAS_METADATA"
    assert c.put("/api/profile/photo", json={"data": "!!!"}).status_code == 422
    assert c.delete("/api/profile/photo").status_code == 200 and c.get("/api/profile/photo").status_code == 404


def test_public_page_shows_only_what_the_owner_allowed(places):
    c = make_donor("pub@test.bd", "01733333333")
    c.put("/api/profile/photo", json=b64(JPEG))
    c.put("/api/profile", json=body(phone="01733333333", full_name="Karim Secretname", bio="private bio", upazila_id=SADAR))
    pid = c.get("/api/donor/profile").json()["public_id"]
    other = member()
    r = other.get(f"/api/donors/{pid}/profile")
    for secret in ("01733333333", "pub@test.bd", "Secretname", "private bio", "Tangail", "23.8", "90.2"):
        assert secret not in r.text
    assert other.get(f"/api/donors/{pid}/photo").status_code == 404
    assert client().get(f"/api/donors/{pid}/photo").status_code == 401
    c.put("/api/profile", json=body(phone="01733333333", bio="my bio", upazila_id=SADAR, show_photo=True, show_district=True, show_bio=True))
    v = other.get(f"/api/donors/{pid}/profile").json()
    assert v["district"]["name_en"] == "Tangail" and v["bio"] == "my bio" and v["has_photo"]
    assert "Sadar" not in other.get(f"/api/donors/{pid}/profile").text
    assert other.get(f"/api/donors/{pid}/photo").status_code == 200
    c.patch("/api/donor/preferences", json={"badge_visibility": "hidden"})
    assert other.get(f"/api/donors/{pid}/photo").status_code == 404


# ------------------------------------------------------------------ donors by area
def add_donors(n, upazila, group="O-", **kw):
    with SessionLocal() as db:
        x = db.get(Location, upazila)
        for i in range(n):
            u = User(email=f"{upazila}{group}{i}@t.bd", phone="01700000000", full_name="D", password_hash="x")
            db.add(u)
            db.flush()
            db.add(DonorProfile(user_id=u.id, blood_group=group, lat=x.lat, lon=x.lon, **kw))
            db.add(UserProfile(user_id=u.id, division_id=x.division_id, district_id=x.district_id, upazila_id=x.id))
        db.commit()


def area(c, lid, g="A+", **kw):
    limiter.reset()
    r = c.get("/api/donors/by-area", params={"location_id": lid, "blood_group": g, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_donors_by_area_filters_by_group_and_place(places):
    add_donors(6, SADAR)
    add_donors(7, MIRZAPUR, "A+")
    add_donors(5, SADAR, "B+")
    c = client()
    assert area(c, TANGAIL)["total"]["count"] == 13 and area(c, TANGAIL)["exact_group"]["count"] == 7
    assert area(c, SADAR)["total"]["count"] == 6 and area(c, DHAKA)["total"]["count"] == 13
    assert area(c, "BD3026")["total"]["count"] == 0  # another district is never mixed in
    assert area(c, "BD3026", expand_km=100)["expanded"]["count"] >= 6  # unless asked to expand
    assert {b["name_en"]: b["count"] for b in area(c, TANGAIL)["breakdown"]} == {"Tangail Sadar": 6, "Mirzapur": 7}
    assert area(c, TANGAIL, "O-")["total"]["count"] == 6  # compatibility
    for bad in ({"location_id": "x", "blood_group": "A+"}, {"location_id": TANGAIL, "blood_group": "Q"}):
        assert c.get("/api/donors/by-area", params=bad).status_code == 422


def test_small_counts_are_hidden_and_nothing_personal_is_returned(places):
    add_donors(3, SADAR)
    r = area(client(), SADAR)
    assert r["total"] == {"count": None, "fewer_than": 5} and r["breakdown"] == []
    r = area(client(), TANGAIL)
    assert r["breakdown"] == []
    txt = json.dumps(r)
    for k in ("email", "phone", "user_id", "lat", "lon", "full_name"):
        assert f'"{k}"' not in txt


def test_unavailable_donors_are_not_counted(places):
    from datetime import timedelta
    add_donors(5, SADAR, "O-", available=False)
    add_donors(5, SADAR, "O+", alerts_enabled=False)
    add_donors(5, SADAR, "A+", paused_until=utcnow() + timedelta(days=3))
    assert area(client(), SADAR, "A+")["total"]["count"] == 0


# ------------------------------------------------------------------ typed-in places
def test_custom_place_is_private_until_an_admin_approves(places):
    c, admin = member(), make_admin()
    r = c.post("/api/locations/custom", json={"level": "village", "name": "Char  Notun", "parent_id": SADAR, "postcode": "1900"})
    cid = r.json()["id"]
    assert r.json()["status"] == "pending" and r.json()["name"] == "Char Notun"
    assert client().get("/api/locations?q=Char Notun").json()["items"] == []  # not official
    p = c.put("/api/profile", json=body(upazila_id=SADAR, custom_location_id=cid)).json()
    assert p["custom"]["status"] == "pending"
    r = member("x@test.bd", "01722222222").put("/api/profile", json=body(upazila_id=SADAR, custom_location_id=cid))
    assert r.status_code == 422  # someone else's
    assert c.put("/api/profile", json=body(upazila_id=MIRZAPUR, custom_location_id=cid)).json()["detail"]["code"] == "LOCATION_MISMATCH"
    q = admin.get("/api/admin/custom-locations").json()
    assert q[0]["id"] == cid and "user_id" not in q[0]
    r = admin.post(f"/api/admin/custom-locations/{cid}", json={"action": "approve", "name_bn": "চর নতুন"})
    assert r.json()["status"] == "approved"
    hit = client().get("/api/locations?q=Char Notun").json()["items"][0]
    assert hit["verification"] == "approved" and hit["upazila_id"] == SADAR
    p = c.get("/api/profile").json()
    assert p["location"]["village_id"] == hit["id"] and p["custom"] is None
    assert admin.post(f"/api/admin/custom-locations/{cid}", json={"action": "reject"}).status_code == 422


def test_custom_place_under_a_district_needs_a_parent_and_can_be_linked(places):
    c, admin = member(), make_admin()
    mk = lambda n: c.post("/api/locations/custom", json={"level": "village", "name": n, "parent_id": TANGAIL}).json()["id"]  # noqa: E731
    a, b = mk("One"), mk("Two")
    u = f"/api/admin/custom-locations/{a}"
    assert admin.post(u, json={"action": "approve"}).json()["detail"]["code"] == "LOCATION_BAD_PARENT"
    assert admin.post(u, json={"action": "approve", "parent_id": SADAR}).status_code == 200
    v = next(r["id"] for r in ALL if r["level"] == "village" and r["parent_id"] == SADAR)
    assert admin.post(f"/api/admin/custom-locations/{b}", json={"action": "link", "location_id": SADAR}).status_code == 422
    assert admin.post(f"/api/admin/custom-locations/{b}", json={"action": "link", "location_id": v}).json()["status"] == "linked"
    for bad in ({"level": "district", "name": "Xyz", "parent_id": DHAKA}, {"level": "village", "name": "Xyz", "parent_id": DHAKA},
                {"level": "village", "name": "Xyz", "parent_id": "no"}, {"level": "village", "name": "X", "parent_id": SADAR}):
        assert c.post("/api/locations/custom", json=bad).status_code == 422


# ------------------------------------------------------------------ hospitals
def hosp(id, name, up=SADAR, **kw):
    with SessionLocal() as db:
        from roktoloop_core.hospitals import search_key
        x = db.get(Location, up)
        db.add(Hospital(id=id, name_en=name, lat=kw.pop("lat", x.lat), lon=x.lon, division_id=x.division_id, district_id=x.district_id,
                        upazila_id=x.upazila_id, city_corporation_id=x.city_corporation_id, search_key=search_key(name), **kw))
        db.commit()


def test_hospital_filters(places):
    hosp("a", "Alpha Hospital", ownership="government", has_emergency=True, has_blood_bank=True)
    hosp("b", "Beta Diagnostic", MIRZAPUR, facility_type="diagnostic", ownership="private")
    hosp("c", "Gamma Clinic", DNCC, facility_type="clinic")
    c = client()

    def ids(**p):
        r = c.get("/api/hospitals", params={"paged": "true", "limit": 50, **p}).json()
        assert r["total"] == len(r["items"])
        return {h["id"] for h in r["items"]}
    assert ids(location=TANGAIL) == {"a", "b"} and ids(location=SADAR) == {"a"} and ids(location=DNCC) == {"c"}
    assert ids(location=TANGAIL, kind="hospital") == {"a"} and ids(location=TANGAIL, kind="other") == {"b"}
    assert ids(ownership="private") == {"b"} and ids(blood_bank="true") == {"a"} and ids(emergency="true") == {"a"}
    assert ids(location="nope") == set() and ids(type="clinic") == {"c"} and ids(location=DHAKA, q="alpha") == {"a"}
    assert c.get("/api/hospitals?sort=drop").status_code == 422
    names = [h["name_en"] for h in c.get("/api/hospitals", params={"paged": "true", "sort": "name", "location": DHAKA}).json()["items"]]
    assert names == sorted(names)
    d = c.get("/api/hospitals/b").json()
    assert d["has_emergency"] is None and d["phone"] == "" and d["opening_hours"] == ""  # unknown stays unknown


def test_classification_and_ownership_only_from_the_source():
    k = lambda n, **t: classify({"name": n, "amenity": "hospital", **t})  # noqa: E731
    assert k("Char Community Clinic") == "community_clinic" and k("City General Hospital") == "general_hospital"
    assert k("Dhaka Eye Hospital") == "specialized" and k("X Dental Clinic", amenity="clinic") == "specialized_clinic"
    assert k("ABC Medical College Hospital") == "medical_college" and k("Plain Hospital") == "hospital"
    assert ownership({}, "hospital") == "" and ownership({}, "upazila_health_complex") == "government"
    assert ownership({"operator:type": "private"}, "hospital") == "private" and ownership({"operator:type": "ngo"}, "clinic") == "ngo"


def test_place_hospitals_uses_polygons_and_keeps_verified_rows(places, tmp_path):
    from import_locations import place_hospitals
    with SessionLocal() as db:
        s = db.get(Location, SADAR)
        a, b, c, d = s.lat - .01, s.lat + .01, s.lon - .01, s.lon + .01
        f = tmp_path / "p.json"
        f.write_text(json.dumps({"features": [{"properties": {"k": SADAR}, "geometry": {
            "type": "Polygon", "coordinates": [[[c, a], [d, a], [d, b], [c, b], [c, a]]]}}]}))
        db.add(Hospital(id="p", name_en="P Hospital", lat=s.lat, lon=s.lon, district="Dhaka", source="osm", osm_id="node/1"))
        db.add(Hospital(id="v", name_en="V", lat=s.lat, lon=s.lon, verification="verified", facility_type="clinic", source="osm", osm_id="node/2", district="Keep", district_id="BD3026"))
        db.flush()
        place_hospitals(db, Polygons.load(f, "k"), {"node/1": {"name": "P Hospital", "emergency": "yes"}, "node/2": {"name": "V"}})
        p, v = db.get(Hospital, "p"), db.get(Hospital, "v")
        assert (p.upazila_id, p.district, p.has_emergency, p.ownership) == (SADAR, "Tangail", True, "")
        assert (v.district, v.facility_type) == ("Keep", "clinic")
        assert db.get(Hospital, "far").district_id is None


# ------------------------------------------------------------------ admin
ADMIN_ENDPOINTS = [("get", "/api/admin/locations"), ("get", "/api/admin/locations-coverage"), ("post", "/api/admin/locations"),
                   ("patch", f"/api/admin/locations/{SADAR}"), ("get", "/api/admin/custom-locations"),
                   ("post", "/api/admin/custom-locations/x"), ("post", "/api/admin/facilities"), ("get", "/api/admin/imports"),
                   ("get", "/api/admin/imports/columns"), ("post", "/api/admin/imports/locations/preview"),
                   ("post", "/api/admin/imports/hospitals"), ("post", "/api/admin/imports/x/rollback")]


@pytest.mark.parametrize("m,u", ADMIN_ENDPOINTS)
def test_admin_only(places, m, u):
    kw = {} if m == "get" else {"json": {}}
    anon, user = client(), member()
    assert getattr(anon, m)(u, **kw).status_code == 401
    assert getattr(user, m)(u, **kw).status_code == 403
    with SessionLocal() as db:
        db.scalar(select(User).where(User.email == "m@test.bd")).role = "volunteer"
        db.commit()
    assert getattr(user, m)(u, **kw).status_code == 403


def test_admin_location_create_edit(places):
    a = make_admin()
    ok = dict(level="area", parent_id=DNCC, name_en="Test Area", source_ref="DNCC website")
    r = a.post("/api/admin/locations", json=ok)
    assert r.status_code == 200 and r.json()["verification"] == "approved"
    assert a.post("/api/admin/locations", json=ok).status_code == 409
    assert a.post("/api/admin/locations", json=ok | {"level": "union"}).status_code == 422  # no unions in a city
    lid = r.json()["id"]
    assert a.patch(f"/api/admin/locations/{lid}", json={"is_active": False}).status_code == 200
    assert client().get("/api/locations?q=Test Area").json()["items"] == []
    assert a.patch(f"/api/admin/locations/{TANGAIL}", json={"is_active": False}).status_code == 409
    assert a.get("/api/admin/locations", params={"q": "Test Area", "inactive": "true"}).json()["items"][0]["id"] == lid
    with SessionLocal() as db:
        assert {"location_create", "location_edit"} <= set(db.scalars(select(AuditLog.action)))


def test_admin_adds_hospital_with_duplicate_warning_and_checked_location(places):
    a = make_admin()
    h = dict(name_en="New Care Hospital", facility_type="private_hospital", ownership="private", district_id=TANGAIL, upazila_id=SADAR,
             lat=24.25, lon=89.92)
    r = a.post("/api/admin/facilities", json=h)
    assert r.status_code == 200 and r.json()["district"] == "Tangail" and r.json()["upazila"] == "Tangail Sadar"
    assert a.post("/api/admin/facilities", json=h).json()["detail"]["code"] == "HOSPITAL_DUPLICATE"
    assert a.post("/api/admin/facilities", json=h | {"district_id": "BD3026", "force": True}).status_code == 422
    assert a.post("/api/admin/facilities", json=h | {"facility_type": "spa"}).status_code == 422
    u = f"/api/admin/hospitals/{r.json()['id']}/details"
    assert a.patch(u, json={"upazila_id": MIRZAPUR}).json()["upazila"] == "Mirzapur"
    assert a.patch(u, json={"website": "javascript:alert(1)"}).status_code == 422


def to_csv(rows):
    f = io.StringIO()
    w = csv.DictWriter(f, rows[0].keys())
    w.writeheader()
    w.writerows(rows)
    return f.getvalue()


def test_bulk_import_hospitals_preview_import_rollback(places):
    a = make_admin()
    good = [dict(name_en=f"Bulk {w} Hospital", facility_type="hospital", district="টাঙ্গাইল", upazila="Tangail Sadar", lat=24.25 + i / 20,
                 lon=89.92, has_emergency="") for i, w in enumerate(("Red", "Padma"))]
    u = "/api/admin/imports/hospitals"
    bad = good + [dict(good[0], name_en="X", district="Atlantis", lat=99), dict(good[0])]
    p = a.post(u + "/preview", json={"format": "csv", "content": to_csv(bad)}).json()
    assert (p["rows"], p["valid"], p["invalid"], p["duplicates"]) == (4, 2, 1, 1)
    assert set(p["problems"][0]["errors"]) >= {"NAME_INVALID", "DISTRICT_UNKNOWN", "COORDINATES_INVALID"}
    n = lambda: client().get("/api/hospitals?paged=true&q=Bulk").json()["total"]  # noqa: E731
    assert n() == 0  # a preview writes nothing
    r = a.post(u, json={"format": "csv", "content": to_csv(bad), "source": "test list"})
    assert r.json()["detail"]["code"] == "IMPORT_HAS_ERRORS" and n() == 0
    assert a.post(u, json={"format": "csv", "content": to_csv(good)}).status_code == 422  # a source is required
    r = a.post(u, json={"format": "json", "content": json.dumps(good), "source": "test list"})
    assert r.json()["summary"]["imported"] == 2 and n() == 2
    again = a.post(u + "/preview", json={"format": "csv", "content": to_csv(good)}).json()
    assert again["duplicates"] == 2 and again["valid"] == 0
    with SessionLocal() as db:
        ids = db.scalar(select(ImportBatch)).created_ids
        h = db.get(Hospital, ids[0])
        assert h.district_id == TANGAIL and h.upazila_id == SADAR and h.has_emergency is None and not h.verified
        db.scalar(select(User)).hospital_id = ids[0]  # in use
        db.commit()
    bid = r.json()["id"]
    assert a.post(f"/api/admin/imports/{bid}/rollback").json() == {"hidden": 1, "kept_in_use": 1} and n() == 1
    assert a.post(f"/api/admin/imports/{bid}/rollback").status_code == 422


def test_bulk_import_locations(places):
    a, u = make_admin(), "/api/admin/imports/locations"
    rows = [dict(level="village", parent_id=SADAR, name_en="Bulk Gram", name_bn="বাল্ক গ্রাম", lat="", lon="", postcode="1900")]
    bad = rows + [dict(rows[0], name_en="Y2", level="district"), dict(rows[0], name_en="Z2", parent_id="no"),
                  dict(rows[0], name_en="W2", level="union", parent_id=DNCC), dict(rows[0])]
    p = a.post(u + "/preview", json={"format": "csv", "content": to_csv(bad)}).json()
    assert (p["valid"], p["invalid"], p["duplicates"]) == (1, 3, 1)
    r = a.post(u, json={"format": "csv", "content": to_csv(rows), "source": "list"})
    assert r.json()["summary"]["imported"] == 1
    assert client().get("/api/locations?q=Bulk Gram").json()["items"][0]["verification"] == "compiled"
    assert a.post(f"/api/admin/imports/{r.json()['id']}/rollback").json()["hidden"] == 1
    assert client().get("/api/locations?q=Bulk Gram").json()["items"] == []
    for c in ("{", "[]", "[1]", "not,a\n"):
        assert a.post(u + "/preview", json={"format": "json", "content": c}).status_code == 422
    assert a.post(u + "/preview", json={"format": "json", "content": json.dumps([{"a": 1}] * 2001)}).status_code == 413
    with SessionLocal() as db:
        assert db.scalar(select(CustomLocation)) is None


def test_hospital_edit_form_saves_clears_and_survives_imports(places):
    from import_hospitals_osm import import_elements
    el = [{"type": "node", "id": 77, "lat": 24.25, "lon": 89.92, "tags": {"amenity": "hospital", "name": "Old Name Hospital",
           "phone": "0123", "emergency": "yes"}}]
    area = {"node/77": {4: ("Dhaka", ""), 5: ("Tangail", ""), 6: ("Mirzapur", "")}}
    with SessionLocal() as db:
        import_elements(db, el, area, utcnow())
        db.commit()
        hid = db.scalar(select(Hospital.id).where(Hospital.osm_id == "node/77"))
    a, u = make_admin(), f"/api/admin/hospitals/{hid}/details"
    r = a.patch(u, json={"name_en": "  Correct Name Hospital ", "phone": "", "has_emergency": True, "aliases": ["Old Name Hospital"],
                         "division_id": "x", "district_id": TANGAIL, "upazila_id": SADAR, "city_corporation_id": None, "thana_id": None})
    assert r.status_code == 200, r.text
    assert (r.json()["name_en"], r.json()["phone"], r.json()["upazila"]) == ("Correct Name Hospital", "", "Tangail Sadar")
    assert a.patch(u, json={"has_emergency": None}).json()["has_emergency"] is None
    assert a.patch(u, json={"description": "x"}).json()["district_id"] == TANGAIL  # a text edit leaves the place alone
    for bad in ({"name_en": "    "}, {"postcode": "12"}, {"lat": 10}, {"facility_type": "spa"}, {"ownership": "king"},
                {"district_id": TANGAIL, "upazila_id": "nope"}):
        assert a.patch(u, json=bad).status_code == 422, bad
    for q in ("Correct Name", "Old Name"):
        assert [x["id"] for x in a.get("/api/hospitals", params={"q": q}).json()] == [hid]
    with SessionLocal() as db:  # a later refresh keeps what the admin corrected, and still refreshes the rest
        el[0]["tags"]["website"] = "https://example.org"
        import_elements(db, el, area, utcnow())
        db.commit()
        h = db.get(Hospital, hid)
        assert (h.name_en, h.phone, h.upazila, h.website) == ("Correct Name Hospital", "", "Tangail Sadar", "https://example.org")
        from import_locations import place_hospitals
        place_hospitals(db, None, {"node/77": el[0]["tags"]})
        assert h.has_emergency is None
        log = db.scalars(select(AuditLog).where(AuditLog.action == "edit_hospital")).all()
        assert len(log) == 3 and "name_en" in log[0].detail


def test_only_admins_edit_hospitals(places):
    with SessionLocal() as db:
        db.add(Hospital(id="edh", name_en="Guarded Hospital", lat=24.0, lon=90.0))
        db.commit()
    for c in (client(), make_donor("edit@test.bd", "01711999888")):
        assert c.patch("/api/admin/hospitals/edh/details", json={"name_en": "Hacked"}).status_code in (401, 403)
    assert make_admin().patch("/api/admin/hospitals/nope/details", json={"name_en": "Nothing"}).status_code == 404
