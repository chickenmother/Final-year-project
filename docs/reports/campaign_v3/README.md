# Campaign v3 — the official dataset (5 repeats, six cells, and *who pays*)

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/campaign_v3/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

Three physical machines: **Cloud X** on the lab PC (over Tailscale), **Middle Y** on the home PC,
**End Z** on the laptop (LAN), X↔Y delayed a fixed **100 ms**. Medium workload, **720p60** unless a row
says otherwise, 5 s warm-up + 60 s window, **5 repeats per cell, run round-robin**. `--require-valid`
enforced. **30/30 runs valid, 0 retries, 30 consecutive runs in one session.**

This is the first campaign that records **what each tier pays**: CPU as *cores of one process*
(`0.70` = 70 % of one core — multiply by `100 / logical_cpus` for the machine percentage Task Manager
shows), RSS in MB, and the client's per-frame cost split into **decode / copy / present / render**.

## Latency (the same table as `comparison_campaign_v3.md`)

| cell | wire per tick | n | **e2e p50** | min–max | spread | vs All Cloud | e2e − n·rtt | p90 | Z fps | CPU core % X/Y/Z |
|---|---|---|---|---|---|---|---|---|---|---|
| All Cloud (medium 720p60) | H.264 from X | 5 | **185.80 ms** | 179.40–190.20 | 5.8 % | — | 16.50 ms | 263.06 ms | 59.8 | 85 / 6 / 69 |
| Offload A/B | H.264 + state up | 5 | **159.40 ms** | 156.20–165.60 | 5.9 % | **−26.40 ms (−14.2 %)** | 9.95 ms | 268.85 ms | 59.9 | 93 / 8 / 68 |
| All Edge | H.264 from Y | 5 | **16.80 ms** | 16.40–21.95 | 33.0 % | **−169.00 ms (−91.0 %)** | — | 25.00 ms | 60.0 | 0 / 90 / 68 |
| client_render 720p | state only | 5 | **8.00 ms** | 6.20–11.60 | 67.5 % | **−177.80 ms (−95.7 %)** | 5.30 ms | 9.10 ms | 60.0 | 0 / 6 / 19 |
| client_render **1080p** | state only | 5 | **13.30 ms** | 9.80–14.80 | 37.6 % | **−172.50 ms (−92.8 %)** | 7.80 ms | 16.14 ms | **60.0** | 0 / 6 / 41 |
| **heavy** + client_render | state only | 5 | **13.20 ms** | 7.70–13.80 | 46.2 % | **−172.60 ms (−92.9 %)** | 10.10 ms | 14.50 ms | **60.0** | 0 / 11 / 25 |

## Who pays (per tier, median of the five runs)

`cores` = CPU of **one process** in units of one core (0.69 = 69 % of one core). `machine %` divides
by that tier's logical CPUs — **X 12, Y 16, Z 8** — which is what Task Manager shows.

| cell | X | Y | Z | total cores | Z per frame (ms) | RSS X / Y / Z (MB) |
|---|---|---|---|---|---|---|
| All Cloud | **0.85** | 0.06 | **0.69** | 1.60 | decode 4.8 + copy 1.2 + present 1.4 = **7.4** | 87 / 86 / 111 |
| Offload A/B | **0.93** | 0.08 | 0.68 | 1.69 | decode 4.6 + copy 1.2 + present 1.4 = 7.2 | 87 / 86 / 110 |
| All Edge | 0.00 | **0.90** | 0.68 | 1.58 | decode 4.8 + copy 1.1 + present 1.4 = 7.3 | 87 / 96 / 110 |
| client_render 720p | 0.00 | 0.06 | **0.19** | **0.25** | render 0.8 + present 1.1 = **1.9** | 87 / 87 / 108 |
| client_render 1080p | 0.00 | 0.06 | **0.41** | 0.47 | render 3.4 + present 2.2 = **5.6** | 87 / 88 / 120 |
| heavy + client_render | 0.00 | 0.11 | **0.25** | 0.36 | render 1.7 + present 0.9 = 2.6 | 87 / 86 / 108 |

Machine % for the headline rows: All Cloud **X 7.1 % · Z 8.6 %**; All Edge **Y 5.6 % · Z 8.5 %**;
client_render 720p **Z 2.4 % · Y 0.4 %**; 1080p **Z 5.1 %**.

**Why "e2e − n·rtt" and the spread must be read together.** On the two edge-side cells the latency is
almost entirely the **Z↔Y hop**, and that hop moved between runs (`rtt_zy` 2.6–10.1 ms across the 30
runs), which is why their spread is 33–67 %. Subtracting the hop leaves the pipeline's own share:
**All Edge ≈ 10–12 ms, client_render ≈ 5 ms at 720p and ≈ 7 ms at 1080p and heavy** — stable while the
link moves. (The table computes this from the two medians; per run it is 5.4 / 7.1 / 7.4 ms.)

## What it says

1. **The placement ranking is unchanged at n=5** and now has a price: All Edge **−91.0 %** and
   client render **−95.7 %** against All Cloud.
2. **Placement moves cost; it does not remove it.** Going from All Cloud to All Edge takes **169 ms**
   off the latency and moves **0.85 core** of work from X to Y — the client's own CPU barely changes
   (0.69 → 0.68 cores, **−1.4 %**). The client pays for decoding no matter who encoded.
3. **Only deleting the codec cuts the client's cost.** `client_render` drops Z from 0.68 to **0.19
   cores** (**3.6×** — the 4.8 ms decode and the 1.2 ms PIL copy are gone) *and* is **23× faster** than
   All Cloud. It is the only configuration that is better on both axes, and its total across all three
   tiers (0.25 cores) is **6.4×** lower than All Cloud's 1.60.
4. **In All Cloud the client burns nearly as much CPU as the cloud** (0.69 vs 0.85 cores, i.e. 8.6 % vs
   7.1 % of those two machines): a thin client is not cheap when the pipeline is codec-based.
5. **1080p60 and the heavy workload both fit once the codec is gone — but they are not free, and the
   cost is now attributable.** Against 720p's 8.00 ms: **1080p 13.30 ms** and **heavy 13.20 ms**, both
   at **60.0 fps with no frame loss**. Decomposed, 1080p costs **+3.7 ms of client work** (render
   0.8 → 3.4, present 1.1 → 2.2) and heavy costs **+2.4 ms** (render 0.8 → 1.7, present 1.1 → 0.9) plus
   a 2.4× bigger state message; what is left of the e2e difference is the LAN hop of that run. Both
   configurations were *impossible* while streaming pixels.
6. **The state channel scales with entities, not with pixels.** Measured **8,958 B/message at 720p and
   8,959 B at 1080p** (byte-identical, 3,902 vs 3,901 messages) — 537 KB/s at 60 Hz — against
   **21,814 B/message** for the heavy profile (1.31 MB/s). The achieved video rates in the same session
   are **240 KB/s** for All Edge (4.0 KB/frame at 60 fps) and **414-420 KB/s** for All Cloud (6.9-7.0 KB/frame
   at 60 fps), so at 720p the state stream is **~2.2× more bytes** than the edge codec and only wins as
   resolution climbs — the codec's cost is proportional to pixels, the state's is not.

## Caveats to quote with it

- **`cpu_avg` is cores of one process, not machine load.** The three machines have different core
  counts (X 12, Y 16, Z 8 logical CPUs — recorded in every report), so the **core** column is the
  comparable one across patterns; a machine percentage is derived, per tier.
- **`cpu_peak` is per-core and must never be quoted as load** (1158 % on 12 cores is 9.6 cores of
  headroom, not a meltdown).
- **Software codecs only.** libx264 encode and a CPU decode. A hardware decode (QSV/NVDEC ≈1–2 ms
  instead of 4.6–12.1 ms) would change the CPU conclusion — that is the next cell to run, and the
  reason the finding is stated as conditional.
- **One client, one game instance, one link state.** The 100 ms is injected; the real link's own RTT
  drifts and is recorded per row.
- **`client_render` rows carry no `decode`/`copy`** by design (there is no codec in the path); a run
  that never decodes must not report a decode time, and since this session it does not.
- **The client-side margin is workload-dependent.** `client_render` is cheaper *iff* the per-frame
  renderer is cheaper than decode+copy: measured **1.9 vs 7.4 ms** at 720p (3.9× margin) and
  **5.6 vs ~15 ms** at 1080p (2.7×). A 3D renderer or a hardware decoder moves that line; entity count
  alone does not — the heavy profile's 10× entities bought **+0.9 ms** of render (0.8 → 1.7), so the
  crossover would need ~4–6 k entities, where `sim` (0.23 ms at 50 bots) collapses first.
- **The aggregate's resource columns are medians of the five runs**, like `e2e` — they were the first
  run's values until this session (`common.compare.AGG_METRICS`).

## Files

- `comparison_campaign_v3.md` / `.csv` — the aggregated table (n, median, min–max, spread, Δ, verdict,
  `CPU core % X/Y/Z`).
- `comparison_campaign_v3.png` — the same as a figure (median + run whiskers, pipeline share).
- `manifest.json` — session manifest: commit, hosts, Y/X URIs, declared + observed video, link probe,
  per-cell attempts and report ids.
- `runs/<id>/` — all 30 raw reports (`.json`, `.csv`, `.png`).
- Plans: `ws4_2_wan_100ms_{all_cloud,offload_ab,all_edge,client_render}.json`,
  `ws5_client_render_1080p.json`, `ws5_heavy_client_render.json`.
- Reproduce:
  `.\venv\Scripts\python.exe tools\run_matrix.py --plan tools\plans\ws4_2_wan_100ms_all_cloud.json --plan tools\plans\ws4_2_wan_100ms_offload_ab.json --plan tools\plans\ws4_2_wan_100ms_all_edge.json --plan tools\plans\ws4_2_wan_100ms_client_render.json --plan tools\plans\ws5_client_render_1080p.json --plan tools\plans\ws5_heavy_client_render.json --repeat 5 --aggregate --require-valid --out logs\reports\campaign_v3.md --png logs\reports\campaign_v3.png`
