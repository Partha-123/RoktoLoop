"""Multi-donor fulfilment — the 18 scenarios from the feature request.

Scenarios needing the web UI (13–15, 18) are tested at the read-model / string
level here; browser tests come with the React app.
"""
import json
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from roktoloop_core.contributions import (
    ContributionError, ContributionPolicy, ContributionStatus as CS, FulfillmentStatus, Role, compute_progress,
    fulfillment_status,
)
from roktoloop_core.messages import progress_line, render_notification, requester_summary
from roktoloop_core.policy_types import RequestSnapshot, RequestStatus, Urgency
from roktoloop_core.qdpa import Action, decide, wave_size, QDPAConfig
from roktoloop_core.store import Store
from test_core import _pool  # reuse ranked donor pool fixture

NOW = datetime(2026, 11, 25, 15, 0)
I18N = Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n"


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "rl.db"))
    s.add_donor("req", "Rahim Uddin", "01700000000", "B+")
    for i, g in enumerate(["A+", "A+", "O+", "A-", "O-", "A+", "A+", "B+"]):
        s.add_donor(f"d{i}", f"Donor{i} Khan", f"0171100000{i}", g)
    s.add_request(id="r6", requester_id="req", hospital_id="enam", group="A+", units=6,
                  deadline=NOW + timedelta(hours=12), now=NOW)
    return s


def confirm(store, cid, t=NOW):
    return store.transition(contribution_id=cid, actor_id="req", role=Role.REQUESTER, to=CS.CONFIRMED, now=t)


# 1 + 2 + 3 ---------------------------------------------------------------
def test_multiple_donors_and_remaining(store):
    a = store.submit(request_id="r6", donor_id="d0", units=2, now=NOW)
    b = store.submit(request_id="r6", donor_id="d1", units=1, now=NOW)
    confirm(store, a["contribution_id"]); confirm(store, b["contribution_id"])
    p = store.progress("r6")
    assert (p.required, p.confirmed, p.remaining, p.active_donors) == (6, 3, 3, 2)
    assert p.status is FulfillmentStatus.PARTIAL


# 4 -------------------------------------------------------------------------
def test_pending_not_counted_as_confirmed(store):
    store.submit(request_id="r6", donor_id="d0", units=2, now=NOW)
    p = store.progress("r6")
    assert p.confirmed == 0 and p.pending == 2 and p.remaining == 6 and p.open_capacity == 4
    assert p.status is FulfillmentStatus.LOOKING


# 5 -------------------------------------------------------------------------
def test_cancel_one_contribution_only_affects_that_one(store):
    ids = {}
    for d, u in [("d0", 2), ("d1", 1), ("d2", 2), ("d3", 1)]:
        ids[d] = store.submit(request_id="r6", donor_id=d, units=u, now=NOW)["contribution_id"]
    for d in ("d0", "d1", "d3"):
        confirm(store, ids[d])
    store.transition(contribution_id=ids["d2"], actor_id="d2", role=Role.DONOR, to=CS.CANCELLED, now=NOW)
    p = store.progress("r6")
    assert (p.confirmed, p.pending, p.remaining, p.open_capacity) == (4, 0, 2, 2)
    statuses = {c["donor"]: c["status"] for c in store.requester_view("r6", "req")["contributions"]}
    assert statuses == {"Donor0": "confirmed", "Donor1": "confirmed", "Donor2": "cancelled", "Donor3": "confirmed"}


# 6 + 7 + 12 ----------------------------------------------------------------
def test_fulfilment_blocks_more_and_withdraws_alerts(store):
    store.record_alert("r6", "d6", NOW)            # an unanswered alert from QDPA
    store.record_alert("r6", "d7", NOW, "viewed")
    for d, u in [("d0", 2), ("d1", 2), ("d2", 2)]:
        cid = store.submit(request_id="r6", donor_id=d, units=u, now=NOW)["contribution_id"]
        out = confirm(store, cid)
    assert out["progress"]["status"] == "fulfilled"
    assert store.admin_view("r6")["request_status"] == RequestStatus.MATCHED.value
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="r6", donor_id="d5", units=1, now=NOW)
    assert e.value.code in {"CONTRIB_REQUEST_FULFILLED", "CONTRIB_REQUEST_FULLY_COMMITTED"}
    assert set(store.alert_states("r6").values()) == {"withdrawn"}
    fulfilled = [n for n in store.outbox("r6") if n["kind"] == "REQUEST_FULFILLED"]
    assert {n["to"] for n in fulfilled} == {"req", "d0", "d1", "d2"}   # once each, no spam


# 6 (pending never fulfils) ---------------------------------------------------
def test_all_pending_is_not_fulfilled(store):
    for d in ("d0", "d1", "d2"):
        store.submit(request_id="r6", donor_id=d, units=2, now=NOW)
    p = store.progress("r6")
    assert p.open_capacity == 0 and p.status is FulfillmentStatus.LOOKING
    assert not [n for n in store.outbox("r6") if n["kind"] == "REQUEST_FULFILLED"]


# 8 -------------------------------------------------------------------------
def test_cannot_exceed_remaining_but_can_adjust(store):
    for d, u in [("d0", 2), ("d1", 2), ("d2", 1)]:
        confirm(store, store.submit(request_id="r6", donor_id=d, units=u, now=NOW)["contribution_id"])
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="r6", donor_id="d3", units=2, now=NOW)
    assert e.value.code == "CONTRIB_EXCEEDS_REMAINING" and e.value.data["available"] == 1
    r = store.submit(request_id="r6", donor_id="d3", units=2, now=NOW, allow_adjust=True)
    assert r["units"] == 1 and r["adjusted"]


def test_unit_validation_and_donor_cap(store):
    for bad, code in [(0, "CONTRIB_UNITS_TOO_LOW"), (-1, "CONTRIB_UNITS_TOO_LOW"), (1.5, "CONTRIB_UNITS_NOT_INTEGER"),
                      ("2", "CONTRIB_UNITS_NOT_INTEGER"), (True, "CONTRIB_UNITS_NOT_INTEGER"),
                      (3, "CONTRIB_UNITS_ABOVE_DONOR_MAX")]:
        with pytest.raises(ContributionError) as e:
            store.submit(request_id="r6", donor_id="d0", units=bad, now=NOW)
        assert e.value.code == code


# 9 -------------------------------------------------------------------------
def test_duplicate_active_contribution_blocked_but_recommit_after_cancel(store):
    cid = store.submit(request_id="r6", donor_id="d0", units=1, now=NOW)["contribution_id"]
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="r6", donor_id="d0", units=1, now=NOW)
    assert e.value.code == "CONTRIB_DUPLICATE"
    store.transition(contribution_id=cid, actor_id="d0", role=Role.DONOR, to=CS.CANCELLED, now=NOW)
    store.submit(request_id="r6", donor_id="d0", units=2, now=NOW)  # allowed again


def test_database_backstops(store):
    c = store.connect()
    import sqlite3
    c.execute("INSERT INTO contributions (id, request_id, donor_id, units, status, created_at, updated_at) "
              "VALUES ('x1','r6','d0',1,'pending','t','t')")
    with pytest.raises(sqlite3.IntegrityError):   # one active contribution per donor per request
        c.execute("INSERT INTO contributions (id, request_id, donor_id, units, status, created_at, updated_at) "
                  "VALUES ('x2','r6','d0',1,'confirmed','t','t')")
    with pytest.raises(sqlite3.IntegrityError):   # positive units only
        c.execute("INSERT INTO contributions (id, request_id, donor_id, units, status, created_at, updated_at) "
                  "VALUES ('x3','r6','d1',0,'pending','t','t')")
    with pytest.raises(sqlite3.IntegrityError):   # totals can never exceed the requirement
        c.execute("UPDATE blood_requests SET confirmed_units=5, pending_units=2 WHERE id='r6'")
    c.close()


# 10 ------------------------------------------------------------------------
def test_simultaneous_submissions_cannot_over_commit(tmp_path):
    s = Store(str(tmp_path / "race.db"))
    s.add_donor("req", "Req", "01700000000", "B+")
    for i in range(30):
        s.add_donor(f"d{i}", f"D{i}", f"017{i:08d}", "O-")
    s.add_request(id="r", requester_id="req", hospital_id="h", group="A+", units=6,
                  deadline=NOW + timedelta(hours=6), now=NOW)
    barrier = threading.Barrier(30)
    results, errors = [], []

    def go(i):
        barrier.wait()
        try:
            results.append(s.submit(request_id="r", donor_id=f"d{i}", units=1 + i % 2, now=NOW))
        except ContributionError as e:
            errors.append(e.code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(30)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    committed = sum(r["units"] for r in results)
    assert committed == 6                              # exactly full, never over
    assert s.progress("r").pending == 6
    assert set(errors) <= {"CONTRIB_REQUEST_FULLY_COMMITTED", "CONTRIB_EXCEEDS_REMAINING"}
    assert len(results) + len(errors) == 30
    assert s.admin_view("r")["counter_drift"] is False


def test_simultaneous_same_donor_double_click(tmp_path):
    s = Store(str(tmp_path / "dbl.db"))
    s.add_donor("req", "Req", "01700000000", "B+")
    s.add_donor("d", "D", "01711111111", "A+")
    s.add_request(id="r", requester_id="req", hospital_id="h", group="A+", units=4,
                  deadline=NOW + timedelta(hours=6), now=NOW)
    barrier, out = threading.Barrier(5), []

    def go():
        barrier.wait()
        try:
            out.append(s.submit(request_id="r", donor_id="d", units=1, now=NOW)["units"])
        except ContributionError as e:
            out.append(e.code)

    ts = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out.count(1) == 1 and out.count("CONTRIB_DUPLICATE") == 4


# 11 ------------------------------------------------------------------------
def test_qdpa_uses_remaining_units():
    base = dict(request_id="r", units_needed=6, urgency=Urgency.URGENT,
                deadline=NOW + timedelta(hours=10), created_at=NOW)
    full = wave_size(RequestSnapshot(**base), QDPAConfig(), 0.2)
    one_left = wave_size(RequestSnapshot(**base, confirmed_units=5), QDPAConfig(), 0.2)
    held = wave_size(RequestSnapshot(**base, confirmed_units=3, pending_units=2), QDPAConfig(), 0.2)
    assert full == 25 and one_left == 8 and held == 8      # ceil(1*1.5/0.2)=8 ; 6 left -> capped 25
    assert decide(RequestSnapshot(**base, confirmed_units=6), _pool(), NOW).action is Action.STOP


# 12 (pending hold expiry reopens alerting) ------------------------------------
def test_expired_hold_frees_units_and_reopens(store):
    for d in ("d0", "d1", "d2"):
        store.submit(request_id="r6", donor_id=d, units=2, now=NOW)
    assert store.progress("r6").open_capacity == 0
    later = NOW + ContributionPolicy().pending_hold + timedelta(minutes=1)
    r = store.submit(request_id="r6", donor_id="d3", units=1, now=later)   # holds expired inside the lock
    assert r["units"] == 1
    assert any(n["kind"] == "CONTRIBUTION_EXPIRED" for n in store.outbox("r6"))


def test_cancel_after_fulfilled_reopens_and_notifies(store):
    ids = [store.submit(request_id="r6", donor_id=d, units=2, now=NOW)["contribution_id"] for d in ("d0", "d1", "d2")]
    for i in ids:
        confirm(store, i)
    store.transition(contribution_id=ids[0], actor_id="d0", role=Role.DONOR, to=CS.CANCELLED, now=NOW)
    v = store.admin_view("r6")
    assert v["progress"]["status"] == "partially_fulfilled" or v["progress"]["status"] == "almost_fulfilled"
    assert v["request_status"] == RequestStatus.PARTIALLY_MATCHED.value
    assert any(n["kind"] == "REQUEST_NEEDS_DONORS" for n in store.outbox("r6"))


# 13 / 14 / 15 ----------------------------------------------------------------
def test_requester_donor_admin_views_agree(store):
    a = store.submit(request_id="r6", donor_id="d0", units=2, now=NOW)["contribution_id"]
    store.submit(request_id="r6", donor_id="d1", units=1, now=NOW)
    b = store.submit(request_id="r6", donor_id="d2", units=1, now=NOW)["contribution_id"]
    confirm(store, a)
    store.transition(contribution_id=b, actor_id="d2", role=Role.DONOR, to=CS.CANCELLED, now=NOW)

    rv = store.requester_view("r6", "req")
    assert rv["progress"] == {"required": 6, "confirmed": 2, "pending": 1, "completed": 0, "remaining": 4,
                              "open_capacity": 3, "active_donors": 2, "status": "partially_fulfilled"}
    phones = {c["donor"]: c["phone"] for c in rv["contributions"]}
    assert phones["Donor0"] and phones["Donor1"] and phones["Donor2"] is None   # cancelled donor's phone hidden

    mine = store.donor_contributions("d0")
    assert mine[0]["my_units"] == 2 and mine[0]["status"] == "confirmed"
    assert mine[0]["progress"]["confirmed"] == 2 and "cancelled" in mine[0]["actions"]

    av = store.admin_view("r6")
    assert av["progress"] == rv["progress"] and av["donors"] == 3 and av["cancelled_units"] == 1
    assert all(c["phone"].startswith("•") for c in av["contributions"])
    assert [h["action"] for h in av["history"]][:3] == ["submit", "submit", "submit"]

    pub = store.public_view("r6")
    assert pub == {"required": 6, "confirmed": 2, "pending": 1, "remaining": 4, "can_commit": 3,
                   "status": "partially_fulfilled"}


# 16 ------------------------------------------------------------------------
def test_authorization_rules(store):
    cid = store.submit(request_id="r6", donor_id="d0", units=1, now=NOW)["contribution_id"]
    cases = [
        dict(actor_id="d1", role=Role.DONOR, to=CS.CANCELLED),          # someone else's contribution
        dict(actor_id="d0", role=Role.DONOR, to=CS.CONFIRMED),          # donor can't self-confirm
        dict(actor_id="stranger", role=Role.REQUESTER, to=CS.CONFIRMED),  # not this request's owner
        dict(actor_id="staff", role=Role.HOSPITAL, to=CS.CONFIRMED, actor_hospital_id="other"),
    ]
    for kw in cases:
        with pytest.raises(ContributionError) as e:
            store.transition(contribution_id=cid, now=NOW, **kw)
        assert e.value.code == "CONTRIB_FORBIDDEN"
    with pytest.raises(ContributionError):
        store.change_units(contribution_id=cid, donor_id="d1", units=2, now=NOW)
    store.transition(contribution_id=cid, actor_id="staff", role=Role.HOSPITAL, to=CS.CONFIRMED, now=NOW,
                     actor_hospital_id="enam")   # correct hospital staff may confirm
    with pytest.raises(ContributionError) as e:
        store.change_units(contribution_id=cid, donor_id="d0", units=2, now=NOW)
    assert e.value.code == "CONTRIB_CONFIRMED_CANNOT_INCREASE"
    with pytest.raises(ContributionError) as e:
        store.requester_view("r6", "d0")
    assert e.value.code == "CONTRIB_FORBIDDEN"


def test_compatibility_eligibility_and_own_request(store):
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="r6", donor_id="d7", units=1, now=NOW)        # B+ to A+
    assert e.value.code == "CONTRIB_INCOMPATIBLE_GROUP"
    store.add_donor("recent", "Recent", "01799999999", "A+", last_donation=NOW - timedelta(days=30))
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="r6", donor_id="recent", units=1, now=NOW)
    assert e.value.code == "CONTRIB_DONOR_NOT_ELIGIBLE"
    store.add_request(id="mine", requester_id="d0", hospital_id="h", group="A+", units=1,
                      deadline=NOW + timedelta(hours=3), now=NOW)
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="mine", donor_id="d0", units=1, now=NOW)
    assert e.value.code == "CONTRIB_OWN_REQUEST"


def test_invalid_transitions(store):
    cid = store.submit(request_id="r6", donor_id="d0", units=1, now=NOW)["contribution_id"]
    store.transition(contribution_id=cid, actor_id="d0", role=Role.DONOR, to=CS.CANCELLED, now=NOW)
    with pytest.raises(ContributionError) as e:
        confirm(store, cid)
    assert e.value.code == "CONTRIB_INVALID_TRANSITION"


# 17 ------------------------------------------------------------------------
def test_cancel_request_preserves_history(store):
    a = store.submit(request_id="r6", donor_id="d0", units=2, now=NOW)["contribution_id"]
    store.submit(request_id="r6", donor_id="d1", units=1, now=NOW)
    confirm(store, a)
    store.record_alert("r6", "d6", NOW)
    store.close_request(request_id="r6", actor_id="req", role=Role.REQUESTER, now=NOW, cancel=True)
    v = store.admin_view("r6")
    assert v["request_status"] == "cancelled"
    assert {c["status"] for c in v["contributions"]} == {"cancelled"}
    assert len(v["contributions"]) == 2 and not v["counter_drift"]
    assert store.alert_states("r6") == {"d6": "withdrawn"}
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="r6", donor_id="d2", units=1, now=NOW)
    assert e.value.code == "REQUEST_CANCELLED"


def test_expire_request_keeps_confirmed_and_blocks_new(store):
    a = store.submit(request_id="r6", donor_id="d0", units=2, now=NOW)["contribution_id"]
    store.submit(request_id="r6", donor_id="d1", units=1, now=NOW)
    confirm(store, a)
    end = NOW + timedelta(hours=13)
    store.close_request(request_id="r6", actor_id="system", role=Role.SYSTEM, now=end, cancel=False)
    st = {c["donor_id"]: c["status"] for c in store.admin_view("r6")["contributions"]}
    assert st == {"d0": "confirmed", "d1": "expired"}
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="r6", donor_id="d2", units=1, now=end)
    assert e.value.code == "REQUEST_CLOSED"
    with pytest.raises(ContributionError):
        store.close_request(request_id="r6", actor_id="d5", role=Role.DONOR, now=end, cancel=True)


def test_completion_updates_donor_eligibility(store):
    cid = store.submit(request_id="r6", donor_id="d0", units=1, now=NOW)["contribution_id"]
    confirm(store, cid)
    store.transition(contribution_id=cid, actor_id="staff", role=Role.HOSPITAL, to=CS.COMPLETED,
                     now=NOW, actor_hospital_id="enam")
    store.add_request(id="next", requester_id="req", hospital_id="h", group="A+", units=1,
                      deadline=NOW + timedelta(days=1, hours=1), now=NOW + timedelta(days=1))
    with pytest.raises(ContributionError) as e:
        store.submit(request_id="next", donor_id="d0", units=1, now=NOW + timedelta(days=1))
    assert e.value.code == "CONTRIB_DONOR_NOT_ELIGIBLE"


def test_recalculate_fixes_drift(store):
    store.submit(request_id="r6", donor_id="d0", units=2, now=NOW)
    c = store.connect()
    c.execute("UPDATE blood_requests SET pending_units=0 WHERE id='r6'")   # simulate a bug
    c.close()
    assert store.admin_view("r6")["counter_drift"]
    out = store.recalculate(request_id="r6", actor_id="admin1", now=NOW)
    assert out["drift"] and not store.admin_view("r6")["counter_drift"]
    assert store.admin_view("r6")["history"][-1]["action"] == "recalculate"


# progress levels -------------------------------------------------------------
@pytest.mark.parametrize("confirmed,expected", [(0, "looking_for_donors"), (2, "partially_fulfilled"),
                                                (5, "almost_fulfilled"), (6, "fulfilled")])
def test_fulfilment_levels(confirmed, expected):
    assert fulfillment_status(6, confirmed).value == expected


# 18 ------------------------------------------------------------------------
def test_bilingual_text():
    p = compute_progress(6, [("confirmed", 2), ("confirmed", 1), ("confirmed", 1), ("pending", 1)])
    assert progress_line(p, "en") == "4 out of 6 bags fulfilled — 2 bags still needed"
    assert progress_line(p, "bn") == "৬ ব্যাগের মধ্যে ৪ ব্যাগ নিশ্চিত — আরও ২ ব্যাগ প্রয়োজন"
    assert requester_summary(p, "en")[1:] == ["4 bags confirmed", "1 bag pending (not yet confirmed)", "2 bags still needed"]
    assert "অপেক্ষমাণ" in requester_summary(p, "bn")[2]
    assert render_notification("CONTRIBUTION_CONFIRMED", "bn", units=2) == "আপনার ২ ব্যাগ নিশ্চিত হয়েছে। ধন্যবাদ!"
    assert render_notification("REQUEST_NEEDS_DONORS", "en", remaining=1) == "A commitment was cancelled — 1 bag still needed."


def _keys(d, prefix=""):
    out = set()
    for k, v in d.items():
        out |= _keys(v, prefix + k + ".") if isinstance(v, dict) else {prefix + k}
    return out


def _flat(d):
    for v in d.values():
        yield from (_flat(v) if isinstance(v, dict) else [v])


def test_ui_dictionaries_complete_and_placeholders_match():
    en = json.loads((I18N / "en" / "contribution.json").read_text())
    bn = json.loads((I18N / "bn" / "contribution.json").read_text())
    assert _keys(en) == _keys(bn)

    def ph(d, k):
        v = d
        for part in k.split("."):
            v = v[part]
        return set(re.findall(r"{{(\w+)}}", v))
    for k in _keys(en):
        assert ph(en, k) == ph(bn, k), k
    # every error code the service can raise has UI text
    src = (Path(__file__).resolve().parents[1] / "roktoloop_core").glob("*.py")
    codes = {m for f in src for m in re.findall(r'ContributionError\("([A-Z_]+)"', f.read_text())}
    codes -= {"REQUEST_NOT_FOUND", "DONOR_NOT_FOUND", "CONTRIB_NOT_FOUND"}  # generic 404 text
    assert codes <= set(en["errors"]), codes - set(en["errors"])
