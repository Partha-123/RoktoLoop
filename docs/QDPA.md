# QDPA — Quota- and Deadline-Aware Phased Donor Alerting

**Code:** `backend/roktoloop_core/qdpa.py` (pure function `decide`) · **Tests:** `backend/tests/test_core.py` · **Simulator:** `simulation/sim.py`

## What it does

For one blood request, QDPA answers four questions every time it is asked:

1. **Should we stop?** Yes if the request is closed, the deadline has passed, or `units + 1 backup` donors have confirmed.
2. **Should we wait?** Yes if all units are covered (only the backup is missing), if the pacing interval since the last wave has not elapsed, or if enough alerts are still waiting for an answer.
3. **How many donors next?** `N = min(max_wave, ceil(units_left × (1 + margin) / p̂) − pending)`.
4. **How far?** Start at the urgency's initial radius (5 km by default); grow by `radius_step` until the ring holds `N` fresh donors or the urgency's cap is reached.

If no eligible donor is left within the cap (or the wave limit is reached) and nothing is pending, the request is **escalated** to volunteers.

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

* compatible blood group (`blood.compatible_donor_groups`)
* past the donation interval (`blood.check_eligibility`, 120 days by default, configurable)
* within the urgency's radius cap (PostGIS `ST_DWithin` in the app)
* allowed by fatigue rules (`fatigue.can_alert`): opt-out, pause, quiet hours (critical only with the donor's consent), 2 per 24 h, 6 per 30 days, 2 h minimum gap; donors may set lower limits
* ordered by `ordering.rank_candidates`: estimated arrival time first, exact group before universal O−, verified and responsive donors slightly earlier, recently alerted donors later

Declining a request never lowers a donor's rank.

## Configuration (`QDPAConfig`)

| Setting | Default | Meaning |
| --- | --- | --- |
| `initial_radius_km` | 5 (all urgencies) | First ring around the hospital |
| `radius_step_km` | 3 / 3 / 5 | Growth per expansion (normal / urgent / critical) |
| `radius_cap_km` | 10 / 15 / 20 | Never alert beyond this |
| `prior_confirm_rate` | 0.10 | Starting p̂ (assumption) |
| `min_interval_min` / `max_interval_min` | 30–120 / 15–60 / 8–30 | Pacing bounds |
| `margin` | 0.5 | Over-ask on units still needed |
| `backup_donors` | 1 | Spare confirmation before stopping |
| `max_wave_size` | 25 | Upper bound per wave |
| `max_waves` | 8 | Then escalate |

All are plain values meant to be edited by an admin and swept in the simulator. None is claimed optimal.

## What is and isn't claimed

* Phased alerting itself is **not new**. Community first-responder systems already use it (St John NZ, GoodSAM).
* RoktoLoop's contribution is **adapting** it to blood requests (k donors, hours-long deadlines, eligibility windows, donor fatigue). It is evaluated **in simulation** against broadcast and fixed-ring alerting.
* Simulator donor behaviour is assumed and swept. Results are simulation results, not real-world performance.
