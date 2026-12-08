"""Deterministic input patterns for unattended runs (Z and the local bench).

The same function drives the real client in test mode and the local-on-Z
baseline, so both see byte-identical input; a difference in the numbers is then
the architecture, not the stimulus.  Moved here from ``z_client.py`` (WS4.3) so
the bench does not have to import pygame.
"""
from __future__ import annotations


def pattern_keys(name, elapsed):
    """Keys held at ``elapsed`` seconds into a run (``""`` = no keys)."""
    if name == "idle":
        return ""
    if name == "strafe":
        return "d" if int(elapsed / 2.0) % 2 == 0 else "a"
    if name == "circle":
        return ("d", "s", "a", "w")[int(elapsed / 2.0) % 4]
    if name == "figure8":
        return ("d", "dw", "w", "wa", "a", "as", "s", "sd")[int(elapsed / 1.5) % 8]
    if name == "shoot":
        keys = "d" if int(elapsed / 3.0) % 2 == 0 else "a"
        if elapsed % 0.5 < 0.15:
            keys += " "
        return keys
    return ""


def prune_sent(sent, now, horizon_s):
    """Drop input timestamps older than ``horizon_s``; return how many were dropped.

    The client pairs a frame with the input that caused it by sequence number, so it
    has to keep that history - but it used to keep a fixed *count* of entries
    (``Z_INPUT_HZ * 10``). Counting is only equivalent while inputs keep flowing at
    ``Z_INPUT_HZ``: a stalled stream stops the sequence while the clock keeps running,
    so the old rule measured latency against inputs minutes old, which is exactly the
    state a collapse leaves the client in. Pruning by time makes the window mean what
    it says, and the count returned lets the run report the frames it could not time.
    """
    horizon = now - float(horizon_s)
    stale = [seq for seq, seen_at in sent.items() if seen_at < horizon]
    for seq in stale:
        del sent[seq]
    return len(stale)

