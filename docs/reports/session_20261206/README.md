# Session 2026-12-06 — the full option-B rerun, on one build

The session that ran the whole planned matrix back to back: `campaign_v3` (30), `grid_tier1` (33,
the eleven new combinations × 3), the four spike cells (12), Offload C (3), 1080p30 (3),
`render_load` (24), `client_load` (16) and `stress_matrix` (10). **131 quoted runs** in
`runs/`, 17:04:55–19:35:44.

This is the dataset `docs/tests_result.md` is generated from. Everything in it was measured with
`environment.machine` present (whole-machine load, RAM and the busiest three processes per tier), the
build identity recorded per tier, the client's focus flag, and the achieved in-flight bitrate.

## Build — and the caveat that goes with it

| tier | commit | note |
|---|---|---|
| Middle Y | `b5ccad3` | |
| End Z | `bb58464` | **one commit behind Y** — the tiers did not agree during this session |
| Cloud X | not recorded | X reports its protocol string (`ws3.5`), not a commit hash; that gap is why later sessions compare `environment.builds` |

The two faults this session exposed — a negative tick rate after a state rollback, and `0.0 ms`
recorded for latency that was never measured — were fixed **after** it (`5ae916d`), so the affected
rows here were produced by pre-fix code. They are still worth archiving because the machine-load
record cannot be reconstructed after the fact; they are *not* the evidence for the fix. Later
sessions re-measure on a single commit.

## What the session established

- `present` reads **0.3 ms** with the client window in the foreground on this build (the 1.4 ms in
  older rows was the pre-1:1-sizing window), so the client-render rows moved by −26 %.
- The **1080p60 streaming cells fail**, and each is now labelled rather than given a number: All
  Cloud 4.1 fps with ~6.8 s of backlog, Offload A/B 4.5 fps with **no latency measured at all** (the
  client never presented a frame), Offload C 6.5 fps with a state rollback.
- `super stress – All Cloud ×32` held **60.0 fps / 162 ms** here, against 58.9 / 235 ms in the
  previous session and 40.1 / 981 ms before that: the knife-edge cell now has three observations,
  which is the boundary claim rather than a contradiction.
- The `grid_tier1` block is the first time the eleven 720p60/1080p60 streaming + spike combinations
  were measured under the same protocol as the campaign.

## Excluded from `runs/` — and why

Three further run folders exist in the working tree and are **not** in this archive:
`20261206-163739`, `20261206-165820`, `20261206-170333`. All three are the same plan
(`ws4_2_wan_100ms_all_edge`, medium 720p60) and were the pre-session probes; `campaign_v3` already
measures that cell five times, so including them would silently turn it into n = 8 and make one row
of the table incomparable with the rest. They remain in `logs/reports/` for inspection.

## Tables

| file | what |
|---|---|
| `comparison_campaign.md` / `.csv` / `.png` | the six ladder cells × 5 |
| `comparison_grid_tier1.*` | the eleven new grid combinations × 3 |
| `comparison_spikes.*` | the four spike cells × 3 |
| `comparison_offload_c.*`, `comparison_1080p30.*` | the two single-cell checks × 3 |
| `comparison_render_load.*` | overdraw ×2…×64, client render and All Edge |
| `comparison_client_load.*` | client raster passes ×4…×64 |
| `comparison_stress.*` | ×32 on every placement |
| `manifest_*.json` | one per table: commit, host, URIs, every cell's report id, validity |
| `sheets.md` | every run behind every median (`tools/results_sheet.py --full`) |
