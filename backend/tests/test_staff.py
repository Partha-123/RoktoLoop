"""Hospital staff: a member asks for one hospital, an admin decides, staff see only their own hospital's requests
and get no rights to change hospitals, users or site content."""
import base64

from sqlalchemy import select

from app.db import SessionLocal
from app.models import AuditLog, Hospital, Notification, User
from test_api import client, fresh_db, make_admin, make_donor, new_request, register  # noqa: F401


def uid(email):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


def member(email="nurse@test.bd", phone="01712000001"):
    c = client()
    register(c, email, phone, name="Nurse Rina")
    return c


CARD = base64.b64encode(b"\xff\xd8\xff\xe0" + b"1" * 300).decode()  # a tiny JPEG-looking ID card


def apply(c, hospital="enam", **kw):
    return c.post("/api/staff/request", json={"hospital_id": hospital, "job_title": "Blood bank officer", "id_card": CARD, **kw})


def test_member_asks_and_stays_a_member_until_an_admin_approves():
    c, a = member(), make_admin()
    assert c.get("/api/staff/me").json()["can_apply"] is True
    r = apply(c, note="I work in the blood bank")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending" and r.json()["hospital"]["id"] == "enam"
    me = c.get("/api/auth/me").json()
    assert (me["role"], me["hospital_id"]) == ("member", None)
    assert c.get("/api/staff/requests").status_code == 403          # no staff rights while pending
    assert apply(c).json()["detail"]["code"] == "STAFF_REQUEST_PENDING"
    admin_id = uid("admin@test.bd")
    with SessionLocal() as db:
        assert db.scalar(select(Notification.kind).where(Notification.user_id == admin_id)) == "STAFF_REQUEST_NEW"

    [item] = a.get("/api/admin/staff-requests").json()
    assert item["user"]["email"] == "nurse@test.bd" and item["job_title"] == "Blood bank officer"
    assert a.post(f"/api/admin/staff-requests/{item['id']}/approve", json={}).status_code == 200
    me = c.get("/api/auth/me").json()
    assert (me["role"], me["hospital_id"]) == ("hospital_staff", "enam")
    st = c.get("/api/staff/me").json()
    assert st["hospital"]["id"] == "enam" and st["can_apply"] is False and st["request"]["status"] == "approved"
    assert a.post(f"/api/admin/staff-requests/{item['id']}/approve", json={}).json()["detail"]["code"] == "STAFF_REQUEST_DECIDED"
    nurse_id = uid("nurse@test.bd")
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog.action).where(AuditLog.action == "staff_request_approve")) is not None
        assert db.scalar(select(Notification.kind).where(Notification.user_id == nurse_id)) == "STAFF_REQUEST_APPROVED"


def test_reject_cancel_and_ask_again():
    c, a = member(), make_admin()
    sid = apply(c).json()["id"]
    r = a.post(f"/api/admin/staff-requests/{sid}/reject", json={"note": "Not on our staff list"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    st = c.get("/api/staff/me").json()
    assert st["request"]["review_note"] == "Not on our staff list" and st["can_apply"] is True
    assert c.get("/api/auth/me").json()["role"] == "member"
    assert apply(c, hospital="far").status_code == 200
    assert c.post("/api/staff/request/cancel").json()["status"] == "cancelled"
    assert c.post("/api/staff/request/cancel").json()["detail"]["code"] == "NO_PENDING_STAFF_REQUEST"


def test_unknown_or_rejected_hospital_and_other_roles_are_refused():
    c, a = member(), make_admin()
    assert apply(c, hospital="nope").json()["detail"]["code"] == "UNKNOWN_HOSPITAL"
    with SessionLocal() as db:
        db.get(Hospital, "far").verification = "rejected"
        db.commit()
    assert apply(c, hospital="far").json()["detail"]["code"] == "UNKNOWN_HOSPITAL"
    assert apply(c, job_title="x").status_code == 422
    assert apply(a).json()["detail"]["code"] == "STAFF_ROLE_CONFLICT"   # an admin would lose the admin role


def test_a_suggested_hospital_typed_by_the_member_can_be_used():
    c = member()
    h = c.post("/api/hospitals/suggest", json={"name": "Rina Community Clinic", "district": "Dhaka"})
    assert h.status_code == 200, h.text
    r = apply(c, hospital=h.json()["id"])
    assert r.status_code == 200 and r.json()["hospital"]["verification"] == "suggested"


def test_only_admins_review_and_staff_see_only_their_hospital():
    c, a = member(), make_admin()
    other = member("x@test.bd", "01712000002")
    sid = apply(c).json()["id"]
    assert other.get("/api/admin/staff-requests").status_code == 403
    assert other.post(f"/api/admin/staff-requests/{sid}/approve", json={}).status_code == 403
    a.post(f"/api/admin/staff-requests/{sid}/approve", json={})

    requester = member("fam@test.bd", "01712000003")
    make_donor("d1@test.bd", "01712000004")
    at_enam = new_request(requester).json()["id"]
    new_request(requester, phone="01812345679", hospital_id="far", confirm_not_duplicate=True)
    body = c.get("/api/staff/requests").json()
    assert body["hospital"]["id"] == "enam" and [r["id"] for r in body["items"]] == [at_enam]
    assert body["items"][0]["pledges_to_confirm"] == 0
    assert c.get("/api/staff/requests?show=all").status_code == 200
    # Staff can verify a request at their hospital, but get no admin or editing rights.
    assert c.post(f"/api/requests/{at_enam}/verify").status_code == 200
    assert c.get("/api/admin/users").status_code == 403
    assert c.patch("/api/admin/hospitals/enam", json={"name_en": "Changed"}).status_code == 403
    assert apply(c, hospital="far").json()["detail"]["code"] == "ALREADY_STAFF"


def test_admin_user_list_names_the_staff_hospital():
    c, a = member(), make_admin()
    sid = apply(c).json()["id"]
    a.post(f"/api/admin/staff-requests/{sid}/approve", json={})
    row = next(u for u in a.get("/api/admin/users?q=nurse").json() if u["email"] == "nurse@test.bd")
    assert (row["role"], row["hospital_name"]) == ("hospital_staff", "Enam Medical College Hospital")


def test_id_card_is_required_valid_and_private():
    c, a = member(), make_admin()
    assert apply(c, id_card="").json()["detail"]["code"] == "ID_CARD_REQUIRED"
    assert apply(c, id_card=base64.b64encode(b"not a picture").decode()).json()["detail"]["code"] == "ID_CARD_INVALID"
    gps = base64.b64encode(b"\xff\xd8\xff\xe1" + b"Exif\x00\x00" + b"2" * 50).decode()
    assert apply(c, id_card=gps).json()["detail"]["code"] == "PHOTO_HAS_METADATA"
    r = apply(c)
    assert r.status_code == 200 and r.json()["has_id_card"] is True and "id_card" not in r.json()
    url = f"/api/staff/requests/{r.json()['id']}/id-card"
    own = c.get(url)
    assert own.status_code == 200 and own.content.startswith(b"\xff\xd8\xff") and own.headers["cache-control"] == "private, no-store"
    assert member("x@test.bd", "01712000009").get(url).status_code == 404       # another user: as if it didn't exist
    assert client().get(url).status_code == 401                                    # signed out
    assert a.get(url).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog.action).where(AuditLog.action == "view_id_card")) == "view_id_card"
    # The picture never appears in lists.
    assert "id_card\":" not in a.get("/api/admin/staff-requests").text.replace('"has_id_card":', "")


def test_profession_is_set_on_approval_and_only_admins_change_it():
    c, a = member(), make_admin()
    sid = apply(c).json()["id"]
    a.post(f"/api/admin/staff-requests/{sid}/approve", json={})
    prof = c.get("/api/profile").json()
    assert prof["profession"] == "Blood bank officer" and prof["profession_request"] is None
    # The owner's own profile form can't change it (the field is ignored).
    body = {"full_name": prof["user"]["full_name"], "phone": prof["user"]["phone"], "profession": "Surgeon"}
    c.put("/api/profile", json=body)
    assert c.get("/api/profile").json()["profession"] == "Blood bank officer"
    # Asking changes nothing until an admin approves.
    assert c.post("/api/staff/profession", json={"profession": "Blood bank officer"}).json()["detail"]["code"] == "PROFESSION_UNCHANGED"
    r = c.post("/api/staff/profession", json={"profession": "Senior nurse", "note": "Promoted in November"})
    assert r.status_code == 200 and r.json()["kind"] == "profession"
    assert c.post("/api/staff/profession", json={"profession": "Matron"}).json()["detail"]["code"] == "PROFESSION_REQUEST_PENDING"
    assert c.get("/api/profile").json()["profession"] == "Blood bank officer"
    assert c.get("/api/profile").json()["profession_request"]["status"] == "pending"
    [item] = a.get("/api/admin/staff-requests").json()
    assert item["kind"] == "profession" and item["user"]["profession"] == "Blood bank officer" and item["job_title"] == "Senior nurse"
    assert c.post(f"/api/admin/staff-requests/{item['id']}/approve", json={}).status_code == 403
    assert a.post(f"/api/admin/staff-requests/{item['id']}/approve", json={}).status_code == 200
    assert c.get("/api/profile").json()["profession"] == "Senior nurse"
    assert c.get("/api/auth/me").json()["role"] == "hospital_staff"           # role untouched by a profession change
    # A refused change keeps the old profession and tells the user.
    rid = c.post("/api/staff/profession", json={"profession": "Matron"}).json()["id"]
    a.post(f"/api/admin/staff-requests/{rid}/reject", json={"note": "Please send proof"})
    p = c.get("/api/profile").json()
    assert p["profession"] == "Senior nurse" and p["profession_request"] == {"id": rid, "status": "rejected", "profession": "Matron", "review_note": "Please send proof"}


def test_admin_sets_profession_directly_and_it_is_audited():
    c, a = member(), make_admin()
    u = uid("nurse@test.bd")
    p = a.get(f"/api/admin/users/{u}/profile").json()
    form = {"full_name": p["user"]["full_name"], "phone": p["user"]["phone"], "base_version": p["photo_version"], "profession": "Lab technician"}
    r = a.put(f"/api/admin/users/{u}/profile", json=form)
    assert r.status_code == 200, r.text
    assert r.json()["profession"] == "Lab technician" and c.get("/api/profile").json()["profession"] == "Lab technician"
    with SessionLocal() as db:
        details = [x.detail for x in db.scalars(select(AuditLog).where(AuditLog.action == "edit_profile"))]
    assert any("profession" in d["fields"] for d in details) and "Lab technician" not in str(details)


def test_join_request_without_id_card_cannot_be_approved():
    c, a = member(), make_admin()
    sid = apply(c).json()["id"]
    from app.models import StaffRequest
    with SessionLocal() as db:   # a request sent before ID cards were required
        s = db.get(StaffRequest, sid)
        s.id_card, s.id_card_type = None, ""
        db.commit()
    assert a.post(f"/api/admin/staff-requests/{sid}/approve", json={}).json()["detail"]["code"] == "ID_CARD_REQUIRED"
    assert a.post(f"/api/admin/staff-requests/{sid}/reject", json={}).status_code == 200


def signup(c, **staff):
    from app.security import limiter
    limiter.reset()
    body = {"full_name": "Nurse Mita", "email": "mita@test.bd", "phone": "01712000077", "password": "s3cure-pass-xyz",
            "preferred_language": "en"}
    if staff is not None:
        body["staff"] = staff
    return c.post("/api/auth/register", json=body)


def test_signing_up_as_staff_needs_an_id_card_or_no_account_is_made():
    c = client()
    r = signup(c, hospital_id="enam", job_title="Nurse", id_card="")
    assert r.json()["detail"]["code"] == "ID_CARD_REQUIRED"
    assert uid("mita@test.bd") is None                                  # nothing was created
    assert signup(c, hospital_id="nope", job_title="Nurse", id_card=CARD).json()["detail"]["code"] == "UNKNOWN_HOSPITAL"
    assert signup(c, job_title="Nurse", id_card=CARD).json()["detail"]["code"] == "UNKNOWN_HOSPITAL"
    assert uid("mita@test.bd") is None
    r = signup(c, hospital_id="enam", job_title="Nurse", id_card=CARD, note="Ward 3")
    assert r.status_code == 200, r.text and r.json()["role"] == "member"
    st = c.get("/api/staff/me").json()
    assert st["request"]["status"] == "pending" and st["request"]["has_id_card"] and st["id_card_request_id"] == st["request"]["id"]


def test_signing_up_with_a_hospital_that_is_not_listed():
    c = client()
    r = signup(c, new_hospital={"name": "Mita Community Clinic", "district": "Dhaka"}, job_title="Nurse", id_card=CARD)
    assert r.status_code == 200, r.text
    st = c.get("/api/staff/me").json()
    assert st["request"]["hospital"]["name_en"] == "Mita Community Clinic" and st["request"]["hospital"]["verification"] == "suggested"


def test_an_id_card_can_only_be_removed_by_an_admin_after_a_request():
    c, a = member(), make_admin()
    assert c.post("/api/staff/id-card/removal", json={"note": "Please remove it"}).json()["detail"]["code"] == "NO_ID_CARD"
    sid = apply(c).json()["id"]
    a.post(f"/api/admin/staff-requests/{sid}/approve", json={})
    card = f"/api/staff/requests/{sid}/id-card"
    # No way for the owner to delete it: cancelling or anything else keeps it.
    assert c.delete(card).status_code == 405
    assert c.post("/api/staff/id-card/removal", json={"note": "x"}).status_code == 422   # needs a reason
    r = c.post("/api/staff/id-card/removal", json={"note": "I left the hospital"})
    assert r.status_code == 200 and r.json()["kind"] == "card_removal"
    assert c.post("/api/staff/id-card/removal", json={"note": "again please"}).json()["detail"]["code"] == "ID_CARD_REMOVAL_PENDING"
    assert c.get(card).status_code == 200                                # still there while waiting
    [item] = a.get("/api/admin/staff-requests").json()
    assert item["kind"] == "card_removal" and item["card_request_id"] == sid
    assert c.post(f"/api/admin/staff-requests/{item['id']}/approve", json={}).status_code == 403
    assert a.post(f"/api/admin/staff-requests/{item['id']}/approve", json={}).status_code == 200
    assert c.get(card).status_code == 404 and a.get(card).status_code == 404
    st = c.get("/api/staff/me").json()
    assert st["id_card_request_id"] is None and st["removal_request"]["status"] == "approved"
    assert c.get("/api/auth/me").json()["role"] == "hospital_staff"      # removing the picture doesn't change the role
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog.action).where(AuditLog.action == "id_card_removed")) == "id_card_removed"


def test_a_refused_removal_keeps_the_card():
    c, a = member(), make_admin()
    sid = apply(c).json()["id"]
    rid = c.post("/api/staff/id-card/removal", json={"note": "Changed my mind"}).json()["id"]
    a.post(f"/api/admin/staff-requests/{rid}/reject", json={"note": "Needed while you are staff"})
    assert c.get(f"/api/staff/requests/{sid}/id-card").status_code == 200
    assert c.get("/api/staff/me").json()["removal_request"]["review_note"] == "Needed while you are staff"


def test_staff_without_a_card_can_add_one_once_but_never_replace_it():
    c, a = member(), make_admin()
    assert c.post("/api/staff/id-card", json={"id_card": CARD}).json()["detail"]["code"] == "NO_STAFF_REQUEST"
    # An admin gives the staff role directly (no request, no card).
    a.patch(f"/api/admin/users/{uid('nurse@test.bd')}", json={"role": "hospital_staff", "hospital_id": "enam"})
    assert c.get("/api/staff/me").json()["id_card_request_id"] is None
    assert c.post("/api/staff/id-card", json={"id_card": ""}).json()["detail"]["code"] == "ID_CARD_REQUIRED"
    r = c.post("/api/staff/id-card", json={"id_card": CARD})
    assert r.status_code == 200 and r.json()["has_id_card"] and r.json()["status"] == "approved"
    assert c.get(f"/api/staff/requests/{r.json()['id']}/id-card").status_code == 200
    assert c.post("/api/staff/id-card", json={"id_card": CARD}).json()["detail"]["code"] == "ID_CARD_EXISTS"
    assert c.get("/api/auth/me").json()["role"] == "hospital_staff"
