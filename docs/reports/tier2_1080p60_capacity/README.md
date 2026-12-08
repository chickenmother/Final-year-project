# Tier 2 - 1080p60 at capacity

30 runs, 2026-12-07 19:21-19:54, the same campaign as tier 1 but at **1080p60**
with the 100 ms injected leg: five placements x two loads (heavy, stress) x three
tries. Everything is medium/100 ms unless a plan name says otherwise.

| placement | heavy | stress |
|---|---|---|
| All Cloud | **8,620 ms** (7,865-8,874) | **10,149 ms** (9,870-10,294) |
| Offload A/B | not measured (3 runs) | **9,887 ms** (9,675-10,099) |
| All Edge | 381 ms (245-1,117) | **94 ms** (94-98) |
| Offload C | **180 ms** (177-191) | **181 ms** (179-186) |
| client render | **11.0 ms** (10.8-11.4) | 567 ms (522-577) |

At 1080p60 the two cloud placements are still the only ones that collapse, and
they collapse by two orders of magnitude against the same game on the same box:
All Cloud 8.6 s against client render 11 ms. The tier-2 result is not a new
mechanism, it is the tier-1 mechanism surviving a 2.25x pixel increase.

## The 4 fps is not the hardware

The All Cloud 1080p60 cell was read stage by stage on the i7-8700:

| measurement | value |
|---|---|
| sim + hit | 0.06 + 0.01 ms |
| render | 6.4 ms |
| encode | 19.2 ms |
| work per frame | **25.6 ms = 39 fps of capacity** |
| machine busy | **18.4 % of 12 cores** |
| frame / wire rate | 8 KB / 0.26 Mbit/s |
| X<->Z round trip | **10,632 ms** |

The box delivers 4 fps while using a fifth of itself, with 39 fps of measured
capacity, on a pipe carrying a quarter of a megabit. It is waiting on something,
not computing, and the wait is in the frame send: `x_server` now records
`send_wait_ms` (lock + socket write per frame, n/p50/max) and Y writes it into
`environment.x_send_wait`. That counter is the remaining measurement for the
"under investigation" line in the session report.

Two results that look contradictory are the same thing seen from different
sides: All Cloud at **720p60** is 158 ms at 60 fps (the codec fits the frame
budget at 720p), and `local_bench` on one machine with no network and no codec is
0.92 ms. Neither contradicts the 1080p60 collapse.
