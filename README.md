# RoktoLoop — রক্তলুপ

A Bangladesh-first, bilingual (বাংলা / English) blood request coordination platform. A requester posts one request. RoktoLoop alerts nearby, eligible, compatible donors in paced waves (**QDPA**). Several donors can each commit 1–2 bags, and alerts stop as soon as every bag is confirmed.

> **Live:** https://roktoloop.vercel.app · Status and limits: [`docs/STATUS.md`](docs/STATUS.md)
>
> Student project. Waiting periods and other medical defaults have **not** been medically reviewed. RoktoLoop does not give medical advice; in an emergency call 999 and contact the hospital blood bank.

## Quick start (macOS / Linux, all free)

Requirements: Python 3.10+ (the script installs it through `uv` if missing) and Node.js 18+ ([nodejs.org](https://nodejs.org)).

```bash
bash setup.sh     # installs packages, runs all tests, builds, imports hospitals from OpenStreetMap, seeds demo data
bash run.sh       # API on http://127.0.0.1:8000 (docs at /api/docs) + website on http://localhost:5173
```

Logs and test results are written to `logs/`. Your local admin login is in `logs/LOCAL-ADMIN-LOGIN.txt`. Demo accounts (password `demo-pass-2026`): `requester@`, `donor@`, `volunteer@`, `staff@demo.roktoloop.test`.

## Project layout

| Path | What |
| --- | --- |
| `backend/roktoloop_core/` | Pure domain logic (no framework): blood compatibility, eligibility, geo, fatigue, ordering (AI-2), **QDPA**, multi-donor contributions, AI-1 extraction, AI-3 duplicate/risk rules, bilingual messages |
| `backend/app/` | FastAPI app: models, auth, routers, services, background worker (QDPA waves, expiry, notification dispatch) |
| `backend/tests/` | Core tests, the reference contribution store tests, and API end-to-end tests |
| `backend/scripts/` | `import_hospitals_osm.py`, `seed_demo.py`, `gen_vapid.py` |
| `frontend/` | React + Vite + TypeScript + Tailwind, bn/en i18n, Leaflet/OpenStreetMap maps, PWA push |
| `simulation/` | Experiment 1: QDPA vs broadcast vs fixed rings |
| `brand/` | Logo set and app icons |
| `docs/` | Architecture, API, QDPA, multi-donor fulfilment, AI, notifications, testing, deployment, status, screenshots |
| `vercel.json`, `api/`, `deploy/vercel.sh` | Production deployment on Vercel + Supabase |

## Databases

Local development uses **SQLite** (zero install). Production uses **PostgreSQL**: set `DATABASE_URL=postgresql+psycopg://…`. The same code runs on both. Request-level locking is `SELECT … FOR UPDATE` on Postgres and `BEGIN IMMEDIATE` on SQLite.

Schema changes are versioned with **Alembic** (`backend/alembic/versions/`):

```bash
cd backend && source .venv/bin/activate
alembic upgrade head                      # create / update the schema (uses DATABASE_URL)
alembic revision --autogenerate -m "…"    # after changing app/models.py
```

On a fresh production database run `alembic upgrade head` before the first start.

## Tests

```bash
cd backend && source .venv/bin/activate && python -m pytest -q                       # SQLite
TEST_DATABASE_URL=postgresql+psycopg:///roktoloop_test python -m pytest -q          # same suite on PostgreSQL (createdb roktoloop_test first)
cd frontend && npx tsc -b && npx vitest run
```

Tests never read real provider keys from `backend/.env`.

## Documentation

| Read this | For |
| --- | --- |
| [docs/STATUS.md](docs/STATUS.md) | What is done, tested, and still open |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the pieces fit, privacy and security |
| [docs/QDPA.md](docs/QDPA.md) | The research contribution: phased donor alerting |
| [docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) | Several donors filling one request |
| [docs/AI.md](docs/AI.md) | AI-1, AI-2, AI-3 and their limits |
| [docs/NOTIFICATIONS.md](docs/NOTIFICATIONS.md) | Channels, events, donor fatigue protection |
| [docs/LOCATIONS.md](docs/LOCATIONS.md) | Bangladesh location directory, profiles, privacy, bulk import |
| [docs/HOSPITALS.md](docs/HOSPITALS.md) | Nationwide hospital directory: sources, licence, import, coverage |
| [docs/BADGES.md](docs/BADGES.md) | Verified donations, badges, public donor profile, logo policy |
| [docs/COOLDOWNS.md](docs/COOLDOWNS.md) | Donation types, waiting periods, no alerts during cooldown |
| [docs/RARE-AND-RECURRING.md](docs/RARE-AND-RECURRING.md) | Rare groups, rare donor registry, recurring-patient plans, scheduler |
| [docs/DATABASE.md](docs/DATABASE.md) | Schema changes and the non-destructive migration |
| [docs/API.md](docs/API.md) | All 97 endpoints (generated from the code) |
| [docs/TESTING.md](docs/TESTING.md) | How to run the tests and what they cover |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Free hosting plan and steps (waiting for approval) |
| [simulation/RESULTS.md](simulation/RESULTS.md) | Experiment 1 results |

## Principles

No fake features or invented statistics. Demo data is labelled. No paid services. Nothing is deployed without explicit approval.

## Data licence

Hospital data © OpenStreetMap contributors, available under the [ODbL 1.0](https://www.openstreetmap.org/copyright). It is not covered by this repository's code licence. Location data has its own licences and attribution: see [backend/data/README.md](backend/data/README.md).

## Security

Please report vulnerabilities privately (see [SECURITY.md](SECURITY.md)), never in a public issue. Never commit `.env`, databases or logs. Deploy only with `deploy/vercel.sh`.
