"""Hospital-centred donor search.

Uses a bounding-box prefilter on indexed lat/lon, then exact haversine
distance in Python. Works on SQLite and PostgreSQL; on PostGIS the prefilter
can be swapped for ST_DWithin without changing callers.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from roktoloop_core.blood import EligibilityRules, check_eligibility, compatible_donor_groups
from roktoloop_core.fatigue import DonorAlertHistory, DonorAlertPrefs, FatigueConfig, can_alert
from roktoloop_core.geo import TravelModel, haversine_km
from roktoloop_core.policy_types import Candidate, Urgency

from ..models import DonorAlert, DonorProfile, User


@dataclass
class Found:
    profile: DonorProfile
    km: float


def bbox(lat: float, lon: float, km: float) -> tuple[float, float, float, float]:
    dlat = km / 111.32
    dlon = km / (111.32 * max(math.cos(math.radians(lat)), 1e-6))
    return lat - dlat, lat + dlat, lon - dlon, lon + dlon


def donors_near(db: Session, *, lat: float, lon: float, radius_km: float, groups: tuple[str, ...],
                exclude_user: str | None = None) -> list[Found]:
    a, b, c, d = bbox(lat, lon, radius_km)
    q = (select(DonorProfile).join(User, User.id == DonorProfile.user_id)
         .where(User.is_active.is_(True), DonorProfile.blood_group.in_(groups),
                DonorProfile.lat.between(a, b), DonorProfile.lon.between(c, d)))
    out = []
    for p in db.scalars(q):
        if p.user_id == exclude_user:
            continue
        km = haversine_km(lat, lon, p.lat, p.lon)
        if km <= radius_km:
            out.append(Found(p, km))
    out.sort(key=lambda f: f.km)
    return out


def alert_histories(db: Session, donor_ids: list[str], now: datetime) -> dict[str, DonorAlertHistory]:
    hist: dict[str, DonorAlertHistory] = defaultdict(DonorAlertHistory)
    if not donor_ids:
        return hist
    for i in range(0, len(donor_ids), 500):
        chunk = donor_ids[i:i + 500]
        for donor_id, sent_at in db.execute(select(DonorAlert.donor_id, DonorAlert.sent_at).where(
                DonorAlert.donor_id.in_(chunk), DonorAlert.sent_at >= now - timedelta(days=31))):
            hist[donor_id].alert_times.append(sent_at)
    return hist


def prefs_of(p: DonorProfile) -> DonorAlertPrefs:
    return DonorAlertPrefs(alerts_enabled=p.alerts_enabled and p.available,
                           allow_critical_at_night=p.allow_critical_at_night,
                           max_alerts_24h=p.max_alerts_24h, max_alerts_30d=p.max_alerts_30d,
                           paused_until=p.paused_until)


def eligible_candidates(db: Session, *, lat: float, lon: float, cap_km: float, blood_group: str, urgency: Urgency,
                        now: datetime, exclude_user: str, already_alerted: set[str], fatigue: FatigueConfig,
                        eligibility: EligibilityRules, travel: TravelModel = TravelModel(),
                        local_now: datetime | None = None) -> tuple[list[Candidate], dict[str, int]]:
    """Return QDPA candidates plus counts of why others were filtered out."""
    found = donors_near(db, lat=lat, lon=lon, radius_km=cap_km, groups=compatible_donor_groups(blood_group),
                        exclude_user=exclude_user)
    hist = alert_histories(db, [f.profile.user_id for f in found], now)
    skipped: dict[str, int] = defaultdict(int)
    out: list[Candidate] = []
    clock = local_now or now  # quiet hours are judged in Bangladesh local time
    for f in found:
        p = f.profile
        if p.user_id in already_alerted:
            continue
        el = check_eligibility(today=now.date(), last_donation=p.last_donation.date() if p.last_donation else None,
                               birth_date=None, rules=eligibility)
        if not el.eligible:
            skipped["not_eligible"] += 1
            continue
        h = hist[p.user_id]
        shifted = DonorAlertHistory([t + (clock - now) for t in h.alert_times])
        ok, why = can_alert(now=clock, urgency=urgency, prefs=prefs_of(p), history=shifted, cfg=fatigue)
        if not ok:
            skipped[why] += 1
            continue
        out.append(Candidate(donor_id=p.user_id, blood_group=p.blood_group, distance_km=round(f.km, 3),
                             eta_minutes=travel.eta_minutes(f.km, clock), last_alerted_at=h.last(),
                             verified=p.verified, past_alerts=p.past_alerts, past_positive=p.past_positive))
    return out, dict(skipped)
