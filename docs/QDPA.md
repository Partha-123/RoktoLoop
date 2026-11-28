# QDPA — Quota- and Deadline-Aware Phased Donor Alerting

**Code:** `backend/roktoloop_core/qdpa.py` (pure function `decide`) · **Tests:** `backend/tests/test_core.py` · **Simulator:** `simulation/sim.py`

## What it does

For one blood request, QDPA answers four questions every time it is asked:

1. **Should we stop?** Yes if the request is closed, the deadline has passed, or the **confirmed** bags reach the required number (pending pledges never count as done).
2. **Should we wait?** Yes if every bag is already held by a confirmed or pending pledge (if a pending pledge is cancelled or expires, alerting reopens), if the pacing interval since the last wave has not elapsed, or if enough alerts are still waiting for an answer.
3. **How many donors next?** `N = min(max_wave, ceil(open_bags × (1 + margin) / (p̂ × units_per_donor)) − pending_alerts)`, where `open_bags = required − confirmed − pending`. So after a donor pledges 2 of 6 bags, the next wave is sized for 4, not 6 (multi-donor fulfilment, see [CONTRIBUTIONS.md](CONTRIBUTIONS.md)).
4. **How far?** Start at the urgency's initial radius (5 km by default); grow by `radius_step` until the ring holds `N` fresh donors or the urgency's cap is reached.

If no eligible donor is left within the cap (or the wave limit is reached) and nothing is pending, the request is **escalated** to volunteers.

**Quiet hours (added 25 Nov 2026).** If the only reason nobody can be alerted is that nearby donors are in quiet hours (23:00–07:00 Bangladesh time, non-critical requests), QDPA **waits until 07:00** instead of escalating, unless the deadline is before then. Before this fix, every request posted at night escalated at once and woke volunteers. In the simulator this one change raised QDPA's fill rate sharply; see `simulation/RESULTS.md`.

## The estimated confirm rate p̂

```
p̂ = (confirmed + prior × w) / (viewed + w)        clamped to [min_confirm_rate, 1]
```

It starts at the configured prior for the urgency (an assumption, default 10%). It moves toward what this request is actually seeing: many views and no confirmations → bigger next wave; quick confirmations → smaller one. This is a simple smoothed average, not machine learning.

## Pacing

```
T = clamp((minutes to deadline − median donor ETA) / waves left,  T_min, T_max)
```

Waves come faster as the deadline gets closer. Each urgency has its own `T_min`/`T_max`.

## Who is eligible to be in a wave (before QDPA sees them)

* compatible blood group for the requested **donation type** (whole blood: red-cell table; platelets: same group by default)
* opted in to that donation type, and **outside every waiting period** for it (`cooldown_rules` over the donor's `donation_records`, see [COOLDOWNS.md](COOLDOWNS.md)). Donors in a waiting period are removed *before* QDPA counts candidates, so wave sizes and "donors left" use the filtered pool. The same check runs again when each alert is sent.
* registry donors marked "emergency only" are skipped unless the request is critical
* within the urgency's radius cap (indexed lat/lon bounding box, then exact haversine distance; PostGIS is not required)
* allowed by fatigue rules (`fatigue.can_alert`): opt-out, pause, quiet hours (critical only with the donor's consent), 2 per 24 h, 6 per 30 days, 2 h minimum gap; donors may set lower limits
* ordered by `ordering.rank_candidates`: estimated arrival time first, exact group before universal O−, verified and responsive donors slightly earlier, recently alerted donors later

Declining a request never lowers a donor's rank.

## Rare groups, scarcity and recurring plans (added 29 Nov 2026)

* **Rare or scarce requests** use the `rare_group` profile: a wider first ring, a higher cap and bigger waves. `decide(..., scarce=True)` jumps straight to the cap instead of stepping (reason `SCARCE_WIDENING`). A request is scarce when eligible donors within the cap are fewer than `scarce_threshold`, or donors in the current ring are fewer than the open bags.
* **Rare-registry donors** within their own travel radius count as inside every ring (`always_in_ring`). Verified ones rank first; unverified rare claims rank lower.
* **Recurring-plan cycles** first run a *pool phase* (reason `POOL_PHASE`): only the plan's pool, in rotation order. After it, normal QDPA runs for the bags still open.

Details: [RARE-AND-RECURRING.md](RARE-AND-RECURRING.md).

## Configuration (`QDPAConfig`)

| Setting | Default | Meaning |
| --- | --- | --- |
| `initial_radius_km` | 5 (all urgencies) | First ring around the hospital |
| `radius_step_km` | 3 / 3 / 5 | Growth per expansion (normal / urgent / critical) |
| `radius_cap_km` | 10 / 15 / 20 | Never alert beyond this |
| `prior_confirm_rate` | 0.10 | Starting p̂ (assumption) |
| `min_interval_min` / `max_interval_min` | 30–120 / 15–60 / 8–30 | Pacing bounds |
| `margin` | 0.5 | Over-ask on units still needed |
| `expected_units_per_donor` | 1.0 | Bags assumed per pledging donor when sizing waves (conservative) |
| `prior_weight` / `min_confirm_rate` | 10 / 0.02 | How strongly p̂ sticks to the prior; floor that prevents huge waves |
| `max_wave_size` | 25 | Upper bound per wave |
| `max_waves` | 8 | Then escalate |

All are plain values meant to be edited by an admin and swept in the simulator. None is claimed optimal.

## What is and isn't claimed

* Phased alerting itself is **not new**. Community first-responder systems already use it (St John NZ, GoodSAM).
* RoktoLoop's contribution is **adapting** it to blood requests (k donors, hours-long deadlines, eligibility windows, donor fatigue). It is evaluated **in simulation** against broadcast and fixed-ring alerting.
* Simulator donor behaviour is assumed and swept. Results are simulation results, not real-world performance.
