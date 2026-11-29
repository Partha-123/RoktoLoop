# Deployment

## Current plan: Vercel + Supabase (live since 29 Nov 2026: https://roktoloop.vercel.app)

| Part | Where | Notes |
| --- | --- | --- |
| Website | Vercel (static, `frontend/dist`) | `vercel.json` |
| API | Vercel Function, Singapore (`api/index.py`, Python 3.14) | same address as the website, so no CORS or proxy is needed |
| PostgreSQL | Supabase, connected through Vercel (`POSTGRES_URL`) | schema only through `alembic upgrade head` |
| Alert worker | `GET /api/internal/tick` with `Authorization: Bearer CRON_SECRET`, called every minute by Supabase `pg_cron` | Vercel has no always-on process. Creating a request also runs one pass at once |

Production refuses to start without `ROKTOLOOP_ENV=production`, PostgreSQL, `SECRET_KEY`, `PHONE_HASH_SALT` and (on Vercel) `CRON_SECRET`. Set `DEMO_MODE=false` and never run `seed_demo.py`.

Every table has row-level security with no policies, because Supabase otherwise publishes the `public` schema through its data API. **A migration that adds a table must also enable RLS on it.** Rate limits are counted in the database because function instances share no memory.

**Deploy with `bash deploy/vercel.sh`, never `vercel deploy` from the working folder.** On 29 Nov 2026 a direct `vercel deploy` uploaded untracked private files to the owner's private Vercel storage, because the CLI did not apply `.gitignore`. Nothing was publicly reachable, and every generated secret was replaced.

Vercel's Hobby plan is for personal, non-commercial use.

---

# Earlier plan: Cloudflare Pages + Render (not used)

Nothing here has been deployed. Deployment waits for the explicit approval **"APPROVED — DEPLOY ROKTOLOOP"**. Free-tier facts were checked on 28 Nov 2026 from provider docs and recent reviews; providers change limits, so re-check each one on the day of deployment.

## Recommended free combination

| Part | Service | Why | Free-tier limits that matter |
| --- | --- | --- | --- |
| Website (React build) + `/api` proxy | **Cloudflare Pages** | Unlimited bandwidth on static files, global CDN with Dhaka presence, 500 builds/month. The `/api` proxy keeps the session cookie same-origin | 500 builds/month; the proxy runs as a Pages Function on the Workers free plan (100,000 requests/day) |
| API + QDPA worker | **Render** free web service, Singapore region | Runs FastAPI as-is from `render.yaml` | Sleeps after 15 min without traffic (≈1 min cold start); 750 instance-hours/month per workspace, enough for **one** service running all month (~744 h); free services can be suspended if limits are exceeded |
| PostgreSQL | **Supabase** free, Singapore (`ap-southeast-1`) | No compute-hour limit, so the always-on worker can poll | 500 MB database; project pauses after 7 days of low activity (owner gets a warning email); use the **Session pooler** URL (IPv4, port 5432) because Render cannot reach Supabase's IPv6-only direct host |
| Keep-awake ping | **cron-job.org** or UptimeRobot (free) | Calls `/api/health` every 10 min so the worker keeps sending waves | Free plans allow 5–10 min intervals |
| Maps | OpenStreetMap tiles + Leaflet | free, no key | Respect the OSM tile usage policy (light use; attribution shown) |
| Push | Web Push with VAPID | free, no provider account | Android Chrome and desktop; iPhone only for a site added to the Home Screen |
| Email | not set up | optional later (free SMTP tiers exist) | — |

**Why not Neon for the database:** its free plan always scales to zero after 5 minutes and gives 100 CU-hours per month. RoktoLoop's worker queries every 30 s, so the database would never sleep and the allowance would run out after about 17 days.

**Can it run at zero cost?** Yes, for a student demo or a pilot with modest traffic, as long as it stays inside the limits above. No card is required for these plans. Do not add a payment method unless you decide to upgrade.

**Limits to be honest about:**
* With the keep-awake ping, the single Render service uses ~744 of 750 free hours. A second always-on Render service in the same workspace would run out of hours.
* If the ping stops, the API sleeps; QDPA checks then run late (as soon as someone opens the site).
* 500 MB of Postgres is plenty for tens of thousands of requests, but not for unlimited growth.
* Render's free instance is small (shared CPU). Fine for a pilot, not for a national launch.

## Accounts you would create (I will not create them)

1. Cloudflare (free) — Pages project from the GitHub repo.
2. Render (free) — Blueprint from `render.yaml`.
3. Supabase (free) — one project in Singapore.
4. cron-job.org or UptimeRobot (free).
5. GitHub — push this repository (private is fine).

## Steps after approval

1. **Supabase:** create project (Singapore). Copy the Session pooler connection string; change `postgresql://` to `postgresql+psycopg://`; add `?sslmode=require`.
2. **Secrets:** generate `PROXY_SECRET` (`python -c "import secrets;print(secrets.token_urlsafe(32))"`) and VAPID keys (`python backend/scripts/gen_vapid.py`). Never commit them.
3. **Render:** New → Blueprint → this repo. Enter `DATABASE_URL`, `PROXY_SECRET`, `FRONTEND_ORIGIN` (the Pages URL), `VAPID_*`. `SECRET_KEY` and `PHONE_HASH_SALT` are generated by Render. The start command runs `alembic upgrade head` before starting.
4. **Hospitals:** run `python scripts/import_hospitals_osm.py --cache ../logs/osm` once against the production `DATABASE_URL` (from your laptop; nationwide). Keep the OpenStreetMap attribution visible (ODbL). Do **not** run `seed_demo.py` in production (`DEMO_MODE=false`).
5. **First admin:** create your account through the website, then set `role='admin'` for it once in the Supabase SQL editor.
6. **Cloudflare Pages:** root `frontend`, build `npm run build`, output `dist`. Environment variables: `API_ORIGIN` (the Render URL), `PROXY_SECRET` (same value), `NODE_VERSION=24`.
7. **Keep-awake:** cron-job.org → GET `https://<pages-domain>/api/health` every 10 minutes.
   Optional: set `CRON_SECRET` on Render and add a second cron-job.org job, POST `https://<pages-domain>/api/internal/scheduler` with header `X-Cron-Secret`, every 30 minutes. It generates recurring-plan cycles even if the worker slept. It is free and safe to run often (idempotent).
   **Hospitals:** run `python scripts/import_hospitals_osm.py` once against the production database (nationwide, about 3,000 facilities, a few minutes).
8. **Check:** `/api/health` returns `{"ok":true}`; register; create a test request at a real hospital; confirm `/api/docs` is **not** reachable; confirm cookies are `Secure`; then delete the test request.

## Pre-deployment checklist

- [ ] All tests pass (backend on SQLite and PostgreSQL, frontend, build)
- [ ] `ROKTOLOOP_ENV=production`, `DEMO_MODE=false`
- [ ] `SECRET_KEY`, `PHONE_HASH_SALT`, `PROXY_SECRET` set (the app refuses to start without them)
- [ ] `.env` and keys are not in git (`git ls-files | grep .env` shows only `.env.example`)
- [ ] Database URL uses the Supabase Session pooler with `sslmode=require`
- [ ] `alembic upgrade head` succeeded
- [ ] Hospitals imported; demo data **not** seeded
- [ ] Keep-awake ping active
- [ ] Privacy policy and terms reviewed by the project supervisor
- [ ] Defaults confirmed with the supervisor (waiting periods, rare-group list, plan limits, 5 km start radius, quiet hours, alert caps)
