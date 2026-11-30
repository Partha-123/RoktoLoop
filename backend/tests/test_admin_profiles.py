"""Admins read and correct other users' profiles: access, limits, audit."""
import base64

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import AuditLog, DonationRecord, DonorProfile, User, UserProfile
from test_api import client, fresh_db, make_admin, make_donor, register  # noqa: F401
from test_places import DHAKA, MIRZAPUR, SADAR, TANGAIL, places  # noqa: F401

JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 200).decode()


def ident(email):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


def form(p, **over):
    d = p["donor"]
    return {"full_name": p["user"]["full_name"], "phone": p["user"]["phone"], "username": p["username"], "birth_date": p["birth_date"],
            "gender": p["gender"], "bio": p["bio"], "postcode": p["postcode"], **p["location"], "base_version": p["photo_version"],
            "donor": {k: d[k] for k in ("blood_group", "last_donation", "status")} if d else None} | over


def logs(action):
    with SessionLocal() as db:
        return [(a.target, a.detail) for a in db.scalars(select(AuditLog).where(AuditLog.action == action))]


@pytest.fixture()
def pair(places):  # noqa: F811
    donor = make_donor("rahim@test.bd", "01711000111")
    return make_admin(), donor, ident("rahim@test.bd")


def test_admin_sees_the_whole_profile_and_it_is_audited(pair):
    a, _, uid = pair
    r = a.get(f"/api/admin/users/{uid}/profile")
    assert r.status_code == 200 and r.json()["user"]["phone"].endswith("1711000111") and r.json()["account"]["is_active"]
    assert "password" not in r.text.lower()
    assert logs("view_profile") == [(f"user:{uid}", {})]
    assert a.get("/api/admin/users/nope/profile").status_code == 404


def test_admin_corrects_everything_and_only_field_names_are_logged(pair):
    a, donor, uid = pair
    u = f"/api/admin/users/{uid}/profile"
    p = a.get(u).json()
    f = form(p, full_name="Rahim Uddin", phone="01811222333", bio="hello", gender="male", division_id=DHAKA, district_id=TANGAIL, upazila_id=SADAR)
    f["donor"] |= {"blood_group": "B+", "status": "paused", "last_donation": "2026-10-01"}
    r = a.put(u, json=f)
    assert r.status_code == 200, r.text
    mine = donor.get("/api/profile").json()
    assert (mine["user"]["full_name"], mine["bio"], mine["location"]["upazila_id"]) == ("Rahim Uddin", "hello", SADAR)
    assert (mine["donor"]["blood_group"], mine["donor"]["status"]) == ("B+", "paused")
    [(target, detail)] = logs("edit_profile")
    assert target == f"user:{uid}" and {"full_name", "phone", "bio", "blood_group", "upazila_id"} <= set(detail["fields"])
    assert "username" not in detail["fields"] and "Rahim" not in str(detail) and "222333" not in str(detail)
    with SessionLocal() as db:  # never a verified donation
        assert {x for (x,) in db.execute(select(DonationRecord.verification).where(DonationRecord.donor_id == uid))} == {"self_reported"}


def test_owner_only_choices_survive_an_admin_edit(pair):
    a, donor, uid = pair
    u = f"/api/admin/users/{uid}/profile"
    with SessionLocal() as db:
        before = db.get(DonorProfile, uid)
        pin = (before.lat, before.lon, before.loc_from_area)
    f = form(a.get(u).json(), show_photo=True, show_district=True, show_bio=True, move_pin=True, email="evil@test.bd", role="admin",
             password="hacked-pass-1", division_id=DHAKA, district_id=TANGAIL, upazila_id=MIRZAPUR)
    r = a.put(u, json=f)
    assert r.status_code == 200
    assert not (r.json()["show_photo"] or r.json()["show_district"] or r.json()["show_bio"])
    with SessionLocal() as db:
        x, d = db.get(User, uid), db.get(DonorProfile, uid)
        assert (x.email, x.role) == ("rahim@test.bd", "member") and (d.lat, d.lon, d.loc_from_area) == pin
    assert client().post("/api/auth/login", json={"email": "rahim@test.bd", "password": "s3cure-pass-xyz"}).status_code == 200
    mine = donor.get("/api/profile").json()  # the owner's own switches stay on
    donor.put("/api/profile", json=form(mine, show_bio=True))
    assert a.put(u, json=form(a.get(u).json(), bio="x")).json()["show_bio"] is True


def test_admin_cannot_make_someone_a_donor(places):  # noqa: F811
    c = client()
    register(c, "plain@test.bd", "01711000222")
    a, uid = make_admin(), ident("plain@test.bd")
    u = f"/api/admin/users/{uid}/profile"
    f = form(a.get(u).json(), division_id=DHAKA, district_id=TANGAIL, upazila_id=SADAR, donor={"blood_group": "O-", "status": "available"})
    assert a.put(u, json=f).status_code == 200
    with SessionLocal() as db:
        assert db.get(DonorProfile, uid) is None and db.get(UserProfile, uid).upazila_id == SADAR


def test_wrong_values_are_refused_and_nothing_is_saved(pair):
    a, _, uid = pair
    u = f"/api/admin/users/{uid}/profile"
    p = a.get(u).json()
    for bad in ({"phone": "123"}, {"full_name": " "}, {"username": "A B"}, {"birth_date": "2090-01-01"}, {"postcode": "1"},
                {"district_id": TANGAIL, "upazila_id": "nope"}, {"donor": {"blood_group": "Z", "status": "available"}}):
        assert a.put(u, json=form(p, **{"bio": "changed"} | bad)).status_code == 422, bad
    assert a.get(u).json()["bio"] == "" and logs("edit_profile") == []


def test_a_stale_form_does_not_overwrite_the_owners_newer_changes(pair):
    a, donor, uid = pair
    u = f"/api/admin/users/{uid}/profile"
    old = a.get(u).json()
    donor.put("/api/profile", json=form(donor.get("/api/profile").json(), bio="mine"))
    r = a.put(u, json=form(old, bio="admin"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PROFILE_CHANGED"
    assert donor.get("/api/profile").json()["bio"] == "mine"


def test_photo_view_set_remove_and_metadata_refused(pair):
    a, donor, uid = pair
    u = f"/api/admin/users/{uid}/photo"
    assert a.get(u).status_code == 404
    assert a.put(u, json={"data": JPEG}).status_code == 200
    r = a.get(u)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "no-store" in r.headers["cache-control"]
    assert donor.get("/api/profile/photo").status_code == 200
    exif = base64.b64encode(b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00" + b"0" * 50).decode()
    assert a.put(u, json={"data": exif}).json()["detail"]["code"] == "PHOTO_HAS_METADATA"
    assert a.delete(u).status_code == 200 and a.get(u).status_code == 404
    assert [d for _, d in logs("edit_profile")] == [{"fields": ["photo"]}] * 2


@pytest.mark.parametrize("role", [None, "member", "volunteer", "hospital_staff"])
def test_nobody_but_admins(pair, role):
    _, _, uid = pair
    c = client()
    if role:
        register(c, "other@test.bd", "01711000333")
        with SessionLocal() as db:
            db.get(User, ident("other@test.bd")).role = role
            db.commit()
    body = {"full_name": "Hacked", "phone": "01711000111", "base_version": 0}
    codes = [c.get(f"/api/admin/users/{uid}/profile").status_code, c.put(f"/api/admin/users/{uid}/profile", json=body).status_code,
             c.get(f"/api/admin/users/{uid}/photo").status_code, c.put(f"/api/admin/users/{uid}/photo", json={"data": JPEG}).status_code,
             c.delete(f"/api/admin/users/{uid}/photo").status_code, c.get("/api/admin/users/nope/profile").status_code]
    assert set(codes) == {403 if role else 401}
    assert logs("view_profile") == logs("edit_profile") == []
