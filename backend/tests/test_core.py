from datetime import date, datetime, timedelta

import pytest

from roktoloop_core.ai.dedup import RequestRecord, Risk, assess, find_duplicates, hash_phone, should_expire
from roktoloop_core.ai.extraction import Hospital, RuleExtractor, detect_language, validate_fields
from roktoloop_core.blood import check_eligibility, compatible_donor_groups, normalize_group
from roktoloop_core.fatigue import DonorAlertHistory, DonorAlertPrefs, can_alert
from roktoloop_core.geo import TravelModel, distance_band, haversine_km, snap_to_grid
from roktoloop_core.ordering import rank_candidates
from roktoloop_core.policy_types import Candidate, RequestSnapshot, RequestStatus, Urgency
from roktoloop_core.qdpa import Action, QDPAConfig, decide, estimate_confirm_rate, status_after, wave_size

NOW = datetime(2026, 11, 25, 22, 40)  # Wed 10:40 pm
HOSPITALS = [
    Hospital("enam", "Enam Medical College Hospital", "এনাম মেডিকেল কলেজ হাসপাতাল", "Savar", 23.8457, 90.2560,
             aliases=("Enam Medical", "Savar Enam Medical", "এনাম মেডিকেল")),
    Hospital("dmch", "Dhaka Medical College Hospital", "ঢাকা মেডিকেল কলেজ হাসপাতাল", "Shahbagh", 23.7258, 90.3973,
             aliases=("DMCH", "Dhaka Medical", "ঢাকা মেডিকেল")),
]


# ------------------------------------------------------------------ blood
@pytest.mark.parametrize("recipient,must,must_not", [
    ("O-", {"O-"}, {"O+", "A-"}),
    ("A+", {"A+", "A-", "O+", "O-"}, {"B+", "AB+"}),
    ("AB+", {"AB+", "O-", "B-"}, set()),
    ("B-", {"B-", "O-"}, {"B+", "O+"}),
])
def test_compatibility(recipient, must, must_not):
    got = set(compatible_donor_groups(recipient))
    assert must <= got and not (must_not & got)


def test_exact_group_listed_first():
    assert compatible_donor_groups("A+")[0] == "A+"


@pytest.mark.parametrize("raw,canon", [("a pos", "A+"), ("AB-ve", "AB-"), ("o negative", "O-"), ("B −", "B-")])
def test_normalize_group(raw, canon):
    assert normalize_group(raw) == canon


def test_eligibility_interval():
    r = check_eligibility(today=date(2026, 11, 25), last_donation=date(2026, 9, 1), birth_date=date(2000, 1, 1))
    assert not r.eligible and "ELIG_INTERVAL_NOT_REACHED" in r.reasons
    assert r.next_eligible_date == date(2026, 12, 30)
    ok = check_eligibility(today=date(2026, 11, 25), last_donation=date(2026, 7, 1), birth_date=date(2000, 1, 1))
    assert ok.eligible


def test_eligibility_age():
    r = check_eligibility(today=date(2026, 11, 25), last_donation=None, birth_date=date(2010, 1, 1))
    assert "ELIG_TOO_YOUNG" in r.reasons


# ------------------------------------------------------------------ geo
def test_haversine_dhaka_savar_reasonable():
    km = haversine_km(23.7258, 90.3973, 23.8457, 90.2560)
    assert 18 < km < 21


def test_snap_hides_exact_point_but_stays_close():
    lat, lon = 23.80123, 90.41234
    s = snap_to_grid(lat, lon, 500)
    assert (lat, lon) != s
    assert haversine_km(lat, lon, *s) < 0.5


def test_eta_slower_at_peak():
    tm = TravelModel()
    assert tm.eta_minutes(5, datetime(2026, 1, 1, 9)) > tm.eta_minutes(5, datetime(2026, 1, 1, 23))


def test_distance_band():
    assert distance_band(1.2) == "<2 km" and distance_band(7) == "5–10 km"


# ------------------------------------------------------------------ fatigue
def test_fatigue_daily_limit_and_gap():
    prefs = DonorAlertPrefs()
    h = DonorAlertHistory([datetime(2026, 11, 25, 10), datetime(2026, 11, 25, 14)])
    ok, why = can_alert(now=datetime(2026, 11, 25, 18), urgency=Urgency.URGENT, prefs=prefs, history=h)
    assert not ok and why == "FATIGUE_DAILY_LIMIT"
    h2 = DonorAlertHistory([datetime(2026, 11, 25, 17)])
    ok, why = can_alert(now=datetime(2026, 11, 25, 18), urgency=Urgency.URGENT, prefs=prefs, history=h2)
    assert not ok and why == "FATIGUE_TOO_SOON"


def test_quiet_hours_respect_donor_consent():
    h = DonorAlertHistory()
    ok, why = can_alert(now=NOW.replace(hour=23, minute=30), urgency=Urgency.CRITICAL,
                        prefs=DonorAlertPrefs(allow_critical_at_night=False), history=h)
    assert not ok and why == "FATIGUE_QUIET_HOURS"
    ok, _ = can_alert(now=NOW.replace(hour=23, minute=30), urgency=Urgency.CRITICAL,
                      prefs=DonorAlertPrefs(allow_critical_at_night=True), history=h)
    assert ok


def test_opt_out_and_pause():
    h = DonorAlertHistory()
    assert can_alert(now=NOW, urgency=Urgency.NORMAL, prefs=DonorAlertPrefs(alerts_enabled=False), history=h)[1] == "FATIGUE_OPTED_OUT"
    p = DonorAlertPrefs(paused_until=NOW + timedelta(days=3))
    assert can_alert(now=NOW.replace(hour=12), urgency=Urgency.NORMAL, prefs=p, history=h)[1] == "FATIGUE_PAUSED"


def test_donor_can_set_lower_limit():
    h = DonorAlertHistory([datetime(2026, 11, 25, 8)])
    ok, why = can_alert(now=datetime(2026, 11, 25, 15), urgency=Urgency.NORMAL,
                        prefs=DonorAlertPrefs(max_alerts_24h=1), history=h)
    assert not ok and why == "FATIGUE_DAILY_LIMIT"


# ------------------------------------------------------------------ ordering
def _cand(i, km, group="A+", **kw):
    return Candidate(donor_id=f"d{i:03d}", blood_group=group, distance_km=km,
                     eta_minutes=TravelModel().eta_minutes(km, NOW), **kw)


def test_ordering_prefers_near_and_spreads_load():
    near_recent = _cand(1, 1.0, last_alerted_at=NOW - timedelta(hours=2))
    near_fresh = _cand(2, 1.2)
    far = _cand(3, 8.0)
    ranked = rank_candidates([far, near_recent, near_fresh], requested_group="A+", now=NOW)
    assert [r.candidate.donor_id for r in ranked][0] == "d002"
    assert ranked[-1].candidate.donor_id == "d003"
    assert "RECENTLY_ALERTED" in ranked[1].reasons


def test_ordering_saves_o_negative():
    a = _cand(1, 2.0, group="A+")
    o = _cand(2, 2.0, group="O-")
    ranked = rank_candidates([o, a], requested_group="A+", now=NOW)
    assert ranked[0].candidate.blood_group == "A+"


# ------------------------------------------------------------------ QDPA
def _snap(**kw):
    base = dict(request_id="r1", units_needed=2, urgency=Urgency.URGENT,
                deadline=NOW + timedelta(hours=11, minutes=20), created_at=NOW)
    base.update(kw)
    return RequestSnapshot(**base)


def _pool(n=140, spread_km=15.0):
    cands = [_cand(i, spread_km * (i + 1) / n) for i in range(n)]
    return rank_candidates(cands, requested_group="A+", now=NOW)


def test_first_wave_is_small_not_broadcast():
    d = decide(_snap(), _pool(), NOW)
    assert d.action is Action.SEND_WAVE
    # k_r=2, margin .5, prior .10 -> ceil(30) = 30 capped at max_wave_size 25
    assert d.target_wave_size == 25 and len(d.donors) == 25
    assert len(d.donors) < 140


def test_wave_size_shrinks_when_answers_pending():
    s = _snap(pending=20)
    assert wave_size(s, QDPAConfig(), 0.10) == 10


def test_stops_when_confirmed_units_reach_requirement():
    d = decide(_snap(confirmed_units=2), _pool(), NOW)
    assert d.action is Action.STOP and d.reason == "QUOTA_MET"


def test_pending_holds_stop_new_alerts_but_do_not_count_as_fulfilled():
    d = decide(_snap(pending_units=2), _pool(), NOW)
    assert d.action is Action.WAIT and not d.donors
    assert d.reason == "FULLY_COMMITTED_AWAITING_CONFIRMATION"
    assert status_after(_snap(pending_units=2)) is RequestStatus.OPEN


def test_stops_after_deadline_and_when_closed():
    assert decide(_snap(), _pool(), NOW + timedelta(hours=12)).reason == "DEADLINE_PASSED"
    assert decide(_snap(status=RequestStatus.CANCELLED), _pool(), NOW).reason == "REQUEST_CLOSED"


def test_pacing_blocks_early_second_wave():
    s = _snap(waves_sent=1, last_wave_at=NOW, pending=25, alerts_sent=25)
    d = decide(s, _pool(), NOW + timedelta(minutes=5))
    assert d.action is Action.WAIT and d.reason in {"PACING", "ENOUGH_PENDING"}


def test_second_wave_skips_already_alerted_donors():
    pool = _pool()
    first = decide(_snap(), pool, NOW)
    alerted = {r.candidate.donor_id for r in first.donors}
    s = _snap(waves_sent=1, last_wave_at=NOW, alerts_sent=25, viewed=20, pending=5,
              alerted_donor_ids=alerted, current_radius_km=first.radius_km)
    d = decide(s, pool, NOW + timedelta(hours=2))
    assert d.action is Action.SEND_WAVE
    assert not alerted & {r.candidate.donor_id for r in d.donors}


def test_radius_expands_in_sparse_area():
    sparse = rank_candidates([_cand(i, 6 + i) for i in range(5)], requested_group="A+", now=NOW)
    d = decide(_snap(), sparse, NOW)
    assert d.action is Action.SEND_WAVE and d.radius_km > 5.0
    assert d.reason == "WAVE_PARTIAL_POOL"


def test_escalates_when_pool_empty_and_nothing_pending():
    d = decide(_snap(), [], NOW)
    assert d.action is Action.ESCALATE and d.reason == "NO_CANDIDATES_LEFT"


def test_waits_instead_of_escalating_while_answers_pending():
    d = decide(_snap(pending=4, waves_sent=1, last_wave_at=NOW - timedelta(hours=3)), [], NOW)
    assert d.action is Action.WAIT


def test_confirm_rate_learns_from_observed_responses():
    cfg = QDPAConfig()
    low = estimate_confirm_rate(_snap(viewed=40, positive_responses=0), cfg)
    high = estimate_confirm_rate(_snap(viewed=5, positive_responses=2), cfg)
    assert low < 0.10 < high
    assert low >= cfg.min_confirm_rate


def test_status_derivation():
    assert status_after(_snap(confirmed_units=1)) is RequestStatus.PARTIALLY_MATCHED
    assert status_after(_snap(confirmed_units=2)) is RequestStatus.MATCHED


# ------------------------------------------------------------------ AI-1
EXAMPLES = {
    "bn": "আগামীকাল সকাল ১০টার মধ্যে সাভারের এনাম মেডিকেলে ২ ব্যাগ A+ রক্ত লাগবে।",
    "banglish": "Kal sokal 10 tar moddhe Savar Enam Medical e 2 bag A+ blood lagbe.",
    "en": "We need 2 bags of A+ blood at Enam Medical, Savar, by tomorrow at 10 AM.",
}


@pytest.mark.parametrize("lang", list(EXAMPLES))
def test_three_languages_extract_same_request(lang):
    res = RuleExtractor().extract(EXAMPLES[lang], NOW, HOSPITALS)
    assert res.language == lang
    assert res.value("blood_group") == "A+"
    assert res.value("units") == 2
    assert res.value("hospital") == "enam"
    assert res.value("deadline") == datetime(2026, 11, 26, 10, 0)
    assert res.missing == []
    assert validate_fields(res, NOW, HOSPITALS) == []


def test_bangla_blood_group_words_and_phone():
    res = RuleExtractor().extract("জরুরি ভিত্তিতে ও নেগেটিভ রক্ত লাগবে ঢাকা মেডিকেলে। যোগাযোগ ০১৭১২৩৪৫৬৭৮", NOW, HOSPITALS)
    assert res.value("blood_group") == "O-"
    assert res.value("hospital") == "dmch"
    assert res.value("contact_phone") == "01712345678"
    assert res.value("urgency") is Urgency.URGENT
    assert "units" in res.missing and "deadline" in res.missing


def test_never_invents_missing_fields():
    res = RuleExtractor().extract("blood lagbe please help", NOW, HOSPITALS)
    assert set(res.missing) == {"blood_group", "units", "hospital", "deadline"}


def test_time_without_day_is_flagged_for_confirmation():
    res = RuleExtractor().extract("B+ 1 bag DMCH 8 pm", NOW, HOSPITALS)
    assert "deadline" in res.uncertain


def test_conflicting_groups_marked_uncertain():
    res = RuleExtractor().extract("A+ or B+ 1 bag Dhaka Medical within 5 hours", NOW, HOSPITALS)
    assert "blood_group" in res.uncertain
    assert validate_fields(res, NOW, HOSPITALS) == ["INVALID_BLOOD_GROUP"]


def test_within_hours_and_critical():
    res = RuleExtractor().extract("ICU patient, AB- 3 units at Dhaka Medical within 4 hours", NOW, HOSPITALS)
    assert res.value("deadline") == NOW + timedelta(hours=4)
    assert res.value("urgency") is Urgency.CRITICAL


def test_misspelled_hospital_fuzzy_match():
    res = RuleExtractor().extract("O+ 1 bag Enaam Medikal kal 9am", NOW, HOSPITALS)
    assert res.value("hospital") == "enam"


def test_detect_language_plain_english():
    assert detect_language("Need O+ blood urgently at the hospital") == "en"


# ------------------------------------------------------------------ AI-3
def _rec(i, phone="01711111111", hosp="dmch", group="B+", hours_ago=1, text="B+ 2 bag DMCH lagbe"):
    created = NOW - timedelta(hours=hours_ago)
    return RequestRecord(id=f"r{i}", phone_hash=hash_phone(phone, "s"), blood_group=group, hospital_id=hosp,
                         units=2, created_at=created, deadline=created + timedelta(hours=12), text=text)


def test_duplicate_same_phone_hospital_group():
    new = _rec(9, hours_ago=0)
    d = find_duplicates(new, [_rec(1)])
    assert d and d[0].other_id == "r1" and "SAME_PHONE" in d[0].reasons


def test_different_patient_same_hospital_other_group_not_duplicate():
    new = _rec(9, phone="01822222222", group="O-", hours_ago=0, text="O- 1 bag needed")
    assert find_duplicates(new, [_rec(1)]) == []


def test_outside_window_not_duplicate():
    assert find_duplicates(_rec(9, hours_ago=0), [_rec(1, hours_ago=60)]) == []


def test_many_hospitals_same_phone_is_high_risk_but_only_flagged():
    recent = [_rec(1, hosp="dmch"), _rec(2, hosp="enam"), _rec(3, hosp="sq")]
    a = assess(_rec(9, hosp="bsmmu", hours_ago=0), recent, NOW)
    assert a.risk is Risk.HIGH and a.needs_review
    assert "MANY_HOSPITALS_SAME_PHONE" in a.reasons


def test_normal_request_low_risk():
    a = assess(_rec(9, phone="01933333333", hours_ago=0), [], NOW)
    assert a.risk is Risk.LOW and not a.needs_review


def test_expiry():
    r = _rec(1, hours_ago=13)
    assert should_expire(r, NOW)


def test_hospital_short_names_match_everyday_wording():
    """OSM names are formal; people write the short form ("enam medical")."""
    from datetime import datetime
    from roktoloop_core.ai.extraction import Hospital, match_hospital, short_names
    enam = Hospital("e", "Enam Medical College and hospital", "", "Savar", 23.84, 90.25)
    other = Hospital("o", "Dhaka Shishu Hospital", "", "Dhaka", 23.77, 90.37)
    assert "enam medical" in short_names(enam.name_en)
    assert short_names("Dhaka Hospital") == ()  # never shrinks to a bare place name
    hits = match_hospital("kal sokal savar enam medical e 2 bag A+ lagbe", [enam, other])
    assert hits and hits[0][0].id == "e"


def test_bangla_hospital_spelling_and_case_endings():
    from roktoloop_core.ai.extraction import Hospital, match_hospital
    dmc = Hospital("d", "Dhaka Medical College Hospital", "ঢাকা মেডিক্যাল কলেজ হাসপাতাল", "Dhaka", 23.72, 90.39)
    hits = match_hospital("আগামীকাল সকাল ১০টার মধ্যে ঢাকা মেডিকেলে ২ ব্যাগ O- রক্ত লাগবে", [dmc])
    assert hits and hits[0][0].id == "d"


def test_qdpa_waits_for_quiet_hours_instead_of_escalating():
    from datetime import datetime, timedelta
    from roktoloop_core.fatigue import FatigueConfig, quiet_hours_end
    from roktoloop_core.policy_types import RequestSnapshot, Urgency
    from roktoloop_core.qdpa import Action, decide
    night = datetime(2026, 11, 25, 23, 9)
    end = quiet_hours_end(night, FatigueConfig())
    assert end == datetime(2026, 11, 26, 7, 0)
    assert quiet_hours_end(datetime(2026, 11, 25, 12, 0)) is None
    snap = RequestSnapshot(request_id="r", units_needed=2, urgency=Urgency.NORMAL,
                           deadline=night + timedelta(hours=11), created_at=night)
    d = decide(snap, [], night, held_until=end)
    assert d.action is Action.WAIT and d.reason == "DONORS_IN_QUIET_HOURS" and d.next_check_at == end
    # Deadline before quiet hours end: escalate so volunteers can act now.
    early = RequestSnapshot(request_id="r", units_needed=2, urgency=Urgency.NORMAL,
                            deadline=night + timedelta(hours=3), created_at=night)
    assert decide(early, [], night, held_until=end).action is Action.ESCALATE
