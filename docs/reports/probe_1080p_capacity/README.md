# The 1080p60 collapse, measured: it is the frame send, not the box

Four probe runs, 2026-12-07 20:53–21:03, All Cloud, medium, the three real
machines (X = lab i7-8700 over Tailscale, Y = home Ryzen, Z = i5-1135G7 laptop).
Same plan in every run except the one variable in the table, so each row is a
controlled comparison against the archived grid cell (6,554 ms, 4.1 fps).

| run | variable | e2e p50 | X fps | frame | carried | **`x_send_wait` p50** |
|---|---|---|---|---|---|---|
| `20261207-205321` | **1080p30** (the design's own default) | **201.4 ms** | **30.0** | 12.1 KB | 2.84 Mbit/s | **0.1 ms** |
| `20261207-205503` | 1080p60, 100 ms injected | 7,079 ms | 4.0 | 7.9 KB | 0.25 Mbit/s | **242.2 ms** |
| `20261207-205914` | 1080p60, **no injected delay** | 6,003 ms | 3.0 | 7.9 KB | 0.19 Mbit/s | **238.2 ms** |
| `20261207-210213` | 1080p60, **2 Mbps cap** | 5,955 ms | 4.0 | **4.0 KB** | 0.13 Mbit/s | **238.6 ms** |

`x_send_wait` is `x_server`'s own timer around each frame write (lock plus
socket send), added in `db0eb93`.

## What the four runs establish

1. **The design's own configuration works.** All Cloud at 1080p30 — X streaming
   every second tick, exactly what `9c9ea12` (2026-11-16) set as the default
   before `0cc7c48` changed it nine minutes later — gives **30.0 fps at 201 ms**
   with X idle at 12.9 %. Halving the rate does not halve the quality; it makes
   the cell healthy.
2. **The 4 fps is a socket write that waits.** X's encode is 19.2 ms in every
   row; the frame write is 0.1 ms at 30 fps and **242 ms at 60 fps**. 1/0.242 s =
   4.1 fps, which is the frame rate. The collapse is not a stage, it is the wait.
3. **The injected delay is not the cause.** With the shaper removed entirely the
   cell is still 3.0 fps at 238 ms.
4. **Bandwidth is not the cause.** Capping the bitrate at 2 Mbps halves the
   frame (7.9 → 4.0 KB) and the run carries **0.13 Mbit/s** — a twentieth of what
   the healthy 1080p30 cell carries — yet X still blocks 239 ms.
5. **Frame size is not the cause.** The healthy 1080p30 cell sends *larger*
   frames (12.1 KB) than the broken 1080p60 one (7.9 KB).
6. **CPU is not the cause.** X 12.9–18.0 %, Y 0.08–0.15 cores, Z 0.22–0.7 cores.

So the trigger is the **message rate** (60 sends/s stalls, 30/s does not), with a
fixed ~240 ms cost per send, independent of payload and of the injected delay.
Both ends are idle while it happens, `TCP_NODELAY` is set by `websockets` 15.0.1
on both sockets, and Y's reader is a separate task that only enqueues
(`down.put`), so the wait is inside X's `send()` itself.

## What is still unmeasured

`x_send_wait` brackets the whole call, so it cannot yet say whether the 242 ms is
the **lock** (another task holding it) or the **socket write** (the peer's window
closed). Splitting the timer into `lock_wait` and `send` proper — four lines in
`x_server.send`, one X restart — settles it, and a matching `y_stream.forward_ms`
timer on Y says whether the peer is slow to read or the wire is.

Until then the defensible statement is the one the four runs support: **at
1080p60 the cloud path spends 242 ms per frame waiting to write, on a box that is
80 % idle and a link carrying 0.25 Mbit/s; at 1080p30 the same path writes in
0.1 ms and holds 30 fps.**

## The peer and the path are not the problem (20261207-210910)

The same cell re-run with Y-side timers (`y_forward`, added this run) and a ping
to X at the same moment:

| measurement | value |
|---|---|
| `x_send_wait` p50 (X blocks writing a frame) | **237.7 ms** |
| `y_forward.down` handler p50 / max (Y accepting it) | **0.0 / 0.6 ms** |
| `y_forward.down` queue wait p50 | 5.2 ms |
| `y_forward.up` handler p50 | 0.1 ms |
| `ping 100.110.89.20` while measured | **28 ms avg, 0 % loss** |
| reported `rtt` | 6,161 ms |

So Y accepts every message immediately and the network path answers in 28 ms,
while X still spends 237 ms inside the call that writes one frame and the
reported round trip reads 6.2 s. **The 6.2 s is X's own queue, not the wire**,
and the peer is idle-waiting.

That leaves exactly two candidates inside X's `send()`: the lock (another
coroutine holding it while it writes) or the socket write itself. The build
committed after this run splits the timer into `lock_p50` and `p50`, so a single
X restart separates them.

## It is the lock, not the write (20261207-212432)

One more All Cloud 1080p60 medium cell, this time with the timer split inside
`x_server.send` (`lock` wait and socket write measured apart):

| measurement | value |
|---|---|
| `e2e` p50 | 7,433 ms |
| X / Z fps | 4.0 / 3.8 |
| `x_encode` | 19.2 ms |
| **`x_send_wait.lock_p50`** | **241.8 ms** |
| **`x_send_wait.p50`** (the write itself) | **0.0 ms** (max 464.9) |
| `y_forward.down` handler | 0.0 ms (max 0.5) |

So the frame is **not** blocked on the socket: the write returns immediately and
the 242 ms is spent waiting for the shared send lock. With Y's handler at 0.0 ms,
the path answering in 28 ms, a 2 Mbps cap changing nothing and 1080p30 running at
0.1 ms, the wait is inside X's own task scheduling - frames and per-tick state
replies share one `asyncio.Lock`, and something is holding it.

The instrumentation that answers *who* is in the build: `send_wait_ms` now reports
`{frame: {...}, json: {...}}` separately and `out_queue` records how deep the
encoded-frame queue got. A large `out_queue.max` means frames pile up behind the
state replies; slow `json` writes mean the socket buffer is the blocker.

## Measurement conditions (deliberate, not accidental)

An always-on text chat client runs on Y during every run in this dataset
(`Discord.exe`, ~1.9 cores of 16, visible in `machine.y.top`). That is accepted as
the realistic case: the study is about a home/edge machine that is also a desk
machine. Two things are **excluded** because they would change the quantity being
measured: voice/video/screen share (1-4 Mbit/s on the same uplink as the 2.8-3.8
Mbit/s video stream) and anything running on Z (its 9-12 ms decode is the control
that proves the client is not the limit).
