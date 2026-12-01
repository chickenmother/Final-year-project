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
