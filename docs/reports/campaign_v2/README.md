# Campaign v2 — the official dataset (5 repeats, four patterns)

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/campaign_v2/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

Three physical machines: **Cloud X** on the lab PC (over Tailscale), **Middle Y** on the home PC,
**End Z** on the laptop (LAN), X↔Y delayed a fixed **100 ms**. Medium workload, **720p60** everywhere,
5 s warm-up + 60 s window, **5 repeats per pattern, run round-robin**. `--require-valid` enforced.

**20/20 runs valid, 0 retries, 20 consecutive runs in one session.**

| pattern | wire per tick | n | **e2e p50 (median)** | min–max | spread | vs All Cloud | e2e − n·rtt | p90 | tick/s |
|---|---|---|---|---|---|---|---|---|---|
| All Cloud | H.264 from X | 5 | **178.65 ms** | 174.70–180.55 | 3.3 % | — | 16.85 ms | 207.30 ms | — |
| Offload A/B | H.264 + state up | 5 | **156.80 ms** | 154.20–159.70 | 3.5 % | **−21.85 ms (−12.2 %)** | 14.80 ms | 162.84 ms | — |
| All Edge | H.264 from Y | 5 | **19.70 ms** | 18.20–22.40 | 21.3 % | **−158.95 ms (−89.0 %)** | — | 23.15 ms | — |
| **Client render** | JSON state, no codec | 5 | **9.30 ms** | 7.90–11.30 | 36.6 % | **−169.35 ms (−94.8 %)** | 6.00 ms | 10.60 ms | 60.0 |

![aggregate](comparison_campaign_v2.png)

## What it says

1. **The placement ranking is unchanged and now measured at n=5**: All Cloud ≫ Offload A/B >>
   All Edge > Client render, with **All Edge −89 %** and **Client render −94.8 %** against All Cloud.
2. **`e2e − n·rtt` is flat at 15–17 ms on the cloud rows** (16.85 / 14.80) and **6.00 ms** on the
   client-render row: placement buys or removes *network legs*; per-tick pipeline work is what is left,
   and removing the codec (client render) halves it.
3. **The injected 100 ms does not touch the two edge-side rows** — All Edge and Client render never
   cross the X↔Y link (their RTT probe still reads ~133 ms; their `rtt_zy` is 3–13 ms).
4. **Spread grows as the median shrinks** (3.3 % → 36.6 %): at 9 ms, a millisecond is 11 % of the row.
   Quote min–median–max, as the table does.

## Versus campaign v1 (`docs/reports/campaign_3machine/`, 3 repeats, 3 patterns)

| pattern | v1 (n=3) | v2 (n=5) | why they differ |
|---|---|---|---|
| All Cloud | 188.10 ms | 178.65 ms | the real link's RTT was higher in that session (rtt 164.8 vs 161.8); the injected 100 ms is the same |
| Offload A/B | 162.00 ms | 156.80 ms | same reason (rtt 143.2 vs 141.9) |
| All Edge | 30.20 ms | 19.70 ms | v1's Z↔Y hop measured 20–30 ms in that session, 3–13 ms here — the link, not the code |
| Client render | — | 9.30 ms | new pattern (WS5 W5) |

Both campaigns agree on the *shape*; the absolute edge-side numbers track the LAN hop of the day. That
is exactly why every row records `rtt_zy` and why the pipeline share is quoted separately.

## Files

- `comparison_campaign_v2.md` / `.csv` — the aggregated table (n, median, min–max, spread, verdict).
- `comparison_campaign_v2.png` — the same as a figure (median + run whiskers, and the pipeline share).
- `manifest.json` — session manifest: commit, hosts, Y/X URIs, declared + observed video, link probe,
  per-cell attempts and report ids.
- `runs/<id>/` — all 20 raw reports (`.json`, `.csv`, `.png`).
- Plans (unchanged from v1 so the sessions are comparable):
  `ws4_2_wan_100ms_all_cloud.json`, `ws4_2_wan_100ms_offload_ab.json`,
  `ws4_2_wan_100ms_all_edge.json`, `ws4_2_wan_100ms_client_render.json`.
- Reproduce:
  `.\\venv\\Scripts\\python.exe tools\\run_matrix.py --plan tools\\plans\\ws4_2_wan_100ms_all_cloud.json --plan tools\\plans\\ws4_2_wan_100ms_offload_ab.json --plan tools\\plans\\ws4_2_wan_100ms_all_edge.json --plan tools\\plans\\ws4_2_wan_100ms_client_render.json --repeat 5 --aggregate --require-valid --out logs\\reports\\campaign_v2.md --png logs\\reports\\campaign_v2_aggregate.png`
