"""Multi-donor fulfilment: one request, many donors, each contributing N bags.

Policy (the rules every layer follows):

* A contribution is PENDING when the donor commits, CONFIRMED when the requester
  or hospital has reached the donor and accepted, COMPLETED when the blood was
  given. CANCELLED / REJECTED / EXPIRED are terminal and count for nothing.
* Units of a contribution mean bags this donor will ARRANGE: 1 = the donor
  themself; 2+ = the donor plus people they bring. One person gives at most one
  bag of whole blood per donation; the UI must say this.
* Fulfilment counts CONFIRMED + COMPLETED units only. Pending units never make
  a request "fulfilled".
* Pending units are a *hold*: they reserve capacity so the request cannot be
  over-committed. A hold that is not confirmed within `pending_hold` expires and
  frees its units.
* open_capacity = required − confirmed − pending  (what new donors may commit)
  remaining     = max(0, required − confirmed)     (what is still needed)
* A donor may have at most one active (pending/confirmed) contribution per request.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class ContributionStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"


ACTIVE = {ContributionStatus.PENDING, ContributionStatus.CONFIRMED}
COUNTS_AS_CONFIRMED = {ContributionStatus.CONFIRMED, ContributionStatus.COMPLETED}


class FulfillmentStatus(str, Enum):
    LOOKING = "looking_for_donors"
    PARTIAL = "partially_fulfilled"
    ALMOST = "almost_fulfilled"
    FULFILLED = "fulfilled"


class Role(str, Enum):
    DONOR = "donor"            # owner of the contribution
    REQUESTER = "requester"    # owner of the request
    HOSPITAL = "hospital"      # staff of the request's hospital
    ADMIN = "admin"
    SYSTEM = "system"


S, R = ContributionStatus, Role
# (from, to) -> roles allowed to make that move
TRANSITIONS: dict[tuple[ContributionStatus, ContributionStatus], set[Role]] = {
    (S.PENDING, S.CONFIRMED): {R.REQUESTER, R.HOSPITAL, R.ADMIN},
    (S.PENDING, S.REJECTED): {R.REQUESTER, R.HOSPITAL, R.ADMIN},
    (S.PENDING, S.CANCELLED): {R.DONOR, R.ADMIN, R.SYSTEM},
    (S.CONFIRMED, S.CANCELLED): {R.DONOR, R.ADMIN, R.SYSTEM},
    (S.CONFIRMED, S.COMPLETED): {R.REQUESTER, R.HOSPITAL, R.ADMIN},
    (S.PENDING, S.EXPIRED): {R.SYSTEM},
}


@dataclass(frozen=True)
class ContributionPolicy:
    max_units_per_contribution: int = 2     # donor + one companion; configurable
    pending_hold: timedelta = timedelta(minutes=90)
    almost_share: float = 0.2               # "almost" when ≤20% (min 1 bag) is still needed


class ContributionError(Exception):
    """Domain error with a translation-ready code and optional data for the UI."""

    def __init__(self, code: str, **data):
        super().__init__(code)
        self.code = code
        self.data = data


def check_transition(old: ContributionStatus, new: ContributionStatus, role: Role) -> None:
    allowed = TRANSITIONS.get((old, new))
    if allowed is None:
        raise ContributionError("CONTRIB_INVALID_TRANSITION", old=old.value, new=new.value)
    if role not in allowed:
        raise ContributionError("CONTRIB_FORBIDDEN", role=role.value)


@dataclass(frozen=True)
class Progress:
    required: int
    confirmed: int            # confirmed + completed
    pending: int
    completed: int
    remaining: int            # still needed, confirmed-based
    open_capacity: int        # still committable by new donors
    active_donors: int
    status: FulfillmentStatus

    def as_dict(self) -> dict:
        d = self.__dict__.copy()
        d["status"] = self.status.value
        return d


def fulfillment_status(required: int, confirmed: int, policy: ContributionPolicy = ContributionPolicy()) -> FulfillmentStatus:
    if confirmed >= required:
        return FulfillmentStatus.FULFILLED
    if confirmed == 0:
        return FulfillmentStatus.LOOKING
    almost_limit = max(1, math.floor(required * policy.almost_share))
    return FulfillmentStatus.ALMOST if required - confirmed <= almost_limit else FulfillmentStatus.PARTIAL


def compute_progress(required: int, rows: list[tuple[str, int]], policy: ContributionPolicy = ContributionPolicy()) -> Progress:
    """rows = [(status, units), ...] for one request. Source of truth for every view."""
    confirmed = pending = completed = donors = 0
    for status, units in rows:
        st = ContributionStatus(status)
        if st in COUNTS_AS_CONFIRMED:
            confirmed += units
        if st is ContributionStatus.COMPLETED:
            completed += units
        if st is ContributionStatus.PENDING:
            pending += units
        if st in ACTIVE or st is ContributionStatus.COMPLETED:
            donors += 1
    return Progress(
        required=required,
        confirmed=confirmed,
        pending=pending,
        completed=completed,
        remaining=max(0, required - confirmed),
        open_capacity=max(0, required - confirmed - pending),
        active_donors=donors,
        status=fulfillment_status(required, confirmed, policy),
    )


def validate_units(units: object, policy: ContributionPolicy = ContributionPolicy()) -> int:
    if isinstance(units, bool) or not isinstance(units, int):
        raise ContributionError("CONTRIB_UNITS_NOT_INTEGER")
    if units < 1:
        raise ContributionError("CONTRIB_UNITS_TOO_LOW")
    if units > policy.max_units_per_contribution:
        raise ContributionError("CONTRIB_UNITS_ABOVE_DONOR_MAX", max=policy.max_units_per_contribution)
    return units


def fit_to_capacity(requested: int, open_capacity: int, allow_adjust: bool) -> int:
    """Policy when a donor asks for more than is left: refuse with the available
    amount so the UI can offer it; commit the smaller amount only if the donor
    already agreed to adjust (allow_adjust=True)."""
    if open_capacity <= 0:
        raise ContributionError("CONTRIB_REQUEST_FULLY_COMMITTED")
    if requested <= open_capacity:
        return requested
    if allow_adjust:
        return open_capacity
    raise ContributionError("CONTRIB_EXCEEDS_REMAINING", available=open_capacity, requested=requested)


def hold_expired(created_at: datetime, now: datetime, policy: ContributionPolicy = ContributionPolicy()) -> bool:
    return now - created_at >= policy.pending_hold
