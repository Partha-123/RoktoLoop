# Architecture

RoktoLoop is one FastAPI service, one PostgreSQL (or SQLite) database and one React single-page app. There are no queues, caches or paid services. Everything below runs on a laptop and on free hosting.

```mermaid
flowchart LR
  U[Phone / laptop browser\nReact + Vite PWA, bn/en] -->|/api/* same origin| P[Website host\nstatic files + /api proxy]
  P -->|X-RL-Client-IP + shared secret| A[FastAPI app\nroutes, auth, validation]
  A --> C[roktoloop_core\npure domain logic]
  A <--> D[(PostgreSQL / SQLite)]
  W[Background worker\ninside the API process] --> C
  W <--> D
  W -->|optional| N[Web Push / SMTP]
  A -.->|tiles| M[OpenStreetMap]
```

## Layers

| Layer | Folder | What lives there | Rule |
| --- | --- | --- | --- |
| Domain core | `backend/roktoloop_core/` | Blood compatibility, eligibility, distance and privacy snapping, fatigue rules, AI-2 ranking, **QDPA**, multi-donor contribution rules, AI-1 extraction, AI-3 duplicate/risk rules, bilingual message text; `cooldown.py` (waiting periods), `badges.py` (badge rules, generated badge look), `pool.py` (recurring cycles, pool size, rotation), `hospitals.py` (Bangla/English search keys, duplicate detection, classification) | No web framework and no database. Pure functions, unit tested, reused by the simulator |
| Application | `backend/app/` | FastAPI routers, SQLAlchemy models, services that load data, call the core and save results, the background worker | All validation and permission checks happen here, server side |
| Database | `backend/alembic/` | Versioned schema migrations | Constraints in the database too (no over-commit, one active pledge per donor per request) |
| Frontend | `frontend/src/` | Pages, components, i18n (`bn`, `en`), API client | No business rules. Shows what the API returns |
| Simulator | `simulation/` | Experiment 1: QDPA against broadcast and fixed rings | Calls the real `roktoloop_core.qdpa.decide` |

## The background worker

One asyncio task inside the API process wakes every `WORKER_INTERVAL_SECONDS` (15 s locally, 30 s in production) and:

1. runs QDPA for every request whose `next_check_at` is due (send a wave, wait, escalate or stop);
2. expires pledges that were never confirmed and requests past their deadline;
3. every 5 minutes: generates due recurring-plan cycles and sends opt-in "you can donate again" reminders (`services/recurring.run_scheduler`, idempotent; can also be triggered by a free cron via `POST /api/internal/scheduler`);
4. delivers queued notifications (outbox pattern: the notification row is written in the same transaction as the change that caused it), re-checking waiting periods for alerts just before sending.

Services added on 29 Nov 2026: `directory.py` (hospital search, suggestions, merge, coverage), `eligibility.py` (types, cooldown rules, per-donor status), `donations.py` (donation records, verification, badges), `registry.py` (aggregate registry statistics), `recurring.py` (plans, pools, scheduler).

Each request is processed in its own transaction, so one failure never blocks the others. If the process sleeps (free hosting), overdue checks run as soon as it wakes. See [DEPLOYMENT.md](DEPLOYMENT.md) for how the plan keeps it awake.

## Concurrency: no over-commitment

When a donor pledges bags, the API locks the request row (`SELECT … FOR UPDATE` on PostgreSQL; `BEGIN IMMEDIATE` on SQLite), recounts pledges from the contributions table, checks the remaining quantity, writes the pledge and updates the cached totals in the same transaction. A database `CHECK (confirmed_units + pending_units <= required_units)` is the last line of defence. Tested with 16 simultaneous donors on both databases.

## Data and privacy

| Data | Stored | Who can see it |
| --- | --- | --- |
| Donor location | Snapped to a 500 m grid; only an area label is shown | Nobody. Only distance bands (`<2 km`, `2–5 km`, …) leave the server |
| Donor phone | Plain (needed for coordination) | The requester, only after that donor pledges; admins see it masked |
| Requester phone | Plain, plus a salted hash for duplicate detection | Donors who pledged; the admin request list shows it masked (`••••••344`) |
| Passwords | Argon2id hash | Nobody |
| Request text | The phone number inside it is replaced by `[phone]` | Staff |

## Security summary

Argon2id passwords · httpOnly SameSite=Lax session cookie (Secure in production) · custom-header CSRF check on every write · role checks (`member`, `volunteer`, `hospital_staff`, `admin`) · sessions revoked on password reset and "log out on all devices" · per-IP rate limits (real client IP trusted only from our own proxy) · CORS allow-list · security headers · API docs hidden in production · production refuses to start without strong `SECRET_KEY`, `PHONE_HASH_SALT`, `PROXY_SECRET` · audit log for admin and sensitive actions · secrets only in environment variables.
