# Tier 4 - 300 ms transient spike grid

60 runs (20 plans x 3 repeats), 2026-12-08, covering `All Cloud`, `Offload A/B`, `Offload D/E`,
and `All Edge` under a `300 ms` spike (`5 s` at `t=25 s`) across `720p60` (`heavy`, `stress`) and
`1080p60` (`medium`, `heavy`, `stress`).

## Rerun hygiene (carry-over fix)

Six plans from the initial pass were affected by inter-run backlog carry-over from adjacent
`1080p60` Cloud X runs and were re-measured cleanly (manifest `replaced_plans`):

- **Stage 1** (`--gap 5`, clean link): `grid_offload_c_1080p60_medium_spike`,
  `grid_offload_c_1080p60_heavy_spike`, `grid_offload_c_1080p60_stress_spike`.
  All 9 isolated `Offload D/E 1080p60` runs succeeded with **zero** `tick_backwards` and
  **zero** stalls (`78.4-96.6 ms` e2e, `12.3-14.6 ticks/s`), confirming the earlier
  `1 backwards` / `88 stalls` were carry-over artifacts rather than `FlowGate` failures.
- **Stage 2** (`--gap 10 --drain-rtt-ms 100 --drain-timeout 90`):
  `grid_offload_ab_1080p60_stress_spike`, `grid_offload_ab_1080p60_medium_spike`,
  `grid_offload_ab_1080p60_heavy_spike`.
  Drain-isolated runs restored `placement_applied=True` across all 9 runs and captured the true
  `1080p60` Cloud capacity collapse (`7.4-10.4 s` censored e2e, `z_fps 3-19`).
