# The legacy whole-pipeline fallback — the baseline this work improves on

Before task placement, the system could only move the **entire** pipeline. Y sat as a proxy: X ran A–E
while the link was healthy, and if the X↔Y round trip stayed above **HIGH_MS** for **BAD_COUNT**
consecutive probes (3 × 200 ms ≈ 0.6 s), Y took over all five stages and streamed from there
(`EDGE Y`). It returned to the cloud only after the RTT had been below **LOW_MS** for **RECOVER_S**
(3 s).

Re-run on the three machines (medium, 720p60, legacy placement, `mode: auto`, delay **0 → 200 ms** at
t=10 s held 15 s → 0):

![switch and recovery](legacy_switch_recovery.png)

| what the figure shows | value |
|---|---|
| injected delay | 200 ms between t=10 s and t=25 s |
| **switch X → Y** | measured at **t ≈ 11.6 s**, i.e. **~1.4–2 s** after the delay was applied |
| latency *before* the switch (on X) | ~120–250 ms, climbing with the RTT |
| latency *after* the switch (on Y) | **~20–30 ms** — and it stays there while the RTT is still ~300 ms |
| **recovery Y → X** | at **t ≈ 28.8 s**, i.e. **~3.8 s** after the delay was cleared |
| X's frame rate during fallback | **0 fps** (X is paused — its whole pipeline is idle) |
| run summary | e2e p50 65.05 ms, p90 103.32 ms, `rtt` p50 71.8, Z 60 fps, gate `ok` |

**This is the point of the comparison.** The fallback does recover the edge latency (~20–30 ms), but it
can only do it by moving **everything**: it costs ~2 s to react, ~4 s to return, it leaves X completely
idle while it lasts, and there is nothing in between — a single degraded leg costs the whole cloud
pipeline. Task placement (Offload A/B, All Edge, client render) is the answer to exactly that
granularity problem.

## Calibration lesson (also captured here)

`table_default_thresholds.md` is the **same plan run with the shipped defaults** (HIGH 80 / LOW 50) on
this link, whose baseline RTT is ~100 ms:

> `| legacy | 20261201-150445 | ... | e2e 19.70 ms | .. | 0 / 60 / 60 | ok |`

Y switched to `EDGE Y` **before the test even started** (rtt 104 ms > 80) and never went back — the row
looks fine but it is not a cloud measurement at all. The figure above needed the thresholds calibrated
to the link (**HIGH 200 / LOW 170**, i.e. baseline + 35 / + 15 per the README rule). Always calibrate
`FYP_HIGH_MS`/`FYP_LOW_MS` before quoting a legacy run, and check `mode_final` in the report.

## Files

- `legacy_switch_recovery.png` — the time-series figure (input→display, RTT, injected delay; fps and
  which tier is active).
- `table_calibrated.md`, `table_default_thresholds.md` — the two single-run tables.
- `runs/20261201-150620/` (calibrated) and `runs/20261201-150445/` (defaults) — raw reports (.json,
  .csv, .png).
- Plan: `tools/plans/ws4_3_legacy_auto.json` (medium, 5+40 s, delay 200 ms at t=10 s for 15 s).
- Reproduce:
  `$env:FYP_HIGH_MS=200; $env:FYP_LOW_MS=170` on **Y**, then
  `.\venv\Scripts\python.exe tools\run_matrix.py --plan tools\plans\ws4_3_legacy_auto.json --repeat 1`.
