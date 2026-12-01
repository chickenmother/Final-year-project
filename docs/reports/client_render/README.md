# WS5 W5 — `client_render`: render on the client, no encoder at all

Same three machines as the campaign (X lab over Tailscale, Y home PC, Z the laptop on the LAN),
**medium workload, 720p60, 5 s warm-up + 60 s window, 2 repeats per plan, no injected delay**.

The point of this pattern is to remove the codec from the path entirely: A/B/C run on the edge, the
**client receives the game state and draws it** (D and E on Z), so nothing is encoded and nothing is
decoded — only ~9 KB of JSON per tick crosses the wire instead of a 30–110 KB H.264 frame.

| pattern | wire payload | who encodes | who decodes/renders | n | e2e p50 (median) | min–max | spread | p90 | tick/s | valid |
|---|---|---|---|---|---|---|---|---|---|---|
| **all_edge** (pixels) | H.264 720p60 | Y (~5 ms) | Z decode 5.1 ms | 2 | **19.55 ms** | 19.00–20.10 | 5.6 % | 23.30 ms | — | ok |
| **client_render** (state) | JSON ~9 KB/tick | **nobody** | Z render **0.70 ms** | 2 | **11.05 ms** | 10.80–11.30 | 4.5 % | 12.73 ms | 60.0 | ok |

**Rendering on the client is 8.50 ms (43 %) faster** than streaming pixels from the edge on the same
link and workload, with both rows valid in a single session (four reports, `try 1` each, no retries).

## Where the 8.5 ms comes from

Per-tier costs from the reports:

| | all_edge | client_render |
|---|---|---|
| Y encode (p50) | ~5 ms | — (no encoder exists) |
| Z decode (p50) | 5.1 ms | — |
| Z render / present | blit only | 0.70 ms |
| state channel | — | 3,910 msgs · 35.0 MB ≈ **9 KB/tick ≈ 537 KB/s**, 0 stalls |
| `z_fps` | 60.0 | 60.0 |
| chain health | preset path | `ticks_per_s` 59.99, **0 backwards, 0 gate timeouts** |

So the pattern deletes ≈10 ms of codec work and adds ≈1.5 ms of JSON serialise/parse + snapshot
restore: **−8.5 ms net**. Because there is no round trip (Y ships the state and the tick is done), the
chain also runs at the full 60 tick/s with zero flow-control cost — the fastest placement measured in
this project so far.

## The trade-off (this is the interesting part, not a free lunch)

1. **Bandwidth moves to the client.** 537 KB/s of state upload *to* the client at 60 tick/s (medium
   workload) against a 2–4 Mbps video downlink; at heavy workload the snapshot is bigger. The state
   channel is uncompressed JSON.
2. **The client must own the game.** Z runs the same `Game` code and restores the authoritative
   snapshot every tick. That is only possible because this project ships one codebase to all three
   tiers; a thin client (a browser, a phone) could not do it.
3. **The trust model changes.** The client holds the full state, so a cheating client could inspect or
   modify it — the opposite of the thin-client assumption behind cloud gaming. Worth stating in the
   report as a limitation of the pattern rather than of the system.

## Caveat on the RTT probe (why the residual column is quoted carefully)

`rtt_zy` is measured by Z's own loop, so it is **load-dependent**: 2.7–4.4 ms during `client_render`
(idle client) versus 12.8–14.1 ms during `all_edge` (Z is decoding 720p60 while Y encodes). The
comparison therefore quotes `e2e` and the per-tier costs; `e2e − n·rtt_zy` (7.53 ms for
`client_render`) is internally consistent but is *not* directly comparable across the two rows.

## Files

- `client_vs_edge.md` / `.csv` / `.png` — the aggregated comparison (both plans, n=2), generated with
  `tools/compare_reports.py --aggregate`.
- `runs/<id>/` — the four raw reports: `20261201-141915`, `20261201-142024` (client_render),
  `20261201-142221`, `20261201-142329` (matched all_edge).
- Plans: `tools/plans/ws5_client_render.json`, `tools/plans/ws5_client_render_all_edge.json`.
- Reproduce: `.\venv\Scripts\python.exe tools\run_matrix.py --plan tools\plans\ws5_client_render.json
  --plan tools\plans\ws5_client_render_all_edge.json --repeat 2 --aggregate`.
