# Tier 3 - real-link grid (no injected delay)

66 runs (22 plans x 3 repeats), 2026-12-08, covering `All Cloud`, `Offload A/B`, `Offload D/E`,
and `All Edge` across `720p60` (`heavy`, `stress`), `1080p30` (`medium`), and `1080p60`
(`medium`, `heavy`, `stress`) on the bare Lab X <-> Home Y link (~32 ms RTT).

## Rerun hygiene (carry-over fix)

In the initial pass, back-to-back Cloud X `1080p60` runs accumulated a 6-10 s WebSocket send
backlog that spilled across `gap=3 s` boundaries into subsequent plans. Seven plans were
re-measured cleanly and replace the contaminated first-pass runs here (manifest `replaced_plans`):

- **Stage 1** (`--gap 5`, clean link): `grid_all_cloud_1080p30_medium_none`,
  `grid_offload_ab_1080p30_medium_none`, `grid_offload_ab_720p60_heavy_none`,
  `grid_all_edge_1080p60_heavy_none`.
- **Stage 2** (`--gap 10 --drain-rtt-ms 100 --drain-timeout 90`):
  `grid_all_cloud_1080p60_stress_none`, `grid_offload_ab_1080p60_heavy_none`,
  `grid_offload_ab_1080p60_stress_none`.

Every clean run passed `tools/audit_session.py` with zero hard failures (`placement_applied=True`,
`tick_backwards=0`, `stalls=0`, and non-null `e2e` across all 66 runs). Notice on `All Edge`
`1080p60 heavy` that End Z's software H.264 decoder sits on a knife-edge (~10 ms vs ~12.5 ms per
frame): `z_decode 9.8 ms` yields `81.5 ms` e2e while `12.4-12.7 ms` grows the client receive queue
to `2.86-4.49 s`.
