def dpi_aware():
    """Make this process DPI-aware so window sizes are real pixels.

    WS5 window bug: on a scaled display (125 % is the default on many 1080p
    laptops) a DPI-*unaware* process gets its coordinates virtualised — a
    1280x720 window is drawn as 1600x900 physical, and a 1920-wide window needs
    2400 physical pixels, i.e. more than the screen.  Windows then reports the
    window as visible while part of it is off the display, which is exactly the
    "I can see it in the taskbar but not on screen" symptom.  Safe to call before
    pygame.init(); does nothing on non-Windows.
    """
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)   # per-monitor
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:
        return False


def hires_timer():
    """Ask Windows for 1 ms timer resolution (default 15.6 ms makes 60 Hz ticks bursty)."""
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass


def ensure_visible(screen=None, centre=False, insist=False):
    """Make the current window visible and keep it inside the work area.

    WS5: switching between a borderless window (a stream as big as the screen)
    and a normal one makes SDL/Windows re-create the window *asynchronously*, and
    it can come back hidden — present in the taskbar, drawn nowhere — or parked
    off-screen at -32000.  Called after every resize (not per frame), this
    restores it and puts it back where it can be seen.

    ``centre`` also re-centres a window that is merely in a silly place.
    ``insist`` stops trusting the window state: it re-shows and raises the window
    unconditionally (SWP_SHOWWINDOW + a TOPMOST round-trip), which is what fixes
    the case where Windows reports a window as visible while nothing is painted.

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
        hidden = bool(user32.IsIconic(hwnd) or not user32.IsWindowVisible(hwnd))
        if hidden or insist:
            user32.ShowWindow(hwnd, 9 if hidden else 5)   # SW_RESTORE / SW_SHOW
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
        if centre or insist or display_policy.is_off_screen(position, size, area):
            x, y = display_policy.visible_position(size, area)
            if insist or (x, y) != position:
                # SWP_NOSIZE | SWP_SHOWWINDOW
                user32.SetWindowPos(hwnd, 0, int(x), int(y), 0, 0,
                                    0x0001 | 0x0040)
                changed = True
        if insist:
            # A TOPMOST round-trip raises the window even when Windows refuses
            # SetForegroundWindow to a background process.
            HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
            SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW = 0x0002, 0x0001, 0x0040
            flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
            user32.SetForegroundWindow(hwnd)
        if changed:
            print(f"[ensure_visible] window {size[0]}x{size[1]} at "
                  f"{position} -> shown/positioned inside {area}"
                  f"{' (insisted)' if insist else ''}")
        return changed
    except Exception:
        return False


def keep_on_top(on=True):
    """Pin the window above other windows (kiosk behaviour for a test client).

    WS5 window bug, final piece: the window was created and positioned correctly
    (visible=True, inside the work area) but *covered* by the console it was
    launched from, which looks exactly like "it disappeared, still in the
    taskbar".  TOPMOST needs no focus rights, so this works for a background
    process. Never raises.
    """
    try:
        import ctypes
        import pygame

        hwnd = pygame.display.get_wm_info().get("window")
        if not hwnd:
            return False
        HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
        SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW = 0x0002, 0x0001, 0x0040
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
        ctypes.windll.user32.SetWindowPos(
            hwnd, HWND_TOPMOST if on else HWND_NOTOPMOST, 0, 0, 0, 0, flags)
        return True
    except Exception:
        return False


def window_report():
    """One line describing the window, its work area, the driver and the DPI.

    WS5 diagnostics: "in the taskbar but not on screen" can be a hidden window, an
    off-screen one, or a DPI-virtualised one (a 1920-wide window on a 1920 screen
    at 125 % scaling is 2400 physical pixels wide), and the three need different
    fixes. Never raises.
    """
    try:
        import ctypes
        import ctypes.wintypes
        import pygame

        info = pygame.display.get_wm_info()
        hwnd = info.get("window")
        user32 = ctypes.windll.user32
        rect, work = ctypes.wintypes.RECT(), ctypes.wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0)
        try:
            dpi = int(ctypes.windll.user32.GetDpiForWindow(hwnd))
        except Exception:
            dpi = 0
        screen = pygame.display.get_surface()
        return (f"window {rect.left},{rect.top} "
                f"{rect.right - rect.left}x{rect.bottom - rect.top} "
                f"| work {work.left},{work.top}-{work.right},{work.bottom} "
                f"| visible={bool(user32.IsWindowVisible(hwnd))} "
                f"iconic={bool(user32.IsIconic(hwnd))} "
                f"| driver={pygame.display.get_driver()} "
                f"| surface={screen.get_size() if screen else None} dpi={dpi}")
    except Exception as exc:
        return f"window report failed: {exc!r}"

