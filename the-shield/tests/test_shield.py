"""Tests for the-shield. Tamper cases edit the raw file."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from the_shield import Shield, ShieldError
from the_shield.cli import main as cli_main

TS = "2026-12-27T00:00:00+00:00"


class ShieldTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "shield.jsonl")
        self.shield = Shield(self.path)

    def tearDown(self):
        self.tmp.cleanup()


class TestFoodDrugSafety(ShieldTestCase):
    def seed(self):
        self.shield.register_product(
            "P-1", "Demo ration", "food", "Demo Maker", timestamp=TS)
        self.shield.register_product(
            "P-2", "PainAway", "drug", "Acme Pharma", timestamp=TS)

    def test_needs_review_until_recalled(self):
        self.seed()
        self.shield.report_event(
            "P-1", "minor", "stale taste", "Clinic A", timestamp=TS)
        self.assertEqual(self.shield.needs_review(), [])
        self.shield.report_event(
            "P-2", "serious", "rash reports", "Clinic A", timestamp=TS)
        self.shield.report_event(
            "P-2", "fatal", "one death", "Clinic B", timestamp=TS)
        self.assertEqual(self.shield.needs_review(), [
            {"product_id": "P-2", "serious_events": 1, "fatal_events": 1}])
        recall = self.shield.issue_recall(
            "P-2", "contamination in lot 42", "lot 42", timestamp=TS)
        self.assertEqual(recall["recall_id"], "R-1")
        self.assertEqual(self.shield.needs_review(), [])
        self.assertEqual(
            [r["status"] for r in self.shield.recalls()], ["active"])
        self.shield.resolve_recall("R-1", timestamp=TS)
        self.assertEqual(self.shield.recalls(active_only=True), [])
        # Resolved recall no longer covers the events.
        self.assertEqual(len(self.shield.needs_review()), 1)

    def test_invalid_product_and_event_rejected(self):
        self.seed()
        with self.assertRaises(ShieldError):
            self.shield.register_product(
                "P-1", "Dup", "food", "Maker", timestamp=TS)
        with self.assertRaises(ShieldError):
            self.shield.register_product(
                "P-3", "X", "weapon", "Maker", timestamp=TS)
        with self.assertRaises(ShieldError):
            self.shield.report_event(
                "P-unknown", "serious", "d", "r", timestamp=TS)
        with self.assertRaises(ShieldError):
            self.shield.report_event(
                "P-1", "catastrophic", "d", "r", timestamp=TS)
        with self.assertRaises(ShieldError):
            self.shield.resolve_recall("R-99", timestamp=TS)


class TestAirSafety(ShieldTestCase):
    def test_conflict_same_band_overlapping(self):
        self.shield.file_flight(
            "FL-101", "AAA", "BBB", "high",
            "2026-10-16T08:00:00+00:00", "2026-10-16T10:00:00+00:00",
            timestamp=TS)
        self.shield.file_flight(
            "FL-102", "CCC", "DDD", "high",
            "2026-10-16T09:00:00+00:00", "2026-10-16T11:00:00+00:00",
            timestamp=TS)
        conflicts = self.shield.conflicts()
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["flights"], ["FL-101", "FL-102"])
        self.assertEqual(conflicts[0]["overlap_start"],
                         "2026-10-16T09:00:00+00:00")
        self.assertEqual(conflicts[0]["overlap_end"],
                         "2026-10-16T10:00:00+00:00")
        self.shield.cancel_flight("FL-102", timestamp=TS)
        self.assertEqual(self.shield.conflicts(), [])

    def test_no_conflict_touching_or_other_band(self):
        self.shield.file_flight(
            "FL-1", "AAA", "BBB", "high",
            "2026-10-16T08:00:00+00:00", "2026-10-16T10:00:00+00:00",
            timestamp=TS)
        self.shield.file_flight(
            "FL-2", "CCC", "DDD", "high",
            "2026-10-16T10:00:00+00:00", "2026-10-16T12:00:00+00:00",
            timestamp=TS)
        self.shield.file_flight(
            "FL-3", "EEE", "FFF", "low",
            "2026-10-16T08:30:00+00:00", "2026-10-16T09:30:00+00:00",
            timestamp=TS)
        self.assertEqual(self.shield.conflicts(), [])

    def test_invalid_flight_rejected(self):
        with self.assertRaises(ShieldError):
            self.shield.file_flight(
                "FL-1", "AAA", "BBB", "orbital",
                "2026-10-16T08:00:00+00:00", "2026-10-16T10:00:00+00:00",
                timestamp=TS)
        with self.assertRaises(ShieldError):
            self.shield.file_flight(
                "FL-1", "AAA", "BBB", "high",
                "2026-10-16T10:00:00+00:00", "2026-10-16T08:00:00+00:00",
                timestamp=TS)


class TestEnvironment(ShieldTestCase):
    def test_exceedances_with_margin(self):
        self.shield.record_reading(
            "RIVER-1", "lead", 22, "ppb", 15, timestamp=TS)
        self.shield.record_reading(
            "AIR-1", "pm25", 20, "ug/m3", 35, timestamp=TS)
        self.shield.record_reading(
            "RIVER-1", "lead", 15, "ppb", 15, timestamp=TS)
        exceedances = self.shield.exceedances()
        self.assertEqual(len(exceedances), 1)
        self.assertEqual(exceedances[0]["station"], "RIVER-1")
        self.assertEqual(exceedances[0]["margin"], 7)
        self.assertEqual(self.shield.stations(), ["AIR-1", "RIVER-1"])
        self.assertEqual(len(self.shield.readings("RIVER-1")), 2)

    def test_non_numeric_reading_rejected(self):
        with self.assertRaises(ShieldError):
            self.shield.record_reading(
                "S", "lead", "high", "ppb", 15, timestamp=TS)


class TestChainAndCli(ShieldTestCase):
    def test_tamper_detected(self):
        self.shield.register_product(
            "P-1", "Demo ration", "food", "Demo Maker", timestamp=TS)
        self.assertTrue(self.shield.verify().ok)
        with open(self.path, encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle]
        lines[0]["data"]["maker"] = "Someone Else"
        with open(self.path, "w", encoding="utf-8") as handle:
            for item in lines:
                handle.write(json.dumps(item, sort_keys=True) + "\n")
        result = self.shield.verify()
        self.assertFalse(result.ok)
        self.assertEqual(result.first_bad_seq, 0)
        with self.assertRaises(ShieldError):
            self.shield.register_product(
                "P-2", "X", "food", "Maker", timestamp=TS)

    def test_cli_end_to_end(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli_main([
                "--file", self.path, "food", "register", "--id", "DEMO-1",
                "--name", "Demo ration", "--category", "food",
                "--maker", "Demo Maker", "--timestamp", TS]), 0)
            self.assertEqual(cli_main([
                "--file", self.path, "env", "record", "--station",
                "RIVER-1", "--metric", "lead", "--value", "22",
                "--unit", "ppb", "--limit", "15",
                "--timestamp", TS]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "env", "exceedances"]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "verify"]), 0)
        self.assertIn('"margin": 7.0', out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli_main([
                "--file", self.path, "food", "event", "--product",
                "missing", "--severity", "serious",
                "--description", "d", "--reporter", "r"]), 2)


if __name__ == "__main__":
    unittest.main()
