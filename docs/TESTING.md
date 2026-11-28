# Testing

All numbers below come from runs on 28 Nov 2026 (macOS, Python 3.14.2, Node 24, PostgreSQL 18.6).

## Commands

```bash
# Backend, SQLite (default, no setup)
cd backend && source .venv/bin/activate && python -m pytest -q

# Same backend suite on PostgreSQL
createdb roktoloop_test
TEST_DATABASE_URL=postgresql+psycopg:///roktoloop_test python -m pytest -q

# Migrations match the models
DATABASE_URL=postgresql+psycopg:///roktoloop_dev alembic upgrade head && alembic check

# Frontend
cd frontend && npx tsc -b && npx vitest run && npx vite build
```

Tests use a throwaway database, never call real push/email providers, and never read real keys from `backend/.env`.

## What is covered

| File | Tests | Covers |
| --- | --- | --- |
| `backend/tests/test_core.py` | blood compatibility, eligibility, distance and snapping, fatigue rules, ordering (AI-2), **QDPA** stop/wait/send/escalate/radius/pacing and the quiet-hours wait, AI-1 (Bangla, Banglish, English; short hospital names; Bangla spellings), AI-3 duplicates and risk |
| `backend/tests/test_contributions.py` | multi-donor rules: 6 bags from several donors, pending vs confirmed, cancel recalculates, fulfilment blocks new pledges, over-commit refused or adjusted, duplicate pledge refused, permissions, hold expiry, audit trail |
| `backend/tests/test_api.py` | end to end over HTTP: register/login (incl. `.test` demo addresses), CSRF header, rate limits (and trusted-proxy IP), session revocation on reset and logout-all, request validation and public privacy, duplicate confirmation, donor location snapping, QDPA wave only to nearby eligible compatible donors, **16 donors pledging at once never over-commit**, fulfilment stops alerts, requester/donor/admin progress views and permissions, cancel by requester only, bilingual notifications |
| `backend/tests/test_push.py` | web push: VAPID JWT verified, payload decrypted like a browser (Bangla text), expired subscription removed, skipped without keys |
| `frontend/src/__tests__/` | progress bar (confirmed vs pending, Bangla digits); contribution panel (choices limited by remaining bags, sends chosen bags, "only 1 left — commit 1?" path, Bangla); bn/en key parity; every QDPA reason code has bn+en text; language persistence; Dhaka time conversion; i18n interpolation |

Run `python -m pytest --co -q` for the full list of test names.

## Manual checks done in the browser (phone 375 px and desktop)

Request by message (Bangla and Banglish) → form filled → request created → live QDPA wave (8 O− donors, radius widened 5→10 km) → donor sees contribution panel → pledges 1 bag → requester confirms → progress "1 of 2 confirmed" everywhere → admin/volunteer views → language switch persists → find donors shows only distance bands → hospitals map. Screenshots: `docs/screenshots/`.

## Not covered (known gaps)

* Web push in a real browser (the built-in test browser blocks notifications).
* Email delivery (no SMTP configured).
* Load testing beyond the 16-donor concurrency test.
* Automated browser (end-to-end UI) tests; UI flows were checked by hand.
