"""WS2.2 Tk control panel: edit a test plan, drive Y's TestRunner, read reports.

Run it next to Middle Y (dashboard websocket on port 8002):

    .\\venv\\Scripts\\python.exe tools\\test_panel.py
    .\\venv\\Scripts\\python.exe tools\\test_panel.py --y ws://192.168.0.182:8002 ^
        --plan tools\\plans\\ws2_1_smoke.json

Thin launcher & compatibility facade over ``tools.panel.app``.
"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import panel_model as pm  # noqa: E402, F401
from tools.panel.app import PanelApp, _raise_window, main  # noqa: E402, F401
from tools.panel.system import focus_window  # noqa: E402, F401

if __name__ == "__main__":
    raise SystemExit(main())
