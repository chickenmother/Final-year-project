"""Smoke test: build the Tk panel, pump the event loop, close it.

Skips on machines without a display (CI); the headless logic lives in
``tools/panel_model.py`` and is covered by ``tests/test_panel_model.py``.
"""
import gc
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import tkinter as tk
    from tools import panel_model, test_panel
    TK_AVAILABLE = True
except Exception:            # pragma: no cover - headless environments
    TK_AVAILABLE = False


@unittest.skipUnless(TK_AVAILABLE, "tkinter is not available")
class PanelSmokeTests(unittest.TestCase):
    def tearDown(self):
        gc.collect()

    def test_window_builds_and_closes(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # no display / Tcl without Tk
            self.skipTest(f"no Tk display: {exc}")
        root.withdraw()                 # do not flash a window during tests
        app = test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)
        try:
            for _ in range(5):
                root.update()
            self.assertIn(app.plan.name, ("WS2.2 panel run",))
            self.assertEqual(len(app.form_vars), len(panel_model.PLAN_FIELDS))
            # WS5: the Z row exists and starts on the safe default (auto)
            self.assertEqual(app.display_vars["mode"].get(), "auto")
            self.assertEqual(app.display_vars["size"].get(), "1280x720")
            # the controls follow the phase helper
            app._refresh_buttons("running")
            self.assertEqual(str(app.controls["start"]["state"]), "disabled")
            self.assertEqual(str(app.controls["pause"]["state"]), "normal")
        finally:
            app.on_close()

    def test_focus_window_is_safe(self):
        self.assertIn(test_panel.focus_window("no-such-window-title"), (True, False))

    def test_left_column_frames_do_not_overlap(self):
        """The Task placement grid must not hide under another frame (WS3.5)."""
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # no display / Tcl without Tk
            self.skipTest(f"no Tk display: {exc}")
        root.withdraw()
        app = test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)
        try:
            root.update()
            rows = {name: int(frame.grid_info()["row"])
                    for name, frame in app.frames.items()}
            self.assertEqual(set(rows), {"plan", "tasks", "events", "timeline",
                                         "graph", "reports"})
            # left column: one frame per grid row (sharing a row stacks them,
            # which is how the placement grid disappeared)
            left = [rows[name] for name in
                    ("plan", "tasks", "events", "timeline")]
            self.assertEqual(len(set(left)), len(left), rows)
            self.assertEqual(left[0], 0)
            self.assertEqual(left[1] + 1, left[2])
            # right column: the graph sits directly above the report list
            self.assertEqual(rows["graph"] + 1, rows["reports"])
            # the placement frame needs real height to show five rows + label
            self.assertGreater(app.frames["tasks"].winfo_reqheight(), 40)
        finally:
            app.on_close()

    def test_graph_canvas_draws_live_and_report(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # no display / Tcl without Tk
            self.skipTest(f"no Tk display: {exc}")
        root.withdraw()
        app = test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)
        try:
            root.update()
            self.assertTrue(hasattr(app, "canvas"))
            app._draw_graph()                   # nothing plotted yet
            self.assertIn("live", app.graph_var.get())
            report = {"id": "20261126-151214",
                      "samples": [{"t": 0, "e2e": 10.0, "rtt": 2.0},
                                  {"t": 1, "e2e": 25.0, "rtt": 3.0}],
                      "events": [{"at_s": 0.5, "kind": "delay", "value": 60}],
                      "plan": {"name": "demo"},
                      "summary": {"e2e": {"n": 2, "p50": 17.5}}}
            app._set_graph_report(report)
            self.assertIn("20261126-151214", app.graph_var.get())
            self.assertGreater(len(app.canvas.find_all()), 0)
            app._set_graph_report(None)         # back to the live view
            self.assertIn("live", app.graph_var.get())
        finally:
            app.on_close()

    def test_no_control_is_squeezed_out_of_its_frame(self):
        """A widget packed behind its row looks like a missing button.

        This one shows the window for a moment: geometry is only real once the
        window is mapped (a withdrawn root reports 1 px for every child).
        """
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # no display / Tcl without Tk
            self.skipTest(f"no Tk display: {exc}")
        app = test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)
        try:
            root.geometry("1200x900+40+20")
            root.deiconify()
            for _ in range(8):
                root.update()
            row = app.controls["remove_event"].master
            width = row.winfo_width()
            self.assertGreater(width, 100)
            for child in row.winfo_children():
                text = ""
                try:
                    text = child.cget("text")
                except tk.TclError:
                    pass
                right = (child.winfo_rootx() - row.winfo_rootx()
                         + child.winfo_width())
                self.assertLessEqual(right, width + 1,
                                     f"{text!r} overflows the event row")
                self.assertGreaterEqual(child.winfo_width(), 20,
                                        f"{text!r} collapsed to "
                                        f"{child.winfo_width()} px")
            self.assertGreater(app.controls["remove_event"].winfo_width(), 20)
            self.assertEqual(len(app.event_tree["columns"]), 5)
        finally:
            app.on_close()

    def test_video_rows_offer_both_tiers(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # no display / Tcl without Tk
            self.skipTest(f"no Tk display: {exc}")
        root.withdraw()
        app = test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)
        try:
            root.update()
            self.assertEqual(set(app.video_vars),
                             {"x_size", "x_fps", "y_size", "y_fps"})
            self.assertEqual(app.video_vars["x_size"].get(), "1280x720")
            self.assertEqual(app.video_vars["y_size"].get(), "960x540")
            self.assertEqual(app.video_vars["y_fps"].get(), "30")
            # loading a plan with explicit blocks fills the combos
            plan = test_panel.pm.TestPlan.from_dict(
                {"name": "v", "x_video": {"size": "960x540", "fps": 30}})
            app._load_plan_into_form(plan)
            self.assertEqual(app.video_vars["x_size"].get(), "960x540")
            self.assertEqual(app.video_vars["x_fps"].get(), "30")
        finally:
            app.on_close()

    def test_task_rows_follow_preset_and_custom(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # no display / Tcl without Tk
            self.skipTest(f"no Tk display: {exc}")
        root.withdraw()
        app = test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)
        try:
            root.update()
            # default plan is legacy -> rows show all-Cloud, pinned L disabled.
            # WS3.5: the rows themselves are the selector, so they are editable
            # on an idle panel without visiting the Placement combo first.
            self.assertEqual(app.task_vars["A"].get(), "X")
            self.assertEqual(str(app.task_combos["L"]["state"]), "disabled")
            self.assertEqual(str(app.task_combos["A"]["state"]), "normal")

            # picking a preset fills the rows; they stay editable
            app.form_vars["placement"].set("offload_ab")
            app.on_placement_preset()
            self.assertEqual(app.task_vars["A"].get(), "Y")
            self.assertEqual(app.task_vars["B"].get(), "Y")
            self.assertEqual(app.task_vars["C"].get(), "X")
            self.assertEqual(str(app.task_combos["A"]["state"]), "normal")
            self.assertIn("1 crossing", app.chain_var.get())
            self.assertIn("stream from X", app.chain_var.get())

            # a run locks the rows (the plan must not move underneath Y)
            app._refresh_buttons("running")
            self.assertEqual(str(app.task_combos["A"]["state"]), "disabled")
            app._refresh_buttons("finished")
            self.assertEqual(str(app.task_combos["A"]["state"]), "normal")

            # picking custom unlocks A-E, never L, and rows drive the label
            app.form_vars["placement"].set("custom")
            app._refresh_task_states()
            self.assertEqual(str(app.task_combos["A"]["state"]), "normal")
            self.assertEqual(str(app.task_combos["L"]["state"]), "disabled")
            app.task_vars["E"].set("Y")
            app.on_task_changed()
            self.assertIn("pixels channel", app.chain_var.get())

            # Apply stores the table on the plan and Save serialises it
            plan = app.on_apply()
            self.assertIsNotNone(plan)
            self.assertEqual(plan.placement, "custom")
            self.assertEqual(plan.placement_tasks["E"], "Y")
            self.assertEqual(plan.to_dict()["placement_tasks"]["E"], "Y")

            # editing a row outside custom switches the axis for the user
            app.form_vars["placement"].set("all_cloud")
            app._refresh_task_states()
            app.task_vars["B"].set("Y")
            app.on_task_changed()
            self.assertEqual(app.form_vars["placement"].get(), "custom")
            self.assertIn("switched to custom", app.status_var.get())
        finally:
            app.on_close()

    def test_raise_window_positions_on_screen(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # no display / Tcl without Tk
            self.skipTest(f"no Tk display: {exc}")
        root.withdraw()
        app = test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)
        try:
            test_panel._raise_window(root)
            root.update()
            self.assertTrue(bool(root.winfo_ismapped()))
            self.assertGreaterEqual(root.winfo_x(), 0)
            self.assertGreaterEqual(root.winfo_y(), 0)
        finally:
            app.on_close()


if __name__ == "__main__":
    unittest.main()
