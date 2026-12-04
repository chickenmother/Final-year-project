"""Client-side display policy (WS5), kept importable and pygame-free.

The 1080p60 rows were invalid because Z's window was fixed at 720p, so every
frame was re-scaled in Python on the client's main loop — a client cost with
nothing to do with the placement under test. ``auto`` (the default) follows the
stream so no scaling happens at all.

``visible_position`` is the other half of the same fix: a window whose stream is
as big as the screen has to be borderless, and the SDL/Windows NOFRAME <->
windowed switch can leave that window positioned off-screen (it stays in the
taskbar and nothing is drawn anywhere). The geometry is pure so it is testable
without a display; ``common.win.ensure_visible`` applies it.
"""


def window_target(mode, stream_size, fixed=(1280, 720), desktop=None):
    """Window size to show a frame of ``stream_size``.

    ``auto``  -> the stream size, 1:1, so the client never scales;
    ``fit``   -> clamped to ``desktop`` keeping the aspect ratio (small client);
    ``fixed`` -> ``fixed``; the caller scales every frame (the old behaviour,
                 useful to measure a deliberately limited client).
    """
    stream_w, stream_h = int(stream_size[0]), int(stream_size[1])
    if mode == "fixed":
        return int(fixed[0]), int(fixed[1])
    if mode == "fit" and desktop:
        desktop_w, desktop_h = int(desktop[0]), int(desktop[1])
        if desktop_w > 0 and desktop_h > 0:
            scale = min(1.0, desktop_w / float(stream_w),
                        desktop_h / float(stream_h))
            return (max(320, int(stream_w * scale) & ~1),
                    max(180, int(stream_h * scale) & ~1))
    return stream_w, stream_h


def visible_position(size, work):
    """Top-left that keeps a ``size`` window inside the work area ``work``.

    ``work`` is ``(left, top, right, bottom)`` in screen coordinates — Windows
    work area, i.e. the desktop minus the taskbar. The window is centred when it
    fits and pinned to the area's top-left when it does not (a stream larger than
    the screen can only be shown clipped or borderless; this never moves it off
    screen, which is the failure this exists to prevent).
    """
    left, top, right, bottom = (int(v) for v in work)
    width, height = int(size[0]), int(size[1])
    x = left + max(0, (right - left - width) // 2)
    y = top + max(0, (bottom - top - height) // 2)
    return x, y


def is_off_screen(position, size, work, margin=32):
    """True when a window at ``position`` is not usable inside ``work``.

    ``margin`` is how many pixels must be on screen to count as usable - a
    window whose title bar is the only visible part cannot be grabbed.
    """
    left, top, right, bottom = (int(v) for v in work)
    x, y = int(position[0]), int(position[1])
    width, height = int(size[0]), int(size[1])
    overlap_w = min(x + width, right) - max(x, left)
    overlap_h = min(y + height, bottom) - max(y, top)
    return overlap_w < min(margin, width) or overlap_h < min(margin, height)

