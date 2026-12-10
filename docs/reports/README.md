# Measured datasets

`logs/` is git-ignored, so the tables the report quotes are archived here. **Only one dataset is
current**: `session_20261206/`, the 131-run session that every number in
[docs/tests_result.md](../tests_result.md) comes from. The other folders are *records*: they keep
their published tables, their session manifest and their README, but their raw run folders live on
the measurement machine under `logs/reports/archive/<dataset>/runs/` and are not in the repository.

## Current

| folder | what it is |
|---|---|
| **`session_20261206/`** | **the newest full matrix**: 5 placement patterns × 2 video settings × 3 load levels × 2 latency conditions, plus the eleven grid combinations, both load sweeps and the spike cells. 5 s warm-up + 60 s window. 131 runs, one session. Eight aggregate tables (`comparison_*.md/.csv/.png`), one manifest per matrix and `sheets.md` with every run behind every median. **Quote this one.** |
| `recheck_20261205/` | the previous full matrix (98 runs, 2026-12-05). Kept as the reproducibility comparison `docs/test_history.md` cites; superseded cell by cell, not repudiated. |

## Kept in the repository because they cannot be re-measured

| folder | why it stays | runs |
|---|---|---|
| **`hardware_codec/`** | needs Y on `h264_nvenc` and Z on `h264_qsv` — a different build | 13 |
| **`legacy_fallback/`** | calibrated fallback thresholds set by environment, 200 ms for 15 s | 2 |
| **`local_floor/`** | one machine, no network (`tools/local_bench.py`) | 3 |
| **`hardware_1080p/`** | the encoder A/B at 720p60 and 1080p60: Y rebuilt on `h264_nvenc` between the arms | 12 |
| **`tier0_1080p30_baseline/`** | Tier 0 1080p30 medium 100 ms baseline across all four placements | 12 |
| **`tier3_real_link/`** | Tier 3 real-link (`none`) grid across 22 plans (7 plans drain-rerun on `2026-12-08`) | 66 |
| **`tier4_spikes/`** | Tier 4 300 ms transient spike grid across 20 plans (6 plans drain-rerun on `2026-12-08`) | 60 |
| **`refactor_parity_20261209/`** | Post-refactor 720p60 medium 100 ms equivalence spot-check across 4 base placements | 12 |

## Records of earlier measurements (runs kept locally)

Each of these measured something real and is superseded by `session_20261206/`. The folder holds
the published table and the manifest; the runs are at `logs/reports/archive/<dataset>/runs/` on the
measurement machine. `docs/test_history.md` records what each one showed and why it was replaced.

| folder | what it measured | headline it is quoted for |
|---|---|---|
| `campaign_v3/` | 6 cells × 5 repeats on the 100 ms link, first campaign with per-tier resources | All Cloud 185.8 · A/B 159.4 · All Edge 16.8 · client render 8.0 ms |
| `campaign_v3_b/` | a 300 ms transient, the Offload-C placement gap, 1080p30 | the spike costs +93 ms of p90 on All Cloud, ~+2 ms on the edge-side patterns |
| `render_load/` | `render_overdraw` ×2…×64 on both patterns | the server saturates first (All Edge leaves 60 fps between ×16 and ×32) |
| `client_load/` | `client_overdraw` ×4…×64 on Z only | streaming becomes the cheaper client at ≈ ×32 |
| `stress_matrix/` | every pattern at ×32 | the ranking inverts under one identical load |
| `client_render/` | the first matched pair (D on Z vs All Edge, n=2) | the fourth placement point, 11.05 vs 19.55 ms |
| `campaign_v2/` | 4 patterns × 5 repeats, 20/20 valid | superseded by campaign v3 |
| `campaign_3machine/` | campaign v1, 3 repeats, three patterns | superseded by campaign v2 |
| `stress_set/` | first heavy/1080p attempt | its 1080p60 conclusion was corrected by `campaign_v3_b` |

## Reading rules

1. **Presets are pipelined**: they keep 60 tick/s at any RTT, so compare them on `e2e`.
2. **Chains are flow-controlled** to one tick in flight: they run at `1/(round trip)`, so compare
   them **per tick** (`e2e`, `ticks/s`, stage p50), never on per-run totals.
3. **A preset and a chain are two regimes.** Do not put them in one table without the tick rate next
   to the chain rows.
4. **`e2e` before 2026-11-30 17:00 is the EMA**, not the raw latency; every current row quotes
   `e2e_raw` and marks `e2e_source`.

## Regenerate

```powershell
# the whole current matrix, one session, panels closed (~2 h at 5 s + 60 s per run)
powershell -ExecutionPolicy Bypass -File tools\rerun_all.ps1

# archive a re-measured dataset from its aggregate tables + manifest
.\tools\archive_dataset.ps1 -Dataset session_20261206 -Copy "campaign_v3=comparison_campaign"

# the documents' tables (fails if they drift from the runs)
.\venv\Scripts\python.exe tools\results_sheet.py --check
```
