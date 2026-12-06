"""Relational schema (SQLAlchemy 2). Portable between SQLite and PostgreSQL."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def uid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (the format stored in every DateTime column)."""
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


BLOOD_GROUP_CHECK = "IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')"


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(20))
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="member")  # member | hospital_staff | volunteer | admin
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    preferred_language: Mapped[str] = mapped_column(String(2), default="bn")
    # Set only by an admin (directly, or by approving the user's request). Shown on the profile.
    profession: Mapped[str] = mapped_column(String(80), default="", server_default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    # Session tokens issued before this moment are rejected (set on password reset / "log out everywhere").
    sessions_valid_after: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    donor: Mapped["DonorProfile | None"] = relationship(back_populates="user", uselist=False)
    __table_args__ = (CheckConstraint("role IN ('member','hospital_staff','volunteer','admin')", name="ck_user_role"),
                      CheckConstraint("preferred_language IN ('bn','en')", name="ck_user_lang"))


class DonorProfile(Base):
    __tablename__ = "donor_profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    blood_group: Mapped[str] = mapped_column(String(3))
    last_donation: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # location is stored snapped to a ~500 m grid cell; never the exact point
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    area_label: Mapped[str] = mapped_column(String(120), default="")
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    alerts_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_critical_at_night: Mapped[bool] = mapped_column(Boolean, default=False)
    max_alerts_24h: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_alerts_30d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    paused_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    past_alerts: Mapped[int] = mapped_column(Integer, default=0)
    past_positive: Mapped[int] = mapped_column(Integer, default=0)
    # Products the donor is willing to give (codes from donation_types).
    products: Mapped[list] = mapped_column(JSON, default=lambda: ["whole_blood"])
    remind_when_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    reminded_for: Mapped[dict] = mapped_column(JSON, default=dict)  # product -> date already reminded about
    # Public profile + badge privacy: all | milestones | hidden
    public_id: Mapped[str] = mapped_column(String(36), default=uid)
    badge_visibility: Mapped[str] = mapped_column(String(12), default="milestones")
    # Rare donor registry (explicit, revocable consent; never public)
    rare_registry: Mapped[bool] = mapped_column(Boolean, default=False)
    rare_registry_since: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    rare_radius_km: Mapped[float] = mapped_column(Float, default=40.0)
    rare_emergency_only: Mapped[bool] = mapped_column(Boolean, default=False)
    rare_contact_channel: Mapped[str] = mapped_column(String(10), default="app")  # app | push | email
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    # True when lat/lon is the centre of the area the donor chose, not a pin they placed.
    loc_from_area: Mapped[bool] = mapped_column(Boolean, default=False)
    user: Mapped[User] = relationship(back_populates="donor")
    __table_args__ = (CheckConstraint(f"blood_group {BLOOD_GROUP_CHECK}", name="ck_donor_group"),
                      CheckConstraint("badge_visibility IN ('all','milestones','hidden')", name="ck_donor_badge_vis"),
                      CheckConstraint("rare_radius_km BETWEEN 1 AND 300", name="ck_donor_rare_radius"),
                      Index("ix_donor_geo", "lat", "lon"), Index("ix_donor_group", "blood_group"),
                      Index("ix_donor_registry", "rare_registry", "blood_group"),
                      Index("uq_donor_public_id", "public_id", unique=True))


class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name_en: Mapped[str] = mapped_column(String(200))
    name_bn: Mapped[str] = mapped_column(String(200), default="")
    area: Mapped[str] = mapped_column(String(120), default="")
    district: Mapped[str] = mapped_column(String(80), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    has_blood_bank: Mapped[bool] = mapped_column(Boolean, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)  # kept in sync: verification == 'verified'
    source: Mapped[str] = mapped_column(String(20), default="admin")  # osm | admin | community
    osm_id: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    facility_type: Mapped[str] = mapped_column(String(30), default="hospital")
    division: Mapped[str] = mapped_column(String(40), default="")
    upazila: Mapped[str] = mapped_column(String(80), default="")
    website: Mapped[str] = mapped_column(String(200), default="")
    verification: Mapped[str] = mapped_column(String(12), default="imported")  # imported|suggested|verified|rejected|merged
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    coords_approx: Mapped[bool] = mapped_column(Boolean, default=False)  # suggested without a pin: district centre
    licence: Mapped[str] = mapped_column(String(60), default="")  # e.g. "ODbL-1.0 (© OpenStreetMap contributors)"
    search_key: Mapped[str] = mapped_column(String(1000), default="")
    merged_into_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    suggested_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Real logos only with the hospital's written permission (see docs/BADGES.md).
    logo_url: Mapped[str] = mapped_column(String(300), default="")
    logo_permission_note: Mapped[str] = mapped_column(String(300), default="")
    # Structured location (locations.id). The text columns above stay for display and old clients.
    division_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id", name="fk_hospital_division"), nullable=True)
    district_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id", name="fk_hospital_district"), nullable=True, index=True)
    upazila_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id", name="fk_hospital_upazila"), nullable=True, index=True)
    city_corporation_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id", name="fk_hospital_city"), nullable=True, index=True)
    thana_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id", name="fk_hospital_thana"), nullable=True, index=True)
    ward: Mapped[str] = mapped_column(String(40), default="")
    ownership: Mapped[str] = mapped_column(String(12), default="")       # '' = unknown | government | private | ngo | other
    postcode: Mapped[str] = mapped_column(String(10), default="")
    emergency_phone: Mapped[str] = mapped_column(String(40), default="")
    opening_hours: Mapped[str] = mapped_column(String(200), default="")
    has_emergency: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # NULL = unknown
    description: Mapped[str] = mapped_column(String(600), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (Index("ix_hospital_type", "facility_type"), Index("ix_hospital_geo", "lat", "lon"), Index("ix_hospital_district", "district"),
                      Index("ix_hospital_admin", "division", "district", "upazila"),
                      Index("ix_hospital_active_ver", "is_active", "verification"),
                      Index("ix_hospital_name", "name_en"))


class BloodRequest(Base):
    __tablename__ = "blood_requests"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    requester_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    blood_group: Mapped[str] = mapped_column(String(3))
    required_units: Mapped[int] = mapped_column(Integer)
    urgency: Mapped[str] = mapped_column(String(10), default="urgent")
    deadline: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    patient_note: Mapped[str] = mapped_column(String(300), default="")
    contact_phone: Mapped[str] = mapped_column(String(20))
    phone_hash: Mapped[str] = mapped_column(String(64), index=True)
    source_text: Mapped[str] = mapped_column(Text, default="")  # phone numbers masked before storing
    language: Mapped[str] = mapped_column(String(10), default="")
    confirmed_units: Mapped[int] = mapped_column(Integer, default=0)
    pending_units: Mapped[int] = mapped_column(Integer, default=0)
    completed_units: Mapped[int] = mapped_column(Integer, default=0)
    fulfillment_status: Mapped[str] = mapped_column(String(24), default="looking_for_donors")
    risk_level: Mapped[str] = mapped_column(String(10), default="low")
    risk_reasons: Mapped[list] = mapped_column(JSON, default=list)
    duplicate_of: Mapped[list] = mapped_column(JSON, default=list)
    review_state: Mapped[str] = mapped_column(String(12), default="none")  # none | needs_review | cleared
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    waves_sent: Mapped[int] = mapped_column(Integer, default=0)
    last_wave_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    current_radius_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    qdpa_reason: Mapped[str] = mapped_column(String(60), default="")
    product_type: Mapped[str] = mapped_column(String(20), default="whole_blood")
    is_rare: Mapped[bool] = mapped_column(Boolean, default=False)       # rare group or scarce near the hospital
    visibility: Mapped[str] = mapped_column(String(12), default="public")  # public | restricted (recurring plans)
    plan_id: Mapped[str | None] = mapped_column(ForeignKey("recurring_plans.id", name="fk_request_plan"), nullable=True, index=True)
    pool_phase_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hospital: Mapped[Hospital] = relationship()
    requester: Mapped[User] = relationship()
    plan: Mapped["RecurringPlan | None"] = relationship()
    __table_args__ = (
        CheckConstraint(f"blood_group {BLOOD_GROUP_CHECK}", name="ck_req_group"),
        CheckConstraint("required_units BETWEEN 1 AND 10", name="ck_req_units"),
        CheckConstraint("confirmed_units >= 0 AND pending_units >= 0 AND completed_units >= 0", name="ck_req_counts"),
        CheckConstraint("confirmed_units + pending_units <= required_units", name="ck_req_no_overcommit"),
        CheckConstraint("urgency IN ('normal','urgent','critical')", name="ck_req_urgency"),
    )


class Contribution(Base):
    __tablename__ = "contributions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    request_id: Mapped[str] = mapped_column(ForeignKey("blood_requests.id"), index=True)
    donor_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    units: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    status_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    donor: Mapped[User] = relationship()
    request: Mapped[BloodRequest] = relationship()
    __table_args__ = (
        CheckConstraint("units BETWEEN 1 AND 10", name="ck_contrib_units"),
        CheckConstraint("status IN ('pending','confirmed','completed','cancelled','rejected','expired')",
                        name="ck_contrib_status"),
        Index("uq_active_contribution", "request_id", "donor_id", unique=True,
              sqlite_where=text("status IN ('pending','confirmed')"),
              postgresql_where=text("status IN ('pending','confirmed')")),
        Index("ix_contrib_request_status", "request_id", "status"),
    )


class ContributionEvent(Base):
    __tablename__ = "contribution_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    contribution_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("blood_requests.id"), index=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    actor_role: Mapped[str] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(40))
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    units_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    units_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DonorAlert(Base):
    __tablename__ = "donor_alerts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    request_id: Mapped[str] = mapped_column(ForeignKey("blood_requests.id"), index=True)
    donor_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    wave: Mapped[int] = mapped_column(Integer)
    distance_km: Mapped[float] = mapped_column(Float)
    state: Mapped[str] = mapped_column(String(14), default="sent")
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    request: Mapped[BloodRequest] = relationship()
    __table_args__ = (UniqueConstraint("request_id", "donor_id", name="uq_alert_once"),)


class Notification(Base):
    """In-app notification and delivery outbox in one row."""
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    request_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    channels: Mapped[dict] = mapped_column(JSON, default=dict)  # {"email": "sent|skipped|failed", "push": ...}
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(600), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(80))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RateHit(Base):
    """Shared rate-limit counters (serverless only). Old rows are purged by the tick."""
    __tablename__ = "rate_hits"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start: Mapped[int] = mapped_column(Integer, primary_key=True)
    hits: Mapped[int] = mapped_column(Integer, default=1)


# ===================================================================== donations, cooldowns, badges
class DonationType(Base):
    __tablename__ = "donation_types"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name_en: Mapped[str] = mapped_column(String(60))
    name_bn: Mapped[str] = mapped_column(String(60))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class CooldownRule(Base):
    """Days to wait before donating `to_type` after a donation of `from_type`. Admin-editable."""
    __tablename__ = "cooldown_rules"
    from_type: Mapped[str] = mapped_column(ForeignKey("donation_types.code"), primary_key=True)
    to_type: Mapped[str] = mapped_column(ForeignKey("donation_types.code"), primary_key=True)
    days: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (CheckConstraint("days BETWEEN 0 AND 730", name="ck_cooldown_days"),)


class DonationRecord(Base):
    """One donation. Badges count only verification='verified'; cooldowns count
    every non-revoked row (verified, pending, needs_review, self_reported)."""
    __tablename__ = "donation_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    donor_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    request_id: Mapped[str | None] = mapped_column(ForeignKey("blood_requests.id"), nullable=True)
    contribution_id: Mapped[str | None] = mapped_column(ForeignKey("contributions.id"), nullable=True, unique=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True, index=True)
    plan_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    donation_type: Mapped[str] = mapped_column(ForeignKey("donation_types.code"))
    donated_at: Mapped[datetime] = mapped_column(DateTime)
    verification: Mapped[str] = mapped_column(String(14))  # verified|pending|needs_review|self_reported|revoked
    verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(14))  # contribution | self_reported | admin | backfill
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (
        CheckConstraint("verification IN ('verified','pending','needs_review','self_reported','revoked')",
                        name="ck_donation_verification"),
        CheckConstraint("source IN ('contribution','self_reported','admin','backfill')", name="ck_donation_source"),
        Index("ix_donation_donor_date", "donor_id", "donated_at"),
        Index("ix_donation_donor_ver", "donor_id", "verification"),
    )


class BadgeDefinition(Base):
    __tablename__ = "badge_definitions"
    code: Mapped[str] = mapped_column(String(30), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))  # milestone | regular
    threshold: Mapped[int] = mapped_column(Integer)
    name_en: Mapped[str] = mapped_column(String(60))
    name_bn: Mapped[str] = mapped_column(String(60))
    icon: Mapped[str] = mapped_column(String(20), default="drop")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (CheckConstraint("kind IN ('milestone','regular')", name="ck_badge_kind"),
                      CheckConstraint("threshold BETWEEN 1 AND 1000", name="ck_badge_threshold"))


class BadgeAward(Base):
    """key = 'm:<code>' | 'r:<code>' | 'h:<hospital_id>'. count is the hospital
    donation count (1 for milestone/regular). Revoked rows keep history."""
    __tablename__ = "badge_awards"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(50))
    count: Mapped[int] = mapped_column(Integer, default=1)
    awarded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    seen: Mapped[bool] = mapped_column(Boolean, default=False)  # celebration shown once
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_badge_once"),
                      CheckConstraint("count >= 0", name="ck_badge_count"))


# ===================================================================== recurring patients
class RecurringPlan(Base):
    __tablename__ = "recurring_plans"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    requester_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    patient_alias: Mapped[str] = mapped_column(String(40), default="")   # first name or nickname only
    condition_label: Mapped[str] = mapped_column(String(60), default="")  # optional, never shown to donors/public
    blood_group: Mapped[str] = mapped_column(String(3))
    units_per_cycle: Mapped[int] = mapped_column(Integer)
    product_type: Mapped[str] = mapped_column(ForeignKey("donation_types.code"), default="whole_blood")
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"))
    interval_days: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[datetime] = mapped_column(DateTime)  # Dhaka calendar date stored at 00:00
    end_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lead_days: Mapped[int] = mapped_column(Integer, default=5)
    instructions: Mapped[str] = mapped_column(String(300), default="")
    contact_phone: Mapped[str] = mapped_column(String(20))
    phone_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | paused | ended | suspended
    invite_code: Mapped[str] = mapped_column(String(16), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    hospital: Mapped[Hospital] = relationship()
    __table_args__ = (
        CheckConstraint(f"blood_group {BLOOD_GROUP_CHECK}", name="ck_plan_group"),
        CheckConstraint("units_per_cycle BETWEEN 1 AND 4", name="ck_plan_units"),
        CheckConstraint("interval_days BETWEEN 7 AND 180", name="ck_plan_interval"),
        CheckConstraint("lead_days BETWEEN 1 AND 10", name="ck_plan_lead"),
        CheckConstraint("status IN ('active','paused','ended','suspended')", name="ck_plan_status"),
    )


class PlanCycle(Base):
    """One row per (plan, cycle number): the unique key makes generation idempotent."""
    __tablename__ = "plan_cycles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    plan_id: Mapped[str] = mapped_column(ForeignKey("recurring_plans.id", ondelete="CASCADE"))
    cycle_no: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[datetime] = mapped_column(DateTime)
    request_id: Mapped[str | None] = mapped_column(ForeignKey("blood_requests.id"), nullable=True)
    state: Mapped[str] = mapped_column(String(10), default="created")  # created | missed | skipped
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("plan_id", "cycle_no", name="uq_plan_cycle"),)


class PoolMember(Base):
    __tablename__ = "plan_pool_members"
    plan_id: Mapped[str] = mapped_column(ForeignKey("recurring_plans.id", ondelete="CASCADE"), primary_key=True)
    donor_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(10))  # invited | requested | active | paused | left | declined
    paused_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    joined_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    alerted: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (CheckConstraint("status IN ('invited','requested','active','paused','left','declined')",
                                      name="ck_pool_status"),
                      Index("ix_pool_donor", "donor_id", "status"))


# ===================================================================== locations & profiles
class Location(Base):
    """One place in Bangladesh. The tree is flexible: see roktoloop_core/locations.py."""
    __tablename__ = "locations"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # stable: BBS code or source id
    level: Mapped[str] = mapped_column(String(20))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    name_en: Mapped[str] = mapped_column(String(120))
    name_bn: Mapped[str] = mapped_column(String(120), default="")
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    search_key: Mapped[str] = mapped_column(String(600), default="")
    # Ancestors (itself included), so filters never walk the tree.
    division_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    district_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    upazila_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    city_corporation_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    postcode: Mapped[str] = mapped_column(String(10), default="")
    source: Mapped[str] = mapped_column(String(20))       # bbs | portal | compiled | geonames | osm | admin | community
    source_ref: Mapped[str] = mapped_column(String(80), default="")
    verification: Mapped[str] = mapped_column(String(10))  # official | compiled | osm | approved
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)  # edited by an admin: dataset updates skip it
    batch_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (
        CheckConstraint("level IN ('division','district','upazila','city_corporation','thana','municipality','union',"
                        "'ward','village','area','post_office')", name="ck_location_level"),
        CheckConstraint("verification IN ('official','compiled','osm','approved')", name="ck_location_verification"),
        Index("ix_location_level_parent", "level", "parent_id"), Index("ix_location_name", "name_en"))


class CustomLocation(Base):
    """A place typed by a user. Private to them; never part of the official list unless an admin approves it."""
    __tablename__ = "custom_locations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(20))        # village | area | ward | union | municipality | thana
    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[str] = mapped_column(ForeignKey("locations.id"), index=True)  # deepest known official place
    postcode: Mapped[str] = mapped_column(String(10), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending | approved | linked | rejected
    location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (CheckConstraint("status IN ('pending','approved','linked','rejected')", name="ck_custom_status"),)


class UserProfile(Base):
    """Personal profile. Private to its owner; see routers/profile.py for what others can see."""
    __tablename__ = "user_profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    username: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str] = mapped_column(String(12), default="")
    bio: Mapped[str] = mapped_column(String(300), default="")
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    photo_type: Mapped[str] = mapped_column(String(20), default="")
    division_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    district_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    upazila_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    city_corporation_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    thana_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    municipality_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    union_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    ward_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    village_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    area_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True, index=True)
    custom_location_id: Mapped[str | None] = mapped_column(ForeignKey("custom_locations.id", ondelete="SET NULL"), nullable=True)
    postcode: Mapped[str] = mapped_column(String(10), default="")
    # What other logged-in users may see on the public donor page (phone, email and address: never).
    show_photo: Mapped[bool] = mapped_column(Boolean, default=False)
    show_district: Mapped[bool] = mapped_column(Boolean, default=False)
    show_bio: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (CheckConstraint("gender IN ('','female','male','other','no_answer')", name="ck_profile_gender"),)


class ImportBatch(Base):
    """One admin bulk import, so it can be reviewed and rolled back."""
    __tablename__ = "import_batches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String(12))  # locations | hospitals
    actor_id: Mapped[str] = mapped_column(String(36))
    source: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_ids: Mapped[list] = mapped_column(JSON, default=list)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class StaffRequest(Base):
    """kind 'join': a member asks to become hospital staff for one hospital, with a photo of their staff ID card.
    kind 'profession': a user asks an admin to change the profession on their profile.
    kind 'card_removal': a user asks an admin to delete their ID card picture (they can't delete it themselves).
    Only an admin can approve; asking gives no role, no edit rights and changes nothing.
    The ID card can be read only by its owner and by admins (every admin view is audited)."""
    __tablename__ = "staff_requests"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String(12), default="join", server_default="join", index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True, index=True)
    job_title: Mapped[str] = mapped_column(String(80))
    id_card: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    id_card_type: Mapped[str] = mapped_column(String(20), default="", server_default="")
    note: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending | approved | rejected | cancelled
    review_note: Mapped[str] = mapped_column(String(200), default="")
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    user: Mapped[User] = relationship()
    hospital: Mapped["Hospital | None"] = relationship()
    __table_args__ = (CheckConstraint("status IN ('pending','approved','rejected','cancelled')", name="ck_staff_request_status"),
                      CheckConstraint("kind IN ('join','profession','card_removal')", name="ck_staff_request_kind"))
