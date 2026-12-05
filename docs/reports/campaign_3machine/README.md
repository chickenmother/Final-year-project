# Campaign: three separate machines (official dataset)

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/campaign_3machine/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

First campaign where **all three tiers run on different machines** — the topology the study is
about, rather than the single-PC development setup:

| tier | machine | address | role |
|---|---|---|---|
| **X** (cloud) | lab PC (`matslabsungky`) | `100.110.89.20:8001`, Tailscale **direct** | sim A–E, render, encode |
| **Y** (edge) | `chicken-mother` (home PC) | serves Z on `:8000`, dashboard/test on `:8002` | router, fallback, test runner |
| **Z** (client) | laptop (`pc23-148d`) | dials Y at `192.168.0.101:8000` via Tailscale | decode, display, input |

Build **`dea569c`** (`dev`, tree of tag `v0.5.2-ws4.2`) on all three. Link at session start:
TCP connect to X **32–38 ms** (`manifest.json → link`); ICMP to Z 2 ms. Workload **medium**,
input `strafe`, seed `12345`, **720p60 on both encoders** (`video_observed`: x=1280x720@60 ×6,
y=1280x720@60 ×3), and the X↔Y leg delayed a **fixed 100 ms** by the plan's `delay` event — so all
three patterns share one injected delay and differ only in placement.

Protocol: `tools/run_matrix.py --repeat 3 --gap 3 --require-valid`, i.e. **9 runs, round-robin by
repeat** (so any drift in the link lands on every pattern), 5 s warm-up + 60 s window each. Every
cell succeeded on the first attempt (the 3 s gap avoids the Z-reconnect race) and **every row passed
the validity gates**. Raw reports for all nine runs are in `runs/<id>/` (json + csv + png).

## Result (median of 3 repeats)

The aggregated view is the primary one (`comparison_campaign_aggregate.md`, produced with
`--aggregate`): one line per configuration with n, median, min–max and spread. The figure
(`comparison_campaign_aggregate.png`, `--png`) draws the same numbers: bar = median, whiskers = run
min/max, lower panel = the pipeline share (`e2e − legs·rtt`, blank for All Edge because it pays no
X↔Y leg).

| pattern | n | e2e p50 (median) | min–max | spread | Δ vs All Cloud | e2e − rtt | p90 | valid |
|---|---|---|---|---|---|---|---|---|
| all_cloud | 3 | **188.10 ms** | 186.30–199.80 | 7.2 % | +0.00 ms (+0.0%) | 23.30 ms | 265.92 ms | ok |
| offload_ab | 3 | 162.00 ms | 161.60–162.40 | 0.5 % | −26.10 ms (−13.9%) | 18.80 ms | 684.30 ms | ok |
| all_edge | 3 | **30.20 ms** | 27.20–30.90 | 12.3 % | **−157.90 ms (−83.9%)** | — | 47.70 ms | ok |

Per-run detail (for inspection) stays in `comparison_campaign.md`:

| pattern | rtt p50 | e2e p50 | e2e − rtt | Δ vs All Cloud | p90 | rtt_zy p50 | per-repeat e2e |
|---|---|---|---|---|---|---|---|
| all_cloud | 164.80 ms | 188.10 ms | 24.70 ms | +0.00 ms (+0.0%) | 265.92 ms | 28.60 ms | 188.1 / 186.3 / 199.8 |
| offload_ab | 143.20 ms | 162.00 ms | 19.20 ms | −26.10 ms (−13.9%) | 684.30 ms | 15.80 ms | 161.6 / 162.4 / 162.0 |
| all_edge | 135.10 ms | 30.20 ms | — | −157.90 ms (−83.9%) | 47.70 ms | 20.80 ms | 30.9 / 27.2 / 30.2 |

Upload on Offload A/B: 525–534 KB/s. X/Y/Z fps: 60 / 60 / 60 in all nine runs (Z held 60 fps on the
laptop, so the capacity gate's promise held for the whole session).

## How to read it

- **All Edge is 83–84% faster than All Cloud in every repeat** (−157.2, −160.9, −157.9 ms), and that
  spread (±1.2%) is the run-to-run noise. Offload A/B lands between them, consistently −25.7 to
  −26.5 ms, paying ~530 KB/s of state upload for it.
- **`e2e − rtt` is 12.8–26.3 ms across all nine rows** (medians 24.7 / 19.2): the pipeline share is
  stable and small, so `e2e ≈ rtt + pipeline` holds on a real link exactly as the cost model says.
  Placement moves the *number of legs*, not the per-tick cost.
- **All Edge still pays a network hop** — the Y→Z one (~20–30 ms measured as `rtt_zy`) — because Z is
  now its own machine. That is the design: the edge tier sits next to the viewer, so its hop is the
  client link, not the WAN. It is why All Edge measures ~30 ms here versus 19.4 ms in the single-PC
  emulated matrix, where Y→Z was loopback.
- **The RTT drifted during the session** (33 ms at the capacity gate, 135–175 ms inside the runs) and
  the X-streaming rows' p90 blew up accordingly (684 ms, 1707 ms) while All Edge stayed at 42–50 ms.
  The tail on an X-streaming row is the link's bursts (TCP head-of-line + IDR), not the pipeline —
  another reason the All Edge row is the robust one.

## Caveats

1. The plans add **100 ms** of injected delay on top of the real link, so `rtt` here is
   `100 + link`, not the bare link. The comparison is internally consistent (all rows share the
   injection); do not mix these numbers with the no-injection runs.
2. All Cloud/Offload `rtt` includes X's own video queueing (the ping shares X's socket), whereas All
   Edge's X is idle — so `rtt` is not directly comparable *across* patterns, only within a pattern.
   That is what `e2e − rtt` and the tick-based reading are for.
3. One session, one link state. Repeats bound the noise within it (shown above), not the day-to-day
   variation of the lab network.

Regenerate: `.\venv\Scripts\python.exe tools\run_matrix.py --repeat 3 --x-host 100.110.89.20`
`--plan tools\plans\ws4_2_wan_100ms_all_cloud.json --plan …offload_ab.json --plan …all_edge.json`
`--require-valid --out logs\reports\comparison_campaign.md`.
