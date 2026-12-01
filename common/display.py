"""Client-side display policy (WS5), kept importable and pygame-free.

The 1080p60 rows were invalid because Z's window was fixed at 720p, so every
frame was re-scaled in Python on the client's main loop — a client cost with
nothing to do with the placement under test. ``auto`` (the default) follows the
stream so no scaling happens at all.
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
