"""End-to-end tests for the hospital directory, badges, donation types and
cooldowns, rare-group priority / registry, and recurring-patient plans."""
from __future__ import annotations

import sys
import threading
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update

from app.db import SessionLocal
from app.models import (
    AuditLog, BadgeAward, BloodRequest, DonationRecord, DonorAlert, DonorProfile, Hospital, Notification, PlanCycle,
    User, utcnow,
)
from app.security import limiter
from app.services import policy as pol
from app.services.alerting import run_due
from app.services.donations import lock_user, recompute_badges
from app.services.notify import dispatch_pending
from app.services.recurring import run_scheduler
from test_api import ENAM, client, fresh_db, make_admin, make_donor, new_request, register  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def bd_today():
    """Today in Asia/Dhaka (UTC+6): donation dates are Bangladesh calendar dates."""
    return (utcnow() + timedelta(hours=6)).date()


def dhaka_noon_within(start, end):
    """First 12:00 Dhaka time (06:00 UTC) between start and end, or start itself."""
    t = start.replace(hour=6, minute=0, second=0)
    if t < start:
        t += timedelta(days=1)
    return t if t < end else start


def requester(email="req@test.bd", phone="01811111111"):
    c = client()
    register(c, email, phone, name="Requester Person")
    return c


def donate(req_c, donor_c, rid, units=1):
    """Pledge -> requester confirms -> requester marks completed (verified)."""
    r = donor_c.post(f"/api/requests/{rid}/contributions", json={"units": units})
    assert r.status_code == 200, r.text
    cid = r.json()["contribution_id"]
    assert req_c.post(f"/api/contributions/{cid}/status", json={"to": "confirmed"}).status_code == 200
    r = req_c.post(f"/api/contributions/{cid}/status", json={"to": "completed"})
    assert r.status_code == 200, r.text
    return cid


def age_donations(email, days):
    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == email))
        for rec in db.scalars(select(DonationRecord).where(DonationRecord.donor_id == uid)):
            rec.donated_at -= timedelta(days=days)
        db.commit()


def uid_of(email):
    """Look up a user id. Never call inside an open SessionLocal block: on SQLite
    every session takes the write lock (BEGIN IMMEDIATE), so a nested one waits."""
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


def awards(email):
    uid = uid_of(email)
    with SessionLocal() as db:
        return {a.key: a.count for a in db.scalars(select(BadgeAward).where(
            BadgeAward.user_id == uid, BadgeAward.revoked_at.is_(None)))}


def add_hospital(hid, name, lat=23.846, lon=90.257, **kw):
    from roktoloop_core.hospitals import search_key
    with SessionLocal() as db:
        db.add(Hospital(id=hid, name_en=name, lat=lat, lon=lon, district=kw.pop("district", "Dhaka"),
                        search_key=search_key(name, kw.get("name_bn", "")), **kw))
        db.commit()


# ================================================================== 1. hospital directory
def test_import_dedupes_records_source_and_is_repeatable():
    from import_hospitals_osm import LICENCE, import_elements
    els = [
        {"type": "node", "id": 1, "lat": 22.36, "lon": 91.83,
         "tags": {"amenity": "hospital", "name": "Chattogram Medical College Hospital",
                  "name:bn": "চট্টগ্রাম মেডিকেল কলেজ হাসপাতাল", "operator:type": "government"}},
        {"type": "way", "id": 2, "center": {"lat": 22.3601, "lon": 91.8301},
         "tags": {"amenity": "hospital", "name": "Chattogram Medical College Hospital"}},  # same place twice
        {"type": "node", "id": 3, "lat": 22.40, "lon": 91.80, "tags": {"amenity": "clinic"}},  # no name
        {"type": "node", "id": 4, "lat": 24.9, "lon": 91.87, "tags": {"amenity": "clinic", "name": "Sylhet Care Clinic"}},
    ]
    admin = {"node/1": {4: ("Chattogram", "চট্টগ্রাম বিভাগ"), 5: ("Chattogram", ""), 6: ("Panchlaish", "")},
             "node/4": {4: ("Sylhet", ""), 5: ("Sylhet", ""), 6: ("", "")}}
    now = utcnow()
    with SessionLocal() as db:
        s1 = import_elements(db, els, admin, now)
        db.commit()
        assert s1["added"] == 2 and s1["duplicates_merged"] == 1 and s1["skipped_no_name"] == 1
        h = db.scalar(select(Hospital).where(Hospital.osm_id == "node/1"))
        assert h.source == "osm" and h.licence == LICENCE and h.verification == "imported"
        assert h.facility_type == "govt_medical_college" and h.district == "Chattogram" and h.upazila == "Panchlaish"
        s2 = import_elements(db, els, admin, now)  # second run: nothing new
        db.commit()
        assert s2["added"] == 0 and s2["updated"] == 2
        assert db.scalar(select(Hospital).where(Hospital.osm_id == "node/1")).id == h.id


def test_search_works_in_bangla_and_english_with_filters():
    add_hospital("dmc", "Dhaka Medical College Hospital", name_bn="ঢাকা মেডিকেল কলেজ হাসপাতাল", lat=23.725, lon=90.397)
    add_hospital("syl", "Sylhet MAG Osmani Medical College Hospital", district="Sylhet", lat=24.9, lon=91.86)
    c = client()
    for q in ("dhaka med", "ঢাকা মেডি", "DHAKA MEDICAL"):
        ids = [h["id"] for h in c.get("/api/hospitals", params={"q": q}).json()]
        assert "dmc" in ids, q
    assert [h["id"] for h in c.get("/api/hospitals", params={"q": "medical", "district": "Sylhet"}).json()] == ["syl"]
    near = c.get("/api/hospitals", params={"near_lat": 24.9, "near_lon": 91.86, "limit": 1}).json()
    assert near[0]["id"] == "syl" and near[0]["distance_km"] < 1
    page = c.get("/api/hospitals", params={"paged": "true", "limit": 1}).json()
    assert len(page["items"]) == 1 and page["has_more"] is True
    recent = c.get("/api/hospitals", params={"ids": "syl,dmc"}).json()
    assert {h["id"] for h in recent} == {"syl", "dmc"}


def test_suggested_hospital_usable_unverified_then_reviewed_by_admin():
    c = requester()
    r = c.post("/api/hospitals/suggest", json={"name": "New Life Clinic Savar", "district": "Dhaka"})
    assert r.status_code == 200, r.text
    h = r.json()
    assert h["verification"] == "suggested" and h["coords_approx"] is True and h["verified"] is False
    # usable on a request right away, shown as unverified
    dl = (utcnow() + timedelta(hours=10)).isoformat() + "Z"
    req = c.post("/api/requests", json={"blood_group": "A+", "units": 1, "hospital_id": h["id"], "deadline": dl,
                                        "contact_phone": "01812345678"})
    assert req.status_code == 200 and req.json()["hospital"]["verification"] == "suggested"
    assert c.post("/api/hospitals/suggest", json={"name": "X Clinic", "district": "Atlantis"}).json()["detail"][
        "code"] == "UNKNOWN_DISTRICT"
    # admin queue -> merge into an existing hospital; the request moves too
    admin = make_admin()
    q = admin.get("/api/admin/hospitals", params={"status": "suggested"}).json()
    assert [x["id"] for x in q["items"]] == [h["id"]]
    assert client().get("/api/admin/hospitals").status_code in (401, 403)
    m = admin.post(f"/api/admin/hospitals/{h['id']}/merge", json={"into": "enam"})
    assert m.status_code == 200 and m.json()["moved"]["requests"] == 1
    with SessionLocal() as db:
        assert db.get(Hospital, h["id"]).verification == "merged"
        assert db.scalar(select(AuditLog).where(AuditLog.action == "hospital_merge")) is not None
    # approve flow notifies the suggester
    h2 = c.post("/api/hospitals/suggest", json={"name": "Hope Hospital", "district": "Dhaka", "lat": 23.8,
                                               "lon": 90.3}).json()
    assert admin.post(f"/api/admin/hospitals/{h2['id']}/review", json={"action": "approve"}).json()["verified"]
    with SessionLocal() as db:
        assert db.scalar(select(Notification).where(Notification.kind == "HOSPITAL_SUGGESTION_APPROVED")) is not None


def test_logo_requires_permission_note():
    admin = make_admin()
    r = admin.patch("/api/admin/hospitals/enam/details", json={"logo_url": "https://example.org/logo.png"})
    assert r.json()["detail"]["code"] == "LOGO_PERMISSION_REQUIRED"
    r = admin.patch("/api/admin/hospitals/enam/details", json={"logo_url": "https://example.org/logo.png",
                                                               "logo_permission_note": "Email from hospital 2026-11-01"})
    assert r.status_code == 200 and r.json()["badge"]["logo_url"]


# ================================================================== 2. badges
def test_hospital_badges_count_and_distinct_hospitals():
    add_hospital("delta", "Delta Hospital", lat=23.85, lon=90.26)
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    rid = new_request(req, units=1).json()["id"]
    donate(req, d, rid)
    assert awards("d1@test.bd") == {"h:enam": 1, "m:donations_1": 1}
    age_donations("d1@test.bd", 100)  # past the 90-day cooldown
    limiter.reset()
    rid2 = new_request(req, units=1, phone="01812345679").json()["id"]
    donate(req, d, rid2)
    assert awards("d1@test.bd")["h:enam"] == 2
    age_donations("d1@test.bd", 100)
    limiter.reset()
    rid3 = new_request(req, units=1, phone="01812345670", hospital_id="delta").json()["id"]
    donate(req, d, rid3)
    a = awards("d1@test.bd")
    assert a["h:enam"] == 2 and a["h:delta"] == 1 and "m:donations_3" in a
    mine = d.get("/api/me/badges").json()
    assert {h["hospital_id"]: h["count"] for h in mine["hospitals"]} == {"enam": 2, "delta": 1}
    assert mine["verified_donations"] == 3 and mine["next"]["code"] == "donations_5"
    assert mine["hospitals"][0]["monogram"] and isinstance(mine["hospitals"][0]["hue"], int)


def test_milestone_awarded_once_even_concurrently():
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    donate(req, d, new_request(req, units=1).json()["id"])
    uid = uid_of("d1@test.bd")
    errors = []

    def run():
        db = SessionLocal()
        try:
            lock_user(db, uid)
            recompute_badges(db, uid, utcnow())
            db.commit()
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)
            db.rollback()
        finally:
            db.close()
    ts = [threading.Thread(target=run) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    with SessionLocal() as db:
        rows = db.scalars(select(BadgeAward).where(BadgeAward.user_id == uid, BadgeAward.key == "m:donations_1")).all()
        assert len(rows) == 1
        assert db.scalar(select(AuditLog.id).where(AuditLog.action == "badge_award").limit(1))
        n_awards = len(db.scalars(select(AuditLog).where(AuditLog.action == "badge_award",
                                                         AuditLog.target == f"user:{uid}")).all())
        assert n_awards == 2  # m:donations_1 + h:enam, each logged once


def test_no_badges_for_cancelled_self_reported_or_donor_self_confirmation():
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    rid = new_request(req, units=2).json()["id"]
    cid = d.post(f"/api/requests/{rid}/contributions", json={"units": 1}).json()["contribution_id"]
    # the donor cannot complete (verify) their own donation
    r = d.post(f"/api/contributions/{cid}/status", json={"to": "completed"})
    assert r.status_code in (403, 409)
    assert d.post(f"/api/contributions/{cid}/status", json={"to": "cancelled"}).status_code == 200
    # self-reported past donation: cooldown yes, badge no
    r = d.post("/api/donor/donations", json={"donation_type": "whole_blood", "date": (bd_today() - timedelta(days=10)).isoformat()})
    assert r.status_code == 200 and r.json()["counts_for_badges"] is False
    assert awards("d1@test.bd") == {}
    with SessionLocal() as db:
        assert db.scalar(select(DonationRecord).where(DonationRecord.contribution_id == cid)) is None
    elig = d.get("/api/donor/eligibility").json()["products"]
    assert next(p for p in elig if p["product"] == "whole_blood")["days_left"] == 80


def test_duplicate_donation_needs_review_and_revocation_updates_badges():
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    rid1 = new_request(req, units=1).json()["id"]
    rid2 = new_request(req, units=1, phone="01812345679").json()["id"]
    c1 = d.post(f"/api/requests/{rid1}/contributions", json={"units": 1}).json()["contribution_id"]
    c2 = d.post(f"/api/requests/{rid2}/contributions", json={"units": 1}).json()["contribution_id"]
    for c in (c1, c2):
        req.post(f"/api/contributions/{c}/status", json={"to": "confirmed"})
        assert req.post(f"/api/contributions/{c}/status", json={"to": "completed"}).status_code == 200
    uid = uid_of("d1@test.bd")
    with SessionLocal() as db:
        vs = sorted(r.verification for r in db.scalars(select(DonationRecord).where(DonationRecord.donor_id == uid)))
    assert vs == ["needs_review", "verified"]  # same-day double completion is held for review
    assert awards("d1@test.bd") == {"h:enam": 1, "m:donations_1": 1}
    admin = make_admin()
    queue = admin.get("/api/admin/donations").json()
    assert len(queue) == 1
    verified = [r for r in admin.get("/api/admin/donations", params={"status": "verified"}).json()]
    r = admin.post(f"/api/admin/donations/{verified[0]['id']}", json={"action": "revoke", "note": "did not happen"})
    assert r.status_code == 200
    assert awards("d1@test.bd") == {}  # count to 0: hospital and milestone badges removed
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "badge_revoke")) is not None
    # the donor cannot verify anything, other users get 403
    assert d.post(f"/api/admin/donations/{queue[0]['id']}", json={"action": "verify"}).status_code == 403


def test_public_profile_privacy_and_visibility():
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    donate(req, d, new_request(req, units=1).json()["id"])
    pid = d.get("/api/me/badges").json()["public_id"]
    other = requester("o@test.bd", "01811111112")
    r = other.get(f"/api/donors/{pid}/profile")
    assert r.status_code == 200 and r.headers["x-robots-tag"].startswith("noindex")
    body = r.text
    for secret in ("01711111111", "d1@test.bd", "Savar", "23.85", "90.26"):
        assert secret not in body
    assert r.json()["hospitals"] is None and r.json()["verified_donations"] == 1  # default: milestones only
    d.patch("/api/donor/preferences", json={"badge_visibility": "all"})
    assert other.get(f"/api/donors/{pid}/profile").json()["hospitals"][0]["hospital_id"] == "enam"
    d.patch("/api/donor/preferences", json={"badge_visibility": "hidden"})
    assert other.get(f"/api/donors/{pid}/profile").status_code == 404
    assert client().get(f"/api/donors/{pid}/profile").status_code == 401  # logged-in users only
    # nobody else can change badges or definitions
    assert other.patch("/api/admin/badges/donations_1", json={"threshold": 2}).status_code == 403


# ================================================================== 3. donation types & cooldowns
def test_cooldown_dates_and_configured_values():
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    donate(req, d, new_request(req, units=1).json()["id"])
    e = {p["product"]: p for p in d.get("/api/donor/eligibility").json()["products"]}
    today = (utcnow() + timedelta(hours=6)).date()
    assert e["whole_blood"]["next_eligible"] == (today + timedelta(days=90)).isoformat()
    assert e["whole_blood"]["days_left"] == 90
    admin = make_admin()
    assert admin.put("/api/admin/cooldowns", json={"from_type": "whole_blood", "to_type": "whole_blood",
                                                    "days": 120}).status_code == 200
    e = {p["product"]: p for p in d.get("/api/donor/eligibility").json()["products"]}
    assert e["whole_blood"]["days_left"] == 120


def test_platelet_cooldown_and_platelet_request_only_reaches_opted_in_donors():
    req = requester()
    pl = make_donor("pl@test.bd", "01711111111", group="B+")
    wb_only = make_donor("wb@test.bd", "01711111112", group="B+")
    pl.patch("/api/donor/preferences", json={"products": ["whole_blood", "platelets"]})
    rid = new_request(req, units=1, group="B+", product_type="platelets").json()["id"]
    run_due(SessionLocal, utcnow())
    with SessionLocal() as db:
        alerted = {a.donor_id for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid))}
    assert alerted == {uid_of("pl@test.bd")}
    assert wb_only.post(f"/api/requests/{rid}/contributions", json={"units": 1}).json()["detail"][
        "code"] == "CONTRIB_PRODUCT_NOT_OPTED_IN"
    donate(req, pl, rid)
    e = {p["product"]: p for p in pl.get("/api/donor/eligibility").json()["products"]}
    assert e["platelets"]["days_left"] == 14 and e["whole_blood"]["days_left"] == 28


def test_cooldown_donor_excluded_from_waves_queued_alerts_and_direct_link():
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    other = make_donor("d2@test.bd", "01711111112")
    rid_a = new_request(req, units=1).json()["id"]
    rid_b = new_request(req, units=3, phone="01812345679").json()["id"]
    with SessionLocal() as db:  # allow a donor to be alerted for two requests in one run
        pol.save(db, {"fatigue_min_gap_minutes": 0})
        db.commit()
    run_due(SessionLocal, utcnow())  # both donors alerted for both requests, notifications queued
    donate(req, d, rid_a)            # d donates -> cooldown
    d1 = uid_of("d1@test.bd")
    with SessionLocal() as db:
        st = db.scalar(select(DonorAlert.state).where(DonorAlert.request_id == rid_b, DonorAlert.donor_id == d1))
        assert st == "withdrawn"
        dispatch_pending(db)
        db.commit()
        n = db.scalar(select(Notification).where(Notification.user_id == d1,
                                                 Notification.kind == "ALERT_NEW", Notification.request_id == rid_b))
        assert n.channels.get("suppressed") == "WITHDRAWN"
    inbox = d.get("/api/notifications").json()["items"]
    assert not any(i["kind"] == "ALERT_NEW" and i["request_id"] == rid_b for i in inbox)
    # direct link: blocked with a clear code and the date
    r = d.post(f"/api/requests/{rid_b}/contributions", json={"units": 1})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "CONTRIB_DONOR_IN_COOLDOWN"
    assert r.json()["detail"]["days_left"] == 90
    assert d.get(f"/api/requests/{rid_b}").json()["viewer"]["reason"] == "CONTRIB_DONOR_IN_COOLDOWN"
    # a new request: d is skipped (cooldown), a fresh donor is alerted
    # (d2 already had 2 alerts today, so fatigue limits hold d2 back; that is correct too)
    make_donor("d3@test.bd", "01711111113")
    limiter.reset()
    rid_c = new_request(req, units=1, phone="01812345670").json()["id"]
    run_due(SessionLocal, utcnow())
    with SessionLocal() as db:
        alerted = {a.donor_id for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid_c))}
    assert uid_of("d1@test.bd") not in alerted and uid_of("d3@test.bd") in alerted
    assert other  # used


def test_queued_alert_suppressed_if_cooldown_starts_before_dispatch():
    req = requester()
    d = make_donor("d1@test.bd", "01711111111")
    rid = new_request(req, units=1).json()["id"]
    run_due(SessionLocal, utcnow())
    # donor reports a donation made yesterday before the alert goes out
    d.post("/api/donor/donations", json={"date": (bd_today() - timedelta(days=1)).isoformat()})
    with SessionLocal() as db:
        # simulate a retry of an alert that was not withdrawn
        db.execute(update(DonorAlert).values(state="sent"))
        dispatch_pending(db)
        db.commit()
        n = db.scalar(select(Notification).where(Notification.kind == "ALERT_NEW", Notification.request_id == rid))
        assert n.channels["suppressed"] == "COOLDOWN"


def test_cooldown_reminder_sent_exactly_once():
    d = make_donor("d1@test.bd", "01711111111")
    d.patch("/api/donor/preferences", json={"remind_when_eligible": True})
    d.post("/api/donor/donations", json={"date": (bd_today() - timedelta(days=91)).isoformat()})
    for _ in range(3):
        run_scheduler(SessionLocal, utcnow())
    with SessionLocal() as db:
        n = db.scalars(select(Notification).where(Notification.kind == "COOLDOWN_ENDED")).all()
    assert len(n) == 1


def test_editing_or_removing_past_donation_recalculates_eligibility():
    d = make_donor("d1@test.bd", "01711111111")
    rec = d.post("/api/donor/donations", json={"date": (bd_today() - timedelta(days=30)).isoformat()}).json()
    wb = lambda: next(p for p in d.get("/api/donor/eligibility").json()["products"] if p["product"] == "whole_blood")  # noqa: E731
    assert not wb()["eligible"]
    d.patch(f"/api/donor/donations/{rec['id']}", json={"date": (bd_today() - timedelta(days=200)).isoformat()})
    assert wb()["eligible"]
    d.patch(f"/api/donor/donations/{rec['id']}", json={"date": (bd_today() - timedelta(days=10)).isoformat()})
    assert not wb()["eligible"]
    d.delete(f"/api/donor/donations/{rec['id']}")
    assert wb()["eligible"]


# ================================================================== 4. rare groups & registry
def test_rare_group_uses_wider_profile_and_respects_opt_outs():
    req = requester()
    near = make_donor("n@test.bd", "01711111111", group="O-", lat=23.846, lon=90.256)
    at8km = make_donor("e@test.bd", "01711111112", group="O-", lat=23.90, lon=90.30)
    off = make_donor("off@test.bd", "01711111113", group="O-", lat=23.846, lon=90.257, alerts_enabled=False)
    rid = new_request(req, units=1, group="O-").json()["id"]
    run_due(SessionLocal, utcnow())
    with SessionLocal() as db:
        r = db.get(BloodRequest, rid)
        alerted = {a.donor_id for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid))}
        assert r.is_rare and r.current_radius_km >= 10
        assert db.scalar(select(Notification).where(Notification.kind == "REQUEST_RARE_WIDENING",
                                                    Notification.request_id == rid)) is not None
    assert uid_of("off@test.bd") not in alerted  # opt-out never bypassed
    assert {uid_of("n@test.bd"), uid_of("e@test.bd")} <= alerted
    assert near and at8km and off


def test_registry_reaches_further_respects_emergency_only_and_cooldown():
    req = requester()
    reg = make_donor("reg@test.bd", "01711111111", group="AB-", lat=24.15, lon=90.25)   # ~34 km away
    em = make_donor("em@test.bd", "01711111112", group="AB-", lat=24.15, lon=90.26)
    cool = make_donor("cool@test.bd", "01711111113", group="AB-", lat=24.15, lon=90.27)
    for c, emergency in ((reg, False), (em, True), (cool, False)):
        assert c.put("/api/donor/registry", json={"consent": True, "radius_km": 60,
                                                 "emergency_only": emergency}).status_code == 200
    cool.post("/api/donor/donations", json={"date": (bd_today() - timedelta(days=5)).isoformat()})
    rid = new_request(req, units=1, group="AB-", urgency="urgent").json()["id"]
    with SessionLocal() as db:
        pol.save(db, {"fatigue_min_gap_minutes": 0})  # by day "reg" is alerted twice; the gap rule is not under test
        db.execute(update(DonorProfile).values(allow_critical_at_night=True))
        db.commit()
    run_due(SessionLocal, utcnow())
    with SessionLocal() as db:
        alerted = {a.donor_id for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid))}
    # urgent (not critical): emergency-only member is skipped; cooldown member is skipped
    # (quiet hours may hold the regular member at night, so only assert the exclusions)
    assert uid_of("em@test.bd") not in alerted and uid_of("cool@test.bd") not in alerted
    limiter.reset()
    rid2 = new_request(req, units=1, group="AB-", urgency="critical", phone="01812345679").json()["id"]
    run_due(SessionLocal, utcnow())
    with SessionLocal() as db:
        alerted2 = {a.donor_id for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid2))}
    assert {uid_of("reg@test.bd"), uid_of("em@test.bd")} <= alerted2 and uid_of("cool@test.bd") not in alerted2
    # leaving is always possible; non-rare groups cannot join
    assert reg.delete("/api/donor/registry").json()["member"] is False
    plus = make_donor("plus@test.bd", "01711111114", group="A+")
    assert plus.put("/api/donor/registry", json={"consent": True}).json()["detail"]["code"] == "REGISTRY_GROUP_NOT_RARE"
    assert plus.put("/api/donor/registry", json={"consent": False}).status_code == 422


def test_registry_details_never_exposed_and_aggregates_masked():
    d = make_donor("reg@test.bd", "01711111111", group="O-")
    d.put("/api/donor/registry", json={"consent": True})
    other = requester()
    s = other.get("/api/registry/summary").json()
    og = next(g for g in s["groups"] if g["group"] == "O-")
    assert og["count"] is None and og["fewer_than"] == 5   # 1 member < minimum: masked
    assert "reg@test.bd" not in other.get("/api/registry/summary").text
    assert other.get("/api/admin/registry/members", params={"reason": "testing access"}).status_code == 403
    assert other.get("/api/admin/registry/stats").status_code == 403
    admin = make_admin()
    assert admin.get("/api/admin/registry/members").status_code == 422  # reason required
    m = admin.get("/api/admin/registry/members", params={"reason": "checking coverage"}).json()
    assert len(m) == 1 and "01711111111" not in str(m)  # phone masked even for admins
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "registry_members_viewed")) is not None


def test_dynamic_scarcity_widens_when_donors_fewer_than_units():
    req = requester()
    make_donor("d1@test.bd", "01711111111", group="A+")
    rid = new_request(req, units=3, group="A+").json()["id"]
    run_due(SessionLocal, utcnow())
    with SessionLocal() as db:
        r = db.get(BloodRequest, rid)
        assert r.is_rare and r.qdpa_reason in ("SCARCE_WIDENING", "WAVE_PARTIAL_POOL")
        assert r.current_radius_km == 40  # rare profile cap
    assert req.get(f"/api/requests/{rid}").json()["is_rare"] is True


# ================================================================== 5. recurring plans
def plan_body(**kw):
    today = (utcnow() + timedelta(hours=6)).date()
    return {"blood_group": "B+", "units": 1, "hospital_id": "enam", "interval_days": 21,
            "start_date": (today + timedelta(days=3)).isoformat(), "lead_days": 5, "patient_alias": "Rafi",
            "condition_label": "thalassemia", "contact_phone": "01812345678", **kw}


def test_plan_generates_cycles_idempotently_and_hides_patient_data():
    req = requester()
    r = req.post("/api/plans", json=plan_body())
    assert r.status_code == 200, r.text
    plan = r.json()
    assert len(plan["cycles"]) == 1 and plan["cycles"][0]["state"] == "created"
    for _ in range(3):
        run_scheduler(SessionLocal, utcnow())
    with SessionLocal() as db:
        assert len(db.scalars(select(PlanCycle).where(PlanCycle.plan_id == plan["id"])).all()) == 1
        rid = db.scalar(select(PlanCycle.request_id).where(PlanCycle.plan_id == plan["id"]))
        r = db.get(BloodRequest, rid)
        assert r.visibility == "restricted" and r.urgency == "normal" and r.pool_phase_until is not None
    # not public, not visible to outsiders, no diagnosis anywhere for donors
    assert rid not in [x["id"] for x in client().get("/api/requests").json()]
    outsider = make_donor("x@test.bd", "01711111119", group="B+")
    assert outsider.get(f"/api/requests/{rid}").status_code == 404
    preview = outsider.get(f"/api/pools/join/{plan['invite_code']}").json()
    assert "thalassemia" not in str(preview) and preview["patient"] == "Rafi"
    # 22 days later the next cycle comes inside the lead time: exactly one more
    later = utcnow() + timedelta(days=20)
    run_scheduler(SessionLocal, later)
    run_scheduler(SessionLocal, later)
    with SessionLocal() as db:
        assert len(db.scalars(select(PlanCycle).where(PlanCycle.plan_id == plan["id"])).all()) == 2


def test_missed_cycles_recorded_not_skipped_silently():
    req = requester()
    plan = req.post("/api/plans", json=plan_body(interval_days=7, lead_days=2)).json()
    run_scheduler(SessionLocal, utcnow() + timedelta(days=30))
    with SessionLocal() as db:
        states = [c.state for c in db.scalars(select(PlanCycle).where(PlanCycle.plan_id == plan["id"])
                                              .order_by(PlanCycle.cycle_no))]
        assert "missed" in states and states[-1] == "created"
        assert db.scalar(select(Notification).where(Notification.kind == "PLAN_CYCLE_MISSED")) is not None


def test_pool_donors_first_cooldown_skipped_then_qdpa_for_remaining_only():
    req = requester()
    plan = req.post("/api/plans", json=plan_body(units=2)).json()
    p1 = make_donor("p1@test.bd", "01711111111", group="B+", lat=24.5, lon=90.5)   # far away, in the pool
    p2 = make_donor("p2@test.bd", "01711111112", group="B+", lat=24.5, lon=90.5)
    p3 = make_donor("p3@test.bd", "01711111113", group="B+", lat=24.5, lon=90.5)
    near = make_donor("near@test.bd", "01711111114", group="B+")                    # not in the pool
    for c in (p1, p2, p3):
        assert c.post(f"/api/pools/join/{plan['invite_code']}").status_code == 200
    p3.post("/api/donor/donations", json={"date": (bd_today() - timedelta(days=10)).isoformat()})
    with SessionLocal() as db:
        rid = db.scalar(select(PlanCycle.request_id).where(PlanCycle.plan_id == plan["id"]))
        r = db.get(BloodRequest, rid)
        noon = dhaka_noon_within(r.created_at, r.pool_phase_until)  # normal urgency: no alerts in quiet hours
        r.next_check_at = noon
        db.commit()
    run_due(SessionLocal, noon)
    with SessionLocal() as db:
        alerted = {a.donor_id for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid))}
    assert alerted == {uid_of("p1@test.bd"), uid_of("p2@test.bd")}  # pool first, p3 in cooldown skipped
    # p1 commits 1 of 2 bags; after the pool phase QDPA asks nearby donors for the 1 remaining bag
    r = p1.post(f"/api/requests/{rid}/contributions", json={"units": 1})
    assert r.status_code == 200
    assert req.post(f"/api/contributions/{r.json()['contribution_id']}/status", json={"to": "confirmed"}).status_code == 200
    with SessionLocal() as db:
        r = db.get(BloodRequest, rid)
        after = dhaka_noon_within(r.pool_phase_until + timedelta(minutes=1), r.deadline)
        r.next_check_at = after
        db.commit()
    run_due(SessionLocal, after)
    near_id = uid_of("near@test.bd")
    with SessionLocal() as db:
        r = db.get(BloodRequest, rid)
        new = {a.donor_id for a in db.scalars(select(DonorAlert).where(DonorAlert.request_id == rid))} - alerted
        assert near_id in new
        assert r.required_units - r.confirmed_units - r.pending_units == 1  # waves sized for the remaining bag
    # pool health warning: 3 members (1 paused soon) vs min ceil(90/21)*2 = 10
    h = req.get(f"/api/plans/{plan['id']}").json()["health"]
    assert h["min_pool"] == 10 and h["too_small"] is True
    # consent: leaving works, and the requester sees only first names
    assert p2.post(f"/api/me/pools/{plan['id']}", json={"action": "leave"}).json()["status"] == "left"
    members = req.get(f"/api/plans/{plan['id']}").json()["members"]
    assert all(" " not in m["name"] for m in members) and "01711111111" not in str(members)
    assert near


def test_plan_limits_and_admin_moderation():
    req = requester()
    assert req.post("/api/plans", json=plan_body(interval_days=3)).status_code == 422
    plans = [req.post("/api/plans", json=plan_body(contact_phone=f"0181234567{i}")).json() for i in range(3)]
    r = req.post("/api/plans", json=plan_body(contact_phone="01812345600"))
    assert r.json()["detail"]["code"] == "PLAN_LIMIT_REACHED"
    admin = make_admin()
    lst = admin.get("/api/admin/plans").json()
    assert "MANY_PLANS_SAME_REQUESTER" in lst["items"][0]["flags"]
    assert admin.post(f"/api/admin/plans/{plans[0]['id']}", json={"action": "suspend", "note": "checking"}).json()[
        "status"] == "suspended"
    assert req.patch(f"/api/plans/{plans[0]['id']}", json={"status": "active"}).status_code == 409
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "plan_suspend")) is not None


def test_scheduler_endpoint_disabled_without_secret():
    assert client().post("/api/internal/scheduler").status_code == 404


def test_regular_donor_badge_for_plan_donations():
    req = requester()
    plan = req.post("/api/plans", json=plan_body()).json()
    d = make_donor("p1@test.bd", "01711111111", group="B+")
    d.post(f"/api/pools/join/{plan['invite_code']}")
    with SessionLocal() as db:
        rid = db.scalar(select(PlanCycle.request_id).where(PlanCycle.plan_id == plan["id"]))
    donate(req, d, rid)
    p1 = uid_of("p1@test.bd")
    with SessionLocal() as db:
        assert db.scalar(select(DonationRecord.plan_id).where(DonationRecord.donor_id == p1)) == plan["id"]
    assert "r:regular_donor" not in awards("p1@test.bd")  # needs 3 plan donations by default
    admin = make_admin()
    assert admin.patch("/api/admin/badges/regular_donor", json={"threshold": 1}).status_code == 200
    with SessionLocal() as db:  # thresholds are re-checked on the next recompute
        lock_user(db, p1)
        recompute_badges(db, p1, utcnow())
        db.commit()
    assert "r:regular_donor" in awards("p1@test.bd")
