# Local-on-Z floor (baseline)

The same game running entirely on one machine with **no network**, measured with
`tools/local_bench.py` (same `Game`, seed, workload, input pattern and render size as the networked
runs, and the same WS3.4.1 "safe player" overlay so the match cannot end early).

**Why it exists:** it is the reference point that makes the other numbers interpretable. Instead of
"All Edge is 30 ms", the report can say **"All Edge costs +30 ms over local play; the cloud pattern
costs +187 ms"** — each network leg's price becomes visible.

## Measured

| host | mode | ticks/s | e2e p50 | p90 | report |
|---|---|---|---|---|---|
| home PC (`chicken-mother`) | windowed | 58.9 | 0.94 ms | 1.21 ms | `20261201-112721` |
| home PC (`chicken-mother`) | headless | 59.0 | 0.92 ms | 1.10 ms | `20261201-112700` |
| **laptop Z** (`pc23-148d`) | windowed | **58.7** | **0.84 ms** | 0.99 ms | `20261201-151554` |

Windowed and headless differ by ~0.02 ms because render (≈0.6 ms) dominates: the local frame is
`step ≈0.09 ms + render ≈0.60 ms + present ≈0.20 ms`. **The client laptop's floor is slightly *lower*
than the home PC's (0.84 vs 0.94 ms)** — so nothing downstream can be blamed on a slow client.

## The ladder (`comparison_floor.md`, per-report)

Same workload (medium), 720p, seed 12345, `strafe`. Campaign v2 rows are medians of 5 with 100 ms
injected on X↔Y; client-render is the median of 2 on the same link:

| point | what it pays | e2e p50 | over the floor |
|---|---|---|---|
| **local on Z (laptop)** | nothing — the floor | **0.84 ms** | — |
| Client render (state Y→Z, **no codec**) | one LAN hop + JSON + a 0.7 ms render | **9.30 ms** | **+8.46 ms** |
| **All Edge** (Y renders + encodes) | the Y→Z hop + encode + decode | **19.70 ms** | **+18.86 ms** |
| **All Cloud** | the Y→Z hop + the X↔Y WAN leg + codec | **178.65 ms** | **+177.81 ms** |

Read the ladder as a price list: **the game itself is 0.5 % of the All Cloud number**; the LAN hop plus
codec costs ≈19 ms (All Edge); deleting the codec takes 10.4 ms of that back (client render); the WAN
leg costs the remaining ≈159 ms.

## Run it on any machine

```powershell
.\venv\Scripts\python.exe tools\local_bench.py --workload medium --duration 20 [--headless]
```
It prints the report id and writes `logs/reports/<id>/`. **The plan name now includes the host and the
windowed/headless mode**, so floors from different machines cannot silently aggregate into one row
(they did before: all three runs shared the name `local floor (medium, 1280x720, strafe)`).
Copy the folder into `runs/` and rebuild the table with
`tools\compare_reports.py --ids <ids> --out docs\reports\local_floor\comparison_floor.md`.

## Caveats

1. **Headless is a lower bound** — it skips a real present/compositor cost. Quote windowed runs.
2. The bench caps itself at 60 Hz like the real tick rate; if a machine cannot hold it, `ticks/s`
   and `z_fps` fall below 60 and the validity gate flags the row — that is the finding ("this
   client cannot host the game at this workload"), not a failed run.
3. Nothing here is networked: `rtt`/`rtt_zy` are 0 by definition, so the `rtt 0` gate is skipped for
   `placement: local` (the frame-rate gate still applies).
4. `FYP_LOCAL_RAW=1` removes the safe overlay, i.e. a normal match where the player can die — useful
   to see how long a real session lasts, not for a measurement.
