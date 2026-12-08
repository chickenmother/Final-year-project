# Rerun contaminated cells and archive tier0 / tier3 / tier4

## Goal

Replace the inter-run backlog carry-over cells from the 2026-12-08 batch without
restarting X, Y, or Z, isolate unhealthy `1080p60` Cloud X / `Offload A/B` runs
with an automatic RTT drain guard, apply explicit Condition A/B criteria if an
isolated cell still fails `audit_session.py`, and archive only clean runs into
`docs/reports/` to bring `tools/coverage.py` to 81/81 (`exit 0`).

## Files to change

- `common/campaign.py` — add optional `before_cell` hook to `run_cells(...)`
- `tools/run_matrix.py` — add `is_link_drained`, `wait_for_link_drain`, and
  `--drain-rtt-ms` / `--drain-timeout` flags
- `tests/test_campaign.py` — unit tests for `before_cell` and `is_link_drained`
- *(after rerun)* `docs/reports/tier0_1080p30_baseline/`, `docs/reports/tier3_real_link/`,
  `docs/reports/tier4_spikes/`, `tools/results_sheet.py`, `tools/plans/design.json`
  (only if any Stage 2 cell requires a Condition B waiver), `docs/tests_result.md`,
  `docs/test_history.md`, `docs/reports/README.md`, `sync.txt`

## Steps

1. Add the runner-side RTT drain guard (`--drain-rtt-ms`, `--drain-timeout`) in
   `common/campaign.py` and `tools/run_matrix.py`, add unit tests in
   `tests/test_campaign.py`, and run `unittest` + `selftest.py`.
2. Run **Stage 1 (healthy plans first, 7 plans x 3 = 21 runs, `--gap 5`)**:
   - `grid_all_cloud_1080p30_medium_none`, `grid_offload_ab_1080p30_medium_none`,
     `grid_offload_ab_720p60_heavy_none`, `grid_all_edge_1080p60_heavy_none`,
     `grid_offload_c_1080p60_medium_spike`, `grid_offload_c_1080p60_heavy_spike`,
     `grid_offload_c_1080p60_stress_spike`.
3. Run **Stage 2 (unhealthy `1080p60` plans last, 6 plans x 3 = 18 runs,
   `--gap 10 --drain-rtt-ms 100 --drain-timeout 90`)**:
   - `grid_offload_ab_1080p60_stress_spike`,
     `grid_offload_ab_1080p60_medium_spike`,
     `grid_offload_ab_1080p60_heavy_spike`,
     `grid_all_cloud_1080p60_stress_none`,
     `grid_offload_ab_1080p60_heavy_none`,
     `grid_offload_ab_1080p60_stress_none`.
4. Audit Stage 1 and Stage 2 outputs with `tools/audit_session.py`:
   - Condition A: `placement_applied == True` and `audit_session.py` exits `0` ->
     keep as measured capacity collapse.
   - Condition B: isolated run still fails `audit_session.py` -> omit broken
     runs from `docs/reports/<dataset>/runs/` and record an explicit waiver with
     the architectural reason in `tools/plans/design.json`.
5. Archive only clean runs into `docs/reports/{tier0_1080p30_baseline,tier3_real_link,tier4_spikes}`,
   register in `tools/results_sheet.py`, and regenerate `docs/tests_result.md` and
   `docs/test_history.md`.

## Validation

- `.\venv\Scripts\python.exe -m unittest discover -s tests -v`
- `.\venv\Scripts\python.exe selftest.py`
- `.\venv\Scripts\python.exe tools\audit_session.py tier0_1080p30_baseline tier3_real_link tier4_spikes`
- `.\venv\Scripts\python.exe tools\coverage.py`
- `.\venv\Scripts\python.exe tools\results_sheet.py --check`

## Risks / rollback

- If Stage 2 `1080p60` runs still cannot drain below 100 ms within 90 s or fail
  `placement_applied`, Condition B isolates the failure and prevents bad data
  from entering `docs/reports/`.
- Contaminated runs remain in `logs/reports/` only and are never copied to
  `docs/reports/`.
