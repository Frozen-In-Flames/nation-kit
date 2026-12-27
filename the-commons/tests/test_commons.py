"""Tests for the-commons. Tamper cases edit the raw file."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from the_commons import Commons, CommonsError
from the_commons.cli import main as cli_main

TS = "2026-12-27T00:00:00+00:00"


class CommonsTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "commons.jsonl")
        self.commons = Commons(self.path)

    def tearDown(self):
        self.tmp.cleanup()


class TestPost(CommonsTestCase):
    def seed(self):
        self.commons.register_address("A-1", "Springfield",
                                      "residential", timestamp=TS)
        self.commons.register_address("A-2", "Springfield", "business",
                                      timestamp=TS)
        self.commons.register_address("B-1", "Shelbyville", "po_box",
                                      timestamp=TS)

    def test_routes_and_coverage(self):
        self.seed()
        self.assertEqual(self.commons.coverage()["coverage_ratio"], 0.0)
        built = self.commons.build_routes(timestamp=TS)
        self.assertEqual([r["route_id"] for r in built],
                         ["R-shelbyville", "R-springfield"])
        coverage = self.commons.coverage()
        self.assertEqual(coverage, {"addresses": 3, "covered": 3,
                                    "uncovered": 0,
                                    "coverage_ratio": 1.0})
        # Rebuilding routes nothing twice.
        self.assertEqual(self.commons.build_routes(timestamp=TS), [])
        self.commons.deactivate_route("R-shelbyville", timestamp=TS)
        coverage = self.commons.coverage()
        self.assertEqual(coverage["covered"], 2)
        self.assertAlmostEqual(coverage["coverage_ratio"], 2 / 3)

    def test_new_address_gets_new_route(self):
        self.seed()
        self.commons.build_routes(timestamp=TS)
        self.commons.register_address("A-3", "Springfield",
                                      "residential", timestamp=TS)
        built = self.commons.build_routes(timestamp=TS)
        self.assertEqual(len(built), 1)
        self.assertEqual(built[0]["route_id"], "R-springfield-2")
        self.assertEqual(built[0]["address_ids"], ["A-3"])
        self.assertEqual(self.commons.coverage()["coverage_ratio"], 1.0)

    def test_invalid_address_rejected(self):
        self.seed()
        with self.assertRaises(CommonsError):
            self.commons.register_address("A-1", "X", "residential",
                                          timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.register_address("C-1", "X", "castle",
                                          timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.deactivate_route("R-missing", timestamp=TS)


class TestGrid(CommonsTestCase):
    def test_readout_and_shortfall_risk(self):
        self.commons.add_generator("Sunfield", "solar", 120,
                                   timestamp=TS)
        self.commons.add_generator("Riverbend", "hydro", 300,
                                   timestamp=TS)
        readout = self.commons.grid_readout()
        self.assertEqual(readout["online_capacity_mw"], 420)
        self.assertFalse(readout["demand_known"])
        self.assertIsNone(readout["demand_mw"])
        self.assertFalse(readout["shortfall_risk"])
        self.commons.record_load(380, timestamp=TS)
        readout = self.commons.grid_readout()
        self.assertEqual(readout["margin_mw"], 40)
        self.assertTrue(readout["shortfall_risk"])  # 380/420 > 0.9
        self.commons.record_load(300, timestamp=TS)
        self.assertFalse(self.commons.grid_readout()["shortfall_risk"])
        self.commons.set_generator_status("Riverbend", "maintenance",
                                          timestamp=TS)
        readout = self.commons.grid_readout()
        self.assertEqual(readout["online_capacity_mw"], 120)
        self.assertEqual(readout["margin_mw"], -180)
        self.assertTrue(readout["shortfall_risk"])

    def test_zero_capacity_positive_demand_is_risk(self):
        self.commons.record_load(10, timestamp=TS)
        readout = self.commons.grid_readout()
        self.assertEqual(readout["online_capacity_mw"], 0)
        self.assertIsNone(readout["utilization"])
        self.assertTrue(readout["shortfall_risk"])

    def test_invalid_generator_rejected(self):
        self.commons.add_generator("Sunfield", "solar", 120,
                                   timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.add_generator("Sunfield", "solar", 10,
                                       timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.add_generator("Zero", "solar", 0, timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.set_generator_status("Sunfield", "online",
                                              timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.record_load(-5, timestamp=TS)


class TestSpectrum(CommonsTestCase):
    def test_overlap_detection(self):
        self.commons.allocate_spectrum(700, 720, "Carrier One",
                                       "mobile", "North", timestamp=TS)
        self.commons.allocate_spectrum(710, 730, "Carrier Two",
                                       "mobile", "North", timestamp=TS)
        self.commons.allocate_spectrum(710, 730, "Carrier Three",
                                       "mobile", "South", timestamp=TS)
        self.commons.allocate_spectrum(720, 740, "Carrier Four",
                                       "mobile", "North", timestamp=TS)
        overlaps = self.commons.spectrum_overlaps()
        pairs = sorted(tuple(o["allocations"]) for o in overlaps)
        # A-1/A-2 overlap 710-720. A-2/A-4 overlap 720-730.
        # A-1/A-4 only touch at 720. A-3 is another region.
        self.assertEqual(pairs, [("A-1", "A-2"), ("A-2", "A-4")])
        first = [o for o in overlaps
                 if o["allocations"] == ["A-1", "A-2"]][0]
        self.assertEqual(first["overlap_start_mhz"], 710)
        self.assertEqual(first["overlap_end_mhz"], 720)
        self.commons.revoke_allocation("A-2", timestamp=TS)
        self.assertEqual(self.commons.spectrum_overlaps(), [])

    def test_same_licensee_overlap_not_flagged(self):
        self.commons.allocate_spectrum(700, 720, "Carrier One",
                                       "mobile", "North", timestamp=TS)
        self.commons.allocate_spectrum(710, 730, "Carrier One",
                                       "fixed", "North", timestamp=TS)
        self.assertEqual(self.commons.spectrum_overlaps(), [])

    def test_invalid_allocation_rejected(self):
        with self.assertRaises(CommonsError):
            self.commons.allocate_spectrum(720, 700, "L", "p", "R",
                                           timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.allocate_spectrum(-1, 700, "L", "p", "R",
                                           timestamp=TS)
        with self.assertRaises(CommonsError):
            self.commons.revoke_allocation("A-99", timestamp=TS)


class TestChainAndCli(CommonsTestCase):
    def test_tamper_detected(self):
        self.commons.register_address("PO-1", "Demo Town",
                                      "residential", timestamp=TS)
        with open(self.path, encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle]
        lines[0]["data"]["locality"] = "Elsewhere"
        with open(self.path, "w", encoding="utf-8") as handle:
            for item in lines:
                handle.write(json.dumps(item, sort_keys=True) + "\n")
        self.assertFalse(self.commons.verify().ok)
        with self.assertRaises(CommonsError):
            self.commons.register_address("PO-2", "Town", "business",
                                          timestamp=TS)

    def test_cli_end_to_end(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli_main([
                "--file", self.path, "post", "register", "--id", "PO-1",
                "--locality", "Demo Town", "--type", "residential",
                "--timestamp", TS]), 0)
            self.assertEqual(cli_main([
                "--file", self.path, "post", "build-routes",
                "--timestamp", TS]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "post", "coverage"]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "verify"]), 0)
        self.assertIn('"coverage_ratio": 1.0', out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli_main([
                "--file", self.path, "spectrum", "allocate",
                "--start-mhz", "720", "--end-mhz", "700",
                "--licensee", "L", "--purpose", "p",
                "--region", "R"]), 2)


if __name__ == "__main__":
    unittest.main()
