# Experiment 1 — first simulation results (25 Nov 2026)

**These are simulation results under assumed donor behaviour, not real-world performance.** 3 seeds per cell, one synthetic 30-day month each. Raw numbers are in `results.csv`, the log in `run.log`.

World: Dhaka core = 3,000 donors within 12 km, 15 requests/day, 4 hospitals. District town = 700 donors within 12 km, 2 requests/day, 1 hospital. `p` = assumed chance a donor at 0 km confirms after viewing. Fatigue = how much each alert in the last 30 days lowers that chance.

## Dhaka core, p = 0.15, fatigue 0.03 (middle scenario)

| Policy | Fill rate | Alerts per filled request | Median minutes to 1st confirm | Alerts per donor in month (p95 / max) |
| --- | --- | --- | --- | --- |
| P0 broadcast 5 km | 0.48 | 217 | 6 | 89 / 314 |
| P1 fixed rings 2/5/10 km | 0.61 | 507 | 24 | 202 / 298 |
| P2 QDPA | 0.61 | 44 | 23 | 22 / 71 |
| P3 QDPA + fatigue budget | 0.56 | 47 | 24 | 6 / 6 |

## What the sweep shows (all 32 cells)

1. **QDPA cuts alert volume sharply at equal or better fill.** Alerts per filled request fall by roughly 4–11× against broadcast and fixed rings in every cell with p = 0.15. Fill is equal to rings and equal to or above broadcast.
2. **The cost is speed to the first donor.** Broadcast gets a first confirmation in about 5–10 minutes. QDPA takes 14–23 minutes at p = 0.15 and up to about 70 minutes at p = 0.05.
3. **The fatigue budget works as designed but is too strict as set.** It caps every donor at 6 alerts a month (vs up to ~300 under broadcast). With rare confirmations (p = 0.05) in busy Dhaka it halves fill (0.48 → 0.25), because the eligible pool runs dry. At p = 0.15 it costs 4–5 points of fill.
4. **Broadcast suffers most when fatigue is real.** Its fill drops from 0.63 to 0.48 (Dhaka, p = 0.15) once alerts erode willingness. QDPA drops only 0.64 → 0.61.

## Implications for the report

* RQ1 is supported in simulation: fewer alerts without lower fill. State the slower first confirmation plainly.
* The default 6-alerts-per-30-days cap needs its own sweep (6 / 10 / 15). The trade-off curve "donor load vs fill rate" is the figure to show for RQ2.
* For **critical** requests, consider a larger first wave so time-to-first stays close to broadcast. Test this before changing defaults.

## Known simulator limitations

Assumed blood-group shares and behaviour. Requests are processed one after another, so overlapping requests interact only through history. QDPA steps see the nearest 300 alertable donors. No travel-time variance. 3 seeds only; use 30 for the final report.
