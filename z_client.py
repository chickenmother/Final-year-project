"""END NODE Z entry point and compatibility facade for Client_Z."""
from __future__ import annotations

import asyncio
import csv
import os
import time
import pygame

from common import config as C
from common.build import commit as build_commit
from common.win import dpi_aware, ensure_visible, hires_timer, keep_on_top, window_report
from game.settings import load_config
from ui.config_menu import ConfigMenu
from ui.leaderboard import LeaderboardScreen
from ui.menu import Menu
from ui.overlay import GameOverMenu, PauseMenu
from Client_Z import (
    KEYMAP,
    ClientContext,
    DecoderState,
    PainterState,
    default_client_state,
    default_display_state,
    fetch_leaderboard,
    paint_ready_screen,
    run_interactive_mode,
    run_test_mode,
)


async def main():
    """Initialize pygame, logging, UI screens, and run test or interactive mode."""
    hires_timer()
    dpi_aware()
    if os.environ.get("FYP_DEBUG_WS"):
        import logging

        logging.basicConfig(level=logging.DEBUG, format="ws %(levelname)s %(message)s")
    pygame.init()
    screen = pygame.display.set_mode((C.WIN_W, C.WIN_H))
    pygame.display.set_caption("Z - end node (WASD + SPACE)")
    ensure_visible(screen, centre=True, insist=True, expect=screen.get_size())
    print(f"[{time.strftime('%X')}] {window_report()}")

    stay_on_top = (
        os.environ.get("FYP_TEST") == "1"
        and os.environ.get("FYP_WIN_TOPMOST", "1") != "0"
    )
    if stay_on_top:
        keep_on_top(True)
        print(
            f"[{time.strftime('%X')}] window pinned on top (test mode; "
            f"FYP_WIN_TOPMOST=0 to disable)"
        )

    font = pygame.font.SysFont("consolas", max(18, int(C.WIN_H / 36)))
    game_config = load_config()
    os.makedirs("logs", exist_ok=True)
    log_f = open(os.path.join("logs", "log_z.csv"), "w", newline="")
    log = csv.writer(log_f)
    log.writerow(
        ["unix_time", "source", "codec", "tick", "first", "e2e_ms", "decode_ms", "rtt_zy_ms"]
    )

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
        menu=Menu(screen, font, game_config),
        config_menu=ConfigMenu(screen, font),
        pause_menu=PauseMenu(screen, font),
        gameover_menu=GameOverMenu(screen, font),
        leaderboard_screen=LeaderboardScreen(screen, font),
    )
    ctx.st["cpus"] = ctx.resources.sample().get("cpus")
    ctx.st["build"] = build_commit()
    ctx.st["decoder_changed"] = True
    paint_ready_screen(ctx)

    try:
        if test_mode:
            await run_test_mode(ctx)
        else:
            await run_interactive_mode(ctx)
    finally:
        log_f.close()
        pygame.quit()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
