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


def ensure_visible(screen=None, centre=False, insist=False, expect=None):
    """Make the current window visible, the right size, and inside the work area.

    WS5 history: three distinct failures looked identical ("in the taskbar, not on
    screen").  A NOFRAME<->windowed switch can park the window off-screen; a
    background process cannot raise itself with SetForegroundWindow; and a
    *minimised* window reports a 17x40 icon rect, so centring it produces a tiny
    window that is invisible in practice.  This handles all three:

    - ``IsIconic`` -> ``ShowWindow(SW_RESTORE)``;
    - if ``expect`` (the size the stream wants) differs from the real rect, the
      size is re-applied explicitly - SDL will not have restored it;
    - ``centre`` moves a window that is merely badly placed;
    - ``insist`` re-shows, re-sizes and raises (TOPMOST round-trip, no focus
      rights needed).

    Returns True when anything was changed. Never raises.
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
            # SW_RESTORE (9) is what un-minimises; SW_SHOW (5) does not.
            user32.ShowWindow(hwnd, 9 if hidden else 5)
            changed = True
        rect = ctypes.wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return changed
        client = ctypes.wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(client)):
            return changed
        # Compare the CLIENT area (what SDL draws into) and keep the border
        # delta, so "expect = 1280x720" does not shrink the window by its frame.
        client_size = (client.right - client.left, client.bottom - client.top)
        border = (rect.right - rect.left - client_size[0],
                  rect.bottom - rect.top - client_size[1])
        work = ctypes.wintypes.RECT()
        # SPI_GETWORKAREA = 0x0030: the desktop minus the taskbar.
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0):
            return changed
        area = (work.left, work.top, work.right, work.bottom)
        position = (rect.left, rect.top)
        # A window that just came back from minimised still reports its icon
        # size for a few milliseconds; re-apply the size we want instead of
        # trusting it (this is what produced a 17x40 "visible" window).
        wanted = tuple(int(v) for v in expect) if expect else client_size
        win_size = (wanted[0] + border[0], wanted[1] + border[1])
        wrong_size = (abs(client_size[0] - wanted[0]) > 2
                      or abs(client_size[1] - wanted[1]) > 2)
        if centre or insist or wrong_size or display_policy.is_off_screen(
                position, win_size, area):
            x, y = display_policy.visible_position(win_size, area)
            if insist or wrong_size or (x, y) != position:
                # SWP_SHOWWINDOW only (size is applied explicitly)
                user32.SetWindowPos(hwnd, 0, int(x), int(y),
                                    int(win_size[0]), int(win_size[1]), 0x0040)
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
            print(f"[ensure_visible] window {client_size[0]}x{client_size[1]} at "
                  f"{position} -> {wanted[0]}x{wanted[1]} inside {area}"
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

