"""Contribution persistence + service (transactional, concurrency-safe).

Runs on SQLite here (stdlib, used for tests and the local demo) with the same
schema as `migrations/0002_contributions.sql` for PostgreSQL.

Concurrency model: every write that can change a request's totals runs inside
ONE transaction that first takes an exclusive lock on that request:
  * SQLite:      BEGIN IMMEDIATE (database-level write lock)
  * PostgreSQL:  SELECT ... FROM blood_requests WHERE id = %s FOR UPDATE
Inside the lock the service expires stale holds, recomputes totals from the
contribution rows (never from client input), validates capacity, writes, and
stores denormalised counters, audit rows and notification-outbox rows in the
same commit. A partial unique index (one active contribution per donor per
request) and CHECK constraints are the database-level backstop.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator

from .blood import EligibilityRules, check_eligibility, compatible_donor_groups
from .contributions import (
    ACTIVE,
    ContributionError,
    ContributionPolicy,
    ContributionStatus,
    FulfillmentStatus,
    Progress,
    Role,
    TRANSITIONS,
    check_transition,
    compute_progress,
    fit_to_capacity,
    hold_expired,
    validate_units,
)
from .policy_types import RequestStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS donors (
  id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  phone TEXT NOT NULL,
  blood_group TEXT NOT NULL CHECK (blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
  last_donation TEXT
);
CREATE TABLE IF NOT EXISTS blood_requests (
  id TEXT PRIMARY KEY,
  requester_id TEXT NOT NULL,
  hospital_id TEXT NOT NULL,
  blood_group TEXT NOT NULL,
  required_units INTEGER NOT NULL CHECK (required_units BETWEEN 1 AND 10),
  urgency TEXT NOT NULL DEFAULT 'normal',
  deadline TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  confirmed_units INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_units >= 0),
  pending_units INTEGER NOT NULL DEFAULT 0 CHECK (pending_units >= 0),
  completed_units INTEGER NOT NULL DEFAULT 0 CHECK (completed_units >= 0),
  fulfillment_status TEXT NOT NULL DEFAULT 'looking_for_donors',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CHECK (confirmed_units + pending_units <= required_units)
);
CREATE TABLE IF NOT EXISTS contributions (
  id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL REFERENCES blood_requests(id),
  donor_id TEXT NOT NULL REFERENCES donors(id),
  units INTEGER NOT NULL CHECK (units >= 1 AND units <= 10),
  status TEXT NOT NULL CHECK (status IN ('pending','confirmed','completed','cancelled','rejected','expired')),
  status_reason TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  confirmed_at TEXT,
  cancelled_at TEXT,
  completed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_contribution
  ON contributions(request_id, donor_id) WHERE status IN ('pending','confirmed');
CREATE INDEX IF NOT EXISTS ix_contrib_request_status ON contributions(request_id, status);
CREATE INDEX IF NOT EXISTS ix_contrib_donor_created ON contributions(donor_id, created_at);
CREATE TABLE IF NOT EXISTS contribution_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contribution_id TEXT,
  request_id TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  actor_role TEXT NOT NULL,
  action TEXT NOT NULL,
  from_status TEXT,
  to_status TEXT,
  units_before INTEGER,
  units_after INTEGER,
  note TEXT,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_request ON contribution_events(request_id, at);
CREATE TABLE IF NOT EXISTS donor_alerts (
  request_id TEXT NOT NULL,
  donor_id TEXT NOT NULL,
  state TEXT NOT NULL,
  sent_at TEXT NOT NULL,
  PRIMARY KEY (request_id, donor_id)
);
CREATE TABLE IF NOT EXISTS notification_outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  recipient_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  request_id TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL,
  sent_at TEXT
);
"""

OPEN_REQUEST_STATUSES = {RequestStatus.OPEN.value, RequestStatus.PARTIALLY_MATCHED.value,
                         RequestStatus.MATCHED.value, RequestStatus.ESCALATED.value}
PENDING_ALERT_STATES = ("sent", "delivered", "viewed", "interested")


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


class Store:
    def __init__(self, path: str, policy: ContributionPolicy = ContributionPolicy(),
                 eligibility: EligibilityRules = EligibilityRules()):
        self.path = path
        self.policy = policy
        self.eligibility = eligibility
        with self.connect() as c:
            c.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA journal_mode = WAL")
        return c

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        c = self.connect()
        try:
            c.execute("BEGIN IMMEDIATE")  # Postgres: BEGIN + SELECT ... FOR UPDATE on the request
            yield c
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise
        finally:
            c.close()

    # ------------------------------------------------------------ seed helpers
    def add_donor(self, id: str, name: str, phone: str, group: str, last_donation: datetime | None = None) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO donors VALUES (?,?,?,?,?)",
                      (id, name, phone, group, _iso(last_donation) if last_donation else None))

    def add_request(self, *, id: str, requester_id: str, hospital_id: str, group: str, units: int,
                    deadline: datetime, now: datetime, urgency: str = "urgent") -> None:
        with self.tx() as c:
            c.execute("""INSERT INTO blood_requests (id, requester_id, hospital_id, blood_group, required_units,
                         urgency, deadline, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                      (id, requester_id, hospital_id, group, units, urgency, _iso(deadline), _iso(now), _iso(now)))

    def record_alert(self, request_id: str, donor_id: str, now: datetime, state: str = "sent") -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO donor_alerts VALUES (?,?,?,?)", (request_id, donor_id, state, _iso(now)))

    # ------------------------------------------------------------ internals
    def _lock_request(self, c: sqlite3.Connection, request_id: str) -> sqlite3.Row:
        # SQLite: already exclusive via BEGIN IMMEDIATE. Postgres: add FOR UPDATE.
        row = c.execute("SELECT * FROM blood_requests WHERE id = ?", (request_id,)).fetchone()
        if row is None:
            raise ContributionError("REQUEST_NOT_FOUND")
        return row

    def _rows(self, c, request_id: str) -> list[tuple[str, int]]:
        return [(r["status"], r["units"]) for r in
                c.execute("SELECT status, units FROM contributions WHERE request_id = ?", (request_id,))]

    def _audit(self, c, *, request_id, contribution_id, actor_id, role: Role, action, from_s=None, to_s=None,
               units_before=None, units_after=None, note=None, now: datetime):
        c.execute("""INSERT INTO contribution_events (contribution_id, request_id, actor_id, actor_role, action,
                     from_status, to_status, units_before, units_after, note, at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                  (contribution_id, request_id, actor_id, role.value, action, from_s, to_s,
                   units_before, units_after, note, _iso(now)))

    def _notify(self, c, recipient_id: str, kind: str, request_id: str, now: datetime, **payload):
        dup = c.execute("""SELECT 1 FROM notification_outbox WHERE recipient_id=? AND kind=? AND request_id=?
                           AND created_at=? AND payload=?""",
                        (recipient_id, kind, request_id, _iso(now), json.dumps(payload, sort_keys=True))).fetchone()
        if not dup:  # never queue the same message twice in one moment
            c.execute("INSERT INTO notification_outbox (recipient_id, kind, request_id, payload, created_at) VALUES (?,?,?,?,?)",
                      (recipient_id, kind, request_id, json.dumps(payload, sort_keys=True), _iso(now)))

    def _expire_holds(self, c, req: sqlite3.Row, now: datetime) -> None:
        for r in c.execute("SELECT * FROM contributions WHERE request_id=? AND status='pending'", (req["id"],)).fetchall():
            if hold_expired(_dt(r["created_at"]), now, self.policy):
                c.execute("UPDATE contributions SET status='expired', status_reason='hold_timeout', updated_at=? WHERE id=?",
                          (_iso(now), r["id"]))
                self._audit(c, request_id=req["id"], contribution_id=r["id"], actor_id="system", role=Role.SYSTEM,
                            action="expire_hold", from_s="pending", to_s="expired", now=now)
                self._notify(c, r["donor_id"], "CONTRIBUTION_EXPIRED", req["id"], now, units=r["units"])

    def _apply_progress(self, c, req: sqlite3.Row, now: datetime) -> Progress:
        """Recompute from rows, store counters, move request status, emit
        status-change notifications only when the fulfilment level changes."""
        p = compute_progress(req["required_units"], self._rows(c, req["id"]), self.policy)
        old_f = FulfillmentStatus(req["fulfillment_status"])
        status = req["status"]
        if status in OPEN_REQUEST_STATUSES:
            if p.completed >= p.required:
                status = RequestStatus.COMPLETED.value
            elif p.status is FulfillmentStatus.FULFILLED:
                status = RequestStatus.MATCHED.value
            elif status == RequestStatus.ESCALATED.value:
                pass
            elif p.confirmed > 0:
                status = RequestStatus.PARTIALLY_MATCHED.value
            else:
                status = RequestStatus.OPEN.value
        c.execute("""UPDATE blood_requests SET confirmed_units=?, pending_units=?, completed_units=?,
                     fulfillment_status=?, status=?, updated_at=? WHERE id=?""",
                  (p.confirmed, p.pending, p.completed, p.status.value, status, _iso(now), req["id"]))

        if p.status is not old_f:
            self._audit(c, request_id=req["id"], contribution_id=None, actor_id="system", role=Role.SYSTEM,
                        action="fulfillment_change", from_s=old_f.value, to_s=p.status.value, now=now)
            if p.status is FulfillmentStatus.FULFILLED:
                # stop QDPA: withdraw every unanswered alert for this request
                c.execute(f"UPDATE donor_alerts SET state='withdrawn' WHERE request_id=? AND state IN "
                          f"({','.join('?' * len(PENDING_ALERT_STATES))})", (req["id"], *PENDING_ALERT_STATES))
                self._notify(c, req["requester_id"], "REQUEST_FULFILLED", req["id"], now, **_counts(p))
                for r in c.execute("SELECT donor_id FROM contributions WHERE request_id=? AND status IN ('pending','confirmed')",
                                   (req["id"],)).fetchall():
                    self._notify(c, r["donor_id"], "REQUEST_FULFILLED", req["id"], now, **_counts(p))
            elif old_f is FulfillmentStatus.FULFILLED:
                self._notify(c, req["requester_id"], "REQUEST_NEEDS_DONORS", req["id"], now, **_counts(p))
            elif p.status is FulfillmentStatus.ALMOST:
                self._notify(c, req["requester_id"], "REQUEST_ALMOST_FULFILLED", req["id"], now, **_counts(p))
            elif p.status is FulfillmentStatus.PARTIAL and old_f is FulfillmentStatus.LOOKING:
                self._notify(c, req["requester_id"], "REQUEST_PARTIALLY_FULFILLED", req["id"], now, **_counts(p))
        return p

    def _request_open(self, req: sqlite3.Row, now: datetime) -> None:
        if req["status"] == RequestStatus.CANCELLED.value:
            raise ContributionError("REQUEST_CANCELLED")
        if req["status"] in (RequestStatus.EXPIRED.value, RequestStatus.COMPLETED.value) or now >= _dt(req["deadline"]):
            raise ContributionError("REQUEST_CLOSED")

    # ------------------------------------------------------------ commands
    def submit(self, *, request_id: str, donor_id: str, units: object, now: datetime,
               allow_adjust: bool = False) -> dict:
        units = validate_units(units, self.policy)
        with self.tx() as c:
            req = self._lock_request(c, request_id)
            self._request_open(req, now)
            donor = c.execute("SELECT * FROM donors WHERE id=?", (donor_id,)).fetchone()
            if donor is None:
                raise ContributionError("DONOR_NOT_FOUND")
            if donor_id == req["requester_id"]:
                raise ContributionError("CONTRIB_OWN_REQUEST")
            if donor["blood_group"] not in compatible_donor_groups(req["blood_group"]):
                raise ContributionError("CONTRIB_INCOMPATIBLE_GROUP")
            elig = check_eligibility(today=now.date(), last_donation=_dt(donor["last_donation"]).date()
                                     if donor["last_donation"] else None, birth_date=None, rules=self.eligibility)
            if not elig.eligible:
                raise ContributionError("CONTRIB_DONOR_NOT_ELIGIBLE", reasons=list(elig.reasons))
            if c.execute("SELECT 1 FROM contributions WHERE request_id=? AND donor_id=? AND status IN ('pending','confirmed')",
                         (request_id, donor_id)).fetchone():
                raise ContributionError("CONTRIB_DUPLICATE")

            self._expire_holds(c, req, now)
            p = compute_progress(req["required_units"], self._rows(c, request_id), self.policy)
            if p.status is FulfillmentStatus.FULFILLED:
                raise ContributionError("CONTRIB_REQUEST_FULFILLED")
            final_units = fit_to_capacity(units, p.open_capacity, allow_adjust)

            cid = str(uuid.uuid4())
            try:
                c.execute("""INSERT INTO contributions (id, request_id, donor_id, units, status, created_at, updated_at)
                             VALUES (?,?,?,?, 'pending', ?, ?)""", (cid, request_id, donor_id, final_units, _iso(now), _iso(now)))
            except sqlite3.IntegrityError as e:  # unique-index backstop
                raise ContributionError("CONTRIB_DUPLICATE") from e
            c.execute("UPDATE donor_alerts SET state='can_donate' WHERE request_id=? AND donor_id=?", (request_id, donor_id))
            self._audit(c, request_id=request_id, contribution_id=cid, actor_id=donor_id, role=Role.DONOR,
                        action="submit", to_s="pending", units_after=final_units,
                        note="adjusted" if final_units != units else None, now=now)
            self._notify(c, req["requester_id"], "CONTRIBUTION_SUBMITTED", request_id, now,
                         units=final_units, donor=donor["display_name"])
            prog = self._apply_progress(c, req, now)
            return {"contribution_id": cid, "units": final_units, "adjusted": final_units != units,
                    "progress": prog.as_dict()}

    def transition(self, *, contribution_id: str, actor_id: str, role: Role, to: ContributionStatus,
                   now: datetime, reason: str | None = None, actor_hospital_id: str | None = None) -> dict:
        with self.tx() as c:
            con = c.execute("SELECT * FROM contributions WHERE id=?", (contribution_id,)).fetchone()
            if con is None:
                raise ContributionError("CONTRIB_NOT_FOUND")
            req = self._lock_request(c, con["request_id"])
            self._authorize(role, actor_id, actor_hospital_id, con, req)
            self._expire_holds(c, req, now)
            con = c.execute("SELECT * FROM contributions WHERE id=?", (contribution_id,)).fetchone()
            old = ContributionStatus(con["status"])
            check_transition(old, to, role)
            if to is ContributionStatus.CONFIRMED:
                self._request_open(req, now)
            stamp = {ContributionStatus.CONFIRMED: "confirmed_at", ContributionStatus.COMPLETED: "completed_at",
                     ContributionStatus.CANCELLED: "cancelled_at", ContributionStatus.REJECTED: "cancelled_at"}.get(to)
            sets = "status=?, status_reason=?, updated_at=?" + (f", {stamp}=?" if stamp else "")
            args = [to.value, reason, _iso(now)] + ([_iso(now)] if stamp else []) + [contribution_id]
            c.execute(f"UPDATE contributions SET {sets} WHERE id=?", args)
            self._audit(c, request_id=req["id"], contribution_id=contribution_id, actor_id=actor_id, role=role,
                        action=f"to_{to.value}", from_s=old.value, to_s=to.value, units_before=con["units"],
                        units_after=con["units"], note=reason, now=now)
            kind = {ContributionStatus.CONFIRMED: ("CONTRIBUTION_CONFIRMED", con["donor_id"]),
                    ContributionStatus.REJECTED: ("CONTRIBUTION_REJECTED", con["donor_id"]),
                    ContributionStatus.COMPLETED: ("CONTRIBUTION_COMPLETED", con["donor_id"]),
                    ContributionStatus.CANCELLED: ("CONTRIBUTION_CANCELLED",
                                                   req["requester_id"] if role is Role.DONOR else con["donor_id"])}.get(to)
            if kind:
                self._notify(c, kind[1], kind[0], req["id"], now, units=con["units"])
            if to is ContributionStatus.COMPLETED:
                c.execute("UPDATE donors SET last_donation=? WHERE id=?", (_iso(now), con["donor_id"]))
            return {"status": to.value, "progress": self._apply_progress(c, req, now).as_dict()}

    def change_units(self, *, contribution_id: str, donor_id: str, units: object, now: datetime) -> dict:
        """Donor edits their own active commitment. Increases are re-validated
        against capacity; a confirmed contribution can only be reduced."""
        units = validate_units(units, self.policy)
        with self.tx() as c:
            con = c.execute("SELECT * FROM contributions WHERE id=?", (contribution_id,)).fetchone()
            if con is None:
                raise ContributionError("CONTRIB_NOT_FOUND")
            req = self._lock_request(c, con["request_id"])
            if con["donor_id"] != donor_id:
                raise ContributionError("CONTRIB_FORBIDDEN", role="donor")
            self._expire_holds(c, req, now)
            con = c.execute("SELECT * FROM contributions WHERE id=?", (contribution_id,)).fetchone()
            st = ContributionStatus(con["status"])
            if st not in ACTIVE:
                raise ContributionError("CONTRIB_NOT_ACTIVE")
            self._request_open(req, now)
            delta = units - con["units"]
            if delta > 0:
                if st is ContributionStatus.CONFIRMED:
                    raise ContributionError("CONTRIB_CONFIRMED_CANNOT_INCREASE")
                p = compute_progress(req["required_units"], self._rows(c, req["id"]), self.policy)
                if delta > p.open_capacity:
                    raise ContributionError("CONTRIB_EXCEEDS_REMAINING", available=con["units"] + p.open_capacity,
                                            requested=units)
            c.execute("UPDATE contributions SET units=?, updated_at=? WHERE id=?", (units, _iso(now), contribution_id))
            self._audit(c, request_id=req["id"], contribution_id=contribution_id, actor_id=donor_id, role=Role.DONOR,
                        action="change_units", from_s=st.value, to_s=st.value, units_before=con["units"],
                        units_after=units, now=now)
            if delta:
                self._notify(c, req["requester_id"], "CONTRIBUTION_CHANGED", req["id"], now, units=units, before=con["units"])
            return {"units": units, "progress": self._apply_progress(c, req, now).as_dict()}

    def close_request(self, *, request_id: str, actor_id: str, role: Role, now: datetime, cancel: bool) -> dict:
        """Requester/admin cancels, or the system expires at deadline. Pending
        holds end; confirmed/completed history is preserved."""
        with self.tx() as c:
            req = self._lock_request(c, request_id)
            if cancel and role not in (Role.REQUESTER, Role.ADMIN):
                raise ContributionError("CONTRIB_FORBIDDEN", role=role.value)
            if cancel and role is Role.REQUESTER and req["requester_id"] != actor_id:
                raise ContributionError("CONTRIB_FORBIDDEN", role=role.value)
            if req["status"] in (RequestStatus.CANCELLED.value, RequestStatus.EXPIRED.value, RequestStatus.COMPLETED.value):
                return {"status": req["status"]}
            new_status = RequestStatus.CANCELLED if cancel else RequestStatus.EXPIRED
            end = ContributionStatus.CANCELLED if cancel else ContributionStatus.EXPIRED
            active = c.execute("SELECT * FROM contributions WHERE request_id=? AND status IN ('pending','confirmed')",
                               (request_id,)).fetchall()
            for con in active:
                if con["status"] == "confirmed" and not cancel:
                    continue  # expiry keeps confirmed commitments; hospital can still mark them completed
                c.execute(f"UPDATE contributions SET status=?, status_reason=?, updated_at=?"
                          f"{', cancelled_at=?' if cancel else ''} WHERE id=?",
                          [end.value, "request_" + new_status.value, _iso(now)] + ([_iso(now)] if cancel else []) + [con["id"]])
                self._audit(c, request_id=request_id, contribution_id=con["id"], actor_id=actor_id, role=role,
                            action="request_closed", from_s=con["status"], to_s=end.value, now=now)
                self._notify(c, con["donor_id"], "REQUEST_" + new_status.value.upper(), request_id, now)
            c.execute(f"UPDATE donor_alerts SET state='withdrawn' WHERE request_id=? AND state IN "
                      f"({','.join('?' * len(PENDING_ALERT_STATES))})", (request_id, *PENDING_ALERT_STATES))
            c.execute("UPDATE blood_requests SET status=?, updated_at=? WHERE id=?", (new_status.value, _iso(now), request_id))
            self._audit(c, request_id=request_id, contribution_id=None, actor_id=actor_id, role=role,
                        action="request_" + new_status.value, now=now)
            req = self._lock_request(c, request_id)
            return {"status": new_status.value, "progress": self._apply_progress(c, req, now).as_dict()}

    def recalculate(self, *, request_id: str, actor_id: str, now: datetime) -> dict:
        """Admin tool: rebuild counters from contribution rows; audit any drift."""
        with self.tx() as c:
            req = self._lock_request(c, request_id)
            before = (req["confirmed_units"], req["pending_units"], req["completed_units"])
            self._expire_holds(c, req, now)
            p = self._apply_progress(c, req, now)
            after = (p.confirmed, p.pending, p.completed)
            if before != after:
                self._audit(c, request_id=request_id, contribution_id=None, actor_id=actor_id, role=Role.ADMIN,
                            action="recalculate", note=f"{before}->{after}", now=now)
            return {"drift": before != after, "progress": p.as_dict()}

    def _authorize(self, role: Role, actor_id: str, hospital_id: str | None, con, req) -> None:
        ok = {
            Role.DONOR: con["donor_id"] == actor_id,
            Role.REQUESTER: req["requester_id"] == actor_id,
            Role.HOSPITAL: hospital_id is not None and hospital_id == req["hospital_id"],
            Role.ADMIN: True,
            Role.SYSTEM: True,
        }[role]
        if not ok:
            raise ContributionError("CONTRIB_FORBIDDEN", role=role.value)

    # ------------------------------------------------------------ read models
    def progress(self, request_id: str) -> Progress:
        c = self.connect()
        try:
            req = c.execute("SELECT required_units FROM blood_requests WHERE id=?", (request_id,)).fetchone()
            return compute_progress(req["required_units"], self._rows(c, request_id), self.policy)
        finally:
            c.close()

    def public_view(self, request_id: str) -> dict:
        """What any donor browsing the request sees: totals only, no identities."""
        p = self.progress(request_id)
        return {"required": p.required, "confirmed": p.confirmed, "pending": p.pending,
                "remaining": p.remaining, "can_commit": p.open_capacity, "status": p.status.value}

    def requester_view(self, request_id: str, requester_id: str) -> dict:
        c = self.connect()
        try:
            req = c.execute("SELECT * FROM blood_requests WHERE id=?", (request_id,)).fetchone()
            if req is None or req["requester_id"] != requester_id:
                raise ContributionError("CONTRIB_FORBIDDEN", role="requester")
            rows = c.execute("""SELECT k.*, d.display_name, d.phone FROM contributions k JOIN donors d ON d.id=k.donor_id
                                WHERE request_id=? ORDER BY created_at""", (request_id,)).fetchall()
            p = compute_progress(req["required_units"], [(r["status"], r["units"]) for r in rows], self.policy)
            return {
                "request_status": req["status"],
                "progress": p.as_dict(),
                "contributions": [{
                    "id": r["id"], "donor": r["display_name"].split()[0], "units": r["units"], "status": r["status"],
                    # contact only while the donor is actively committed (they consented by committing)
                    "phone": r["phone"] if r["status"] in ("pending", "confirmed") else None,
                    "responded_at": r["created_at"], "confirmed_at": r["confirmed_at"],
                } for r in rows],
            }
        finally:
            c.close()

    def donor_contributions(self, donor_id: str) -> list[dict]:
        c = self.connect()
        try:
            out = []
            for r in c.execute("""SELECT k.*, b.hospital_id, b.blood_group, b.required_units, b.status AS request_status
                                  FROM contributions k JOIN blood_requests b ON b.id=k.request_id
                                  WHERE k.donor_id=? ORDER BY k.created_at DESC""", (donor_id,)).fetchall():
                p = compute_progress(r["required_units"], self._rows(c, r["request_id"]), self.policy)
                st = ContributionStatus(r["status"])
                actions = sorted(to.value for (fr, to), roles in TRANSITIONS.items() if fr is st and Role.DONOR in roles)
                if st in ACTIVE:
                    actions.append("change_units")
                out.append({"contribution_id": r["id"], "request_id": r["request_id"], "hospital_id": r["hospital_id"],
                            "blood_group": r["blood_group"], "my_units": r["units"], "status": r["status"],
                            "request_status": r["request_status"], "progress": p.as_dict(),
                            "responded_at": r["created_at"], "actions": actions})
            return out
        finally:
            c.close()

    def admin_view(self, request_id: str) -> dict:
        c = self.connect()
        try:
            req = c.execute("SELECT * FROM blood_requests WHERE id=?", (request_id,)).fetchone()
            rows = c.execute("""SELECT k.*, d.phone FROM contributions k JOIN donors d ON d.id=k.donor_id
                                WHERE request_id=? ORDER BY created_at""", (request_id,)).fetchall()
            p = compute_progress(req["required_units"], [(r["status"], r["units"]) for r in rows], self.policy)
            stored = (req["confirmed_units"], req["pending_units"], req["completed_units"])
            return {
                "request_status": req["status"], "progress": p.as_dict(),
                "counter_drift": stored != (p.confirmed, p.pending, p.completed),
                "donors": len({r["donor_id"] for r in rows}),
                "cancelled_units": sum(r["units"] for r in rows if r["status"] in ("cancelled", "rejected", "expired")),
                "contributions": [{"id": r["id"], "donor_id": r["donor_id"], "phone": "•" * 8 + r["phone"][-3:],
                                   "units": r["units"], "status": r["status"], "reason": r["status_reason"],
                                   "created_at": r["created_at"]} for r in rows],
                "history": [dict(e) for e in c.execute(
                    "SELECT action, actor_role, from_status, to_status, units_before, units_after, note, at "
                    "FROM contribution_events WHERE request_id=? ORDER BY id", (request_id,))],
            }
        finally:
            c.close()

    def outbox(self, request_id: str | None = None) -> list[dict]:
        c = self.connect()
        try:
            q = "SELECT recipient_id, kind, payload FROM notification_outbox" + (" WHERE request_id=?" if request_id else "") + " ORDER BY id"
            return [{"to": r["recipient_id"], "kind": r["kind"], **json.loads(r["payload"])}
                    for r in c.execute(q, (request_id,) if request_id else ())]
        finally:
            c.close()

    def alert_states(self, request_id: str) -> dict[str, str]:
        c = self.connect()
        try:
            return {r["donor_id"]: r["state"] for r in c.execute("SELECT * FROM donor_alerts WHERE request_id=?", (request_id,))}
        finally:
            c.close()


def _counts(p: Progress) -> dict:
    return {"required": p.required, "confirmed": p.confirmed, "pending": p.pending, "remaining": p.remaining}
