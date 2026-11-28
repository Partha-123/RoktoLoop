"""Multi-donor contributions on the app database (SQLAlchemy).

Same rules as roktoloop_core.contributions (tested in tests/test_contributions.py
against the reference SQLite store). Every command:
  1. locks the request row (SELECT ... FOR UPDATE; BEGIN IMMEDIATE on SQLite)
  2. expires stale pending holds
  3. recomputes totals from contribution rows (never from client input)
  4. validates, writes, audits, queues notifications
  5. stores counters + request status, all in one commit.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from roktoloop_core.blood import EligibilityRules
from roktoloop_core.contributions import (
    ACTIVE, ContributionError, ContributionPolicy, ContributionStatus as CS, FulfillmentStatus, Progress, Role,
    TRANSITIONS, check_transition, compute_progress, fit_to_capacity, hold_expired, validate_units,
)
from roktoloop_core.policy_types import RequestStatus

from ..models import BloodRequest, Contribution, ContributionEvent, DonorAlert, DonorProfile, User
from .notify import notify

OPEN = {RequestStatus.OPEN.value, RequestStatus.PARTIALLY_MATCHED.value, RequestStatus.MATCHED.value,
        RequestStatus.ESCALATED.value}
CLOSED = {RequestStatus.CANCELLED.value, RequestStatus.EXPIRED.value, RequestStatus.COMPLETED.value}
PENDING_ALERT_STATES = ("sent", "delivered", "viewed", "interested")


def lock_request(db: Session, request_id: str) -> BloodRequest:
    req = db.scalar(select(BloodRequest).where(BloodRequest.id == request_id).with_for_update())
    if req is None:
        raise ContributionError("REQUEST_NOT_FOUND")
    return req


def rows_of(db: Session, request_id: str) -> list[tuple[str, int]]:
    return [(s, u) for s, u in db.execute(select(Contribution.status, Contribution.units)
                                          .where(Contribution.request_id == request_id))]


def progress_of(db: Session, req: BloodRequest, policy: ContributionPolicy) -> Progress:
    return compute_progress(req.required_units, rows_of(db, req.id), policy)


def audit(db: Session, req_id: str, actor: str, role: Role, action: str, now: datetime, **kw) -> None:
    db.add(ContributionEvent(request_id=req_id, actor_id=actor, actor_role=role.value, action=action, at=now, **kw))


def withdraw_alerts(db: Session, request_id: str) -> None:
    db.execute(update(DonorAlert).where(DonorAlert.request_id == request_id,
                                        DonorAlert.state.in_(PENDING_ALERT_STATES)).values(state="withdrawn"))


def counts(p: Progress) -> dict:
    return {"required": p.required, "confirmed": p.confirmed, "pending": p.pending, "remaining": p.remaining}


class ContributionService:
    def __init__(self, db: Session, policy: ContributionPolicy, eligibility: EligibilityRules):
        self.db, self.policy, self.eligibility = db, policy, eligibility

    # -------------------------------------------------------------- internals
    def expire_holds(self, req: BloodRequest, now: datetime) -> None:
        for c in self.db.scalars(select(Contribution).where(Contribution.request_id == req.id,
                                                            Contribution.status == "pending")):
            if hold_expired(c.created_at, now, self.policy):
                c.status, c.status_reason, c.updated_at = "expired", "hold_timeout", now
                audit(self.db, req.id, "system", Role.SYSTEM, "expire_hold", now, contribution_id=c.id,
                      from_status="pending", to_status="expired")
                notify(self.db, c.donor_id, "CONTRIBUTION_EXPIRED", req.id, units=c.units)
        self.db.flush()

    def apply_progress(self, req: BloodRequest, now: datetime) -> Progress:
        self.db.flush()
        p = progress_of(self.db, req, self.policy)
        old = FulfillmentStatus(req.fulfillment_status)
        if req.status in OPEN:
            if p.completed >= p.required:
                req.status, req.closed_at = RequestStatus.COMPLETED.value, now
            elif p.status is FulfillmentStatus.FULFILLED:
                req.status = RequestStatus.MATCHED.value
            elif req.status == RequestStatus.ESCALATED.value and p.open_capacity == 0:
                pass
            elif p.confirmed > 0:
                req.status = RequestStatus.PARTIALLY_MATCHED.value
            else:
                req.status = RequestStatus.OPEN.value if req.status != RequestStatus.ESCALATED.value else req.status
        req.confirmed_units, req.pending_units, req.completed_units = p.confirmed, p.pending, p.completed
        req.fulfillment_status, req.updated_at = p.status.value, now
        if p.status is not old:
            audit(self.db, req.id, "system", Role.SYSTEM, "fulfillment_change", now,
                  from_status=old.value, to_status=p.status.value)
            if p.status is FulfillmentStatus.FULFILLED:
                withdraw_alerts(self.db, req.id)
                req.next_check_at = None
                notify(self.db, req.requester_id, "REQUEST_FULFILLED", req.id, **counts(p))
                for (donor_id,) in self.db.execute(select(Contribution.donor_id).where(
                        Contribution.request_id == req.id, Contribution.status.in_(("pending", "confirmed")))):
                    notify(self.db, donor_id, "REQUEST_FULFILLED", req.id, **counts(p))
            elif old is FulfillmentStatus.FULFILLED:
                req.next_check_at = now  # QDPA resumes on the next worker tick
                notify(self.db, req.requester_id, "REQUEST_NEEDS_DONORS", req.id, **counts(p))
            elif p.status is FulfillmentStatus.ALMOST:
                notify(self.db, req.requester_id, "REQUEST_ALMOST_FULFILLED", req.id, **counts(p))
            elif p.status is FulfillmentStatus.PARTIAL and old is FulfillmentStatus.LOOKING:
                notify(self.db, req.requester_id, "REQUEST_PARTIALLY_FULFILLED", req.id, **counts(p))
        if p.open_capacity > 0 and req.status in OPEN and req.next_check_at is None \
                and p.status is not FulfillmentStatus.FULFILLED:
            req.next_check_at = now   # a hold was released: let QDPA look again
        self.db.flush()
        return p

    def _request_open(self, req: BloodRequest, now: datetime) -> None:
        if req.status == RequestStatus.CANCELLED.value:
            raise ContributionError("REQUEST_CANCELLED")
        if req.status in CLOSED or now >= req.deadline:
            raise ContributionError("REQUEST_CLOSED")

    def _authorize(self, role: Role, actor: User, con: Contribution, req: BloodRequest) -> None:
        ok = {Role.DONOR: con.donor_id == actor.id,
              Role.REQUESTER: req.requester_id == actor.id,
              Role.HOSPITAL: actor.role == "hospital_staff" and actor.hospital_id == req.hospital_id,
              Role.ADMIN: actor.role == "admin",
              Role.SYSTEM: False}[role]
        if not ok:
            raise ContributionError("CONTRIB_FORBIDDEN", role=role.value)

    # -------------------------------------------------------------- commands
    def submit(self, *, request_id: str, donor: User, units: object, now: datetime, allow_adjust: bool = False) -> dict:
        units = validate_units(units, self.policy)
        req = lock_request(self.db, request_id)
        self._request_open(req, now)
        if donor.id == req.requester_id:
            raise ContributionError("CONTRIB_OWN_REQUEST")
        prof = self.db.get(DonorProfile, donor.id)
        if prof is None:
            raise ContributionError("CONTRIB_NO_DONOR_PROFILE")
        from . import eligibility as elig
        if prof.blood_group not in elig.donor_groups_for(self.db, req.blood_group, req.product_type):
            raise ContributionError("CONTRIB_INCOMPATIBLE_GROUP")
        ok, why, st = elig.check_donor(self.db, prof, req.product_type, now)
        if why == "PRODUCT_NOT_OPTED_IN":
            raise ContributionError("CONTRIB_PRODUCT_NOT_OPTED_IN", product=req.product_type)
        if not ok:  # cooldown: also blocks pledges through a direct link
            raise ContributionError("CONTRIB_DONOR_IN_COOLDOWN", product=req.product_type,
                                    next_date=st.next_eligible.isoformat() if st.next_eligible else None,
                                    days_left=st.days_left)
        if self.db.scalar(select(Contribution.id).where(Contribution.request_id == req.id,
                                                        Contribution.donor_id == donor.id,
                                                        Contribution.status.in_(("pending", "confirmed")))):
            raise ContributionError("CONTRIB_DUPLICATE")
        self.expire_holds(req, now)
        p = progress_of(self.db, req, self.policy)
        if p.status is FulfillmentStatus.FULFILLED:
            raise ContributionError("CONTRIB_REQUEST_FULFILLED")
        final = fit_to_capacity(units, p.open_capacity, allow_adjust)
        con = Contribution(request_id=req.id, donor_id=donor.id, units=final, status="pending",
                           created_at=now, updated_at=now)
        self.db.add(con)
        try:
            self.db.flush()
        except IntegrityError as e:
            raise ContributionError("CONTRIB_DUPLICATE") from e
        self.db.execute(update(DonorAlert).where(DonorAlert.request_id == req.id, DonorAlert.donor_id == donor.id)
                        .values(state="can_donate", responded_at=now))
        prof.past_positive += 1
        audit(self.db, req.id, donor.id, Role.DONOR, "submit", now, contribution_id=con.id, to_status="pending",
              units_after=final, note="adjusted" if final != units else None)
        notify(self.db, req.requester_id, "CONTRIBUTION_SUBMITTED", req.id, units=final,
               donor=donor.full_name.split()[0])
        prog = self.apply_progress(req, now)
        return {"contribution_id": con.id, "units": final, "adjusted": final != units, "progress": prog.as_dict()}

    def transition(self, *, contribution_id: str, actor: User, role: Role, to: CS, now: datetime,
                   reason: str | None = None) -> dict:
        con = self.db.get(Contribution, contribution_id)
        if con is None:
            raise ContributionError("CONTRIB_NOT_FOUND")
        req = lock_request(self.db, con.request_id)
        self._authorize(role, actor, con, req)
        self.expire_holds(req, now)
        self.db.refresh(con)
        old = CS(con.status)
        check_transition(old, to, role)
        if to is CS.CONFIRMED:
            self._request_open(req, now)
        con.status, con.status_reason, con.updated_at = to.value, reason, now
        if to is CS.CONFIRMED:
            con.confirmed_at = now
        elif to is CS.COMPLETED:
            con.completed_at = now  # the donation record (and badges) are written below
        elif to in (CS.CANCELLED, CS.REJECTED):
            con.cancelled_at = now
        audit(self.db, req.id, actor.id, role, f"to_{to.value}", now, contribution_id=con.id,
              from_status=old.value, to_status=to.value, units_before=con.units, units_after=con.units, note=reason)
        target = {CS.CONFIRMED: con.donor_id, CS.REJECTED: con.donor_id, CS.COMPLETED: con.donor_id,
                  CS.CANCELLED: req.requester_id if role is Role.DONOR else con.donor_id}.get(to)
        if target:
            notify(self.db, target, f"CONTRIBUTION_{to.value.upper()}", req.id, units=con.units)
        if to is CS.COMPLETED:
            # Completed by requester / hospital / admin only (TRANSITIONS), so the
            # record is verified unless it collides with another recent donation.
            from .donations import record_from_contribution
            record_from_contribution(self.db, con, req, actor, now)
        return {"status": to.value, "progress": self.apply_progress(req, now).as_dict()}

    def change_units(self, *, contribution_id: str, donor: User, units: object, now: datetime) -> dict:
        units = validate_units(units, self.policy)
        con = self.db.get(Contribution, contribution_id)
        if con is None:
            raise ContributionError("CONTRIB_NOT_FOUND")
        req = lock_request(self.db, con.request_id)
        if con.donor_id != donor.id:
            raise ContributionError("CONTRIB_FORBIDDEN", role="donor")
        self.expire_holds(req, now)
        self.db.refresh(con)
        st = CS(con.status)
        if st not in ACTIVE:
            raise ContributionError("CONTRIB_NOT_ACTIVE")
        self._request_open(req, now)
        delta = units - con.units
        if delta > 0:
            if st is CS.CONFIRMED:
                raise ContributionError("CONTRIB_CONFIRMED_CANNOT_INCREASE")
            p = progress_of(self.db, req, self.policy)
            if delta > p.open_capacity:
                raise ContributionError("CONTRIB_EXCEEDS_REMAINING", available=con.units + p.open_capacity,
                                        requested=units)
        before = con.units
        con.units, con.updated_at = units, now
        audit(self.db, req.id, donor.id, Role.DONOR, "change_units", now, contribution_id=con.id,
              from_status=st.value, to_status=st.value, units_before=before, units_after=units)
        if delta:
            notify(self.db, req.requester_id, "CONTRIBUTION_CHANGED", req.id, units=units, before=before)
        return {"units": units, "progress": self.apply_progress(req, now).as_dict()}

    def close_request(self, *, request_id: str, actor: User | None, role: Role, now: datetime, cancel: bool) -> dict:
        req = lock_request(self.db, request_id)
        actor_id = actor.id if actor else "system"
        if cancel and not ((role is Role.REQUESTER and actor and req.requester_id == actor.id)
                           or (role is Role.ADMIN and actor and actor.role == "admin")):
            raise ContributionError("CONTRIB_FORBIDDEN", role=role.value)
        if req.status in CLOSED:
            return {"status": req.status}
        new = RequestStatus.CANCELLED if cancel else RequestStatus.EXPIRED
        end = CS.CANCELLED if cancel else CS.EXPIRED
        for con in self.db.scalars(select(Contribution).where(Contribution.request_id == req.id,
                                                              Contribution.status.in_(("pending", "confirmed")))):
            if con.status == "confirmed" and not cancel:
                continue
            old = con.status
            con.status, con.status_reason, con.updated_at = end.value, "request_" + new.value, now
            if cancel:
                con.cancelled_at = now
            audit(self.db, req.id, actor_id, role, "request_closed", now, contribution_id=con.id,
                  from_status=old, to_status=end.value)
            notify(self.db, con.donor_id, "REQUEST_" + new.value.upper(), req.id)
        withdraw_alerts(self.db, req.id)
        req.status, req.closed_at, req.next_check_at = new.value, now, None
        audit(self.db, req.id, actor_id, role, "request_" + new.value, now)
        return {"status": new.value, "progress": self.apply_progress(req, now).as_dict()}

    def recalculate(self, *, request_id: str, admin: User, now: datetime) -> dict:
        req = lock_request(self.db, request_id)
        before = (req.confirmed_units, req.pending_units, req.completed_units)
        self.expire_holds(req, now)
        p = self.apply_progress(req, now)
        after = (p.confirmed, p.pending, p.completed)
        if before != after:
            audit(self.db, req.id, admin.id, Role.ADMIN, "recalculate", now, note=f"{before}->{after}")
        return {"drift": before != after, "progress": p.as_dict()}

    # -------------------------------------------------------------- reads
    def donor_actions(self, status: str) -> list[str]:
        st = CS(status)
        acts = sorted(to.value for (fr, to), roles in TRANSITIONS.items() if fr is st and Role.DONOR in roles)
        if st in ACTIVE:
            acts.append("change_units")
        return acts
