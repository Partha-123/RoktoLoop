"""Hospital staff: a member asks for one hospital, an admin decides, staff see only their own hospital's requests
and get no rights to change hospitals, users or site content."""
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


def apply(c, hospital="enam", **kw):
    return c.post("/api/staff/request", json={"hospital_id": hospital, "job_title": "Blood bank officer", **kw})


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
    assert c.post("/api/staff/request", json={"hospital_id": "far", "job_title": "Nurse"}).json()["detail"]["code"] == "ALREADY_STAFF"


def test_admin_user_list_names_the_staff_hospital():
    c, a = member(), make_admin()
    sid = apply(c).json()["id"]
    a.post(f"/api/admin/staff-requests/{sid}/approve", json={})
    row = next(u for u in a.get("/api/admin/users?q=nurse").json() if u["email"] == "nurse@test.bd")
    assert (row["role"], row["hospital_name"]) == ("hospital_staff", "Enam Medical College Hospital")
