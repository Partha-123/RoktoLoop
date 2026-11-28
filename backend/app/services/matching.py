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

from roktoloop_core.blood import EligibilityRules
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


def verified_group_donors(db: Session, donor_ids: list[str]) -> set[str]:
    """Donors whose blood group is backed by at least one verified donation."""
    from ..models import DonationRecord
    out: set[str] = set()
    for i in range(0, len(donor_ids), 500):
        out |= {d for (d,) in db.execute(select(DonationRecord.donor_id).where(
            DonationRecord.donor_id.in_(donor_ids[i:i + 500]), DonationRecord.verification == "verified").distinct())}
    return out


def registry_near(db: Session, *, lat: float, lon: float, groups: tuple[str, ...], max_km: float,
                  exclude_user: str | None) -> list[Found]:
    """Rare-registry donors whose own travel radius reaches the hospital."""
    a, b, c, d = bbox(lat, lon, max_km)
    q = (select(DonorProfile).join(User, User.id == DonorProfile.user_id)
         .where(User.is_active.is_(True), DonorProfile.rare_registry.is_(True), DonorProfile.blood_group.in_(groups),
                DonorProfile.lat.between(a, b), DonorProfile.lon.between(c, d)))
    out = []
    for p in db.scalars(q):
        if p.user_id == exclude_user:
            continue
        km = haversine_km(lat, lon, p.lat, p.lon)
        if km <= p.rare_radius_km:
            out.append(Found(p, km))
    return out


def eligible_candidates(db: Session, *, lat: float, lon: float, cap_km: float, blood_group: str, urgency: Urgency,
                        now: datetime, exclude_user: str, already_alerted: set[str], fatigue: FatigueConfig,
                        eligibility: EligibilityRules | None = None, travel: TravelModel = TravelModel(),
                        local_now: datetime | None = None, product: str = "whole_blood", rare: bool = False,
                        only_donors: set[str] | None = None) -> tuple[list[Candidate], dict[str, int]]:
    """Return QDPA candidates plus counts of why others were filtered out.

    A donor is a candidate only if ALL hold: compatible group for the product,
    opted in to the product, outside every cooldown for it (cooldown_rules over
    their donation_records), alert preferences and fatigue limits allow it, and
    (registry 'emergency only') the request is critical. Rare requests also
    reach registry donors beyond the cap, up to each donor's own travel radius.
    `only_donors` restricts the search to a recurring plan's pool (any distance)."""
    from . import eligibility as elig
    from roktoloop_core.cooldown import product_status
    groups = elig.donor_groups_for(db, blood_group, product)
    if only_donors is not None:
        rows = db.scalars(select(DonorProfile).join(User, User.id == DonorProfile.user_id).where(
            User.is_active.is_(True), DonorProfile.user_id.in_(list(only_donors)),
            DonorProfile.blood_group.in_(groups))).all()
        found = sorted((Found(p, haversine_km(lat, lon, p.lat, p.lon)) for p in rows), key=lambda f: f.km)
    else:
        found = donors_near(db, lat=lat, lon=lon, radius_km=cap_km, groups=groups, exclude_user=exclude_user)
    reach: set[str] = set()
    if rare and only_donors is None:
        near_ids = {f.profile.user_id for f in found}
        extra = [f for f in registry_near(db, lat=lat, lon=lon, groups=groups, max_km=300, exclude_user=exclude_user)
                 if f.profile.user_id not in near_ids]
        reach = {f.profile.user_id for f in extra}
        found = found + extra
    ids = [f.profile.user_id for f in found]
    hist = alert_histories(db, ids, now)
    dons = elig.donations_of(db, ids)
    rule_map = elig.rules(db)
    today = elig.today_bd(now)
    group_ok = verified_group_donors(db, [f.profile.user_id for f in found if f.profile.rare_registry])
    skipped: dict[str, int] = defaultdict(int)
    out: list[Candidate] = []
    clock = local_now or now  # quiet hours are judged in Bangladesh local time
    for f in found:
        p = f.profile
        if p.user_id in already_alerted or p.user_id == exclude_user:
            continue
        if product not in (p.products or ["whole_blood"]):
            skipped["PRODUCT_NOT_OPTED_IN"] += 1
            continue
        if not product_status(dons.get(p.user_id, []), product, rule_map, today).eligible:
            skipped["COOLDOWN"] += 1
            continue
        if p.rare_registry and p.rare_emergency_only and urgency is not Urgency.CRITICAL:
            skipped["REGISTRY_EMERGENCY_ONLY"] += 1
            continue
        h = hist[p.user_id]
        shifted = DonorAlertHistory([t + (clock - now) for t in h.alert_times])
        ok, why = can_alert(now=clock, urgency=urgency, prefs=prefs_of(p), history=shifted, cfg=fatigue)
        if not ok:
            skipped[why] += 1
            continue
        reg = bool(p.rare_registry and rare)
        out.append(Candidate(donor_id=p.user_id, blood_group=p.blood_group, distance_km=round(f.km, 3),
                             eta_minutes=travel.eta_minutes(f.km, clock), last_alerted_at=h.last(),
                             verified=p.verified, past_alerts=p.past_alerts, past_positive=p.past_positive,
                             registry=reg, group_verified=(p.verified or p.user_id in group_ok) if reg else True,
                             pool=only_donors is not None,
                             always_in_ring=p.user_id in reach or only_donors is not None))
    return out, dict(skipped)
