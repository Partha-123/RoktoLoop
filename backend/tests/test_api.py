"""End-to-end API tests against a throwaway SQLite database."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402

from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import BloodRequest, DonorAlert, DonorProfile, Hospital, Notification, User  # noqa: E402
from app.security import hash_password, limiter  # noqa: E402
from app.services.alerting import run_due  # noqa: E402
from app.services.notify import dispatch_pending  # noqa: E402
from app.models import utcnow as _utcnow  # noqa: E402

H = {"x-requested-with": "roktoloop"}
# Test fixture coordinates (approximate, for tests only — not seed data)
ENAM = dict(name_en="Enam Medical College Hospital", name_bn="এনাম মেডিকেল কলেজ হাসপাতাল", area="Savar",
            district="Dhaka", lat=23.8457, lon=90.2560, aliases=["Enam Medical", "এনাম মেডিকেল"])


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    init_db()
    limiter.reset()
    with SessionLocal() as db:
        db.add(Hospital(id="enam", **ENAM))
        db.add(Hospital(id="far", name_en="Far Hospital", district="Sylhet", lat=24.89, lon=91.87))
        db.commit()
    yield


def client() -> TestClient:
    return TestClient(app, headers=H)


def register(c: TestClient, email: str, phone: str, name="Test User", lang="bn"):
    # All test users share one client IP; reset so fixture setup isn't throttled.
    limiter.reset()
    r = c.post("/api/auth/register", json={"full_name": name, "email": email, "phone": phone,
                                           "password": "s3cure-pass-xyz", "preferred_language": lang})
    assert r.status_code == 200, r.text
    return r.json()


def make_donor(email, phone, group="A+", lat=23.85, lon=90.26, **profile):
    c = client()
    register(c, email, phone, name="Donor " + email.split("@")[0].title())
    r = c.put("/api/donor/profile", json={"blood_group": group, "lat": lat, "lon": lon, "area_label": "Savar",
                                          "allow_critical_at_night": True, **profile})
    assert r.status_code == 200, r.text
    return c


def make_admin(email="admin@test.bd"):
    with SessionLocal() as db:
        db.add(User(email=email, phone="01700000009", full_name="Admin", role="admin",
                    password_hash=hash_password("admin-pass-123")))
        db.commit()
    c = client()
    assert c.post("/api/auth/login", json={"email": email, "password": "admin-pass-123"}).status_code == 200
    return c


def new_request(c, units=6, group="A+", hours=10, urgency="critical", phone="01812345678", **kw):
    # critical + donors allowing night alerts: tests pass at any hour of the Dhaka day
    dl = (_utcnow() + timedelta(hours=hours)).isoformat() + "Z"
    return c.post("/api/requests", json={"blood_group": group, "units": units, "hospital_id": "enam",
                                         "deadline": dl, "urgency": urgency, "contact_phone": phone, **kw})


# ------------------------------------------------------------------ auth & security
def test_register_login_me_logout():
    c = client()
    register(c, "a@test.bd", "01711111111")
    assert c.get("/api/auth/me").json()["email"] == "a@test.bd"
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401
    assert c.post("/api/auth/login", json={"email": "a@test.bd", "password": "wrong-pass-1"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "a@test.bd", "password": "s3cure-pass-xyz"}).status_code == 200


def test_validation_and_duplicates():
    c = client()
    bad = c.post("/api/auth/register", json={"full_name": "X", "email": "nope", "phone": "123", "password": "short"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "VALIDATION_ERROR"
    register(c, "dup@test.bd", "01711111111")
    r = client().post("/api/auth/register", json={"full_name": "Dup", "email": "dup@test.bd", "phone": "01711111112",
                                                  "password": "s3cure-pass-xyz"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "EMAIL_TAKEN"
    r = client().post("/api/auth/register", json={"full_name": "Ph", "email": "ph@test.bd", "phone": "12345",
                                                  "password": "s3cure-pass-xyz"})
    assert r.json()["detail"]["code"] == "INVALID_PHONE"


def test_csrf_header_required():
    c = TestClient(app)  # no x-requested-with header
    r = c.post("/api/auth/login", json={"email": "a@test.bd", "password": "x"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "CSRF_HEADER_MISSING"


def test_login_rate_limited():
    c = client()
    codes = [c.post("/api/auth/login", json={"email": "x@test.bd", "password": "nope-nope"}).status_code
             for _ in range(12)]
    assert codes[-1] == 429


def test_password_reset_flow():
    c = client()
    register(c, "r@test.bd", "01711111111")
    assert client().post("/api/auth/forgot", json={"email": "r@test.bd"}).json() == {"ok": True}
    assert client().post("/api/auth/forgot", json={"email": "nobody@test.bd"}).json() == {"ok": True}
    with SessionLocal() as db:
        n = db.scalar(select(Notification).where(Notification.kind == "PASSWORD_RESET"))
        token = n.payload["link"].split("token=")[1]
    assert client().post("/api/auth/reset", json={"token": token, "password": "brand-new-pass-1"}).status_code == 200
    assert client().post("/api/auth/reset", json={"token": token, "password": "again-new-pass-1"}).status_code == 400
    assert client().post("/api/auth/login", json={"email": "r@test.bd", "password": "brand-new-pass-1"}).status_code == 200


def test_admin_endpoints_need_admin():
    c = client()
    register(c, "m@test.bd", "01711111111")
    assert c.get("/api/admin/overview").status_code == 403
    assert client().get("/api/admin/overview").status_code == 401
    assert make_admin().get("/api/admin/overview").status_code == 200


def test_security_headers_and_no_internal_errors():
    r = client().get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert client().get("/api/requests/does-not-exist").json()["detail"]["code"] == "NOT_FOUND"


# ------------------------------------------------------------------ donor profile & privacy
def test_donor_location_is_snapped_and_bd_only():
    c = make_donor("d@test.bd", "01711111111", lat=23.801234, lon=90.412345)
    p = c.get("/api/donor/profile").json()
    assert (p["lat"], p["lon"]) != (23.801234, 90.412345)
    r = c.put("/api/donor/profile", json={"blood_group": "A+", "lat": 51.5, "lon": -0.1})
    assert r.json()["detail"]["code"] == "LOCATION_OUTSIDE_BANGLADESH"


def test_find_donors_returns_counts_only():
    make_donor("d1@test.bd", "01711111111", "A+")
    make_donor("d2@test.bd", "01711111112", "O-")
    make_donor("d3@test.bd", "01711111113", "B+")
    r = client().get("/api/donors/availability", params={"hospital_id": "enam", "blood_group": "A+"}).json()
    assert r["total"] == 2 and r["exact_group"] == 1
    assert "lat" not in str(r) and "phone" not in str(r)


# ------------------------------------------------------------------ AI-1 endpoint
def test_extract_banglish():
    r = client().post("/api/requests/extract",
                      json={"text": "Kal sokal 10 tar moddhe Savar Enam Medical e 2 bag A+ blood lagbe"}).json()
    assert r["fields"]["blood_group"]["value"] == "A+"
    assert r["fields"]["units"]["value"] == 2
    assert r["fields"]["hospital"]["value"] == "enam"
    assert r["missing"] == [] and r["language"] == "banglish"
    assert r["fields"]["deadline"]["value"].endswith("04:00:00Z")   # 10:00 Dhaka = 04:00 UTC


# ------------------------------------------------------------------ requests
def test_create_request_validation_and_public_privacy():
    c = client()
    register(c, "req@test.bd", "01811111111")
    assert new_request(c, hours=0.1).json()["detail"]["code"] == "DEADLINE_TOO_SOON"
    assert new_request(c, phone="999").json()["detail"]["code"] == "INVALID_PHONE"
    r = new_request(c, note="Thalassemia patient")
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    pub = client().get(f"/api/requests/{rid}").json()
    assert "contact_phone" not in pub and pub["required_units"] == 6
    assert c.get(f"/api/requests/{rid}").json()["contact_phone"] == "01812345678"   # requester sees own phone


def test_duplicate_request_needs_confirmation():
    c = client()
    register(c, "req@test.bd", "01811111111")
    assert new_request(c, units=2).status_code == 200
    r = new_request(c, units=2)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "REQUEST_DUPLICATE"
    r = new_request(c, units=2, confirm_not_duplicate=True)
    assert r.status_code == 200 and r.json()["review_state"] in ("none", "needs_review")


# ------------------------------------------------------------------ QDPA end to end
def test_qdpa_wave_alerts_nearby_eligible_donors_only():
    req_c = client()
    register(req_c, "req@test.bd", "01811111111")
    for i in range(8):
        make_donor(f"near{i}@test.bd", f"0171111111{i}", "A+", lat=23.85 + i * 0.002)
    make_donor("wronggroup@test.bd", "01722222221", "B+")
    make_donor("faraway@test.bd", "01722222222", "A+", lat=24.89, lon=91.87)
    make_donor("recent@test.bd", "01722222223", "A+", last_donation=(_utcnow() - timedelta(days=20)).date().isoformat())
    make_donor("optout@test.bd", "01722222224", "A+", alerts_enabled=False)
    rid = new_request(req_c, units=2).json()["id"]
    out = run_due(SessionLocal)
    assert out and out[0][1].startswith("wave:")
    with SessionLocal() as db:
        alerted = {db.get(User, a.donor_id).email for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid))}
        n_alert_notes = len(db.scalars(select(Notification).where(Notification.kind == "ALERT_NEW")).all())
    assert alerted == {f"near{i}@test.bd" for i in range(8)}
    assert n_alert_notes == 8
    assert run_due(SessionLocal) == []   # pacing: nothing due right after a wave


def test_fulfilment_stops_alerts_and_withdraws():
    req_c = client()
    register(req_c, "req@test.bd", "01811111111")
    donors = [make_donor(f"d{i}@test.bd", f"0171111111{i}", "A+") for i in range(4)]
    rid = new_request(req_c, units=2).json()["id"]
    run_due(SessionLocal)
    ids = [d.post(f"/api/requests/{rid}/contributions", json={"units": 1}).json()["contribution_id"] for d in donors[:2]]
    for cid in ids:
        assert req_c.post(f"/api/contributions/{cid}/status", json={"to": "confirmed"}).status_code == 200
    with SessionLocal() as db:
        r = db.get(BloodRequest, rid)
        assert r.status == "matched" and r.fulfillment_status == "fulfilled" and r.next_check_at is None
        states = {a.state for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid))}
    assert states <= {"withdrawn", "can_donate"}
    assert donors[3].post(f"/api/requests/{rid}/contributions", json={"units": 1}).status_code == 409


# ------------------------------------------------------------------ multi-donor over HTTP
def test_multi_donor_progress_views_and_permissions():
    req_c = client()
    register(req_c, "req@test.bd", "01811111111")
    a, b, c3 = (make_donor(f"m{i}@test.bd", f"0171111111{i}", "O+") for i in range(3))
    rid = new_request(req_c, units=6).json()["id"]
    ca = a.post(f"/api/requests/{rid}/contributions", json={"units": 2}).json()
    assert ca["progress"]["pending"] == 2 and ca["progress"]["confirmed"] == 0
    cb = b.post(f"/api/requests/{rid}/contributions", json={"units": 1}).json()
    req_c.post(f"/api/contributions/{ca['contribution_id']}/status", json={"to": "confirmed"})
    # donor b cannot confirm their own; donor a cannot cancel b's
    assert b.post(f"/api/contributions/{cb['contribution_id']}/status", json={"to": "confirmed"}).status_code == 403
    assert a.post(f"/api/contributions/{cb['contribution_id']}/status", json={"to": "cancelled", "as_role": "donor"}).status_code == 403
    view = req_c.get(f"/api/requests/{rid}/contributions").json()
    assert view["funnel"]["committed"] == 2  # donors who pledged by browsing (no alert) are counted too
    assert view["progress"] == {"required": 6, "confirmed": 2, "pending": 1, "completed": 0, "remaining": 4,
                                "open_capacity": 3, "active_donors": 2, "status": "partially_fulfilled"}
    assert c3.get(f"/api/requests/{rid}/contributions").status_code == 403   # other donors can't see list
    mine = a.get("/api/me/contributions").json()
    assert mine[0]["units"] == 2 and mine[0]["status"] == "confirmed" and "cancelled" in mine[0]["actions"]
    det = c3.get(f"/api/requests/{rid}").json()
    assert det["viewer"]["can_contribute"] and det["progress"]["open_capacity"] == 3
    over = c3.post(f"/api/requests/{rid}/contributions", json={"units": 5}).json()
    assert over["detail"]["code"] == "CONTRIB_UNITS_ABOVE_DONOR_MAX"
    adm = make_admin().get(f"/api/admin/requests/{rid}/fulfilment").json()
    assert adm["progress"] == view["progress"] and not adm["counter_drift"]
    assert all(x["phone"].startswith("•") for x in adm["contributions"])


def test_concurrent_http_contributions_never_over_commit():
    req_c = client()
    register(req_c, "req@test.bd", "01811111111")
    donors = [make_donor(f"c{i}@test.bd", f"0172{i:07d}", "O-") for i in range(16)]
    rid = new_request(req_c, units=6).json()["id"]
    barrier, results = threading.Barrier(len(donors)), []

    def go(c, units):
        barrier.wait()
        results.append(c.post(f"/api/requests/{rid}/contributions", json={"units": units}))

    ts = [threading.Thread(target=go, args=(c, 1 + i % 2)) for i, c in enumerate(donors)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    ok = [r.json()["units"] for r in results if r.status_code == 200]
    assert sum(ok) == 6, [r.json() for r in results]
    with SessionLocal() as db:
        r = db.get(BloodRequest, rid)
        assert r.pending_units == 6 and r.confirmed_units == 0


def test_cancel_request_by_requester_only():
    req_c = client()
    register(req_c, "req@test.bd", "01811111111")
    d = make_donor("x@test.bd", "01711111111", "A+")
    rid = new_request(req_c, units=2).json()["id"]
    d.post(f"/api/requests/{rid}/contributions", json={"units": 1})
    assert d.post(f"/api/requests/{rid}/cancel").status_code == 403
    assert req_c.post(f"/api/requests/{rid}/cancel").json()["status"] == "cancelled"
    assert d.get("/api/me/contributions").json()[0]["status"] == "cancelled"


# ------------------------------------------------------------------ notifications
def test_notifications_bilingual_and_dispatch_without_providers():
    req_c = client()
    register(req_c, "req@test.bd", "01811111111", lang="bn")
    d = make_donor("n@test.bd", "01711111111", "A+")
    rid = new_request(req_c, units=1).json()["id"]
    d.post(f"/api/requests/{rid}/contributions", json={"units": 1})
    items = req_c.get("/api/notifications").json()["items"]
    assert any("রক্তদাতা" in i["body"] for i in items)   # Bangla text for a Bangla user
    with SessionLocal() as db:
        dispatch_pending(db)
        db.commit()
        n = db.scalar(select(Notification).where(Notification.kind == "CONTRIBUTION_SUBMITTED"))
        assert n.channels.get("email") == "skipped" and n.channels.get("push") == "skipped"


# ------------------------------------------------------------------ admin
def test_admin_policy_validation_and_audit():
    adm = make_admin()
    assert adm.patch("/api/admin/policy", json={"fatigue_max_alerts_30d": 10}).status_code == 200
    bad = adm.patch("/api/admin/policy", json={"fatigue_max_alerts_30d": 999})
    assert bad.status_code == 422
    assert adm.get("/api/admin/policy").json()["values"]["fatigue_max_alerts_30d"] == 10
    assert adm.get("/api/admin/audit").json()[0]["action"] == "update_policy"


def test_admin_cannot_demote_self_and_staff_needs_hospital():
    adm = make_admin()
    me_id = adm.get("/api/auth/me").json()["id"]
    assert adm.patch(f"/api/admin/users/{me_id}", json={"role": "member"}).status_code == 409
    c = client()
    uid_ = register(c, "s@test.bd", "01711111111")["id"]
    assert adm.patch(f"/api/admin/users/{uid_}", json={"role": "hospital_staff"}).status_code == 422
    assert adm.patch(f"/api/admin/users/{uid_}", json={"role": "hospital_staff", "hospital_id": "enam"}).status_code == 200


def test_login_accepts_reserved_test_domain_accounts():
    """Seeded demo accounts use *.test addresses; login must not reject them as malformed."""
    with SessionLocal() as db:
        db.add(User(email="donor@demo.roktoloop.test", phone="01700000077", full_name="Demo Donor", role="member",
                    password_hash=hash_password("demo-pass-2026")))
        db.commit()
    r = client().post("/api/auth/login", json={"email": " Donor@Demo.RoktoLoop.test ", "password": "demo-pass-2026"})
    assert r.status_code == 200, r.text


def test_password_reset_and_logout_all_revoke_old_sessions():
    import hashlib, secrets as _s
    from datetime import timedelta as _td
    from app.models import PasswordResetToken
    import time
    old = client()
    uid_ = register(old, "rev@test.bd", "01711111191")["id"]
    assert old.get("/api/auth/me").status_code == 200
    time.sleep(1.1)  # token iat has 1-second resolution
    raw = _s.token_urlsafe(32)
    with SessionLocal() as db:
        db.add(PasswordResetToken(token_hash=hashlib.sha256(raw.encode()).hexdigest(), user_id=uid_,
                                  expires_at=datetime.now() + _td(days=1)))
        db.commit()
    r = client().post("/api/auth/reset", json={"token": raw, "password": "brand-new-pass-1"})
    assert r.status_code == 200, r.text
    assert old.get("/api/auth/me").status_code == 401  # stolen/old session no longer works
    time.sleep(1.1)
    fresh = client()
    assert fresh.post("/api/auth/login", json={"email": "rev@test.bd", "password": "brand-new-pass-1"}).status_code == 200
    other = client()
    other.post("/api/auth/login", json={"email": "rev@test.bd", "password": "brand-new-pass-1"})
    time.sleep(1.1)
    assert fresh.post("/api/auth/logout-all").status_code == 200
    assert other.get("/api/auth/me").status_code == 401


def test_rate_limit_uses_forwarded_ip_only_from_trusted_proxy(monkeypatch):
    import dataclasses
    from app import security
    monkeypatch.setattr(security, "settings", dataclasses.replace(security.settings, proxy_secret="s3cret-proxy"))
    c = client()
    def login(ip, secret):
        return c.post("/api/auth/login", json={"email": "x@test.bd", "password": "nope-nope"},
                      headers={"x-rl-client-ip": ip, "x-rl-proxy-secret": secret}).status_code
    # 10 failed logins from one visitor behind the proxy, then that visitor is limited...
    assert [login("1.1.1.1", "s3cret-proxy") for _ in range(11)][-1] == 429
    # ...but a different visitor behind the same proxy is not.
    assert login("2.2.2.2", "s3cret-proxy") == 401
    # A wrong secret means the header is ignored (falls back to the socket IP).
    limiter.reset()
    assert [login(f"9.9.9.{i}", "wrong") for i in range(11)][-1] == 429
