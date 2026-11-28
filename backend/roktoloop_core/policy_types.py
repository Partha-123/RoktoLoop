"""Shared types for matching and the QDPA alerting policy."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Urgency(str, Enum):
    NORMAL = "normal"
    URGENT = "urgent"
    CRITICAL = "critical"


class RequestStatus(str, Enum):
    DRAFT = "draft"
    OPEN = "open"
    PARTIALLY_MATCHED = "partially_matched"
    MATCHED = "matched"
    ESCALATED = "escalated"
    COMPLETED = "completed"          # blood received for all units
    EXPIRED = "expired"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = {RequestStatus.COMPLETED, RequestStatus.EXPIRED, RequestStatus.CANCELLED}


class AlertState(str, Enum):
    SENT = "sent"
    DELIVERED = "delivered"
    VIEWED = "viewed"
    INTERESTED = "interested"
    CAN_DONATE = "can_donate"
    UNAVAILABLE = "unavailable"
    CONFIRMED = "confirmed"
    DONATED = "donated"
    WITHDRAWN = "withdrawn"
    EXPIRED = "expired"


# Alerts still waiting on the donor (count toward "pending" in QDPA).
PENDING_ALERT_STATES = {AlertState.SENT, AlertState.DELIVERED, AlertState.VIEWED, AlertState.INTERESTED}
POSITIVE_ALERT_STATES = {AlertState.CAN_DONATE, AlertState.CONFIRMED, AlertState.DONATED}


@dataclass(frozen=True)
class Candidate:
    """An eligible donor who passed compatibility, eligibility and fatigue filters."""
    donor_id: str
    blood_group: str
    distance_km: float
    eta_minutes: float
    last_alerted_at: datetime | None = None
    verified: bool = False
    past_alerts: int = 0
    past_positive: int = 0


@dataclass(frozen=True)
class RankedCandidate:
    candidate: Candidate
    score: float
    reasons: tuple[str, ...]


@dataclass
class RequestSnapshot:
    """Everything QDPA needs to know about a request at one moment."""
    request_id: str
    units_needed: int
    urgency: Urgency
    deadline: datetime
    created_at: datetime
    status: RequestStatus = RequestStatus.OPEN
    confirmed_units: int = 0        # bags in CONFIRMED/COMPLETED contributions
    pending_units: int = 0          # bags held by PENDING contributions (not guaranteed)
    positive_responses: int = 0     # donors who committed (any units) — drives p_hat
    pending: int = 0                # alerts sent with no answer yet
    viewed: int = 0                 # alerts viewed (any outcome)
    alerts_sent: int = 0
    waves_sent: int = 0
    current_radius_km: float | None = None
    last_wave_at: datetime | None = None
    alerted_donor_ids: set[str] = field(default_factory=set)
