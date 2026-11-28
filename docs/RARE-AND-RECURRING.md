# Rare blood groups, the rare donor registry, and recurring-patient plans

## 1. Rare and scarce groups

**Rarity is data-driven.**
* **Static list.** Admins choose the groups treated as rare (Admin → Cooldowns & rare groups). The default is the RhD-negative groups **A−, B−, AB−, O−**; the project owner confirms the final list.
* **Dynamic scarcity.** For every QDPA run, the request counts as scarce when either:
  * fewer eligible donors are found within the urgency's radius cap than `scarce_threshold` (default 5), or
  * fewer eligible donors are inside the current ring than the bags still open.

**Why RhD-negative.** Studies of Bangladeshi blood donors and patients report RhD-negative at roughly **2–5 %** of people. Examples found while checking:
* KYAMC Journal (BanglaJOL), https://www.banglajol.info/index.php/KYAMCJ/article/view/88164/59972
* "Distribution of phenotypic and genotypic ABO and rhesus blood groups among Bangladeshi population", https://core.ac.uk/works/121991834

Figures differ by place and sample. Check the exact number in the source before quoting it in the report. RoktoLoop does not hard-code any prevalence number.

### "rare_group" policy profile (admin-editable, `/admin/policy`)

| Value | Default | Effect |
| --- | --- | --- |
| `rare_initial_radius_km` | 10 | first ring is at least 10 km (normal: 5) |
| `rare_radius_cap_km` | 40 | furthest ring (normal: 10–20 by urgency) |
| `rare_wave_multiplier` | 2.0 | over-ask margin and maximum wave size × 2 |
| `scarce_threshold` | 5 | fewer eligible donors than this = scarce |
| `registry_min_aggregate` | 5 | smallest count ever shown in registry totals |

When the request is rare or scarce, QDPA (`decide(..., scarce=True)`) jumps straight to the cap instead of growing ring by ring. The reason shown to staff is `SCARCE_WIDENING`. The requester is told once, calmly and honestly:

> "{group} is a rare group and few donors are nearby, so we are searching a wider area. Sharing the request and contacting the hospital blood bank also helps."

The request page shows the same note with a share button and the sentence "We can't promise a donor will be found."

What still applies to rare requests:
* Waves are sized on the **bags still open**, and alerts stop the moment the request is fulfilled.
* Fatigue limits, waiting periods, opt-outs, quiet hours (except critical requests for donors who allow night alerts) and "emergency only" are all still respected. Tested: a donor with alerts switched off is never alerted.

## 2. Rare donor registry

* **Who can join.** Only donors whose group is on the rare list. Joining needs **explicit consent** (a tick box) and leaving is always one tap. If a donor changes to a non-rare group, membership ends automatically.
* **Settings.**
  * **Travel radius**: 20–200 km (default 40). The registry donor is reachable for rare requests up to this distance, even beyond the normal cap.
  * **Emergency only**: then only *critical* requests reach them, for any request.
  * **Preferred channel**: app, push or email (stored; delivery uses the existing channels).
* **Ranking.**
  * Registry donors whose group is **verified** (an admin check or at least one verified donation) get a priority bonus (`RARE_REGISTRY`).
  * **Unverified** rare claims are ranked lower and flagged (`RARE_GROUP_UNVERIFIED`), never silently trusted.
  * Admins can confirm a group: `POST /api/admin/donors/{id}/verify-group`. Changing blood group in the profile clears this check.
* **Privacy.**
  * Membership is never public. Normal users only see totals by group (and optionally district), and any count under 5 shows as "fewer than 5".
  * Admins see aggregate statistics and gaps ("no registered AB− donor in district X").
  * A named list needs a written reason, shows masked phones, and every view is audited (`registry_members_viewed`).
  * Registry donors' location is the same ~500 m grid cell as every donor, never the exact point.

## 3. Recurring-patient plans (thalassemia and others)

**A plan** belongs to the requester or guardian and holds:
* group, bags per cycle (1–4), donation type and hospital;
* **interval in days (7–180)**, labelled "set this according to your doctor's advice". RoktoLoop never decides transfusion intervals;
* start date, optional end date, how many days before the due date to open the request (1–10), and notes for donors;
* patient **first name or nickname only**, and an optional private condition label that donors and the public never see;
* status: active, paused, ended, or suspended by an admin.

**Cycles.**
* Each cycle becomes a normal blood request through the existing request lifecycle, multi-donor contributions, QDPA and notifications. It is created `lead_days` before the due date with urgency **normal** and a deadline of 10:00 Dhaka time on the due date.
* Cycle requests are `restricted`. They are never in the public list, and only these people can open them:
  * the requester;
  * staff, and that hospital's staff;
  * pool members;
  * alerted donors and contributors.

**Donor pool.**
* Donors join with the requester's **invite link or code** (`/join/<code>`). The preview shows only the alias, group, type, interval and hospital. Joining is explicit consent.
* Donors can pause (for example two weeks) or leave at any time. The requester can remove members and replace the link.
* **Pool first.** For each cycle, pool members are alerted before anyone else, during a pool phase of up to `pool_first_hours` (24). The phase always ends at least `plan_fallback_hours` (48) before the deadline.
* **Rotation** (`roktoloop_core/pool.rotation`, transparent rules, no ML):
  1. only members eligible for the type on the due date;
  2. members who have rested longest come first;
  3. then a smoothed reliability score: verified plan donations ÷ plan alerts.

  The top `bags × pool_overask` (default 2) are alerted first. The rest of the eligible pool is alerted halfway through the pool phase. Waiting periods, preferences and fatigue limits still apply.
* **Fallback.** When the pool phase ends, normal QDPA runs for the **remaining bags only**. Tested: 1 of 2 bags confirmed by the pool, then a nearby non-pool donor was alerted for the last bag.
* **Pool health.** `min donors = bags × ceil(waiting days ÷ interval)`, with "recommended" adding 50 %. Example: 1 bag every 21 days with a 90-day whole-blood wait → at least 5 donors, about 8 recommended. A 6-cycle forecast (assuming everyone says yes) shows which cycles would be short. The requester and the admins see the warning "Your group is too small for this schedule."

**Badges.** Plan donations count like any other verified donation. The extra **Regular donor** badge is for 3 verified plan donations (configurable).

**Admin.**
* List plans with flags: `SHORT_INTERVAL` (< 14 days), `MANY_PLANS_SAME_REQUESTER` (≥ 3), `PHONE_USED_BY_OTHER_ACCOUNT`, `HIGH_MONTHLY_VOLUME`.
* See pool health.
* Suspend or reactivate with a note (audited).
* Requesters are limited to `plan_max_active_per_requester` (3) active plans and 5 new plans per day.

## 4. Scheduler (free-tier approach)

There is no Celery and no Redis. `services/recurring.run_scheduler`:
1. generates due cycles for every active plan;
2. sends "you can donate again" reminders.

It runs:
* **in the existing in-process worker**, at most every 5 minutes;
* optionally from a free external cron (cron-job.org) via `POST /api/internal/scheduler` with header `X-Cron-Secret`. This endpoint is off (404) unless `CRON_SECRET` is set.

**Idempotent.**
* Every cycle is a row keyed `UNIQUE (plan_id, cycle_no)`, created under a row lock on the plan, one transaction per plan. Running it twice, or from both triggers at once, cannot create a duplicate. Tested with repeated runs.
* **Missed runs are not silent.** If the worker slept past a due date (Render's free instance sleeps without the keep-awake ping), that cycle is recorded as `missed` and the requester gets `PLAN_CYCLE_MISSED` ("please create a request if blood is still needed"). Cycles still in the future are created normally on the next run.

**Limitation.** Timing depends on the free instance being awake, so the keep-awake ping in [DEPLOYMENT.md](DEPLOYMENT.md) matters more now.
