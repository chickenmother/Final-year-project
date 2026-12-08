"""Unit tests for the modular ``tools.panel`` package and compatibility facade."""
import queue
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import panel_model as facade
from tools.panel import link, plan_model, state_model, system
from tools.panel.widgets_right import EXTRA_METRIC_SPECS, METRIC_SPECS


class PanelFacadeParityTests(unittest.TestCase):
    def test_facade_reexports_plan_and_state_models(self):
        # Every public function/constant defined in plan_model & state_model
        # (plus the documented private helpers _segment_label and _number)
        # must resolve to the exact same object on tools.panel_model.
        for mod in (plan_model, state_model):
            for name, obj in vars(mod).items():
                if name.startswith("__") or isinstance(obj, types.ModuleType):
                    continue
                if getattr(obj, "__module__", None) != mod.__name__ and not isinstance(
                        obj, (str, int, float, tuple, dict, list)):
                    continue
                if name.startswith("_") and name not in (
                        "_segment_label", "_number"):
                    continue
                self.assertTrue(hasattr(facade, name),
                                f"{name!r} missing from tools.panel_model")
                self.assertIs(getattr(facade, name), obj,
                              f"{name!r} on tools.panel_model differs")

    def test_metric_specs_match_model_keys(self):
        expected = set(state_model.metrics({}))
        declared = [key for key, _ in METRIC_SPECS + EXTRA_METRIC_SPECS]
        self.assertEqual(len(declared), len(set(declared)),
                         "duplicate metric keys in widget specs")
        self.assertEqual(set(declared), expected)


class PanelSystemAndLinkTests(unittest.TestCase):
    def test_focus_window_nonexistent_is_safe(self):
        self.assertIsInstance(system.focus_window("no-such-window-xyz-999"), bool)

    def test_open_folder_missing_returns_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist"
            ok, msg = system.open_folder(missing)
            self.assertFalse(ok)
            self.assertIn("not found", msg)

    def test_launch_z_missing_python_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, msg = system.launch_z_process(tmp, "ws://127.0.0.1:8002")
            self.assertIsNone(proc)
            self.assertIn("python not found", msg)

    def test_ylink_close_and_send_before_start(self):
        inbox = queue.Queue()
        client = link.YLink("ws://127.0.0.1:9", inbox)
        try:
            client.close()
            self.assertFalse(client.send({"cmd": "hello"}))
        finally:
            client._loop.close()


if __name__ == "__main__":
    unittest.main()
