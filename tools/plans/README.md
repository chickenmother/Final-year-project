# Test plans — the matrix, the canonical set, and what a re-run costs

70 plan files: **46 canonical** in this folder, **24 historical** in `archive/` (kept so archived reports stay
reproducible; `tools/check_plans.py` validates both). This file is the index the WS5 plan called W6: it says
which plan is canonical for each configuration, what result it produced, which plans are history, and how much
machine time a full re-run needs.

A plan is JSON: `placement` (+ `placement_tasks` for `custom`), `workload`, `y_video`/`x_video`, `warmup_s` +
`duration_s`, `events`, and the WS5 load fields `render_overdraw` / `client_overdraw`.

---

## 1. The canonical matrix (what the report quotes)

### A. Placement × video × workload — `docs/reports/campaign_v3/`

| cell | plan | n | result |
|---|---|---|---|
| All Cloud 720p60 medium | `ws4_2_wan_100ms_all_cloud` | 5 | 185.80 ms · X 0.85 / Y 0.06 / Z 0.69 cores |
| Offload A/B 720p60 medium | `ws4_2_wan_100ms_offload_ab` | 5 | 159.40 ms (−14.2 %) · 534 KB/s up |
| All Edge 720p60 medium | `ws4_2_wan_100ms_all_edge` | 5 | 16.80 ms (−91.0 %) · Y 0.90 cores |
| client_render 720p60 medium | `ws4_2_wan_100ms_client_render` | 5 | 8.00 ms (−95.7 %) · Z 0.19 cores |
| client_render **1080p60** | `ws5_client_render_1080p` | 5 | 13.30 ms · 60.0 fps · state bytes unchanged |
| client_render **heavy** | `ws5_heavy_client_render` | 5 | 13.20 ms · 60.0 fps · 21.8 KB/msg |

### B. Transients, the placement gap, the affordable 1080p — `docs/reports/campaign_v3_b/`

| cell | plan | n | result |
|---|---|---|---|
| 300 ms spike → All Cloud | `ws5_spike_all_cloud` | 3 | p90 170.70 ms (max 577) |
| 300 ms spike → All Edge | `ws5_spike_all_edge` | 3 | p90 23.95 ms |
| 300 ms spike → client_render | `ws5_spike_client_render` | 3 | p90 13.30 ms |
| 300 ms spike → legacy | `ws5_spike_legacy` | 3 | 20.60 ms — **already in fallback**, not a switch test |
| **Offload C** (A,B,C→X · D,E→Y) | `ws5_offload_c` | 3 | 56.50 ms at **17.1 tick/s** |
| All Edge **1080p30** | `ws5_1080p30_all_edge` | 3 | 35.30 ms · 30.0 fps · Z 0.70 cores |

### C. Render-load boundary — `docs/reports/render_load/`

| cells | plans | n | result |
|---|---|---|---|
| overdraw ×{2,4,8,16,32,64} × {client_render, All Edge} | `ws5_ovd{N}_client_render`, `ws5_ovd{N}_all_edge` | 2 | server leaves 60 fps between ×16 and ×32; client holds to ×32, fails at ×64 |

### D. The crossover that makes streaming worth it — `docs/reports/client_load/`

| cells | plans | n | result |
|---|---|---|---|
| client renderer ×{4,8,12,16,32,48,64} | `ws5_cliovd{N}_client_render` | 2 | streaming cheaper from ×32; the only smooth option at ×64 |
| All Edge baseline (same sessions) | `ws4_2_wan_100ms_all_edge` | 2 | Z 7.4 ms/frame, 60 % of a core |

### E. Every pattern at one stress level — `docs/reports/stress_matrix/`

| cell | plan | n | result |
|---|---|---|---|
| All Cloud ×32 | `ws5_ovd32_all_cloud` | 2 | 40.1 fps ✗ (e2e 981 ms) |
| Offload A/B ×32 | `ws5_ovd32_offload_ab` | 2 | 60.0 fps (X 8.9 + 15.0 ms) |
| Offload C ×32 | `ws5_ovd32_offload_c` | 2 | 14.5 fps (flow-gated) |
| All Edge ×32 | `ws5_ovd32_all_edge` | 2 | 52 fps ✗ |
| client_render ×32 | `ws5_ovd32_client_render` | 2 | 60.0 fps (Z 9.5 ms) |

### F. Hardware codec — `docs/reports/hardware_codec/`

`ws5_ovd{16,32,64}_{client_render,all_edge}` run again with `FYP_Y_ENCODER=h264_nvenc` and
`FYP_Z_DECODER=h264_qsv`: the boundary moved **inward** (a negative result).

### G. Baselines (not plans in this folder)

`tools/local_bench.py` (the floor) and `ws4_3_legacy_auto` (the fallback) — archived in `local_floor/` and

---

## 2. Plans that are history (kept for traceability, not for new runs)

| group | plans | why |
|---|---|---|
| WS1.1/WS1.3 video presets | `ws1_1_a0/a1/a2`, `ws1_3_a1` | they target the old lab-X build (`cda0f52`); today's X ignores their presets |
| WS2.1 smoke | `ws2_1_smoke` | protocol smoke, 10 s, pre-dates the RTT probe |
| WS3.1–WS3.3 E2E | `ws3_1_all_cloud*`, `ws3_2_offload_ab`, `ws3_3_all_edge` | superseded by the `ws4_2_wan_100ms_*` equivalents |
| WS3.5 chain exploration | `ws3_5_*` (8 plans) | superseded by `ws4_2_chain_100ms_*` / `ws4_2_wan_chain_*` |
| WS5 stress set | `ws5_stress_*` (5 plans) | superseded by the `ws5_ovd*` sweep — the overdraw knob isolates render cost; those changed several things at once |
| WS5 capacity gate | `ws4_3_z_capacity` | superseded by `ws5_stress_capacity` → `ws5_1080p30_all_edge` |

These 24 now live in `archive/`. They are still loadable and still referenced by archived reports, so nothing
is deleted; `tools/check_plans.py` validates them alongside the canonical set.

**Kept deliberately** (not history, although they look like it): `ws5_client_render` and
`ws5_client_render_all_edge` are the matched pair behind `docs/reports/client_render/client_vs_edge.md`;
`ws4_2_chain_100ms_*` and `ws4_2_wan_chain_*` back the chain tables.

## 3. Cost of a full re-run (one commit, one session)

| dataset | cells | n | per run | total |
|---|---|---|---|---|
| campaign v3 (A) | 6 | 5 | 68 s | **34 min** |
| batch B (B) | 6 | 3 | 68 s (40 s for 1080p30) | **20 min** |
| render load (C) | 12 | 2 | 38 s | **15 min** |
| client load (D) | 7 (+1 baseline) | 2 | 38 s | **10 min** |
| stress matrix (E) | 5 | 2 | 38 s | **6 min** |
| **total** | **36 cells** | — | — | **≈ 85 min** |

One session, no restarts, is the cleanest way to produce a dataset where **every number comes from one
commit** — that is what makes the "are the old results still valid?" question go away permanently.

## 4. Running one cell vs one dataset

```powershell
# one cell, one repeat
.\venv\Scripts\python.exe tools\run_matrix.py --plan tools\plans\ws4_2_wan_100ms_all_edge.json --repeat 1 --out logs\reports\one.md

# one dataset, with the aggregate table + figure + manifest
.\venv\Scripts\python.exe tools\run_matrix.py --plan tools\plans\ws4_2_wan_100ms_all_cloud.json --plan tools\plans\ws4_2_wan_100ms_offload_ab.json --plan tools\plans\ws4_2_wan_100ms_all_edge.json --plan tools\plans\ws4_2_wan_100ms_client_render.json --repeat 5 --aggregate --require-valid --out logs\reports\campaign_v3.md --png logs\reports\campaign_v3.png
```

`--require-valid` fails the session (exit 3) if a row trips a gate, so an unattended re-run cannot quietly
archive a bad cell. `tools/check_plans.py` validates every plan in this folder.

`legacy_fallback/`.
