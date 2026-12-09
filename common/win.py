"""Windows display, timer, DPI, and SDL2 window-recovery helpers."""
from __future__ import annotations

import sys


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


def compute_window_size(wanted, client_size, window_size, adjusted_size=None):
    """Compute outer window ``(w, h)`` safely even when minimized/collapsed.

    When a Windows SDL2 window is minimized or collapsed into a titlebar-only
    strip (e.g. under TeamViewer or DWM), ``GetClientRect`` reports ``0x0`` while
    ``GetWindowRect`` reports ~``160x28``. Subtracting those directly creates a
    phantom ~``160x28`` border and produces a broken window size. We prefer
    ``AdjustWindowRectEx`` (``adjusted_size``) when available and fall back to a
    collapsed-safe border calculation when the current client area is tiny.
    """
    w = max(64, int(wanted[0]))
    h = max(64, int(wanted[1]))
    if adjusted_size is not None:
        try:
            aw, ah = int(adjusted_size[0]), int(adjusted_size[1])
            if aw >= w and ah >= h:
                return aw, ah
        except (TypeError, ValueError, IndexError):
            pass
    try:
        cw, ch = int(client_size[0]), int(client_size[1])
        ww, wh = int(window_size[0]), int(window_size[1])
    except (TypeError, ValueError, IndexError):
        return w, h
    if cw < 64 or ch < 64:
        return w, h
    bw = max(0, min(64, ww - cw))
    bh = max(0, min(96, wh - ch))
    return w + bw, h + bh


def desktop_size():
    """Return real primary desktop ``(w, h)``, avoiding SDL Info window-size staleness."""
    try:
        import pygame

        if pygame.display.get_init() and pygame.display.get_driver() != "dummy":
            sizes = pygame.display.get_desktop_sizes()
            if sizes and sizes[0][0] > 0 and sizes[0][1] > 0:
                return int(sizes[0][0]), int(sizes[0][1])
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            w = int(user32.GetSystemMetrics(0))
            h = int(user32.GetSystemMetrics(1))
            if w > 0 and h > 0:
                return w, h
        except Exception:
            pass
    return None


def outer_size_for_client(hwnd, client_size):
    """Ask Win32 ``AdjustWindowRectEx`` for exact outer frame size of ``hwnd``."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        import ctypes
        import ctypes.wintypes

        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, -16)      # GWL_STYLE
        ex_style = user32.GetWindowLongW(hwnd, -20)   # GWL_EXSTYLE
        rect = ctypes.wintypes.RECT(0, 0, int(client_size[0]), int(client_size[1]))
        if not user32.AdjustWindowRectEx(ctypes.byref(rect), style, False, ex_style):
            return None
        ow, oh = rect.right - rect.left, rect.bottom - rect.top
        if ow >= int(client_size[0]) and oh >= int(client_size[1]):
            return int(ow), int(oh)
    except Exception:
        pass
    return None


def window_needs_repair(expect=None):
    """True when Windows reports the SDL window iconic, hidden, collapsed, or off-screen."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        import ctypes.wintypes
        import pygame

        from common import display as display_policy

        if pygame.display.get_driver() == "dummy":
            return False
        hwnd = pygame.display.get_wm_info().get("window")
        if not hwnd:
            return False
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd) or not user32.IsWindowVisible(hwnd):
            return True
        client = ctypes.wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(client)):
            return False
        cw, ch = client.right - client.left, client.bottom - client.top
        if cw < 64 or ch < 64:
            return True
        if expect is not None:
            ew, eh = int(expect[0]), int(expect[1])
            if abs(cw - ew) > 4 or abs(ch - eh) > 4:
                return True
        rect, work = ctypes.wintypes.RECT(), ctypes.wintypes.RECT()
        if (user32.GetWindowRect(hwnd, ctypes.byref(rect))
                and user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0)):
            area = (work.left, work.top, work.right, work.bottom)
            if display_policy.is_off_screen(
                (rect.left, rect.top),
                (rect.right - rect.left, rect.bottom - rect.top),
                area,
            ):
                return True
    except Exception:
        return False
    return False


def ensure_visible(screen=None, centre=False, insist=False, expect=None):
    """Make the current window visible, the right size, and inside the work area.

    WS5+ history: four distinct failures looked identical ("titlebar-only strip or
    taskbar entry with no visible picture").  A NOFRAME<->windowed switch can park
    the window off-screen; a background process cannot raise itself with
    SetForegroundWindow; a minimised or TeamViewer-interrupted window reports a
    160x28 / 0x0 client rect whose naive ``rect - client`` delta produced an
    invalid frame border; and SDL Info can stale out during mode changes.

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
        client_size = (client.right - client.left, client.bottom - client.top)
        window_size = (rect.right - rect.left, rect.bottom - rect.top)
        work = ctypes.wintypes.RECT()
        # SPI_GETWORKAREA = 0x0030: the desktop minus the taskbar.
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0):
            return changed
        area = (work.left, work.top, work.right, work.bottom)
        position = (rect.left, rect.top)
        if expect is not None:
            wanted = (max(64, int(expect[0])), max(64, int(expect[1])))
        elif client_size[0] >= 64 and client_size[1] >= 64:
            wanted = client_size
        elif screen is not None:
            sw, sh = screen.get_size()
            wanted = (max(64, int(sw)), max(64, int(sh)))
        else:
            wanted = (max(64, client_size[0]), max(64, client_size[1]))

        adjusted = outer_size_for_client(hwnd, wanted)
        win_size = compute_window_size(wanted, client_size, window_size, adjusted)
        collapsed = client_size[0] < 64 or client_size[1] < 64
        wrong_size = (abs(client_size[0] - wanted[0]) > 2
                      or abs(client_size[1] - wanted[1]) > 2)
        if (centre or insist or collapsed or wrong_size
                or display_policy.is_off_screen(position, win_size, area)):
            x, y = display_policy.visible_position(win_size, area)
            if insist or collapsed or wrong_size or (x, y) != position:
                # SWP_SHOWWINDOW | SWP_FRAMECHANGED
                user32.SetWindowPos(hwnd, 0, int(x), int(y),
                                    int(win_size[0]), int(win_size[1]), 0x0060)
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
