# Multi-donor fulfilment

One blood request can be filled by many donors, each committing a number of bags. The requester always sees **confirmed** and **pending** bags separately.

**Code:** `backend/roktoloop_core/contributions.py` (rules), `store.py` (transactions, audit, outbox, read models), `messages.py` (bn/en text) · **DB:** `backend/app/models.py` (`Contribution`, `ContributionEvent`) + Alembic revisions in `backend/alembic/versions/` · **UI strings:** `frontend/src/i18n/{bn,en}/contribution.json` · **Tests:** `backend/tests/test_contributions.py`

## Policy

| Rule | Value |
| --- | --- |
| What "units" means | Bags the donor will **arrange**: 1 = themself; 2 = themself + one person they bring. One person gives one bag per donation. |
| Max units per contribution | 2 (setting `max_units_per_contribution`) |
| Counts toward fulfilled | `confirmed` + `completed` only |
| Pending | Reserves bags so nobody over-commits; **never** counts as fulfilled |
| Hold time for pending | 90 min, then it expires and frees its bags |
| `remaining` | `max(0, required − confirmed)` |
| `open_capacity` (what new donors may commit) | `required − confirmed − pending` |
| Asking for more than is open | Refused with `CONTRIB_EXCEEDS_REMAINING` + `available`; UI offers "commit N instead"; resend with `allow_adjust=true` |
| Duplicates | One active (pending/confirmed) contribution per donor per request; a donor edits units instead |
| Levels | 0 confirmed → looking · some → partial · ≤20% (min 1 bag) left → almost · all → fulfilled |

## Lifecycle

```
            donor commits
                 │
              PENDING ──(hold timeout, system)──► EXPIRED
      requester/hospital │      │ donor/admin
            confirms     │      └──────────────► CANCELLED
                 ▼      └─ requester/hospital ─► REJECTED
             CONFIRMED ──(donor/admin)─────────► CANCELLED
                 │
      hospital/requester marks donated
                 ▼
             COMPLETED   (donor's last-donation date updates)
```

Request cancel → all active contributions CANCELLED. Request expiry → PENDING → EXPIRED; CONFIRMED kept so the hospital can still record the donation.

## API (to be served by FastAPI; logic already in `Store`)

| Method + path | Who | Store call |
| --- | --- | --- |
| `GET /requests/{id}/progress` | anyone signed in | `public_view` (totals only) |
| `POST /requests/{id}/contributions` `{units, allow_adjust}` | donor | `submit` |
| `PATCH /contributions/{id}` `{units}` | owning donor | `change_units` |
| `POST /contributions/{id}/status` `{to, reason}` | donor / requester / hospital / admin per table | `transition` |
| `GET /requests/{id}/contributions` | requester of that request | `requester_view` |
| `GET /me/contributions` | donor | `donor_contributions` |
| `GET /admin/requests/{id}/fulfilment` | admin | `admin_view` (masked phones, history) |
| `POST /admin/requests/{id}/recalculate` | admin | `recalculate` (audited) |
| `POST /requests/{id}/cancel` | requester / admin | `close_request(cancel=True)` |

Errors are codes (`CONTRIB_*`, `REQUEST_*`) with data. The UI translates them from `contribution.json`.

## Concurrency

Every command runs in one transaction that locks the request (`FOR UPDATE` in Postgres, `BEGIN IMMEDIATE` in SQLite). It then expires stale holds and recomputes totals from the rows, never from the client. The database also has `CHECK (confirmed + pending <= required)`, the partial unique index, and `units ≥ 1`. In the tests, 30 donors submit at the same instant and exactly 6 bags are committed. With the lock removed, that test fails.

## Privacy

| Viewer | Sees |
| --- | --- |
| Any donor | Totals only |
| Requester | First name, bags, status; phone only while the contribution is pending/confirmed |
| Donor | Own contributions + request totals |
| Admin | Donor IDs, masked phones (last 3 digits), full audit history |

## Notifications (outbox)

Per contribution: submitted → requester; confirmed / rejected / completed / expired → donor; cancelled → the other party. Per request, only when the level changes: partially fulfilled, almost fulfilled, fulfilled (requester + every active contributor, and all unanswered alerts are withdrawn), needs donors again (after a cancel drops it below full), cancelled/expired → active contributors.

## QDPA

QDPA now works in bags: `open = required − confirmed − pending`. Waves size to the open bags only. When everything is held by pending commitments, QDPA waits and alerts nobody new. If a hold expires or is cancelled, the next check alerts again. It stops when confirmed bags reach the requirement.
