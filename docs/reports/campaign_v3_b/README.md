# Campaign v3, batch B — transients, the third hybrid, and the definition the testbed can afford

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/campaign_v3_b/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

Three machines as always (X lab, Y home, Z laptop), medium workload, 720p60 unless stated, 5 s warm-up.
**18/18 runs valid, 0 retries.** Two halves: the **tail set** (4 spikes + the Offload-C placement gap, 3
repeats each) and the **1080p30** cell (3 repeats, `--min-z-fps 29` because the plan declares 30 fps).

## B1 — a 300 ms transient on the X↔Y leg, 5 s at t = 25

| cell | e2e p50 | min–max | **p90** | max | Z fps | CPU core % X/Y/Z |
|---|---|---|---|---|---|---|
| All Cloud | 77.35 ms | 72.55–80.90 | **170.70** | 576.7 | 60.0 | 91 / 5 / 65 |
| All Edge | **21.30 ms** | 21.30–21.60 | 23.95 | 31.8 | 60.0 | 0 / 88 / 67 |
| client_render | **11.90 ms** | 10.50–11.90 | 13.30 | 38.4 | 60.0 | 0 / 6 / 18 |
| legacy auto | 20.60 ms | 16.40–21.50 | 23.60 | 28.0 | 60.0 | 1 / 95 / 59 |

**The transient is filtered by placement, not by a fallback.** The spike is injected on the X↔Y leg, so it
costs +93 ms of p90 (and a 577 ms worst case) on All Cloud, while All Edge (+2.7 ms of p90) and
client_render (+1.4 ms) barely notice it: they never cross that leg. No mode switch, no recovery window —
the placement simply has nothing on that link to lose.

Two caveats to quote with it:
- These plans carry **no baseline delay event**, unlike the campaign plans, so the absolute numbers are the
  real link's own RTT (which flapped 33–104 ms this session) and are **not** comparable with campaign v3's
  185.80 ms All Cloud row. Read this table as *transient response*, not as latency.
- The `legacy` row is **not a fallback-switching measurement**: Y at 95 % of a core with X at 1 % means the
  legacy logic had already switched to the edge before the test began (its shipped 80/50 ms thresholds are
  tighter than this link). The switching behaviour with calibrated thresholds is in
  `docs/reports/legacy_fallback/`.

## B1 — Offload C: the missing hybrid (A, B, C on X · D, E on Y)

| placement | e2e p50 | min–max | e2e − n·rtt | p90 | **ticks/s** | CPU X/Y/Z |
|---|---|---|---|---|---|---|
| **custom A,B,C→X · D,E→Y** | **56.50 ms** | 55.70–59.55 | −10.50 ms | 81.06 | **17.1** | 1 / 34 / 29 |

The third hybrid point, and the one that shows the price of a *pixel* crossing: keeping C on the cloud and D
on the edge means every tick ships rendered pixels X→Y, so the flow gate drops to about **1/RTT → 17.1
tick/s** (against 60 for All Edge and All Cloud, and 60.0 for client_render). `e2e − n·rtt` is negative
because the app-level ping carries X's own render+encode queueing, which is why the tick rate, not that
column, is the honest read for a flow-controlled chain.

**Placement summary it completes** (same machines, `e2e` from the matching sessions):

| where D runs | configuration | e2e | tick/s |
|---|---|---|---|
| X (cloud) | All Cloud / Offload A-B | 185.80 / 159.40 ms | 60 |
| **X sim + Y render** | **Offload C** | **56.50 ms** | **17.1** |
| Y (edge) | All Edge | 16.80 ms | 60 |
| Z (client) | client_render | 8.00 ms | 60 |

## B2 — 1080p at 30 fps: the definition the testbed *can* afford

| cell | n | e2e p50 | min–max | spread | p90 | **Z fps** | Z decode + present | Y render + encode | CPU Y / Z |
|---|---|---|---|---|---|---|---|---|---|
| All Edge, **1920×1080 @ 30 fps** | 3 | **35.30 ms** | 35.20–36.25 | 3.0 % | 44.80 | **30.0** | 8.8–9.3 + 2.5 ms | 3.5 + 10.5–10.7 ms | 1.04 / 0.67 cores |

This is the counterweight to the stress set: **1080p60** fails on this testbed (All Edge 46–50 fps, Z decode
12.1 ms of a 16.7 ms budget), but **1080p30 holds 30.0 fps in every repeat** with the client at 67 % of one
core and the edge at ~1.04 cores. Halving the presentation rate halves the codec load, and 1080p becomes
comfortable — which is the honest way to state the 1080p conclusion: *the codec, not the resolution, is what
this rig cannot afford at 60 Hz.* (And with the codec removed, 1080p60 runs at 60.0 fps —
`docs/reports/campaign_v3/`.)

## Files

- `comparison_spikes_offload_c.md` / `.csv` / `.png` — the B1 table and figure (5 cells × 3 repeats).
- `comparison_1080p30.md` / `.csv` / `.png` — the B2 cell.
- `manifest_spikes_offload_c.json`, `manifest_1080p30.json` — session manifests (commit, hosts, link probe,
  report ids).
- `runs/<id>/` — all 18 raw reports.
- Plans: `ws5_spike_{all_cloud,all_edge,client_render,legacy}.json`, `ws5_offload_c.json`,
  `ws5_1080p30_all_edge.json`.
- Reproduce: see the two `run_matrix.py` command lines in `manifest_*.json` (`--repeat 3`, plus
  `--min-z-fps 29` for the 1080p30 cell).
