"""Pure-logic tests for cooldowns, badges, pools, hospital matching and the
QDPA scarcity rule (no database)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from roktoloop_core.badges import BadgeDef, VerifiedDonation, diff, entitlements, hospital_look, monogram, next_milestone
from roktoloop_core.cooldown import DEFAULT_RULES, Donation, dhaka_date, product_status, wait_days
from roktoloop_core.hospitals import classify, is_duplicate, skeleton
from roktoloop_core.policy_types import Candidate, RequestSnapshot, Urgency
from roktoloop_core.ordering import rank_candidates
from roktoloop_core.pool import PoolDonor, cycle_due_dates, forecast, min_pool_size, recommended_pool_size, rotation
from roktoloop_core.qdpa import Action, QDPAConfig, decide

D = date(2026, 3, 1)


# ------------------------------------------------------------------ cooldowns
def test_whole_blood_90_days_and_platelets_14_days_by_default():
    wb = product_status([Donation("whole_blood", D)], "whole_blood", DEFAULT_RULES, D + timedelta(days=10))
    assert not wb.eligible and wb.next_eligible == D + timedelta(days=90) and wb.days_left == 80
    pl = product_status([Donation("platelets", D)], "platelets", DEFAULT_RULES, D + timedelta(days=10))
    assert not pl.eligible and pl.next_eligible == D + timedelta(days=14)
    assert product_status([Donation("platelets", D)], "platelets", DEFAULT_RULES, D + timedelta(days=14)).eligible


def test_cross_type_matrix_and_configured_values_respected():
    # platelets given yesterday: platelets blocked 14 days, whole blood 28 (cross rule)
    dons = [Donation("platelets", D)]
    assert product_status(dons, "whole_blood", DEFAULT_RULES, D + timedelta(days=20)).days_left == 8
    custom = {**DEFAULT_RULES, ("whole_blood", "whole_blood"): 120}
    assert product_status([Donation("whole_blood", D)], "whole_blood", custom, D).next_eligible == D + timedelta(120)


def test_eligible_for_platelets_but_not_whole_blood():
    dons = [Donation("platelets", D)]
    today = D + timedelta(days=15)
    assert product_status(dons, "platelets", DEFAULT_RULES, today).eligible
    assert not product_status(dons, "whole_blood", DEFAULT_RULES, today).eligible


def test_unknown_rule_falls_back_to_strictest():
    assert wait_days({("whole_blood", "whole_blood"): 90}, "plasma", "whole_blood") == 90


def test_dhaka_date_boundary():
    # 20:00 UTC on 1 March is 02:00 on 2 March in Dhaka: the donation date is 2 March.
    assert dhaka_date(datetime(2026, 3, 1, 20, 0)) == date(2026, 3, 2)
    assert dhaka_date(datetime(2026, 3, 1, 17, 59)) == date(2026, 3, 1)


# ------------------------------------------------------------------ badges
DEFS = [BadgeDef(f"donations_{n}", "milestone", n) for n in (1, 3, 5)] + [BadgeDef("regular_donor", "regular", 3)]


def test_hospital_badges_count_per_hospital_and_milestones():
    dons = [VerifiedDonation("h1"), VerifiedDonation("h1"), VerifiedDonation("h2")]
    e = entitlements(dons, DEFS)
    assert e["h:h1"] == 2 and e["h:h2"] == 1
    assert "m:donations_1" in e and "m:donations_3" in e and "m:donations_5" not in e
    assert "r:regular_donor" not in e
    assert "r:regular_donor" in entitlements([VerifiedDonation("h", True)] * 3, DEFS)


def test_badge_diff_is_idempotent_and_handles_revocation():
    wanted = entitlements([VerifiedDonation("h1")], DEFS)
    new, changed, revoked = diff({}, wanted)
    assert set(new) == {"h:h1", "m:donations_1"}
    assert diff(wanted, wanted) == ({}, {}, [])                       # running twice changes nothing
    _, changed, revoked = diff({"h:h1": 2, "m:donations_1": 1}, wanted)
    assert changed == {"h:h1": (2, 1)} and revoked == []
    _, _, revoked = diff(wanted, {})
    assert set(revoked) == {"h:h1", "m:donations_1"}


def test_next_milestone():
    nxt, missing = next_milestone(1, DEFS)
    assert nxt.code == "donations_3" and missing == 2


def test_hospital_badge_look_is_deterministic_and_distinct():
    a1, a2 = hospital_look("id-a", "Delta Hospital Ltd"), hospital_look("id-a", "Delta Hospital Ltd")
    assert a1 == a2 and a1.monogram == "D"
    looks = {(hospital_look(f"id-{i}", "X").hue, hospital_look(f"id-{i}", "X").pattern) for i in range(50)}
    assert len(looks) > 40
    assert monogram("Enam Medical College Hospital") == "E"
    assert monogram("Bangabandhu Sheikh Mujib Medical University") == "BSM"


# ------------------------------------------------------------------ recurring pools
def test_pool_size_warning_math():
    # 1 bag every 21 days, whole blood cooldown 90: ceil(90/21) = 5 donors minimum
    assert min_pool_size(1, 21, 90) == 5
    assert recommended_pool_size(1, 21, 90) == 8
    assert min_pool_size(2, 30, 90) == 6
    assert min_pool_size(1, 30, 14) == 1      # platelets: one donor could cover monthly cycles


def test_forecast_shows_shortfall_for_small_pool():
    dues = cycle_due_dates(D, 21, None, D + timedelta(days=21 * 5))
    small = [PoolDonor(f"d{i}", None, None) for i in range(3)]
    fc = forecast(small, dues, 1, 90)
    assert [f.short for f in fc][:3] == [False, False, False] and any(f.short for f in fc[3:])
    enough = [PoolDonor(f"d{i}", None, None) for i in range(5)]
    assert not any(f.short for f in forecast(enough, dues, 1, 90))


def test_rotation_skips_cooldown_and_prefers_rested():
    due = D
    donors = [PoolDonor("recent", None, D - timedelta(days=95)), PoolDonor("never", None, None),
              PoolDonor("blocked", D + timedelta(days=10), D - timedelta(days=80))]
    order = [d.donor_id for d, _ in rotation(donors, due)]
    assert order == ["never", "recent"]


def test_cycle_dates_respect_end():
    assert [n for n, _ in cycle_due_dates(D, 30, D + timedelta(days=65), D + timedelta(days=400))] == [1, 2, 3]


# ------------------------------------------------------------------ hospital directory
def test_bangla_and_english_spellings_share_a_skeleton():
    assert skeleton("ঢাকা মেডিকেল") == skeleton("Dhaka Medical") == "dk mdkl"
    assert skeleton("এনাম মেডিকেল") == skeleton("enam medical")


def test_duplicate_detection_name_and_distance():
    assert is_duplicate("Popular Diagnostic Centre", 23.75, 90.37, "Popular Diagnostic Center", 23.7505, 90.3702)[0]
    assert not is_duplicate("Popular Diagnostic Centre", 23.75, 90.37, "Popular Diagnostic Centre", 23.80, 90.40)[0]
    assert not is_duplicate("Ibn Sina Hospital", 23.75, 90.37, "Square Hospital", 23.7501, 90.3701)[0]


def test_facility_classification_never_guesses_government():
    assert classify({"name": "Enam Medical College Hospital", "amenity": "hospital"}) == "medical_college"
    assert classify({"name": "Dhaka Medical College Hospital", "operator:type": "government"}) == "govt_medical_college"
    assert classify({"name": "Savar Upazila Health Complex"}) == "upazila_health_complex"
    assert classify({"name": "X", "healthcare": "blood_donation"}) == "blood_bank"
    assert classify({"name": "Y", "amenity": "clinic"}) == "clinic"


# ------------------------------------------------------------------ QDPA scarcity / registry
NOW = datetime(2026, 3, 1, 6, 0)


def _cand(i, km, **kw):
    return Candidate(donor_id=f"d{i}", blood_group="O-", distance_km=km, eta_minutes=km * 4, **kw)


def test_scarce_request_jumps_to_cap_instead_of_stepping():
    snap = RequestSnapshot("r", 3, Urgency.URGENT, NOW + timedelta(hours=12), NOW)
    ranked = rank_candidates([_cand(1, 2), _cand(2, 14)], requested_group="O-", now=NOW)
    normal = decide(snap, ranked, NOW, QDPAConfig())
    scarce = decide(snap, ranked, NOW, QDPAConfig(), scarce=True)
    assert normal.action is Action.SEND_WAVE and scarce.action is Action.SEND_WAVE
    assert scarce.radius_km == 15.0 and scarce.reason == "SCARCE_WIDENING"
    assert {r.candidate.donor_id for r in scarce.donors} == {"d1", "d2"}


def test_registry_donor_beyond_cap_is_reachable_and_ranked_first_if_verified():
    snap = RequestSnapshot("r", 1, Urgency.URGENT, NOW + timedelta(hours=12), NOW)
    far = _cand(9, 35, registry=True, group_verified=True, always_in_ring=True)
    unverified = _cand(8, 3, registry=True, group_verified=False)
    ranked = rank_candidates([far, unverified, _cand(1, 3)], requested_group="O-", now=NOW)
    order = [r.candidate.donor_id for r in ranked]
    # same distance: an unverified rare-group claim ranks below a normal donor
    assert order.index("d1") < order.index("d8")
    assert "RARE_REGISTRY" in next(r for r in ranked if r.candidate.donor_id == "d9").reasons
    assert "RARE_GROUP_UNVERIFIED" in next(r for r in ranked if r.candidate.donor_id == "d8").reasons
    d = decide(snap, ranked, NOW, QDPAConfig())
    assert "d9" in {r.candidate.donor_id for r in d.donors}
