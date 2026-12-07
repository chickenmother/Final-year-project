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
from common.display import window_target   # WS5: window policy (auto/fit/fixed)
from common.resources import ResourceSampler   # WS5 G: CPU/RSS per tier
from common.machine import MachineSampler     # WS6: what else shared the machine
from common.build import commit as build_commit   # WS6: which commit this process is
from common.inputs import pattern_keys, prune_sent   # WS4.3 input; WS6 history
hires_timer()

KEYMAP = (("w", pygame.K_w), ("a", pygame.K_a), ("s", pygame.K_s), ("d", pygame.K_d), (" ", pygame.K_SPACE))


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
    # WS5: window policy. "auto" follows the stream size (no per-frame scaling),
    # "fit" clamps to the desktop and scales, "fixed" keeps FYP_WIN_SIZE and
    # scales every frame (the old behaviour, useful to measure a limited client).
    display = {"mode": C.WIN_MODE, "size": tuple(screen.get_size()),
               "fixed": (C.WIN_W, C.WIN_H), "verify": 0}

    def apply_display(stream_size):
        """Resize the window for an incoming frame; returns the blit target."""
        nonlocal screen
        info = pygame.display.Info()
        desktop = (info.current_w, info.current_h)
        target = window_target(display["mode"], stream_size, display["fixed"],
                               desktop)
        if target != display["size"]:
            # A stream that needs the whole panel cannot live in a bordered
            # window (the title bar pushes it off-screen and the bottom is cut
            # away - that is what "cannot display well" meant at 1920x1080 on
            # the 1920x1080 laptop).  Borderless keeps it 1:1 and fully visible;
            # smaller streams keep a normal window so it can be moved.
            oversized = (target[0] >= desktop[0] - 8
                         or target[1] >= desktop[1] - 80)
            flags = pygame.NOFRAME if oversized else 0
            screen = pygame.display.set_mode(target, flags)
            display["size"] = target
            pygame.display.set_caption(
                f"Z - end node ({target[0]}x{target[1]}, {display['mode']}"
                f"{', borderless' if oversized else ''})")
            print(f"[{time.strftime('%X')}] display: {target[0]}x{target[1]} "
                  f"({display['mode']}, stream "
                  f"{int(stream_size[0])}x{int(stream_size[1])}"
                  f"{', borderless' if oversized else ''})")
            # WS5: the NOFRAME <-> windowed switch can leave the window hidden
            # (in the taskbar, drawn nowhere) or parked off-screen. Centre it
            # now, and keep checking the next few frames: Windows re-creates the
            # window asynchronously, so the wrong position often lands *after*
            # this call returns.
            ensure_visible(screen, centre=True, expect=target)
            display["verify"] = 5
        elif display.get("verify"):
            # Windows re-creates the window asynchronously, so a wrong position
            # can land *after* the resize call returned. Re-check for a few
            # frames (five, then stop - this must never run per frame for long).
            ensure_visible(screen, centre=display["verify"] == 5, expect=target)
            display["verify"] -= 1
        return target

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
    sent, st = {}, {"e2e": 0.0, "e2e_raw": 0.0, "rzy": 0.0, "want_idr": False,
                    "game_over": False, "score": 0, "deaths": 0,
                    "workload": "heavy", "pause_requested": False,
                    "return_to_menu": False, "test_mode": test_mode,
                    "test_state": "ready", "pattern": "strafe",
                    "test_t0": 0.0, "fps": 0.0, "decode": 0.0, "render": 0.0,
                    "censored": 0}
    z_game = None                            # WS5 client_render: local renderer
    seq, nframes, running = 0, 0, True
    pending_space, last_frame = False, None
    resources = ResourceSampler()
    machine_sampler = MachineSampler()           # WS6: the box itself
    res_at = [0.0, {"cpu": 0.0, "rss": None}]   # [last sample time, last values]
    st["cpus"] = resources.sample().get("cpus")  # WS5 G: sent once per session
    st["build"] = build_commit()                 # WS6: a stale pull is visible here
    st["decoder_changed"] = True                 # so the first message carries it

    def resource_sample():
        """This process's CPU/RSS, refreshed at most 4x/s (it is on the hot path)."""
        now = time.monotonic()
        if now - res_at[0] >= 0.25:
            view = resources.sample()
            res_at[0] = now
            machine_sampler.sample()                 # WS6: tick it, or summary()
                                                     # reports samples=0 and no busy %
            res_at[1] = {"cpu": view.get("cpu_avg") or 0.0,
                         "rss": view.get("rss_mb"),
                         "machine": machine_sampler.summary()}
        return res_at[1]

    _hwnd = [None]

    def is_foreground():
        """True when Z has keyboard focus - present is ~1.4 ms then, ~0.3 without.

        Cheap: one GetForegroundWindow call, at ~1 Hz.
        """
        try:
            import ctypes
            if _hwnd[0] is None:
                _hwnd[0] = pygame.display.get_wm_info().get("window") or 0
            return bool(_hwnd[0]) and bool(
                ctypes.windll.user32.GetForegroundWindow() == _hwnd[0])
        except Exception:
            return None

    def pump_events():
        """Returns False once the window was closed."""
        nonlocal pending_space, running
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                if not st["test_mode"]:
                    st["pause_requested"] = True
            if e.type == pygame.KEYDOWN and e.key == pygame.K_SPACE:
                if not st["test_mode"]:
                    pending_space = True    # a tap between two ticks must not be lost
            if e.type == pygame.KEYDOWN and e.key == pygame.K_F11:
                # WS5: manual recall. If the window ever hides itself, this shows,
                # sizes and re-centres it without restarting the client (and prints
                # the diagnostic so the cause is recorded in the console).
                ensure_visible(screen, centre=True, insist=True,
                               expect=(display.get("size") or screen.get_size()))
                print(f"[{time.strftime('%X')}] {window_report()}")
        return running

    async def input_loop(ws):
        nonlocal seq, pending_space
        nxt = time.monotonic()
        ping_every = max(1, C.Z_PING_EVERY * max(1, C.Z_INPUT_HZ // C.TICK_RATE))
        while (pump_events()
               and (st["test_mode"] or not st["game_over"])
               and (st["test_mode"] or st["test_state"] != "finished")):
            if st["test_mode"] and (st["game_over"] or st["test_state"]
                                    in ("ready", "finished")):
                # WS5: in a test session Z never leaves the socket between runs;
                # it idles here until Y's next `cmd: start` (which also resets
                # game_over/test_state), so a finished match cannot cost the
                # connection - or the next run.
                nxt = time.monotonic()
                await asyncio.sleep(1 / max(1, C.Z_INPUT_HZ))
                continue
            if st["test_state"] == "paused":
                nxt = time.monotonic()
                await asyncio.sleep(1 / max(1, C.Z_INPUT_HZ))
                continue
            if st.pop("pause_requested", False):
                await ws.send(json.dumps({"t": "pause"}))
                choice = pause_menu.run(last_frame, st["score"])
                if choice == "retry":
                    sent.clear()
                    seq = 0
                    pending_space = False
                    st.update(e2e=0.0, rzy=0.0, want_idr=False,
                              game_over=False, score=0, deaths=0)
                    await ws.send(json.dumps({"t": "start", "mode": "vs_bot",
                                              "workload": st["workload"], "seed": 12345,
                                              "config": game_config}))
                    continue
                if choice in ("menu", "exit") or choice is None:
                    if choice == "exit":
                        running = False
                    st["return_to_menu"] = True
                    return
                await ws.send(json.dumps({"t": "resume"}))
                continue
            if st["test_mode"]:
                elapsed = (time.monotonic() - st["test_t0"]
                           if st["test_t0"] else 0.0)
                keys = pattern_keys(st["pattern"], elapsed)
                pending_space = False
            else:
                k = pygame.key.get_pressed()
                keys = "".join(c for c, kc in KEYMAP if k[kc])
                if pending_space and " " not in keys:
                    keys += " "
                pending_space = False
            seq += 1
            now_sent = time.monotonic()
            sent[seq] = now_sent
            # Keep the history by TIME, not by sequence count. Counting entries is only
            # equivalent while inputs keep flowing at Z_INPUT_HZ: a stalled stream stops
            # the sequence but not the clock, and the old rule then kept frames whose
            # inputs were minutes old - measuring a latency that was already meaningless.
            if seq % 64 == 0:
                prune_sent(sent, now_sent, C.Z_INPUT_HISTORY_S)
            res = resource_sample()
            msg = {"keys": keys, "n": seq, "e2e": st["e2e"],
                   "e2e_raw": round(st.get("e2e_raw", 0.0), 1),
                   "rzy": round(st["rzy"], 1),
                   "fps": round(st.get("fps", 0.0), 1),
                   "decode": round(st.get("decode", 0.0), 1),
                   "render": round(st.get("render", 0.0), 1),
                   "present": round(st.get("present", 0.0), 1),
                   "copy": round(st.get("copy", 0.0), 1),
                   # frames whose input had already left the history: their
                   # latency was NOT measured (see the elif in paint())
                   "censored": int(st.get("censored", 0)),
                   "cpu": round(res["cpu"], 3),
                   "rss": res["rss"],
                   "display": {"mode": display["mode"],
                               "size": list(display["size"] or display["fixed"])}}
            if seq % 60 == 0:                    # WS6: at ~1 Hz, with the machine
                msg["focus"] = is_foreground()  # block: focus explains present
            if seq % 60 == 0:                    # WS6: machine load at ~1 Hz - it
                msg["machine"] = res.get("machine")   # would otherwise inflate
                                                     # the state-channel byte count
            if st.pop("want_idr", False):        # the decoder lost its reference
                msg["want_idr"] = True
            if st.pop("decoder_changed", False):  # report the codec once, not 120x/s
                msg["decoder"] = st.get("decoder")
                msg["cpus"] = st.get("cpus")      # WS5 G: logical CPUs, once
                msg["build"] = st.get("build")    # WS6: the commit Z runs, once
            if seq % ping_every == 0:            # ~10 probes/s, independent of input rate
                msg["pts"] = time.monotonic()
            await ws.send(json.dumps(msg))
            nxt += 1 / C.Z_INPUT_HZ
            await asyncio.sleep(max(0, nxt - time.monotonic()))

    async def receiver(ws):
        nonlocal nframes, last_frame, seq, pending_space
        overlay = shadow = None
        last_src = last_codec = None
        decoder = None
        dec_src = None
        need_key = True                          # wait for an IDR before decoding P-frames
        last_tick = None
        last_seq = None
        strides = {}                             # WS3.5: declared stream stride
        fps_count, fps_t0, fps_value = 0, None, None

        async def present_state(m):
            """WS5 client_render: draw the state Y sent (D and E are ours).

            The snapshot is the one Y just stepped, so the picture is identical;
            what travels is a few KB of JSON instead of encoded pixels, and the
            only cost on this machine is restore + render.
            """
            nonlocal z_game, last_seq
            try:
                tick, s, size, snapshot = P.parse_client_state(m)
            except P.PipelineError as exc:
                print(f"[{time.strftime('%X')}] state: {exc}")
                return
            t0 = time.perf_counter()
            if z_game is None:
                from game.simulation import Game
                # Same config file as Y; the safe-test overlay only changes hp
                # and damage numbers, so the picture matches Y's tick.
                z_game = Game(str(snapshot.get("workload") or "light"),
                              config=game_config)
                print(f"[{time.strftime('%X')}] client_render: drawing "
                      f"{size[0]}x{size[1]} locally (no encoder)")
            z_game.restore(snapshot, effects=False)
            target = apply_display(size)
            surface = z_game.render_surface(target, smooth=False)
            render_ms = (time.perf_counter() - t0) * 1000
            st["render"] = render_ms
            first = 1 if s != last_seq else 0
            last_seq = s
            paint(surface, s, tick, "state", "Z", render_ms, first)

        def paint(img, s, tick, codec, src, cost_ms, first):
            """Blit one image/state, sample latency, refresh overlay, flip."""
            nonlocal last_frame, nframes, last_src, last_codec
            nonlocal overlay, shadow, fps_count, fps_t0, fps_value
            col = (80, 255, 120) if src == "X" else (255, 170, 50)
            t_present = time.perf_counter()
            last_frame = img
            screen.blit(img, (0, 0))
            t0 = sent.get(s)
            if t0:
                ms = (time.monotonic() - t0) * 1000
                if first:    # only the first frame for an input is the real latency
                    # EMA for the dashboard/panel, raw for the report: an EMA
                    # damps p90/p99 and smears every delay step (WS4.2).
                    st["e2e"] = ms if not st["e2e"] else 0.9 * st["e2e"] + 0.1 * ms
                    st["e2e_raw"] = ms
                log.writerow([round(time.time(), 3), src, codec, tick, first,
                              round(ms, 1), round(cost_ms, 1),
                              round(st["rzy"], 1)])
            elif first and s >= st.get("run_seq0", 0):
                # The frame arrived after its input left the history. Counting it is the
                # difference between "latency was never measured" and a number that reads
                # like a fast frame: a censored row is a floor, not a measurement.
                # Frames from the PREVIOUS run carry older sequence numbers and are not
                # censored latency - counting them inflated every run after the first
                # (1, 2, 3 ... 8 across a session).
                st["censored"] = st.get("censored", 0) + 1
            nframes += 1
            fps_count += 1
            now = time.monotonic()
            if fps_t0 is None:
                fps_t0 = now
            elif now - fps_t0 >= 1.0:
                fps_value = fps_count / (now - fps_t0)
                fps_count, fps_t0 = 0, now
                st["fps"] = fps_value
            if nframes % 30 == 0:
                log_f.flush()
            # the overlay only needs refreshing a few times per second
            if overlay is None or src != last_src or codec != last_codec or nframes % 12 == 0:
                if codec == "state":
                    txt = (f"CLIENT RENDER (state)   input->display "
                           f"{st['e2e']:.0f} ms   Y link {st['rzy']:.0f} ms"
                           f"   render {cost_ms:.1f} ms")
                else:
                    txt = (f"{'CLOUD X' if src == 'X' else 'EDGE Y'} "
                           f"({'H.264' if codec == 'h264' else 'JPEG'})"
                           f"   input->display {st['e2e']:.0f} ms   "
                           f"Y link {st['rzy']:.0f} ms")
                if st["test_mode"]:
                    elapsed = (time.monotonic() - st["test_t0"]
                               if st["test_t0"] else 0.0)
                    txt = (f"TEST {st['test_state'].upper():<8} "
                           f"{elapsed:5.1f}s   " + txt)
                shadow = font.render(txt, True, (0, 0, 0))
                overlay = font.render(txt, True, col)
                last_src, last_codec = src, codec
            screen.blit(shadow, (11, 11))
            screen.blit(overlay, (10, 10))
            fps_label = "-- FPS" if fps_value is None else f"{fps_value:.0f} FPS"
            fps_text = font.render(fps_label, True, col)
            fps_shadow = font.render(fps_label, True, (0, 0, 0))
            fps_x = screen.get_width() - fps_text.get_width() - 11
            screen.blit(fps_shadow, (fps_x + 1, 11))
            screen.blit(fps_text, (fps_x, 10))
            pygame.display.flip()
            # WS5 G: what the client actually pays to put the frame on screen
            # (software blit + SDL present + the overlay text). This is the
            # number that made 1080p60 impossible, previously only inferred.
            st["present"] = (time.perf_counter() - t_present) * 1000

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
                    # WS5 G: averages must cover the run, not the process life
                    resources.reset()
                    machine_sampler.reset()   # WS6
                    res_at[0] = 0.0
                elif kind == "render":
                    # WS5 render load: N x the raster work per frame, same pixels.
                    try:
                        from game.render import set_overdraw
                        applied = set_overdraw(m.get("overdraw", 1))
                    except Exception as exc:
                        applied = 1
                        print(f"[{time.strftime('%X')}] overdraw not applied: {exc!r}")
                    print(f"[{time.strftime('%X')}] render overdraw x{applied}")
                elif kind == "display":
                    # WS5: runtime window policy from the panel/Y.
                    mode = str(m.get("mode") or display["mode"]).lower()
                    if mode not in ("auto", "fit", "fixed"):
                        mode = "auto"
                    if mode == "fixed" and m.get("size"):
                        try:
                            display["fixed"] = (int(m["size"][0]),
                                                int(m["size"][1]))
                        except (TypeError, ValueError, IndexError):
                            pass
                    display["mode"] = mode
                    display["size"] = None       # force a re-apply next frame
                    print(f"[{time.strftime('%X')}] display policy: {mode} "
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
                        # WS5: this is where the window was found 17x40 - a
                        # *minimised* window's icon rect, which centring turned
                        # into a tiny invisible window. Restore it at the right
                        # size and keep it above the console.
                        if stay_on_top:
                            ensure_visible(screen, centre=True, insist=True,
                                           expect=(display.get("size")
                                                   or screen.get_size()))
                            keep_on_top(True)
                        test_config = game_config
                        if m.get("safe"):
                            # WS3.4.1: Y overlays a measurement-safe player so
                            # the match cannot end before duration_s.
                            test_config = normalize_config(
                                merge_config(game_config, m["safe"]))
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
                        st["censored"] = 0          # WS6: per-run counter
                        st["run_seq0"] = seq + 1    # older seqs belong to the last run
                        # WS5 G: these costs belong to THIS run. decode/copy/
                        # render/present are written only when a frame (or a
                        # state message) arrives, so without this a run that
                        # never decodes - client_render - reported the decode and
                        # copy of the last video frame from before the test.
                        st.update(e2e=0.0, e2e_raw=0.0, rzy=0.0, want_idr=False,
                                  game_over=False, score=0, deaths=0,
                                  return_to_menu=False, decode=0.0, copy=0.0,
                                  render=0.0, present=0.0)
                        sent.clear()
                        seq = 0
                        pending_space = False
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
            target = apply_display(img.get_size())
            if img.get_size() != target:
                img = pygame.transform.scale(img, target)
            paint(img, s, tick, codec, src, decode_ms, first)

        print(f"[{time.strftime('%X')}] receiver: connection closed "
              f"(test_mode={st['test_mode']}, "
              f"state={st['test_state']}, game_over={st['game_over']})")

    async def idle(text):
        """Keep the window alive (and say why) while Y is unreachable."""
        while running:
            pump_events()
            if last_frame is not None:
                screen.blit(last_frame, (0, 0))
            screen.blit(font.render(text, True, (255, 80, 80)), (10, 10))
            pygame.display.flip()
            await asyncio.sleep(0.1)

    async def session(ws):
        tasks = [asyncio.create_task(input_loop(ws), name="input"),
                 asyncio.create_task(receiver(ws), name="receiver")]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if not t.cancelled() and t.exception() is None:
                    # A silent early return is what made Z reconnect in a loop
                    # ("test mode: connected" forever): name the task so the
                    # console says why a session ended (WS5).
                    print(f"[{time.strftime('%X')}] session: {t.get_name()} "
                          f"ended (clean return)")
                else:
                    print(f"[{time.strftime('%X')}] session: {t.get_name()} "
                          f"ended (cancelled={t.cancelled()}, "
                          f"exc={t.exception()!r})")
                t.result()                    # re-raise a real error; a clean QUIT just returns
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    last_result, status = None, None
    auto = os.environ.get("FYP_SKIP_MENU") == "1"
    auto_workload = os.environ.get("FYP_MENU_WORKLOAD", game_config["default_workload"])
    pending_workload = None
    try:
        if test_mode:
            # Unattended mode: no menu. Connect, advertise capabilities, then wait
            # for Y to drive test start/pause/resume/stop commands.
            while running:
                if not pump_events():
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
                if not running:
                    break
                await asyncio.sleep(1.0)
            return
        while running:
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
                updated = config_menu.run(game_config)
                if config_menu.quit:
                    break
                game_config = normalize_config(updated)
                menu = Menu(screen, font, game_config)
                status = None
                continue
            if not choice or choice.get("action") != "start":
                break

            game_config = normalize_config(choice.get("config") or game_config)
            workload = choice.get("workload", game_config["default_workload"])
            st.update(e2e=0.0, rzy=0.0, want_idr=False, game_over=False,
                      score=0, deaths=0, workload=workload,
                      pause_requested=False, return_to_menu=False)
            sent.clear()
            pending_space = False
            status = None
            try:
                async with connect(C.Y_URI, max_size=4 << 20, compression=None,
                                   ping_interval=C.PING_INTERVAL, ping_timeout=C.PING_TIMEOUT) as ws:
                    print(f"connected to Y at {C.Y_URI}")
                    await ws.send(json.dumps({"t": "hello", "h264": H264Decoder is not None}))
                    await ws.send(json.dumps({"t": "start", "mode": "vs_bot",
                                              "workload": workload, "seed": 12345,
                                              "config": game_config}))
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
                elif running:
                    status = "session ended"
    finally:
        log_f.close()
        pygame.quit()


if __name__ == "__main__":         # importable for tests (WS5 display policy)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
