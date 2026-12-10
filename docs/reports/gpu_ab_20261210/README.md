# GPU OpenGL 3.3 + `h264_nvenc` Networked A/B Matrix (`gpu_ab_20261210`)

30-run networked GPU rendering and hardware-encoding A/B benchmark (`15` plans × `2` repeats at `5 s` warm-up + `60 s` run window, `medium` workload, `strafe` input) measured on **2026-12-10** across Lab X (`MATSLABSUNGKY`, GTX 1070 via signed-DLL WGL + `FYP_ASYNC_ENCODE=1`), Home Y (`CHICKEN_MOTHER`, RTX 2070 SUPER via ModernGL), and Client Z (`PC23-148D`, Intel Iris Xe via ModernGL), with **TeamViewer closed** across all 30 runs (`0` TeamViewer entries in `machine.{x,y,z}.top`) and **`h264_nvenc`** active on both X and Y.

## Summary Table (2-Repeat Medians)

| Mode / Condition | Placement | Z fps | RTT p50 (ms) | e2e p50 (ms) | e2e p90 (ms) | Render / Encode (ms) | GPU util X / Y | CPU X / Y / Z (cores) | RAM X / Y / Z (MB) |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|
| **720p60 low (×1), 100 ms** | `client_render` (Z) | 60.0 | 51.4 | 63.6 | 79.2 | Z 13.3 / — | 0.1% / 3.3% | 0.01 / 0.07 / 0.48 | 233 / 242 / 171 |
| **720p60 low (×1), 100 ms** | `all_edge` (Y) | 60.0 | 143.7 | 23.5 | 30.5 | Y 2.9 / 4.2 | 0.0% / 15.4% | 0.01 / 0.85 / 0.84 | 221 / 243 / 166 |
| **720p60 low (×1), 100 ms** | `all_cloud` (X) | 60.0 | 151.8 | 172.3 | 756.7 | X 6.8 / 12.5 | 26.7% / 3.2% | 1.27 / 0.08 / 0.84 | 224 / 242 / 165 |
| **720p60 stress (×64), 100 ms** | `client_render` (Z) | 27.5 ✗ | 51.3 | 5,323.1* | 5,932.7* | Z 33.0 / — | 0.1% / 3.0% | 0.01 / 0.07 / 0.25 | 222 / 241 / 165 |
| **720p60 stress (×64), 100 ms** | `all_edge` (Y) | 60.0 | 152.1 | 29.9 | 48.6 | Y 6.7 / 4.4 | 0.0% / 36.4% | 0.01 / 0.96 / 0.87 | 221 / 243 / 175 |
| **720p60 stress (×64), 100 ms** | `all_cloud` (X) | 59.9 | 164.5 | 193.0 | 270.4 | X 9.0 / 14.8 | 41.9% / 3.6% | 1.54 / 0.09 / 0.80 | 225 / 244 / 173 |
| **720p60 stress (×64), 100 ms** | `offload_ab` (Y→X) | 59.9 | 173.8 | 207.0 | 1,401.7 | X 9.0 / 14.7 | 41.2% / 2.7% | 1.56 / 0.10 / 0.83 | 225 / 242 / 175 |
| **720p60 stress (×64), nodelay** | `all_edge` (Y) | 60.0 | 61.6 | 30.3 | 40.1 | Y 6.5 / 4.2 | 0.1% / 34.8% | 0.01 / 0.96 / 0.83 | 222 / 243 / 175 |
| **720p60 stress (×64), nodelay** | `all_cloud` (X) | 59.8 | 66.4 | 94.6 | 174.0 | X 9.0 / 14.7 | 40.7% / 3.0% | 1.53 / 0.08 / 0.84 | 224 / 242 / 173 |
| **1080p30 low (×1), 100 ms** | `client_render` (Z) | 37.1 | 53.1 | 4,099.4* | 4,423.2* | Z 23.3 / — | 0.1% / 3.0% | 0.01 / 0.07 / 0.46 | 221 / 263 / 185 |
| **1080p30 low (×1), 100 ms** | `all_edge` (Y) | 30.0 | 149.6 | 45.9 | 55.1 | Y 5.5 / 8.5 | 0.0% / 14.2% | 0.01 / 0.82 / 0.80 | 242 / 266 / 193 |
| **1080p30 low (×1), 100 ms** | `all_cloud` (X) | 29.9 | 157.4 | 194.9 | 290.7 | X 13.5 / 25.5 | 26.8% / 3.2% | 1.26 / 0.08 / 0.82 | 252 / 266 / 186 |
| **1080p30 stress (×64), 100 ms** | `client_render` (Z) | 13.4 ✗ | 51.6 | 10,390.5* | 10,423.8* | Z 70.3 / — | 0.2% / 3.8% | 0.01 / 0.06 / 0.20 | 244 / 265 / 196 |
| **1080p30 stress (×64), 100 ms** | `all_edge` (Y) | 30.0 | 176.5 | 49.6 | 71.1 | Y 13.6 / 9.5 | 0.0% / 35.5% | 0.01 / 1.01 / 0.84 | 242 / 266 / 185 |
| **1080p30 stress (×64), 100 ms** | `all_cloud` (X) | 29.9 | 205.3 | 267.4 | 327.2 | X 19.2 / 31.3 | 45.1% / 3.9% | 1.52 / 0.08 / 0.80 | 252 / 265 / 179 |

*\*Note on `client_render`: Edge Y emits `state` updates at 60 Hz even on 30 Hz plans; whenever Z's GPU shader render time (`23.3 / 33.0 / 70.3 ms`) exceeds `16.7 ms`, inbound state snapshots queue in Z's socket receive buffer and inflate `e2e_raw` while Z's local GPU FPS settles at `37.1`, `27.5`, or `13.4 fps`. For Z's unbuffered single-frame local latency at 1080p stress, see `docs/reports/local_gpu_on_pc23-148d/` (`13.2 fps`, `70.2 ms` render, `73.0 ms` E2E).*

## Key Findings

1. **Remote GPU offloading justifies streaming**: On `stress (×64)`, thin-client `client_render` collapses from `60.0 → 27.5 fps` at `720p60` and `37.1 → 13.4 fps` at `1080p30`, whereas both `all_edge` and `all_cloud` hold full target frame rate (`60.0 / 30.0 fps`).
2. **Edge Y beats Cloud X by 76–85% on latency**: Under `100 ms` injected X↔Y WAN delay, `all_edge` delivers `29.9 ms` vs `193.0 ms` (`-85%`) at `720p60 stress` and `49.6 ms` vs `267.4 ms` (`-81%`) at `1080p30 stress`, while staying completely immune to the WAN injection (`30.3 ms nodelay → 29.9 ms 100 ms`) while `all_cloud` absorbs the full WAN RTT (`94.6 ms → 193.0 ms`).
3. **Provenance**: Archived strictly under `KEPT` in `tools/results/registry.py` (`docs/test_history.md`) and never pooled into `EXTRA` or the locked `81/81` CPU baseline in `docs/tests_result.md`.
