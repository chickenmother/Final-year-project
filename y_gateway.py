"""EDGE Y (laptop A): sequencer + fallback renderer + latency monitor + mode switch + dashboard backend."""
import asyncio, collections, csv, io, json, os, struct, sys, time
from websockets.exceptions import ConnectionClosed
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from common import config as C
from common import graph as graph_mod
from common import pipeline as P
from common import report as report_mod
from common.net import lan_ip, quiet_handshake_errors
from common.pipeline import Chain, ChannelStats
from common.placement import (
    PlacementError,
    TaskStats,
    CLIENT_TIER,
    client_render as placement_client_render,
    describe as describe_placement,
    edge_pipeline,
    merge_metrics,
    pattern_table,
    remote_ab as placement_remote_ab,
    render_tier,
    validate as validate_placement,
)
from common.testplan import (MODE_OVERRIDE, PlanError, TestPlan, video_payload,
                             parse_size as _parse_size,
                             stream_every as _stream_every)
from common.resources import ResourceSampler   # WS5 G: per-tier CPU/RSS
from common.machine import MachineSampler     # WS6: what else shared the machine
from common.build import commit as build_commit   # WS6: which commit this process is
from common.win import hires_timer
hires_timer()
Y_RESOURCES = ResourceSampler()
Y_MACHINE = MachineSampler()   # whole-machine load + the busiest programs
quiet_handshake_errors()
from game.simulation import Game
from game.settings import SAFE_TEST_CONFIG      # WS3.4.1 overlay, shared with the bench
try:
    from common.video import H264Encoder
except ImportError:                      # PyAV not installed: JPEG fallback
    H264Encoder = None

TICK = 1 / C.TICK_RATE
CLIENT_RENDER_PATTERN = "client_render"    # WS5: D/E on End Z, no encoder
# A run left paused cannot advance its elapsed time, so it can never finish on
# its own; after this long it is finished anyway so an unattended campaign can
# never wedge (observed: a forgotten pause stalled 26 of 30 cells).
PAUSE_LIMIT_S = float(os.environ.get("FYP_PAUSE_LIMIT", "300"))
game = Game()
state = {"mode": "X", "rtt": 0.0, "rtt_zy": 0.0, "lag": 0, "delay_ms": 0,
         "e2e": 0.0, "tick": 0, "linked": False, "playing": False,
         "paused": False, "mode_override": None, "test": None,
         "z_stats": {}, "x_stats": {}, "x_video": {}, "x_fps": 0.0, "y_fps": 0.0,
         "placement": {}, "placement_pattern": "legacy", "placement_applied": False,
         "x_placement": {}, "task_stats": {}, "offload": {}, "remote_ab": False,
         "edge_only": False, "leaderboard": [], "reports": [],
         "chain": {}, "chain_crossings": 0, "chain_desc": "",
         "channels": {}, "x_channels": {}, "stalls": 0,
         "x_build": "", "x_chain": None, "chain_warning": "",
         "y_video": {}}
inp = {"keys": "", "seq": 0, "latch": False}
zs = {}                # Z connection -> frame queue + capability slot
last_fwd, bad, good_since = 0, 0, None
paused = False
up = down = None
log_f = log_w = None
y_encoder = None       # H.264 encoder for the EDGE Y fallback stream
last_caps = None       # last H.264 capability advertised to X
last_stream = None     # last "X video on/off" advertised to X
y_force_key = False    # force an IDR on the next EDGE Y frame
x_frame_times = collections.deque()     # X frames received (for x_fps)
y_frame_times = collections.deque()     # frames broadcast by Y (for y_fps)
y_frame_sizes = collections.deque()     # (time, bytes) of Y's pixel frames
test_runner = None
task_stats = TaskStats()               # per-task timings measured on Y (WS3.1)
# WS6: what happened to the stream Y sends to End Z. A client queue that fills is
# cleared and asks X for an IDR, so a collapse can be a drop loop rather than a slow
# stage - and until now nothing counted it.
stream_stats = {"drops": 0, "queue_max": 0, "idr": 0}
offload = {"n": 0, "bytes": 0, "kb_s": 0.0, "total": 0}   # WS3.2 state upload
offload_window = collections.deque()   # (t, bytes) over the last second
edge_over_sent = False                 # WS3.3: Y owns the game-over event
lb_pending = {}                        # ws -> timeout task for a pending L request
Y_BUILD = "ws3.5"                      # advertised by {"t":"version"}
# WS3.4.1: a measurement must not end early, so tests overlay a safe player on
# Z's own config (FYP_TEST_SAFE=0 restores the raw match tuning).  Bot *bullets*
# are the damage source during a normal match, so they are zeroed as well.
SAFE_TESTS = os.environ.get("FYP_TEST_SAFE", "1") != "0"
# SAFE_TEST_CONFIG is imported from game.settings (WS3.4.1) at the top, so the
# local bench and Y apply exactly the same overlay.
# WS3.5: custom placements run as a stage chain.  Pixels cross D->E as JPEG
# unless FYP_PIXELS_RAW=1 asks for RGBA bytes (2.8 MB per 720p frame).
chain = None                             # common.pipeline.Chain or None
# True while a test-start handshake is outstanding: Y stops sending frames so
# the control message cannot sit behind a stream backlog on Z's socket (WS5).
stream_hold = False
chain_stats = ChannelStats()             # crossings/stalls/stage timings
# WS3.5 flow control: one chain tick in flight at a time, so the returning
# snapshot can never roll back local progress (see common.pipeline.FlowGate).
chain_gate = P.FlowGate()
chain_ticks = collections.deque(maxlen=120)   # (monotonic, tick) for tick/s
PIXELS_RAW = os.environ.get("FYP_PIXELS_RAW", "0") == "1"
CHAIN_TIMEOUT = os.environ.get("FYP_CHAIN_TIMEOUT")
# WS2.3 extension: the size/fps actually in force on Y.  Every render call and
# the stream gating read this, so a runtime change keeps frames and encoder in
# agreement (C.Y_SIZE alone cannot express "960x540 until the panel says so").
y_video = {"size": tuple(C.Y_SIZE), "fps": C.Y_FPS,
           "stream_every": C.Y_STREAM_EVERY, "bitrate": C.Y_BITRATE,
           "gop": C.Y_GOP, "intra_refresh": False}


def _y_size():
    """Render size in force on Y."""
    return tuple(y_video["size"])


def count_offload(nbytes):
    """Track the state upload rate Y pays for Offload A/B (WS3.2)."""
    now = time.monotonic()
    offload_window.append((now, int(nbytes)))
    while offload_window and offload_window[0][0] < now - 1.0:
        offload_window.popleft()
    sent = sum(size for _, size in offload_window)
    offload["n"] = len(offload_window)
    offload["bytes"] = sent
    offload["total"] += int(nbytes)
    offload["kb_s"] = round(sent / 1024, 1)
    state["offload"] = dict(offload)
REPORT_DIR = os.path.join("logs", "reports")



class DelayLine:                       # simulated one-way network delay, order preserving
    """fn is the current sink (xws.send / on_x_msg). While it is None the line
    is disconnected and messages are dropped instead of piling up."""
    def __init__(self, name=""):
        self.name = name
        self.q, self.fn, self.delay = asyncio.Queue(), None, 0.0
        # WS6: how long a message waited in this line and how long the sink took.
        # Timer on X says the frame write blocks; this says whether the peer was
        # slow to read it or the wire was.
        self.forward = collections.deque(maxlen=1200)
    def put(self, d):
        """Queue a message; False when it was dropped (link down or backlog).

        WS3.5 uses the return value to count stalls instead of failing a run.
        """
        if self.fn is None or self.q.qsize() > 2000:
            return False
        self.q.put_nowait((time.monotonic() + self.delay, d))
        return True
    def clear(self):
        while not self.q.empty():
            self.q.get_nowait()
    async def run(self):
        while True:
            t, d = await self.q.get()
            t_got = time.monotonic()
            w = t - t_got
            if w > 0:
                await asyncio.sleep(w)
            fn = self.fn
            if fn is None:
                continue
            t_fn = time.monotonic()
            try:
                await fn(d)
            except (ConnectionClosed, OSError):
                pass
            self.forward.append(((t_fn - t_got) * 1000,
                                 (time.monotonic() - t_fn) * 1000))

    def forward_summary(self):
        """``{n, wait_p50, fn_p50, fn_max}`` in ms for the messages seen so far."""
        if not self.forward:
            return None
        waits = sorted(x[0] for x in self.forward)
        calls = sorted(x[1] for x in self.forward)
        n = len(calls)
        return {"n": n, "wait_p50": round(waits[n // 2], 1),
                "fn_p50": round(calls[n // 2], 1), "fn_max": round(calls[-1], 1)}


def broadcast(data, keyframe=True):
    """Queue a frame for each Z.

    JPEG frames are independent, so keyframe=True clears the queue and keeps
    only the newest frame. H.264 frames are queued as a GOP so a P-frame is
    never sent without the keyframe it depends on.
    """
    global y_force_key
    y_frame_times.append(time.monotonic())
    if isinstance(data, (bytes, bytearray)) and data[:1] in (b"x", b"y", b"X", b"Y"):
        # WS5: only pixel frames count towards the achieved bitrate; the state
        # and control messages that share this queue are JSON.
        y_frame_sizes.append((time.monotonic(), len(data)))
    dropped = False
    for slot in zs.values():
        q = slot["queue"]
        if keyframe:
            q.clear()
        q.append(data)
        if len(q) > stream_stats["queue_max"]:
            stream_stats["queue_max"] = len(q)
        if len(q) > 30:                 # ~1 s at 30 fps; wait for the next keyframe
            q.clear()
            stream_stats["drops"] += 1
            dropped = True
        slot["ev"].set()
    if dropped and isinstance(data, (bytes, bytearray)):
        # A queue overflow is a real application-level drop: recover with an IDR
        # instead of waiting for the next scheduled GOP keyframe.
        if data[:1] == b"x" and up is not None and up.fn is not None:
            stream_stats["idr"] += 1
            up.put(json.dumps({"t": "need_idr"}))
        elif data[:1] == b"y":
            y_force_key = True


def all_h264():
    """True only when every connected Z advertised H.264 support."""
    return bool(zs) and all(slot["h264"] for slot in zs.values())


def send_caps():
    """Tell X whether it may send H.264 instead of JPEG."""
    global last_caps
    caps = all_h264()
    if up is not None and up.fn is not None and caps != last_caps:
        last_caps = caps
        up.put(json.dumps({"t": "caps", "h264": caps}))
        print(f"X stream codec: {'H.264' if caps else 'JPEG'}")


def send_stream():
    """Tell X to pause/resume video while Y is (or is not) in fallback."""
    global last_stream
    on = state["mode"] == "X"
    if up is not None and up.fn is not None and on != last_stream:
        last_stream = on
        up.put(json.dumps({"t": "stream", "on": on}))
        print(f"[{time.strftime('%X')}] X video: "
              f"{'streaming' if on else 'paused (EDGE Y)'}")


def set_stream_hold(hold):
    """Pause/resume Y's own frame stream (WS5 start-handshake guard)."""
    global stream_hold
    hold = bool(hold)
    if hold != stream_hold:
        stream_hold = hold
        print(f"[{time.strftime('%X')}] Y stream: "
              f"{'held (start handshake)' if hold else 'resumed'}")


def stream_allowed():
    """Whether Y may broadcast frames right now (WS5).

    Two holds: an outstanding start handshake (``stream_hold``), and "a test
    session is loaded but no test is running".  The second one matters because
    between runs Y would otherwise stream 1080p at 60 fps to a client that
    decodes it at ~21 ms, so the backlog grows while idle and the next
    ``cmd: start`` never gets through ("End Z did not start the match").
    """
    if stream_hold:
        return False
    if chain is not None and chain.owner("D") == CLIENT_TIER:
        return False        # WS5 client_render: Z draws the state, not frames
    runner = test_runner
    # "idle" = no test has run yet, so ordinary play streams normally.  Between
    # runs (finished/error/paused/starting) the client has nothing to show.
    if runner is not None and runner.phase in ("starting", "paused",
                                               "finished", "error"):
        return False
    return True


def send_x_control(payload):
    """Send one control message to Cloud X; False when the link is down (WS2.3)."""
    if up is None or up.fn is None:
        return False
    up.put(json.dumps(payload))
    return True


async def _lb_timeout(ws):
    """Answer a leaderboard request that X never answered (WS3.4 guard)."""
    try:
        await asyncio.sleep(2.5)
    except asyncio.CancelledError:
        return
    if lb_pending.pop(ws, None) is None:
        return
    try:
        await ws.send(json.dumps({"t": "leaderboard", "rows": [],
                                  "error": "L did not answer within 2.5 s "
                                           "(is Cloud X running the current "
                                           "build?)"}))
    except (ConnectionClosed, OSError):
        pass


def submit_score():
    """WS3.4: L is pinned to X, so Y routes the finished match's score there."""
    name = os.environ.get("FYP_PLAYER", "player")
    placement = ""
    source = "manual"
    if test_runner is not None and test_runner.plan is not None:
        placement = test_runner.plan.placement
        source = "test"
    entry = {"name": name, "score": int(game.score),
             "deaths": int(game.deaths), "workload": game.workload.name,
             "seed": game.seed, "placement": placement, "source": source}
    if send_x_control({"t": "task", "id": "L", "op": "submit", "entry": entry}):
        print(f"[{time.strftime('%X')}] L submit: {entry['score']} "
              f"({entry['workload']}, {source})")
    else:
        print(f"[{time.strftime('%X')}] L submit skipped: Cloud X is not linked")



async def z_sender(ws, slot, lock):
    try:
        while True:
            await slot["ev"].wait()
            slot["ev"].clear()
            while slot["ctl"]:             # test/control messages jump the frame queue
                data = slot["ctl"].popleft()
                async with lock:
                    await ws.send(data)
            while slot["queue"]:
                data = slot["queue"].popleft()
                async with lock:           # frames and pong replies share the socket
                    await ws.send(data)
    except (ConnectionClosed, OSError):
        pass


def update_mode():
    global bad, good_since, y_force_key
    override = state.get("mode_override")
    if override in ("X", "Y"):
        if state["mode"] != override:
            state["mode"] = override
            bad, good_since = 0, None
            if override == "Y":
                y_force_key = True      # first edge frame must be an IDR
            print(f"[{time.strftime('%X')}] MODE OVERRIDE -> {override}")
            send_stream()
        return
    r = state["rtt"]
    if state["mode"] == "X":
        bad = bad + 1 if r > C.HIGH_MS else 0
        if bad >= C.BAD_COUNT:
            state["mode"], bad, good_since = "Y", 0, None
            y_force_key = True          # the first EDGE Y frame must be an IDR
            print(f"[{time.strftime('%X')}] SWITCH X -> Y (rtt={r:.0f} ms)")
            send_stream()               # stop the cloud video: nobody displays it
    else:
        if r < C.LOW_MS:
            good_since = good_since or time.monotonic()
            if time.monotonic() - good_since > C.RECOVER_S:
                state["mode"], bad = "X", 0
                print(f"[{time.strftime('%X')}] SWITCH Y -> X (rtt={r:.0f} ms)")
                send_stream()           # resume the cloud video
        else:
            good_since = None


async def on_x_msg(msg):               # message from X, AFTER the simulated downlink delay
    global last_fwd
    if isinstance(msg, bytes):
        parsed = P.parse_pixels(msg) if chain is not None else None
        if parsed is not None:
            # WS3.5: D on X, E here — run the encoder on the received pixels.
            tick, seq, fmt, size, snapshot, data = parsed
            chain_stats.set_pixel_format(fmt)
            if snapshot is not None:
                game.restore(snapshot, effects=False)
            state["tick"] = game.tick
            state["game"] = game_summary()
            apply_stage("E", "", seq, {"surface": None}, (fmt, size, data))
            return
        # X frames already carry their source byte: JPEG is 'X', H.264 is 'x'.
        src = msg[0:1]
        if src == b"x":                 # x | key | tick | seq | payload
            tick = struct.unpack("!I", msg[2:6])[0]
            key = bool(msg[1])
        elif src == b"X":               # X | tick | seq | payload
            tick = struct.unpack("!I", msg[1:5])[0]
            key = True
        else:
            return                      # unknown marker: ignore rather than mis-parse
        if chain is not None and chain.owner("D") == CLIENT_TIER:
            return                      # WS5 client_render: Z draws state, not pixels
        state["lag"] = game.tick - tick
        x_frame_times.append(time.monotonic())
        if state["mode"] == "X" and tick > last_fwd:
            last_fwd = tick
            broadcast(msg, keyframe=key)
    else:
        m = json.loads(msg)
        if m["t"] == "stage" and chain is not None:
            # WS3.5: X forwarded the tick to a stage that lives here.
            try:
                stage, tick, seq, keys, snapshot = P.parse_stage(m)
            except P.PipelineError as exc:
                print(f"bad stage message: {exc}")
                return
            run_chain(stage, keys, seq, snapshot)
        elif m["t"] == "final":
            # WS3.5: the chain finished elsewhere; keep our copy current.
            if m.get("s") is not None:
                game.restore(m["s"], effects=False)
                state["tick"] = game.tick
                state["game"] = game_summary()
                chain_stats.mirror(len(msg))
            chain_gate.done()            # the tick E ran elsewhere is complete
        elif m["t"] == "pong":
            rtt = (time.monotonic() - m["ts"]) * 1000
            state["rtt"] = 0.7 * state["rtt"] + 0.3 * rtt if state["rtt"] else rtt
            update_mode()
        elif m["t"] == "need_snap":
            up.put(json.dumps({"t": "snap", "s": game.snapshot(),
                               "config": game.config}))
        elif m["t"] == "game_over":
            state["playing"] = False
            broadcast(json.dumps(m), keyframe=True)
            print(f"game over: score={m.get('score')}")
            submit_score()
            if test_runner is not None:
                test_runner.on_game_over()
        elif m["t"] == "task_result" and m.get("id") == "L":
            # WS3.4: L lives on X; forward the answer to Z's U view.
            for waiter in list(lb_pending):
                task = lb_pending.pop(waiter, None)
                if task is not None:
                    task.cancel()
            if m.get("ok"):
                state["leaderboard"] = m.get("rows") or []
                broadcast(json.dumps({"t": "leaderboard",
                                      "rows": state["leaderboard"],
                                      "count": m.get("count", len(state["leaderboard"]))}))
            else:
                broadcast(json.dumps({"t": "leaderboard", "rows": [],
                                      "error": m.get("error") or "L error"}))
                print(f"L error: {m.get('error')}")
        elif m["t"] == "x_stats":
            # WS2.3: 1 Hz encoder summary from Cloud X.
            encoder = {key: value for key, value in m.items()
                       if key not in ("t", "chain")}
            if encoder:
                state["x_stats"] = encoder
            if m.get("chain") is not None:
                state["x_channels"] = m["chain"]      # WS3.5 counters from X
        elif m["t"] == "video_ok":
            state["x_video"] = {key: value for key, value in m.items()
                                if key != "t"}
            if test_runner is not None:
                test_runner.on_video_ok(state["x_video"])
            # A new stream rate must be announced to Z, or its gap detector
            # reads the new stride as dropped frames.  A chain stays irregular.
            stride = m.get("stream_every")
            if stride is not None:
                send_to_z(P.stride_message("x", 0 if chain is not None
                                           else int(stride)))
            print(f"[{time.strftime('%X')}] X video applied: "
                  f"{state['x_video'].get('size')} GOP "
                  f"{state['x_video'].get('gop')}, "
                  f"intra-refresh={state['x_video'].get('intra_refresh')}")
        elif m["t"] == "stopped":
            print(f"[{time.strftime('%X')}] X stopped by request")
        elif m["t"] == "placement_ok":
            # WS3.1: Cloud X confirms the tasks Y's router gave it.
            state["x_placement"] = dict(m.get("tasks") or {})
            state["placement_applied"] = True
            state["x_build"] = str(m.get("x") or "")
            state["x_chain"] = bool(m.get("custom"))
            # A pre-WS3.5 X accepts the table but keeps its preset path, so the
            # chain would silently run on one tier (checked before a WAN run).
            state["chain_warning"] = P.chain_warning(chain, m)
            if state["chain_warning"]:
                print(f"[{time.strftime('%X')}] WARNING: "
                      f"{state['chain_warning']}")
            print(f"[{time.strftime('%X')}] X tasks: "
                  f"{', '.join(state['x_placement'])}" +
                  (f" (build {state['x_build']})" if state["x_build"] else ""))
        elif m["t"] == "error" and m.get("command") == "placement":
            state["placement_applied"] = False
            print(f"[{time.strftime('%X')}] placement rejected by X: "
                  f"{m.get('message')}")


async def tick_loop():
    global y_encoder, paused, y_force_key, edge_over_sent
    nxt = time.monotonic()
    next_res = 0.0
    while True:
        nxt += TICK
        if not state["playing"] or paused:
            await asyncio.sleep(TICK)
            nxt = time.monotonic()
            continue
        if time.monotonic() >= next_res:            # WS5 G: panel view of Y's CPU
            next_res = time.monotonic() + 1.0
            view = Y_RESOURCES.sample()
            state["cpu_y"], state["rss_y"] = view.get("cpu_avg"), view.get("rss_mb")
        keys = inp["keys"]
        if inp["latch"] and " " not in keys:
            keys += " "                # a short tap between two ticks is not lost
        inp["latch"] = False
        seq = inp["seq"]
        if chain is not None:
            # WS3.5: a custom placement runs as a stage chain (see run_chain).
            chain_tick(keys, seq)
            now = time.monotonic()
            if nxt < now - 0.2:
                nxt = now
            await asyncio.sleep(max(0, nxt - now))
            continue
        # WS3.2: Y always runs A+B then C (same code as X), so the fallback copy
        # stays valid. For Offload A/B the post-A/B state is shipped to X
        # between the two phases, which is exactly the cost being measured.
        t_sim = time.perf_counter()
        game.step_ab(keys)
        task_stats.add("sim", (time.perf_counter() - t_sim) * 1000, "Y")
        if state.get("remote_ab"):
            payload = json.dumps({"t": "state", "tick": game.tick, "seq": seq,
                                  "keys": keys, "s": game.snapshot()})
            count_offload(len(payload))
            up.put(payload)
        t_hit = time.perf_counter()
        game.step_c()
        task_stats.add("hit", (time.perf_counter() - t_hit) * 1000, "Y")
        state["tick"] = game.tick
        state["game"] = {
            "hp": max(0, game.player.hp),
            "max_hp": game.player.max_hp,
            "bots": len(game.bots),
            "obstacles": len(game.obstacles),
            "bullets": len(game.bullets),
            "score": game.score,
            "deaths": game.deaths,
            "tick": game.tick,
            "workload": game.workload.name,
        }
        if state.get("edge_only"):
            # All Edge: X owns only L, so there is no frame pipeline to feed.
            if game.game_over and not edge_over_sent:
                edge_over_sent = True
                state["playing"] = False
                broadcast(json.dumps({"t": "game_over", "score": game.score,
                                      "deaths": game.deaths}), keyframe=True)
                print(f"game over (edge): score={game.score}")
                submit_score()
                if test_runner is not None:
                    test_runner.on_game_over()
        else:
            up.put(json.dumps({"t": "in", "tick": game.tick, "keys": keys,
                               "seq": seq}))
        if (state["mode"] == "Y" and stream_allowed()
                and game.tick % y_video["stream_every"] == 0):
            if y_encoder is not None and all_h264():
                try:
                    if y_force_key:
                        y_encoder.force_keyframe()
                        y_force_key = False
                    t_render = time.perf_counter()
                    frame = game.render_surface(_y_size(), smooth=False)
                    t_encode = time.perf_counter()
                    packets = y_encoder.encode_surface(frame)
                    task_stats.add("render", (t_encode - t_render) * 1000, "Y")
                    task_stats.add("encode",
                                   (time.perf_counter() - t_encode) * 1000, "Y")
                    for payload, key in packets:
                        # Lowercase 'y' marks H.264; byte 1 is the keyframe flag.
                        broadcast(b"y" + bytes([1 if key else 0])
                                  + struct.pack("!II", game.tick, seq) + payload,
                                  keyframe=key)
                except Exception as exc:          # keep the tier alive
                    print(f"H.264 encode failed ({exc!r}); falling back to JPEG")
                    y_encoder = None
                    broadcast(b"Y" + struct.pack("!II", game.tick, seq)
                              + game.render(_y_size(), C.Y_QUALITY, smooth=False),
                              keyframe=True)
            else:
                broadcast(b"Y" + struct.pack("!II", game.tick, seq)
                          + game.render(_y_size(), C.Y_QUALITY, smooth=False),
                          keyframe=True)
        now = time.monotonic()
        if nxt < now - 0.2:
            nxt = now                  # fell far behind: don't try to catch up
        await asyncio.sleep(max(0, nxt - now))


async def ping_loop():
    while True:
        now = time.monotonic()
        if up is not None and up.fn is not None:
            up.put(json.dumps({"t": "ping", "ts": now}))
        state["x_fps"] = window_fps(x_frame_times, now)
        state["y_fps"] = window_fps(y_frame_times, now)
        state["y_frame_kb"] = window_frame_kb(y_frame_sizes, now)
        refresh_task_stats()
        if test_runner is not None:
            try:
                test_runner.tick(now)
            except Exception as exc:
                print(f"[{time.strftime('%X')}] test_runner.tick error: {exc!r}")
        log_w.writerow([round(time.time(), 3), state["mode"], round(state["rtt"], 1),
                        state["delay_ms"], round(state["e2e"], 1),
                        round(state["rtt_zy"], 1), int(state["linked"])])
        log_f.flush()
        await asyncio.sleep(0.2)


def set_delay(ms):
    """Set the injected X<->Y RTT delay (0..400 ms)."""
    state["delay_ms"] = max(0.0, min(400.0, float(ms)))
    if up is not None and down is not None:
        up.delay = down.delay = state["delay_ms"] / 2000   # one-way = RTT / 2


def window_fps(times, now):
    while times and times[0] < now - 1.0:
        times.popleft()
    return float(len(times))


def window_frame_kb(sizes, now):
    """Mean size of the pixel frames broadcast in the last second (KB).

    WS5: the report used to quote only the *configured* bitrate (2 Mbps for Y),
    while the bandwidth comparison needs what the encoder actually produced -
    the number the panel has always shown.
    """
    while sizes and sizes[0][0] < now - 1.0:
        sizes.popleft()
    if not sizes:
        return 0.0
    return round(sum(n for _, n in sizes) / len(sizes) / 1024, 1)


def refresh_task_stats():
    """Merge Y's per-task timings with X's p50s and the measured hops (WS3.1)."""
    state["task_stats"] = merge_metrics(task_stats.snapshot(),
                                        state.get("x_stats"),
                                        state.get("rtt"),
                                        state.get("rtt_zy"))
    if chain is not None:
        # WS3.5: crossings, bytes and stalls for the live panel + report.
        snap = chain_stats.snapshot()
        snap["state"] = chain.tasks
        snap["crossings"] = len(chain.crossings)
        snap["stream_tier"] = chain.stream_tier
        state["channels"] = snap
        state["stalls"] = snap["stalls"]
        state["chain_ticks_s"] = chain_tick_rate()
        state["chain_timeouts"] = chain_gate.timeouts
        state["chain_inflight"] = chain_gate.busy


def send_to_z(data):
    """Queue a control message for every connected Z (bypasses frame batching)."""
    count = 0
    for slot in list(zs.values()):
        slot["ctl"].append(data)
        slot["ev"].set()
        count += 1
    return count


# ---------------------------------------------------------------------------
# WS3.5: custom stage chain on EDGE Y.
#
# A tick starts at the tier that owns A.  Each tier runs the longest local run
# of stages (``Chain.local_run``) and forwards at a crossing; D and E on
# different tiers ship rendered pixels (``p`` binary) instead of JSON state.
# The three presets keep their old, separately tested paths.
# ---------------------------------------------------------------------------
def chain_tick(keys, seq):
    """One tick of a custom placement, starting at A's owner.

    Only one tick may be in flight: the other tier still owes the return of the
    previous one, and stepping A meanwhile would be rolled back by it (the
    signature was a tick that goes backwards in the report).
    """
    if CHAIN_TIMEOUT:
        chain_gate.timeout = float(CHAIN_TIMEOUT)
    else:
        chain_gate.timeout = P.chain_timeout(state.get("rtt"))
    verdict = chain_gate.begin(game.tick + 1, time.monotonic())
    if verdict == P.FlowGate.SKIP:
        return False
    if verdict == P.FlowGate.TIMEOUT:
        print(f"[{time.strftime('%X')}] chain: no answer for "
              f"{chain_gate.timeout:.2f}s; resuming ({chain_gate.timeouts} "
              f"timeout(s) so far)")
        chain_gate.begin(game.tick + 1, time.monotonic())
    chain_ticks.append((time.monotonic(), game.tick))
    entry = chain.first()
    if entry["tier"] == "Y":
        run_chain("A", keys, seq)
    else:
        payload = P.stage_message("A", game.tick + 1, seq, keys)
        chain_stats.crossing(P.STATE, len(payload))
        if up is None or not up.put(payload):
            chain_stats.stall(game.tick + 1)
            chain_gate.done()                # nothing will come back
    return True


def chain_tick_rate():
    """Ticks per second over the last second of chain ticks (for the panel)."""
    if len(chain_ticks) < 2:
        return None
    now = time.monotonic()
    recent = [item for item in chain_ticks if item[0] >= now - 2.0]
    if len(recent) < 2:
        return None
    (t0, k0), (t1, k1) = recent[0], recent[-1]
    span = t1 - t0
    return round((k1 - k0) / span, 1) if span > 0 else None


def run_chain(stage, keys="", seq=0, snapshot=None, pixels=None):
    """Run Y's slice of the chain from ``stage``; returns True if it was ours."""
    run, forward = chain.local_run(stage, "Y")
    if not run:
        return False                     # another tier owns this stage
    if snapshot is not None:
        game.restore(snapshot, effects=False)
    frame = {"surface": None}
    for name in run:
        apply_stage(name, keys, seq, frame, pixels)
        if name == "E":
            pixels = None                # consumed by the local encoder
    state["tick"] = game.tick
    state["game"] = game_summary()
    if game.game_over and not edge_over_sent:
        on_chain_game_over()
    if forward is not None:
        forward_chain(forward, keys, seq, frame)
    else:
        chain_gate.done()                # this tier ran E: the tick is complete
    return True


def apply_stage(name, keys, seq, frame, pixels=None):
    """Run one stage on Y and record its cost (WS3.5)."""
    t0 = time.perf_counter()
    if name == "A":
        game.step_a(keys)
    elif name == "B":
        game.step_b()
    elif name == "C":
        game.step_c()
    elif name == "D":
        frame["surface"] = game.render_surface(_y_size(), smooth=False)
    elif name == "E":
        stream_frame(seq, frame, pixels)
    chain_stats.stage(name, (time.perf_counter() - t0) * 1000)
    if name in ("A", "B"):
        task_stats.add("sim", (time.perf_counter() - t0) * 1000, "Y")
    elif name == "C":
        task_stats.add("hit", (time.perf_counter() - t0) * 1000, "Y")
    elif name == "D":
        task_stats.add("render", (time.perf_counter() - t0) * 1000, "Y")


def forward_chain(forward, keys, seq, frame):
    """Ship the tick onward: client state, pixels for D->E, or JSON state."""
    if chain.owner(forward) == CLIENT_TIER:
        # WS5 client_render: D (and therefore E) run on Z, so this is the end of
        # the chain.  The client restores the snapshot and draws it at the size
        # the plan asks for, so nothing is encoded and nothing comes back - the
        # flow gate is released here rather than by a returning tier.
        payload = P.client_state_message(game.tick, seq, _y_size(),
                                        game.snapshot())
        chain_stats.crossing(P.STATE, len(payload))
        if not send_to_z(payload):
            chain_stats.stall(game.tick)
        chain_gate.done()
        return
    if forward == "E":
        data, fmt, size = offload_pixels(frame)
        payload = P.pixels_message(game.tick, seq, fmt, size,
                                   game.snapshot(), data)
    else:
        payload = P.stage_message(forward, game.tick, seq, keys,
                                  game.snapshot())
    chain_stats.crossing(P.PIXELS if forward == "E" else P.STATE, len(payload))
    if up is None or not up.put(payload):
        chain_stats.stall(game.tick)


def offload_pixels(frame):
    """Pixels for the D->E crossing: ``(bytes, fmt, size)``.

    JPEG keeps the link at 40-90 KB per frame; ``FYP_PIXELS_RAW=1`` sends the
    RGBA surface instead (lossless, ~2.8 MB at 720p) to show the stall cliff.
    """
    if PIXELS_RAW and frame.get("surface") is not None:
        import pygame
        surface = frame["surface"]
        fmt = P.pixel_format(raw=True)
        chain_stats.set_pixel_format(fmt)
        return pygame.image.tobytes(surface, "RGBA"), fmt, surface.get_size()
    fmt = P.pixel_format(quality=C.Y_QUALITY)
    chain_stats.set_pixel_format(fmt)
    return (game.render(_y_size(), C.Y_QUALITY, smooth=False), fmt, _y_size())


def pixels_image(pixels):
    """Decode a D->E pixel payload into a PIL image for the H.264 encoder."""
    from PIL import Image
    fmt, size, data = pixels
    if fmt == "raw":
        return Image.frombytes("RGBA", (int(size[0]), int(size[1])),
                              data).convert("RGB")
    return Image.open(io.BytesIO(data)).convert("RGB")


def stream_frame(seq, frame, pixels=None):
    """E on Y: encode the tick (H.264 when every Z can decode) and broadcast.

    ``frame["surface"]`` is set when D also ran here; otherwise ``pixels`` is
    the (fmt, size, bytes) payload received from the tier that rendered.

    The WS2.3.1 stream stride applies here too: a chain's E stage runs every
    tick, so without this check ``FYP_VIDEO_FPS`` (or a plan's ``y_video``) would
    be recorded as if applied while the wire still carried 60 fps.
    """
    global y_force_key, y_encoder
    every = max(1, int(y_video.get("stream_every") or 1))
    if not stream_allowed():
        return                           # handshake outstanding / between tests
    if every > 1 and game.tick % every:
        return                           # stride: this tick is not displayed
    tick = game.tick
    surface = frame.get("surface")
    if y_encoder is not None and all_h264() and (surface is not None or pixels):
        try:
            if y_force_key:
                y_encoder.force_keyframe()
                y_force_key = False
            t_enc = time.perf_counter()
            if surface is not None:
                packets = y_encoder.encode_surface(surface)
            else:
                packets = y_encoder.encode(pixels_image(pixels))
            ms = (time.perf_counter() - t_enc) * 1000
            task_stats.add("encode", ms, "Y")
            chain_stats.encoded(ms)
            for payload, key in packets:
                # Lowercase 'y' marks H.264; byte 1 is the keyframe flag.
                broadcast(b"y" + bytes([1 if key else 0])
                          + struct.pack("!II", tick, seq) + payload,
                          keyframe=key)
            return
        except Exception as exc:          # keep the tier alive
            print(f"H.264 encode failed ({exc!r}); falling back to JPEG")
            y_encoder = None
    if pixels is not None and len(pixels) == 3 and pixels[0] != "raw":
        jpeg = pixels[2]                  # already JPEG: only re-framed here
    else:
        jpeg = game.render(_y_size(), C.Y_QUALITY, smooth=False)
    chain_stats.encoded()
    broadcast(b"Y" + struct.pack("!II", tick, seq) + jpeg, keyframe=True)


def video_override():
    """Campaign-wide video setting from the environment, or ``{}``.

    ``FYP_VIDEO_SIZE=1280x720`` / ``FYP_VIDEO_FPS=30`` pin one setting for every
    run, so a frozen matrix does not depend on remembering to edit each plan.
    Values are validated exactly like a plan's ``x_video``/``y_video`` block.
    """
    out = {}
    size = os.environ.get("FYP_VIDEO_SIZE", "").strip()
    fps = os.environ.get("FYP_VIDEO_FPS", "").strip()
    if size:
        width, height = _parse_size(size, "FYP_VIDEO_SIZE")
        out["size"] = [width, height]
    if fps:
        try:
            out["fps"] = int(fps)
        except ValueError:
            raise PlanError("FYP_VIDEO_FPS must be an integer") from None
        out["stream_every"] = _stream_every(out["fps"])
    return out


async def apply_y_video(block):
    """Rebuild Y's encoder for a runtime/plan video setting (WS2.3 extension).

    ``block`` has the plan's shape (size/fps/bitrate/gop/intra_refresh); a
    missing key keeps the value in force.  Returns the applied dict, which is
    also stored in ``y_video`` so every render/gating site sees it, or
    ``{"error": ...}`` when the rebuild cannot happen.
    """
    global y_encoder, y_force_key
    try:
        size = tuple(int(v) for v in (block.get("size") or y_video["size"]))
        fps = int(block.get("fps") or y_video["fps"])
        gop = int(block.get("gop") or y_video["gop"])
        bitrate = int(block.get("bitrate") or y_video["bitrate"])
        stream_every = _stream_every(fps)
    except (TypeError, ValueError, PlanError) as exc:
        return {"error": f"bad video settings: {exc}"}
    if H264Encoder is None:
        return {"error": "PyAV is unavailable; Y is streaming JPEG"}

    def build():
        return H264Encoder(size, fps, bitrate, gop, encoder=C.Y_ENCODER)

    try:
        new = await asyncio.to_thread(build)
    except Exception as exc:                  # keep the old encoder alive
        print(f"[{time.strftime('%X')}] Y video: rebuild failed ({exc!r})")
        return {"error": f"Y encoder rebuild failed: {exc}"}
    old, y_encoder = y_encoder, new
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    y_video.update(size=(size[0], size[1]), fps=fps, stream_every=stream_every,
                   bitrate=bitrate, gop=gop)
    state["y_video"] = dict(y_video)
    y_force_key = True                        # the size change needs an IDR
    for slot in zs.values():
        slot["queue"].clear()
    # Z must know the new stride or its gap detector reads frames as losses.
    send_to_z(P.stride_message("y", 0 if chain is not None else stream_every))
    print(f"[{time.strftime('%X')}] Y video: {new.name} "
          f"{size[0]}x{size[1]} @ {fps} fps (every {stream_every} tick(s)), "
          f"{bitrate} bps, GOP {gop}")
    return dict(y_video)


def on_chain_game_over():
    """The custom chain finished the match: broadcast once and stop."""
    global edge_over_sent
    edge_over_sent = True
    state["playing"] = False
    broadcast(json.dumps({"t": "game_over", "score": game.score,
                          "deaths": game.deaths}), keyframe=True)
    print(f"game over (chain): score={game.score}")
    submit_score()
    if test_runner is not None:
        test_runner.on_game_over()


def game_summary():
    """Dashboard/panel view of the last executed tick."""
    return {
        "hp": max(0, game.player.hp),
        "max_hp": game.player.max_hp,
        "bots": len(game.bots),
        "obstacles": len(game.obstacles),
        "bullets": len(game.bullets),
        "score": game.score,
        "deaths": game.deaths,
        "tick": game.tick,
        "workload": game.workload.name,
    }


class TestRunner:
    """One measurement run: plan clock, timeline events, samples and report."""

    def __init__(self, directory):
        self.directory = directory
        self.plan = None
        self.phase = "idle"
        self.started_at = None
        self.started_mono = None
        self.measure_start = None
        self.finished_at = None
        self.finished_elapsed = 0.0
        self.report_id = None
        self.report_paths = None
        self.samples = []
        self.events = []
        self.applied = set()
        self.pause_started = None
        self.paused_total = 0.0
        self.last_sample = 0.0
        self.error = ""
        self.hold_actions = []
        self.reason = ""
        self.video_requested = None      # WS2.3: presets sent to Cloud X
        self.video_applied = None        # ... and what X confirmed
        self.video_applied_y = None      # WS2.3 extension: Y's own settings
        # WS5: start handshake bookkeeping (payload + re-send guard)
        self.start_payload = None
        self.start_sent = None
        self.start_retries = 0

    def _mode_override(self):
        """Render tier: the placement's D tier when it is not legacy (WS3.1).

        WS3.5: a custom chain streams from E's tier, which is not D's tier when
        the pixels channel splits them; ``on_game_start`` re-applies this, so it
        must not fall back to D.
        """
        plan = self.plan
        if plan is None:
            return None
        table = plan.placement_table()
        if table is not None and plan.mode == "auto":
            if plan.placement == "custom":
                return Chain(table).stream_tier
            return render_tier(table)
        return plan.mode_override()

    # -- status ---------------------------------------------------------
    def _elapsed(self):
        if self.measure_start is None:
            return 0.0
        if self.phase == "finished":
            return max(0.0, self.finished_elapsed)
        if self.phase == "paused" and self.pause_started is not None:
            # Frozen while paused. Without this the bar kept advancing during a
            # pause and then jumped *backwards* on resume, because resume() adds
            # the held time to measure_start (the panel read the growing value).
            # Keyed off `phase`, not a `self.paused` attribute - that name does
            # not exist and using it raised on every start ack (WS5 G bug).
            return max(0.0, self.pause_started - self.measure_start)
        return max(0.0, time.monotonic() - self.measure_start)

    def snapshot(self):
        now = time.monotonic()
        plan = self.plan
        elapsed = self._elapsed()
        warmup_left = 0.0
        if self.phase == "warmup" and self.measure_start is not None:
            warmup_left = max(0.0, self.measure_start - now)
        next_event = None
        if plan is not None:
            for index, event in enumerate(plan.sorted_events()):
                if index not in self.applied:
                    next_event = {"at_s": round(event.at_s, 2),
                                  "kind": event.kind,
                                  "value": event.value(),
                                  "label": event.label()}
                    break
        duration = plan.duration_s if plan else 0.0
        return {
            "state": self.phase,
            "name": plan.name if plan else "",
            "warmup_s": plan.warmup_s if plan else 0.0,
            "duration_s": duration,
            "elapsed_s": round(0.0 if self.phase == "warmup" else elapsed, 2),
            "warmup_left_s": round(warmup_left, 2),
            "remaining_s": round(max(0.0, duration - elapsed), 2),
            "progress": round(min(1.0, elapsed / duration), 3) if duration else 0.0,
            "mode": state.get("mode"),
            "mode_override": state.get("mode_override"),
            "pattern": plan.input_pattern if plan else "",
            "video_preset": plan.video_preset if plan else "",
            "next_event": next_event,
            "events": list(self.events),
            "report_id": self.report_id,
            "error": self.error,
        }

    def set_plan(self, raw):
        plan = TestPlan.from_dict(raw or {})
        if self.phase in ("starting", "warmup", "running", "paused"):
            raise PlanError("a test is already running")
        self.plan = plan
        state["test"] = self.snapshot()
        return plan

    # -- lifecycle ------------------------------------------------------
    async def start(self, raw):
        global paused, chain, chain_stats
        plan = TestPlan.from_dict(raw or {})
        if self.phase in ("starting", "warmup", "running", "paused"):
            raise PlanError("a test is already running")
        if not zs:
            raise PlanError("no End Z is connected")
        self.plan = plan
        self.phase = "starting"
        self.error = ""
        self.samples = []
        self.events = []
        self.applied = set()
        self.hold_actions = []
        self.pause_started = None
        self.paused_total = 0.0
        self.last_sample = 0.0
        self.finished_elapsed = 0.0
        self.started_at = time.time()
        self.started_mono = time.monotonic()
        self.measure_start = None
        self.finished_at = None
        self.reason = ""
        self.report_paths = None
        self.report_id = report_mod.new_id()
        paused = False
        offload_window.clear()
        offload.update(n=0, bytes=0, kb_s=0.0, total=0)
        state["offload"] = dict(offload)
        state["paused"] = False
        state["mode_override"] = self._mode_override()
        set_delay(0)
        update_mode()
        send_stream()
        # WS2.3: apply the preset and subscribe to X encoder stats. Both need
        # the X link; without it the preset is recorded in the report only.
        self.video_requested = plan.video_command()
        self.video_applied = None
        self.video_applied_y = None
        if state.get("linked"):
            if self.video_requested is not None:
                send_x_control(self.video_requested)
                print(f"[{time.strftime('%X')}] test: X video preset "
                      f"{plan.video_preset}")
            send_x_control({"t": "stats", "on": True})
        else:
            print(f"[{time.strftime('%X')}] test: Cloud X not linked; "
                  f"video preset {plan.video_preset} recorded only")
        # WS2.3 extension: explicit per-tier size/fps from the plan, with the
        # campaign-wide override (FYP_VIDEO_SIZE/FPS) taking precedence.  Y
        # rebuilds its own encoder here; X gets a command and confirms video_ok.
        frozen = video_override()
        if frozen:
            print(f"[{time.strftime('%X')}] test: frozen video {frozen}")
        y_block = {**plan.y_video, **frozen}
        x_block = {**plan.x_video, **frozen}
        if y_block:
            applied = await apply_y_video(y_block)
            if applied.get("error"):
                print(f"[{time.strftime('%X')}] test: Y video not applied: "
                      f"{applied['error']}")
            else:
                self.video_applied_y = dict(applied)
        if x_block:
            if send_x_control({"t": "video", **x_block}):
                print(f"[{time.strftime('%X')}] test: X video requested "
                      f"{x_block.get('size')} @ {x_block.get('fps')}")
            else:
                print(f"[{time.strftime('%X')}] test: X video not applied "
                      f"(Cloud X is not linked)")
        # WS3.1: apply the plan's task placement and tell X which tasks it owns.
        table = plan.placement_table()
        state["placement"] = table or {}
        state["placement_pattern"] = plan.placement
        state["placement_applied"] = False
        state["chain_warning"] = ""        # WS3.5: cleared per run
        chain_gate.reset()                 # WS3.5: no permit leaks between runs
        chain_ticks.clear()
        state["edge_only"] = edge_pipeline(table)
        # A/B on Y alone does not mean "ship the state up": with the whole
        # pipeline on Y (All Edge) X is idle, so there is nothing to upload.
        state["remote_ab"] = placement_remote_ab(table) and not state["edge_only"]
        # WS3.5: a custom table runs through the stage chain, not the presets.
        # WS5: client_render is a stage chain too - its D/E live on Z, which the
        # preset paths do not model at all.
        custom = plan.placement in ("custom", CLIENT_RENDER_PATTERN) and table is not None
        chain = Chain(table) if custom else None
        chain_stats = ChannelStats()
        # WS5 G: the channel counters are filled live only while a chain runs, so
        # a preset run after one reported the leftover bytes/stalls of the chain
        # that ran before it (an All Cloud row claimed 21.8 kB per state message it
        # never sent). Clear them for every run.
        state["channels"] = {}
        state["x_channels"] = {}
        state["stalls"] = 0
        state["chain_ticks_s"] = None
        state["chain_inflight"] = False
        if custom:
            state["edge_only"] = False      # the chain decides who steps/streams
            state["remote_ab"] = False
            state["chain"] = chain.pattern
            state["chain_crossings"] = len(chain.crossings)
            state["chain_desc"] = chain.describe()
            print(f"[{time.strftime('%X')}] test: "
                  f"{'client_render' if placement_client_render(table) else 'custom'} "
                  f"chain {chain.describe()}")
        else:
            state["chain"] = {}
            state["chain_crossings"] = 0
            state["chain_desc"] = ""
        # Z must not ask for an IDR on every gap once a chain runs at an
        # irregular cadence (WS3.5 encoder-tick fix); 0 means "any stride".
        send_to_z(P.stride_message("x", 0 if custom else C.X_STREAM_EVERY))
        send_to_z(P.stride_message("y", 0 if custom else C.Y_STREAM_EVERY))
        if table is None:
            print(f"[{time.strftime('%X')}] test: placement legacy "
                  f"(whole-pipeline)")
        elif state.get("linked"):
            tasks = dict(table)
            if placement_client_render(table):
                # A Cloud X on an older build cannot parse a "Z" owner, and the
                # only thing X needs to know is that A-E are not its own: with
                # every stage on Y it stops encoding and idles (which is what
                # client_render means for X).  The real table stays in Y's state
                # and in the report.
                tasks = {stage: ("X" if stage == "L" else "Y")
                         for stage in ("A", "B", "C", "D", "E", "L")}
            control = {"t": "placement", "tasks": tasks}
            if custom:
                control["custom"] = True
            send_x_control(control)
            print(f"[{time.strftime('%X')}] test: placement {plan.placement} "
                  f"({describe_placement(table)})")
        else:
            print(f"[{time.strftime('%X')}] test: Cloud X not linked; "
                  f"placement {plan.placement} recorded only")
        # A placement run must render where the pattern says; otherwise the
        # legacy RTT fallback would move D to Y and invalidate the measurement.
        if table is not None and plan.mode == "auto":
            state["mode_override"] = (chain.stream_tier if custom
                                      else render_tier(table))
            update_mode()
            send_stream()
            print(f"[{time.strftime('%X')}] test: rendering pinned to "
                  f"{state['mode_override']} by the placement")
        payload = {"t": "test", "cmd": "start", "workload": plan.workload,
                   "seed": plan.seed, "pattern": plan.input_pattern,
                   "plan": plan.name}
        if SAFE_TESTS:
            payload["safe"] = SAFE_TEST_CONFIG      # WS3.4.1: HP 1000, no damage
        # WS5 G: per-tier CPU must average over the run, not the process
        # lifetime (a long-lived Y diluted a 60 s run to 0.6 %), so every tier
        # re-bases its sampler here, before the start is sent.
        Y_RESOURCES.reset()
        Y_MACHINE.reset()        # WS6: the machine's own load, per run
        stream_stats.update(drops=0, queue_max=0, idr=0)   # WS6: per-run stream record
        for line in (up, down):                             # WS6: per-run forward records
            line.forward.clear()
        state["cpu_y"] = 0.0
        # WS5 G: clear the per-run caches. A tier that reports nothing during a
        # run (X in All Edge stops stepping *and* streaming) used to leave the
        # PREVIOUS run's numbers in the report: an All Edge row claimed cpu_x
        # 94 % and x_encode 6.7 ms, which were the All Cloud row's values, and
        # task_stats kept stale hit/render/encode samples for the same reason.
        state["x_stats"] = {}
        state["z_stats"] = {}
        state["task_stats"] = {}
        state["x_fps"] = 0.0
        state["y_frame_kb"] = 0.0
        y_frame_sizes.clear()
        task_stats.reset()
        send_to_z(json.dumps({"t": "reset_resources"}))
        send_x_control({"t": "reset_resources"})
        # WS5 render load: the plan may ask for N x the raster work per frame
        # (identical pixels). Y applies it for its own D stage and forwards the
        # value, because in client_render D runs on End Z.
        try:
            from game.render import set_overdraw
            applied_overdraw = set_overdraw(plan.render_overdraw)
        except Exception as exc:                      # never lose a run for this
            print(f"[{time.strftime('%X')}] render overdraw not applied: {exc!r}")
            applied_overdraw = 1
        state["render_overdraw"] = applied_overdraw
        # WS5 H: the stress knob must reach the tier that renders. X keeps its
        # own renderer, so an All Cloud stress run needs this too.
        send_x_control({"t": "render", "overdraw": applied_overdraw})
        # WS5: the client's own renderer can be loaded independently, so a weak
        # client (no GPU path / a 3D title) can be compared against streaming on
        # the same scene. A plan that only sets render_overdraw loads every
        # renderer, which is what the first sweep's plans do - so fall back to it
        # when client_overdraw is left at 1 (otherwise those plans silently stop
        # loading End Z, which they did for one run and read 1.4 ms instead of 10).
        client_overdraw = int(getattr(plan, "client_overdraw", 1) or 1)
        if client_overdraw == 1:
            client_overdraw = applied_overdraw
        state["client_overdraw"] = client_overdraw
        send_to_z(json.dumps({"t": "render", "overdraw": client_overdraw}))
        if applied_overdraw != 1 or client_overdraw != 1:
            print(f"[{time.strftime('%X')}] test: render overdraw Y x{applied_overdraw}"
                  f", client x{client_overdraw}")
        # WS5: stop sending frames first, so `cmd: start` is not queued behind a
        # 1080p backlog on Z's socket (that is how "End Z did not start the
        # match" happened at 12:31:24 and 12:32:31 on the real stack).
        set_stream_hold(True)
        self.start_payload = payload          # WS5: kept so it can be re-sent
        self.start_sent = time.monotonic()
        self.start_retries = 0
        if not send_to_z(json.dumps(payload)):
            self.phase = "error"
            self.error = ("End Z is not reachable - start Z in test mode "
                          "(FYP_TEST=1) and retry")
            state["test"] = self.snapshot()
            raise PlanError(self.error)
        state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test start: {plan.name} "
              f"({plan.warmup_s:g}+{plan.duration_s:g}s, {plan.workload}, "
              f"mode {plan.mode}, input {plan.input_pattern})")
        return plan

    def on_game_start(self):
        if self.plan is None:
            return
        set_stream_hold(False)          # WS5: Z acked; frames may flow again
        if self.phase not in ("starting", "warmup"):
            return
        if self.measure_start is not None:
            return
        now = time.monotonic()
        self.measure_start = now + self.plan.warmup_s
        self.phase = "warmup"
        self.started_mono = now
        self.last_sample = 0.0
        state["mode_override"] = self._mode_override()
        update_mode()                  # re-apply a forced cloud/edge mode after start
        send_stream()
        state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test warm-up {self.plan.warmup_s:g}s")

    # -- timeline -------------------------------------------------------
    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        self.apply_holds(now)
        if self.phase == "starting":
            # WS5: a start written into a socket that is closing is silently
            # lost, so re-send once before giving up (the client may also still
            # be draining a backlog).
            if (self.start_payload is not None and self.start_sent is not None
                    and self.start_retries < 1
                    and now - self.start_sent > 3.0):
                self.start_retries += 1
                self.start_sent = now
                if send_to_z(json.dumps(self.start_payload)):
                    print(f"[{time.strftime('%X')}] test: re-sent start "
                          f"(no ack yet)")
            # 20 s, not 8: the ack shares Z's socket with the frame stream, so a
            # saturated client can take seconds to reach it even with the stream
            # held (see WS5 in sync.txt).
            if self.started_mono is not None and now - self.started_mono > 20.0:
                self.fail("End Z did not start the match (no ack in 20 s; "
                          "is the client still draining a stream backlog?)")
            state["test"] = self.snapshot()
            return
        if self.phase == "warmup":
            if self.measure_start is not None and now >= self.measure_start:
                self.phase = "running"
                self.last_sample = 0.0
                self.apply_due(0.0, now)
            state["test"] = self.snapshot()
            return
        if self.phase == "paused":
            # A paused run no longer advances (elapsed is frozen), so it can
            # never reach duration - which wedged a whole campaign when a pause
            # was left on. Give the operator a bounded window, then finish the
            # run so an unattended session always moves on.
            if (self.pause_started is not None
                    and now - self.pause_started > PAUSE_LIMIT_S):
                print(f"[{time.strftime('%X')}] test paused for more than "
                      f"{PAUSE_LIMIT_S:g}s; finishing the run")
                self.finish(reason="paused timeout")
                return
            state["test"] = self.snapshot()
            return
        if self.phase != "running":
            state["test"] = self.snapshot()
            return
        elapsed = max(0.0, now - self.measure_start)
        self.apply_due(elapsed, now)
        if self.phase != "running":
            state["test"] = self.snapshot()
            return
        if now - self.last_sample >= 0.2:
            self.last_sample = now
            self.samples.append(self.sample(elapsed))
        if elapsed >= self.plan.duration_s:
            self.finish()
            return
        state["test"] = self.snapshot()

    def apply_due(self, elapsed, now):
        if self.plan is None:
            return
        for index, event in enumerate(self.plan.sorted_events()):
            if index in self.applied or event.at_s > elapsed + 1e-6:
                continue
            self.applied.add(index)
            self.events.append({"elapsed_s": round(elapsed, 2),
                                "wall": round(time.time(), 3),
                                **event.to_dict()})
            if event.kind == "delay":
                set_delay(event.delay_ms)
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "delay", 0))
            elif event.kind == "mode":
                state["mode_override"] = MODE_OVERRIDE.get(event.mode)
                update_mode()
                send_stream()
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "mode", None))
            elif event.kind == "pattern":
                send_to_z(json.dumps({"t": "test", "cmd": "pattern",
                                      "pattern": event.pattern}))
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "pattern", None))
            elif event.kind == "pause":
                self.pause("timeline")
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "resume", None))
                break
            print(f"[{time.strftime('%X')}] test event: {event.label()} "
                  f"at {elapsed:g}s")

    def apply_holds(self, now):
        remaining = []
        for due, kind, value in self.hold_actions:
            if now < due:
                remaining.append((due, kind, value))
                continue
            if kind == "delay":
                set_delay(0)
            elif kind == "mode":
                state["mode_override"] = (self.plan.mode_override()
                                          if self.plan else None)
                update_mode()
                send_stream()
            elif kind == "pattern":
                if self.plan is not None:
                    send_to_z(json.dumps({"t": "test", "cmd": "pattern",
                                          "pattern": self.plan.input_pattern}))
            elif kind == "resume":
                self.resume()
        self.hold_actions = remaining

    def resource_summary(self):
        """WS5 G: per-tier CPU/memory at the end of the run ("who pays").

        Y measures itself; X reports in its 1 Hz stats, Z in every input message.
        ``cpu_avg`` is cores used over the run (0.35 = 35 % of one core) and
        ``cpu_peak`` the largest 200 ms window the sampler saw. Compare a tier
        across patterns, never the three machines with each other.
        """
        x_stats = state.get("x_stats") or {}
        z_stats = state.get("z_stats") or {}
        mine = Y_RESOURCES.summary()
        return {
            "y": {**mine, "logical_cpus": mine.get("cpus"),
                  "role": "edge (Y)"},
            "x": {"cpu_avg": x_stats.get("cpu_avg"),
                  "cpu_peak": x_stats.get("cpu_peak"),
                  # X sends a per-sample view (rss_mb); peak only if it sent one
                  "rss_peak": x_stats.get("rss_peak") or x_stats.get("rss_mb"),
                  "logical_cpus": x_stats.get("cpus"),
                  "encoder": x_stats.get("encoder"), "role": "cloud (X)"},
            "z": {"cpu_avg": z_stats.get("cpu"),
                  "rss": z_stats.get("rss"),
                  "present_ms": z_stats.get("present"),
                  "logical_cpus": state.get("z_cpus"),
                  "decoder": state.get("z_decoder"),
                  "role": "client (Z)"},
        }

    def sample(self, elapsed):
        z_stats = state.get("z_stats") or {}
        x_stats = state.get("x_stats") or {}
        game_state = state.get("game") or {}
        y_res = Y_RESOURCES.sample()             # WS5 G: Y's own cost, 5 Hz
        Y_MACHINE.sample()                       # WS6: machine-wide, same cadence
        # WS5 G: when D lives on the client there is no codec in the path, so a
        # decode/copy figure would be a leftover from some earlier video frame.
        # Record nothing instead of a number the run never paid.
        streaming = not (chain is not None and chain.owner("D") == CLIENT_TIER)
        return {
            "t": round(elapsed, 2),
            "wall": round(time.time(), 3),
            "phase": self.phase,
            "mode": state.get("mode"),
            "paused": self.phase == "paused",
            "rtt": round(float(state.get("rtt", 0.0)), 1),
            "delay": round(float(state.get("delay_ms", 0.0)), 1),
            "e2e": round(float(state.get("e2e", 0.0)), 1),
            "e2e_raw": round(float(state.get("e2e_raw", 0.0)), 1),
            "rtt_zy": round(float(state.get("rtt_zy", 0.0)), 1),
            "x_fps": round(float(state.get("x_fps", 0.0)), 1),
            "y_fps": round(float(state.get("y_fps", 0.0)), 1),
            "z_fps": round(float(z_stats.get("fps", 0.0)), 1),
            "x_encode": x_stats.get("encode_p50"),
            "x_encode_p95": x_stats.get("encode_p95"),
            "x_kf": x_stats.get("keyframes_s"),
            # WS5: mean encoded frame size of whichever tier is streaming, so a
            # bandwidth figure quotes what the encoder produced rather than the
            # bitrate the plan asked for (kB/s = frame_kb x stream fps).
            "frame_kb": (x_stats.get("frame_kb") if state.get("mode") == "X"
                         else state.get("y_frame_kb")),
            "z_decode": (round(float(z_stats.get("decode", 0.0)), 1)
                         if streaming else None),
            "z_render": round(float(z_stats.get("render", 0.0)), 1),
            # WS5 G: the client's cost split three ways - decode (incl. the AV
            # frame to PIL), copy (PIL to bytes) and present (blit + flip).
            "copy": z_stats.get("copy") if streaming else None,
            # WS5 G: who pays. cpu_* are cores used (0.35 = 35 % of one core),
            # rss_* MB, present = Z's blit+flip (ms). Meaningful per tier across
            # patterns; the three machines are not comparable with each other.
            "cpu_x": x_stats.get("cpu_avg"),
            "cpu_y": y_res.get("cpu_avg"),
            "cpu_z": z_stats.get("cpu"),
            "rss_x": x_stats.get("rss_mb"),
            "rss_y": y_res.get("rss_mb"),
            "rss_z": z_stats.get("rss"),
            "present": z_stats.get("present"),
            "tick": int(game_state.get("tick", 0)),
            "score": int(game_state.get("score", 0)),
            "hp": int(game_state.get("hp", 0)),
        }


    def pause(self, reason="panel"):
        global paused
        if self.phase not in ("warmup", "running"):
            return
        if self.phase == "paused":
            return
        self.phase = "paused"
        self.pause_started = time.monotonic()
        paused = True
        state["paused"] = True
        up.put(json.dumps({"t": "pause"}))
        send_to_z(json.dumps({"t": "test", "cmd": "pause"}))
        state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test paused ({reason})")

    def resume(self):
        global paused
        if self.phase != "paused":
            return
        now = time.monotonic()
        held = max(0.0, now - (self.pause_started or now))
        self.paused_total += held
        if self.measure_start is not None:
            self.measure_start += held
        paused = False
        state["paused"] = False
        up.put(json.dumps({"t": "resume"}))
        send_to_z(json.dumps({"t": "test", "cmd": "resume"}))
        self.pause_started = None
        self.phase = ("warmup" if self.measure_start is not None
                      and now < self.measure_start else "running")
        state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test resumed")

    def stop(self, reason="panel"):
        global paused
        if self.phase in ("idle", "finished", "error"):
            return
        self.finished_elapsed = self._elapsed()
        self.phase = "finished"
        self.finished_at = time.time()
        self.reason = reason
        paused = False
        state["paused"] = False
        state["playing"] = False
        up.put(json.dumps({"t": "pause"}))
        send_x_control({"t": "stats", "on": False})
        send_to_z(json.dumps({"t": "test", "cmd": "stop"}))
        self.write_report(reason)
        state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test finished ({reason})")

    def finish(self, reason="duration"):
        set_stream_hold(False)          # WS5: a finished test never holds frames
        if self.phase == "running":
            self.finished_elapsed = max(0.0, time.monotonic() - self.measure_start)
        self.stop(reason)

    def fail(self, message):
        global paused
        set_stream_hold(False)          # never leave the stream latched off
        self.error = str(message)
        self.phase = "error"
        self.finished_at = time.time()
        self.reason = "error"
        paused = False
        state["paused"] = False
        state["playing"] = False
        up.put(json.dumps({"t": "pause"}))
        send_to_z(json.dumps({"t": "test", "cmd": "stop"}))
        self.write_report("error")
        state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test error: {self.error}")

    def write_report(self, reason):
        if self.plan is None or self.report_id is None:
            return None
        ended = self.finished_at or time.time()
        started = self.started_at or ended
        environment = {
            "reason": reason,
            # A failed run must explain itself: without this the report only says
            # "error" and the cause lives in whatever console Y happened to have.
            "error": self.error or "",
            "thresholds": {"high_ms": C.HIGH_MS, "low_ms": C.LOW_MS,
                           "bad_count": C.BAD_COUNT,
                           "recover_s": C.RECOVER_S},
            "y_version": sys.version.split()[0],
            # WS6: the commit each tier was STARTED from. A pull without a restart
            # leaves a stale process, and that is invisible in every other field.
            "builds": {"y": build_commit(),
                       "x": (state.get("x_stats") or {}).get("build"),
                       "z": state.get("z_build")},
            "video_preset": self.plan.video_preset,
            "video_runtime": ("applied (WS2.3)" if self.video_applied
                              else "current (fixed)"),
            "video_applied": self.video_applied,
            "video_requested": self.video_requested,
            "video_applied_y": self.video_applied_y,
            "z_display": state.get("z_display") or {},
            # WS6: a foreground client pays ~1.4 ms in present; a background one
            # ~0.3, so the flag travels with the number.
            "z_foreground": state.get("z_focus"),
            # WS6: how many frames arrived after their input aged out of Z history;
            # they are absent from every latency percentile in this report.
            "e2e_censored": state.get("z_censored"),
            # WS6: did the stream drop frames because the client queue filled?
            "y_stream": dict(stream_stats),
            # WS6: how long Cloud X waited to write each frame. The stages are all
            # fast at 1080p60 while the stream delivers 4 fps, so this is the number
            # that says whether X is blocked on the socket or somewhere else.
            "x_send_wait": (state.get("x_stats") or {}).get("send_wait_ms"),
            # WS6: the same question asked inside Y - how long each message
            # waited in the delay line and how long its sink took to accept it.
            "y_forward": {"up": up.forward_summary(),
                          "down": down.forward_summary()},
            # WS6: how the rtt column was obtained. The probe travels on the same
            # link as the video (ping_loop -> the X socket), so when frames queue the
            # probe queues behind them and the figure is a queue depth, not a network
            # round trip. Recorded so no row can be read as the latter.
            "rtt_method": "in-band (shares the X<->Y link with the video)",
            "resources": self.resource_summary(),
            # WS6: what the machine itself was doing, so a reader can judge
            # whether another program could explain an odd number.
            "machine": {"y": Y_MACHINE.summary(),
                        "x": (state.get("x_stats") or {}).get("machine"),
                        "z": (state.get("z_stats") or {}).get("machine")},
            # WS6: which codec each tier actually ran. Without this a hardware
            # run is indistinguishable from a software one in the archive.
            "codecs": {"x": (state.get("x_stats") or {}).get("encoder"),
                       "y": (y_encoder.name if y_encoder is not None
                             else ("jpeg" if C.Y_CODEC == "jpeg" else None)),
                       "z": state.get("z_decoder")},
            "placement": self.plan.placement,
            "placement_table": state.get("placement") or {},
            "placement_applied": state.get("placement_applied", False),
            "task_stats": state.get("task_stats") or {},
            "offload": dict(offload),
            "paused_s": round(self.paused_total, 2),
            "game_config": getattr(game, "config", None),
            "mode_final": state.get("mode"),
            # WS5: the render load in force (1 = shipped game). Same pixels, N x
            # the raster work; recorded so a run cannot be quoted without it.
            "render_overdraw": state.get("render_overdraw", 1),
            "client_overdraw": state.get("client_overdraw", 1),
            # WS5: achieved pixel-frame size per tier (KB). The codec's cost in
            # bytes is what the bandwidth argument needs, and until now only the
            # *configured* bitrate reached the report.
            "frame_kb": {"x": (state.get("x_stats") or {}).get("frame_kb"),
                         "y": state.get("y_frame_kb")},
        }
        channels = state.get("channels") or {}
        x_channels = state.get("x_channels") or {}
        # WS3.5: every report carries the chain keys; a preset run records
        # 0 crossings / 0 stalls instead of omitting them (compare tooling).
        pixels_fmt = (P.pixel_format(raw=PIXELS_RAW, quality=C.Y_QUALITY)
                      if chain is not None and chain.pixel_channel else None)
        encode_fps = None
        if chain is not None:
            encode_fps = ((channels.get("encode_frames") or 0)
                          + (x_channels.get("encode_frames") or 0)) \
                / max(0.001, self._elapsed() + self.plan.warmup_s)
        # WS3.5 flow control: proven from the samples, not from the live flag.
        ticks_per_s, tick_backwards = P.tick_stats(self.samples)
        environment.update(P.report_fields(
            channels, x_channels, chain, pixels_fmt, encode_fps,
            ticks_per_s=ticks_per_s, tick_backwards=tick_backwards,
            chain_timeouts=chain_gate.timeouts))
        try:
            report = report_mod.build(self.plan, started, ended, self.samples,
                                      self.events, environment,
                                      report_id=self.report_id)
            self.report_paths = report_mod.write(self.directory, report)
            # WS4.2: the run's graph sits next to its report in the run folder.
            try:
                graph_mod.png(report, self.report_paths["png"])
            except Exception as exc:          # a graph must never lose a run
                print(f"[{time.strftime('%X')}] graph failed: {exc!r}")
            state["reports"] = report_mod.list_reports(self.directory)
            print(f"[{time.strftime('%X')}] test report: "
                  f"{self.report_paths['json']}")
            return report
        except Exception as exc:
            self.error = f"could not write report: {exc!r}"
            print(self.error)
            return None

    def on_z_stats(self, stats):
        state["z_stats"] = dict(stats)
        if self.phase in ("starting", "warmup", "running", "paused"):
            state["test"] = self.snapshot()

    def on_video_ok(self, applied):
        """Cloud X confirmed a runtime video preset (WS2.3)."""
        self.video_applied = dict(applied or {})

    def on_game_over(self):
        if self.phase in ("starting", "warmup", "running", "paused"):
            self.stop("game over")


async def z_handler(ws):
    global game, last_fwd, bad, good_since, paused, y_force_key, edge_over_sent
    slot = {"queue": collections.deque(), "ev": asyncio.Event(),
            "h264": False, "ctl": collections.deque()}
    lock = asyncio.Lock()
    zs[ws] = slot
    sender = asyncio.create_task(z_sender(ws, slot, lock))
    state["z_connected"] = True
    print("Z connected")
    send_caps()          # treat a new Z as JPEG-only until it sends its hello
    try:
        async for msg in ws:
            m = json.loads(msg)
            if m.get("t") == "hello":
                slot["h264"] = bool(m.get("h264"))
                print(f"Z codec support: h264={slot['h264']}")
                send_caps()
                continue
            if m.get("t") == "pause":
                paused = True
                state["paused"] = True
                up.put(json.dumps({"t": "pause"}))
                print("game paused")
                continue
            if m.get("t") == "resume":
                paused = False
                state["paused"] = False
                up.put(json.dumps({"t": "resume"}))
                print("game resumed")
                continue
            if m.get("t") == "start":
                workload = m.get("workload", "light")
                seed = int(m.get("seed", 12345))
                config = m.get("config")
                try:
                    game = Game(workload, seed=seed, config=config)
                except Exception as exc:
                    print(f"invalid game config ({exc}); using defaults")
                    game = Game(workload, seed=seed)
                paused = False
                state["paused"] = False
                if y_encoder is not None:
                    y_encoder.force_keyframe()
                for slot in zs.values():
                    slot["queue"].clear()
                state.update(tick=0, mode="X", e2e=0.0, rtt_zy=0.0, lag=0,
                             playing=True)
                inp.update(keys="", seq=0, latch=False)
                last_fwd, bad, good_since = 0, 0, None
                y_force_key = False
                edge_over_sent = False
                if state.get("edge_only"):
                    # All Edge: X owns only L, so it gets neither start nor input.
                    send_stream()
                    print(f"[{time.strftime('%X')}] game start (edge only): "
                          f"X is idle, Y renders")
                else:
                    send_stream()           # a new game starts on the cloud tier
                    up.put(json.dumps({"t": "start", "workload": workload,
                                       "seed": seed, "config": game.config}))
                print(f"[{time.strftime('%X')}] game start requested: "
                      f"workload={workload} seed={seed} "
                      f"hp={game.player.max_hp} bots={game.workload.bots} "
                      f"obstacles={game.workload.obstacles}")
                if test_runner is not None:
                    test_runner.on_game_start()
                continue
            if m.get("t") == "version":
                # Lets Z tell an old Y apart from a broken leaderboard (WS3.4).
                await ws.send(json.dumps({"t": "version", "y": Y_BUILD,
                                          "leaderboard": True, "placement": True,
                                          "x_video": True}))
                continue
            if m.get("t") == "leaderboard_get":
                # WS3.4: Z asks for the top rows; L lives on X.
                top = m.get("top", 10)
                if not send_x_control({"t": "task", "id": "L", "op": "top",
                                       "top": top}):
                    await ws.send(json.dumps({
                        "t": "leaderboard", "rows": [],
                        "error": "Cloud X is not linked"}))
                    continue
                task = lb_pending.pop(ws, None)
                if task is not None:
                    task.cancel()
                lb_pending[ws] = asyncio.create_task(_lb_timeout(ws))
                continue
            if "keys" not in m:
                continue            # unknown control message: never kill the link
            inp["keys"], inp["seq"] = m["keys"], m["n"]
            state["e2e"] = m.get("e2e", 0.0)
            # WS5: what the client is actually displaying (window policy + size)
            if m.get("display"):
                state["z_display"] = m["display"]
            # WS4.2: the true per-frame latency behind the EMA (see z_client.py).
            state["e2e_raw"] = m.get("e2e_raw", state["e2e"])
            state["rtt_zy"] = m.get("rzy", state["rtt_zy"])
            if m.get("decoder"):
                state["z_decoder"] = m["decoder"]     # WS5 G: software or hw
            if "censored" in m:
                # WS6: frames whose input had already left Z history, so their
                # latency was never measured. A non-zero count makes the latency
                # a floor rather than a measurement.
                state["z_censored"] = m["censored"]
            if m.get("cpus"):
                state["z_cpus"] = m["cpus"]           # WS5 G: Z's logical CPUs
            if "focus" in m:
                state["z_focus"] = bool(m["focus"])   # WS6: is its window foreground?
            if m.get("build"):
                state["z_build"] = m["build"]      # WS6: which commit Z started from
            if "fps" in m or "decode" in m or "render" in m:
                state["z_stats"] = {"fps": float(m.get("fps", 0.0)),
                                    "decode": float(m.get("decode", 0.0)),
                                    "render": float(m.get("render", 0.0)),
                                    # WS5 G: the client's own cost, reported by
                                    # the client (present = blit + flip, copy =
                                    # the PIL->bytes copy before it).
                                    "present": m.get("present"),
                                    "copy": m.get("copy"),
                                    "cpu": m.get("cpu"),
                                    "rss": m.get("rss"),
                                    # WS6: the machine itself (sent ~1 Hz, so a
                                    # message without it must NOT erase it)
                                    "machine": (m.get("machine")
                                                or (state.get("z_stats") or {})
                                                .get("machine"))}
            if m.get("want_idr"):               # Z lost a frame: recover immediately
                if state["mode"] == "Y" and y_encoder is not None:
                    y_force_key = True          # we are the sender in fallback
                else:
                    up.put(json.dumps({"t": "need_idr"}))
            if "pts" in m:                      # Z's Z<->Y latency probe: echo it back
                async with lock:
                    await ws.send(json.dumps({"t": "pong", "ts": m["pts"]}))
            if " " in m["keys"]:
                inp["latch"] = True
    finally:
        sender.cancel()
        zs.pop(ws, None)
        state["z_connected"] = bool(zs)      # panel: Z attached / absent
        waiter = lb_pending.pop(ws, None)
        if waiter is not None:
            waiter.cancel()
        if not zs:
            inp["keys"] = ""           # do not keep steering after the player disconnects
            state["playing"] = False
        send_caps()


async def dash_handler(ws):
    panel = False
    state["panels"] = int(state.get("panels") or 0) + 1   # WS5: warn on a 2nd panel

    async def tx():
        while True:
            await ws.send(json.dumps(state))
            await asyncio.sleep(0.2)

    t = asyncio.create_task(tx())
    try:
        async for raw in ws:
            try:
                m = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(m, dict):
                continue
            if m.get("cmd") == "hello":
                panel = True
                await ws.send(json.dumps({"t": "hello",
                                          "reports": state.get("reports", [])}))
                continue
            if "delay_ms" in m and "cmd" not in m:
                set_delay(m["delay_ms"])
                continue
            cmd = m.get("cmd")
            try:
                if cmd == "test_start":
                    if test_runner is None:
                        raise RuntimeError("test runner is not ready")
                    await test_runner.start(m.get("plan") or {})
                elif cmd == "test_pause":
                    if test_runner is not None:
                        test_runner.pause("panel")
                elif cmd == "test_resume":
                    if test_runner is not None:
                        test_runner.resume()
                elif cmd == "test_stop":
                    if test_runner is not None:
                        test_runner.stop("panel")
                elif cmd == "set_plan":
                    if test_runner is None:
                        raise RuntimeError("test runner is not ready")
                    test_runner.set_plan(m.get("plan") or {})
                elif cmd == "list_reports":
                    await ws.send(json.dumps({"t": "reports",
                                              "reports": state.get("reports", [])}))
                elif cmd == "get_report":
                    report = report_mod.load(REPORT_DIR, m.get("id"))
                    await ws.send(json.dumps({"t": "report", "report": report}))
                elif cmd == "placement":
                    # WS3.1: switch the router's placement live.
                    raw = m.get("tasks")
                    if raw is not None:
                        table = validate_placement(raw, require_all=True)
                        state["placement_pattern"] = "custom"
                    else:
                        name = str(m.get("pattern") or "").strip().lower()
                        table = pattern_table(name)
                        state["placement_pattern"] = name
                    state["placement"] = table or {}
                    state["placement_applied"] = False
                    state["edge_only"] = edge_pipeline(table)
                    state["remote_ab"] = (placement_remote_ab(table)
                                          and not state["edge_only"])
                    # WS5: switching to/from client_render must rebuild the
                    # chain, otherwise Y keeps running the preset path (or the
                    # old chain) with D/E still on the client.
                    global chain
                    if table is not None and (placement_client_render(table)
                                              or state["placement_pattern"] == "custom"):
                        chain = Chain(table)
                        state["chain"] = chain.pattern
                        state["chain_crossings"] = len(chain.crossings)
                        state["chain_desc"] = chain.describe()
                        chain_gate.reset()
                        print(f"[{time.strftime('%X')}] placement: chain "
                              f"{chain.describe()}")
                    elif chain is not None:
                        chain = None
                        state["chain"] = {}
                        state["chain_crossings"] = 0
                        state["chain_desc"] = ""
                    if table is None:
                        print(f"[{time.strftime('%X')}] placement: legacy "
                              f"whole-pipeline")
                    elif not send_x_control({"t": "placement",
                                             "tasks": dict(table)}):
                        raise RuntimeError("Cloud X is not linked")
                    else:
                        print(f"[{time.strftime('%X')}] placement: "
                              f"{describe_placement(table)}")
                elif cmd == "x_video":
                    # WS2.3: apply an A0/A1/A2/intra preset without restarting X.
                    payload = video_payload(m.get("preset"))
                    if payload is None:
                        raise ValueError(f"no runtime video preset "
                                         f"{m.get('preset')!r}; use A0/A1/A2/intra")
                    if not send_x_control(payload):
                        raise RuntimeError("Cloud X is not linked")
                elif cmd == "display":
                    # WS5: client window policy (auto/fit/fixed) relayed to Z.
                    mode = str(m.get("mode") or "auto").lower()
                    if mode not in ("auto", "fit", "fixed"):
                        raise ValueError(f"unknown display mode {mode!r}")
                    payload = {"t": "display", "mode": mode}
                    if m.get("size"):
                        payload["size"] = list(m["size"])
                    if not send_to_z(json.dumps(payload)):
                        raise RuntimeError("no End Z is connected")
                elif cmd == "video":
                    # WS2.3 extension: explicit per-tier size/fps.
                    target = str(m.get("target") or "x").strip().lower()
                    block = {key: m[key] for key in
                             ("size", "fps", "bitrate", "gop", "intra_refresh")
                             if key in m}
                    if target == "y":
                        applied = await apply_y_video(block)
                        if applied.get("error"):
                            raise RuntimeError(applied["error"])
                        await ws.send(json.dumps({"t": "video_ok",
                                                  "target": "y", **applied}))
                    elif target == "x":
                        if not send_x_control({"t": "video", **block}):
                            raise RuntimeError("Cloud X is not linked")
                    else:
                        raise ValueError(f"unknown video target {target!r}")
                elif cmd == "x_stats":
                    if not send_x_control({"t": "stats",
                                           "on": bool(m.get("on", True))}):
                        raise RuntimeError("Cloud X is not linked")
                elif cmd == "x_stop":
                    if not send_x_control({"t": "stop"}):
                        raise RuntimeError("Cloud X is not linked")
                elif cmd == "delay_ms":
                    set_delay(m.get("delay_ms", 0))
                else:
                    raise ValueError(f"unknown command {cmd!r}")
            except (PlanError, ValueError, OSError, RuntimeError) as exc:
                await ws.send(json.dumps({"t": "error", "command": cmd,
                                          "message": str(exc)}))
                if not panel:
                    print(f"dashboard command failed ({cmd}): {exc}")
    finally:
        t.cancel()
        state["panels"] = max(0, int(state.get("panels") or 1) - 1)


async def x_session():
    """One connection to Cloud X. Returns when the link closes."""
    global last_fwd, bad, good_since, last_caps, last_stream
    async with connect(C.X_URI, max_size=4 << 20, compression=None,
                       ping_interval=C.PING_INTERVAL, ping_timeout=C.PING_TIMEOUT) as xws:
        print(f"connected to X at {C.X_URI}")
        last_fwd, bad, good_since, last_caps, last_stream = 0, 0, None, None, None
        state["linked"], state["rtt"] = True, 0.0
        up.fn, down.fn = xws.send, on_x_msg
        up.delay = down.delay = state["delay_ms"] / 2000
        send_caps()                     # tell X which codec the connected Z can take
        send_stream()                   # and whether X should send video at all

        async def rx():
            async for m in xws:
                down.put(m)

        task = asyncio.create_task(rx())
        try:
            await task
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            state["linked"], state["rtt"] = False, 0.0   # do not show a stale RTT while DOWN
            up.fn = down.fn = None      # stop queueing; drop anything already in flight
            up.clear()
            down.clear()


async def main():
    global up, down, log_f, log_w, y_encoder, y_force_key, test_runner
    os.makedirs("logs", exist_ok=True)
    os.makedirs(REPORT_DIR, exist_ok=True)
    test_runner = TestRunner(REPORT_DIR)
    state["reports"] = report_mod.list_reports(REPORT_DIR)
    log_f = open(os.path.join("logs", "log_y.csv"), "w", newline="")
    log_w = csv.writer(log_f)
    log_w.writerow(["unix_time", "mode", "rtt_ms", "injected_delay_ms",
                    "e2e_ms_from_Z", "rtt_zy_ms_from_Z", "x_link"])

    if C.Y_CODEC == "h264" and H264Encoder is not None:
        try:
            y_encoder = H264Encoder(y_video["size"], y_video["fps"],
                                    y_video["bitrate"], y_video["gop"],
                                    encoder=C.Y_ENCODER)
            print(f"Y fallback encoder: H.264 via {y_encoder.name} "
                  f"({y_video['size'][0]}x{y_video['size'][1]} @ "
                  f"{y_video['fps']} fps, {y_video['bitrate']} bps)")
        except Exception as exc:
            print(f"Y fallback encoder: H.264 unavailable ({exc}); using JPEG")
            y_encoder = None
    else:
        print("Y fallback encoder: JPEG (FYP_Y_CODEC=jpeg or PyAV missing)")

    up, down = DelayLine("up"), DelayLine("down")   # live for the whole process, attached per session
    loops = [asyncio.create_task(c) for c in (up.run(), down.run(), tick_loop(), ping_loop())]
    try:
        async with serve(z_handler, C.Y_HOST, C.Y_PORT_Z, max_size=4 << 20, compression=None,
                         ping_interval=C.PING_INTERVAL, ping_timeout=C.PING_TIMEOUT), \
                   serve(dash_handler, C.Y_HOST, C.Y_PORT_DASH, max_size=4 << 20, compression=None,
                         ping_interval=C.PING_INTERVAL, ping_timeout=C.PING_TIMEOUT):
            print(f"Y ready: Z -> ws://{lan_ip()}:{C.Y_PORT_Z}   dashboard -> ws://{lan_ip()}:{C.Y_PORT_DASH}")
            while True:
                try:
                    await x_session()
                    print("X link closed")
                except (OSError, ConnectionClosed) as e:
                    # Retries are expected while the LAN/WAN link is down: report
                    # the drop once, then stay quiet (the reconnect prints its
                    # own "connected to X" line when the link returns).
                    if state["linked"]:
                        print(f"[{time.strftime('%X')}] X link down ({e!r}); "
                              f"retrying quietly")
                except Exception as e:                 # keep the tier alive whatever happens
                    print(f"X link error ({e!r})")
                state["linked"] = False
                if state["mode"] != "Y":               # keep playing on the edge while X is away
                    state["mode"] = "Y"
                    y_force_key = True
                    print(f"[{time.strftime('%X')}] SWITCH X -> Y (cloud link lost)")
                    send_stream()                      # no-op while X is down; resent on reconnect
                await asyncio.sleep(C.RECONNECT_S)
    finally:
        for t in loops:
            t.cancel()
        await asyncio.gather(*loops, return_exceptions=True)
        if y_encoder is not None:
            y_encoder.close()
        log_f.close()


try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
