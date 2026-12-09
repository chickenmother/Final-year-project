"""WebSocket session loops, input sampler, leaderboard fetch, and mode runners for End Z."""
from __future__ import annotations

import asyncio
import json
import os
import time
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed
import pygame

from common import config as C
from common.inputs import pattern_keys, prune_sent
from common.win import ensure_visible, keep_on_top
from game.settings import merge_config, normalize_config
from ui.menu import Menu
from Client_Z.decoder import (
    DecoderState,
    H264Decoder,
    decode_h264_frame,
    decode_jpeg_frame,
    present_client_state,
)
from Client_Z.display import (
    apply_display,
    paint_frame,
    paint_ready_screen,
    pump_events,
)
from Client_Z.state import (
    KEYMAP,
    ClientContext,
    PainterState,
    apply_display_policy,
    is_foreground,
    sample_resources,
)


async def fetch_leaderboard(top: int = 10, timeout: float = 4.0, connect_fn=None):
    """Ask Y for L's top rows (WS3.4); returns ``(rows, error, count)``."""
    conn = connect if connect_fn is None else connect_fn
    end = time.monotonic() + timeout
    try:
        async with conn(
            C.Y_URI,
            max_size=1 << 20,
            compression=None,
            ping_interval=C.PING_INTERVAL,
            ping_timeout=C.PING_TIMEOUT,
        ) as ws:
            await ws.send(
                json.dumps({"t": "hello", "h264": H264Decoder is not None})
            )
            await ws.send(json.dumps({"t": "version"}))
            await ws.send(json.dumps({"t": "leaderboard_get", "top": top}))
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return (
                        [],
                        "Y did not answer in time (is Middle Y running the current build?)",
                        None,
                    )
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
                    return (
                        [],
                        f"Middle Y is an older build ({msg.get('y')}); restart it from the current code",
                        None,
                    )
                if msg.get("t") == "leaderboard":
                    return (msg.get("rows") or [], msg.get("error"), msg.get("count"))
    except ConnectionClosed:
        return (
            [],
            "Middle Y closed the link — it is probably an older build; restart it from the current code",
            None,
        )
    except (OSError, asyncio.TimeoutError) as exc:
        return [], f"Y unavailable ({type(exc).__name__})", None


def build_input_message(
    ctx: ClientContext,
    keys: str,
    seq: int,
    res: dict,
    ping_every: int,
    now: float | None = None,
) -> dict:
    """Build one Z->Y input + telemetry JSON payload."""
    if now is None:
        now = time.monotonic()
    st = ctx.st
    display = ctx.display
    msg = {
        "keys": keys,
        "n": seq,
        "e2e": st["e2e"],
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
        "display": {
            "mode": display["mode"],
            "size": list(display["size"] or display["fixed"]),
        },
    }
    if seq % 60 == 0:
        msg["focus"] = is_foreground(ctx)
        msg["machine"] = res.get("machine")
    if st.pop("want_idr", False):
        msg["want_idr"] = True
    if st.pop("decoder_changed", False):
        msg["decoder"] = st.get("decoder")
        msg["cpus"] = st.get("cpus")
        msg["build"] = st.get("build")
    if seq % ping_every == 0:
        msg["pts"] = now
    return msg


async def input_loop(ctx: ClientContext, ws) -> None:
    """Sample keyboard/pattern inputs at ``Z_INPUT_HZ`` and send to Y."""
    st = ctx.st
    sent = ctx.sent
    ping_every = max(1, C.Z_PING_EVERY * max(1, C.Z_INPUT_HZ // C.TICK_RATE))
    nxt = time.monotonic()
    while (
        pump_events(ctx)
        and (st["test_mode"] or not st["game_over"])
        and (st["test_mode"] or st["test_state"] != "finished")
    ):
        if st["test_mode"] and (
            st["game_over"] or st["test_state"] in ("ready", "finished")
        ):
            if ctx.display.get("needs_repair") and ctx.screen is not None:
                ensure_visible(
                    ctx.screen,
                    centre=True,
                    insist=bool(ctx.stay_on_top),
                    expect=(ctx.display.get("size") or ctx.screen.get_size()),
                )
                paint_ready_screen(ctx)
                ctx.display["needs_repair"] = False
            nxt = time.monotonic()
            await asyncio.sleep(1 / max(1, C.Z_INPUT_HZ))
            continue
        if st["test_state"] == "paused":
            nxt = time.monotonic()
            await asyncio.sleep(1 / max(1, C.Z_INPUT_HZ))
            continue
        if st.pop("pause_requested", False):
            await ws.send(json.dumps({"t": "pause"}))
            choice = ctx.pause_menu.run(ctx.last_frame, st["score"])
            if choice == "retry":
                sent.clear()
                ctx.seq = 0
                ctx.pending_space = False
                st.update(
                    e2e=0.0,
                    rzy=0.0,
                    want_idr=False,
                    game_over=False,
                    score=0,
                    deaths=0,
                )
                await ws.send(
                    json.dumps(
                        {
                            "t": "start",
                            "mode": "vs_bot",
                            "workload": st["workload"],
                            "seed": 12345,
                            "config": ctx.game_config,
                        }
                    )
                )
                continue
            if choice in ("menu", "exit") or choice is None:
                if choice == "exit":
                    ctx.running = False
                st["return_to_menu"] = True
                return
            await ws.send(json.dumps({"t": "resume"}))
            continue

        if st["test_mode"]:
            elapsed = time.monotonic() - st["test_t0"] if st["test_t0"] else 0.0
            keys = pattern_keys(st["pattern"], elapsed)
            ctx.pending_space = False
        else:
            pressed = pygame.key.get_pressed()
            keys = "".join(ch for ch, kc in KEYMAP if pressed[kc])
            if ctx.pending_space and " " not in keys:
                keys += " "
            ctx.pending_space = False

        ctx.seq += 1
        now_sent = time.monotonic()
        sent[ctx.seq] = now_sent
        if ctx.seq % 64 == 0:
            prune_sent(sent, now_sent, C.Z_INPUT_HISTORY_S)
        res = sample_resources(ctx, now=now_sent)
        msg = build_input_message(ctx, keys, ctx.seq, res, ping_every, now=now_sent)
        await ws.send(json.dumps(msg))
        nxt += 1 / C.Z_INPUT_HZ
        await asyncio.sleep(max(0, nxt - time.monotonic()))


async def _handle_test_control(
    ctx: ClientContext, dec_state: DecoderState, ws, m: dict
) -> bool:
    """Handle ``{"t": "test", "cmd": ...}`` commands; return False to end session."""
    st = ctx.st
    cmd = m.get("cmd")
    if cmd == "start":
        ctx.display["verify"] = 5
        ctx.display["needs_repair"] = True
        if ctx.stay_on_top and ctx.screen is not None:
            ensure_visible(
                ctx.screen,
                centre=True,
                insist=True,
                expect=(ctx.display.get("size") or ctx.screen.get_size()),
            )
            keep_on_top(True)
        test_config = ctx.game_config
        if m.get("safe"):
            test_config = normalize_config(merge_config(ctx.game_config, m["safe"]))
            print(
                f"[{time.strftime('%X')}] test-safe config: "
                f"hp={test_config['player']['max_hp']}, "
                f"obstacle_damage={test_config['player']['obstacle_damage']}, "
                f"bot_damage={test_config['player']['bot_damage']}, "
                f"bot_bullet_damage={test_config['bot']['bullet_damage']}"
            )
        st["workload"] = m.get("workload", "light")
        st["pattern"] = m.get("pattern", st["pattern"])
        st["test_state"] = "running"
        st["test_t0"] = time.monotonic()
        st["censored"] = 0
        st["run_seq0"] = ctx.seq + 1
        st.update(
            e2e=0.0,
            e2e_raw=0.0,
            rzy=0.0,
            want_idr=False,
            game_over=False,
            score=0,
            deaths=0,
            return_to_menu=False,
            decode=0.0,
            copy=0.0,
            render=0.0,
            present=0.0,
        )
        ctx.sent.clear()
        ctx.seq = 0
        ctx.pending_space = False
        dec_state.last_seq = None
        dec_state.last_tick = None
        dec_state.need_key = True
        print(f"[{time.strftime('%X')}] test start: {st['workload']} / {st['pattern']}")
        await ws.send(
            json.dumps(
                {
                    "t": "start",
                    "mode": "vs_bot",
                    "workload": st["workload"],
                    "seed": int(m.get("seed", 12345)),
                    "config": test_config,
                }
            )
        )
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
            return False
    return True


async def handle_control_message(
    ctx: ClientContext,
    dec_state: DecoderState,
    painter: PainterState,
    ws,
    m: dict,
) -> bool:
    """Handle one JSON message from Y; return False when the session should return."""
    st = ctx.st
    kind = m.get("t")
    if kind == "pong":
        ms = (time.monotonic() - m["ts"]) * 1000
        st["rzy"] = ms if not st["rzy"] else 0.8 * st["rzy"] + 0.2 * ms
    elif kind == "stride":
        dec_state.strides[m.get("src")] = int(m.get("n", 0))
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
        apply_display_policy(ctx.display, m)
        print(
            f"[{time.strftime('%X')}] display policy: {ctx.display['mode']} "
            f"(fixed {ctx.display['fixed'][0]}x{ctx.display['fixed'][1]})"
        )
    elif kind == "state":
        await present_client_state(ctx, dec_state, painter, m)
    elif kind == "game_over":
        st["game_over"] = True
        st["score"] = int(m.get("score", 0))
        st["deaths"] = int(m.get("deaths", 0))
        print(f"game over: score={st['score']} (test_mode={st['test_mode']})")
        if not st["test_mode"]:
            return False
    elif kind == "test":
        return await _handle_test_control(ctx, dec_state, ws, m)
    return True


async def receiver_loop(ctx: ClientContext, ws) -> None:
    """Receive control JSON and encoded video frames from Y."""
    st = ctx.st
    painter = PainterState()
    dec_state = DecoderState()
    async for msg in ws:
        if isinstance(msg, str):
            keep_going = await handle_control_message(
                ctx, dec_state, painter, ws, json.loads(msg)
            )
            if not keep_going:
                return
            continue
        src = chr(msg[0])
        if st["test_mode"] and (
            st["game_over"] or st["test_state"] in ("ready", "finished")
        ):
            continue
        if src in ("x", "y"):
            codec = "h264"
            decoded = await decode_h264_frame(ctx, dec_state, src, msg)
            if decoded is None:
                continue
            tick, s, img, decode_ms, src = decoded
        else:
            codec = "jpeg"
            tick, s, img, decode_ms = decode_jpeg_frame(msg)
        first = 1 if s != dec_state.last_seq else 0
        dec_state.last_seq = s
        st["decode"] = decode_ms
        target = apply_display(ctx, img.get_size())
        if img.get_size() != target:
            img = pygame.transform.scale(img, target)
        paint_frame(ctx, painter, img, s, tick, codec, src, decode_ms, first)

    print(
        f"[{time.strftime('%X')}] receiver: connection closed "
        f"(test_mode={st['test_mode']}, state={st['test_state']}, "
        f"game_over={st['game_over']})"
    )


async def run_session(ctx: ClientContext, ws) -> None:
    """Run input and receiver loops together until either completes or window closes."""
    tasks = [
        asyncio.create_task(input_loop(ctx, ws), name="input"),
        asyncio.create_task(receiver_loop(ctx, ws), name="receiver"),
    ]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            if not t.cancelled() and t.exception() is None:
                print(
                    f"[{time.strftime('%X')}] session: {t.get_name()} ended (clean return)"
                )
            else:
                print(
                    f"[{time.strftime('%X')}] session: {t.get_name()} "
                    f"ended (cancelled={t.cancelled()}, exc={t.exception()!r})"
                )
            t.result()
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def run_test_mode(ctx: ClientContext, connect_fn=None) -> None:
    """Maintain persistent connection to Y while awaiting unattended test runs."""
    conn = connect if connect_fn is None else connect_fn
    while ctx.running:
        if not pump_events(ctx):
            break
        try:
            async with conn(
                C.Y_URI,
                max_size=4 << 20,
                compression=None,
                ping_interval=C.PING_INTERVAL,
                ping_timeout=C.PING_TIMEOUT,
            ) as ws:
                print(f"test mode: connected to Y at {C.Y_URI}")
                await ws.send(
                    json.dumps({"t": "hello", "h264": H264Decoder is not None})
                )
                ctx.st.update(
                    test_state="ready",
                    test_t0=0.0,
                    return_to_menu=False,
                    game_over=False,
                )
                await run_session(ctx, ws)
        except (OSError, ConnectionClosed) as exc:
            print(f"Y link down ({exc!r})")
        if not ctx.running:
            break
        await asyncio.sleep(1.0)


async def run_interactive_mode(
    ctx: ClientContext,
    menu_cls=None,
    connect_fn=None,
    leaderboard_fn=None,
) -> None:
    """Drive End Z menus, config editor, leaderboard view, and interactive sessions."""
    mk_menu = Menu if menu_cls is None else menu_cls
    conn = connect if connect_fn is None else connect_fn
    fetch_lb = fetch_leaderboard if leaderboard_fn is None else leaderboard_fn
    st = ctx.st
    last_result, status = None, None
    auto = os.environ.get("FYP_SKIP_MENU") == "1"
    auto_workload = os.environ.get(
        "FYP_MENU_WORKLOAD", ctx.game_config["default_workload"]
    )
    pending_workload = None
    while ctx.running:
        if pending_workload is not None:
            choice = {"action": "start", "workload": pending_workload}
            pending_workload = None
        elif auto:
            choice = {"action": "start", "workload": auto_workload}
            auto = False
        else:
            choice = ctx.menu.run(last_result, status)
        if choice and choice.get("action") == "leaderboard":
            rows, error, count = await fetch_lb()
            ctx.leaderboard_screen.run(rows, error, count)
            continue
        if choice and choice.get("action") == "config":
            updated = ctx.config_menu.run(ctx.game_config)
            if ctx.config_menu.quit:
                break
            ctx.game_config = normalize_config(updated)
            ctx.menu = mk_menu(ctx.screen, ctx.font, ctx.game_config)
            status = None
            continue
        if not choice or choice.get("action") != "start":
            break

        ctx.game_config = normalize_config(choice.get("config") or ctx.game_config)
        workload = choice.get("workload", ctx.game_config["default_workload"])
        st.update(
            e2e=0.0,
            rzy=0.0,
            want_idr=False,
            game_over=False,
            score=0,
            deaths=0,
            workload=workload,
            pause_requested=False,
            return_to_menu=False,
        )
        ctx.sent.clear()
        ctx.pending_space = False
        status = None
        try:
            async with conn(
                C.Y_URI,
                max_size=4 << 20,
                compression=None,
                ping_interval=C.PING_INTERVAL,
                ping_timeout=C.PING_TIMEOUT,
            ) as ws:
                print(f"connected to Y at {C.Y_URI}")
                await ws.send(
                    json.dumps({"t": "hello", "h264": H264Decoder is not None})
                )
                await ws.send(
                    json.dumps(
                        {
                            "t": "start",
                            "mode": "vs_bot",
                            "workload": workload,
                            "seed": 12345,
                            "config": ctx.game_config,
                        }
                    )
                )
                await run_session(ctx, ws)
        except (OSError, ConnectionClosed) as exc:
            print(f"Y link down ({exc!r})")
            status = f"Y link down: {exc!r}"
        else:
            if st.get("return_to_menu"):
                status = "returned to menu"
            elif st["game_over"]:
                last_result = st["score"]
                action = ctx.gameover_menu.run(st["score"], workload, st["deaths"])
                if action == "retry":
                    pending_workload = workload
                elif action == "exit":
                    break
                else:
                    status = f"game over - score {last_result}"
            elif ctx.running:
                status = "session ended"
