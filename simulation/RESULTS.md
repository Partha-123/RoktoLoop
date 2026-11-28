# Experiment 1 — simulation results (28 Nov 2026)

**These are simulation results under assumed donor behaviour, not real-world performance.** 3 seeds per cell, one synthetic 30-day month each. Raw numbers: `results.csv` (main run), `results-no-quiet-wait.csv` (ablation). Logs: `run.log`, `run-no-quiet-wait.log`. The earlier 25 Nov run is kept as `RESULTS-2026-11-25.md` / `results-2026-11-25.csv` for the record; it is superseded (see "What changed since 25 Nov").

World: Dhaka core = 3,000 donors within 12 km, 15 requests/day, 4 hospitals. District town = 700 donors within 12 km, 2 requests/day, 1 hospital. `p` = assumed chance a donor at 0 km confirms after viewing. Fatigue = how much each alert in the last 30 days lowers that chance. Quiet hours 23:00–07:00 apply to every policy, and **every policy waits for the morning** if a request arrives during them (fair comparison).

```bash
python3 simulation/sim.py                       # main run (≈ 7 min)
python3 simulation/sim.py --no-quiet-wait --out simulation/results-no-quiet-wait.csv   # ablation
```

## Dhaka core, p = 0.15, fatigue 0.03 (middle scenario)

| Policy | Fill rate | Alerts per filled request | Median minutes to 1st confirm | Alerts per donor in month (p95 / max) |
| --- | --- | --- | --- | --- |
| P0 broadcast 5 km | 0.58 | 238 | 13 | 118 / 420 |
| P1 fixed rings 2/5/10 km | 0.83 | 378 | 34 | 214 / 364 |
| P2 QDPA | **0.89** | **51** | 69 | 36 / 134 |
| P3 QDPA + fatigue budget | 0.60 | 46 | 52 | 6 / 6 |

## What the sweep shows (all 32 cells)

1. **QDPA sends far fewer alerts in the city.** Per filled request in Dhaka, QDPA uses about 4–5× fewer alerts than broadcast and 4–7× fewer than fixed rings at p = 0.15 (2–3× and 4–6× at p = 0.05). In the small town, where a 5 km broadcast only reaches a few donors anyway, the saving against broadcast is small (1.1–1.3× at p = 0.15, none at p = 0.05) but still about 1.5–2.7× against rings.
2. **Fill: QDPA wins when donors respond reasonably, rings win when they rarely do.** At p = 0.15 QDPA has the highest fill in all four cells (0.88–0.94 vs rings 0.81–0.91, broadcast 0.47–0.82). At p = 0.05 fixed rings fill more (e.g. Dhaka 0.88 vs 0.73; town 0.72 vs 0.64), but at 2–6× the alert volume. QDPA's fill is above broadcast in every cell.
3. **The cost is time to the first confirmation.** Broadcast gets a first yes in about 7–22 min, rings 23–40 min, QDPA 34–69 min at p = 0.15 and 80–129 min at p = 0.05. Part of this is requests posted at night waiting until 07:00, which is the intended behaviour, not a delay of the algorithm itself.
4. **The fatigue budget (6 alerts/30 days) is too strict as set.** It holds every donor at exactly 6 alerts a month (vs up to 420 under broadcast), but costs 11–46 fill points against plain QDPA, most in busy Dhaka with rare confirmations (0.73 → 0.27).
5. **Waiting out quiet hours matters a lot for QDPA** (ablation below).

## Ablation: what the quiet-hours wait is worth

Same code and seeds, with `--no-quiet-wait` (a request posted at night is escalated immediately for QDPA; baselines skip their night stages and never retry).

| Dhaka, p = 0.15, fat 0.03 | Fill, with wait → without | Escalated share | Median min to 1st confirm |
| --- | --- | --- | --- |
| Broadcast | 0.58 → 0.48 | 0 → 0 | 13 → 6 |
| Fixed rings | 0.83 → 0.64 | 0 → 0 | 34 → 23 |
| QDPA | 0.89 → 0.61 | 0.04 → 0.35 | 69 → 23 |
| QDPA + fatigue | 0.60 → 0.56 | 0.32 → 0.40 | 52 → 24 |

Without the wait, about a third of QDPA requests escalated and stopped, mostly ones posted at night. With it, QDPA's fill rises 0.61 → 0.89 at the cost of a slower first confirmation. The no-wait QDPA row reproduces the 25 Nov numbers exactly (0.61 / 44 alerts / 23 min), which confirms that the quiet-hours wait explains the QDPA difference.

## What changed since 25 Nov, and why the old table is superseded

* QDPA now waits until 07:00 instead of escalating when donors are only blocked by quiet hours (same rule as the live app).
* The baselines were given the same morning retry. Without it the comparison was unfair to them.
* The 25 Nov fixed-rings figures (e.g. 507 alerts per filled request in the middle cell) cannot be reproduced with the current code even with the wait switched off (327). They most likely came from an earlier simulator version. Use only the figures above.

## Implications for the report

* **RQ1 (fewer alerts without lower fill):** supported in the city at p = 0.15. At p = 0.05, QDPA trades some fill against rings for 1.5–6× fewer alerts. In a small town the alert saving against broadcast is small. State all three.
* State the slower first confirmation plainly. For **critical** requests, test a larger first wave so time-to-first stays closer to broadcast.
* **RQ2 (donor load vs fill):** sweep the monthly cap (6 / 10 / 15) and show the trade-off curve.
* Use 30 seeds for the final figures (3 here).

## Known simulator limitations

Assumed blood-group shares and behaviour. Requests are processed one after another, so overlapping requests interact only through donor history. QDPA steps see the nearest 300 alertable donors. No travel-time variance. 3 seeds only.
