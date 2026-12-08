"""OS window focus, file-manager browsing, and End Z launcher helpers."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from tools.panel import state_model as sm

Z_CAPTION = "Z - end node"          # pygame window caption set by z_client.py


def focus_window(fragment):
    """Bring the first visible window whose title contains ``fragment`` up."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _param):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                if fragment.lower() in buffer.value.lower():
                    found.append(hwnd)
                    return False
            return True

        user32.EnumWindows(callback, 0)
        if not found:
            return False
        user32.ShowWindow(found[0], 9)          # SW_RESTORE
        user32.SetForegroundWindow(found[0])
        return True
    except Exception:
        return False


def open_folder(folder):
    """Open ``folder`` in the OS file manager; returns ``(ok, message)``."""
    path = Path(folder)
    if not path.is_dir():
        return False, f"report folder not found here: {path}"
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except (OSError, AttributeError) as exc:
        return False, f"could not open {path}: {exc}"
    return True, f"opened {path}"


def launch_z_process(root, uri, base_env=None):
    """Start End Z in test mode; returns ``(Popen_or_None, message)``."""
    root = Path(root)
    command = sm.z_command(root)
    if not Path(command[0]).is_file():
        return None, f"python not found: {command[0]}"
    env = sm.z_env(os.environ if base_env is None else base_env, uri)
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    try:
        proc = subprocess.Popen(command, cwd=str(root), env=env,
                                creationflags=flags)
    except OSError as exc:
        return None, str(exc)
    return proc, f"End Z started in test mode (pid {proc.pid}, FYP_TEST=1)"
