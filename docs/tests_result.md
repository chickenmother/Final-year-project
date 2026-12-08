# Tests and results

What each placement of the pipeline costs, measured once on one build. Every
number below comes from **one session** — `docs/reports/session_20261206/`, 131
runs on 2026-12-06 — and is regenerated from those run folders by
`tools/results_sheet.py`, which fails (`--check`) if a table stops matching them.

## Aim

If the game already runs locally, what does each placement cost, and where does
each one break? Four questions, one table each:

1. **the ladder** — All Cloud, Offload A/B, Offload D/E, All Edge, client render;
2. **where local rendering stops paying** — the renderer draws the same frame N times;
3. **what a weak client changes** — only the client's renderer is loaded;
4. **what a transient does** — a 300 ms spike on the X↔Y leg.

## Rig and protocol

| role | host | logical CPUs | link |
|---|---|---|---|
| X — cloud | lab PC `matslabsungky` | 12 | Tailscale direct to Y |
| Y — middle | home PC `chicken-mother` | 16 | the same link; LAN to Z |
| Z — end | laptop | 8 | LAN to Y |

- **X↔Y carries an injected 100 ms delay** in the `100 ms injected` block, so the WAN cost is
  reproducible rather than a property of the evening. The `none (real link)` block ran without it.
- **Every run: 5 s warm-up + 60 s window** (~600 samples at 10 Hz), repeated round-robin.
- **One build**, three long-lived tier processes, dashboard closed, client window visible.
- **Gates** (`common.compare.validity`): samples present · the leg the row pays actually probed ·
  no tick ever stepped backwards · no channel stall · the client kept up (≥57 fps on a preset,
  ≥90 % of its own tick rate on a chain). A failing row keeps its place and prints `✗`.
- Rows whose declared render load was not applied are dropped from every average.
### Why these placements

The matrix is not a sweep of everything the router can express — it is six choices, each answering
a different question. The measured column is 720p60 medium under the 100 ms injection unless noted.

| placement | what runs where | the question it answers | measured |
|---|---|---|---|
| **local play** | A–E on Z; one machine, no network, no codec | the game's cost when nothing is remote, and what the weakest machine does alone. This is the floor every other row is read against — if this game already runs smoothly locally, streaming must justify itself with something other than this game | 0.92 ms at 58.9 fps (dev box; Z is measured separately) |
| **client render** | A–C on **Y**, D,E on **Z** | what the client can do when it keeps drawing but loses the simulation. Only ~9 KB of state crosses per tick and **no encoder runs anywhere** — "take the load away from Z" taken literally | 11.0 ms at 60.0 fps |
| **All Edge** | A–E on Y | the best a streamed pipeline can do when the cloud is not in the path: everything remote, nothing crossing the WAN | 20.4 ms at 60.0 fps |
| **Offload A/B** | A,B on Y; C,D,E on X | whether splitting the simulation across the two machines buys anything — half the logic on the edge, the rest in the cloud, load balancing in the literal sense | 159.1 ms at 59.9 fps |
| **Offload D/E** | A–C on X; **D,E on Y** | what "the picture matters more than the logic" costs: the render and the present sit on the near node because graphics are what the player waits for, and only the simulation is remote. It measures badly, and **why** is the result — a tick split across the WAN flow-controls to 1/RTT | 174–180 ms at **6.5 fps** (3 ticks/s) |
| **All Cloud** | A–E on X | what a naive cloud-gaming deployment costs: everything remote, pixels over the WAN | 158.2 ms at 60.0 fps (720p60); **4 fps** at 1080p60 |

Read as a 2 × 3 space (where the simulation runs × where the picture is drawn), the six rows cover
four of the six combinations:

| | render on X | render on Y | render on Z |
|---|---|---|---|
| **sim on X** | All Cloud | Offload D/E | *(not measured — cloud sim, client render)* |
| **sim on Y** | *(not measured — edge sim, cloud render)* | All Edge | client render |

The two gaps are legal placements with no runs; the first is the missing "state-only over the WAN"
control, the second prices a double crossing. Neither is claimed anywhere in this document.


## How to read the numbers

| column | unit | caveat |
|---|---|---|
| `e2e p50`, `p90` | ms | `e2e_raw` — the per-sample latency, **not** the dashboard's EMA. `p90` is the tail this report quotes |
| `Z fps` | frames/s | a client at 60.0 fps can still be seconds behind — read it with `e2e` |
| `CPU X/Y/Z` | cores of **one process** | Task Manager shows a percentage of the whole machine: divide by 12 / 16 / 8 |
| `n (runs)` | count | 2–7 per combination; the range is the honest error bar, which is why the history file keeps the spread. **n above the design budget (4, 6, 7) means the same plan was measured by more than one dataset** and the runs are pooled because the protocol is identical - All Edge 720p60 medium is campaign 5 + `client_load` 2, All Edge x32 is stress 2 + render_load 2, client render x32 is stress 2 + render_load 2 + client_load 2 |
| `‡` after `legacy auto` | marker | that row is a **policy**, not a placement (it moves the pipeline when a threshold is crossed), so it describes the state the window was spent in |
| `†` after a placement | marker | the cell was measured in the **second session** (`docs/reports/condition_cross_20261207/`, tier code `2187e1d`) rather than the main one. Same plans, same protocol, so the rows are comparable; the marker exists so a reader can see which build produced them |
| `machine` load | % / MB / names | whole-machine CPU busy (%), RAM, and the three busiest processes over the run — **every run in this document carries it**, so a row's cost can be checked against what else was using that machine. The tiers themselves appear in `top` as `python.exe` |
| `wire` | kbit/s | on the leg the pattern pays for - X->Y for All Cloud and Offload A/B (`frame_kb.x`), Y->Z for All Edge, state down for client render, state up for Offload D/E; derived from the achieved frame size x the rate, **not** the configured bitrate; a chain's state rate is its tick rate, so its figure is small |
| `status` | marker | `measured` = a designed cell that ran; **`not measured`** = a designed cell with no runs yet (printed `0` and `—`, so the table shows the shape of the plan rather than only what happened to run); `extra` = measured but not a designed cell (kept so no data is lost) |
| naming | note | `Offload D/E` was called **"Offload C"** before 2026-12-08. The label changed because that pattern moves **D** and **E** (render + present) to Y — it never moved C. Archived session reports and their plan names keep the old wording, so both names appear in the repository |
| `Δ vs real link` | ms | this row's e2e minus the same cell measured without the injection (the `none (real link)` block): `+100` means the injected 100 ms arrived intact, close to 0 means the path was already over capacity and the queue swamped it. An em dash means the no-injection twin has not been measured yet |

## 1. Combinations

**The floor first.** Every remote row below is read against local play on the same machine:
`tools/local_bench.py` runs the game tick, render and present on one box with no network and no
codec, and writes an ordinary report with `placement: local`. `fps` is presented frames. A local
run cannot ask for a 30 Hz *stream* — nothing is encoded — so its 30 Hz cell halves the **draw**
rate and leaves the simulation at 60 Hz, which is the closest local analogue of the 30 Hz stream
cells further down.

<!-- generated: begin baseline -->
| measured on | resolution / rate | workload | n (runs) | e2e p50 (ms) | p90 (ms) | fps (1/s) | render p50 (ms) | CPU Z (cores) | status |
|---|---|---|---|---|---|---|---|---|---|
| CHICKEN_MOTHER | 1280x720 @ 60 Hz | medium | 2 | 0.9 | 1.2 | 59.0 | — | — | measured |
| MATSLABSUNGKY | 1280x720 @ 60 Hz | medium | 1 | 0.8 | 1.0 | 58.7 | — | — | measured |
| PC23-148D | 1280x720 @ 60 Hz | medium | 3 | 1.9 | 2.0 | 58.5 | 1.2 | 0.14 | measured |
| PC23-148D | 1280x720 @ 60 Hz | heavy | 3 | 3.9 | 4.7 | 58.6 | 2.3 | 0.24 | measured |
| PC23-148D | 1280x720 @ 60 Hz | stress (raster ×32) | 3 | 10.0 | 11.0 | 58.6 | 9.6 | 0.62 | measured |
| PC23-148D | 1920x1080 @ 30 Hz | medium | 3 | 7.6 | 9.1 | 29.3 | 6.5 | 0.24 | measured |
| PC23-148D | 1920x1080 @ 30 Hz | heavy | 3 | 7.8 | 9.9 | 29.3 | 6.1 | 0.28 | measured |
| PC23-148D | 1920x1080 @ 30 Hz | stress (raster ×32) | 3 | 13.7 | 16.3 | 29.1 | 12.8 | 0.44 | measured |
| PC23-148D | 1920x1080 @ 60 Hz | medium | 3 | 4.9 | 6.7 | 58.6 | 4.0 | 0.33 | measured |
| PC23-148D | 1920x1080 @ 60 Hz | heavy | 3 | 5.5 | 6.9 | 58.6 | 4.2 | 0.38 | measured |
| PC23-148D | 1920x1080 @ 60 Hz | stress (raster ×32) | 3 | 13.6 | 14.2 | 58.1 | 12.7 | 0.83 | measured |

<!-- generated: end baseline -->

**What the floor says.** End Z (i5-1135G7, software render, no codec anywhere) holds **58-59 fps at
every configuration in the table**, including 1080p60 with the raster drawn 32 times: **13.4 ms** of
input-to-display latency for a frame that costs the cloud path 6,904 ms. On the same machine, the
ladder over 720p60 medium is **local 1.4 ms -> client render 11.0 ms -> All Edge 20.4 ms -> All Cloud
158.2 ms**, so the price of moving work away from Z is paid on a machine that was never the problem.
What streaming buys is the *heavier* game and the thinner client, not this one: local play holds to
raster x32 here, and the grid's x64 rows are where this renderer finally gives way.

**What it costs.** End Z has 8 logical CPUs and the game uses **0.14 of them** at 720p60 medium,
rising to **0.83** with the raster drawn 32 times at 1080p60 - at most a tenth of the machine, while
holding 58 fps. Read the two CPU shapes carefully: `CPU Z (cores)` is the average over the whole run,
which measures *duty cycle* (the loop sleeps between frames), while `render p50` is the cost of one
frame. That is why the 30 Hz rows show **fewer** cores than the 60 Hz ones (0.24 against 0.33 at
1080p medium) and a **larger** per-frame render (6.5 against 4.0 ms): at 30 Hz the same work is done
half as often, so the process idles more in between.

**Conditions for this batch.** All 27 runs were measured with Task Manager open (0.6-0.8 cores of 8)
and Notion or node in the background, which `machine.z.top` records per run. The same cells ran
about 35 % faster in the earlier batch that had no CPU sampling, so the absolute `e2e` should be
treated as +/-20 % *between sessions*; the within-session spread (1-9 %, quoted in the history file)
is the error bar that applies to comparisons inside this table.

Then the grid: one line per designed combination. `stress (raster ×32)` is the load axis
(`render_overdraw`): the renderer draws each frame 32 times at the same positions, so pixels,
bitrate and state are unchanged and only raster cost scales. Rows are the **design** plus anything
measured that the design does not require, so a cell that has not run yet still appears (`0` and
`—`, `status: not measured`) and a measured cell outside the design is kept (`status: extra`).
The order is condition (nothing injected → 100 ms → 300 ms spike), then placement, then
resolution/rate (720p60, 1080p30, 1080p60), then load (medium, heavy, stress).

<!-- generated: begin combinations -->
**Condition: none (real link)**

| placement | video | workload | condition | n (runs) | e2e p50 (ms) | Δ vs real link (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) | CPU X/Y/Z (cores) | status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| All Cloud † | 1280x720 @ 60 Hz | medium | none (real link) | 4 | 48.0 | — | 60.0 | 60.0 | 3367 | 0.92 / 0.10 / 0.64 | measured |
| All Cloud † | 1280x720 @ 60 Hz | heavy | none (real link) | 3 | 80.4 | — | 123.8 | 60.2 | 3649 | 0.98 / 0.12 / 0.73 | measured |
| All Cloud † | 1280x720 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 111.0 | — | 167.5 | 60.1 | 3426 | 1.46 / 0.09 / 0.71 | measured |
| All Cloud † | 1920x1080 @ 30 Hz | medium | none (real link) | 3 | 98.0 | — | 151.1 | 29.9 | 3269 | 1.11 / 0.09 / 0.74 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | medium | none (real link) | 1 | 6810.2 | — | 9951.9 | 3.8 ✗ | 199 | 1.82 / 0.07 / 0.23 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | heavy | none (real link) | 3 | 8076.5 | — | 10233.7 | 3.7 ✗ | 215 | 1.75 / 0.11 / 0.22 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 10178.3 | — | 10178.3 | 2.7 ✗ | 175 | 1.56 / 0.07 / 0.19 | measured |
| Offload A/B † | 1280x720 @ 60 Hz | medium | none (real link) | 3 | 47.0 | — | 67.2 | 60.0 | 3484 | 0.90 / 0.12 / 0.66 | measured |
| Offload A/B † | 1280x720 @ 60 Hz | heavy | none (real link) | 3 | 60.4 | — | 79.3 | 60.0 | 3686 | 1.01 / 0.16 / 0.74 | measured |
| Offload A/B † | 1280x720 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 99.8 | — | 151.5 | 60.0 | 3425 | 1.39 / 0.10 / 0.71 | measured |
| Offload A/B † | 1920x1080 @ 30 Hz | medium | none (real link) | 3 | 80.2 | — | 97.4 | 30.0 | 3490 | 1.14 / 0.09 / 0.76 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | medium | none (real link) | 3 | 7369.1 | — | 10255.0 | 3.8 ✗ | 233 | 1.75 / 0.09 / 0.21 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | heavy | none (real link) | 3 | 9295.5 | — | 10348.7 | 19.9 ✗ | 1134 | 1.75 / 0.14 / 0.56 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 9995.1 | — | 9995.1 | 2.7 ✗ | 212 | 1.57 / 0.09 / 0.20 | measured |
| Offload D/E | 1280x720 @ 60 Hz | medium | none (real link) | 3 | 59.8 | — | 86.5 | 18.4 | 9 | 0.02 / 0.29 / 0.33 | measured |
| Offload D/E † | 1280x720 @ 60 Hz | heavy | none (real link) | 3 | 62.5 | — | 72.8 | 17.3 | 9 | 0.03 / 0.34 / 0.33 | measured |
| Offload D/E † | 1280x720 @ 60 Hz | stress (raster ×32) | none (real link) | 5 | 77.3 | — | 132.7 | 14.8 | 8 | 0.02 / 0.45 / 0.33 | measured |
| Offload D/E † | 1920x1080 @ 30 Hz | medium | none (real link) | 3 | 76.3 | — | 134.6 | 8.3 ✗ | 9 | 0.02 / 0.35 / 0.31 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | medium | none (real link) | 3 | 78.1 | — | 140.8 | 15.5 | 8 | 0.02 / 0.57 / 0.44 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | heavy | none (real link) | 3 | 80.0 | — | 98.3 | 16.0 | 8 | 0.03 / 0.58 / 0.50 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 93.0 | — | 140.5 | 13.5 | 8 | 0.02 / 0.67 / 0.47 | measured |
| All Edge † | 1280x720 @ 60 Hz | medium | none (real link) | 3 | 19.6 | — | 24.9 | 60.0 | 2012 | 0.01 / 1.00 / 0.65 | measured |
| All Edge † | 1280x720 @ 60 Hz | heavy | none (real link) | 3 | 22.3 | — | 28.6 | 60.0 | 2015 | 0.01 / 0.96 / 0.73 | measured |
| All Edge † | 1280x720 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 70.7 | — | 77.6 | 49.8 ✗ | 1754 | 0.01 / 1.41 / 0.61 | measured |
| All Edge | 1920x1080 @ 30 Hz | medium | none (real link) | 3 | 33.3 | — | 41.9 | 30.0 | 2015 | 0.01 / 1.11 / 0.69 | measured |
| All Edge † | 1920x1080 @ 60 Hz | medium | none (real link) | 3 | 997.5 | — | 2070.6 | 58.0 | 1904 | 0.01 / 1.96 / 1.39 | measured |
| All Edge † | 1920x1080 @ 60 Hz | heavy | none (real link) | 3 | 2862.5 | — | 5103.5 | 50.2 ✗ | 1586 | 0.01 / 1.94 / 1.39 | measured |
| All Edge † | 1920x1080 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 105.0 | — | 114.1 | 33.9 ✗ | 1236 | 0.01 / 1.62 / 0.83 | measured |
| client render † | 1280x720 @ 60 Hz | medium | none (real link) | 3 | 9.2 | — | 12.9 | 60.0 | 4300 | 0.01 / 0.09 / 0.19 | measured |
| client render | 1280x720 @ 60 Hz | heavy | none (real link) | 5 | 11.9 | — | 14.3 | 60.0 | 10471 | 0.01 / 0.12 / 0.28 | extra |
| client render | 1920x1080 @ 60 Hz | medium | none (real link) | 5 | 10.7 | — | 13.4 | 60.0 | 4300 | 0.01 / 0.07 / 0.46 | extra |
| client render † | 1920x1080 @ 60 Hz | heavy | none (real link) | 3 | 11.0 | — | 17.9 | 60.0 | 10472 | 0.01 / 0.11 / 0.52 | extra |
| client render † | 1920x1080 @ 60 Hz | stress (raster ×32) | none (real link) | 3 | 567.3 | — | 835.1 | 59.5 | 4299 | 0.01 / 0.06 / 0.99 | extra |

**Condition: 100 ms injected**

| placement | video | workload | condition | n (runs) | e2e p50 (ms) | Δ vs real link (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) | CPU X/Y/Z (cores) | status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| All Cloud | 1280x720 @ 60 Hz | medium | 100 ms injected | 5 | 158.2 | +110.2 | 321.6 | 59.9 | 3386 | 0.87 / 0.07 / 0.68 | measured |
| All Cloud | 1280x720 @ 60 Hz | heavy | 100 ms injected | 3 | 158.6 | +78.2 | 286.8 | 59.9 | 3631 | 0.98 / 0.10 / 0.68 | measured |
| All Cloud | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 2 | 162.1 | +51.1 | 182.8 | 60.0 | 3413 | 1.39 / 0.06 / 0.72 | measured |
| All Cloud † | 1920x1080 @ 30 Hz | medium | 100 ms injected | 4 | 197.2 | +99.2 | 246.2 | 29.9 | 3262 | 1.11 / 0.08 / 0.75 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | medium | 100 ms injected | 6 | 6908.1 | +97.9 | 9944.2 | 4.0 ✗ | 223 | 1.77 / 0.07 / 0.23 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | heavy | 100 ms injected | 3 | ≥8620.0 | +543.5 | 10360.3 | 3.6 ✗ | 227 | 1.72 / 0.10 / 0.22 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | stress (raster ×32) | 100 ms injected | 3 | 10148.7 | -29.6 | 10148.7 | 2.7 ✗ | 142 | 1.54 / 0.06 / 0.17 | measured |
| Offload A/B | 1280x720 @ 60 Hz | medium | 100 ms injected | 5 | 159.1 | +112.1 | 380.0 | 59.9 | 3441 | 0.91 / 0.09 / 0.69 | measured |
| Offload A/B | 1280x720 @ 60 Hz | heavy | 100 ms injected | 3 | 160.9 | +100.5 | 232.1 | 60.0 | 3490 | 0.99 / 0.13 / 0.69 | measured |
| Offload A/B | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 2 | 166.1 | +66.3 | 227.2 | 60.0 | 3441 | 1.38 / 0.08 / 0.70 | measured |
| Offload A/B † | 1920x1080 @ 30 Hz | medium | 100 ms injected | 3 | 177.3 | +97.1 | 196.9 | 29.9 | 3356 | 1.16 / 0.10 / 0.71 | measured |
| Offload A/B | 1920x1080 @ 60 Hz | medium | 100 ms injected | 3 | — | — | — | 4.5 ✗ | 273 | 1.80 / 0.06 / 0.15 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | heavy | 100 ms injected | 3 | — | — | — | 3.6 ✗ | 230 | 1.72 / 0.12 / 0.13 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | stress (raster ×32) | 100 ms injected | 3 | 9886.5 | -108.6 | 9886.5 | 2.7 ✗ | 2 | 1.52 / 0.17 / 0.24 | measured |
| Offload D/E | 1280x720 @ 60 Hz | medium | 100 ms injected | 3 | 159.2 | +99.4 | 171.4 | 6.7 | 3 | 0.01 / 0.16 / 0.24 | measured |
| Offload D/E | 1280x720 @ 60 Hz | heavy | 100 ms injected | 3 | 165.7 | +103.2 | 188.6 | 6.6 | 3 | 0.02 / 0.17 / 0.22 | measured |
| Offload D/E | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 3 | 171.7 | +94.4 | 196.5 | 6.5 | 3 | 0.01 / 0.22 / 0.22 | measured |
| Offload D/E † | 1920x1080 @ 30 Hz | medium | 100 ms injected | 3 | 178.0 | +101.7 | 202.0 | 3.2 ✗ | 3 | 0.01 / 0.18 / 0.21 | measured |
| Offload D/E | 1920x1080 @ 60 Hz | medium | 100 ms injected | 3 | 174.1 | +96.0 | 191.2 | 6.5 ✗ | 3 | 0.01 / 0.14 / 0.19 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | heavy | 100 ms injected | 3 | 179.9 | +99.9 | 202.1 | 6.3 ✗ | 3 | 0.02 / 0.15 / 0.19 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | stress (raster ×32) | 100 ms injected | 3 | 180.9 | +87.9 | 210.4 | 5.4 ✗ | 2 | 0.01 / 0.07 / 0.13 | measured |
| All Edge † | 1280x720 @ 60 Hz | medium | 100 ms injected | 9 | 20.4 | +0.8 | 25.7 | 60.0 | 2015 | 0.01 / 0.88 / 0.71 | measured |
| All Edge | 1280x720 @ 60 Hz | heavy | 100 ms injected | 3 | 20.9 | -1.4 | 29.7 | 60.0 | 2015 | 0.01 / 1.03 / 0.71 | measured |
| All Edge | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 4 | 62.9 | -7.9 | 69.7 | 59.5 | 2000 | 0.01 / 1.56 / 0.69 | measured |
| All Edge † | 1920x1080 @ 30 Hz | medium | 100 ms injected | 3 | 36.2 | +2.9 | 43.8 | 30.0 | 1991 | 0.01 / 1.08 / 0.70 | measured |
| All Edge † | 1920x1080 @ 60 Hz | medium | 100 ms injected | 2 | 401.2 | -596.3 | 494.4 | 60.0 | 1940 | 0.01 / 1.98 / 1.42 | measured |
| All Edge † | 1920x1080 @ 60 Hz | heavy | 100 ms injected | 3 | 381.4 | -2481.1 | 453.6 | 59.7 | 1956 | 0.01 / 1.97 / 1.42 | measured |
| All Edge † | 1920x1080 @ 60 Hz | stress (raster ×32) | 100 ms injected | 3 | 94.3 | -10.8 | 111.9 | 37.9 ✗ | 1273 | 0.01 / 1.69 / 0.90 | measured |
| client render | 1280x720 @ 60 Hz | medium | 100 ms injected | 5 | 11.0 | +1.8 | 13.2 | 60.0 | 4300 | 0.01 / 0.06 / 0.23 | extra |
| client render | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 6 | 15.5 | — | 18.8 | 60.0 | 4300 | 0.01 / 0.06 / 0.73 | extra |

**Condition: 300 ms spike on the X↔Y leg (5 s at t=25 s)**

| placement | video | workload | condition | n (runs) | e2e p50 (ms) | Δ vs real link (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) | CPU X/Y/Z (cores) | status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| All Cloud | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 57.1 | +9.1 | 349.4 | 60.0 | 3397 | 0.88 / 0.07 / 0.73 | measured |
| All Cloud † | 1280x720 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 78.7 | -1.8 | 192.6 | 60.0 | 3649 | 0.94 / 0.12 / 0.71 | measured |
| All Cloud † | 1280x720 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 121.6 | +10.6 | 531.3 | 59.9 | 3408 | 1.33 / 0.07 / 0.71 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 7301.4 | +491.2 | 10143.1 | 3.9 ✗ | 259 | 1.77 / 0.07 / 0.24 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 8668.7 | +592.2 | 10406.7 | 3.8 ✗ | 268 | 1.77 / 0.10 / 0.23 | measured |
| All Cloud † | 1920x1080 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 10016.4 | -161.9 | 10016.4 | 2.8 ✗ | 155 | 1.59 / 0.07 / 0.17 | measured |
| Offload A/B | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 62.7 | +15.7 | 361.8 | 60.0 | 3391 | 0.90 / 0.07 / 0.69 | measured |
| Offload A/B † | 1280x720 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 59.8 | -0.6 | 170.9 | 60.0 | 3588 | 1.00 / 0.15 / 0.73 | measured |
| Offload A/B † | 1280x720 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 107.8 | +8.0 | 407.1 | 60.5 | 3437 | 1.35 / 0.10 / 0.74 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 7423.1 | +54.0 | 9954.0 | 3.8 ✗ | 237 | 1.79 / 0.09 / 0.26 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 9147.2 | -148.3 | 10034.4 | 18.6 ✗ | 1112 | 1.73 / 0.14 / 0.52 | measured |
| Offload A/B † | 1920x1080 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 10423.2 | +428.1 | 10423.2 | 2.7 ✗ | 210 | 1.57 / 0.08 / 0.19 | measured |
| Offload D/E | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 61.4 | +1.6 | 139.9 | 19.8 | 9 | 0.02 / 0.29 / 0.33 | measured |
| Offload D/E † | 1280x720 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 61.6 | -0.9 | 119.8 | 17.3 | 8 | 0.03 / 0.32 / 0.33 | measured |
| Offload D/E † | 1280x720 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 79.9 | +2.6 | 154.3 | 14.7 | 7 | 0.02 / 0.43 / 0.29 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 81.0 | +2.9 | 155.3 | 15.6 | 8 | 0.02 / 0.51 / 0.46 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 78.4 | -1.6 | 167.4 | 16.2 | 8 | 0.03 / 0.57 / 0.45 | measured |
| Offload D/E † | 1920x1080 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 96.6 | +3.6 | 170.1 | 13.2 | 7 | 0.01 / 0.65 / 0.41 | measured |
| All Edge | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 17.0 | -2.6 | 24.4 | 60.0 | 2015 | 0.01 / 0.92 / 0.68 | measured |
| All Edge † | 1280x720 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 25.2 | +2.9 | 28.7 | 60.0 | 2015 | 0.01 / 1.03 / 0.72 | measured |
| All Edge † | 1280x720 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 69.8 | -1.0 | 75.8 | 50.8 ✗ | 1665 | 0.01 / 1.42 / 0.62 | measured |
| All Edge † | 1920x1080 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 1498.2 | +500.7 | 2527.9 | 57.6 | 1887 | 0.01 / 2.00 / 1.36 | measured |
| All Edge † | 1920x1080 @ 60 Hz | heavy | 300 ms spike (5 s @ t=25 s) | 3 | 94.1 | -2768.4 | 130.6 | 56.1 ✗ | 1976 | 0.01 / 2.01 / 1.35 | measured |
| All Edge † | 1920x1080 @ 60 Hz | stress (raster ×32) | 300 ms spike (5 s @ t=25 s) | 3 | 103.3 | -1.8 | 112.6 | 34.3 ✗ | 1055 | 0.01 / 1.66 / 0.83 | measured |
| client render | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 9.1 | -0.1 | 13.0 | 60.0 | 4301 | 0.01 / 0.06 / 0.22 | extra |
| legacy auto | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 23.8 | — | 62.9 | 60.0 | 3 | 0.45 / 0.50 / 0.71 | extra |

<!-- generated: end combinations -->

**What the marks mean.** One glyph carries three different meanings, so read them apart:

- `✗` **collapse** — the cell was run to overload a tier and the tier fell over (every ×64 cell and
  every 1080p60 stream). The frame rate *is* the result, not a failure of the run;
- `✗` **gate parameter** — the plan declares a lower rate than the gate's 57 fps default, so the
  tool flags the row and not the system: the 1080p30 cell delivers exactly the 30 Hz it asked for;
- `—` **not measured** — the client presented no new frame at all, so there is no latency to report
  (Offload A/B at 1080p60);
- `≥` **a floor** — the cell had frames whose input had already aged out of the client's 10 s
  history, so they carry no latency sample and the median is the edge of the ruler (§4.4, §6). The
  marker and the count behind it (`environment.e2e_censored`) exist from the next session; the runs in
  this table predate them, which is why their 1080p60 rows print the number without the sign.

Three footnotes to the table above:

- **Offload D/E sits in the `none (real link)` block** because its plan is a chain and carries no
  baseline delay event. A 100 ms-injected variant is on the backlog so the row becomes comparable;
  until then compare it by tick rate, not by latency.
- **`client render` does not cross the X↔Y leg**, so the latency condition is not a variable for it —
  its state comes down the Y↔Z LAN. Measured both ways at 720p60 medium it reads **11.0 ms with the
  100 ms injection and 9.2 ms without**, the 1.8 ms being the input leg, so `tools/plans/design.json`
  **waives the injected condition for this placement** and requires its cells at the real-link
  condition instead. That is why its 1080p rows appear in the real-link block, not the 100 ms one.
- **`legacy auto` is a policy, not a placement** (‡): it moves the pipeline when a threshold is
  crossed, so a row describes the state it spent the window in — and in this session the three
  repeats ended in **different** states (one stayed on X with `x_fps` 59; two had fallen back,
  `x_fps` 0, with `mode_final` Y and X). The row is therefore an average over behaviours, which is
  exactly the point §4.6 makes with it: a fallback spends one window in two states.

## 2. Load sweeps

The two curves behind the `stress` column and the crossover finding. Same pixels, same bitrate,
same state — only the raster cost (or the client's share of it) changes.

<!-- generated: begin curves -->
**Render load — CPU rasterisation only: the renderer draws the same frame N times** (`render_overdraw`). This stresses the software renderer and nothing else; a GPU renderer would barely notice it, so the boundary below is a property of this implementation rather than of the placement.

| raster passes (×) | client render: Z render + present (ms) | client render: Z fps (1/s) | All Edge: Y render + encode (ms) | All Edge: Z fps (1/s) |
|---|---|---|---|---|
| ×2 | 2.2 | 60.0 | 5.6 | 60.0 |
| ×4 | 2.8 | 60.0 | 6.3 | 60.0 |
| ×8 | 3.8 | 60.0 | 7.6 | 60.0 |
| ×16 | 6.4 | 60.0 | 10.3 | 60.0 |
| ×32 | 11.4 | 60.0 | 15.6 | 59.5 |
| ×64 | 20.6 | 47.0 | 25.8 | 36.5 |

**Client load — only End Z's renderer is loaded** (`client_overdraw`, Y stays at ×1):

| client raster passes (×) | Z render + present (ms) | Z CPU (cores) | Z fps (1/s) | client render e2e p50 (ms) |
|---|---|---|---|---|
| ×4 | 2.8 | 0.26 | 60.0 | 8.9 |
| ×8 | 4.0 | 0.33 | 60.0 | 12.6 |
| ×12 | 5.2 | 0.39 | 60.0 | 12.4 |
| ×16 | 6.6 | 0.47 | 60.0 | 14.9 |
| ×32 | 11.5 | 0.72 | 60.0 | 15.6 |
| ×48 | 16.1 | 0.99 | 59.9 | 302.6 |
| ×64 | 20.5 | 1.00 | 47.0 | 7664.5 |

<!-- generated: end curves -->

## 3. Not in the grid

Two cells cannot be re-measured on the current build: the hardware-codec cell needs a different
encoder/decoder, and the calibrated fallback sets its thresholds through the environment. They are
kept in the repository and quoted from their own session. (The local floor used to be listed here
as a third; it now opens section 1 instead, because every remote row is read against it.)

<!-- generated: begin exceptions -->
| raster passes (×) | All Edge: e2e p50 (ms) | All Edge: Z fps (1/s) | client render: e2e p50 (ms) | client render: Z fps (1/s) | Z decoder |
|---|---|---|---|---|---|
| ×16 | 26.9 | 60.0 | 14.2 | 60.0 | `mixed: h264, h264_qsv` |
| ×32 | 80.8 | 46.8 | 15.4 | 60.0 | `h264` |
| ×64 | 112.9 | 30.3 | 2205.3 | 52.2 | `h264` |

| run | conditions | n (runs) | e2e p50 (ms) | Z fps (1/s) | why it is not a grid row |
|---|---|---|---|---|---|
| legacy fallback, calibrated | 720p60, medium, 200 ms for 15 s, pipeline moved to Y | 1 | 19.7 | 60.0 | the thresholds are environment settings, not a plan field |
| legacy fallback, calibrated | 720p60, medium, 200 ms for 15 s, pipeline stayed on X | 1 | 65.0 | 60.0 | the thresholds are environment settings, not a plan field |

<!-- generated: end exceptions -->

## 4. What the numbers say

**4.1 The crossing costs 140 ms; splitting the tasks across the two machines costs nothing.** On the
100 ms link: All Cloud 158.2 ms → Offload A/B 159.1 **(+0.6 %)** → All Edge 20.4 (−87.1 %) → client
render 11.0 ms (−93.0 %). The decisive step is the first to leave the **network leg** behind; moving
two of the five tasks from X to Y moves nothing at all, because both still cross it. Removing the
codec with the leg is what takes the rest (Y encode ~5 ms + Z decode ~4 ms, less ~1.5 ms of state
restore). In the previous session the same two WAN rows were 14.8 % apart — the rank of A/B against
All Cloud is not a stable finding, and the injected delay plus the link's own drift is.

**4.2 The ladder moves CPU; it does not remove it.** All Cloud puts 0.87 cores on X and 0.68 on
every client; All Edge puts 0.90 on Y and 0.68 on Z; client render needs **0.23 on Z and nothing
elsewhere**. A streamed frame costs ~1.6 cores *somewhere* whichever tier renders, because a codec is
always in the path. Drawing the frame on the client costs about a third of what decoding it costs —
that is the result in one line, and it is why the pattern needs the game code on the client.

**4.3 Drawing locally holds 60 fps to ×32; the streamed side falls first.** Client render costs
11.4 ms per frame at ×32 and still holds 60.0 fps; at ×64 it costs 20.6 ms and drops to 47.0.
All Edge — render **and** encode on one tier — holds ×32 at 15.6 ms / 59.5 fps but is the first to
break, at ×64: 25.8 ms / 36.5 fps. Streaming therefore does not rescue a game that is too heavy for
the client: the server has to render it too, plus an encode.

**4.4 Overload fails in two shapes, and 1080p60 shows a third.** At ×64 the video path loses frames
but keeps latency bounded (All Edge 36.5 fps, e2e 112.9 ms); the state path keeps its frame rate and
loses *synchrony* (client render 47.0 fps at 7,664.5 ms). The state path has no backpressure — the fix
is the rule the video path already follows, and it is recorded as future work. **1080p60 is the third
shape:** All Cloud delivers 4.1 fps with a 6.8 s median backlog (and 9.9 s at p90 — the measurement
saturates at the client's 10 s of input history, so the true backlog is larger than the number),
Offload A/B delivers 4.5 fps with **no latency sample at all** (the client never presented a frame),
and Offload D/E ticks through the chain at 6.5 fps. All three are marked ✗: they are evidence about
this encoder at this resolution, not latency rows.

**4.5 Streaming becomes the cheaper client at ≈ ×48.** With only Z's renderer loaded, its per-frame
cost rises 2.8 → 20.5 ms (×4 → ×64) for 0.26 → 1.00 cores, while the streamed path holds 60.0 fps at
0.90 cores on Y. The crossover is a **client render cost of ≈ 16 ms per frame**: at ×48 the client
path still shows 59.9 fps but starts queueing (302.6 ms), and at ×64 it collapses (7,664.5 ms) while
the stream is still smooth. The crossover is about one tier's per-frame cost, not about the network.

**4.6 A transient is filtered by placement, not by a fallback.** A 300 ms spike on the X↔Y leg costs
All Cloud **349.4 ms of p90 against its own 57.1 ms median** while All Edge (17.0 → 24.4), client
render (9.1 → 13.0) and the legacy row (23.8 → 62.9) barely move: the spike is not absorbed, it is
*not paid*, because those patterns have nothing on that leg. The legacy row shows what a fallback adds
instead: one window spent in two different states.

**4.7 A pixel crossing costs a tick rate.** Offload D/E is the only flow-controlled chain here:
159.2 ms e2e, but **6.7 fps**, because it runs at one tick per round trip. Quoting its latency
without the tick rate would make it look like the second-best placement; it is fourth.

**4.8 Hardware encoding does not move this pipeline, and the reason is measurable.** Rebuilding Y on
`h264_nvenc` (RTX 2070 SUPER) and sampling the card (`environment.codecs` names the encoder,
`environment.machine.y.gpu` counts it: encoder utilisation **0.0 %** under `libx264`, **18.8 %**
under NVENC, so the hardware was demonstrably running) leaves the encode stage at **4.1 ms against
5.0 ms at 720p60** (−18 %, end-to-end unchanged at 14 ms) and **12.2 ms against 12.1 ms at
1080p60** — no change at all. The stage is not the transform: `H264Encoder.encode_surface` converts
every frame on the CPU (`tobytes` → `VideoFrame.from_bytes` → `reformat(yuv420p)`), which measures
**8.1 ms at 1080p**, more than the GPU saves, and the frame still has to be uploaded. Hardware pays
only from a zero-copy path — render on the GPU and encode the texture — which a software renderer
cannot provide; under the ×16–×64 loads of §4.3 it was *worse*, because the upload and the NVENC
session then compete with the renderer for the same cores. The same cell also shows where 1080p60
really saturates: render 4.7 + encode 12.1 = **16.8 ms against a 16.7 ms frame budget**, a knife
edge, with the queue drifting 62–2,188 ms across repeats and End Z at 50–56 fps. Both arms ran with
End Z on Y's host, so this comparison is within-session and its absolutes are not comparable to the
laptop-Z sessions. **The cloud box was measured the same way** once X could be restarted with
`FYP_X_ENCODER=h264_nvenc` and name its own encoder (`docs/reports/x_nvenc/`): X encode 19.19 →
**18.24 ms** (5 %) with the GTX 1070 at **14.5–15.4 %**, still ~4 fps. End Z was degraded during that
arm (0.1–4.2 fps), so it is quoted for the encode stage only. Two different GPUs, on two
different machines, both change the stage by ~1 ms and neither moves the collapse — which is what
makes this a property of the code (8.1 ms of CPU-side conversion inside a ~19 ms stage) rather than
of one box.

**Decision: hardware encoding was not pursued further, and this report says why.** It was closed as a
line of work on 2026-12-07. The measured record, so the decision can be judged rather than taken on
trust:

| arm | what changed | what it bought |
|---|---|---|
| Y on `h264_nvenc`, 720p60 | encode 5.0 → **4.1 ms** (−18 %) | end-to-end unchanged at 14 ms — the stage was not the limit |
| Y on `h264_nvenc`, 1080p60 | encode 12.1 → **12.2 ms** (0 %) | the cell still delivers ~4 fps: no change to the collapse |
| X on `h264_nvenc`, 1080p60 | encode 19.19 → **18.24 ms** (−5 %) | still ~4 fps, GTX 1070 at 14.5–15.4 % |
| Z on `h264_qsv` (earlier, `hardware_codec/`) | hardware **decode** | **18 fps against software's 60**: PyAV copies every decoded frame back to system memory |

Three reasons, in order of weight:

1. **The gain is about one millisecond.** Of the ~19 ms stage at 1080p, **8.1 ms is the CPU-side
   `RGBA → yuv420p` conversion** and ~4 ms is the transform the GPU actually replaces — the
   accelerator attacks the smaller half and adds an upload.
2. **It does not touch the failure that matters.** The 1080p60 collapse is unchanged on both GPUs,
   and §4.9 identifies the removable term as the *resize*, not the codec: drawing at the delivery
   size took the same **software** encoder from 16.76 to 11.35 ms of work and from 52.9 to **60.1
   fps**, with no GPU involved at all.
3. **The version that would pay is a renderer rewrite.** Zero-copy needs the frame born on the GPU
   and handed to the encoder as a texture; PyAV cannot accept a user GPU texture for encoding, so it
   is C/Cython interop plus a new renderer — future work, not a flag.

**Correction to an earlier caveat.** The X-side arm was recorded as "End Z was degraded
(0.1–4.2 fps)". That now has a cause: the arm alternated 1080p60 and 720p60 runs and the client kept
a stale decoder across a resolution change (fixed 2026-12-07, `common/video.needs_resync`). The encode
figures stand; the client-side figures from that arm were never quoted.

**4.9 Why the irregular rows are irregular.** One test separates a capacity limit from
everything else: if a tier is capacity-bound, its measured frame rate equals **1 / (its own
per-frame work)**. It does for the ×64 cells and fails by an order of magnitude everywhere the
streams collapse.

| cell | per-frame work (tier) | implied capacity | measured | measured / capacity | reading |
|---|---|---|---|---|---|
| All Edge ×64 | 25.8 ms | 38.8 fps | 36.5 | **0.94** | capacity |
| client render ×64 | 20.6 ms | 48.5 fps | 47.0 | **0.97** | capacity |
| All Edge 1080p60 | 16.8 ms | 59.5 fps | 52.9 | 0.89 | capacity, on the knife edge |
| All Cloud 1080p60 | 25.6 ms | 39.1 fps | 4.1 | **0.10** | **stall** |
| Offload A/B 1080p60 | 25.6 ms | 39.0 fps | 0.2–19.9 | 0.01–0.51 | **stall** |
| Offload D/E 1080p60 | 12.7 ms | 78.9 fps | 6.5 | **0.08** | **flow control** |
| All Edge 1080p30 | 13.1 ms | 76.3 fps | 30.0 | 0.39 | declared 30 Hz |

The machine's own load says the same thing from the other side. All Cloud at 1080p60 delivers **4 fps
with Y at 4.1–4.4 % busy** and X at 1.79 of 12 cores — a processor that is 96 % idle cannot be the
reason a stream sits ten times below its own capacity. The ×64 cells are the opposite case and still
are not "the CPU is full": All Edge at ×64 is capacity-bound while using **1.03 of 16 cores**,
because the per-frame chain — render → convert → encode — is **serial**, one frame deep. That is why
more cores cannot help, and why the only real remedies are shortening the chain or removing frames.

What that chain costs at 1080p60, and who can remove each term:

| term | cost | removable by |
|---|---|---|
| render (blits + 1280×720 → 1920×1080 upscale, 5.4 ms of it `smoothscale`) | 4.7–6.4 ms | rendering at the delivery size |
| `RGBA → yuv420p` conversion (`tobytes` → `from_bytes` → `reformat`) | **8.1 ms** | an RGB-native codec, or zero-copy |
| H.264 transform (libx264 ultrafast) | ~4 ms | NVENC |
| host → device upload | 1–2 ms | zero-copy only |

This is the whole of §4.8 in one line: **a GPU codec replaces the smallest term and adds the last
one** — measured 12.1 → 12.2 ms at 1080p60 with the accelerator demonstrably running. Two cheaper
levers follow from the same table, and **the first is now measured** (`docs/reports/native_render/`,
`FYP_RENDER_NATIVE=1`): drawing the scene at the delivery size instead of upscaling it takes Y's
per-frame work at 1080p60 from **16.76 to 11.35 ms** (render 4.67 → 1.22, encode 12.09 → 10.12) and
turns a bimodal cell — 75.8 ms to 1,637.5 ms across three repeats, 52.9 fps median — into one that
holds **60.1 fps at 89.5–93.0 ms in all three**. The second lever, an RGB-native codec, was tried and **does not work**:
skipping the `RGBA → yuv420p` reformat entirely (`libx264rgb` fed `rgb24` rows) measures 10.21 →
9.85 ms, 3 %, because the encoder then does the RGB→YUV conversion inside itself - somebody has to,
and the cost is intrinsic to rendering in RGB and encoding in YUV (`docs/reports/native_render/`).
Only a YUV-native renderer or a zero-copy GPU path removes it, and both are renderer projects.

## 5. Conclusion

**Placement is the dominant variable, and each step removes something different.** Moving the
pipeline off the cloud box removes a network leg (−87 % of the latency); removing the codec removes
the encode and the decode, and with them the tier that saturates first. Neither is free: a streamed
frame costs ~1.6 cores somewhere whichever tier renders, while client render costs 0.23 cores on the
client and nothing on the other two tiers — and the price is that the client needs the game code,
the authoritative state, and a backpressure rule this implementation does not yet have. What the 1080p60 cells add is the
ceiling: above ~720p60 the codec saturates the tier that owns it, and no placement on this rig
rescues it.

## 6. Boundaries

- **One link, one session.** X↔Y was injected at 100 ms; the `none` block used the real link, which
  drifts (63–165 ms across days). The Y↔Z LAN hop drifts too (5–6 ms in one session, 10–14 in
  another) and moves every edge-side absolute value by several ms — `docs/test_history.md` records
  the comparison.
- **`rtt` is measured in-band, so it is queue-inclusive.** The probe shares the socket with the
  video, so when seconds of frames are queued the ping queues behind them: it reads **5.7 s**
  (All Cloud 1080p60) and **13.9 s** (Offload A/B 1080p60) while the Y↔Z hop stays at 3.7 ms. It is
  also why two healthy rows show `e2e` 10–12 ms *below* their own `rtt`. Wherever a stream is
  saturated, read this column as a queue depth, not as a network round trip. The
  fact is recorded per run from the next session (`environment.rtt_method`), so the
  caveat travels with the data instead of living only here.
- **Latency saturates at the client's 10 s input window.** Z keeps `Z_INPUT_HZ × 10` input
  timestamps; a frame whose input has aged out is never paired with it and **no sample is written**.
  The 6.8 s median and 9.9 s p90 of All Cloud 1080p60 are therefore a floor, and the 1080p60 penalty
  in this report is understated rather than overstated.
- **Z is on the LAN.** A remote client adds a leg this matrix does not have — and client render,
  which sends state rather than pixels, is exactly the pattern whose ranking would change.
- **One game, one seed**, 2D sprites: the boundary in §4.3 is a boundary of this renderer.
- **A software renderer and a CPU codec.** Every figure comes from pygame software rasterisation
  plus `libx264`/`h264`; the accelerator sits at **0.0 %** unless a tier is rebuilt on NVENC (§4.8).
  The load axis is therefore **CPU rasterisation only** — a GPU renderer would barely notice ×64 —
  so the capacity boundary is a property of this implementation, not of the placement. §4.8 is not a
  verdict on GPU-accelerated pipelines, where the frame is born on the GPU and the encode is nearly
  free; it is a verdict on bolting a GPU codec onto a software renderer.
- **60 Hz ceiling.** A cell at 60.0 fps has unknown headroom; only the stage costs say how much.
- **What else ran on the machines** is recorded only from 2026-12-05 (`environment.machine`: busy %, RAM and the busiest three processes per tier); from 2026-12-07 it also names each tier's codec (`environment.codecs`) and, where the host has an NVIDIA card, the GPU's utilisation, encoder/decoder counters and memory (`environment.machine.*.gpu`). The earlier cells cannot be backfilled, and one of them - All Cloud at x32, 40.1 fps against 58.9 with identical stage costs - is exactly the case that field explains.
- **Coverage.** The grid design defines 5 placements × 2 video settings × 3 load levels × 2 latency
  conditions = **54 runnable combinations**; this table carries the subset that was measured. Of the
  42 grid plans written, **11 ran** (`grid_tier1`; `grid_rest` never fired), and four real-link cells had
  no plan until 2026-12-07. Nothing here depends on a cell that was not measured — the unmeasured ones
  are spike and stress variants at 1080p60 plus heavy-load 1080p60, and `docs/test_history.md` keeps
  them as extensions rather than gaps.
- **Small n.** 2–7 runs per combination; a difference smaller than the recorded range is not
  claimed as an ordering.

## 7. Where the evidence is

| what | where |
|---|---|
| the runs themselves | `docs/reports/session_20261206/runs/<id>/` (`.json`, `.csv`, `.png`) |
| the hardware arms of §4.8 | `docs/reports/hardware_1080p/` (README, both tables, 12 runs) |
| the session manifests | `docs/reports/session_20261206/manifest_*.json` |
| every run behind every median | `tools/results_sheet.py --full` → `docs/reports/session_20261206/sheets.md` |
| what was measured before, and why it changed | `docs/test_history.md` |
| how to re-measure | `tools/rerun_all.ps1`, `tools/archive_dataset.ps1` |

