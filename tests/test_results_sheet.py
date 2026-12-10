"""Tests for tools/results_sheet.py — the tables of the two documents.

The generator decides what a reader sees as "the result", so the rules it applies
are pinned here: how a condition is named, that only the ×32 level counts as the
stress column, that a missing video block does not invent a resolution, and that
`--check` notices a hand edit inside a generated region.
"""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.results_sheet as rs


def report(placement="all_edge", events=(), render_overdraw=1, client_overdraw=1,
           video="1280x720", fps=60, workload="medium", e2e=20.0, p90=25.0,
           z_fps=60.0, cpu=(0.0, 0.9, 0.68), rss=(120.0, 160.0, 85.0)):
    env = {"render_overdraw": render_overdraw, "client_overdraw": client_overdraw,
           "video_applied_y": {"size": [1280, 720], "fps": fps} if video else None,
           "video_applied": {"size": [1280, 720], "fps": fps} if video else None}
    summary = {"e2e_raw": {"p50": e2e, "p90": p90, "max": p90 * 1.2, "n": 10},
               "z_fps": {"p50": z_fps}, "ticks_per_s": {"p50": None},
               "cpu_x": {"p50": cpu[0]}, "cpu_y": {"p50": cpu[1]},
               "cpu_z": {"p50": cpu[2]}, "rss_x": {"p50": rss[0]},
               "rss_y": {"p50": rss[1]}, "rss_z": {"p50": rss[2]}}
    return {"id": "20261205-120000",
            "plan": {"name": "cell", "placement": placement,
                     "events": list(events), "workload": workload},
            "summary": summary, "environment": env,
            "samples": [{"t": i} for i in range(10)]}


def entry(rep=None, rid="20261205-120000"):
    rep = rep or report()
    row = rs.run_row(rep)
    if (rep["summary"]["z_fps"]["p50"] or 0) < 57:
        row["valid"] = False
        row["reason"] = "z_fps below the gate"
    return {"id": rid, "report": rep, "row": row}


class NamingTests(unittest.TestCase):
    def test_placement_names(self):
        self.assertEqual(rs.placement_of(report("all_cloud")), "All Cloud")
        self.assertEqual(rs.placement_of(report("custom")), "Offload D/E")
        self.assertEqual(rs.placement_of(report("legacy")), "legacy auto")

    def test_video_uses_units_and_the_applied_stream(self):
        self.assertEqual(rs.video_of(report()), "1280x720 @ 60 Hz")
        self.assertEqual(rs.video_of(report(video=None)), "—")

    def test_a_plan_without_a_delay_event_is_the_real_link(self):
        self.assertEqual(rs.condition_of(report(events=[])), "none (real link)")

    def test_a_baseline_delay_is_named_by_its_size(self):
        rep = report(events=[{"kind": "delay", "delay_ms": 100, "at_s": 0}])
        self.assertEqual(rs.condition_of(rep), "100 ms injected")

    def test_a_delay_with_a_hold_is_a_spike(self):
        rep = report(events=[{"kind": "delay", "delay_ms": 300, "at_s": 25,
                              "hold_s": 5}])
        self.assertEqual(rs.condition_of(rep), "300 ms spike (5 s @ t=25 s)")

    def test_workload_is_the_load_axis_when_the_raster_is_loaded(self):
        self.assertEqual(rs.workload_of(report()), "medium")
        self.assertEqual(rs.workload_of(report(workload="heavy")), "heavy")
        self.assertEqual(rs.workload_of(report(render_overdraw=32)),
                         "stress (raster ×32)")
        self.assertEqual(rs.workload_of(report(client_overdraw=8)),
                         "stress (raster ×8)")


class CombinationTests(unittest.TestCase):
    def test_only_the_x32_level_counts_as_a_combination(self):
        runs = [entry(report(render_overdraw=32), "a"),
                entry(report(render_overdraw=8), "b"),
                entry(report(render_overdraw=64), "c")]
        cells = rs.combinations(runs)
        self.assertEqual(len(cells), 1)
        self.assertIn("stress (raster ×32)", [k[2] for k in cells])

    def test_one_row_per_combination_with_units_in_the_header(self):
        runs = [entry(report(e2e=22.0), "a"), entry(report(e2e=24.0), "b")]
        text = "\n".join(rs.combination_lines(runs))
        self.assertIn("| placement | video | workload | condition | n (runs) |", text)
        self.assertIn("e2e p50 (ms)", text)
        self.assertIn("Z fps (1/s)", text)
        self.assertIn("CPU X/Y/Z (cores)", text)
        self.assertIn("| All Edge | 1280x720 @ 60 Hz | medium | none (real link) | 2 "
                      "| 23.0 |", text)

    def test_a_cell_below_the_gate_is_marked(self):
        text = "\n".join(rs.combination_lines([entry(report(z_fps=40.0))]))
        self.assertIn("40.0 ✗", text)

    def test_conditions_are_ordered_none_then_baseline_then_spike(self):
        spike = {"kind": "delay", "delay_ms": 300, "at_s": 25, "hold_s": 5}
        runs = [entry(report(events=[spike]), "a"),
                entry(report(events=[{"kind": "delay", "delay_ms": 100, "at_s": 0}]), "b"),
                entry(report(events=[]), "c")]
        text = "\n".join(rs.combination_lines(runs))
        self.assertLess(text.index("Condition: none (real link)"),
                        text.index("Condition: 100 ms injected"))
        self.assertLess(text.index("Condition: 100 ms injected"),
                        text.index("Condition: 300 ms spike"))

    def test_resolution_and_rate_are_ordered_720p60_1080p30_1080p60(self):
        def rep(size, fps):
            r = report()
            for key in ("video_applied", "video_applied_y"):
                r["environment"][key] = {"size": list(size), "fps": fps}
            return r
        runs = [entry(rep((1920, 1080), 60), "a"),
                entry(rep((1920, 1080), 30), "b"),
                entry(rep((1280, 720), 60), "c")]
        text = "\n".join(rs.combination_lines(runs))
        self.assertLess(text.index("1280x720 @ 60 Hz"),
                        text.index("1920x1080 @ 30 Hz"))
        self.assertLess(text.index("1920x1080 @ 30 Hz"),
                        text.index("1920x1080 @ 60 Hz"))

    def test_loads_are_ordered_medium_heavy_stress(self):
        runs = [entry(report(render_overdraw=32), "a"),
                entry(report(workload="heavy"), "b"),
                entry(report(), "c")]
        text = "\n".join(rs.combination_lines(runs))
        self.assertLess(text.index("| medium |"), text.index("| heavy |"))
        self.assertLess(text.index("| heavy |"), text.index("| stress (raster ×32) |"))

    def test_a_designed_cell_that_has_not_run_still_gets_a_row(self):
        # Designed cells with no runs yet still appear with 0 runs and em dashes
        # in every metric column so the shape of the plan remains visible.
        rows = [line for line in rs.combination_lines([]) if "| 0 | — |" in line]
        self.assertTrue(rows)
        self.assertTrue(any(line.startswith("| All Cloud |") for line in rows))
        self.assertTrue(any("| 0 | — | — | — | — | — | — | — |" in line
                            for line in rows), rows[0])

    def test_a_measured_cell_outside_the_design_is_kept_as_extra(self):
        # 1080p30 is designed at the real link for the medium load only, so a
        # heavy one is not required - but it was measured and must not vanish.
        text = "\n".join(rs.combination_lines(
            [entry(report(events=[], workload="heavy", fps=30), "a")]))
        self.assertIn("| All Edge | 1280x720 @ 30 Hz | heavy |", text)

    def test_combination_and_floor_tables_report_ram_rss(self):
        combo = "\n".join(rs.combination_lines([entry(report(events=[]))]))
        self.assertIn("| RAM X/Y/Z (MB) |", combo)
        self.assertIn("| 120 / 160 / 85 |", combo)
        rep = report(placement="legacy")
        rep["environment"]["placement"] = "local"
        floor = "\n".join(rs.baseline_lines([entry(rep)]))
        self.assertIn("| RAM Z (MB) |", floor)
        self.assertIn("| 85 |", floor)

    def test_the_delta_column_is_the_matched_real_link_difference(self):
        # The reason the real link is mirrored cell-for-cell: the injection is
        # quotable as a delta, so +100 means the 100 ms arrived intact.
        injected = report(events=[{"kind": "delay", "delay_ms": 100, "at_s": 0}],
                          e2e=120.0)
        real = report(events=[], e2e=20.0)
        text = "\n".join(rs.combination_lines([entry(injected, "a"), entry(real, "b")]))
        row = next(l for l in text.split("\n")
                   if l.startswith("| All Edge") and "100 ms injected" in l)
        fields = [x.strip() for x in row.split("|")]
        self.assertEqual(fields[7], "+100.0")

    def test_a_cell_without_its_real_link_twin_has_no_delta(self):
        injected = report(events=[{"kind": "delay", "delay_ms": 100, "at_s": 0}],
                          e2e=120.0)
        text = "\n".join(rs.combination_lines([entry(injected, "a")]))
        row = next(l for l in text.split("\n")
                   if l.startswith("| All Edge") and "100 ms injected" in l)
        fields = [x.strip() for x in row.split("|")]
        self.assertEqual(fields[7], "—")


class BaselineTests(unittest.TestCase):
    def local(self):
        rep = report(placement="legacy")
        rep["environment"]["placement"] = "local"
        return entry(rep)

    def test_a_local_floor_is_not_a_placement_row(self):
        self.assertEqual(rs.combinations([self.local()]), {})

    def test_a_local_floor_has_its_own_table(self):
        text = "\n".join(rs.baseline_lines([self.local()]))
        self.assertIn("| measured on | resolution / rate | workload |", text)
        self.assertIn("1280x720 @ 60 Hz", text)
        self.assertIn("render p50 (ms)", text)

    def test_the_floor_quotes_the_cpu_it_costs(self):
        # On one machine the CPU is the whole cost, so the floor table carries the
        # same "cores" figure the grid's client column does.
        text = "\n".join(rs.baseline_lines([self.local()]))
        self.assertIn("CPU Z (cores)", text)
        self.assertIn("0.68", text)          # the helper's cpu_z p50

    def test_two_hosts_never_pool_into_one_floor_row(self):
        # A floor is a property of the box: 0.9 ms on one machine and 1.4 ms on
        # another are two rows, and their average would describe neither.
        first, second = self.local(), self.local()
        first["report"]["environment"]["reason"] = "local play on box-a"
        second["report"]["environment"]["reason"] = "local play on box-b"
        text = "\n".join(rs.baseline_lines([first, second]))
        rows = [line for line in text.split("\n") if line.startswith("| box-")]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all("| 1 |" in row for row in rows), rows)

    def test_the_host_comes_from_the_report_not_the_plan(self):
        report = self.local()["report"]
        report["environment"]["reason"] = "local play on box-c"
        self.assertEqual(rs.local_host(report), "box-c")
        report["environment"].pop("reason")
        report["plan"]["name"] = "local floor on box-d (medium, 1280x720, strafe)"
        self.assertEqual(rs.local_host(report), "box-d")

    def test_no_local_runs_means_no_baseline_block(self):
        self.assertEqual(rs.baseline_lines([entry(report())]), [])


class WireTests(unittest.TestCase):
    def test_x_rendered_patterns_report_the_wan_leg(self):
        rep = report(placement="all_cloud")
        rep["environment"]["frame_kb"] = {"x": 6.9, "y": 8.8}
        mbps = rs.wire_mbps(rep, {"z_fps": 60.0, "ticks": None})
        self.assertAlmostEqual(mbps, 6.9 * 8.192 * 60, places=1)   # frame_kb.x, not y

    def test_all_edge_reports_the_lan_leg(self):
        rep = report(placement="all_edge")
        rep["environment"]["frame_kb"] = {"x": None, "y": 4.1}
        self.assertAlmostEqual(rs.wire_mbps(rep, {"z_fps": 60.0, "ticks": None}),
                               4.1 * 8.192 * 60, places=1)

    def test_client_render_reports_state_per_tick(self):
        rep = report(placement="client_render")
        rep["environment"]["frame_kb"] = {"x": None, "y": 0.0}
        rep["environment"]["channels"] = {"state_msgs": 100, "state_bytes": 895800}
        kbit = rs.wire_mbps(rep, {"z_fps": 60.0, "ticks": None})
        self.assertAlmostEqual(kbit, 8958 * 8 * 60 / 1e3, places=1)

    def test_a_chain_uses_its_tick_rate_not_its_fps(self):
        rep = report(placement="custom")
        rep["environment"]["frame_kb"] = {"x": None, "y": 3.4}
        rep["environment"]["channels"] = {"state_msgs": 100, "state_bytes": 6700}
        kbit = rs.wire_mbps(rep, {"z_fps": 16.8, "ticks": 16.0})
        self.assertAlmostEqual(kbit, 67 * 8 * 16.0 / 1e3, places=3)


class CurveTests(unittest.TestCase):
    def test_both_curves_are_printed_in_ascending_level_order(self):
        def run(level, name, placement="all_edge", client=1):
            rep = report(placement=placement, render_overdraw=level,
                         client_overdraw=client)
            rep["plan"]["name"] = name
            return entry(rep, f"{name}-{level}")
        runs = [run(level, "WS5 render load - All Edge, overdraw x%d" % level)
                for level in (16, 2, 8)]
        runs += [run(1, "WS5 super stress - client renderer x%d" % level,
                     placement="client_render", client=level)
                 for level in (32, 4)]
        text = "\n".join(rs.curve_lines(runs))
        self.assertIn("raster passes (×)", text)
        self.assertIn("client raster passes (×)", text)
        self.assertLess(text.index("| ×2"), text.index("| ×8"))
        self.assertLess(text.index("| ×8"), text.index("| ×16"))
        self.assertLess(text.index("| ×4"), text.index("| ×32"))


class CensoredMarkerTests(unittest.TestCase):
    """A row whose frames could not be timed must not print a bare median.

    Those frames are missing from the percentiles because their input had aged out of
    the client's history, so the median is the edge of the ruler. The table marks it.
    """

    def test_a_censored_cell_is_prefixed_with_a_floor_sign(self):
        rep = report(e2e=6800.0)
        rep["environment"]["e2e_censored"] = 41
        text = "\n".join(rs.combination_lines([entry(rep)]))
        self.assertIn("6800.0", text)
        self.assertIn("≥6800.0", text)

    def test_a_clean_cell_is_not_marked(self):
        text = "\n".join(rs.combination_lines([entry(report(e2e=160.0))]))
        self.assertIn("160.0", text)
        self.assertNotIn("≥160.0", text)

    def test_a_never_measured_cell_stays_an_em_dash(self):
        rep = report(e2e=0.0, p90=0.0)
        rep["environment"]["e2e_censored"] = 7
        text = "\n".join(rs.combination_lines([entry(rep)]))
        self.assertNotIn("≥—", text)


class SessionMarkTests(unittest.TestCase):
    """A row measured by the second session must say so in the table.

    The real-link condition was measured after the main session, on the same tier code
    but a different run; pooling the rows is right, silently pooling them is not.
    """

    def cell(self, dataset):
        rep = report()
        return {"id": "x", "report": rep, "row": rs.run_row(rep), "dataset": dataset}

    def test_only_the_main_session_row_is_unmarked(self):
        main = self.cell("session_20261206")
        extra = self.cell("condition_cross_20261207")
        self.assertEqual(rs.session_mark([main]), "")
        self.assertIn("†", rs.session_mark([main, extra]))

    def test_the_table_carries_the_marker(self):
        rows = [self.cell("session_20261206"), self.cell("condition_cross_20261207")]
        text = "\n".join(rs.combination_lines(rows))
        self.assertIn("†", text)

    def test_a_row_without_a_dataset_key_is_not_marked(self):
        self.assertEqual(rs.session_mark([{"id": "y"}]), "")

    def test_a_low_latency_cell_is_not_marked_even_with_censored_frames(self):
        # 48 ms with a handful of untimed frames at the start of a run: the median is
        # not a floor, and a sign here would cry wolf.
        rep = report(e2e=48.0)
        rep["environment"]["e2e_censored"] = 8
        text = "\n".join(rs.combination_lines([entry(rep)]))
        self.assertIn("48.0", text)
        self.assertNotIn("≥48.0", text)

