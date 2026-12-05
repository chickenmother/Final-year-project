# Render load — where local rendering stops being viable, and who breaks first

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/render_load/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

**Question.** Campaign v3 showed `client_render` (the client draws the game, the server ships state) beating
every codec-based pattern on a 2D sprite workload. That is only half an argument: a codec exists because the
*client* is the weak end. So — how heavy must the renderer be before local rendering stops holding 60 fps, and
does streaming survive at that point?

**Method.** A plan field `render_overdraw: N` makes the renderer draw the scene **N times per frame at the same
positions**. The pixels, the game state and the bitrate are therefore unchanged (a test asserts a ×4 frame is
*byte-identical* to ×1); only the raster cost scales. That isolates the one axis a heavier renderer really moves
without touching the simulation, the snapshot size or the encoder. Y applies it for its own D stage and forwards
it to Z, so both patterns can be loaded in the same run.

Same three machines, same injected 100 ms, medium workload, 720p60, 5 + 20 s, **2 repeats per cell, 24/24 valid**.
`client_render` = Z renders; All Edge = Y renders and Z decodes.

## The two boundaries

| overdraw | client_render: Z ms/frame | Z fps | All Edge: Y ms/frame | Z fps |
|---|---|---|---|---|
| ×1 (campaign v3) | 1.9 | 60.0 | 6.9 | 60.0 |
| ×2 | 1.65 | 60.0 | 6.94 | 60.0 |
| ×4 | 2.15 | 60.0 | 6.81 | 60.0 |
| ×8 | 2.90 | 60.0 | 10.70 | 60.0 |
| ×16 | 5.75 | 60.0 | 10.91 | 60.0 |
| **×32** | 10.20 | **60.0** | **18.61** | **56.2** |
| **×64** | **19.90** | **49.4** | **27.37** | **34.7** |

Full table (with e2e, implied capacity and per-tier CPU): `comparison_render_load.md`.

1. **The server breaks first, by a factor of about two in load.** All Edge drops out of 60 fps between ×16 and
   ×32 — Y must finish *render + encode* in 16.7 ms, and the encode alone is 5–6 ms. `client_render` still holds
   60 fps at ×32 (Z: 10.2 ms) and only fails at ×64.
2. **So "streaming lets you run a game that is too heavy for the client" is false on this testbed.** For the
   stream to survive, the *server* has to render the same scene; a client-rendered pipeline therefore always has
   ~one encoder's worth of headroom more than a streaming one. The claim that survives is narrower and correct:
   **streaming moves the render off the client, at the price of paying it again (plus encoding) on the server.**
3. **What would reverse it** is the hardware cell already queued: with NVENC the encode leaves the CPU (≈2 ms of
   a dedicated engine instead of 5–6 ms of a core) and with QSV the client's decode drops from 4.8 ms to ~1.5 ms.
   Then the server's per-frame CPU is just the render, and the comparison moves to
   "render on the client's CPU" vs "render on the server + a fixed, bounded codec cost".

## The finding that was not in the plan: overload degrades differently

At ×64 both pipelines are past their budget, and they fail in **completely different ways**:

| at ×64 | fps | e2e p50 | what happens |
|---|---|---|---|
| All Edge | 34.7 | **100.5 ms** | the server is slow, so fewer frames exist; Z's queue stays short and latency stays bounded |
| client_render | 49.4 | **2,888.9 ms** | every tick still ships a snapshot; Z renders them in order and falls further behind — **unbounded** latency |

The video path has a queue cap (30 frames, then it drops and waits for a keyframe), so overload costs *frames*.
The state path has **no backpressure at all**: it keeps its frame rate at 49 fps but the picture Z shows is
~2.9 s old. That is a design gap in this `client_render` implementation, not a property of the idea — the fix is
to drop state messages when the client is behind (the same rule the video path already follows) — and it is the
honest caveat to state next to the latency win: *a state-based client that cannot keep up loses synchrony, not
frame rate.*

## Reading it next to the rest of the dataset

- Campaign v3 (`docs/reports/campaign_v3/`): at the shipped workload (`×1`), client_render is 3.6× cheaper on the
  client and 23× faster than All Cloud. This folder answers **how far that holds**.
- `implied fps` column: `1000 / (the stages the limiting tier must finish)`. It is how headroom above the 60 Hz
  tick is quoted — at ×1, Y's pipeline could sustain ≈145 fps, i.e. the rig has ~2.4× margin at the shipped load.
- CPU columns confirm the mechanism: Z's cores rise with N on client_render (0.18 → **1.00**), Y's on All Edge
  (0.96 → 1.56 at ×32, where its render no longer fits a single core's budget per frame).

## Files

- `comparison_render_load.md` — the table above plus e2e, implied fps and CPU per cell (`tools/render_load.py`).
- `render_load_latency.csv` / `.png` — the aggregated latency table/figure from the same session.
- `manifest.json` — commit, hosts, link probe, per-cell report ids.
- `runs/<id>/` — all 24 raw reports.
- Plans: `tools/plans/ws5_ovd{2,4,8,16,32,64}_{client_render,all_edge}.json`.
- Reproduce:
  `.\venv\Scripts\python.exe tools\run_matrix.py --plan tools\plans\ws5_ovd2_client_render.json --plan tools\plans\ws5_ovd2_all_edge.json … --repeat 2 --aggregate --out logs\reports\render_load.md` then
  `.\venv\Scripts\python.exe tools\render_load.py --manifest logs\reports\render_load.manifest.json`.
