"""Relational schema (SQLAlchemy 2). Portable between SQLite and PostgreSQL."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text,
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
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    user: Mapped[User] = relationship(back_populates="donor")
    __table_args__ = (CheckConstraint(f"blood_group {BLOOD_GROUP_CHECK}", name="ck_donor_group"),
                      Index("ix_donor_geo", "lat", "lon"), Index("ix_donor_group", "blood_group"))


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
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(20), default="admin")  # osm | admin
    osm_id: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    __table_args__ = (Index("ix_hospital_geo", "lat", "lon"),)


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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hospital: Mapped[Hospital] = relationship()
    requester: Mapped[User] = relationship()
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
