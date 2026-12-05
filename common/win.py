def hires_timer():
    """Ask Windows for 1 ms timer resolution (default 15.6 ms makes 60 Hz ticks bursty)."""
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass


def ensure_visible(screen=None, centre=False):
    """Make the current window visible and keep it inside the work area.

    WS5: switching between a borderless window (a stream as big as the screen)
    and a normal one makes SDL/Windows re-create the window *asynchronously*, and
    it can come back hidden — present in the taskbar, drawn nowhere — or parked
    off-screen at -32000.  Called after every resize (not per frame), this
    restores it and puts it back where it can be seen.

    ``centre`` also re-centres a window that is merely in a silly place (the
    operator's "the window is not at the center" report); without it the window
    is only moved when it would be unusable, so a window the user positioned
    themselves is left alone.

    Returns True when the window was moved or shown. Never raises: a display
    problem must not kill the client.
    """
    try:
        import ctypes
        import ctypes.wintypes
        import pygame

        from common import display as display_policy

        info = pygame.display.get_wm_info()
        hwnd = info.get("window")
        if not hwnd:
            return False
        user32 = ctypes.windll.user32
        changed = False
        # Restore first: a minimised window reports a tiny (160x28) rect, so any
        # geometry read before ShowWindow is meaningless.
        if (user32.IsIconic(hwnd) or not user32.IsWindowVisible(hwnd)):
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            changed = True
        rect = ctypes.wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return changed
        size = (rect.right - rect.left, rect.bottom - rect.top)
        work = ctypes.wintypes.RECT()
        # SPI_GETWORKAREA = 0x0030: the desktop minus the taskbar.
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0):
            return changed
        area = (work.left, work.top, work.right, work.bottom)
        position = (rect.left, rect.top)
        if centre or display_policy.is_off_screen(position, size, area):
            x, y = display_policy.visible_position(size, area)
            if (x, y) != position:
                # SWP_NOSIZE | SWP_NOZORDER
                user32.SetWindowPos(hwnd, 0, int(x), int(y), 0, 0,
                                    0x0001 | 0x0004)
                changed = True
        if changed:
            user32.SetForegroundWindow(hwnd)
            print(f"[ensure_visible] window {size[0]}x{size[1]} at "
                  f"{position} -> shown/positioned inside {area}")
        return changed
    except Exception:
        return False

