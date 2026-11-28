# Build status

Updated 25 Nov 2026, end of Day 2 of [PLAN-3-DAYS.md](PLAN-3-DAYS.md). Each item is **Done (tested)**, **Done (manually checked)**, **Partial**, or **Not started**. Nothing is deployed.

## Test results (actually run, 25 Nov 2026)

| Suite | Command | Result |
| --- | --- | --- |
| Backend on SQLite (core, contributions, API, web push) | `cd backend && python -m pytest -q` | **105 passed** |
| Same backend suite on PostgreSQL 18 | `TEST_DATABASE_URL=postgresql+psycopg:///roktoloop_test python -m pytest -q` | **105 passed** |
| Migrations match models | `alembic check` | no drift |
| Frontend type check | `cd frontend && npx tsc -b` | passes |
| Frontend unit tests | `cd frontend && npx vitest run` | **14 passed** |
| Production build | `cd frontend && npx vite build` | builds |

## Done

| Item | Evidence |
| --- | --- |
| FastAPI app: auth (Argon2 + session cookie, CSRF header, rate limits), roles, requests, donors, hospitals, notifications, admin | API tests + manual check |
| Background worker: QDPA waves, hold/request expiry, notification dispatch | API tests |
| Blood compatibility, eligibility, distance, 500 m location snapping, fatigue protection | core tests |
| **QDPA** phased alerting; quiet hours now make QDPA *wait* until morning instead of escalating (fixed Day 1) | core tests |
| **Multi-donor fulfilment**: pledge 1–2 bags, pending vs confirmed kept apart, over-commit protection, requester confirm, progress on every view | tests + manual end-to-end in browser |
| AI-1 request reading (Bangla, Banglish, English). Day 1: matches everyday short hospital names ("enam medical") and Bangla spellings/endings ("ঢাকা মেডিকেলে") | core tests + manual check |
| AI-2 transparent ranking, AI-3 duplicate/risk flags (flag only, never block) | tests |
| React site: public pages, auth, request form (message + form modes), request details, contribution panel, dashboards, admin, bn/en with persisted choice, Leaflet/OSM map | manual check at 375 px and desktop |
| Hospitals: 514 imported from OpenStreetMap (Dhaka + Savar), labelled source `osm`, unverified until an admin checks them | import log |
| Demo data: synthetic donors, clearly labelled by a site-wide banner | seed script |

## Fixed on Day 1

1. 5 failing API tests (test fixtures: name too short, wrong phone length, rate limiter not reset).
2. TypeScript build error in the mobile menu.
3. **Demo accounts could not log in.** Login rejected `*.test` addresses as malformed; login/forgot now take a plain trimmed address.
4. **AI-1 missed real hospital names.** Added derived short names and Bangla spelling/case-ending folding.
5. **QDPA escalated requests at night** and woke volunteers when every donor was only in quiet hours.
6. Header buttons wrapped onto two lines on phones and mid-size screens.
7. Bangla deadline label wording ("কখন পর্যন্ত প্রয়োজন").
8. Hospital import: added fallback OpenStreetMap servers.

## Done on Day 2

1. **PostgreSQL**: whole backend suite runs and passes on PostgreSQL 18, including concurrent pledges through real `SELECT … FOR UPDATE` row locks.
2. **Alembic migrations** generated from the models (2 revisions), tested upgrade → downgrade → upgrade on Postgres and SQLite. Replaced the stale hand-written SQL file. Local SQLite DB stamped and upgraded with data kept (backup in `logs/`).
3. **Security**: password reset now signs out every existing session, plus a new "log out on all devices" button (bn/en). API docs hidden in production. Verified by probing: anonymous users and unrelated donors never get donor phones, names or locations; other users' and admin endpoints return 403.
4. **Web push**: local VAPID keys generated into the gitignored `.env`. New test plays the browser and push service: VAPID signature verified, payload decrypted (Bangla text intact), expired subscriptions removed.
5. Deprecated `datetime.utcnow()` removed everywhere (174 warnings down to 1, from a library).
6. Request page "pledged" counter now counts donors who pledged by browsing, not only alerted ones.
7. Frontend tests for the contribution panel (bag choices, over-commit "commit what's left" path, Bangla digits) and language persistence.
8. English "1 bags" wording fixed. Tests no longer pick up real keys from `.env`.

## Partial / not started

| Item | State |
| --- | --- |
| Web push in a real browser | Server side proven by test; not tried in a real browser because the built-in test browser blocks notifications. **Try it once in Chrome**: donor profile → "Turn on alerts" |
| PostGIS | Not used. Matching uses an indexed lat/lon bounding box + exact haversine, which is fine at city scale. PostGIS is an optional later upgrade |
| Email | Provider not configured; notifications stay in-app (and web push) until SMTP is set |
| SMS | Not included (no free provider) |
| GetLayers template | Not received; site uses RoktoLoop's own design |
| Screenshots, final docs, QDPA simulation re-run, deployment plan, completion report | Day 3 |

## Known limitations

* "2 bags" from one donor means the donor plus one companion. Only the account holder is checked; the companion is screened at the hospital.
* Defaults to confirm with the supervisor: 120-day interval, 5 km start radius, quiet hours 23:00–07:00, alert caps.
* AI-1 is rule-based. Unusual wording can be missed, so the form always shows the extracted fields for the user to check.
* ETA uses assumed speeds, not live traffic.
* OSM hospital names can be duplicated or untidy (e.g. three "Dhaka Medical" entries). Admins can verify and clean them.
