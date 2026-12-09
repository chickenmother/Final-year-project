# Post-Refactor Equivalence Spot-Check (`refactor_parity_20261209`)

12-run post-refactor equivalence spot-check (`4` base placements × `3` repeats at `1280×720 @ 60 Hz`, `medium` workload, `100 ms` injected X↔Y latency) run on **2026-12-09** across Home Y (`4838366`), Lab X (`100.110.89.20`), and Client Z (`pc23-148d`) after the modular package splits across `Edge_Y/`, `Client_Z/`, `Cloud_X/`, `tools/`, and `common/`.

## Results Summary (3-run medians vs. locked pre-refactor baseline)

- **All Cloud**: `154.3 ms` `e2e p50` (baseline `158.2 ms`, `-2.5%`), `60.0 fps`
- **Offload A/B**: `158.1 ms` `e2e p50` (baseline `159.1 ms`, `-0.6%`), `60.0 fps`
- **All Edge**: `19.7 ms` `e2e p50` (baseline `20.4 ms`, `-3.4%`), `60.0 fps`
- **client render**: `6.0 ms` `e2e p50` (baseline `11.0 ms`, full range overlap `[5.6..10.5]` vs. `[5.8..11.9]`), `60.0 fps`

All 12 runs passed `valid: ok` on attempt 1. Archived strictly under `KEPT` in `tools/results/registry.py` (`docs/test_history.md`) and never pooled into `EXTRA` / the locked `81/81` `docs/tests_result.md` grid.
