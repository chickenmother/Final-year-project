# Stress matrix — every pattern at the same render load (overdraw ×32)

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/stress_matrix/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

One cell per pattern on the test matrix, all at the **same** scene load (the renderer draws each frame 32×, the
pixels unchanged), same machines, same 100 ms injection, medium workload, 720p60, 20 s, 2 repeats.
Purpose: verify that the stress knob reaches *whichever tier renders* — and compare the patterns under it.

| pattern | renders on | e2e p50 | Z fps | render owner's cost | CPU X / Y / Z | verdict |
|---|---|---|---|---|---|---|
| **client_render** | Z | **13.75 ms** | **60.0** | Z render 9.5 ms (+ present) | 0 / 8 / **62** % | ok — the cheapest client |
| **All Edge** | Y | 72.22 | **52 ✗** | Y render 12.6–14.8 ms + encode | 0 / **144** / 54 | fails: the producer is saturated |
| **Offload C** | Y (D), X (A,B,C) | 80.25 | 14.5 (tick 14.6) | Y render 12.6 ms | 1 / 49 / 28 | flow-gated at ~1/RTT |
| **Offload A/B** | X | 165.55 | **60.0** | X render 8.9 + encode 15.0 | **132–145** / 9 / 60 | ok — A/B on Y keeps X's headroom |
| **All Cloud** | X | **981.0** | **40.1 ✗** | X render 9.0 + encode 15.1 | ~130 / 7 / — | **fails worst**: X does everything |

## What the matrix says

1. **Under the same stress, the ranking inverts relative to the unloaded campaigns.** Unloaded
   (`campaign_v3`) the order is All Cloud ≫ Offload A/B > All Edge > client_render; at ×32 it becomes
   **client_render (60.0) ≈ Offload A/B (60.0) > All Edge (52) > All Cloud (40)**, with Offload C pinned by its
   flow gate. The codec patterns pay the render *and* an encode on the tier that renders; client_render pays
   the render once, on the 60 Hz budget of one core.
2. **The most surprising cell is Offload A/B.** It holds 60.0 fps at ×32 while All Cloud — the "all on the
   cloud" baseline — collapses to 40.1 fps with a 981 ms e2e, even though both render on X with the same
   per-frame cost. The difference is that A/B run on **Y**, which frees enough of X's core to keep the
   render+encode inside 16.7 ms. Offloading the *simulation* bought the headroom to survive a heavy renderer.
3. **A saturated producer is far worse than a saturated client**: All Cloud at 40 fps shows 981 ms of e2e
   (a 60 Hz pipeline whose producer is late accumulates), against client_render's 13.75 ms at 60 fps.
4. **The knob now reaches every tier that renders** — X (render 0.55 → 8.9–9.0 ms), Y (0.62 → 12.6–14.8), Z
   (0.8 → 9.5). The first attempt at this cell failed exactly here (All Cloud read 0.55 ms at ×32 because
   `x_server.py` never handled the message), which is why this file exists.

## Verification pairs (in `comparison_verify.md`)

- `client_render` at **Y ×1, Z ×8**: Z render 2.8 ms, 60.0 fps — the client-side knob is independent of Y's.
- `All Cloud` at ×32 **after X took the build**: X render 9.0 ms, encode 15.1 ms, 40.1 fps — the hook is live.

## Files

- `comparison_x32_all_patterns.md` / `.csv` — the five-cell table (2 repeats each).
- `comparison_x32_offload_ab.md` — the Offload A/B cell on its own (it was measured after X was updated).
- `comparison_verify.md` — the two verification runs above.
- `manifest_*.json` — session manifests (commit, hosts, report ids).
- `runs/<id>/` — all 14 raw reports.
- Reproduce: `tools/run_matrix.py --plan tools\plans\ws5_ovd32_{all_cloud,offload_ab,offload_c,all_edge,client_render}.json --repeat 2 --aggregate`.
