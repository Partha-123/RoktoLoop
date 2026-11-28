# RoktoLoop — 3-day completion plan

Written 25 Nov 2026. Goal: finish, test and document RoktoLoop locally, then stop at the deployment approval gate. **Nothing is deployed in these 3 days.**

## Where the project stands (checked today)

| Area | State |
| --- | --- |
| Backend (FastAPI, auth, requests, donors, hospitals, admin, notifications, QDPA worker, multi-donor contributions, AI-1/2/3) | Built. **97/97 backend tests pass** (5 test-fixture bugs fixed today) |
| Frontend (React + Vite + TS + Tailwind, bn/en, Leaflet maps, all public/auth/donor/requester/admin routes) | Built. Type check passes (1 type error fixed today), 6/6 frontend tests pass, production build OK |
| Branding (logo set, icons, colour tokens) | Done, in `brand/` |
| Local database | SQLite, empty. Hospital import from OpenStreetMap was failing (server 502); mirror fallback added today |
| PostgreSQL / PostGIS | Migration written, **never run** |
| `docs/STATUS.md` | Out of date: it still says the FastAPI app and UI are "not started" |
| GetLayers design template | **Not provided yet.** The current UI uses RoktoLoop's own design |

## Day 1: get it running and verify every flow by hand

1. Finish the hospital import and seed the demo data (`seed_demo.py --admin-email … --admin-password …`).
2. Start the API and website (`bash run.sh`). Walk every route in the browser on phone width (375 px) and desktop:
   * public pages, find donors, hospitals and the map
   * register, login, forgot and reset password
   * donor profile, availability, notification preferences
   * create a request, both the form and the free-text AI-1 path
   * request details: contribution panel (1 / 2 bags, the over-commit message) and the progress bar
   * donor dashboard "My contributions" and the requester dashboard
   * admin: requests, flagged duplicates, policy settings, users, hospitals, audit log
3. Log each broken button, dead link, missing loading/empty/error state, or untranslated string. Fix them the same day.
4. Switch the language on every page. Check Bangla wrapping, line height, and Bengali numerals.
5. Rewrite `docs/STATUS.md` so it matches reality.

## Day 2: production database, hardening, and finishing the gaps

1. Run PostgreSQL + PostGIS locally (Docker or Postgres.app, both free). Run the migrations, then run the full test suite against Postgres. This tests the `SELECT … FOR UPDATE` path of the concurrency protection for real.
2. Replace the deprecated `datetime.utcnow()` calls (174 warnings) with timezone-aware time.
3. Security pass: cookie flags, CSRF header, rate limits, admin-only routes, donor phone and location masking in every API response, and no secrets in logs or the repo.
4. Notifications: generate VAPID keys (free) and test a real web push in the browser. Test email with a free SMTP sandbox, or label it "not configured" in the UI.
5. Apply the GetLayers template **if you send it**: adapt its layout and sections, not its branding. If it doesn't arrive, keep the current design.
6. Add frontend tests for the contribution panel, request form validation, and language persistence.

## Day 3: test, document, report

1. Run the full test suite (backend on SQLite and Postgres, frontend, build). Record the commands and counts.
2. Re-run the QDPA simulation (`simulation/sim.py`) and update `RESULTS.md`.
3. Take screenshots of the major pages in both languages, at phone and desktop widths.
4. Docs: README, setup, architecture, API (from `/api/docs`), QDPA, multi-donor fulfilment, AI modules, notifications, testing, known limitations.
5. Free deployment plan. Proposed: frontend on Cloudflare Pages or Vercel, API on Render free tier (sleeps when idle), Postgres + PostGIS on Neon or Supabase free tier, OpenStreetMap tiles, VAPID web push. Check each free tier's current limits and confirm there is no cost.
6. Put the project under git with a `.gitignore` that excludes `.env`. Make meaningful commits.
7. Deliver the **Development Completion Report** with a READY / READY WITH LIMITATIONS / NOT READY verdict.
8. **Stop and wait** for "APPROVED — DEPLOY ROKTOLOOP".

## Needed from you

* The GetLayers template (files or link), if you still want it used.
* Your supervisor's confirmation of the defaults: 120-day donation interval, 5 km starting radius, quiet hours, alert caps.
* Later, for deployment only: free accounts on the chosen hosts. You create them; I never create billing accounts.
