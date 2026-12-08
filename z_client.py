"""END NODE Z (laptop B): samples keyboard, shows frames. NO game logic.
Does not need Pillow or the images. H.264 frames are decoded with PyAV."""
import asyncio, csv, io, json, os, struct, time
import pygame
from websockets.exceptions import ConnectionClosed
from websockets.asyncio.client import connect
from common import config as C
from common import pipeline as P            # WS5: client_render state channel
from game.settings import load_config, merge_config, normalize_config
from ui.config_menu import ConfigMenu
from ui.leaderboard import LeaderboardScreen
from ui.menu import Menu
from ui.overlay import GameOverMenu, PauseMenu
try:
    from common.video import H264Decoder, needs_resync
except ImportError:                      # PyAV not installed: JPEG only
    H264Decoder = None
from common.win import (dpi_aware, ensure_visible, hires_timer, keep_on_top,
                        window_report)
from common.build import commit as build_commit   # WS6: which commit this process is
from common.inputs import pattern_keys, prune_sent   # WS4.3 input; WS6 history
from Client_Z import (
    KEYMAP,
    ClientContext,
    PainterState,
    apply_display as _apply_display,
    apply_display_policy,
    default_client_state,
    default_display_state,
    is_foreground as _is_foreground,
    paint_frame,
    pump_events as _pump_events,
    sample_resources,
)
hires_timer()


async def fetch_leaderboard(top=10, timeout=4.0):
    """Ask Y for L's top rows (WS3.4); returns ``(rows, error, count)``."""
    end = time.monotonic() + timeout
    try:
        async with connect(C.Y_URI, max_size=1 << 20, compression=None,
                           ping_interval=C.PING_INTERVAL,
                           ping_timeout=C.PING_TIMEOUT) as ws:
            await ws.send(json.dumps({"t": "hello",
                                      "h264": H264Decoder is not None}))
            await ws.send(json.dumps({"t": "version"}))     # old-Y detection
            await ws.send(json.dumps({"t": "leaderboard_get", "top": top}))
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return ([], "Y did not answer in time (is Middle Y "
                                "running the current build?)", None)
                raw = await asyncio.wait_for(ws.recv(), timeout=left)
                if not isinstance(raw, (str, bytes, bytearray)):
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("t") == "version" and not msg.get("leaderboard"):
                    return [], (f"Middle Y is an older build ({msg.get('y')}); "
                                f"restart it from the current code"), None
                if msg.get("t") == "leaderboard":
                    return (msg.get("rows") or [], msg.get("error"),
                            msg.get("count"))
    except ConnectionClosed:
        return [], ("Middle Y closed the link — it is probably an older build; "
                    "restart it from the current code"), None
    except (OSError, asyncio.TimeoutError) as exc:
        return [], f"Y unavailable ({type(exc).__name__})", None


async def main():
    dpi_aware()          # WS5: before pygame.init - window sizes must be real pixels
    if os.environ.get("FYP_DEBUG_WS"):
        # FYP_DEBUG_WS=1 shows websockets' own close/ping logging, which is the
        # only way to see *why* a session ended when no message caused it.
        import logging
        logging.basicConfig(level=logging.DEBUG,
                            format="ws %(levelname)s %(message)s")
    pygame.init()
    screen = pygame.display.set_mode((C.WIN_W, C.WIN_H))
    pygame.display.set_caption("Z - end node (WASD + SPACE)")
    ensure_visible(screen, centre=True, insist=True,
                   expect=screen.get_size())   # WS5: show it, size it, raise it
    print(f"[{time.strftime('%X')}] {window_report()}")
    # WS5: in test mode the client is the thing being watched, so keep it above
    # the console it was launched from (that was the "it disappeared, still in
    # the taskbar" report - the window was fine, just covered).
    stay_on_top = (os.environ.get("FYP_TEST") == "1"
                   and os.environ.get("FYP_WIN_TOPMOST", "1") != "0")
    if stay_on_top:
        keep_on_top(True)
        print(f"[{time.strftime('%X')}] window pinned on top (test mode; "
              f"FYP_WIN_TOPMOST=0 to disable)")

    font = pygame.font.SysFont("consolas", max(18, int(C.WIN_H / 36)))
    game_config = load_config()
    menu = Menu(screen, font, game_config)
    config_menu = ConfigMenu(screen, font)
    pause_menu = PauseMenu(screen, font)
    gameover_menu = GameOverMenu(screen, font)
    leaderboard_screen = LeaderboardScreen(screen, font)
    os.makedirs("logs", exist_ok=True)
    log_f = open(os.path.join("logs", "log_z.csv"), "w", newline="")
    log = csv.writer(log_f)
    log.writerow(["unix_time", "source", "codec", "tick", "first",
                  "e2e_ms", "decode_ms", "rtt_zy_ms"])

    test_mode = os.environ.get("FYP_TEST") == "1"
    ctx = ClientContext(
        screen=screen,
        font=font,
        game_config=game_config,
        display=default_display_state(screen.get_size()),
        st=default_client_state(test_mode=test_mode),
        stay_on_top=stay_on_top,
        log_f=log_f,
        log=log,
        menu=menu,
        config_menu=config_menu,
        pause_menu=pause_menu,
        gameover_menu=gameover_menu,
        leaderboard_screen=leaderboard_screen,
    )
    st = ctx.st
    sent = ctx.sent
    display = ctx.display
    st["cpus"] = ctx.resources.sample().get("cpus")  # WS5 G: sent once per session
    st["build"] = build_commit()                 # WS6: a stale pull is visible here
    st["decoder_changed"] = True                 # so the first message carries it

    async def input_loop(ws):
        ping_every = max(1, C.Z_PING_EVERY * max(1, C.Z_INPUT_HZ // C.TICK_RATE))
        nxt = time.monotonic()
        while (_pump_events(ctx)
               and (st["test_mode"] or not st["game_over"])
               and (st["test_mode"] or st["test_state"] != "finished")):
            if st["test_mode"] and (st["game_over"] or st["test_state"]
                                    in ("ready", "finished")):
                nxt = time.monotonic()
                await asyncio.sleep(1 / max(1, C.Z_INPUT_HZ))
                continue
            if st["test_state"] == "paused":
                nxt = time.monotonic()
                await asyncio.sleep(1 / max(1, C.Z_INPUT_HZ))
                continue
            if st.pop("pause_requested", False):
                await ws.send(json.dumps({"t": "pause"}))
                choice = pause_menu.run(ctx.last_frame, st["score"])
                if choice == "retry":
                    sent.clear()
                    ctx.seq = 0
                    ctx.pending_space = False
                    st.update(e2e=0.0, rzy=0.0, want_idr=False,
                              game_over=False, score=0, deaths=0)
                    await ws.send(json.dumps({"t": "start", "mode": "vs_bot",
                                              "workload": st["workload"], "seed": 12345,
                                              "config": ctx.game_config}))
                    continue
                if choice in ("menu", "exit") or choice is None:
                    if choice == "exit":
                        ctx.running = False
                    st["return_to_menu"] = True
                    return
                await ws.send(json.dumps({"t": "resume"}))
                continue
            if st["test_mode"]:
                elapsed = (time.monotonic() - st["test_t0"]
                           if st["test_t0"] else 0.0)
                keys = pattern_keys(st["pattern"], elapsed)
                ctx.pending_space = False
            else:
                k = pygame.key.get_pressed()
                keys = "".join(c for c, kc in KEYMAP if k[kc])
                if ctx.pending_space and " " not in keys:
                    keys += " "
                ctx.pending_space = False
            ctx.seq += 1
            now_sent = time.monotonic()
            sent[ctx.seq] = now_sent
            if ctx.seq % 64 == 0:
                prune_sent(sent, now_sent, C.Z_INPUT_HISTORY_S)
            res = sample_resources(ctx)
            msg = {"keys": keys, "n": ctx.seq, "e2e": st["e2e"],
                   "e2e_raw": round(st.get("e2e_raw", 0.0), 1),
                   "rzy": round(st["rzy"], 1),
                   "fps": round(st.get("fps", 0.0), 1),
                   "decode": round(st.get("decode", 0.0), 1),
                   "render": round(st.get("render", 0.0), 1),
                   "present": round(st.get("present", 0.0), 1),
                   "copy": round(st.get("copy", 0.0), 1),
                   "censored": int(st.get("censored", 0)),
                   "cpu": round(res["cpu"], 3),
                   "rss": res["rss"],
                   "display": {"mode": display["mode"],
                               "size": list(display["size"] or display["fixed"])}}
            if ctx.seq % 60 == 0:
                msg["focus"] = _is_foreground(ctx)
                msg["machine"] = res.get("machine")
            if st.pop("want_idr", False):
                msg["want_idr"] = True
            if st.pop("decoder_changed", False):
                msg["decoder"] = st.get("decoder")
                msg["cpus"] = st.get("cpus")
                msg["build"] = st.get("build")
            if ctx.seq % ping_every == 0:
                msg["pts"] = time.monotonic()
            await ws.send(json.dumps(msg))
            nxt += 1 / C.Z_INPUT_HZ
            await asyncio.sleep(max(0, nxt - time.monotonic()))

    async def receiver(ws):
        painter = PainterState()
        decoder = None
        dec_src = None
        need_key = True
        last_tick = None
        last_seq = None
        strides = {}

        async def present_state(m):
            nonlocal last_seq
            try:
                tick, s, size, snapshot = P.parse_client_state(m)
            except P.PipelineError as exc:
                print(f"[{time.strftime('%X')}] state: {exc}")
                return
            t0 = time.perf_counter()
            if ctx.z_game is None:
                from game.simulation import Game
                ctx.z_game = Game(str(snapshot.get("workload") or "light"),
                                  config=ctx.game_config)
                print(f"[{time.strftime('%X')}] client_render: drawing "
                      f"{size[0]}x{size[1]} locally (no encoder)")
            ctx.z_game.restore(snapshot, effects=False)
            target = _apply_display(ctx, size)
            surface = ctx.z_game.render_surface(target, smooth=False)
            render_ms = (time.perf_counter() - t0) * 1000
            st["render"] = render_ms
            first = 1 if s != last_seq else 0
            last_seq = s
            paint_frame(ctx, painter, surface, s, tick, "state", "Z", render_ms, first)

        async for msg in ws:
            if isinstance(msg, str):
                m = json.loads(msg)
                kind = m.get("t")
                if kind == "pong":               # Z<->Y latency probe
                    ms = (time.monotonic() - m["ts"]) * 1000
                    st["rzy"] = ms if not st["rzy"] else 0.8 * st["rzy"] + 0.2 * ms
                elif kind == "stride":
                    # WS3.5: the sender states how many ticks it skips.
                    # 0 = irregular cadence (stage chain): a tick gap is normal
                    # and must not trigger the IDR/freeze loop.
                    strides[m.get("src")] = int(m.get("n", 0))
                elif kind == "reset_resources":
                    ctx.resources.reset()
                    ctx.machine_sampler.reset()
                    ctx.res_at[0] = 0.0
                elif kind == "render":
                    try:
                        from game.render import set_overdraw
                        applied = set_overdraw(m.get("overdraw", 1))
                    except Exception as exc:
                        applied = 1
                        print(f"[{time.strftime('%X')}] overdraw not applied: {exc!r}")
                    print(f"[{time.strftime('%X')}] render overdraw x{applied}")
                elif kind == "display":
                    apply_display_policy(display, m)
                    print(f"[{time.strftime('%X')}] display policy: {display['mode']} "
                          f"(fixed {display['fixed'][0]}x"
                          f"{display['fixed'][1]})")
                elif kind == "state":
                    # WS5 client_render: Y ships the snapshot and Z draws it.
                    await present_state(m)
                elif kind == "game_over":
                    st["game_over"] = True
                    st["score"] = int(m.get("score", 0))
                    st["deaths"] = int(m.get("deaths", 0))
                    print(f"game over: score={st['score']} "
                          f"(test_mode={st['test_mode']})")
                    if st["test_mode"]:
                        # WS5: stay on the socket.  Returning here tore the
                        # session down every time a match ended (Y forwards X's
                        # game_over), and Z then reconnected in a loop - the
                        # console showed "test mode: connected" forever and Y's
                        # next `cmd: start` could land on a socket about to die.
                        continue
                    return
                elif kind == "test":
                    cmd = m.get("cmd")
                    if cmd == "start":
                        if ctx.stay_on_top:
                            ensure_visible(ctx.screen, centre=True, insist=True,
                                           expect=(display.get("size")
                                                   or ctx.screen.get_size()))
                            keep_on_top(True)
                        test_config = ctx.game_config
                        if m.get("safe"):
                            test_config = normalize_config(
                                merge_config(ctx.game_config, m["safe"]))
                            print(f"[{time.strftime('%X')}] test-safe config: "
                                  f"hp={test_config['player']['max_hp']}, "
                                  f"obstacle_damage="
                                  f"{test_config['player']['obstacle_damage']}, "
                                  f"bot_damage="
                                  f"{test_config['player']['bot_damage']}, "
                                  f"bot_bullet_damage="
                                  f"{test_config['bot']['bullet_damage']}")
                        st["workload"] = m.get("workload", "light")
                        st["pattern"] = m.get("pattern", st["pattern"])
                        st["test_state"] = "running"
                        st["test_t0"] = time.monotonic()
                        st["censored"] = 0
                        st["run_seq0"] = ctx.seq + 1
                        st.update(e2e=0.0, e2e_raw=0.0, rzy=0.0, want_idr=False,
                                  game_over=False, score=0, deaths=0,
                                  return_to_menu=False, decode=0.0, copy=0.0,
                                  render=0.0, present=0.0)
                        sent.clear()
                        ctx.seq = 0
                        ctx.pending_space = False
                        last_seq = None
                        last_tick = None
                        need_key = True
                        print(f"[{time.strftime('%X')}] test start: "
                              f"{st['workload']} / {st['pattern']}")
                        await ws.send(json.dumps({"t": "start", "mode": "vs_bot",
                                                  "workload": st["workload"],
                                                  "seed": int(m.get("seed", 12345)),
                                                  "config": test_config}))
                    elif cmd == "pause":
                        st["test_state"] = "paused"
                    elif cmd == "resume":
                        st["test_state"] = "running"
                    elif cmd == "pattern":
                        st["pattern"] = m.get("pattern", st["pattern"])
                    elif cmd == "stop":
                        st["test_state"] = "finished"
                        st["return_to_menu"] = True
                        print(f"[{time.strftime('%X')}] test stopped")
                        if not st["test_mode"]:
                            return          # interactive: back to the menu
                        # WS5: in test mode stay on this socket. Dropping the
                        # session made Z reconnect a second or two later, and the
                        # next `cmd: start` could be written into the dying socket
                        # - which is how the second run of a session timed out with
                        # "End Z did not start the match".
                        continue
                continue
            src = chr(msg[0])
            if st["test_mode"] and (st["game_over"]
                                    or st["test_state"] in ("ready", "finished")):
                # WS5: between tests, drop frames instead of decoding them. A
                # saturated client (1080p into a smaller window) otherwise drains
                # its socket one decode at a time, and the `test start` control
                # message queued behind the backlog never arrives in time
                # ("End Z did not start the match").
                continue
            if src in ("x", "y"):
                # H.264: source | keyframe flag | tick | seq | payload
                codec = "h264"
                if H264Decoder is None:
                    continue
                keyframe = bool(msg[1])
                tick, s = struct.unpack("!II", msg[2:10])
                payload = msg[10:]
                if decoder is None or dec_src != src:
                    decoder, dec_src, need_key = H264Decoder(C.Z_DECODER), src, True
                    st["decoder"], st["decoder_changed"] = decoder.name, True
                    print(f"[{time.strftime('%X')}] H.264 decoder: {decoder.name}"
                          f"{'' if decoder.software else ' (hardware)'}")
                    last_tick = None
                # The sender may stream every Nth tick (Y: 2, X: 1), and a
                # stage chain declares 0 = irregular. Only a jump larger than
                # the declared stride is a dropped frame, not a normal step.
                step = strides.get(src)
                if step is None:
                    step = C.X_STREAM_EVERY if src == "x" else C.Y_STREAM_EVERY
                jump = (last_tick is not None
                        and (tick < last_tick
                             or (step and tick > last_tick + step)))
                if jump:
                    if not need_key:
                        st["want_idr"] = True    # a frame was dropped: ask for an IDR
                    need_key = True              # do not draw until a clean reference arrives
                last_tick = tick
                if C.X_INTRA_REFRESH and src == "x":
                    # Intra-refresh has no periodic IDR. Keep decoding through
                    # a gap and let the rolling refresh repair the picture.
                    need_key = False
                if need_key and not keyframe:
                    continue
                if keyframe:
                    need_key = False
                    # With intra-refresh x264 still flags some refresh points as
                    # keyframes; resetting the decoder there loses the rolling
                    # reference and freezes half the frames. Only reset for a
                    # normal GOP stream.
                    if not (C.X_INTRA_REFRESH and src == "x"):
                        decoder.reset()
                t_dec = time.perf_counter()
                # Decode off the event loop so the 120 Hz input sampler keeps
                # running while a 720p frame is decoded.
                frames = await asyncio.to_thread(decoder.decode, payload)
                decode_ms = (time.perf_counter() - t_dec) * 1000
                if not frames:
                    continue
                pil = frames[-1]
                if needs_resync(st.get("frame_size"), pil):
                    # WS6: the stream changed resolution under a live decoder. Without this the
                    # client kept its old context and presented nothing while X believed it was
                    # streaming - measured at 0 fps on every resolution change.
                    st["frame_size"] = (pil.width, pil.height)
                    decoder = H264Decoder(C.Z_DECODER)
                    dec_src, need_key = src, True
                    st["want_idr"] = True
                    st["decoder"], st["decoder_changed"] = decoder.name, True
                    print("[%s] stream resized to %dx%d: decoder reset, keyframe requested"
                          % (time.strftime("%X"), pil.width, pil.height))
                else:
                    st["frame_size"] = (pil.width, pil.height)
                # WS5 G: the copy out of PIL is its own cost (6.2 MB at 1080p)
                # and was previously hidden inside the inferred "present" time.
                t_copy = time.perf_counter()
                raw = pil.tobytes()
                copy_ms = (time.perf_counter() - t_copy) * 1000
                st["copy"] = copy_ms
                img = pygame.image.frombuffer(raw, pil.size, "RGB")
                src = src.upper()                # overlay/log use X/Y
            else:
                # JPEG: source | tick | seq | payload
                codec = "jpeg"
                tick, s = struct.unpack("!II", msg[1:9])
                t_dec = time.perf_counter()
                img = pygame.image.load(io.BytesIO(msg[9:]), "f.jpg")
                decode_ms = (time.perf_counter() - t_dec) * 1000
            first = 1 if s != last_seq else 0
            last_seq = s
            st["decode"] = decode_ms
            target = _apply_display(ctx, img.get_size())
            if img.get_size() != target:
                img = pygame.transform.scale(img, target)
            paint_frame(ctx, painter, img, s, tick, codec, src, decode_ms, first)

        print(f"[{time.strftime('%X')}] receiver: connection closed "
              f"(test_mode={st['test_mode']}, "
              f"state={st['test_state']}, game_over={st['game_over']})")

    async def session(ws):
        tasks = [asyncio.create_task(input_loop(ws), name="input"),
                 asyncio.create_task(receiver(ws), name="receiver")]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if not t.cancelled() and t.exception() is None:
                    print(f"[{time.strftime('%X')}] session: {t.get_name()} "
                          f"ended (clean return)")
                else:
                    print(f"[{time.strftime('%X')}] session: {t.get_name()} "
                          f"ended (cancelled={t.cancelled()}, "
                          f"exc={t.exception()!r})")
                t.result()
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    last_result, status = None, None
    auto = os.environ.get("FYP_SKIP_MENU") == "1"
    auto_workload = os.environ.get("FYP_MENU_WORKLOAD", ctx.game_config["default_workload"])
    pending_workload = None
    try:
        if test_mode:
            while ctx.running:
                if not _pump_events(ctx):
                    break
                try:
                    async with connect(C.Y_URI, max_size=4 << 20, compression=None,
                                       ping_interval=C.PING_INTERVAL,
                                       ping_timeout=C.PING_TIMEOUT) as ws:
                        print(f"test mode: connected to Y at {C.Y_URI}")
                        await ws.send(json.dumps({"t": "hello",
                                                  "h264": H264Decoder is not None}))
                        st.update(test_state="ready", test_t0=0.0,
                                  return_to_menu=False, game_over=False)
                        await session(ws)
                except (OSError, ConnectionClosed) as e:
                    print(f"Y link down ({e!r})")
                if not ctx.running:
                    break
                await asyncio.sleep(1.0)
            return
        while ctx.running:
            if pending_workload is not None:
                choice = {"action": "start", "workload": pending_workload}
                pending_workload = None
            elif auto:
                choice = {"action": "start", "workload": auto_workload}
                auto = False
            else:
                choice = menu.run(last_result, status)
            if choice and choice.get("action") == "leaderboard":
                rows, error, count = await fetch_leaderboard()
                leaderboard_screen.run(rows, error, count)
                continue
            if choice and choice.get("action") == "config":
                updated = config_menu.run(ctx.game_config)
                if config_menu.quit:
                    break
                ctx.game_config = normalize_config(updated)
                menu = Menu(ctx.screen, font, ctx.game_config)
                status = None
                continue
            if not choice or choice.get("action") != "start":
                break

            ctx.game_config = normalize_config(choice.get("config") or ctx.game_config)
            workload = choice.get("workload", ctx.game_config["default_workload"])
            st.update(e2e=0.0, rzy=0.0, want_idr=False, game_over=False,
                      score=0, deaths=0, workload=workload,
                      pause_requested=False, return_to_menu=False)
            sent.clear()
            ctx.pending_space = False
            status = None
            try:
                async with connect(C.Y_URI, max_size=4 << 20, compression=None,
                                   ping_interval=C.PING_INTERVAL, ping_timeout=C.PING_TIMEOUT) as ws:
                    print(f"connected to Y at {C.Y_URI}")
                    await ws.send(json.dumps({"t": "hello", "h264": H264Decoder is not None}))
                    await ws.send(json.dumps({"t": "start", "mode": "vs_bot",
                                              "workload": workload, "seed": 12345,
                                              "config": ctx.game_config}))
                    await session(ws)
            except (OSError, ConnectionClosed) as e:
                print(f"Y link down ({e!r})")
                status = f"Y link down: {e!r}"
            else:
                if st.get("return_to_menu"):
                    status = "returned to menu"
                elif st["game_over"]:
                    last_result = st["score"]
                    action = gameover_menu.run(st["score"], workload, st["deaths"])
                    if action == "retry":
                        pending_workload = workload
                    elif action == "exit":
                        break
                    else:
                        status = f"game over - score {last_result}"
                elif ctx.running:
                    status = "session ended"
    finally:
        log_f.close()
        pygame.quit()


if __name__ == "__main__":         # importable for tests (WS5 display policy)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
