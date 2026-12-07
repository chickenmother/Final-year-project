# Resolution switching — the frozen-window defect, and its fix

A defect found on 2026-12-07: after a run at one resolution, the next run at another presented
**nothing** (`z_fps 0.2`, `y_fps 0`, `drops 1`, `queue_max 31`) while the server believed it was
streaming. The client re-created its decoder only when the *source tag* changed (`x` or `y`), never
when the frame **size** did, so it kept a stale context across a resolution change.

Fixed in `common/video.needs_resync` + `z_client.py`: when a decoded frame's size differs from the
previous one, the client resets the decoder, clears the source tag and requests a keyframe — the same
path a source change already took.

## The verification: the same sequence that broke, both directions

All Edge, medium, 100 ms injected, alternating 1920×1080 and 1280×720 in one session (round-robin, so
every run after the first is a transition):

| run | video | Y fps | Z fps | e2e p50 | drops | queue max |
|---|---|---|---|---|---|---|
| `191109` | 1920×1080 | 60.0 | **59.7** | 695.2 ms | 0 | 1 |
| `191218` | 1280×720 ← **transition** | 60.0 | **60.0** | 17.0 ms | 0 | 1 |
| `191327` | 1920×1080 ← **transition** | 60.0 | **60.2** | 107.2 ms | 0 | 1 |
| `191435` | 1280×720 ← **transition** | 60.0 | **60.0** | 21.8 ms | 0 | 1 |

Against the broken behaviour on the same sequence an hour earlier: `z_fps 0.2`, `y_fps 0`, `drops 1`,
`queue_max 31`. Every run here is gate-valid, forwards every frame it produces (`y_fps = 60.0`), and
never fills the client queue.

Two side observations worth keeping:

- **1080p60 on the edge is bimodal even when healthy** — 695 ms on one run, 107 ms on another, at
  59.7/60.2 fps. That is the queue settling differently on a cell whose per-frame work is 16.8 ms
  against a 16.7 ms budget, not a client fault.
- The resync costs one keyframe interval on the transition run and nothing afterwards.

## It also fills a hole in the matrix

`All Edge | 1920x1080 @ 60 Hz | medium | 100 ms` was the cell stranded by the old tier slice (it is
priority #12 of the grid and tier 1 stopped at 11). Two of these runs are that cell, so the dataset is
pooled into the results table as well as kept as the fix's evidence.
