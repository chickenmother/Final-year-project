"""Tests for tools/audit_session.py - the archive's own validity check.

The tool decides which rows may be quoted, so the tests pin the distinctions that
matter and that a careless version gets wrong:

* a low frame rate is a *collapse* on a cell that was run to overload a tier, and a
  *gate parameter* on a cell whose plan declares a lower rate - not the same thing;
* ``e2e >= rtt`` is only physics on a placement whose frame crosses the measured leg;
* latency at the 10 s window is a floor, not a measurement;
* a delay the plan injected but the run never saw is a fault, and so is a requested
  placement that was not applied - except for a legacy cell, which requests nothing.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.audit_session as audit      # noqa: E402


def report(placement="all_cloud", z_fps=60.0, e2e=160.0, rtt=150.0, ticks=None,
           samples=280, duration=60.0, overdraw=1, client_overdraw=1,
           plan_fps=60, injected_ms=100, applied_delay=100.0,
           applied=True, size=(1280, 720), p90=None, max_ms=None):
    """A report shaped like the real ones, with only the fields the audit reads."""
    events = ([{"at_s": 0, "kind": "delay", "delay_ms": injected_ms}]
              if injected_ms else [])
    plan = {"name": "cell", "placement": placement, "events": events,
            "y_video": {"size": list(size), "fps": plan_fps},
            "workload": "medium"}
    summary = {"e2e_raw": {"p50": e2e,
                           "p90": p90 if p90 is not None else e2e * 1.2,
                           "max": max_ms if max_ms is not None else e2e * 1.5,
                           "n": samples},
               "z_fps": {"p50": z_fps}, "x_fps": {"p50": z_fps},
               "y_fps": {"p50": z_fps},
               "ticks_per_s": {"p50": ticks}, "rtt": {"p50": rtt},
               "cpu_x": {"p50": 0.9}, "cpu_y": {"p50": 0.1}, "cpu_z": {"p50": 0.7}}
    env = {"placement": placement, "placement_applied": applied,
           "render_overdraw": overdraw, "client_overdraw": client_overdraw,
           "video_applied_y": {"size": list(size), "fps": plan_fps}}
    rows = [{"t": i, "delay": applied_delay} for i in range(samples)]
    return {"id": "20261206-120000", "plan": plan, "summary": summary,
            "environment": env, "duration_s": duration, "samples": rows}


class VerdictTests(unittest.TestCase):
    def verdict(self, rep):
        return audit.classify(rep, audit.audit_run(rep))

    def test_a_clean_row_is_quotable(self):
        verdict, reasons = self.verdict(report())
        self.assertEqual(verdict, "quotable", reasons)

    def test_a_short_run_is_not_quotable(self):
        verdict, reasons = self.verdict(report(samples=40))
        self.assertEqual(verdict, "not quotable")
        self.assertTrue(any("completeness" in r for r in reasons))

    def test_incoherent_frame_rates_are_a_fault(self):
        rep = report()
        rep["summary"]["x_fps"] = {"p50": 60.0}
        rep["summary"]["y_fps"] = {"p50": 60.0}
        rep["summary"]["z_fps"] = {"p50": 30.0}
        verdict, reasons = self.verdict(rep)
        self.assertEqual(verdict, "not quotable")
        self.assertTrue(any("fps" in r for r in reasons))

    def test_a_delay_the_plan_injected_but_the_run_never_saw_is_a_fault(self):
        verdict, reasons = self.verdict(report(applied_delay=0.0))
        self.assertEqual(verdict, "not quotable")
        self.assertTrue(any("injects 100 ms" in r for r in reasons))

    def test_a_requested_placement_that_was_not_applied_is_a_fault(self):
        verdict, _ = self.verdict(report(applied=False))
        self.assertEqual(verdict, "not quotable")

    def test_a_legacy_cell_requests_no_placement_so_none_needs_applying(self):
        verdict, reasons = self.verdict(report(placement="legacy", applied=False))
        self.assertEqual(verdict, "quotable", reasons)


class ClassificationTests(unittest.TestCase):
    def verdict(self, rep):
        return audit.classify(rep, audit.audit_run(rep))

    def test_a_declared_30hz_cell_that_meets_its_rate_is_quotable(self):
        # Before the floor followed the declared rate, a 30 Hz cell presenting
        # exactly 30 fps came back as a failed 60 and needed a "gate-parameter"
        # caveat to be quotable at all. The row is now simply clean.
        verdict, reasons = self.verdict(report(z_fps=30.0, plan_fps=30))
        self.assertEqual(verdict, "quotable", reasons)
        self.assertFalse(any("gate-parameter" in r for r in reasons))

    def test_a_declared_30hz_cell_that_misses_its_rate_is_still_a_collapse(self):
        verdict, reasons = self.verdict(report(z_fps=12.0, plan_fps=30))
        self.assertEqual(verdict, "quotable with a caveat")
        self.assertTrue(any("collapse" in r for r in reasons), reasons)

    def test_a_stress_cell_falling_short_is_a_collapse(self):
        verdict, reasons = self.verdict(report(z_fps=36.0, overdraw=64))
        self.assertEqual(verdict, "quotable with a caveat")
        self.assertTrue(any("collapse" in r for r in reasons))

    def test_a_cell_far_below_its_plan_rate_is_a_collapse(self):
        verdict, reasons = self.verdict(report(z_fps=4.0, plan_fps=60))
        self.assertEqual(verdict, "quotable with a caveat")
        self.assertTrue(any("collapse" in r for r in reasons))

    def test_censored_latency_is_a_caveat_not_a_number(self):
        verdict, reasons = self.verdict(report(e2e=6800.0, p90=9909.0, max_ms=9990.0))
        self.assertEqual(verdict, "quotable with a caveat")
        self.assertTrue(any("censored" in r for r in reasons))

    def test_normal_latency_is_not_called_censored(self):
        _, reasons = self.verdict(report(e2e=160.0))
        self.assertFalse(any("censored" in r for r in reasons))


class PhysicsTests(unittest.TestCase):
    def test_e2e_below_rtt_is_flagged_only_where_the_leg_is_on_the_frame_path(self):
        ok, _ = audit._wan_physics({"placement": "all_cloud", "e2e_p50": 120.0,
                                    "rtt_p50": 150.0})
        self.assertFalse(ok)
        # All Edge never crosses the X<->Y leg, so 20 ms is normal there.
        ok, _ = audit._wan_physics({"placement": "all_edge", "e2e_p50": 20.0,
                                    "rtt_p50": 150.0})
        self.assertTrue(ok)

    def test_fps_coherence_allows_a_small_spread(self):
        ok, _ = audit._fps_coherent({"x_fps": 60.0, "y_fps": 60.0, "z_fps": 58.0})
        self.assertTrue(ok)
        ok, message = audit._fps_coherent({"x_fps": 60.0, "y_fps": 60.0,
                                           "z_fps": 45.0})
        self.assertFalse(ok)
        self.assertIn("disagree", message)

    def test_expected_fps_comes_from_the_plan(self):
        self.assertEqual(audit.expected_fps({"plan": {"y_video": {"fps": 30}}}), 30.0)
        self.assertEqual(audit.expected_fps({"plan": {}}), 60.0)

    def test_an_edge_rendered_cell_needs_no_placement_applied(self):
        # All Edge works with Cloud X absent - that is how the hardware session ran.
        verdict, reasons = audit.classify(
            report(placement="all_edge", applied=False),
            audit.audit_run(report(placement="all_edge", applied=False)))
        self.assertEqual(verdict, "quotable", reasons)

    def test_a_rate_within_twenty_percent_of_the_plan_is_near_capacity(self):
        # 50 fps on a 60 Hz plan is the cell sitting on its own boundary, not a fault.
        rep = report(z_fps=50.0, plan_fps=60)
        verdict, reasons = audit.classify(rep, audit.audit_run(rep))
        self.assertEqual(verdict, "quotable with a caveat")
        self.assertTrue(any("near-capacity" in r for r in reasons))

    def test_a_rate_far_below_the_plan_is_still_unexplained(self):
        # 40 fps on a 60 Hz plan with no stress and no capacity story must be looked at.
        rep = report(z_fps=40.0, plan_fps=60)
        verdict, reasons = audit.classify(rep, audit.audit_run(rep))
        self.assertEqual(verdict, "not quotable")
        self.assertTrue(any(r.startswith("UNEXPLAINED") for r in reasons))


if __name__ == "__main__":
    unittest.main()
