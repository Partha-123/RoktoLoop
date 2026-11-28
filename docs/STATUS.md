# Build status

Updated 29 Nov 2026 (after the hospital directory, badges, cooldowns, rare-group and recurring-plan features). Each item is **Done (tested)**, **Done (manually checked)**, **Partial**, or **Not started**. Nothing is deployed.

## Test results (actually run, 28 Nov 2026 13:00)

| Suite | Command | Result |
| --- | --- | --- |
| Backend on SQLite | `cd backend && python -m pytest -q` | **149 passed** |
| Same backend suite on PostgreSQL 18 | `TEST_DATABASE_URL=postgresql+psycopg:///roktoloop_test python -m pytest -q` | **149 passed** |
| Migrations match models | `alembic check` | no drift |
| Frontend type check | `cd frontend && npx tsc -b` | passes |
| Frontend unit tests | `cd frontend && npx vitest run` | **22 passed** |
| Production build | `cd frontend && npx vite build` | builds |

Log: `logs/final-tests-2026-11-29.log`. Details: [TESTING.md](TESTING.md).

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

## Done on Day 3

1. **Live QDPA wave verified** in the running app (daytime): an O− request at Dhaka Medical alerted 8 eligible O− donors 1.6–8.3 km away, widening the radius 5 → 10 km because O− donors are rare; next check paced 2 h later.
2. **Deployment prepared (not deployed):** `render.yaml`, Cloudflare Pages `/api` proxy (`frontend/functions/api/[[path]].js`), production checks. Free tiers researched; Neon ruled out (see [DEPLOYMENT.md](DEPLOYMENT.md)).
3. **Rate limiting behind the proxy:** real client IP accepted only with the shared `PROXY_SECRET`, so visitors are limited separately and cannot spoof IPs.
4. **Bugs found and fixed while taking screenshots:** blood group missing in "11 with exactly O-"; three QDPA status codes shown raw in the admin view (now bn/en text, with a test that every code is covered); hospital choices had no accessible names for screen readers.
5. **Simulation re-run** with the quiet-hours change, a fairness fix for the baselines, and an ablation (see `simulation/RESULTS.md`).
6. **Docs:** ARCHITECTURE, API (50 endpoints, generated from the app), AI, NOTIFICATIONS, TESTING, DEPLOYMENT; QDPA doc corrected to match the code; 7 screenshots.
7. **Git:** repository initialised with `.env`, databases, logs and old zip copies excluded; secret scan before commit.

## Done on 29 Nov 2026 (feature request: directory, badges, cooldowns, rare groups, recurring plans)

1. **Nationwide hospital directory**: 2,957 facilities from OpenStreetMap in all 64 districts, de-duplicated, with source and licence on every row; Bangla/English search, filters, near-me, recently used; "my hospital is not listed" with admin review and merge. [HOSPITALS.md](HOSPITALS.md)
2. **Badges** from verified donations only, hospital badges with counts, milestone badges, public profile with privacy choices. [BADGES.md](BADGES.md)
3. **Donation types and waiting periods**: whole blood and platelets, admin-editable rules, no alerts during a waiting period (checked at matching and again at sending), direct-link pledges blocked. [COOLDOWNS.md](COOLDOWNS.md)
4. **Rare groups and the rare donor registry**: rare profile in QDPA, scarcity detection, consent-based registry with aggregate-only statistics. [RARE-AND-RECURRING.md](RARE-AND-RECURRING.md)
5. **Recurring-patient plans**: idempotent scheduler, donor pool first, rotation, pool-size warning, fallback to QDPA for the remaining bags. [RARE-AND-RECURRING.md](RARE-AND-RECURRING.md)
6. Migration `b8f0f8e4fbba`, non-destructive with backfill. [DATABASE.md](DATABASE.md)

## Partial / not started

| Item | State |
| --- | --- |
| Web push in a real browser | Server side proven by test; not tried in a real browser because the built-in test browser blocks notifications. **Try it once in Chrome**: donor profile → "Turn on alerts" |
| Shareable badge image card | Not built (optional); profile link sharing instead |
| Default waiting periods, rare-group list, plan limits | Defaults only; need the supervisor's decision |
| PostGIS | Not used. Matching uses an indexed lat/lon bounding box + exact haversine, which is fine at city scale. PostGIS is an optional later upgrade |
| Email | Provider not configured; notifications stay in-app (and web push) until SMTP is set |
| SMS | Not included (no free provider) |
| GetLayers template | Not received; site uses RoktoLoop's own design |
| Automated browser (end-to-end UI) tests | Not started; UI flows checked by hand |
| Simulation with 30 seeds for the final report | Current runs use 3 seeds |

## Known limitations

* "2 bags" from one donor means the donor plus one companion. Only the account holder is checked; the companion is screened at the hospital.
* Defaults to confirm with the supervisor: waiting periods (whole blood 90, platelets 14, cross-type 90/28 days), rare-group list (A−, B−, AB−, O−), plan interval limits (7–180 days), 5 km start radius, quiet hours 23:00–07:00, alert caps.
* AI-1 is rule-based. Unusual wording can be missed, so the form always shows the extracted fields for the user to check.
* ETA uses assumed speeds, not live traffic.
* OSM hospital names can be duplicated or untidy (e.g. three "Dhaka Medical" entries). Admins can verify and clean them.
