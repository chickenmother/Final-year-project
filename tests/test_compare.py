"""Tests for the WS4.2 report comparison."""
import unittest

from common import compare as cmp


def _report(report_id, placement, e2e=15.0, p90=16.0, fps=60.0,
            workload="medium", offload=None, task_stats=None, tasks=None,
            ticks=None, crossings=None):
    plan = {"placement": placement, "workload": workload,
            "video_preset": "A1"}
    if tasks:
        plan["placement_tasks"] = dict(tasks)
    summary = {
        "e2e": {"n": 50, "p50": e2e, "p90": p90, "p99": p90 + 1},
        "rtt": {"n": 50, "p50": 2.0, "p90": 3.0},
        "x_fps": {"n": 50, "p50": fps},
        "y_fps": {"n": 50, "p50": fps},
        "z_fps": {"n": 50, "p50": fps},
        "x_encode": {"n": 50, "p50": 5.5},
        "x_encode_p95": {"n": 50, "p50": 6.0},
        "z_decode": {"n": 50, "p50": 2.5},
    }
    if ticks is not None:
        summary["ticks_per_s"] = {"n": 50, "p50": ticks}
    environment = {
        "placement": placement,
        "placement_applied": placement != "legacy",
        "mode_final": "Y" if placement == "all_edge" else "X",
        "task_stats": task_stats or {},
        "offload": offload or {},
    }
    if ticks is not None:                    # flow control is per run, not per sample
        summary.pop("ticks_per_s")
        environment.update(ticks_per_s=ticks, tick_backwards=0, chain_timeouts=0)
    if crossings is not None:
        environment["crossings"] = crossings
    return {
        "id": report_id,
        "duration_s": 12.0,
        "plan": plan,
        "environment": environment,
        "summary": summary,
        "samples": [{"t": index * 0.2} for index in range(10)],
    }


class SummariseTests(unittest.TestCase):
    def test_flattens_metrics_and_tasks(self):
        report = _report("20260101-000001", "offload_ab", e2e=14.5,
                         offload={"kb_s": 530.0, "total": 2000},
                         task_stats={"sim": {"Y": {"p50": 0.06}},
                                     "render": {"X": {"p50": 0.7}},
                                     "net": {"Z": {"p50": 3.0}}})
        row = cmp.summarise(report)
        self.assertEqual(row["placement"], "offload_ab")
        self.assertEqual(row["e2e_p50"], 14.5)
        self.assertEqual(row["samples"], 10)
        self.assertEqual(row["sim_y"], 0.06)
        self.assertEqual(row["render_x"], 0.7)
        self.assertIsNone(row["render_y"])
        self.assertEqual(row["offload_kb_s"], 530.0)

    def test_missing_environment_defaults_to_legacy(self):
        row = cmp.summarise({"id": "x", "plan": {}, "environment": {},
                             "summary": {}, "samples": []})
        self.assertEqual(row["placement"], "legacy")
        self.assertFalse(row["placement_applied"])
        self.assertIsNone(row["e2e_p50"])


class SelectionTests(unittest.TestCase):
    def test_pick_newest_per_placement(self):
        reports = [
            _report("20260101-000001", "all_cloud", e2e=20.0),
            _report("20260102-000001", "all_cloud", e2e=15.0),
            _report("20260103-000001", "all_edge", e2e=13.0),
        ]
        rows = cmp.pick(reports)
        self.assertEqual([row["placement"] for row in rows],
                         ["all_cloud", "all_edge"])
        self.assertEqual(rows[0]["id"], "20260102-000001")   # newest kept

    def test_workload_and_placement_filters(self):
        reports = [
            _report("20260101-000001", "all_cloud", workload="light"),
            _report("20260102-000001", "all_cloud", workload="medium"),
            _report("20260103-000001", "offload_ab", workload="medium"),
        ]
        rows = cmp.pick(reports, workload="medium")
        self.assertEqual(len(rows), 2)
        only = cmp.pick(reports, placements=("offload_ab",))
        self.assertEqual([row["placement"] for row in only], ["offload_ab"])

    def test_rows_are_sorted_by_pattern_order(self):
        reports = [_report("20260103-000001", "all_edge"),
                   _report("20260101-000001", "all_cloud"),
                   _report("20260102-000001", "offload_ab")]
        self.assertEqual([row["placement"] for row in cmp.pick(reports)],
                         ["all_cloud", "offload_ab", "all_edge"])


class DeltaTests(unittest.TestCase):
    def test_delta_against_all_cloud(self):
        rows = cmp.compare([_report("20260101-000001", "all_cloud", e2e=15.0),
                            _report("20260102-000001", "offload_ab", e2e=16.5),
                            _report("20260103-000001", "all_edge", e2e=13.0)])
        by_placement = {row["placement"]: row for row in rows}
        self.assertEqual(by_placement["all_cloud"]["e2e_p50_delta"], 0.0)
        self.assertAlmostEqual(by_placement["offload_ab"]["e2e_p50_delta"], 1.5)
        self.assertAlmostEqual(by_placement["offload_ab"]["e2e_pct"], 10.0)
        self.assertAlmostEqual(by_placement["all_edge"]["e2e_p50_delta"], -2.0)

    def test_no_baseline_leaves_deltas_empty(self):
        rows = cmp.compare([_report("20260101-000001", "all_edge", e2e=13.0)])
        self.assertIsNone(rows[0]["e2e_p50_delta"])
        self.assertIsNone(rows[0]["e2e_pct"])


class OutputTests(unittest.TestCase):
    def test_markdown_table(self):
        rows = cmp.compare([_report("20260101-000001", "all_cloud", e2e=15.0),
                            _report("20260102-000001", "offload_ab", e2e=16.5,
                                    offload={"kb_s": 530.0},
                                    task_stats={"render": {"X": {"p50": 0.7}},
                                                "encode": {"X": {"p50": 5.6}}})])
        text = cmp.markdown(rows)
        header = text.splitlines()[0]
        self.assertIn("chain", header)
        self.assertIn("ticks/s", header)
        self.assertIn("rtt p50", header)
        self.assertIn("e2e p50", header)
        self.assertIn("e2e − n·rtt", header)
        self.assertIn("all_cloud", text)
        self.assertIn("+1.50 ms (+10.0%)", text)
        self.assertIn("2.00 ms", text)      # rtt from the fixture
        self.assertIn("13.00 ms", text)     # e2e 15.0 − rtt 2.0
        self.assertIn("X 0.70", text)
        self.assertIn("530.0 KB/s", text)
        self.assertIn("—", text)          # missing values stay explicit

    def test_markdown_beyond_net_is_blank_without_e2e(self):
        row = cmp.summarise({"id": "x", "plan": {"placement": "all_cloud"},
                             "environment": {}, "summary": {"rtt": {"p50": 2.0}},
                             "samples": []})
        text = cmp.markdown([row])
        cells = [cell.strip() for cell in text.splitlines()[2].split("|")]
        self.assertEqual(cells[3], "—")                 # chain
        self.assertEqual(cells[4], "2.00 ms")           # rtt still shown
        self.assertEqual(cells[5:7], ["—", "—"])        # e2e, e2e − rtt

    def test_beyond_net_blank_when_the_frame_path_skips_the_x_y_leg(self):
        edge = cmp.markdown(cmp.compare([_report("20260101-000001", "all_edge")]))
        cells = [cell.strip() for cell in edge.splitlines()[2].split("|")]
        self.assertEqual(cells[4], "2.00 ms")            # rtt was measured
        self.assertEqual(cells[5], "15.00 ms")           # e2e
        self.assertEqual(cells[6], "—")                  # not on this path
        cloud = cmp.markdown(cmp.compare(
            [_report("20260101-000002", "all_cloud")]))
        cloud_cells = [cell.strip() for cell in cloud.splitlines()[2].split("|")]
        self.assertEqual(cloud_cells[6], "13.00 ms")     # 15.0 − 2.0

    def test_csv_round_trip(self):
        rows = cmp.compare([_report("20260101-000001", "all_cloud")])
        text = cmp.csv_text(rows)
        header = text.splitlines()[0]
        self.assertTrue(header.startswith("id,placement,placement_applied"))
        self.assertIn("20260101-000001,all_cloud", text)
        self.assertEqual(len(text.strip().splitlines()), 2)


class ChainLabelTests(unittest.TestCase):
    def test_groups_consecutive_stages(self):
        self.assertEqual(
            cmp.chain_label({"A": "X", "B": "X", "C": "Y", "D": "Y", "E": "Y",
                             "L": "X"}),
            "A,B→X · C,D,E→Y")
        self.assertEqual(
            cmp.chain_label({"A": "X", "B": "Y", "C": "X", "D": "X",
                             "E": "X", "L": "X"}),
            "A→X · B→Y · C,D,E→X")
        self.assertEqual(
            cmp.chain_label({"A": "y", "B": "y", "C": "y", "D": "y",
                             "E": "y"}), "A,B,C,D,E→Y")

    def test_presets_have_no_chain(self):
        self.assertEqual(cmp.chain_label({}), "—")
        self.assertEqual(cmp.chain_label(None), "—")

    def test_chain_and_tick_rate_reach_the_table(self):
        rows = cmp.compare([
            _report("20260101-000001", "all_cloud"),
            _report("20260102-000001", "custom", e2e=120.0, ticks=9.8,
                    tasks={"A": "X", "B": "X", "C": "Y", "D": "Y", "E": "Y",
                           "L": "X"}),
        ])
        text = cmp.markdown(rows)
        self.assertIn("A,B→X · C,D,E→Y", text)
        self.assertIn("9.8 · 0 · 0", text)        # ticks/s · backwards · timeouts
        row = [r for r in rows if r["placement"] == "custom"][0]
        self.assertEqual(row["chain"], "A,B→X · C,D,E→Y")
        self.assertEqual(row["ticks_per_s"], 9.8)
        # the preset row keeps an explicit dash rather than a fake label
        cloud = [r for r in rows if r["placement"] == "all_cloud"][0]
        self.assertEqual(cloud["chain"], "—")


    def test_no_percentage_against_a_sub_millisecond_floor(self):
        rows = cmp.compare([_report("20260101-000001", "local", e2e=0.9),
                            _report("20260102-000001", "all_edge", e2e=30.9)],
                           baseline="local")
        edge = [row for row in rows if row["placement"] == "all_edge"][0]
        self.assertAlmostEqual(edge["e2e_p50_delta"], 30.0, places=2)
        self.assertIsNone(edge["e2e_pct"])       # 3300% would be noise
        text = cmp.markdown(rows)
        self.assertIn("+30.00 ms", text)
        self.assertNotIn("%", text.split("+30.00 ms")[1].split("|")[0])

    def test_chain_with_two_crossings_subtracts_two_legs(self):
        # e2e 15.0, rtt 2.0, 2 crossings -> 15.0 - 4.0 = 11.0 ms of pipeline
        rows = cmp.compare([_report("20260101-000001", "custom", e2e=15.0,
                                    ticks=4.6, crossings=2,
                                    tasks={"A": "X", "B": "Y", "C": "X",
                                           "D": "X", "E": "X", "L": "X"})])
        cells = [cell.strip() for cell in
                 cmp.markdown(rows).splitlines()[2].split("|")]
        self.assertEqual(cells[3], "A→X · B→Y · C,D,E→X")
        self.assertEqual(cells[4], "2.00 ms")     # rtt
        self.assertEqual(cells[5], "15.00 ms")    # e2e
        self.assertEqual(cells[6], "11.00 ms")    # e2e - 2 x rtt

    def test_chain_without_crossings_shows_no_beyond_column(self):
        rows = cmp.compare([_report("20260101-000001", "custom", e2e=15.0,
                                    ticks=60.0, crossings=0,
                                    tasks={"A": "Y", "B": "Y", "C": "Y",
                                           "D": "Y", "E": "Y", "L": "X"})])
        cells = [cell.strip() for cell in
                 cmp.markdown(rows).splitlines()[2].split("|")]
        self.assertEqual(cells[6], "—")           # no leg to remove
        self.assertEqual(cells[10], "60.0 · 0 · 0")


class RawLatencyTests(unittest.TestCase):
    """e2e_raw (true per-frame latency) must win over the old EMA series."""

    def test_raw_is_preferred_and_the_source_is_recorded(self):
        report = _report("20260101-000001", "all_cloud", e2e=15.0)
        report["summary"]["e2e_raw"] = {"n": 50, "p50": 18.0, "p90": 24.0,
                                        "p99": 31.0}
        row = cmp.summarise(report)
        self.assertEqual(row["e2e_p50"], 18.0)
        self.assertEqual(row["e2e_p90"], 24.0)
        self.assertEqual(row["e2e_p99"], 31.0)
        self.assertEqual(row["e2e_source"], "raw")
        self.assertEqual(row["e2e_ema_p50"], 15.0)   # kept, for comparison

    def test_old_reports_fall_back_to_the_ema(self):
        row = cmp.summarise(_report("20260101-000001", "all_cloud", e2e=15.0))
        self.assertEqual(row["e2e_p50"], 15.0)
        self.assertEqual(row["e2e_source"], "ema")
        self.assertIsNone(row["e2e_ema_p50"])


class ValidityTests(unittest.TestCase):
    def test_clean_run_is_valid(self):
        rows = cmp.compare([_report("20260101-000001", "all_cloud",
                                    ticks=60.0, crossings=0)])
        self.assertTrue(rows[0]["valid"])
        self.assertEqual(rows[0]["invalid_reason"], "")
        self.assertIn("ok", cmp.markdown(rows))

    def test_each_gate_flags_a_row(self):
        checks = [
            ({"samples": []}, "no samples"),
            ({"rtt_p50": 0.0}, "rtt 0"),
            ({"tick_backwards": 3}, "3 backwards"),
            ({"stalls": 2}, "2 stalls"),
            ({"z_fps": 41.0}, "z_fps 41"),
        ]
        base = {"samples": 300, "rtt_p50": 100.0, "z_fps": 60.0,
                "tick_backwards": 0, "stalls": 0}
        self.assertEqual(cmp.validity(base), [])
        for override, fragment in checks:
            row = dict(base, **override)
            problems = cmp.validity(row)
            self.assertTrue(any(fragment in item for item in problems),
                            f"{override} -> {problems}")
            self.assertFalse(cmp.annotate([row])[0]["valid"])

    def test_client_render_is_priced_with_the_z_y_leg(self):
        # WS5: D on Z means the only crossing is Y<->Z, so e2e - n.rtt must use
        # rtt_zy, not the X<->Y probe (which would be the wrong link).  A preset
        # placement has no placement_tasks, so the chain label is "—" and the
        # legs must come from render_tier alone.
        report = _report("20261201-000001", "client_render", e2e=40.0,
                         tasks={"A": "Y", "B": "Y", "C": "Y", "D": "Z",
                                "E": "Z", "L": "X"},
                         crossings=1)
        report["environment"].update(render_tier="Z", z_display={})
        report["summary"]["rtt_zy"] = {"n": 50, "p50": 10.0}
        row = cmp.compare([report])[0]
        self.assertEqual(row["chain"], "A,B,C→Y · D,E→Z")
        self.assertTrue(row["valid"], row.get("invalid_reason"))
        text = cmp.markdown([row])
        # 40 - 1 * 10 (the Y<->Z leg), not 40 - 1 * 2 (the X<->Y probe)
        self.assertIn("30.00 ms", text)
        self.assertNotIn("38.00 ms", text)
        # without placement_tasks (a preset report) the leg still counts
        preset = _report("20261201-000002", "client_render", e2e=40.0)
        preset["environment"]["render_tier"] = "Z"
        preset["summary"]["rtt_zy"] = {"n": 50, "p50": 10.0}
        self.assertEqual(cmp._legs({"render_tier": "Z", "mode_final": "Y"}), 1)
        self.assertIn("30.00 ms", cmp.markdown(cmp.compare([preset])))

    def test_wan_free_rows_are_exempt_from_the_rtt_gate(self):
        # WS5: a chain that never crosses the WAN has no X<->Y RTT to report;
        # the gate exists to prove the link was exercised, so it must not flag
        # edge-only rows (they were being reported invalid for a missing link
        # they never used).
        edge_only = {"samples": 300, "rtt_p50": 0.0, "z_fps": 60.0,
                     "tick_backwards": 0, "stalls": 0, "chain": "X>Y>Z",
                     "crossings": 0, "mode_final": "Y"}
        self.assertEqual(cmp.validity(edge_only), [])
        self.assertTrue(cmp.annotate([edge_only])[0]["valid"])
        over_wan = dict(edge_only, crossings=1)
        self.assertIn("rtt 0", cmp.validity(over_wan))

    def test_min_z_fps_is_configurable(self):
        row = {"samples": 10, "rtt_p50": 5.0, "z_fps": 55.0,
               "tick_backwards": 0, "stalls": 0}
        self.assertTrue(cmp.validity(row))             # 55 < 57 default
        self.assertEqual(len(cmp.validity(row, min_z_fps=50.0)), 0)
        self.assertTrue(cmp.annotate([dict(row)], min_z_fps=50.0)[0]["valid"])

    def test_a_30_hz_cell_is_judged_against_its_own_rate(self):
        # 2026-12-07: the 1080p30 control presented 29.8 fps and was marked
        # "4 < 57", which made the only sub-60 Hz cells the testbed has
        # unquotable even though nothing was wrong with them.
        row = {"samples": 10, "rtt_p50": 5.0, "z_fps": 29.8,
               "tick_backwards": 0, "stalls": 0, "target_fps": 30.0}
        self.assertEqual(cmp.validity(row), [])
        self.assertTrue(cmp.annotate([dict(row)])[0]["valid"])

    def test_a_30_hz_cell_that_misses_its_rate_is_still_invalid(self):
        row = {"samples": 10, "rtt_p50": 5.0, "z_fps": 12.0,
               "tick_backwards": 0, "stalls": 0, "target_fps": 30.0}
        self.assertIn("z_fps 12 < 27", cmp.validity(row))

    def test_a_60_hz_cell_keeps_the_57_floor(self):
        row = {"samples": 10, "rtt_p50": 5.0, "z_fps": 56.0,
               "tick_backwards": 0, "stalls": 0, "target_fps": 60.0}
        self.assertTrue(any("57" in item for item in cmp.validity(row)))

    def test_target_fps_comes_from_the_applied_video(self):
        report = _report("20260101-000002", "all_cloud", fps=30.0)
        report["environment"]["video_applied"] = {"fps": 30, "size": [1920, 1080]}
        self.assertEqual(cmp.summarise(report)["target_fps"], 30.0)

    def test_a_local_x32_floor_passes_the_load_gate(self):
        # A local floor renders on Z, so the load gate must accept Z's render
        # cost; otherwise every local x32 row is silently dropped as "the load
        # was not applied" even though it was.
        report = _report("20260101-000004", "local", fps=30.0)
        report["environment"].update(
            placement="local", render_overdraw=32, client_overdraw=32,
            task_stats={"render": {"Z": {"n": 60, "p50": 9.4}}})
        self.assertTrue(cmp.load_applied(report))
        report["environment"]["task_stats"] = {}
        self.assertFalse(cmp.load_applied(report))

    def test_a_local_x32_floor_that_renders_nothing_is_caught(self):
        report = _report("20260101-000005", "local", fps=60.0)
        report["environment"].update(
            placement="local", render_overdraw=32,
            task_stats={"render": {"Z": {"n": 60, "p50": 0.4}}})
        self.assertFalse(cmp.load_applied(report))

    def test_a_local_30hz_draw_cell_is_valid_although_it_ticks_at_60(self):
        # --present-every 2: the simulation keeps its 60 Hz, the player sees 30.
        # The chain rule would judge that against 0.9 x 58.6 = 53 and fail it.
        row = {"samples": 10, "rtt_p50": 0.0, "placement": "local", "z_fps": 29.3,
               "ticks_per_s": 58.6, "tick_backwards": 0, "stalls": 0,
               "target_fps": 30.0}
        self.assertEqual(cmp.validity(row), [])

    def test_a_local_30hz_cell_that_misses_its_draw_rate_is_still_invalid(self):
        row = {"samples": 10, "rtt_p50": 0.0, "placement": "local", "z_fps": 12.0,
               "ticks_per_s": 58.6, "tick_backwards": 0, "stalls": 0,
               "target_fps": 30.0}
        self.assertIn("z_fps 12 < 27", cmp.validity(row))

    def test_a_chain_is_still_judged_by_its_tick_rate(self):
        # Offload C flow-controls to 1/RTT: 6.5 fps against a 3 tick/s chain is
        # correct, and must not be re-judged against the 60 Hz it declares.
        row = {"samples": 10, "rtt_p50": 5.0, "z_fps": 6.5, "ticks_per_s": 3.0,
               "tick_backwards": 0, "stalls": 0, "target_fps": 60.0}
        self.assertEqual(cmp.validity(row), [])

    def test_render_z_is_available_for_a_local_run(self):
        report = _report("20260101-000006", "local", fps=30.0)
        report["environment"].update(placement="local",
                                     task_stats={"render": {"Z": {"n": 10, "p50": 9.4}}})
        self.assertEqual(cmp.summarise(report)["render_z"], 9.4)

    def test_target_fps_can_come_from_the_edge_video(self):
        # An All Edge cell streams from Y: X has no video_applied at all, so
        # looking only at the cloud tier left the historical 1080p30 All Edge row
        # flagged as a failed 60 Hz cell.
        report = _report("20260101-000003", "all_edge", fps=30.0)
        report["environment"]["video_applied_y"] = {"fps": 30, "size": [1920, 1080]}
        row = cmp.summarise(report)
        self.assertEqual(row["target_fps"], 30.0)
        self.assertEqual(cmp.validity(row), [])

    def test_markdown_shows_rtt_zy_and_the_verdict(self):
        report = _report("20260101-000001", "all_cloud", ticks=60.0,
                         crossings=0)
        report["summary"]["rtt_zy"] = {"n": 50, "p50": 1.8}
        report["environment"]["channels"] = {"stalls": 1}
        rows = cmp.compare([report])
        cells = [cell.strip() for cell in
                 cmp.markdown(rows).splitlines()[2].split("|")][1:-1]
        self.assertEqual(cells[-3], "1.80 ms")         # rtt_zy p50
        # WS5 G: the CPU column sits between rtt_zy and the verdict; a report
        # without resource samples must show dashes, not a misleading zero.
        self.assertEqual(cells[-2], "— / — / —")
        self.assertTrue(cells[-1].startswith("✗"))     # verdict
        self.assertIn("stalls", cells[-1])

    def test_cpu_column_reports_all_three_tiers(self):
        report = _report("20260101-000002", "all_cloud", ticks=60.0)
        for key, value in (("cpu_x", 0.35), ("cpu_y", 0.08), ("cpu_z", 0.61)):
            report["summary"][key] = {"n": 50, "p50": value}
        rows = cmp.compare([report])
        cells = [cell.strip() for cell in
                 cmp.markdown(rows).splitlines()[2].split("|")][1:-1]
        self.assertEqual(cells[-2], "35 / 8 / 61")


    def test_local_floor_has_no_rtt_but_is_still_valid(self):
        report = _report("20260101-000001", "local", ticks=60.0, crossings=0)
        report["summary"]["rtt"] = {"n": 0}
        report["environment"].pop("mode_final", None)
        row = cmp.annotate([cmp.summarise(report)])[0]
        self.assertEqual(row["placement"], "local")
        self.assertTrue(row["valid"])       # rtt 0 is expected without a network
        # ... but a local machine that cannot hold 60 fps is still flagged
        report["summary"]["z_fps"] = {"n": 50, "p50": 41.0}
        self.assertTrue(any("z_fps" in item
                            for item in cmp.validity(cmp.summarise(report))))

    def test_chain_client_fps_is_judged_against_its_tick_rate(self):
        # A 4.6 tick/s chain streams 4.6 fps: that is the design, not a fault.
        chain = {"samples": 100, "rtt_p50": 100.0, "z_fps": 4.6,
                 "tick_backwards": 0, "stalls": 0, "ticks_per_s": 4.6,
                 "chain": "A→X · B→Y · C,D,E→X"}
        self.assertEqual(cmp.validity(chain), [])
        # ... but a chain whose client falls behind its own tick rate is flagged
        lagging = dict(chain, z_fps=2.0)
        self.assertTrue(any("z_fps" in item for item in cmp.validity(lagging)))


class AggregateTests(unittest.TestCase):
    def _runs(self, placement, e2e_values, **kw):
        return [_report(f"2026010{index + 1}-00000{index}", placement, e2e=e2e, **kw)
                for index, e2e in enumerate(e2e_values)]

    def test_median_min_max_spread(self):
        rows = cmp.aggregate(
            [cmp.summarise(report) for report in
             self._runs("all_cloud", [188.1, 186.3, 199.8])
             + self._runs("all_edge", [30.9, 27.2, 30.2])])
        cloud = [row for row in rows if row["placement"] == "all_cloud"][0]
        self.assertEqual(cloud["n"], 3)
        self.assertEqual(cloud["e2e_p50"], 188.1)     # median of the three p50s
        self.assertEqual(cloud["e2e_min"], 186.3)
        self.assertEqual(cloud["e2e_max"], 199.8)
        self.assertAlmostEqual(cloud["e2e_spread"], 7.2, places=1)
        self.assertTrue(cloud["_aggregate"])
        self.assertEqual(len(cloud["reports"]), 3)

    def test_groups_by_plan_not_only_placement(self):
        # same placement, different plan names -> two configurations
        first = _report("20260101-000001", "custom", e2e=118.8,
                        tasks={"A": "X", "B": "B"}, ticks=8.6)
        first["plan"]["name"] = "chain one crossing"
        second = _report("20260102-000001", "custom", e2e=223.7,
                         tasks={"A": "X", "B": "B"}, ticks=4.6)
        second["plan"]["name"] = "chain two crossings"
        rows = cmp.aggregate([cmp.summarise(first), cmp.summarise(second)])
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["plan"] for row in rows},
                         {"chain one crossing", "chain two crossings"})

    def test_single_run_degrades_cleanly(self):
        rows = cmp.aggregate(cmp.compare(
            [_report("20260101-000001", "all_edge", e2e=30.9)]))
        row = rows[0]
        self.assertEqual(row["n"], 1)
        self.assertEqual(row["e2e_min"], row["e2e_max"])
        self.assertEqual(row["e2e_spread"], 0.0)

    def test_validity_is_and_of_the_repeats(self):
        good = _report("20260101-000001", "all_cloud", e2e=100.0)
        bad = _report("20260102-000001", "all_cloud", e2e=120.0)
        bad["summary"]["rtt"] = {"n": 0}                 # rtt 0 -> invalid
        rows = cmp.aggregate([cmp.summarise(good), cmp.summarise(bad)])
        self.assertFalse(rows[0]["valid"])
        self.assertIn("rtt 0", rows[0]["invalid_reason"])

    def test_aborted_repeat_is_not_counted_as_a_value(self):
        good = cmp.summarise(_report("20260101-000001", "all_edge", e2e=1781.65))
        aborted = cmp.summarise(_report("20260102-000001", "all_edge"))
        aborted["e2e_p50"] = None                 # reason=error, no samples
        aborted["samples"] = 0
        rows = cmp.annotate(cmp.aggregate([good, aborted]))
        row = rows[0]
        self.assertEqual(row["n"], 2)             # two runs were attempted
        self.assertEqual(row["values_n"], 1)      # only one produced a number
        self.assertEqual(row["e2e_min"], row["e2e_max"])
        self.assertIn("2 (1 valued)", cmp.markdown(rows))
        self.assertFalse(row["valid"])            # the aborted run still fails it

    def test_resource_columns_are_medians_not_the_first_run(self):
        # WS5 G: an aggregated row says "n repeats, median" - so its CPU/RSS
        # columns must be the median of the repeats. They used to be the first
        # run's values (93 % where the five runs were 93/85/85/84/83).
        runs = self._runs("all_cloud", [179.4, 185.8, 190.2])
        for report, cpu in zip(runs, (0.93, 0.84, 0.85)):
            report["summary"]["cpu_x"] = {"n": 50, "p50": cpu}
            report["summary"]["rss_z"] = {"n": 50, "p50": 100.0}
        rows = cmp.aggregate([cmp.summarise(report) for report in runs])
        row = rows[0]
        self.assertAlmostEqual(row["cpu_x"], 0.85, places=2)
        # column order in an aggregated row ends: ... | CPU | valid | reports
        cells = [cell.strip() for cell in
                 cmp.markdown(cmp.annotate(rows)).splitlines()[2].split("|")][1:-1]
        self.assertTrue(cells[-3].startswith("85 /"), cells)

    def test_aggregate_table_layout_and_delta_of_medians(self):
        rows = cmp.compare(
            self._runs("all_cloud", [188.1, 186.3, 199.8])
            + self._runs("all_edge", [30.9, 27.2, 30.2]),
            aggregate_runs=True)
        text = cmp.markdown(rows)
        header = text.splitlines()[0]
        self.assertIn("n", header)
        self.assertIn("min–max", header)
        self.assertIn("spread", header)
        edge = [row for row in rows if row["placement"] == "all_edge"][0]
        self.assertAlmostEqual(edge["e2e_p50_delta"], round(30.2 - 188.1, 2),
                               places=2)
        self.assertIn("27.20–30.90", text)


if __name__ == "__main__":
    unittest.main()
