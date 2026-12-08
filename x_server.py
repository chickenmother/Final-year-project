"""CLOUD X (the cloud tier). Runs the full game, renders high quality, streams to Y."""
import asyncio, collections, csv, json, os, time
from websockets.asyncio.server import serve
from common import config as C
from common import pipeline as P
from common.leaderboard import Leaderboard, LeaderboardError
from common.net import lan_ip, ping_reply, quiet_handshake_errors
from common.placement import (
    PlacementError,
    TASKS,
    edge_pipeline,
    validate as validate_placement,
)
from common.pipeline import Chain, ChannelStats
from common.win import hires_timer
from Cloud_X import (
    X_BUILD,
    ServerContext,
    SessionState,
    apply_video,
    emit_frame,
    emit_pixels,
    encoder_name,
    reset_run_resources,
    send_summary,
    x_size,
)
hires_timer()
quiet_handshake_errors()
from game.simulation import Game
try:
    from common.video import H264Encoder
except ImportError:                      # PyAV not installed: JPEG only
    H264Encoder = None

CTX = ServerContext()


async def handler(ws):
    # Do NOT reset the game on connect: ask Y for its snapshot instead, so the
    # two tiers converge on whichever side kept the newer state. This also
    # survives a Y or X restart without a visible jump.
    CTX.resync = True
    session = SessionState()
    out = session.out
    print(f"Y connected from {ws.remote_address}")
    lock = asyncio.Lock()

    async def send(data):                 # one writer at a time (frames + control share the socket)
        t_send = time.perf_counter()
        async with lock:
            t_lock = time.perf_counter()          # WS6: the lock wait, separately
            await ws.send(data)
        CTX.send_wait.append(("frame" if isinstance(data, (bytes, bytearray)) else "json",
                              (t_lock - t_send) * 1000,
                              (time.perf_counter() - t_lock) * 1000))

    await send(json.dumps({"t": "need_snap"}))

    q, ev = collections.deque(), asyncio.Event()

    async def reader():                   # keeps reading even while we are busy rendering
        try:
            async for msg in ws:
                q.append(msg)
                ev.set()
        finally:
            ev.set()

    async def sender():
        """H.264 packets go out in order; JPEG keeps newest-frame-wins."""
        while True:
            await out["ev"].wait()
            out["ev"].clear()
            while out["queue"]:
                await send(out["queue"].popleft())
            if out["jpeg"] is not None:
                data, out["jpeg"] = out["jpeg"], None
                await send(data)

    rd = asyncio.create_task(reader())
    sd = asyncio.create_task(sender())

    async def stats_pump():
        """Push a 1 Hz encoder summary while Y has the subscription on."""
        while True:
            await asyncio.sleep(1.0)
            if session.stats_on:
                # WS5 G: always report this tier's resources, even with no
                # frames - an idle X (All Edge) must show its own idle cost, not
                # the previous run's stale value. Encoder fields only when there
                # is something to say.
                CTX.machine.sample()          # WS6: machine-wide, same 1 Hz cadence
                payload = {"t": "x_stats", **CTX.resources.sample()}
                if CTX.stats.mature():
                    payload.update(CTX.stats.snapshot())
                else:
                    payload["fps"] = 0.0
                if CTX.chain is not None:
                    payload["chain"] = CTX.chain_stats.snapshot()   # WS3.5
                payload["machine"] = CTX.machine.summary()   # WS6
                payload["build"] = X_BUILD                  # WS6: stale-check
                if CTX.send_wait:
                    payload["send_wait_ms"] = send_summary(CTX)
                # A deep queue means emit_frame is producing faster than sender()
                # can hand frames to the socket: that would put the stall upstream
                # of the lock rather than in it.
                CTX.out_q_max = max(CTX.out_q_max, len(out["queue"]))
                payload["out_queue"] = {"now": len(out["queue"]),
                                        "max": CTX.out_q_max}
                payload["encoder"] = encoder_name(CTX)      # which codec
                await send(json.dumps(payload))
            elif CTX.chain is not None:
                # A chain whose E lives on Y never streams from here, so the
                # encoder stats are idle; the crossing counters still matter.
                CTX.machine.sample()          # WS6
                await send(json.dumps({"t": "x_stats",
                                       "chain": CTX.chain_stats.snapshot(),
                                       "machine": CTX.machine.summary(),
                                       "encoder": encoder_name(CTX),
                                       **CTX.resources.sample()}))

    async def run_chain(stage, keys, seq, snapshot):
        """WS3.5: run X's slice of the custom chain; forwards at a crossing."""
        run, forward = CTX.chain.local_run(stage, "X")
        if not run:
            return None                  # not ours (Y forwarded wrongly)
        if snapshot is not None:
            CTX.game.restore(snapshot, effects=False)
        stage_ctx = {"surface": None, "render_ms": None, "sim_ms": None,
                     "hit_ms": None, "stream_here": "E" in run,
                     "ended": forward is None}
        for name in run:
            t_stage = time.perf_counter()
            if name == "A":
                t0 = time.perf_counter()
                CTX.game.step_a(keys)
                stage_ctx["sim_ms"] = (time.perf_counter() - t0) * 1000
            elif name == "B":
                t0 = time.perf_counter()
                CTX.game.step_b()
                ms = (time.perf_counter() - t0) * 1000
                stage_ctx["sim_ms"] = (stage_ctx["sim_ms"] or 0.0) + ms
            elif name == "C":
                t0 = time.perf_counter()
                CTX.game.step_c()
                stage_ctx["hit_ms"] = (time.perf_counter() - t0) * 1000
            elif name == "D":
                t0 = time.perf_counter()
                stage_ctx["surface"] = CTX.game.render_surface(x_size(CTX), True)
                stage_ctx["render_ms"] = (time.perf_counter() - t0) * 1000
            CTX.chain_stats.stage(name, (time.perf_counter() - t_stage) * 1000)
        if forward is None:
            return stage_ctx             # E ran here: the caller streams it
        if forward == "E":
            # D here, E on Y: ship the rendered pixels (JPEG unless RAW).
            fmt = P.pixel_format(raw=False, quality=C.X_QUALITY)
            CTX.chain_stats.set_pixel_format(fmt)
            data = CTX.game.render(x_size(CTX), C.X_QUALITY)
            payload = P.pixels_message(CTX.game.tick, seq, fmt, x_size(CTX),
                                       CTX.game.snapshot(), data)
            CTX.chain_stats.crossing(P.PIXELS, len(payload))
            await send(payload)
            return stage_ctx
        payload = P.stage_message(forward, CTX.game.tick, seq, keys,
                                  CTX.game.snapshot())
        CTX.chain_stats.crossing(P.STATE, len(payload))
        await send(payload)
        return stage_ctx

    stp = asyncio.create_task(stats_pump())

    try:
        while True:
            if not q:
                if rd.done():
                    break
                ev.clear()
                await ev.wait()
                continue
            raw = q.popleft()
            if isinstance(raw, (bytes, bytearray)):
                parsed = P.parse_pixels(raw)
                if parsed is not None and CTX.chain is not None:
                    # WS3.5: D on Y, E here — encode the pixels Y rendered.
                    tick, seq, fmt, size, snapshot, data = parsed
                    CTX.chain_stats.crossing(P.PIXELS, len(raw))
                    await emit_pixels(CTX, session, send, seq, fmt, size, data, snapshot)
                continue
            m = json.loads(raw)
            t = m["t"]
            if t == "reset_resources":
                # WS5 G: Y re-bases every tier at test start, so the CPU
                # averages and peaks describe the run, not the process lifetime.
                reset_run_resources(CTX)
                continue
            if t == "render":
                # WS5 H: the plan's render load. Y and Z already honour it; X
                # keeps its own renderer, so a stress run that is meant to load
                # every tier must reach it too (an All Cloud row was reporting
                # 0.54 ms of render at overdraw x32 before this).
                try:
                    from game.render import set_overdraw
                    applied = set_overdraw(m.get("overdraw", 1))
                except Exception as exc:
                    applied = 1
                    print(f"[{time.strftime('%X')}] overdraw not applied: {exc!r}")
                print(f"[{time.strftime('%X')}] render overdraw x{applied}")
                continue
            if t == "stage" and CTX.chain is not None:
                # WS3.5: Y started a tick whose stages live here.
                if not session.playing:
                    continue
                try:
                    stage, tick, seq, keys, snapshot = P.parse_stage(m)
                except P.PipelineError as exc:
                    print(f"bad stage message: {exc}")
                    continue
                if session.paused:
                    continue
                stage_ctx = await run_chain(stage, keys, seq, snapshot)
                if stage_ctx is None:
                    continue
                if CTX.game.game_over:
                    if not CTX.game_over_sent:
                        CTX.game_over_sent, session.playing = True, False
                        await send(json.dumps({"t": "game_over",
                                               "score": CTX.game.score,
                                               "deaths": CTX.game.deaths}))
                elif stage_ctx.get("stream_here"):
                    # E ran here (with D): one render, one encode, one frame.
                    await emit_frame(CTX, session, seq, stage_ctx)
                if stage_ctx.get("ended"):
                    # E ran here, so Y has no other way to see this tick.
                    await send(P.final_message(CTX.game.tick, seq, CTX.game.snapshot()))
                continue
            # Y probes the X<->Y RTT every 200 ms (WS1.4): echo its stamp back
            # so it can measure the round trip on one clock.  This used to
            # answer "pong" to a "pong" request that nobody sent, which is why
            # every report recorded rtt = 0.0.
            reply = ping_reply(m)
            if reply is not None:
                await send(json.dumps(reply))
            elif t == "snap":
                config = m.get("config")
                if config:
                    CTX.game = Game(m["s"].get("workload", "light"),
                                    seed=CTX.game.seed, config=config)
                CTX.game.restore(m["s"])
                CTX.resync, session.playing = False, True
                print(f"resynced at tick {CTX.game.tick}")
            elif t == "caps":
                # Y reports whether every connected Z can decode H.264.
                new = bool(m.get("h264"))
                if new != session.z_h264:
                    print(f"[{time.strftime('%X')}] X stream codec: "
                          f"{'H.264' if new else 'JPEG'}")
                    session.z_h264, session.force_key = new, new
            elif t == "need_idr":
                session.force_key = True
            elif t == "stream":
                new = bool(m.get("on", True))
                if new != session.streaming:
                    session.streaming = new
                    if session.streaming:
                        session.force_key = True        # resume with an IDR
                    else:
                        out["queue"].clear()
                        out["jpeg"] = None
                    print(f"[{time.strftime('%X')}] X video: "
                          f"{'streaming' if session.streaming else 'paused (EDGE Y)'}")
            elif t == "pause":
                session.paused = True
                print("game paused")
            elif t == "resume":
                session.paused = False
                print("game resumed")
            elif t == "video":
                # WS2.3: swap GOP/size/bitrate/intra-refresh without a restart.
                reply = await apply_video(CTX, m)
                if reply.get("t") == "video_ok":
                    session.force_key = True            # Z needs an IDR after the swap
                    out["queue"].clear()
                    out["jpeg"] = None
                    CTX.stats.reset()
                await send(json.dumps(reply))
            elif t == "stats":
                session.stats_on = bool(m.get("on", True))
                print(f"[{time.strftime('%X')}] X stats: "
                      f"{'on' if session.stats_on else 'off'}")
            elif t == "stop":
                # Stop stepping/streaming but keep the process and socket.
                session.playing = session.paused = False
                session.streaming = False
                out["queue"].clear()
                out["jpeg"] = None
                CTX.stats.reset()
                await send(json.dumps({"t": "stopped"}))
                print(f"[{time.strftime('%X')}] X stopped by request")
            elif t == "placement":
                # WS3.1/WS3.2: Y's router tells X which tasks it owns.
                # All Cloud runs A-E on X; Offload A/B moves A+B to Y, so X
                # restores the uploaded state and runs only C-E.
                try:
                    table = validate_placement(m.get("tasks") or {})
                except PlacementError as exc:
                    await send(json.dumps({"t": "error", "command": "placement",
                                           "message": str(exc)}))
                    continue
                if m.get("custom"):
                    # WS3.5: any A-E assignment; the chain decides every hop.
                    CTX.chain = Chain(table)
                    CTX.chain_stats = ChannelStats()
                    CTX.placement_owner = [task for task in TASKS
                                           if table.get(task) == "X"]
                    session.remote_ab = session.edge_mode = False
                    session.playing = True
                    print(f"[{time.strftime('%X')}] X chain: "
                          f"{CTX.chain.describe()}")
                    await send(json.dumps({
                        "t": "placement_ok", "custom": True, "x": X_BUILD,
                        "tasks": {task: "X" for task in CTX.placement_owner}}))
                    continue
                CTX.chain = None
                owned = [task for task in TASKS if table.get(task) == "X"]
                missing = [task for task in ("C", "D", "E") if task not in owned]
                ab_on_y = table.get("A") == "Y" and table.get("B") == "Y"
                ab_on_x = "A" in owned and "B" in owned
                edge_only = edge_pipeline(table)
                if not edge_only and (missing or not (ab_on_y or ab_on_x)):
                    await send(json.dumps({
                        "t": "error", "command": "placement",
                        "message": ("X needs C, D, E and either all of A/B or "
                                    "neither, or the whole A-E pipeline on Y "
                                    f"(All Edge): {', '.join(missing) or 'A/B split'}"
                                    )}))
                    continue
                CTX.placement_owner = owned
                session.remote_ab = ab_on_y and not edge_only
                session.edge_mode = edge_only
                if edge_only:
                    # WS3.3: X keeps only L; stop stepping/streaming.
                    session.playing = session.paused = session.streaming = False
                    out["queue"].clear()
                    out["jpeg"] = None
                    CTX.stats.reset()
                print(f"[{time.strftime('%X')}] X placement: tasks {owned}" +
                      (" (All Edge: X idle, L only)" if edge_only
                       else " (A/B from Y state)" if session.remote_ab else ""))
                await send(json.dumps({"t": "placement_ok", "x": X_BUILD,
                                       "tasks": {task: "X" for task in owned}}))
            elif t == "task":
                # WS3.4: L is pinned to X, so Y routes every score here.
                ident = m.get("id")
                if ident != "L":
                    await send(json.dumps({"t": "task_result", "id": ident,
                                           "ok": False,
                                           "error": f"task {ident!r} is not on X"}))
                    continue
                op = str(m.get("op") or "")
                try:
                    if op == "submit":
                        result = CTX.leaderboard.submit(m.get("entry") or {})
                    elif op == "top":
                        result = {"rows": CTX.leaderboard.top(m.get("top", 10)),
                                  "count": CTX.leaderboard.count()}
                    else:
                        raise LeaderboardError(f"unknown L op {op!r}")
                except LeaderboardError as exc:
                    await send(json.dumps({"t": "task_result", "id": "L",
                                           "ok": False, "error": str(exc)}))
                    continue
                await send(json.dumps({"t": "task_result", "id": "L", "ok": True,
                                       **result}))
                print(f"[{time.strftime('%X')}] L {op}: {CTX.leaderboard.count()} "
                      f"row(s)")
            elif t == "start":
                try:
                    CTX.game = Game(m.get("workload", "light"),
                                    seed=int(m.get("seed", 12345)),
                                    config=m.get("config"))
                except Exception as exc:
                    print(f"invalid game config ({exc}); using defaults")
                    CTX.game = Game(m.get("workload", "light"),
                                    seed=int(m.get("seed", 12345)))
                CTX.resync, CTX.game_over_sent = False, False
                # WS3.3: an All Edge placement leaves X with L only, so a
                # start must not wake the renderer again.  WS3.5: a custom
                # chain keeps X listening for the stages Y routes to it.
                session.paused = False
                session.playing = not session.edge_mode or CTX.chain is not None
                if CTX.chain is not None:
                    CTX.chain_stats = ChannelStats()
                session.force_key = True
                out["queue"].clear()
                out["jpeg"] = None
                print(f"[{time.strftime('%X')}] game start: "
                      f"workload={CTX.game.workload.name} seed={CTX.game.seed} "
                      f"hp={CTX.game.player.max_hp} bots={CTX.game.workload.bots} "
                      f"obstacles={CTX.game.workload.obstacles}")
            elif t in ("in", "state"):
                if not session.playing:
                    continue
                if t == "in":
                    if session.paused or m["tick"] != CTX.game.tick + 1:
                        continue
                    # All Cloud: X runs A+B here, C below (same split as Y).
                    t_sim = time.perf_counter()
                    CTX.game.step_ab(m["keys"])
                    sim_ms = (time.perf_counter() - t_sim) * 1000
                else:
                    # Offload A/B: Y already ran A+B; restore its state and
                    # apply C here. effects=False keeps X's own particles.
                    CTX.game.restore(m["s"], effects=False)
                    sim_ms = None
                if True:
                    t_hit = time.perf_counter()
                    CTX.game.step_c()
                    hit_ms = (time.perf_counter() - t_hit) * 1000
                    if CTX.game.game_over and not CTX.game_over_sent:
                        CTX.game_over_sent, session.playing = True, False
                        await send(json.dumps({"t": "game_over",
                                               "score": CTX.game.score,
                                               "deaths": CTX.game.deaths}))
                    # render + encode costs ~6.5 ms at 720p/60 on the reference
                    # machine, so render every stream tick. Skipping a tick used
                    # to force an IDR, which caused 100-200 KB keyframe bursts
                    # and the latency/jitter spikes.
                    if (
                        not CTX.game.game_over
                        and CTX.game.tick % CTX.x_video["stream_every"] == 0
                        and session.streaming
                    ):
                        await emit_frame(CTX, session, m["seq"],
                                         {"sim_ms": sim_ms, "hit_ms": hit_ms})
                    if (t == "in" and m["tick"] > CTX.game.tick + 1
                            and (not CTX.resync
                                 or time.monotonic() - session.need_at > 2.0)):
                        CTX.resync, session.need_at = True, time.monotonic()
                        await send(json.dumps({"t": "need_snap"}))
    finally:
        rd.cancel()
        sd.cancel()
        stp.cancel()
        await asyncio.gather(rd, sd, stp, return_exceptions=True)
        print("Y disconnected")


async def main():
    os.makedirs("logs", exist_ok=True)
    CTX.leaderboard = Leaderboard(os.path.join("logs", "leaderboard.db"))
    print(f"L store: {os.path.abspath(CTX.leaderboard.path)} "
          f"({CTX.leaderboard.count()} row(s))")
    CTX.log_f = open(os.path.join("logs", "log_x.csv"), "w", newline="")
    CTX.log_w = csv.writer(CTX.log_f)
    CTX.log_w.writerow(["unix_time", "tick", "seq", "codec", "key",
                        "encode_ms", "frame_bytes"])

    if C.X_CODEC == "h264" and H264Encoder is not None:
        try:
            CTX.x_encoder = H264Encoder(CTX.x_video["size"], CTX.x_video["fps"],
                                        CTX.x_video["bitrate"], CTX.x_video["gop"],
                                        encoder=C.X_ENCODER,
                                        intra_refresh=C.X_INTRA_REFRESH)
            print(f"X video encoder: H.264 via {CTX.x_encoder.name} "
                  f"({CTX.x_video['size'][0]}x{CTX.x_video['size'][1]} @ "
                  f"{CTX.x_video['fps']} fps, "
                  f"{CTX.x_video['bitrate']} bps, GOP {CTX.x_video['gop']}, "
                  f"intra-refresh={'on' if C.X_INTRA_REFRESH else 'off'})")
        except Exception as exc:
            print(f"X video encoder: H.264 unavailable ({exc}); using JPEG")
            CTX.x_encoder = None
    else:
        print("X video encoder: JPEG (FYP_X_CODEC=jpeg or PyAV missing)")
    try:
        async with serve(handler, C.X_HOST, C.X_PORT, max_size=4 << 20, compression=None,
                         ping_interval=C.PING_INTERVAL, ping_timeout=C.PING_TIMEOUT):
            print(f"X ready: ws://{lan_ip()}:{C.X_PORT}  (listening on {C.X_HOST}:{C.X_PORT})")
            print(f"X tasks: {', '.join(CTX.placement_owner)} "
                  f"(placement is set by Y's router)")
            await asyncio.Future()
    finally:
        if CTX.x_encoder is not None:
            CTX.x_encoder.close()
        CTX.log_f.close()


try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
