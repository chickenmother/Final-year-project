# Tests, and what the numbers say

This is the evidence chapter: the test matrix, what each column means, and one
sheet per placement pattern with every run behind it. The tables under §0, §4 and
§5.9 are generated from the archived reports by `tools/results_sheet.py`; the
prose is written by hand and quotes them. `python tools/results_sheet.py --check`
fails if a table stops matching the reports, so a number cannot drift from the run
it claims to quote.

## Aim

One question, asked four ways: **if the game already runs locally, what does each
placement of the pipeline cost, and where does each one break?**

The placements are not a preference, they are points on a line — the further the
pipeline reaches, the more of the machine you get and the more latency you pay:

- **All Cloud** — everything on X. The expensive machine does the work, but every
  frame crosses the wide-area link.
- **Offload A/B** — the game state and the input simulation move to Y; X keeps
  render, encode and the audio. One crossing per frame, upstream state as well.
- **Offload C** — only the last stage (present) and audio stay on Y. A *pixel*
  crosses the link per tick instead of state, which makes the chain
  flow-controlled rather than pipelined.
- **All Edge** — the whole pipeline on Y. No wide-area hop at all; Z is a viewer
  on the local network.
- **client render** — the state goes *down* to Z and Z draws the frame itself.
  There is no encoder anywhere: the trade is bandwidth and trust against codec
  cost.
- **legacy fallback** — the all-or-nothing baseline: when the link degrades, the
  entire pipeline moves. It is in the matrix to be beaten, not recommended.

Two further axes locate the boundary rather than the pattern: **render load**
(how heavy the game must get before drawing it locally stops holding 60 fps) and
**client load** (the same question asked only of End Z, which is the asymmetry a
weak client actually has).

## Prerequisite

**Machines.** Three physical hosts, each running one tier of the harness.

| role | host | CPU | logical CPUs | link |
|---|---|---|---|---|
| X — cloud | lab PC `matslabsungky` | 12 threads | 12 | Tailscale direct to Y |
| Y — middle | home PC `chicken-mother` | 16 threads | 16 | the same link; LAN to Z |
| Z — end | laptop | 8 threads | 8 | LAN to Y |

The X↔Y link carries an injected **100 ms** delay for the matrix datasets
(`ws4_2_wan_100ms_*`), which is what makes the WAN cost reproducible rather than
a property of that evening's network. Z sits on the LAN, so the Y↔Z probe reads
a few milliseconds — **Z's location is not a dimension of this matrix** and the
report says so in its boundaries.

**Build.** Each dataset is one session on one build, and the sheets name the
dataset on every row so a reader can see which session a number came from —
`campaign_v3` was measured at `27f4c97`, the load sweeps a day or two later. Those
commits differ, and one field moved with them: the Y↔Z LAN hop doubled between
sessions (5–6 → 10–14 ms RTT), which shifts the two edge-side patterns by several
milliseconds while leaving the WAN-side ones within 2 %. That is why §5.9
re-measures the core cells on a single build and quotes the difference instead of
hiding it, and why every sheet carries the date and the report id.

**Harness.** `tools/run_matrix.py` runs N repeats round-robin, enforces the
validity gates (`--require-valid`), records a manifest per session and archives
each run as `<id>.json` / `.csv` / `.png`. `common.compare` recomputes the
verdicts quoted here; `tools/render_load.py` prints the per-tier stage costs.

```powershell
# one dataset (Y and Z up; X too for anything that is not all_edge/all_on_y)
.\venv\Scripts\python.exe tools\run_matrix.py `
    --plan tools\plans\ws4_2_wan_100ms_all_cloud.json --repeat 5 `
    --aggregate --out logs\reports\campaign_v3.md --require-valid

# every in-scope dataset, in one session, same build (drops the dashboard first)
powershell -ExecutionPolicy Bypass -File tools\rerun_all.ps1
```

## Contents

0. [Provenance](#0-provenance) — which commit, which dataset, how many runs.
1. [The matrix](#1-the-matrix) — the cells, their cost, and why these cells.
2. [What each pattern does](#2-what-each-pattern-does) — who runs what, and what crosses.
3. [Variables](#3-variables) — formula, unit and the way each one can mislead.
4. [Sheets](#4-sheets) — one per pattern, every run, timing and resources.
5. [Findings](#5-findings) — what the numbers say.
6. [Conclusion](#6-conclusion) — one paragraph a reader can quote.
7. [Boundaries](#7-boundaries) — what this testbed cannot claim.

## 0. Provenance

Which commit, which dataset, how many runs. A dataset is one session on one
build; the sheets in §4 pool the datasets by pattern and always name the dataset
on the row, so a reader can see which session a number came from.

<!-- generated: begin provenance -->
| dataset | commit | runs | patterns |
|---|---|---|---|
| `campaign_v3/` | 27f4c97 | 30 | all_cloud, all_edge, client_render, offload_ab |
| `campaign_v3_b/` | 8f91d8d | 18 | all_cloud, all_edge, client_render, legacy, offload_c |
| `render_load/` | a7eddfc | 24 | all_edge, client_render |
| `client_load/` | 58b67a6 + cecc055 + df824fc | 28 | all_cloud, all_edge, client_render, offload_c |
| `stress_matrix/` | 125fd6b + cecc055 | 14 | all_cloud, all_edge, client_render, offload_ab, offload_c |
| `hardware_codec/` | bba4d1a | 13 | all_edge, client_render |
| `legacy_fallback/` | see README | 2 | legacy |
| `local_floor/` | see README | 3 | local |

Deliberately **not** tabulated: `campaign_3machine/` (campaign v1, superseded by v3); `campaign_v2/` (superseded by v3); `client_render/` (the early n=2 matched pair, superseded by v3); `stress_set/` (superseded by render_load; its 1080p conclusion was corrected).

<!-- generated: end provenance -->

Older datasets are kept in the repository because the report references them
historically, but no table here quotes them. `local_floor/` and
`legacy_fallback/` predate the session-manifest scheme, so their commit column
reads "see README"; both are small, single-purpose datasets (a one-machine floor
and a 200 ms fallback timeline) that were not re-measured. The re-measurement of
the whole matrix — 98 runs on one build, used in §5.9 — lives in
`recheck_20261205/` and is deliberately **not** pooled into the sheets: it exists
to be compared with them, not to double their row count.


## 1. The matrix

The cells are chosen, not exhaustive: `ws5-test-method-and-matrix.md` sets out why
each one earns its machine time. Cost is `2 + 20 s` or `5 + 60 s` per run plus
~8 s of setup, and every cell was repeated at least twice, round-robin, so the
quoted spread is run-to-run variance and not drift within one run.

| dataset | what it varies, and nothing else | cells × repeats | runs |
|---|---|---|---|
| `campaign_v3/` | the four core patterns plus two client-render variants, on the 100 ms link | 6 × 5 | 30 |
| `campaign_v3_b/` | a **300 ms transient** for 5 s at t=25 s, on four patterns; the **Offload C** placement gap; **1080p30** | 6 × 3 | 18 |
| `render_load/` | `render_overdraw` N ∈ {2,4,8,16,32,64} on All Edge and client render | 12 × 2 | 24 |
| `client_load/` | `client_overdraw` on End Z only (Y stays ×1), N ∈ {4,8,12,16,32,48,64}, plus an All Edge baseline in the same session | 8 × 2 | 16 |
| `stress_matrix/` | every pattern at the same `overdraw` ×32 | 5 × 2 | 10 |
| `hardware_codec/` | the same three overdraw cells with Y on NVENC and Z on QSV | 3 × 2 (+1 probe) | 13 |

Every row of `campaign_v3` and `campaign_v3_b` carries its own verdict from the
validity gates; rows that fail a gate are reported as results, never dropped
("yes it is just a result, so it's ok"). A cell that cannot hold its target frame
rate is a finding about the testbed, and §4 prints it with a ✗.

**Why each cell exists.**

- **The four core patterns** are the placement ladder itself; without matched RTT
  the deltas would be placement *and* network.
- **The 1080p and heavy variants** ask whether the ladder's answer changes with
  the codec's load rather than the link's (`campaign_v3`), and whether it is the
  codec or the resolution that this rig cannot afford (`campaign_v3_b`, 30 fps).
- **The transient** separates a fallback that reacts from one that filters: a
  pattern that never crosses the disturbed leg should not notice it.
- **Offload C** prices a *flow-controlled* crossing — the gap between a pattern
  that never waits for the far side and one that must, at the same RTT.
- **Render load** finds the point where drawing locally stops holding 60 fps,
  which is the only honest way to say *when* streaming is worth it.
- **Client load** asks the same of Z alone, because a weak client cannot move
  render to X without also asking X for pixels.
- **Stress matrix** puts all five patterns under one identical load, so the
  ranking at ×32 can be compared with the ranking at ×1.
- **The hardware cell** tests the obvious fix (NVENC/QSV) rather than assuming
  it; it came out negative, and the report says so.

## 2. What each pattern does

`A` capture · `B` input · `C` sim · `D` render · `E` encode/present · `U` audio ·
`L` link probe. A pattern is a **placement**: which tier each task runs on. What
differs between patterns is therefore *who spends the CPU* and *what crosses the
network each tick*.

| pattern | A,B,C | D | E | what crosses X↔Y | wire per tick | chain |
|---|---|---|---|---|---|---|
| **All Cloud** | X | X | X | pixels down + state up | H.264, ~2–4 Mbps | pipelined |
| **Offload A/B** | **A,B on Y**, C on X | X | X | pixels down + state up | H.264 + state | pipelined |
| **Offload C** | X | **Y** | **Y** | **state up** — the render moved, the encode did not | state up, then H.264 Y→Z | **flow-controlled, 1/RTT** |
| **All Edge** | Y | Y | Y | nothing crosses X↔Y | H.264 Y→Z (LAN) | pipelined |
| **client render** | Y | **Z** | **Z**, present only — no encoder | **state down only** | JSON ~9 KB/tick | pipelined, no round trip |
| **legacy fallback** | whole pipeline moves | | | depends on the state it is in | — | all-or-nothing |

Two consequences matter for reading §4. A **pipelined** pattern keeps 60 tick/s
at any RTT and pays in latency; its cost is `e2e`. A **flow-controlled** pattern
runs at `1/(round trip)` and pays in tick rate; its cost is `ticks/s` and the
per-tick `e2e`, and quoting `e2e` alone would flatter a chain that is barely
running. Both columns are therefore printed on every row — with `—` where a
pipelined preset does not record a tick rate, because it has none to report.

`client render` is the only pattern with **no codec in the path at all**: Z
receives the state (`{"t":"state","tick","seq","size","s"}`, ~9 KB) and draws the
frame, so `E` is a present, not an encode. That is what makes 1080p cheaper there
than 720p is on the streaming patterns — and what makes it need the game code and
the authoritative state on the client, which a thin client could not have.



## 3. Variables

Every column in §4, with its formula, its unit, and the way it can mislead. These
are the units the reports store; nothing is rescaled for presentation.

| column | definition | unit | how it can mislead |
|---|---|---|---|
| `e2e p50` | median of `e2e_raw` over the samples of one run: the latency from input to presented frame, **no EMA** | ms | a p50 hides a transient — read `p90`/`max` for those |
| `e2e p90` | 90th percentile of the same samples | ms | with a few hundred samples a p99 is noise; p90 is the tail this document quotes |
| `max` | the largest single sample in the run | ms | one sample can be one stall; never read it as a central tendency |
| `e2e − n·rtt` | `median(e2e) − n × rtt`, where **n** is the number of crossings the row pays and **rtt** is the probe for *that* leg (X↔Y for pixel/state legs, Y↔Z for a Z-side row) | ms | the probe shares the socket with the stream, so on a real link it carries queueing and subtracting it over-subtracts; on the injected 100 ms link it is honest. `—` means **0 crossings**, not a missing value |
| `rtt xy` / `rtt yz` | app-level ping p50 between tiers, through the same socket the pipeline uses | ms | it is load-dependent and day-dependent: `rtt yz` rises several-fold while Z decodes 1080p, and it doubled between sessions (5–6 → 10–14 ms) on the same LAN, which is the one field that shifts the edge-side patterns between datasets (§5.9) |
| `ticks/s` | completed pipeline ticks per second, from the middle tier's aggregate | 1/s | the column to compare for a flow-controlled chain; 60.0 is the ceiling |
| Z fps | frames the client actually presented | 1/s | a client at 60.0 fps can still be seconds behind — read it with `e2e` |
| `CPU cores X/Y/Z` | **one process** on each tier, in units of one core (`0.69` = 69 % of one core) | cores | Task Manager shows a percentage of the whole machine: divide by that tier's logical CPUs (12 / 16 / 8) for the familiar figure — §4 prints both |
| `machine % X/Y/Z` | `cores × 100 / logical_cpus` | % | it is not "the box is 7 % busy", it is "this process uses 7 % of the box's total capacity" |
| RSS | resident set size of each tier's process | MB | Python's allocator keeps what it touched; this is not a leak measurement |
| `Z decode/copy/present/render` | per frame: codec decode · PIL→bytes · blit+flip · game render | ms | `present` depends on the **window being visible** — a hidden window's flip returns immediately and understates it. The load sweeps (`render_load`, `client_load`, `stress_matrix`) and the hardware session ran with the client window behind the console, so their `present` (0.1–0.3 ms) is a floor; §5.9 re-measures the same cells with the window visible and confirms 1.4 ms |
| `Y render/encode` | the middle tier's own `D` and `E` p50, from `task_stats` | ms | `—` when Y does not run that task in this pattern |
| `codec Y enc / Z dec` | the backend each tier reported (`h264`, `h264_qsv`) | — | a tier that *encodes* does not report the name of its encoder, so the NVENC session is visible only through Z's decoder and the session notes |
| wire | `frame_kb`, the **achieved** pixel-frame size, or bytes per state message | KB/frame · B | it is what arrived, not what was configured |
| stalls | channel stalls — frames the transport had to drop during that run | count | any stall invalidates the row, because it is no longer one pipeline. A **chain gate timeout** is a *different* counter (`chain_timeouts`) and is flow control working, not a fault |

**Verdict.** Recomputed for every row by `common.compare.validity`, which asks five
questions and prints the ones that failed: were there samples; was the leg the row
pays actually probed (`rtt 0` fails unless the row is local or its chain is known
to cross nothing); did the tick ever step **backwards**; did the channel
**stall**; and did the client keep up — `z_fps` below **57** on a preset, or below
**90 % of the chain's own tick rate** on a flow-controlled chain, judged against
its own rate because that is what such a chain can do. `✗` prints the failed gate
and how many rows failed it. There is deliberately **no latency ceiling**: a slow
row is a result, not an error. A row marked **⚠ load not applied** is excluded
from the averages for a different reason — the plan declared a render multiplier
that the tier never applied (it was measured before the knob reached the tier that
renders), so its latency says nothing about that load.

## 4. Sheets

One sheet per pattern, pooling every in-scope dataset that measured it. Each sheet
is three tables:

1. **Per cell** — the aggregate a reader should quote: `n`, median, min–max,
   spread, `e2e − n·rtt`, `ticks/s`, Z fps, CPU, verdict. Medians are of the
   **per-run p50s**, not of pooled samples: pooling hides exactly the run-to-run
   variance the repeats exist to expose.
2. **Runs — timing and network** — one row per run: the conditions it ran under
   (dataset, plan, warmup+duration, resolution, overdraw, injected delay) beside
   the timing and the crossings it paid.
3. **Runs — resources and stages** — one row per run: what each tier spent, in
   cores and in machine %, and where the per-frame time went.

Rows are never dropped. A run that failed a gate carries `✗` and the gate; a run
whose declared load was not applied carries `⚠` and is excluded from the
averages above it, because averaging it would understate the load it claims.

**Two sheet-specific notes.** In §4.6 the legacy runs are listed one per row and
never averaged: they are the *same plan* under different fallback thresholds (an
environment setting the report does not record), so two rows there are two
conditions, not two repeats. Which condition each row is can be read from the
tier that went idle — `x_fps` 0.0 means the whole pipeline moved to Y, 57.0 means
it stayed on X. A negative `e2e − n·rtt` in that sheet is the over-subtraction
described in §3, not a measurement error: the probe on a real link carries
queueing the pipeline never pays. §4.7 is a single-machine floor measured with
`tools/local_bench.py`, so it has no network, no decoder and no verdict worth
failing.

<!-- generated: begin sheets -->
<!-- generated: sheet all_cloud -->
### 4.1 All Cloud

_6 run(s) excluded: the plan declared a render load the tier did not apply (measured before the knob reached it; they are listed below, marked ⚠)._

**Per cell** — median of the repeats, validity recomputed; rows whose declared render load was not applied are excluded from the averages

| dataset | cell | placement | n | e2e p50 | min–max | spread | e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| campaign_v3 | WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | all_cloud | 5 | 185.8 ms | 179.4–190.2 | 5.8 % | 16.5 ms | — | 59.8 | 0.85 / 0.06 / 0.69 | ok |
| campaign_v3_b | WS5 tails - All Cloud (medium, 720p60) + 300 ms spike for 5 s at t=25 | all_cloud | 3 | 77.3 ms | 72.5–80.9 | 10.8 % | 12.8 ms | — | 60.0 | 0.91 / 0.05 / 0.65 | ok |
| stress_matrix | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | all_cloud | 1 | 981.0 ms | 981.0–981.0 | 0.0 % | 780.0 ms | — | 40.1 | 1.55 / 0.06 / 0.65 | ✗ z_fps (1/1) |

**Runs — timing and network**

| date | time | report | dataset | cell | warmup+dur | res@Hz | overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | e2e − n·rtt | ticks/s | Z fps | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-03 | 17:37:29 | `20261203-173729` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 179.4 | 215.0 | 669.8 | 163.1 | 7.0 | 16.3 | — | 60.3 | ok |
| 2026-12-03 | 17:44:21 | `20261203-174421` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 185.8 | 294.2 | 708.3 | 169.3 | 8.6 | 16.5 | — | 60.0 | ok |
| 2026-12-03 | 17:51:13 | `20261203-175113` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 185.7 | 254.8 | 843.0 | 163.8 | 7.8 | 21.9 | — | 59.8 | ok |
| 2026-12-03 | 17:58:05 | `20261203-175805` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 188.5 | 263.1 | 667.8 | 171.1 | 8.1 | 17.4 | — | 59.3 | ok |
| 2026-12-03 | 18:04:56 | `20261203-180456` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 190.2 | 557.6 | 1269.8 | 173.7 | 8.1 | 16.5 | — | 59.6 | ok |
| 2026-12-04 | 15:23:25 | `20261204-152325` | campaign_v3_b | WS5 tails - All Cloud (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 80.9 | 357.9 | 576.7 | 66.4 | 5.8 | 14.5 | — | 60.1 | ok |
| 2026-12-04 | 15:29:08 | `20261204-152908` | campaign_v3_b | WS5 tails - All Cloud (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 77.3 | 170.7 | 597.4 | 64.5 | 6.3 | 12.8 | — | 60.0 | ok |
| 2026-12-04 | 15:34:51 | `20261204-153451` | campaign_v3_b | WS5 tails - All Cloud (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 72.5 | 150.4 | 420.2 | 63.0 | 5.4 | 9.5 | — | 60.0 | ok |
| 2026-12-05 | 14:19:50 | `20261205-141950` | client_load | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 5+20s | — | x32 / x1 | 100 ms @ 0s | 179.7 | 226.6 | 312.0 | 164.2 | 7.0 | 15.5 | — | 61.6 | ⚠ load not applied |
| 2026-12-05 | 14:20:47 | `20261205-142047` | client_load | WS5 super stress - All Cloud, overdraw x64 (medium, 720p60) | 5+20s | — | x64 / x1 | 100 ms @ 0s | 183.4 | 318.0 | 715.6 | 168.0 | 7.6 | 15.4 | — | 60.7 | ⚠ load not applied |
| 2026-12-05 | 14:21:44 | `20261205-142144` | client_load | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 5+20s | — | x32 / x1 | 100 ms @ 0s | 180.8 | 197.4 | 227.2 | 160.8 | 6.8 | 20.0 | — | 60.0 | ⚠ load not applied |
| 2026-12-05 | 14:22:41 | `20261205-142241` | client_load | WS5 super stress - All Cloud, overdraw x64 (medium, 720p60) | 5+20s | — | x64 / x1 | 100 ms @ 0s | 182.2 | 213.8 | 402.7 | 163.7 | 6.0 | 18.5 | — | 60.1 | ⚠ load not applied |
| 2026-12-05 | 14:54:16 | `20261205-145416` | stress_matrix | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 5+20s | — | x32 / x1 | 100 ms @ 0s | 192.1 | 432.6 | 925.9 | 177.0 | 7.2 | 15.1 | — | 59.7 | ⚠ load not applied |
| 2026-12-05 | 14:56:40 | `20261205-145640` | stress_matrix | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 5+20s | — | x32 / x1 | 100 ms @ 0s | 181.4 | 213.9 | 234.6 | 164.8 | 6.0 | 16.6 | — | 59.7 | ⚠ load not applied |
| 2026-12-05 | 15:19:56 | `20261205-151956` | stress_matrix | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 5+20s | — | x32 / x32 | 100 ms @ 0s | 981.0 | 1596.3 | 1596.3 | 201.0 | 7.8 | 780.0 | — | 40.1 | ✗ z_fps 40 < 57 |

**Runs — resources and stages**

| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | Z decode/copy/present/render ms | Y render/encode ms | X fps | codec Y enc / Z dec | wire | stalls |
|---|---|---|---|---|---|---|---|---|---|
| `20261203-173729` | 0.93 / 0.06 / 0.69 | 7.8 / 0.4 / 8.6 | 87 / 67 / 110 | 4.8 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 7.0 KB / y 8.5 KB | — |
| `20261203-174421` | 0.85 / 0.06 / 0.69 | 7.1 / 0.4 / 8.6 | 87 / 86 / 112 | 4.8 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 6.9 KB / y 9.2 KB | — |
| `20261203-175113` | 0.85 / 0.05 / 0.73 | 7.1 / 0.3 / 9.1 | 87 / 86 / 111 | 4.7 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 6.8 KB / y 21.4 KB | — |
| `20261203-175805` | 0.84 / 0.06 / 0.66 | 7.0 / 0.4 / 8.2 | 87 / 87 / 110 | 4.8 / 1.1 / 1.4 / — | — / — | 60 | — / h264 | x 6.9 KB / y 9.4 KB | — |
| `20261203-180456` | 0.83 / 0.05 / 0.71 | 6.9 / 0.3 / 8.9 | 87 / 87 / 111 | 4.8 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 6.8 KB / y 13.3 KB | — |
| `20261204-152325` | 0.91 / 0.05 / 0.62 | 7.6 / 0.3 / 7.8 | 84 / 96 / 95 | 4.7 / 1.3 / 0.3 / — | — / — | 60 | — / h264 | x 6.8 KB / y 8.5 KB | — |
| `20261204-152908` | 0.96 / 0.06 / 0.67 | 8.0 / 0.4 / 8.4 | 85 / 97 / 95 | 4.6 / 1.2 / 0.3 / — | — / — | 60 | — / h264 | x 7.2 KB / y 8.8 KB | — |
| `20261204-153451` | 0.84 / 0.05 / 0.65 | 7.0 / 0.3 / 8.1 | 86 / 96 / 95 | 4.7 / 1.1 / 0.4 / — | — / — | 60 | — / h264 | x 6.9 KB / y 5.1 KB | — |
| `20261205-141950` | 0.80 / 0.06 / 0.79 | 6.7 / 0.4 / 9.9 | 84 / 85 / 95 | 5.4 / 1.6 / 0.3 / — | — / — | 60 | — / h264 | x 6.8 KB / y 9.0 KB | — |
| `20261205-142047` | 0.84 / 0.07 / 0.73 | 7.0 / 0.4 / 9.1 | 84 / 95 / 94 | 5.2 / 1.4 / 0.3 / — | — / — | 60 | — / h264 | x 6.8 KB / y 9.2 KB | — |
| `20261205-142144` | 0.90 / 0.07 / 0.67 | 7.5 / 0.4 / 8.4 | 84 / 95 / 95 | 4.6 / 1.3 / 0.3 / — | — / — | 60 | — / h264 | x 6.7 KB / y 9.3 KB | — |
| `20261205-142241` | 0.79 / 0.09 / 0.59 | 6.6 / 0.6 / 7.4 | 85 / 95 / 95 | 4.5 / 1.1 / 0.3 / — | — / — | 60 | — / h264 | x 6.8 KB / y 9.6 KB | — |
| `20261205-145416` | 0.87 / 0.07 / 0.64 | 7.2 / 0.4 / 8.0 | 85 / 95 / 86 | 4.6 / 1.2 / 0.3 / — | — / — | 60 | — / h264 | x 6.9 KB / y 9.2 KB | — |
| `20261205-145640` | 0.86 / 0.07 / 0.62 | 7.2 / 0.4 / 7.8 | 85 / 86 / 94 | 4.6 / 1.1 / 0.3 / — | — / — | 60 | — / h264 | x 7.0 KB / y 8.9 KB | — |
| `20261205-151956` | 1.55 / 0.06 / 0.65 | 12.9 / 0.4 / 8.1 | 84 / 84 / 94 | 5.4 / 1.6 / 0.3 / — | — / — | 60 | — / h264 | x 8.3 KB / y 9.6 KB | — |

<!-- generated: end sheet all_cloud -->

<!-- generated: sheet offload_ab -->
### 4.2 Offload A/B

_2 run(s) excluded: the plan declared a render load the tier did not apply (measured before the knob reached it; they are listed below, marked ⚠)._

**Per cell** — median of the repeats, validity recomputed; rows whose declared render load was not applied are excluded from the averages

| dataset | cell | placement | n | e2e p50 | min–max | spread | e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| campaign_v3 | WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | offload_ab | 5 | 159.4 ms | 156.2–165.6 | 5.9 % | 10.0 ms | — | 59.9 | 0.93 / 0.08 / 0.68 | ok |
| stress_matrix | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | offload_ab | 2 | 165.6 ms | 165.4–165.7 | 0.2 % | 13.9 ms | — | 60.0 | 1.39 / 0.09 / 0.60 | ok |

**Runs — timing and network**

| date | time | report | dataset | cell | warmup+dur | res@Hz | overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | e2e − n·rtt | ticks/s | Z fps | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-03 | 17:38:38 | `20261203-173838` | campaign_v3 | WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 159.5 | 268.9 | 965.3 | 149.8 | 6.0 | 9.7 | — | 59.9 | ok |
| 2026-12-03 | 17:45:29 | `20261203-174529` | campaign_v3 | WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 156.2 | 234.9 | 972.7 | 145.7 | 3.7 | 10.5 | — | 59.9 | ok |
| 2026-12-03 | 17:52:22 | `20261203-175222` | campaign_v3 | WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 159.4 | 340.9 | 1701.5 | 146.9 | 4.7 | 12.5 | — | 60.0 | ok |
| 2026-12-03 | 17:59:13 | `20261203-175913` | campaign_v3 | WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 165.6 | 911.8 | 1691.9 | 167.0 | 10.3 | -1.4 | — | 59.9 | ok |
| 2026-12-03 | 18:06:05 | `20261203-180605` | campaign_v3 | WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 156.5 | 257.4 | 619.8 | 149.4 | 4.1 | 7.1 | — | 60.0 | ok |
| 2026-12-05 | 14:54:45 | `20261205-145445` | stress_matrix | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | 100 ms @ 0s | 152.9 | 161.5 | 200.8 | 142.0 | 2.6 | 10.9 | — | 60.0 | ⚠ load not applied |
| 2026-12-05 | 14:57:08 | `20261205-145708` | stress_matrix | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | 100 ms @ 0s | 155.0 | 158.9 | 210.6 | 143.7 | 5.0 | 11.3 | — | 59.8 | ⚠ load not applied |
| 2026-12-05 | 15:21:13 | `20261205-152113` | stress_matrix | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 165.7 | 174.1 | 256.5 | 147.3 | 7.0 | 18.4 | — | 59.9 | ok |
| 2026-12-05 | 15:21:41 | `20261205-152141` | stress_matrix | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 165.4 | 336.9 | 989.5 | 155.9 | 6.2 | 9.5 | — | 60.0 | ok |

**Runs — resources and stages**

| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | Z decode/copy/present/render ms | Y render/encode ms | X fps | codec Y enc / Z dec | wire | stalls |
|---|---|---|---|---|---|---|---|---|---|
| `20261203-173838` | 0.91 / 0.08 / 0.67 | 7.6 / 0.5 / 8.4 | 87 / 70 / 110 | 4.5 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 6.9 KB / y 8.2 KB | — |
| `20261203-174529` | 0.95 / 0.09 / 0.66 | 7.9 / 0.6 / 8.2 | 87 / 86 / 111 | 4.7 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 6.9 KB / y 9.0 KB | — |
| `20261203-175222` | 0.94 / 0.08 / 0.71 | 7.8 / 0.5 / 8.9 | 87 / 86 / 111 | 4.6 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 6.8 KB / y 6.8 KB | — |
| `20261203-175913` | 0.91 / 0.08 / 0.74 | 7.6 / 0.5 / 9.2 | 88 / 87 / 110 | 4.7 / 1.1 / 1.4 / — | — / — | 60 | — / h264 | x 6.9 KB / y 11.2 KB | — |
| `20261203-180605` | 0.93 / 0.07 / 0.68 | 7.8 / 0.4 / 8.5 | 87 / 87 / 110 | 4.6 / 1.2 / 1.4 / — | — / — | 60 | — / h264 | x 6.9 KB / y 8.1 KB | — |
| `20261205-145445` | 0.97 / 0.09 / 0.54 | 8.1 / 0.6 / 6.8 | 85 / 85 / 86 | 4.6 / 1.1 / 0.3 / — | — / — | 60 | — / h264 | x 6.9 KB / y 8.7 KB | — |
| `20261205-145708` | 0.85 / 0.12 / 0.59 | 7.1 / 0.8 / 7.4 | 85 / 86 / 94 | 4.6 / 1.1 / 0.3 / — | — / — | 60 | — / h264 | x 6.8 KB / y 9.1 KB | — |
| `20261205-152113` | 1.32 / 0.10 / 0.62 | 11.0 / 0.6 / 7.8 | 84 / 84 / 86 | 4.6 / 1.2 / 0.3 / — | — / — | 60 | — / h264 | x 6.9 KB / y 9.2 KB | — |
| `20261205-152141` | 1.45 / 0.08 / 0.59 | 12.1 / 0.5 / 7.4 | 85 / 84 / 87 | 4.7 / 1.1 / 0.3 / — | — / — | 60 | — / h264 | x 6.7 KB / y 8.9 KB | — |

<!-- generated: end sheet offload_ab -->

<!-- generated: sheet offload_c -->
### 4.3 Offload C (A,B,C on X · D,E on Y)

**Per cell** — median of the repeats, validity recomputed; rows whose declared render load was not applied are excluded from the averages

| dataset | cell | placement | n | e2e p50 | min–max | spread | e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| campaign_v3_b | WS5 placement gap - A,B,C on X / D,E on Y (offload C: cloud sim, edge render+enc | custom | 3 | 56.5 ms | 55.7–59.5 | 6.8 % | -10.5 ms | 17.1 | 17.6 | 0.01 / 0.34 / 0.29 | ok |
| client_load | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | custom | 2 | 73.6 ms | 73.2–74.0 | 1.2 % | 1.0 ms | 15.8 | 15.7 | 0.01 / 0.43 / 0.33 | ok |
| client_load | WS5 super stress - Offload C, overdraw x64 (medium, 720p60) | custom | 2 | 102.2 ms | 93.8–110.6 | 16.4 % | 23.8 ms | 20.8 | 19.4 | 0.01 / 0.72 / 0.33 | ✗ z_fps (1/2) |
| stress_matrix | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | custom | 2 | 80.2 ms | 77.3–83.2 | 7.4 % | 5.8 ms | 14.6 | 14.8 | 0.01 / 0.49 / 0.28 | ok |

**Runs — timing and network**

| date | time | report | dataset | cell | warmup+dur | res@Hz | overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | e2e − n·rtt | ticks/s | Z fps | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-04 | 15:27:59 | `20261204-152759` | campaign_v3_b | WS5 placement gap - A,B,C on X / D,E on Y (offload C: cloud sim, edge render+enc | 5+60s | 1280x720@60Hz | x1 / x1 | none | 59.5 | 222.2 | 1394.9 | 74.9 | 4.1 | -15.4 | 14.8 | 16.6 | ok |
| 2026-12-04 | 15:33:42 | `20261204-153342` | campaign_v3_b | WS5 placement gap - A,B,C on X / D,E on Y (offload C: cloud sim, edge render+enc | 5+60s | 1280x720@60Hz | x1 / x1 | none | 55.7 | 61.0 | 155.4 | 67.0 | 5.2 | -11.3 | 17.1 | 17.6 | ok |
| 2026-12-04 | 15:39:25 | `20261204-153925` | campaign_v3_b | WS5 placement gap - A,B,C on X / D,E on Y (offload C: cloud sim, edge render+enc | 5+60s | 1280x720@60Hz | x1 / x1 | none | 56.5 | 81.1 | 140.1 | 66.7 | 5.4 | -10.2 | 19.8 | 17.8 | ok |
| 2026-12-05 | 14:20:18 | `20261205-142018` | client_load | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | none | 73.2 | 136.9 | 231.9 | 73.2 | 9.3 | 0.0 | 15.8 | 15.6 | ok |
| 2026-12-05 | 14:21:15 | `20261205-142115` | client_load | WS5 super stress - Offload C, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x1 | none | 93.8 | 137.2 | 337.7 | 75.6 | 24.1 | 18.2 | 18.7 | 15.1 | ✗ z_fps 15.1 < 16.9 (chain 18.7 tick/s) |
| 2026-12-05 | 14:22:12 | `20261205-142212` | client_load | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | none | 74.0 | 129.1 | 141.6 | 72.1 | 8.1 | 2.0 | 15.8 | 15.8 | ok |
| 2026-12-05 | 14:23:10 | `20261205-142310` | client_load | WS5 super stress - Offload C, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x1 | none | 110.6 | 137.5 | 165.8 | 81.3 | 20.6 | 29.3 | 22.8 | 23.7 | ok |
| 2026-12-05 | 14:55:14 | `20261205-145514` | stress_matrix | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | none | 83.2 | 135.5 | 148.8 | 76.2 | 10.0 | 7.0 | 14.6 | 14.5 | ok |
| 2026-12-05 | 14:57:37 | `20261205-145737` | stress_matrix | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | none | 77.3 | 132.3 | 150.5 | 72.6 | 9.2 | 4.7 | 14.5 | 15.0 | ok |

**Runs — resources and stages**

| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | Z decode/copy/present/render ms | Y render/encode ms | X fps | codec Y enc / Z dec | wire | stalls |
|---|---|---|---|---|---|---|---|---|---|
| `20261204-152759` | 0.01 / 0.27 / 0.28 | 0.1 / 1.7 / 3.5 | 74 / 96 / 94 | 7.2 / 1.5 / 0.3 / — | 0.5 / 4.6 | 0 | — / h264 | 67 B/msg | 0 |
| `20261204-153342` | 0.01 / 0.35 / 0.29 | 0.1 / 2.2 / 3.6 | 76 / 96 / 95 | 7.5 / 1.3 / 0.4 / — | 0.6 / 4.5 | 0 | — / h264 | 67 B/msg | 0 |
| `20261204-153925` | 0.01 / 0.34 / 0.37 | 0.1 / 2.1 / 4.6 | 76 / 97 / 95 | 7.5 / 1.3 / 0.3 / — | 0.6 / 4.9 | 0 | — / h264 | 67 B/msg | 0 |
| `20261205-142018` | 0.01 / 0.41 / 0.32 | 0.1 / 2.6 / 4.0 | 84 / 94 / 95 | 9.1 / 1.7 / 0.3 / — | 11.7 / 4.7 | 0 | — / h264 | 66 B/msg | 0 |
| `20261205-142115` | 0.01 / 0.65 / 0.32 | 0.1 / 4.1 / 4.0 | 85 / 94 / 95 | 8.0 / 1.5 / 0.3 / — | 23.5 / 4.9 | 0 | — / h264 | 66 B/msg | 0 |
| `20261205-142212` | 0.01 / 0.45 / 0.34 | 0.1 / 2.8 / 4.2 | 84 / 95 / 95 | 8.4 / 1.4 / 0.3 / — | 12.8 / 5.0 | 0 | — / h264 | 66 B/msg | 0 |
| `20261205-142310` | 0.01 / 0.78 / 0.35 | 0.1 / 4.9 / 4.4 | 84 / 94 / 95 | 7.6 / 1.3 / 0.3 / — | 29.9 / 5.9 | 0 | — / h264 | 66 B/msg | 0 |
| `20261205-145514` | 0.01 / 0.53 / 0.28 | 0.1 / 3.3 / 3.5 | 85 / 94 / 86 | 8.1 / 1.3 / 0.3 / — | 12.6 / 5.0 | 0 | — / h264 | 66 B/msg | 0 |
| `20261205-145737` | 0.01 / 0.46 / 0.28 | 0.1 / 2.9 / 3.5 | 85 / 96 / 94 | 8.4 / 1.4 / 0.3 / — | 12.7 / 5.0 | 0 | — / h264 | 66 B/msg | 0 |

<!-- generated: end sheet offload_c -->

<!-- generated: sheet all_edge -->
### 4.4 All Edge

**Per cell** — median of the repeats, validity recomputed; rows whose declared render load was not applied are excluded from the averages

| dataset | cell | placement | n | e2e p50 | min–max | spread | e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| campaign_v3 | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | all_edge | 5 | 16.8 ms | 16.4–21.9 | 33.0 % | — ms | — | 60.0 | 0.00 / 0.90 / 0.68 | ok |
| campaign_v3_b | WS5 tails - All Edge (medium, 720p60) + 300 ms spike for 5 s at t=25 | all_edge | 3 | 21.3 ms | 21.3–21.6 | 1.4 % | — ms | — | 60.0 | 0.00 / 0.88 / 0.67 | ok |
| campaign_v3_b | WS5 weak client - All Edge at 1080p30 (30 Hz presentation budget) | all_edge | 3 | 35.3 ms | 35.2–36.2 | 3.0 % | — ms | — | 30.0 | 0.00 / 1.04 / 0.70 | ✗ z_fps (1/3) |
| client_load | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | all_edge | 2 | 20.6 ms | 19.5–21.7 | 10.7 % | — ms | — | 60.0 | 0.00 / 1.00 / 0.60 | ok |
| client_load | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | all_edge | 2 | 72.2 ms | 70.2–74.2 | 5.6 % | — ms | — | 52.1 | 0.00 / 1.44 / 0.54 | ✗ z_fps (2/2) |
| hardware_codec | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | all_edge | 2 | 26.9 ms | 26.2–27.4 | 4.5 % | — ms | — | 60.0 | 0.00 / 1.09 / 0.60 | ok |
| hardware_codec | WS5 render load - All Edge, overdraw x2 (medium, 720p60) | all_edge | 1 | 3836.9 ms | 3836.9–3836.9 | 0.0 % | — ms | — | 17.9 | 0.00 / 0.72 / 1.05 | ✗ z_fps (1/1) |
| hardware_codec | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | all_edge | 2 | 80.8 ms | 72.1–89.6 | 21.6 % | — ms | — | 46.8 | 0.00 / 1.25 / 0.55 | ✗ z_fps (2/2) |
| hardware_codec | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | all_edge | 2 | 112.9 ms | 110.0–115.8 | 5.2 % | — ms | — | 30.3 | 0.00 / 1.04 / 0.36 | ✗ z_fps (2/2) |
| render_load | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | all_edge | 2 | 25.7 ms | 22.9–28.4 | 21.6 % | — ms | — | 60.0 | 0.00 / 1.29 / 0.63 | ok |
| render_load | WS5 render load - All Edge, overdraw x2 (medium, 720p60) | all_edge | 2 | 19.2 ms | 16.6–21.9 | 27.5 % | — ms | — | 60.0 | 0.00 / 0.96 / 0.58 | ok |
| render_load | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | all_edge | 2 | 66.0 ms | 64.5–67.5 | 4.5 % | — ms | — | 56.2 | 0.00 / 1.56 / 0.56 | ✗ z_fps (1/2) |
| render_load | WS5 render load - All Edge, overdraw x4 (medium, 720p60) | all_edge | 2 | 20.6 ms | 19.5–21.8 | 10.9 % | — ms | — | 60.0 | 0.00 / 1.02 / 0.58 | ok |
| render_load | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | all_edge | 2 | 100.5 ms | 100.3–100.8 | 0.5 % | — ms | — | 34.7 | 0.00 / 1.11 / 0.49 | ✗ z_fps (1/2) |
| render_load | WS5 render load - All Edge, overdraw x8 (medium, 720p60) | all_edge | 2 | 21.6 ms | 20.3–22.8 | 11.6 % | — ms | — | 60.0 | 0.00 / 1.08 / 0.60 | ok |
| stress_matrix | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | all_edge | 2 | 73.9 ms | 73.1–74.8 | 2.2 % | — ms | — | 50.9 | 0.00 / 1.42 / 0.53 | ✗ z_fps (2/2) |

**Runs — timing and network**

| date | time | report | dataset | cell | warmup+dur | res@Hz | overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | e2e − n·rtt | ticks/s | Z fps | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-03 | 17:39:46 | `20261203-173946` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 16.8 | 25.0 | 29.6 | 137.8 | 5.0 | — | — | 60.0 | ok |
| 2026-12-03 | 17:46:38 | `20261203-174638` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 16.7 | 25.0 | 70.1 | 137.1 | 6.1 | — | — | 60.0 | ok |
| 2026-12-03 | 17:53:30 | `20261203-175330` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 21.9 | 25.1 | 31.1 | 135.9 | 10.1 | — | — | 60.0 | ok |
| 2026-12-03 | 18:00:22 | `20261203-180022` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 17.6 | 25.4 | 32.1 | 139.1 | 9.4 | — | — | 60.0 | ok |
| 2026-12-03 | 18:07:14 | `20261203-180714` | campaign_v3 | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 16.4 | 24.5 | 67.5 | 137.4 | 9.5 | — | — | 60.0 | ok |
| 2026-12-04 | 15:24:33 | `20261204-152433` | campaign_v3_b | WS5 tails - All Edge (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 21.3 | 23.9 | 31.8 | 35.8 | 14.2 | — | — | 60.0 | ok |
| 2026-12-04 | 15:30:17 | `20261204-153017` | campaign_v3_b | WS5 tails - All Edge (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 21.6 | 23.9 | 27.3 | 34.5 | 10.1 | — | — | 60.0 | ok |
| 2026-12-04 | 15:36:00 | `20261204-153600` | campaign_v3_b | WS5 tails - All Edge (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 21.3 | 23.9 | 32.7 | 41.0 | 13.3 | — | — | 60.0 | ok |
| 2026-12-04 | 15:41:02 | `20261204-154102` | campaign_v3_b | WS5 weak client - All Edge at 1080p30 (30 Hz presentation budget) | 5+40s | 1920x1080@30Hz | x1 / x1 | none | 35.2 | 46.7 | 52.6 | 36.5 | 9.8 | — | — | 30.0 | ✗ z_fps 30 < 57 |
| 2026-12-04 | 15:41:50 | `20261204-154150` | campaign_v3_b | WS5 weak client - All Edge at 1080p30 (30 Hz presentation budget) | 5+40s | 1920x1080@30Hz | x1 / x1 | none | 36.2 | 44.8 | 52.7 | 34.1 | 30.9 | — | — | 30.0 | ✗ z_fps 30 < 57 |
| 2026-12-04 | 15:42:39 | `20261204-154239` | campaign_v3_b | WS5 weak client - All Edge at 1080p30 (30 Hz presentation budget) | 5+40s | 1920x1080@30Hz | x1 / x1 | none | 35.3 | 43.9 | 50.9 | 35.5 | 13.3 | — | — | 30.0 | ✗ z_fps 30 < 57 |
| 2026-12-05 | 14:03:29 | `20261205-140329` | client_load | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 21.7 | 24.9 | 43.0 | 136.3 | 6.5 | — | — | 60.0 | ok |
| 2026-12-05 | 14:06:32 | `20261205-140632` | client_load | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 19.5 | 27.2 | 162.1 | 137.7 | 8.8 | — | — | 60.0 | ok |
| 2026-12-05 | 15:00:39 | `20261205-150039` | client_load | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 70.2 | 82.3 | 101.9 | 263.4 | 48.1 | — | — | 52.5 | ✗ z_fps 53 < 57 |
| 2026-12-05 | 15:01:36 | `20261205-150136` | client_load | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 74.2 | 88.1 | 111.1 | 283.2 | 49.4 | — | — | 51.8 | ✗ z_fps 52 < 57 |
| 2026-12-05 | 12:51:05 | `20261205-125105` | hardware_codec | WS5 render load - All Edge, overdraw x2 (medium, 720p60) | 5+20s | 1280x720@60Hz | x2 / x2 | 100 ms @ 0s | 3836.9 | 4136.2 | 4314.0 | 135.2 | 3866.5 | — | — | 17.9 | ✗ z_fps 18 < 57 |
| 2026-12-05 | 13:02:29 | `20261205-130229` | hardware_codec | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 26.2 | 63.1 | 99.5 | 143.2 | 19.8 | — | — | 59.9 | ok |
| 2026-12-05 | 13:03:26 | `20261205-130326` | hardware_codec | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 89.6 | 113.9 | 177.0 | 315.1 | 71.6 | — | — | 40.8 | ✗ z_fps 41 < 57 |
| 2026-12-05 | 13:04:24 | `20261205-130424` | hardware_codec | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 110.0 | 186.5 | 232.1 | 360.1 | 88.0 | — | — | 32.6 | ✗ z_fps 33 < 57 |
| 2026-12-05 | 13:05:22 | `20261205-130522` | hardware_codec | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 27.4 | 65.4 | 118.8 | 170.6 | 19.5 | — | — | 60.0 | ok |
| 2026-12-05 | 13:06:19 | `20261205-130619` | hardware_codec | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 72.1 | 95.2 | 165.5 | 263.6 | 56.9 | — | — | 52.8 | ✗ z_fps 53 < 57 |
| 2026-12-05 | 13:07:17 | `20261205-130717` | hardware_codec | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 115.8 | 177.3 | 308.5 | 378.7 | 119.1 | — | — | 28.0 | ✗ z_fps 28 < 57 |
| 2026-12-04 | 15:01:22 | `20261204-150122` | render_load | WS5 render load - All Edge, overdraw x2 (medium, 720p60) | 5+20s | 1280x720@60Hz | x2 / x2 | 100 ms @ 0s | 16.6 | 24.2 | 31.9 | 136.4 | 10.0 | — | — | 60.0 | ok |
| 2026-12-04 | 15:02:19 | `20261204-150219` | render_load | WS5 render load - All Edge, overdraw x4 (medium, 720p60) | 5+20s | 1280x720@60Hz | x4 / x4 | 100 ms @ 0s | 21.8 | 24.7 | 27.1 | 138.2 | 5.9 | — | — | 60.0 | ok |
| 2026-12-04 | 15:03:17 | `20261204-150317` | render_load | WS5 render load - All Edge, overdraw x8 (medium, 720p60) | 5+20s | 1280x720@60Hz | x8 / x8 | 100 ms @ 0s | 22.8 | 26.9 | 36.3 | 139.2 | 6.8 | — | — | 60.0 | ok |
| 2026-12-04 | 15:04:14 | `20261204-150414` | render_load | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 28.4 | 40.4 | 71.7 | 150.4 | 18.9 | — | — | 60.0 | ok |
| 2026-12-04 | 15:05:11 | `20261204-150511` | render_load | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 67.5 | 83.6 | 105.9 | 263.6 | 48.5 | — | — | 55.0 | ✗ z_fps 55 < 57 |
| 2026-12-04 | 15:06:08 | `20261204-150608` | render_load | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 100.8 | 111.9 | 165.2 | 342.1 | 68.9 | — | — | 34.7 | ✗ z_fps 35 < 57 |
| 2026-12-04 | 15:07:08 | `20261204-150708` | render_load | WS5 render load - All Edge, overdraw x2 (medium, 720p60) | 5+20s | 1280x720@60Hz | x2 / x2 | 100 ms @ 0s | 21.9 | 24.8 | 27.1 | 137.1 | 14.2 | — | — | 60.0 | ok |
| 2026-12-04 | 15:08:05 | `20261204-150805` | render_load | WS5 render load - All Edge, overdraw x4 (medium, 720p60) | 5+20s | 1280x720@60Hz | x4 / x4 | 100 ms @ 0s | 19.5 | 22.8 | 25.5 | 138.8 | 13.2 | — | — | 60.0 | ok |
| 2026-12-04 | 15:09:02 | `20261204-150902` | render_load | WS5 render load - All Edge, overdraw x8 (medium, 720p60) | 5+20s | 1280x720@60Hz | x8 / x8 | 100 ms @ 0s | 20.3 | 25.0 | 32.3 | 141.7 | 13.0 | — | — | 60.0 | ok |
| 2026-12-04 | 15:09:59 | `20261204-150959` | render_load | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 22.9 | 26.8 | 32.2 | 142.5 | 17.3 | — | — | 60.0 | ok |
| 2026-12-04 | 15:10:57 | `20261204-151057` | render_load | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 64.5 | 69.4 | 76.4 | 249.2 | 43.4 | — | — | 57.5 | ok |
| 2026-12-04 | 15:11:54 | `20261204-151154` | render_load | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 100.3 | 110.0 | 119.3 | 340.6 | 69.9 | — | — | 34.7 | ✗ z_fps 35 < 57 |
| 2026-12-05 | 14:55:42 | `20261205-145542` | stress_matrix | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | 100 ms @ 0s | 74.8 | 92.9 | 105.4 | 291.5 | 50.6 | — | — | 51.2 | ✗ z_fps 51 < 57 |
| 2026-12-05 | 14:58:06 | `20261205-145806` | stress_matrix | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | 100 ms @ 0s | 73.1 | 91.4 | 112.1 | 289.2 | 50.2 | — | — | 50.5 | ✗ z_fps 50 < 57 |

**Runs — resources and stages**

| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | Z decode/copy/present/render ms | Y render/encode ms | X fps | codec Y enc / Z dec | wire | stalls |
|---|---|---|---|---|---|---|---|---|---|
| `20261203-173946` | 0.00 / 0.78 / 0.65 | 0.0 / 4.9 / 8.1 | 86 / 94 / 110 | 4.9 / 1.2 / 1.4 / — | 0.6 / 4.7 | 0 | — / h264 | y 4.0 KB | — |
| `20261203-174638` | 0.00 / 0.94 / 0.68 | 0.0 / 5.9 / 8.5 | 86 / 96 / 110 | 4.4 / 1.1 / 1.4 / — | 0.6 / 5.2 | 0 | — / h264 | y 4.1 KB | — |
| `20261203-175330` | 0.00 / 1.01 / 0.73 | 0.0 / 6.3 / 9.1 | 88 / 96 / 110 | 4.9 / 1.1 / 1.4 / — | 0.6 / 4.7 | 0 | — / h264 | y 4.0 KB | — |
| `20261203-180022` | 0.00 / 0.89 / 0.71 | 0.0 / 5.6 / 8.9 | 87 / 96 / 110 | 4.8 / 1.2 / 1.4 / — | 0.5 / 4.6 | 0 | — / h264 | y 4.0 KB | — |
| `20261203-180714` | 0.00 / 0.90 / 0.65 | 0.0 / 5.6 / 8.1 | 87 / 96 / 110 | 4.5 / 1.1 / 1.4 / — | 0.5 / 4.6 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-152433` | 0.00 / 0.88 / 0.70 | 0.0 / 5.5 / 8.8 | 85 / 96 / 95 | 4.8 / 1.3 / 0.3 / — | 0.5 / 4.6 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-153017` | 0.00 / 0.89 / 0.58 | 0.0 / 5.6 / 7.2 | 85 / 96 / 95 | 4.7 / 1.1 / 0.4 / — | 0.6 / 4.8 | 0 | — / h264 | y 4.0 KB | — |
| `20261204-153600` | 0.00 / 0.80 / 0.67 | 0.0 / 5.0 / 8.4 | 86 / 98 / 96 | 5.2 / 1.3 / 0.4 / — | 0.5 / 4.5 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-154102` | 0.00 / 1.07 / 0.70 | 0.0 / 6.7 / 8.8 | 76 / 119 / 120 | 8.8 / 3.1 / 2.5 / — | 3.5 / 10.7 | 0 | — / h264 | y 8.1 KB | — |
| `20261204-154150` | 0.00 / 1.04 / 0.72 | 0.0 / 6.5 / 9.0 | 76 / 120 / 120 | 8.8 / 3.1 / 2.5 / — | 3.2 / 10.5 | 0 | — / h264 | y 8.2 KB | — |
| `20261204-154239` | 0.00 / 1.01 / 0.65 | 0.0 / 6.3 / 8.1 | 76 / 119 / 121 | 9.2 / 3.1 / 2.5 / — | 3.6 / 10.6 | 0 | — / h264 | y 8.3 KB | — |
| `20261205-140329` | 0.00 / 1.03 / 0.56 | 0.0 / 6.4 / 7.0 | 59 / 93 / 93 | 4.7 / 1.3 / 0.3 / — | 0.7 / 5.2 | 0 | — / h264 | y 4.1 KB | — |
| `20261205-140632` | 0.00 / 0.97 / 0.65 | 0.0 / 6.1 / 8.1 | 59 / 93 / 93 | 4.6 / 1.3 / 0.3 / — | 0.6 / 5.2 | 0 | — / h264 | y 4.1 KB | — |
| `20261205-150039` | 0.00 / 1.39 / 0.59 | 0.0 / 8.7 / 7.4 | 85 / 91 / 107 | 4.8 / 1.2 / 0.3 / — | 12.5 / 5.1 | 0 | — / h264 | y 3.9 KB | — |
| `20261205-150136` | 0.00 / 1.50 / 0.49 | 0.0 / 9.4 / 6.1 | 85 / 92 / 107 | 4.9 / 1.2 / 0.3 / — | 12.6 / 5.1 | 0 | — / h264 | y 3.9 KB | — |
| `20261205-125105` | 0.00 / 0.72 / 1.05 | 0.0 / 4.5 / 13.1 | 59 / 197 / 177 | 5.4 / 1.0 / 0.3 / — | 1.1 / 5.0 | 0 | — / h264_qsv | y 4.1 KB | — |
| `20261205-130229` | 0.00 / 1.08 / 0.61 | 0.0 / 6.8 / 7.6 | 59 / 202 / 94 | 5.1 / 1.4 / 0.3 / — | 10.0 / 5.8 | 0 | — / h264 | y 4.6 KB | — |
| `20261205-130326` | 0.00 / 1.25 / 0.49 | 0.0 / 7.8 / 6.1 | 59 / 204 / 94 | 5.9 / 1.4 / 0.3 / — | 15.8 / 5.4 | 0 | — / h264 | y 4.3 KB | — |
| `20261205-130424` | 0.00 / 1.10 / 0.41 | 0.0 / 6.9 / 5.1 | 59 / 204 / 95 | 7.3 / 1.5 / 0.3 / — | 24.6 / 4.5 | 0 | — / h264 | y 3.8 KB | — |
| `20261205-130522` | 0.00 / 1.10 / 0.60 | 0.0 / 6.9 / 7.5 | 59 / 204 / 95 | 5.0 / 1.3 / 0.3 / — | 7.8 / 5.4 | 0 | — / h264 | y 4.1 KB | — |
| `20261205-130619` | 0.00 / 1.26 / 0.61 | 0.0 / 7.9 / 7.6 | 59 / 204 / 96 | 5.6 / 1.4 / 0.3 / — | 13.2 / 4.6 | 0 | — / h264 | y 3.9 KB | — |
| `20261205-130717` | 0.00 / 0.97 / 0.31 | 0.0 / 6.1 / 3.9 | 59 / 203 / 96 | 6.0 / 1.4 / 0.3 / — | 25.0 / 4.5 | 0 | — / h264 | y 3.8 KB | — |
| `20261204-150122` | 0.00 / 0.94 / 0.65 | 0.0 / 5.9 / 8.1 | 59 / 93 / 92 | 4.6 / 1.3 / 0.4 / — | 1.2 / 6.1 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-150219` | 0.00 / 1.00 / 0.63 | 0.0 / 6.2 / 7.9 | 59 / 93 / 94 | 4.9 / 1.3 / 0.3 / — | 1.7 / 4.8 | 0 | — / h264 | y 4.0 KB | — |
| `20261204-150317` | 0.00 / 1.06 / 0.54 | 0.0 / 6.6 / 6.8 | 59 / 93 / 94 | 4.6 / 1.4 / 0.3 / — | 3.8 / 6.4 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-150414` | 0.00 / 1.42 / 0.63 | 0.0 / 8.9 / 7.9 | 59 / 94 / 95 | 4.7 / 1.3 / 0.3 / — | 5.7 / 4.8 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-150511` | 0.00 / 1.55 / 0.55 | 0.0 / 9.7 / 6.9 | 59 / 94 / 95 | 4.7 / 1.4 / 0.3 / — | 14.2 / 6.0 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-150608` | 0.00 / 1.15 / 0.47 | 0.0 / 7.2 / 5.9 | 59 / 94 / 95 | 6.0 / 1.5 / 0.3 / — | 22.1 / 4.9 | 0 | — / h264 | y 3.8 KB | — |
| `20261204-150708` | 0.00 / 0.98 / 0.51 | 0.0 / 6.1 / 6.4 | 59 / 94 / 94 | 4.7 / 1.4 / 0.3 / — | 0.9 / 5.0 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-150805` | 0.00 / 1.03 / 0.54 | 0.0 / 6.4 / 6.8 | 59 / 95 / 94 | 4.5 / 1.3 / 0.3 / — | 1.6 / 4.9 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-150902` | 0.00 / 1.10 / 0.67 | 0.0 / 6.9 / 8.4 | 59 / 95 / 94 | 4.5 / 1.3 / 0.3 / — | 4.2 / 6.4 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-150959` | 0.00 / 1.17 / 0.63 | 0.0 / 7.3 / 7.9 | 59 / 95 / 94 | 4.6 / 1.2 / 0.3 / — | 5.9 / 4.8 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-151057` | 0.00 / 1.57 / 0.57 | 0.0 / 9.8 / 7.1 | 59 / 95 / 94 | 4.7 / 1.2 / 0.3 / — | 11.4 / 5.0 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-151154` | 0.00 / 1.07 / 0.51 | 0.0 / 6.7 / 6.4 | 59 / 95 / 94 | 5.6 / 1.4 / 0.4 / — | 22.3 / 4.7 | 0 | — / h264 | y 4.3 KB | — |
| `20261205-145542` | 0.00 / 1.37 / 0.54 | 0.0 / 8.6 / 6.8 | 85 / 95 / 86 | 4.8 / 1.2 / 0.3 / — | 12.6 / 5.1 | 0 | — / h264 | y 4.3 KB | — |
| `20261205-145806` | 0.00 / 1.46 / 0.52 | 0.0 / 9.1 / 6.5 | 85 / 96 / 94 | 4.9 / 1.2 / 0.3 / — | 14.8 / 5.7 | 0 | — / h264 | y 4.0 KB | — |

<!-- generated: end sheet all_edge -->

<!-- generated: sheet client_render -->
### 4.5 client render (D,E on Z)

_2 run(s) excluded: the plan declared a render load the tier did not apply (measured before the knob reached it; they are listed below, marked ⚠)._

**Per cell** — median of the repeats, validity recomputed; rows whose declared render load was not applied are excluded from the averages

| dataset | cell | placement | n | e2e p50 | min–max | spread | e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| campaign_v3 | WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | client_render | 5 | 8.0 ms | 6.2–11.6 | 67.5 % | 5.3 ms | 60.0 | 60.0 | 0.00 / 0.06 / 0.19 | ok |
| campaign_v3 | WS5 client_render at 1080p60 - does removing the codec rescue 1080p? | client_render | 5 | 13.3 ms | 9.8–14.8 | 37.6 % | 7.8 ms | 60.0 | 60.0 | 0.00 / 0.06 / 0.41 | ok |
| campaign_v3 | WS5 heavy + client_render (720p60) - does the bigger snapshot hurt? | client_render | 5 | 13.2 ms | 7.7–13.8 | 46.2 % | 10.1 ms | 60.0 | 60.0 | 0.00 / 0.11 / 0.25 | ok |
| campaign_v3_b | WS5 tails - client_render (medium, 720p60) + 300 ms spike for 5 s at t=25 | client_render | 3 | 11.9 ms | 10.5–11.9 | 11.8 % | 9.1 ms | 60.0 | 60.0 | 0.00 / 0.06 / 0.18 | ok |
| client_load | WS5 render load - client_render, overdraw x32 (medium, 720p60) | client_render | 2 | 13.8 ms | 13.1–14.4 | 9.5 % | 9.7 ms | 60.0 | 60.0 | 0.00 / 0.08 / 0.62 | ok |
| client_load | WS5 super stress - client renderer x12 (medium, 720p60, Y at x1) | client_render | 2 | 12.3 ms | 10.5–14.2 | 30.0 % | 7.0 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.33 | ok |
| client_load | WS5 super stress - client renderer x16 (medium, 720p60, Y at x1) | client_render | 2 | 15.4 ms | 15.1–15.8 | 4.5 % | 10.0 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.39 | ok |
| client_load | WS5 super stress - client renderer x32 (medium, 720p60, Y at x1) | client_render | 2 | 16.6 ms | 16.5–16.8 | 1.8 % | 12.8 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.65 | ok |
| client_load | WS5 super stress - client renderer x4 (medium, 720p60, Y at x1) | client_render | 2 | 8.7 ms | 7.2–10.2 | 34.5 % | 5.3 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.23 | ok |
| client_load | WS5 super stress - client renderer x48 (medium, 720p60, Y at x1) | client_render | 2 | 32.3 ms | 32.1–32.5 | 1.2 % | 16.0 ms | 60.0 | 60.0 | 0.00 / 0.06 / 0.91 | ok |
| client_load | WS5 super stress - client renderer x64 (medium, 720p60, Y at x1) | client_render | 2 | 1952.2 ms | 1948.1–1956.4 | 0.4 % | 909.0 ms | 60.0 | 52.5 | 0.00 / 0.04 / 1.00 | ✗ z_fps (2/2) |
| client_load | WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) | client_render | 2 | 11.9 ms | 9.9–14.0 | 34.3 % | 5.0 ms | 60.0 | 60.0 | 0.00 / 0.08 / 0.24 | ok |
| hardware_codec | WS5 render load - client_render, overdraw x16 (medium, 720p60) | client_render | 2 | 14.2 ms | 13.4–15.0 | 11.3 % | 9.2 ms | 60.0 | 60.0 | 0.00 / 0.08 / 0.37 | ok |
| hardware_codec | WS5 render load - client_render, overdraw x32 (medium, 720p60) | client_render | 2 | 15.4 ms | 15.2–15.6 | 2.6 % | 12.7 ms | 60.0 | 60.0 | 0.00 / 0.08 / 0.62 | ok |
| hardware_codec | WS5 render load - client_render, overdraw x64 (medium, 720p60) | client_render | 2 | 2205.3 ms | 1288.3–3122.4 | 83.2 % | 1430.4 ms | 60.0 | 52.2 | 0.00 / 0.05 / 1.00 | ✗ z_fps (1/2) |
| render_load | WS5 render load - client_render, overdraw x16 (medium, 720p60) | client_render | 2 | 12.0 ms | 11.4–12.6 | 10.0 % | 9.3 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.40 | ok |
| render_load | WS5 render load - client_render, overdraw x2 (medium, 720p60) | client_render | 2 | 10.6 ms | 9.2–12.1 | 27.2 % | 7.0 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.18 | ok |
| render_load | WS5 render load - client_render, overdraw x32 (medium, 720p60) | client_render | 2 | 15.5 ms | 14.6–16.4 | 11.6 % | 8.4 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.68 | ok |
| render_load | WS5 render load - client_render, overdraw x4 (medium, 720p60) | client_render | 2 | 9.3 ms | 5.8–12.8 | 76.0 % | 5.3 ms | 60.0 | 60.0 | 0.01 / 0.07 / 0.22 | ok |
| render_load | WS5 render load - client_render, overdraw x64 (medium, 720p60) | client_render | 2 | 2888.9 ms | 2709.8–3068.0 | 12.4 % | 1614.4 ms | 60.0 | 49.4 | 0.00 / 0.05 / 1.00 | ✗ z_fps (2/2) |
| render_load | WS5 render load - client_render, overdraw x8 (medium, 720p60) | client_render | 2 | 8.9 ms | 8.2–9.7 | 16.8 % | 6.4 ms | 60.0 | 60.0 | 0.00 / 0.07 / 0.25 | ok |
| stress_matrix | WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) | client_render | 1 | 7.0 ms | 7.0–7.0 | 0.0 % | 4.5 ms | 60.0 | 60.0 | 0.00 / 0.06 / 0.26 | ok |

**Runs — timing and network**

| date | time | report | dataset | cell | warmup+dur | res@Hz | overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | e2e − n·rtt | ticks/s | Z fps | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-03 | 17:40:55 | `20261203-174055` | campaign_v3 | WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 8.0 | 9.1 | 14.8 | 135.7 | 2.6 | 5.4 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:42:04 | `20261203-174204` | campaign_v3 | WS5 client_render at 1080p60 - does removing the codec rescue 1080p? | 5+60s | 1920x1080@60Hz | x1 / x1 | none | 12.6 | 16.2 | 22.9 | 35.9 | 6.4 | 6.2 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:43:12 | `20261203-174312` | campaign_v3 | WS5 heavy + client_render (720p60) - does the bigger snapshot hurt? | 5+60s | 1280x720@60Hz | x1 / x1 | none | 13.8 | 15.4 | 17.5 | 36.0 | 5.8 | 8.0 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:47:47 | `20261203-174747` | campaign_v3 | WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 9.8 | 11.4 | 15.0 | 135.8 | 3.8 | 6.0 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:48:55 | `20261203-174855` | campaign_v3 | WS5 client_render at 1080p60 - does removing the codec rescue 1080p? | 5+60s | 1920x1080@60Hz | x1 / x1 | none | 14.7 | 16.4 | 21.3 | 35.0 | 8.4 | 6.3 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:50:04 | `20261203-175004` | campaign_v3 | WS5 heavy + client_render (720p60) - does the bigger snapshot hurt? | 5+60s | 1280x720@60Hz | x1 / x1 | none | 7.9 | 9.3 | 27.3 | 37.8 | 2.7 | 5.2 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:54:39 | `20261203-175439` | campaign_v3 | WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 7.0 | 8.4 | 16.7 | 139.9 | 2.7 | 4.3 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:55:47 | `20261203-175547` | campaign_v3 | WS5 client_render at 1080p60 - does removing the codec rescue 1080p? | 5+60s | 1920x1080@60Hz | x1 / x1 | none | 9.8 | 11.3 | 18.0 | 35.0 | 2.7 | 7.1 | 60.0 | 60.0 | ok |
| 2026-12-03 | 17:56:56 | `20261203-175656` | campaign_v3 | WS5 heavy + client_render (720p60) - does the bigger snapshot hurt? | 5+60s | 1280x720@60Hz | x1 / x1 | none | 7.7 | 14.5 | 63.5 | 35.3 | 3.1 | 4.6 | 60.0 | 60.0 | ok |
| 2026-12-03 | 18:01:30 | `20261203-180130` | campaign_v3 | WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 11.6 | 13.6 | 246.2 | 135.3 | 2.7 | 8.9 | 60.0 | 60.0 | ok |
| 2026-12-03 | 18:02:39 | `20261203-180239` | campaign_v3 | WS5 client_render at 1080p60 - does removing the codec rescue 1080p? | 5+60s | 1920x1080@60Hz | x1 / x1 | none | 14.8 | 16.1 | 18.5 | 36.4 | 2.6 | 12.2 | 60.0 | 60.0 | ok |
| 2026-12-03 | 18:03:48 | `20261203-180348` | campaign_v3 | WS5 heavy + client_render (720p60) - does the bigger snapshot hurt? | 5+60s | 1280x720@60Hz | x1 / x1 | none | 13.5 | 15.7 | 18.1 | 34.5 | 6.1 | 7.4 | 60.0 | 60.0 | ok |
| 2026-12-03 | 18:08:22 | `20261203-180822` | campaign_v3 | WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | 5+60s | 1280x720@60Hz | x1 / x1 | 100 ms @ 0s | 6.2 | 7.4 | 14.4 | 135.6 | 2.6 | 3.6 | 60.0 | 60.0 | ok |
| 2026-12-03 | 18:09:31 | `20261203-180931` | campaign_v3 | WS5 client_render at 1080p60 - does removing the codec rescue 1080p? | 5+60s | 1920x1080@60Hz | x1 / x1 | none | 13.3 | 15.2 | 24.9 | 33.2 | 5.5 | 7.8 | 60.0 | 60.0 | ok |
| 2026-12-03 | 18:10:39 | `20261203-181039` | campaign_v3 | WS5 heavy + client_render (720p60) - does the bigger snapshot hurt? | 5+60s | 1280x720@60Hz | x1 / x1 | none | 13.2 | 14.5 | 23.0 | 38.1 | 2.6 | 10.6 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:25:42 | `20261204-152542` | campaign_v3_b | WS5 tails - client_render (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 10.5 | 11.9 | 38.4 | 35.0 | 2.8 | 7.7 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:31:25 | `20261204-153125` | campaign_v3_b | WS5 tails - client_render (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 11.9 | 13.3 | 20.4 | 34.6 | 4.3 | 7.6 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:37:08 | `20261204-153708` | campaign_v3_b | WS5 tails - client_render (medium, 720p60) + 300 ms spike for 5 s at t=25 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 11.9 | 13.6 | 54.1 | 33.4 | 2.8 | 9.1 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:01:34 | `20261205-140134` | client_load | WS5 super stress - client renderer x4 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x4 | 100 ms @ 0s | 7.2 | 11.9 | 28.4 | 134.6 | 3.8 | 3.4 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:02:03 | `20261205-140203` | client_load | WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x8 | 100 ms @ 0s | 14.0 | 23.4 | 39.4 | 133.8 | 11.1 | 2.9 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:02:32 | `20261205-140232` | client_load | WS5 super stress - client renderer x12 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x12 | 100 ms @ 0s | 14.2 | 15.5 | 27.7 | 134.9 | 7.5 | 6.7 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:03:00 | `20261205-140300` | client_load | WS5 super stress - client renderer x16 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x16 | 100 ms @ 0s | 15.8 | 17.1 | 22.3 | 134.0 | 2.4 | 13.4 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:04:38 | `20261205-140438` | client_load | WS5 super stress - client renderer x4 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x4 | 100 ms @ 0s | 10.2 | 12.2 | 37.1 | 134.5 | 2.9 | 7.3 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:05:06 | `20261205-140506` | client_load | WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x8 | 100 ms @ 0s | 9.9 | 11.5 | 44.7 | 134.7 | 2.9 | 7.0 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:05:35 | `20261205-140535` | client_load | WS5 super stress - client renderer x12 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x12 | 100 ms @ 0s | 10.5 | 12.9 | 46.4 | 134.4 | 3.2 | 7.3 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:06:04 | `20261205-140604` | client_load | WS5 super stress - client renderer x16 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x16 | 100 ms @ 0s | 15.1 | 18.1 | 47.3 | 134.3 | 8.4 | 6.7 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:08:03 | `20261205-140803` | client_load | WS5 super stress - client renderer x32 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x32 | 100 ms @ 0s | 16.8 | 30.0 | 36.9 | 135.1 | 3.9 | 12.9 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:08:31 | `20261205-140831` | client_load | WS5 super stress - client renderer x48 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x48 | 100 ms @ 0s | 32.1 | 34.4 | 103.8 | 134.3 | 15.8 | 16.3 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:09:00 | `20261205-140900` | client_load | WS5 super stress - client renderer x64 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x64 | 100 ms @ 0s | 1948.1 | 2978.4 | 3203.4 | 134.6 | 1011.9 | 936.2 | 60.0 | 52.2 | ✗ z_fps 52.2 < 54.0 (chain 60.0 tick/s) |
| 2026-12-05 | 14:09:28 | `20261205-140928` | client_load | WS5 super stress - client renderer x32 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x32 | 100 ms @ 0s | 16.5 | 18.2 | 30.9 | 137.7 | 3.8 | 12.7 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:09:57 | `20261205-140957` | client_load | WS5 super stress - client renderer x48 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x48 | 100 ms @ 0s | 32.5 | 45.1 | 72.9 | 137.4 | 16.8 | 15.7 | 60.0 | 60.0 | ok |
| 2026-12-05 | 14:10:26 | `20261205-141026` | client_load | WS5 super stress - client renderer x64 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x64 | 100 ms @ 0s | 1956.4 | 2948.6 | 3180.5 | 134.1 | 1074.5 | 881.9 | 60.0 | 52.7 | ✗ z_fps 52.7 < 54.0 (chain 60.0 tick/s) |
| 2026-12-05 | 15:00:10 | `20261205-150010` | client_load | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 14.4 | 16.1 | 21.1 | 134.3 | 2.8 | 11.6 | 60.0 | 60.0 | ok |
| 2026-12-05 | 15:01:08 | `20261205-150108` | client_load | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 13.1 | 17.0 | 22.9 | 134.1 | 5.3 | 7.8 | 60.0 | 60.0 | ok |
| 2026-12-05 | 13:02:00 | `20261205-130200` | hardware_codec | WS5 render load - client_render, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 13.4 | 15.2 | 25.8 | 135.0 | 2.4 | 11.0 | 60.0 | 60.0 | ok |
| 2026-12-05 | 13:02:58 | `20261205-130258` | hardware_codec | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 15.6 | 17.7 | 24.4 | 144.1 | 2.6 | 13.0 | 60.0 | 60.0 | ok |
| 2026-12-05 | 13:03:55 | `20261205-130355` | hardware_codec | WS5 render load - client_render, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 1288.3 | 1822.4 | 1944.6 | 135.5 | 713.7 | 574.6 | 60.0 | 55.5 | ok |
| 2026-12-05 | 13:04:53 | `20261205-130453` | hardware_codec | WS5 render load - client_render, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 15.0 | 16.0 | 19.1 | 133.9 | 7.6 | 7.4 | 60.0 | 60.0 | ok |
| 2026-12-05 | 13:05:51 | `20261205-130551` | hardware_codec | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 15.2 | 18.9 | 64.3 | 133.9 | 2.7 | 12.5 | 60.0 | 60.0 | ok |
| 2026-12-05 | 13:06:48 | `20261205-130648` | hardware_codec | WS5 render load - client_render, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 3122.4 | 4662.7 | 4981.8 | 134.3 | 836.1 | 2286.3 | 60.0 | 48.9 | ✗ z_fps 48.9 < 54.0 (chain 60.0 tick/s) |
| 2026-12-04 | 15:00:54 | `20261204-150054` | render_load | WS5 render load - client_render, overdraw x2 (medium, 720p60) | 5+20s | 1280x720@60Hz | x2 / x2 | 100 ms @ 0s | 9.2 | 10.6 | 12.0 | 134.9 | 2.5 | 6.7 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:01:51 | `20261204-150151` | render_load | WS5 render load - client_render, overdraw x4 (medium, 720p60) | 5+20s | 1280x720@60Hz | x4 / x4 | 100 ms @ 0s | 12.8 | 14.4 | 18.9 | 135.6 | 4.7 | 8.1 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:02:48 | `20261204-150248` | render_load | WS5 render load - client_render, overdraw x8 (medium, 720p60) | 5+20s | 1280x720@60Hz | x8 / x8 | 100 ms @ 0s | 8.2 | 9.4 | 12.7 | 136.5 | 2.4 | 5.8 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:03:45 | `20261204-150345` | render_load | WS5 render load - client_render, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 12.6 | 13.6 | 14.8 | 134.6 | 2.5 | 10.1 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:04:42 | `20261204-150442` | render_load | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 16.4 | 19.1 | 28.6 | 140.8 | 10.9 | 5.5 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:05:40 | `20261204-150540` | render_load | WS5 render load - client_render, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 2709.8 | 4201.5 | 4579.0 | 136.5 | 1022.3 | 1687.5 | 60.0 | 49.3 | ✗ z_fps 49.3 < 54.0 (chain 60.0 tick/s) |
| 2026-12-04 | 15:06:39 | `20261204-150639` | render_load | WS5 render load - client_render, overdraw x2 (medium, 720p60) | 5+20s | 1280x720@60Hz | x2 / x2 | 100 ms @ 0s | 12.1 | 14.0 | 27.1 | 134.4 | 4.7 | 7.4 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:07:36 | `20261204-150736` | render_load | WS5 render load - client_render, overdraw x4 (medium, 720p60) | 5+20s | 1280x720@60Hz | x4 / x4 | 100 ms @ 0s | 5.8 | 14.0 | 17.0 | 135.1 | 3.3 | 2.5 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:08:34 | `20261204-150834` | render_load | WS5 render load - client_render, overdraw x8 (medium, 720p60) | 5+20s | 1280x720@60Hz | x8 / x8 | 100 ms @ 0s | 9.7 | 10.7 | 13.0 | 143.0 | 2.7 | 7.0 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:09:31 | `20261204-150931` | render_load | WS5 render load - client_render, overdraw x16 (medium, 720p60) | 5+20s | 1280x720@60Hz | x16 / x16 | 100 ms @ 0s | 11.4 | 13.0 | 27.7 | 140.8 | 2.9 | 8.6 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:10:28 | `20261204-151028` | render_load | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x32 | 100 ms @ 0s | 14.6 | 88.6 | 113.7 | 138.7 | 3.3 | 11.3 | 60.0 | 60.0 | ok |
| 2026-12-04 | 15:11:25 | `20261204-151125` | render_load | WS5 render load - client_render, overdraw x64 (medium, 720p60) | 5+20s | 1280x720@60Hz | x64 / x64 | 100 ms @ 0s | 3068.0 | 4442.8 | 4743.3 | 134.8 | 1526.8 | 1541.2 | 60.0 | 49.5 | ✗ z_fps 49.5 < 54.0 (chain 60.0 tick/s) |
| 2026-12-05 | 14:56:11 | `20261205-145611` | stress_matrix | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | 100 ms @ 0s | 10.8 | 11.9 | 31.9 | 134.2 | 2.7 | 8.1 | 60.0 | 60.0 | ⚠ load not applied |
| 2026-12-05 | 14:58:34 | `20261205-145834` | stress_matrix | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 5+20s | 1280x720@60Hz | x32 / x1 | 100 ms @ 0s | 11.2 | 12.4 | 15.3 | 135.4 | 4.9 | 6.3 | 60.0 | 60.0 | ⚠ load not applied |
| 2026-12-05 | 15:19:28 | `20261205-151928` | stress_matrix | WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) | 5+20s | 1280x720@60Hz | x1 / x8 | 100 ms @ 0s | 7.0 | 8.8 | 21.9 | 134.1 | 2.5 | 4.5 | 60.0 | 60.0 | ok |

**Runs — resources and stages**

| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | Z decode/copy/present/render ms | Y render/encode ms | X fps | codec Y enc / Z dec | wire | stalls |
|---|---|---|---|---|---|---|---|---|---|
| `20261203-174055` | 0.00 / 0.07 / 0.19 | 0.0 / 0.4 / 2.4 | 86 / 84 / 107 | — / — / 1.0 / — | — / — | 0 | — / h264 | 8958 B/msg | 0 |
| `20261203-174204` | 0.00 / 0.07 / 0.41 | 0.0 / 0.4 / 5.1 | 86 / 86 / 119 | — / — / 2.3 / — | — / — | 0 | — / h264 | 8959 B/msg | 0 |
| `20261203-174312` | 0.00 / 0.11 / 0.28 | 0.0 / 0.7 / 3.5 | 86 / 85 / 107 | — / — / 1.0 / — | — / — | 0 | — / h264 | 21814 B/msg | 0 |
| `20261203-174747` | 0.00 / 0.07 / 0.19 | 0.0 / 0.4 / 2.4 | 86 / 86 / 111 | — / — / 1.2 / — | — / — | 0 | — / h264 | 8958 B/msg | 0 |
| `20261203-174855` | 0.00 / 0.06 / 0.41 | 0.0 / 0.4 / 5.1 | 86 / 88 / 123 | — / — / 2.2 / — | — / — | 0 | — / h264 | 8958 B/msg | 0 |
| `20261203-175004` | 0.00 / 0.10 / 0.25 | 0.0 / 0.6 / 3.1 | 86 / 87 / 111 | — / — / 0.9 / — | — / — | 0 | — / h264 | 21815 B/msg | 0 |
| `20261203-175439` | 0.00 / 0.06 / 0.17 | 0.0 / 0.4 / 2.1 | 88 / 87 / 108 | — / — / 1.1 / — | — / — | 0 | — / h264 | 8958 B/msg | 0 |
| `20261203-175547` | 0.00 / 0.06 / 0.42 | 0.0 / 0.4 / 5.2 | 88 / 88 / 120 | — / — / 2.2 / — | — / — | 0 | — / h264 | 8959 B/msg | 0 |
| `20261203-175656` | 0.00 / 0.10 / 0.25 | 0.0 / 0.6 / 3.1 | 88 / 86 / 108 | — / — / 0.9 / — | — / — | 0 | — / h264 | 21814 B/msg | 0 |
| `20261203-180130` | 0.00 / 0.06 / 0.17 | 0.0 / 0.4 / 2.1 | 87 / 87 / 108 | — / — / 1.1 / — | — / — | 0 | — / h264 | 8959 B/msg | 0 |
| `20261203-180239` | 0.00 / 0.06 / 0.41 | 0.0 / 0.4 / 5.1 | 87 / 88 / 120 | — / — / 2.2 / — | — / — | 0 | — / h264 | 8959 B/msg | 0 |
| `20261203-180348` | 0.00 / 0.11 / 0.24 | 0.0 / 0.7 / 3.0 | 87 / 87 / 108 | — / — / 1.0 / — | — / — | 0 | — / h264 | 21814 B/msg | 0 |
| `20261203-180822` | 0.00 / 0.05 / 0.19 | 0.0 / 0.3 / 2.4 | 87 / 87 / 108 | — / — / 1.0 / — | — / — | 0 | — / h264 | 8958 B/msg | 0 |
| `20261203-180931` | 0.00 / 0.06 / 0.40 | 0.0 / 0.4 / 5.0 | 87 / 88 / 120 | — / — / 2.3 / — | — / — | 0 | — / h264 | 8959 B/msg | 0 |
| `20261203-181039` | 0.00 / 0.11 / 0.25 | 0.0 / 0.7 / 3.1 | 87 / 86 / 108 | — / — / 0.9 / — | — / — | 0 | — / h264 | 21814 B/msg | 0 |
| `20261204-152542` | 0.00 / 0.07 / 0.18 | 0.0 / 0.4 / 2.2 | 85 / 87 / 95 | — / — / 0.2 / — | — / — | 0 | — / h264 | 8957 B/msg | 0 |
| `20261204-153125` | 0.00 / 0.06 / 0.16 | 0.0 / 0.4 / 2.0 | 85 / 87 / 96 | — / — / 0.2 / — | — / — | 0 | — / h264 | 8958 B/msg | 0 |
| `20261204-153708` | 0.00 / 0.05 / 0.20 | 0.0 / 0.3 / 2.5 | 86 / 88 / 93 | — / — / 0.2 / — | — / — | 0 | — / h264 | 8958 B/msg | 0 |
| `20261205-140134` | 0.00 / 0.06 / 0.23 | 0.0 / 0.4 / 2.9 | 59 / 66 / 76 | — / — / 0.1 / — | — / — | 0 | — / — | 8954 B/msg | 0 |
| `20261205-140203` | 0.00 / 0.07 / 0.25 | 0.0 / 0.4 / 3.1 | 59 / 68 / 76 | — / — / 0.1 / — | — / — | 0 | — / — | 8954 B/msg | 0 |
| `20261205-140232` | 0.00 / 0.06 / 0.32 | 0.0 / 0.4 / 4.0 | 59 / 69 / 76 | — / — / 0.1 / — | — / — | 0 | — / — | 8954 B/msg | 0 |
| `20261205-140300` | 0.00 / 0.07 / 0.38 | 0.0 / 0.4 / 4.8 | 59 / 69 / 76 | — / — / 0.1 / — | — / — | 0 | — / — | 8953 B/msg | 0 |
| `20261205-140438` | 0.00 / 0.08 / 0.23 | 0.0 / 0.5 / 2.9 | 59 / 84 / 94 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8953 B/msg | 0 |
| `20261205-140506` | 0.00 / 0.08 / 0.24 | 0.0 / 0.5 / 3.0 | 59 / 83 / 94 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-140535` | 0.00 / 0.07 / 0.34 | 0.0 / 0.4 / 4.2 | 59 / 83 / 94 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8953 B/msg | 0 |
| `20261205-140604` | 0.00 / 0.07 / 0.39 | 0.0 / 0.4 / 4.9 | 59 / 84 / 92 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-140803` | 0.00 / 0.06 / 0.64 | 0.0 / 0.4 / 8.0 | 59 / 85 / 91 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-140831` | 0.00 / 0.05 / 0.90 | 0.0 / 0.3 / 11.2 | 59 / 83 / 91 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8955 B/msg | 0 |
| `20261205-140900` | 0.00 / 0.05 / 1.00 | 0.0 / 0.3 / 12.5 | 59 / 84 / 91 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8947 B/msg | 0 |
| `20261205-140928` | 0.00 / 0.07 / 0.66 | 0.0 / 0.4 / 8.2 | 59 / 84 / 91 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-140957` | 0.00 / 0.06 / 0.91 | 0.0 / 0.4 / 11.4 | 59 / 84 / 91 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8952 B/msg | 0 |
| `20261205-141026` | 0.00 / 0.04 / 1.00 | 0.0 / 0.2 / 12.5 | 59 / 84 / 91 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-150010` | 0.00 / 0.07 / 0.62 | 0.0 / 0.4 / — | 85 / 66 / 96 | — / — / 0.1 / — | — / — | 0 | — / — | 8954 B/msg | 0 |
| `20261205-150108` | 0.00 / 0.08 / 0.62 | 0.0 / 0.5 / 7.8 | 85 / 82 / 105 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8956 B/msg | 0 |
| `20261205-130200` | 0.00 / 0.08 / 0.37 | 0.0 / 0.5 / 4.6 | 59 / 198 / 77 | — / — / 0.1 / — | — / — | 0 | — / h264_qsv | 8951 B/msg | 0 |
| `20261205-130258` | 0.00 / 0.09 / 0.62 | 0.0 / 0.6 / 7.8 | 59 / 201 / 94 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-130355` | 0.00 / 0.06 / 1.00 | 0.0 / 0.4 / 12.5 | 59 / 202 / 95 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8947 B/msg | 0 |
| `20261205-130453` | 0.00 / 0.07 / 0.37 | 0.0 / 0.4 / 4.6 | 59 / 202 / 97 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-130551` | 0.00 / 0.07 / 0.63 | 0.0 / 0.4 / 7.9 | 59 / 202 / 95 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-130648` | 0.00 / 0.04 / 1.00 | 0.0 / 0.2 / 12.5 | 59 / 203 / 98 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8949 B/msg | 0 |
| `20261204-150054` | 0.00 / 0.07 / 0.18 | 0.0 / 0.4 / 2.2 | 59 / 83 / 77 | — / — / 0.2 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-150151` | 0.00 / 0.08 / 0.23 | 0.0 / 0.5 / 2.9 | 59 / 84 / 92 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-150248` | 0.00 / 0.07 / 0.26 | 0.0 / 0.4 / 3.2 | 59 / 83 / 92 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-150345` | 0.00 / 0.06 / 0.38 | 0.0 / 0.4 / 4.8 | 59 / 84 / 92 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8953 B/msg | 0 |
| `20261204-150442` | 0.00 / 0.07 / 0.66 | 0.0 / 0.4 / 8.2 | 59 / 84 / 95 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-150540` | 0.00 / 0.06 / 1.00 | 0.0 / 0.4 / 12.5 | 59 / 85 / 93 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8952 B/msg | 0 |
| `20261204-150639` | 0.00 / 0.07 / 0.18 | 0.0 / 0.4 / 2.2 | 59 / 86 / 95 | — / — / 0.2 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-150736` | 0.01 / 0.06 / 0.21 | 0.1 / 0.4 / 2.6 | 59 / 85 / 92 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-150834` | 0.00 / 0.07 / 0.24 | 0.0 / 0.4 / 3.0 | 59 / 85 / 92 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-150931` | 0.00 / 0.07 / 0.41 | 0.0 / 0.4 / 5.1 | 59 / 86 / 92 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261204-151028` | 0.00 / 0.06 / 0.70 | 0.0 / 0.4 / 8.8 | 59 / 85 / 94 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8955 B/msg | 0 |
| `20261204-151125` | 0.00 / 0.04 / 1.00 | 0.0 / 0.2 / 12.5 | 59 / 86 / 94 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8951 B/msg | 0 |
| `20261205-145611` | 0.00 / 0.06 / 0.18 | 0.0 / 0.4 / 2.2 | 85 / 84 / 92 | — / — / 0.2 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-145834` | 0.00 / 0.07 / 0.18 | 0.0 / 0.4 / 2.2 | 85 / 86 / 95 | — / — / 0.2 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |
| `20261205-151928` | 0.00 / 0.06 / 0.26 | 0.0 / 0.4 / 3.2 | 60 / 82 / 77 | — / — / 0.1 / — | — / — | 0 | — / h264 | 8954 B/msg | 0 |

<!-- generated: end sheet client_render -->

<!-- generated: sheet legacy -->
### 4.6 Legacy whole-pipeline fallback

**Per cell** — median of the repeats, validity recomputed; rows whose declared render load was not applied are excluded from the averages

| dataset | cell | placement | n | e2e p50 | min–max | spread | e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| campaign_v3_b | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 (`20261204-152651`) | legacy | 1 | 20.6 ms | 20.6–20.6 | 0.0 % | — ms | — | 60.0 | 0.01 / 0.95 / 0.65 | ok |
| campaign_v3_b | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 (`20261204-153234`) | legacy | 1 | 16.4 ms | 16.4–16.4 | 0.0 % | — ms | — | 60.0 | 0.01 / 0.99 / 0.58 | ok |
| campaign_v3_b | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 (`20261204-153817`) | legacy | 1 | 21.5 ms | 21.5–21.5 | 0.0 % | — ms | — | 60.0 | 0.03 / 0.84 / 0.59 | ok |
| legacy_fallback | WS4.3 legacy whole-pipeline fallback (delay 0 -> 200 ms -> 0) (`20261201-150445`) | legacy | 1 | 19.7 ms | 19.7–19.7 | 0.0 % | — ms | — | 60.0 | — / — / — | ok |
| legacy_fallback | WS4.3 legacy whole-pipeline fallback (delay 0 -> 200 ms -> 0) (`20261201-150620`) | legacy | 1 | 65.0 ms | 65.0–65.0 | 0.0 % | -6.8 ms | — | 60.0 | — / — / — | ok |

**Runs — timing and network**

| date | time | report | dataset | cell | warmup+dur | res@Hz | overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | e2e − n·rtt | ticks/s | Z fps | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-04 | 15:26:51 | `20261204-152651` | campaign_v3_b | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 20.6 | 23.6 | 28.0 | 80.7 | 13.0 | — | — | 60.0 | ok |
| 2026-12-04 | 15:32:34 | `20261204-153234` | campaign_v3_b | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 16.4 | 19.4 | 49.3 | 81.0 | 3.0 | — | — | 60.0 | ok |
| 2026-12-04 | 15:38:17 | `20261204-153817` | campaign_v3_b | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 | 5+60s | 1280x720@60Hz | x1 / x1 | 300 ms @ 25s for 5s | 21.5 | 24.1 | 33.4 | 79.1 | 6.0 | — | — | 60.0 | ok |
| 2026-12-01 | 15:04:45 | `20261201-150445` | legacy_fallback | WS4.3 legacy whole-pipeline fallback (delay 0 -> 200 ms -> 0) | 5+40s | 1280x720@60Hz | x1 / x1 | 200 ms @ 10s for 15s | 19.7 | 24.7 | 45.4 | 83.1 | 12.5 | — | — | 60.0 | ok |
| 2026-12-01 | 15:06:20 | `20261201-150620` | legacy_fallback | WS4.3 legacy whole-pipeline fallback (delay 0 -> 200 ms -> 0) | 5+40s | 1280x720@60Hz | x1 / x1 | 200 ms @ 10s for 15s | 65.0 | 103.3 | 299.2 | 71.8 | 8.6 | -6.8 | — | 60.0 | ok |

**Runs — resources and stages**

| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | Z decode/copy/present/render ms | Y render/encode ms | X fps | codec Y enc / Z dec | wire | stalls |
|---|---|---|---|---|---|---|---|---|---|
| `20261204-152651` | 0.01 / 0.95 / 0.65 | 0.1 / 5.9 / 8.1 | 84 / 96 / 95 | 4.7 / 1.3 / 0.3 / — | 0.6 / 5.1 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-153234` | 0.01 / 0.99 / 0.58 | 0.1 / 6.2 / 7.2 | 85 / 97 / 95 | 4.7 / 1.1 / 0.3 / — | 0.5 / 4.5 | 0 | — / h264 | y 4.1 KB | — |
| `20261204-153817` | 0.03 / 0.84 / 0.59 | 0.2 / 5.2 / 7.4 | 85 / 98 / 96 | 4.7 / 1.2 / 0.4 / — | 0.6 / 4.8 | 0 | — / h264 | y 4.1 KB | — |
| `20261201-150445` | — / — / — | — / — / — | — / — / — | 5.0 / — / — / — | 0.6 / 5.1 | 0 | — / — | 8958 B/msg | 0 |
| `20261201-150620` | — / — / — | — / — / — | — / — / — | 5.5 / — / — / — | 0.7 / 6.5 | 57 | — / — | — | — |

<!-- generated: end sheet legacy -->

<!-- generated: sheet local -->
### 4.7 Local play — the floor (no network)

**Per cell** — median of the repeats, validity recomputed; rows whose declared render load was not applied are excluded from the averages

| dataset | cell | placement | n | e2e p50 | min–max | spread | e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| local_floor | local floor (medium, 1280x720, strafe) | local | 3 | 0.9 ms | 0.8–0.9 | 10.9 % | — ms | 58.9 | 58.9 | — / — / — | ok |

**Runs — timing and network**

| date | time | report | dataset | cell | warmup+dur | res@Hz | overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | e2e − n·rtt | ticks/s | Z fps | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-01 | 11:27:00 | `20261201-112700` | local_floor | local floor (medium, 1280x720, strafe) | 2+10s | 1280x720@60Hz | x1 / x1 | none | 0.9 | 1.1 | 1.3 | 0.0 | 0.0 | — | 59.0 | 59.0 | ok |
| 2026-12-01 | 11:27:21 | `20261201-112721` | local_floor | local floor (medium, 1280x720, strafe) | 2+10s | 1280x720@60Hz | x1 / x1 | none | 0.9 | 1.2 | 4.2 | 0.0 | 0.0 | — | 58.9 | 58.9 | ok |
| 2026-12-01 | 15:15:54 | `20261201-151554` | local_floor | local floor (medium, 1280x720, strafe) | 3+20s | 1280x720@60Hz | x1 / x1 | none | 0.8 | 1.0 | 1.2 | 0.0 | 0.0 | — | 58.7 | 58.7 | ok |

**Runs — resources and stages**

| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | Z decode/copy/present/render ms | Y render/encode ms | X fps | codec Y enc / Z dec | wire | stalls |
|---|---|---|---|---|---|---|---|---|---|
| `20261201-112700` | — / — / — | — / — / — | — / — / — | — / — / — / — | — / — | 0 | — / — | — | — |
| `20261201-112721` | — / — / — | — / — / — | — / — / — | — / — / — / — | — / — | 0 | — / — | — | — |
| `20261201-151554` | — / — / — | — / — / — | — / — / — | — / — / — / — | — / — | 0 | — / — | — | — |

<!-- generated: end sheet local -->

<!-- generated: end sheets -->



## 5. Findings

Each finding names the sheet it comes from and quotes only the numbers that carry
the argument; the tables in §4 hold the rest, with `n` and the range.

### 5.1 Placement is worth ~95 % of the latency, and the last step is the codec

Unloaded, on a matched 100 ms link (§4.1–4.5, `campaign_v3`):

| step | e2e p50 | vs All Cloud | what changed |
|---|---|---|---|
| All Cloud | 185.8 ms | — | everything on X, every frame crosses |
| Offload A/B | 159.4 ms | −26.4 ms (−14.2 %) | state and input move to Y; X still renders *and* encodes |
| All Edge | 16.8 ms | −169.0 ms (−91.0 %) | no WAN hop at all; Y renders and encodes |
| client render | 8.0 ms | −177.8 ms (−95.7 %) | no codec at all; Z draws from state |

The two big steps are both *removals*, and they remove different things. Moving
the pipeline off X removes a **network leg** (−169 ms, essentially one round trip
plus pipeline depth). Removing the codec removes the **encode and decode**
(−8.8 ms ≈ Y's encode 5 ms + Z's decode 4.8 ms − 1.5 ms of state restore) and is
the smaller half, which is why the ladder's second step is worth much less than
its first on a 100 ms link — and why it becomes the bigger half once the network
is short (§4.6) or the renderer is heavy (§4.5, §5.5).

Read `e2e − n·rtt` in the same table before believing the ordering is about
placement: All Cloud pays 16.5 ms of pipeline beyond two crossings, Offload A/B
10.0 ms beyond the same two, client render 5.3 ms beyond one. The ladder's
differences are mostly the network's, which is exactly what a placement study
should show.

### 5.2 The ladder moves the CPU; it does not remove it

`CPU core %` is one process in units of one core; `machine %` divides by that
tier's logical CPUs (X 12, Y 16, Z 8), which is the figure Task Manager shows
(§4.1–4.5, table B of each sheet).

| pattern | renders on | X | Y | Z | total cores | the tier that pays |
|---|---|---|---|---|---|---|
| All Cloud | X | **0.85** | 0.06 | **0.69** | 1.60 | the cloud box, plus every client decode |
| Offload A/B | X | **0.93** | 0.08 | 0.68 | 1.69 | the cloud box, and it costs *more* than All Cloud |
| All Edge | Y | 0.00 | **0.90** | 0.68 | 1.58 | the middle box |
| client render | Z | 0.00 | 0.06 | **0.19** | **0.25** | the client, and nobody else |

The interesting column is `total cores`: streaming costs ~1.6 cores *somewhere* no
matter which tier renders, because a codec is always in the path, and Offload A/B
is slightly the most expensive of the three streaming patterns — moving state and
input to Y does not remove work, it *adds* a hop's worth of it. Client render is
6× cheaper in total because there is no codec anywhere: its client pays 0.19
cores against 0.69 for decoding, i.e. **drawing the frame costs a third of what
decoding it costs**. That is the whole result in one line, and it is why the
pattern needs the game code on the client (a trade §7 records, not a free win).

1080p sharpens it. Streaming at 1080p**30** already costs Y **1.04 cores** on All
Edge (§4.4) and delivers 35.3 ms at 30.0 fps; 1080p**60** on the same pattern does
not hold (§5.6). Client render at 1080p**60** goes 0.19 → 0.41 cores and still
holds 60.0 fps (§4.5), because a state channel does not care about resolution —
the codec, not the resolution, is what this rig cannot afford at 60 Hz.


### 5.3 A transient is filtered by placement, not by a fallback

`campaign_v3_b` injects **300 ms for 5 s at t = 25 s** on the X↔Y leg and runs four
patterns through it (§4.1, §4.4, §4.5, §4.6). Same link, same spike, same session:

| pattern | crosses X↔Y? | e2e p50 | **p90** | **max** |
|---|---|---|---|---|
| All Cloud | yes, twice | 77.4 ms | **170.7** | **576.7** |
| legacy auto | yes, until it switches | 20.6 ms | 23.6 | 28.0 |
| All Edge | no | 21.3 ms | 24.0 | 31.8 |
| client render | no | 11.9 ms | 13.3 | 38.4 |

The spike is not *absorbed* by the two edge-side patterns — it never reaches them,
because they have nothing on the disturbed leg. Their p90 stays within 2 ms of
their own median while All Cloud's p90 is 2.2× its median and its worst sample is
**576.7 ms**. No mode switch happens and no recovery window exists to be measured.

The `legacy` row is the exception that proves the difference between *filtering*
and *reacting*, and it is not even repeatable: in the session above its shipped
thresholds were tighter than that link, so it had already moved the pipeline to Y
before the test started (`x_fps` 1.0 in §4.6, with Y at 0.95 cores), while in the
re-measurement on a different link it sat at `x_fps` 0.56 and never switched
(§5.9) — same plan, same code, different outcome, because the decision depends on
a measured RTT crossing a threshold. When the fallback *is* calibrated
(`legacy_fallback`, §4.6), a 200 ms injection costs ~2 s to react and ~4 s to
return, all-or-nothing. A pattern that is already on the far side of the
disturbance has nothing to decide.

### 5.4 Flow control costs a tick rate; a crossing costs latency

Offload C (`campaign_v3_b`, §4.3) is the placement gap between "state crosses"
and "everything crosses": A, B, C stay on X, D and E move to Y. The state has to
reach the renderer, and the chain can no longer be pipelined — each tick waits for
the far side to finish, so it runs at **1/RTT**.

| pattern | runs on X | crossings | e2e p50 | ticks/s | regime |
|---|---|---|---|---|---|
| All Cloud | A–E | 2 | 185.8 ms | 60.0 † | pipelined |
| Offload A/B | C, D, E | 2 | 159.4 ms | 60.0 † | pipelined |
| **Offload C** | **A, B, C** | **1** | **56.5 ms** | **17.1** | **flow-controlled** |
| All Edge | — | 0 | 16.8 ms | 60.0 † | pipelined |

† A preset does not record a tick rate — it is pipelined, so it starts a new tick
without waiting. 60.0 is the design rate, and the *delivered* rate is the Z fps
column of §4.1–4.5: 59.8, 59.9, 60.0, 60.0. Only the flow-controlled chain has a
measured tick rate to compare against, and it is what its round trip allows.

Two things follow, and they pull in opposite directions. Its latency sits *between*
All Cloud and All Edge — one crossing instead of two — but its tick rate is
**17.1/s ≈ 1/RTT**, because the chain will not start tick *n+1* until tick *n* has
come back. Quoting its 56.5 ms without that column would make it look like the
second-best placement in the matrix; it is fourth, at a third of the frame rate.
`e2e − n·rtt` is even *negative* here (−10.5 ms), because the app-level probe on
that shared socket carries queueing the flow-controlled chain never pays.

What the payload decides is how expensive flow control gets. The same
one-crossing chain carrying **pixels** instead of state (`A–D→X · E→Y`, the chain
table in `docs/reports/README.md`) runs at **1.9 tick/s with 44 gate expiries**,
against 17.1 for the state version: the round trip is the same, and one 720p JPEG
per tick cannot be produced fast enough to use it.


### 5.5 Render load: the server saturates first, so streaming cannot rescue a heavy renderer

`render_load` raises the renderer's cost with `render_overdraw` (the same pixels,
drawn N times) on both patterns at once (§4.4, §4.5). The limiting tier is not the
same, and it moves at a different load:

| overdraw | client render: Z ms/frame (render + present) | Z fps | All Edge: Y ms/frame (render + encode) | Z fps |
|---|---|---|---|---|
| ×1 (`campaign_v3`) | 1.9 | 60.0 | 5.3 | 60.0 |
| ×2 | 1.6 | 60.0 | 6.6 | 60.0 |
| ×4 | 2.1 | 60.0 | 6.5 | 60.0 |
| ×8 | 2.9 | 60.0 | 10.4 | 60.0 |
| ×16 | 5.8 | 60.0 | 10.6 | 60.0 |
| **×32** | **10.2** | **60.0** | **18.3** | **56.2 ✗** |
| **×64** | **19.9** | **49.4 ✗** | **27.0** | **34.7 ✗** |

`tools/tier_costs.py` prints both columns: the render tier's own stage costs, as
medians of the repeats. The client's column rises linearly (≈0.3 ms per pass over
a 1.1 ms intercept); the server's rises in steps, because render and encode
compete for the same core.

**All Edge loses 60 fps between ×16 and ×32; client render holds until ×64** — the
server breaks at about *half* the load, because Y must finish render **and** encode
inside 16.7 ms and the encode alone is 5–6 ms. So "streaming lets you run a game
that is too heavy for the client" is false on this testbed: to stream a scene the
server has to render it too, so a client-rendered pipeline always has roughly one
encoder's worth of headroom more than a streaming one. What survives is narrower
and correct — **streaming moves the render off the client, at the price of paying
it again (plus encoding) on the server.**

At ×64 both fail, and they fail in **different shapes**, which matters more than
the fpss:

| at ×64 | Z fps | e2e p50 | what happens |
|---|---|---|---|
| All Edge | 34.7 | **100.5 ms** | fewer frames exist; the video queue caps at 30 frames and drops, so **latency stays bounded** and the price is paid in frames |
| client render | 49.4 | **2,888.9 ms** | every tick still ships a snapshot and Z renders them in order: the frame rate holds while the picture falls **2.9 s behind** |

That is a design gap in this `client_render` implementation, not in the idea — the
state path has no backpressure, where the video path has a queue cap — and it is
the caveat that belongs next to the latency win: *a state-based client that cannot
keep up loses synchrony, not frames.* The fix is the rule the video path already
follows (drop state when the client is behind), recorded as future work.

### 5.6 Client load: streaming becomes the cheaper client at ≈ ×32

`client_load` loads only End Z's renderer and leaves Y at ×1, which is the
asymmetry a weak client or a 3D title actually has (§4.5, plus the All Edge
baseline in the same session). Z's per-frame cost and its share of one core:

| client overdraw | Z render + present | Z CPU | Z fps | client_render e2e | verdict |
|---|---|---|---|---|---|
| ×1 (shipped) | 1.9 ms | 19 % | 60.0 | 8.0 ms | local rendering is 3.9× cheaper than decoding |
| ×8 | 3.1 | 24 % | 60.0 | 12.0 | still cheaper |
| ×16 | 5.5 | 39 % | 60.0 | 15.5 | still cheaper (the decode path is 6.2 ms) |
| **×32** | **9.8** | **65 %** | **60.0** | **16.7** | **streaming is now cheaper** (All Edge: 60 % of a core) |
| ×48 | 14.2 | 91 % | 60.0 | 32.3 | streaming ~1.5× cheaper |
| **×64** | **18.8** | **100 %** | **52.2 ✗** | **1,952 ms** | **streaming is the only smooth option** (All Edge: 60.0 fps) |

The crossover is at a client render cost of **≈ 7 ms per frame (≈ ×22 of a 2D
blit)**: below it the client should draw, above it the client should decode. Note
what the crossover is *not* about — it is not the network (unchanged) and not the
bitrate (unchanged); it is one tier's per-frame cost, which is the argument the
report makes for a policy rather than a fixed architecture.

### 5.7 Under one identical load, the ranking inverts

`stress_matrix` puts every pattern under `overdraw` ×32 in one session. The
official archive has a hole in that matrix: both of its `client_render` ×32 runs
predate the client-side load reaching Z, so §4.5 marks them ⚠ and they are
excluded from every average — which leaves the cheapest cell of the whole matrix
unmeasured in that dataset. The re-measurement (§5.9) has all five patterns with
the load verified, so the table below quotes **that** session, and the official
dataset's own ×32 rows appear in §4.1–4.5 beside it.

| pattern | renders on | e2e p50 | Z fps | the render owner's cost | CPU X / Y / Z (cores) |
|---|---|---|---|---|---|
| client render | Z | 16.0 ms | **60.0** | Z render 10.5 + present 0.9 = 11.4 | 0.00 / 0.06 / **0.74** |
| Offload A/B | X | 166.1 ms | **60.0** | X render + encode, 1.35 cores | **1.35** / 0.08 / 0.68 |
| All Cloud | X | 234.6 ms | **58.9** | X render 9.0 + encode 15.0 | **1.43** / 0.06 / 0.66 |
| All Edge | Y | 73.0 ms | **51.7 ✗** | Y render 13.9 + encode 5.5 | 0.00 / **1.41** / 0.63 |
| Offload C | Y (D), X (A,B,C) | 71.1 ms | 15.9 (15.0 tick/s) | Y render 11.2 + encode 4.7 | 0.01 / 0.45 / 0.28 |

Unloaded the order is All Cloud ≫ Offload A/B > All Edge > client render. At ×32
the two patterns that own their render budget hold 60.0 fps and the one that must
render *and* encode on the same tier does not: **All Edge falls to 51.7 fps** in
both sessions (52 in the first, §5.9), and it is the only cell that fails the same
way twice. Offload A/B keeps 60.0 because A/B on Y frees the core X needs, and
client render keeps 60.0 because it pays the render once and owns its 60 Hz budget.

**All Cloud at ×32 is the one cell that does not reproduce, and it is worth
quoting both numbers**: 40.1 fps / 981 ms in the first session, 58.9 fps / 235 ms
in the re-measurement — with *identical* stage costs in the two runs (X render 9.0
and 9.0 ms, encode 15.0 and 15.0 ms). Nothing in the pipeline changed; the
throughput sits at 41–59 fps, and below ~41 fps the video queue no longer drains,
so a 30 % difference in frame rate becomes a 4× difference in latency. That is not
noise to be averaged away: it is the shape of a cell sitting exactly on the
boundary, and it is why this document quotes the ranking with its gaps rather than
as a single order.

### 5.8 The hardware cell: measured, and negative

`hardware_codec` rebuilt Y on `h264_nvenc` (RTX 2070 SUPER) and Z on `h264_qsv`
(§4.4, §4.5, the hardware rows; 12/12 valid).

| overdraw | libx264 | **NVENC** | change |
|---|---|---|---|
| ×16 | 10.91 ms/frame → 60.0 fps | **14.77 → 60.0** | +3.9 ms |
| **×32** | 18.61 → **56.2 fps** | **19.79 → 46.8 fps** | +1.2 ms, **−9.4 fps** |
| ×64 | 27.37 → 34.7 fps | **29.52 → 30.3 fps** | +2.2 ms |

The boundary moved **inward**. The encode itself barely changed (4.5–5.6 ms with
NVENC against 4.8–6.4 with libx264); what grew is Y's *render* stage (5.8 → 8.9 ms
at ×16) — the pygame→yuv420p conversion, the upload and the session bookkeeping
all run on the CPU and compete with the renderer. On the client, QSV decode ran at
**18 fps** against software's 60 (§4.4, the `h264_qsv` row) because each frame
crosses host↔device. Both hardware paths are dominated by copies, not by the
transform, so **the software baseline is the correct one for this report** and the
prediction that a hardware codec would move the boundary is marked falsified.
Zero-copy is the fix, and it is future work — not a flag.


### 5.9 Reproducibility: the same cells, measured again on a later build

The results above come from several sessions, and one field moved between them
(§Prerequisite): the Y↔Z LAN hop doubled. So the whole matrix was measured a
second time, on one commit, in one session, with the client window visible — 98
runs, the same plans, the same machines. (Two dashboard panels were re-connected
part-way through that session. A panel is its own process, so it does not enter
any tier's CPU, and the only trace it left is Y's own `cpu_y` moving 0.06 →
0.07–0.08 cores across the *same* cell, which is inside the repeat spread the
sheets already print.)

<!-- generated: begin recheck -->
| cell | first session | re-measured | Δ | why it moved |
|---|---|---|---|---|
| WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | 185.8 ms (campaign_v3, n=5) | 183.6 ms (recheck_20261205, n=5) | -2.2 ms (-1.2 %) | within range |
| WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 16.8 ms (campaign_v3, n=5) | 22.6 ms (recheck_20261205, n=7) | +5.8 ms (+34.5 %) | see the runs |
| WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | 8.0 ms (campaign_v3, n=5) | 10.3 ms (recheck_20261205, n=5) | +2.3 ms (+28.8 %) | see the runs |
| WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | 159.4 ms (campaign_v3, n=5) | 156.4 ms (recheck_20261205, n=5) | -3.0 ms (-1.9 %) | within range |
| WS5 client_render at 1080p60 - does removing the codec rescue 1080p? | 13.3 ms (campaign_v3, n=5) | 14.5 ms (recheck_20261205, n=5) | +1.2 ms (+9.0 %) | Y↔Z hop 5.5 → 2.9 ms |
| WS5 heavy + client_render (720p60) - does the bigger snapshot hurt? | 13.2 ms (campaign_v3, n=5) | 10.7 ms (recheck_20261205, n=5) | -2.5 ms (-18.9 %) | see the runs |
| WS5 placement gap - A,B,C on X / D,E on Y (offload C: cloud sim, edge render+enc | 56.5 ms (campaign_v3_b, n=3) | 58.5 ms (recheck_20261205, n=3) | +2.0 ms (+3.6 %) | within range |
| WS5 render load - All Edge, overdraw x16 (medium, 720p60) · Y ×16 | 25.7 ms (render_load, n=2) | 28.8 ms (recheck_20261205, n=2) | +3.1 ms (+12.2 %) | Y↔Z hop 18.1 → 22.8 ms |
| WS5 render load - All Edge, overdraw x2 (medium, 720p60) · Y ×2 | 19.2 ms (render_load, n=2) | 23.1 ms (recheck_20261205, n=2) | +3.9 ms (+20.0 %) | see the runs |
| WS5 render load - All Edge, overdraw x32 (medium, 720p60) · Y ×32 | 66.0 ms (render_load, n=2) | 73.0 ms (recheck_20261205, n=4) | +7.0 ms (+10.6 %) | Y↔Z hop 45.9 → 49.3 ms |
| WS5 render load - All Edge, overdraw x4 (medium, 720p60) · Y ×4 | 20.6 ms (render_load, n=2) | 22.7 ms (recheck_20261205, n=2) | +2.1 ms (+10.1 %) | Y↔Z hop 9.6 → 15.3 ms |
| WS5 render load - All Edge, overdraw x64 (medium, 720p60) · Y ×64 | 100.5 ms (render_load, n=2) | 116.9 ms (recheck_20261205, n=2) | +16.4 ms (+16.3 %) | see the runs |
| WS5 render load - All Edge, overdraw x8 (medium, 720p60) · Y ×8 | 21.6 ms (render_load, n=2) | 25.2 ms (recheck_20261205, n=2) | +3.7 ms (+16.9 %) | Y↔Z hop 9.9 → 14.3 ms |
| WS5 render load - client_render, overdraw x16 (medium, 720p60) · Y ×16 | 12.0 ms (render_load, n=2) | 13.1 ms (recheck_20261205, n=2) | +1.1 ms (+8.8 %) | Y↔Z hop 2.7 → 5.7 ms |
| WS5 render load - client_render, overdraw x2 (medium, 720p60) · Y ×2 | 10.6 ms (render_load, n=2) | 7.4 ms (recheck_20261205, n=2) | -3.2 ms (-30.5 %) | see the runs |
| WS5 render load - client_render, overdraw x32 (medium, 720p60) · Y ×32 | 15.5 ms (render_load, n=2) | 16.0 ms (recheck_20261205, n=4) | +0.5 ms (+3.4 %) | Y↔Z hop 7.1 → 4.4 ms |
| WS5 render load - client_render, overdraw x4 (medium, 720p60) · Y ×4 | 9.3 ms (render_load, n=2) | 9.8 ms (recheck_20261205, n=2) | +0.5 ms (+5.4 %) | within range |
| WS5 render load - client_render, overdraw x64 (medium, 720p60) · Y ×64 | 2888.9 ms (render_load, n=2) | 3242.6 ms (recheck_20261205, n=2) | +353.7 ms (+12.2 %) | see the runs |
| WS5 render load - client_render, overdraw x8 (medium, 720p60) · Y ×8 | 8.9 ms (render_load, n=2) | 12.3 ms (recheck_20261205, n=2) | +3.4 ms (+37.4 %) | Y↔Z hop 2.5 → 5.2 ms |
| WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) · Y ×32 | 981.0 ms (stress_matrix, n=1) | 234.6 ms (recheck_20261205, n=2) | -746.4 ms (-76.1 %) | see the runs |
| WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) · Y ×32 | 165.6 ms (stress_matrix, n=2) | 166.1 ms (recheck_20261205, n=2) | +0.5 ms (+0.3 %) | within range |
| WS5 super stress - Offload C, overdraw x32 (medium, 720p60) · Y ×32 | 73.6 ms (client_load, n=2) | 71.1 ms (recheck_20261205, n=2) | -2.6 ms (-3.5 %) | within range |
| WS5 super stress - client renderer x12 (medium, 720p60, Y at x1) · Z ×12 | 12.3 ms (client_load, n=2) | 12.9 ms (recheck_20261205, n=2) | +0.5 ms (+4.0 %) | Y↔Z hop 5.3 → 7.3 ms |
| WS5 super stress - client renderer x16 (medium, 720p60, Y at x1) · Z ×16 | 15.4 ms (client_load, n=2) | 13.9 ms (recheck_20261205, n=2) | -1.5 ms (-9.7 %) | Y↔Z hop 5.4 → 10.4 ms |
| WS5 super stress - client renderer x32 (medium, 720p60, Y at x1) · Z ×32 | 16.6 ms (client_load, n=2) | 15.1 ms (recheck_20261205, n=2) | -1.5 ms (-9.3 %) | Y↔Z hop 3.8 → 6.5 ms |
| WS5 super stress - client renderer x4 (medium, 720p60, Y at x1) · Z ×4 | 8.7 ms (client_load, n=2) | 10.0 ms (recheck_20261205, n=2) | +1.3 ms (+15.2 %) | see the runs |
| WS5 super stress - client renderer x48 (medium, 720p60, Y at x1) · Z ×48 | 32.3 ms (client_load, n=2) | 114.3 ms (recheck_20261205, n=2) | +82.0 ms (+253.9 %) | see the runs |
| WS5 super stress - client renderer x64 (medium, 720p60, Y at x1) · Z ×64 | 1952.2 ms (client_load, n=2) | 3216.1 ms (recheck_20261205, n=2) | +1263.8 ms (+64.7 %) | see the runs |
| WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) · Z ×8 | 11.9 ms (client_load, n=2) | 10.7 ms (recheck_20261205, n=2) | -1.3 ms (-10.7 %) | see the runs |
| WS5 tails - All Cloud (medium, 720p60) + 300 ms spike for 5 s at t=25 | 77.3 ms (campaign_v3_b, n=3) | 81.0 ms (recheck_20261205, n=3) | +3.7 ms (+4.8 %) | Y↔Z hop 5.8 → 7.7 ms |
| WS5 tails - All Edge (medium, 720p60) + 300 ms spike for 5 s at t=25 | 21.3 ms (campaign_v3_b, n=3) | 22.6 ms (recheck_20261205, n=3) | +1.3 ms (+6.1 %) | Y↔Z hop 13.3 → 15.5 ms |
| WS5 tails - client_render (medium, 720p60) + 300 ms spike for 5 s at t=25 | 11.9 ms (campaign_v3_b, n=3) | 9.0 ms (recheck_20261205, n=3) | -2.9 ms (-24.4 %) | see the runs |
| WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 | 20.6 ms (campaign_v3_b, n=3) | 20.5 ms (recheck_20261205, n=3) | -0.1 ms (-0.5 %) | Y↔Z hop 6.0 → 11.0 ms |
| WS5 weak client - All Edge at 1080p30 (30 Hz presentation budget) | 35.3 ms (campaign_v3_b, n=3) | 41.9 ms (recheck_20261205, n=3) | +6.6 ms (+18.7 %) | see the runs |

<!-- generated: end recheck -->

Read the table in two halves. The **WAN-side cells reproduce**: All Cloud −1.2 %,
Offload A/B −1.9 %, Offload C +3.6 %, Offload A/B at ×32 +0.3 % — the placement
result belongs to the pipeline and the injected 100 ms, not to the evening. The
**edge-side cells move**, and they move *with the Y↔Z hop*: All Edge +34.5 % and
client render +28.8 % in the first session's direction, with the hop's own
`rtt_zy` rising in the rows that have both probes. All Edge moves about 2.5× as
far as client render, and not because it carries more per tick — its video frame
is smaller than the client-render state snapshot (§3) — but because the video path
is *paced* by that hop: a frame that arrives late is a frame the viewer waits for,
while a state message that arrives late is superseded by the next tick. That is
the same lesson as §5.4 from the other end: what a crossing costs depends on what
waits for it.

Two rows are exceptions worth naming rather than smoothing. **All Cloud at ×32**
does not reproduce (40.1 fps / 981 ms against 58.9 fps / 235 ms) although both
sessions recorded the same X render and encode times — §5.7 explains why that cell
sits on the boundary. And **Client render ×48** went from 32 ms to 114 ms, which
is the same knife-edge on the client side: at 14 ms of render per frame it is one
step from the cliff at ×64.

**One caveat about "one build".** The three tiers were not restarted for this
session, so they ran the code they had been started with; the working tree
advanced with documentation commits while the session ran, and each manifest
records the tree commit at its own matrix (`30f45c7`, `30d12f0`, `4d33111`,
`71b29c0`, `5101ce3`). None of those commits touches the pipeline — the only code
change that session was which module owns a data-quality rule — but the honest
statement is that the *processes* were one build, not that the tree stood still.

The re-measurement also settles the one field that had looked stale. `present` on
the client reads 1.4 ms with the window visible and 0.1–0.3 ms in the sessions
that ran with the window behind the console, which is exactly the flip-vs-blit
behaviour described in §3 — not a change in the build. Every absolute number in
§5 is therefore quoted from the session whose window state is known, and the load
sweeps are read for their *relative* results only.

## 6. Conclusion

**Placement is the dominant variable, and each step of the ladder removes
something different.** On a 100 ms link, moving the pipeline off the cloud box
removes 91 % of the latency (185.8 → 16.8 ms) because it removes a network leg;
removing the codec removes another half of what is left (16.8 → 8.0 ms) because it
removes an encode and a decode. Neither step is free. Streaming keeps a codec in
the path, so it costs ≈1.6 cores *somewhere* whichever tier renders, and the tier
that must render **and** encode saturates at about **half** the render load of a
client that only renders (All Edge leaves 60 fps between ×16 and ×32; client
render holds to ×32 and fails at ×64). Under a load both can attempt, the ranking
inverts: at ×32 client render and Offload A/B hold 60.0 fps and All Edge falls to
52, while All Cloud sits *on* the boundary — 58.9 fps in one session, 40.1 in
another, from the same per-frame cost.

The rule the data supports is therefore not "stream" or "render locally" but
three separate decisions: **put the render where the headroom is**, **prefer
removing a crossing to moving work across one** (one crossing in a flow-controlled
chain costs the tick rate — 17.1/s — while a pipelined pattern pays it in
latency), and **treat the codec as the fixed cost it is** — the thing that makes
1080p60 unaffordable at 60 Hz on this rig and the thing a hardware codec failed to
fix here. What streaming buys is CPU transfer and resolution independence. What it
does not buy is a heavier renderer, and what client rendering costs is trust,
bandwidth and — in this implementation — synchrony when the client falls behind.


## 7. Boundaries

**One link, two sessions.** X↔Y carried an injected 100 ms delay, which makes the
WAN cost reproducible but also artificial: a real WAN adds jitter, loss and
reordering, and on a real link the app-level probe absorbs queueing, so
`e2e − n·rtt` stops being a clean floor. `docs/reports/campaign_3machine/` and the
`comparison_wan*.md` tables hold the same finding on a real link; this document
does not re-measure it. The **Y↔Z hop is worse**: it is a consumer LAN, it carried
no injection, and it doubled between two sessions (§5.9), which moves every
edge-side absolute number by several milliseconds. The comparisons in §5 hold
because they are made within one session; the absolute values are worth ±5 ms
across days, and the re-measurement is what quantifies it.

**Z is on the LAN.** Every row has Z on the local network (`rtt yz` a few ms), so
the end of the ladder is the *cheap* end. A remote client would add a leg this
matrix does not have, and the client-render pattern — which sends state rather
than pixels — is precisely the pattern whose ranking would change. That axis is
recorded as future work, not measured here.

**One game, one seed.** The workload is the bundled game at medium (heavy in two
cells), input `strafe`, seed fixed. Render cost is dominated by the 2D blit and
the same-pixels overdraw knob, so the boundary in `render_load/` is a boundary of
this renderer; a 3D title would move it.

**CPU codecs only — and the GPU cell failed.** Y encoded with `libx264`, Z decoded
with software H.264. The one attempt to leave that path (`hardware_codec/`) made
things *worse*: NVENC was slower than software because the pygame→yuv420p
conversion and upload dominate, and QSV decode ran at 18 fps against software's
60. Both hardware paths are dominated by host↔device copies, so a zero-copy
pipeline is future work; no claim in this document depends on a GPU.

**60 Hz ceiling.** `z_fps` and `ticks/s` are capped at the game's 60 Hz tick, so a
cell that holds 60.0 fps has unknown headroom; only the stage costs say how much.

**Wall-clock sensitivity.** The three machines are not isolated: Y also hosts the
dashboard, and a panel connected during part of a session adds a process and a
5 Hz message stream (measured effect: 0.01–0.02 cores on Y, inside the repeat
spread). CPU figures are one process, not the machine, and the machines were
doing nothing else — a busy host would raise every number in the resource tables
without changing the ranking of §5, which is why the ranking is quoted with its
gaps.

**Statistics.** `n` is 2 to 5 per cell, so the min–max range is the honest error
bar and the spread column is a warning label, not a confidence interval. Where a
difference is smaller than the spread of the two cells being compared, this
document says so instead of claiming an ordering.
