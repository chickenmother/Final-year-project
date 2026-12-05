# Client render load — the crossover that makes streaming worth doing

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/client_load/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

**The question this answers.** The render-load sweep (`docs/reports/render_load/`) showed that with the *same*
renderer on both ends the server saturates first, so raising the game's demand never makes streaming win:

```
streaming wins  ⇔  render_client − render_server > encode
```

On equal hardware the left side is 0 and the right is ~4.7 ms — streaming loses by exactly one encoder, at any
load. So the missing ingredient is not *more demand*, it is **asymmetry**: a client whose renderer costs more
than the server's. That is what a weak client (no usable GPU path) or a 3D title actually is.

**How it was measured.** A second plan field `client_overdraw` loads **only End Z's renderer**, while Y stays at
×1. Same scene, same pixels, same bitrate, same state — the only change is that the client's per-frame render
cost rises along a line we measured (≈0.28 ms per pass, intercept ≈1.1 ms). Sixteen runs, two per cell, in two
sessions, with a plain All Edge cell in the same session as the baseline.

## The curve

| client overdraw | Z render + present | Z CPU | Z fps | client_render e2e | verdict |
|---|---|---|---|---|---|
| ×1 (shipped) | 1.9 ms | 19 % | 60.0 | 8.00 ms | local rendering is 3.9× cheaper than decoding |
| ×4 | 2.3 | 23 % | 60.0 | 8.70 | still cheaper |
| ×8 | 3.2 | 25 % | 60.0 | 11.95 | still cheaper |
| ×12 | 4.3 | 33 % | 60.0 | 12.35 | still cheaper |
| ×16 | 5.6 | 39 % | 60.0 | 15.45 | still cheaper (decode path is 7.4) |
| **×32** | **9.9** | **65 %** | 60.0 | 16.65 | **streaming is now cheaper** (All Edge: 60 % CPU) |
| **×48** | **14.2** | **91 %** | 60.0 | 32.30 | streaming ~1.5× cheaper |
| **×64** | **18.8** | **100 %** | **52.2 ✗** | **1,952 ms** | **streaming is the only smooth option** (All Edge: 60.0 fps) |

Baseline in the same session: **All Edge, ×1 → Z 7.4 ms/frame, 60 % of one core, 20.60 ms e2e, 60.0 fps.**

## What it establishes

1. **The crossover is where the client's own render passes the decode path**: 0.28·N + 1.1 = 7.4 ⇒ **N ≈ 22**,
   i.e. a client render cost of **~7 ms/frame**. Above it, streaming is the cheaper client option; below it,
   rendering locally is (which is why the shipped 2D game is a client-render win).
2. **Streaming becomes the *only* option** when the client's render exceeds the 16.7 ms budget, measured at
   ×64 (18.8 ms → 52.2 fps). All Edge in the same session held 60.0 fps.
3. **That band is exactly where real games live.** A 3D title on a client without a usable GPU path costs
   ~10–50 ms/frame, i.e. ×12–×60 of a 2D sprite blit — inside the region where the table says streaming wins.
   So the honest headline is: *our 2D workload sits on the local-rendering side of the crossover; a 3D
   workload sits on the streaming side; the boundary is a measured number (~7 ms of client render per frame at
   720p60), not an opinion.*
4. **The ×64 row is flagged ✗ by the validity gate** (`z_fps 52.2 < 54`) — that is the finding, not a fault:
   past its budget the state path keeps a frame rate and loses synchrony (e2e 1.95 s), the no-backpressure
   behaviour documented in `render_load/`.
5. **The client's CPU tracks its render linearily** (19 → 100 % of one core across the sweep), which is the
   independent confirmation that `client_overdraw` really loads the client and nothing else: Y stayed at
   4–8 % and Z's decode stayed absent throughout.

## Caveats

- This is a **synthetic** render load: N× the same scene, pixel-identical. It models "the client's renderer is k
  times more expensive", not a 3D pipeline's *structure* (z-buffer, shading). As a cost model it is the right
  shape; as a 3D benchmark it is not, and the report says so.
- The asymmetry is created **by loading the client**, not by making the server faster. The symmetric case is
  measured in `render_load/` and the hardware case in `hardware_codec/` — between them they bound the claim.
- One client, one link; `rtt_zy` 2–10 ms during these sessions, which is inside the e2e spread of the low-load
  rows.

## Files

- `comparison_client_load_low.md` / `_high.md` (+ `.csv`, `.png`) — the aggregated tables for ×4–×16 and
  ×32–×64, each with the All Edge baseline in the low session.
- `manifest_low.json`, `manifest_high.json` — session manifests (commit, hosts, report ids).
- `runs/<id>/` — all 16 raw reports.
- Plans: `tools/plans/ws5_cliovd{4,8,12,16,32,48,64}_client_render.json`.
- Reproduce:
  `tools/run_matrix.py --plan tools\plans\ws5_cliovd32_client_render.json --plan tools\plans\ws4_2_wan_100ms_all_edge.json --repeat 2 --aggregate`.
