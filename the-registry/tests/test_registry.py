"""Tests for the-registry. Tamper cases edit the raw file."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from the_registry import GENESIS_HASH, Registry, RegistryError
from the_registry.cli import main as cli_main

TS = "2026-12-27T00:00:00+00:00"
TS2 = "2026-12-28T00:00:00+00:00"


class RegistryTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "registry.jsonl")
        self.registry = Registry(self.path)

    def tearDown(self):
        self.tmp.cleanup()


class TestPatentOffice(RegistryTestCase):
    def test_first_claim_is_earliest_normalized_title(self):
        self.registry.record_invention(
            "Water Valve", "B. Second", "later copy", timestamp=TS2)
        first = self.registry.record_invention(
            "  water   valve. ", "A. First", "original", timestamp=TS)
        claim = self.registry.first_claim("WATER VALVE")
        self.assertEqual(claim["inventor"], "A. First")
        self.assertEqual(claim["seq"], first["seq"])

    def test_first_claim_tie_breaks_by_sequence(self):
        self.registry.record_invention("Widget", "First", "d", timestamp=TS)
        self.registry.record_invention("Widget", "Second", "d", timestamp=TS)
        self.assertEqual(self.registry.first_claim("widget")["inventor"],
                         "First")

    def test_first_claim_missing_title_is_none(self):
        self.assertIsNone(self.registry.first_claim("nothing"))
        self.assertEqual(self.registry.head_hash(), GENESIS_HASH)

    def test_empty_fields_rejected(self):
        with self.assertRaises(RegistryError):
            self.registry.record_invention("", "A", "d", timestamp=TS)
        with self.assertRaises(RegistryError):
            self.registry.record_invention("T", "A", " ", timestamp=TS)


class TestDiscloser(RegistryTestCase):
    def test_latest_disclosure_by_period(self):
        self.registry.record_disclosure(
            "acme", "Acme Inc.", "2025", {"revenue": 10}, timestamp=TS)
        self.registry.record_disclosure(
            "ACME", "Acme Inc.", "2026-Q2", {"revenue": 12.5},
            timestamp=TS2)
        self.registry.record_disclosure(
            "ACME", "Acme Inc.", "2026-Q1", {"revenue": 11}, timestamp=TS2)
        latest = self.registry.latest_disclosure("acme")
        self.assertEqual(latest["period"], "2026-Q2")
        self.assertEqual(latest["metrics"]["revenue"], 12.5)
        self.assertEqual(len(self.registry.disclosures("ACME")), 3)

    def test_duplicate_period_rejected(self):
        self.registry.record_disclosure(
            "ACME", "Acme", "2026", {"revenue": 1}, timestamp=TS)
        with self.assertRaises(RegistryError):
            self.registry.record_disclosure(
                "ACME", "Acme", "2026", {"revenue": 2}, timestamp=TS2)

    def test_invalid_disclosure_rejected(self):
        for args in [("1BAD", "A", "2026", {"x": 1}),
                     ("ACME", "A", "26", {"x": 1}),
                     ("ACME", "A", "2026-Q5", {"x": 1}),
                     ("ACME", "A", "2026", {}),
                     ("ACME", "A", "2026", {"x": "lots"}),
                     ("ACME", "A", "2026", {"x": True})]:
            with self.assertRaises(RegistryError, msg=str(args)):
                self.registry.record_disclosure(*args, timestamp=TS)
        self.assertEqual(self.registry.disclosures(), [])


class TestCensus(RegistryTestCase):
    def seed(self):
        self.registry.record_household(
            "H-1", "Northfield", {"0-17": 2, "35-54": 2}, timestamp=TS)
        self.registry.record_household(
            "H-2", "Northfield", {"18-34": 1}, timestamp=TS)
        self.registry.record_household(
            "H-3", "Southfield", {"75+": 1, "55-74": 1}, timestamp=TS)

    def test_headcount_and_summary(self):
        self.seed()
        self.assertEqual(self.registry.headcount(), 7)
        self.assertEqual(self.registry.headcount("Northfield"), 5)
        self.assertEqual(self.registry.headcount("Nowhere"), 0)
        summary = self.registry.census_summary()
        self.assertEqual(summary["households"], 3)
        self.assertEqual(summary["by_age_band"]["0-17"], 2)
        self.assertEqual(summary["by_age_band"]["18-34"], 1)
        self.assertEqual(
            summary["by_locality"]["Southfield"],
            {"households": 1, "headcount": 2})

    def test_duplicate_household_rejected(self):
        self.seed()
        with self.assertRaises(RegistryError):
            self.registry.record_household(
                "H-1", "Elsewhere", {"18-34": 1}, timestamp=TS2)

    def test_invalid_household_rejected(self):
        for members in [{"20s": 1}, {"0-17": -1}, {"0-17": 0},
                        {"0-17": 1.5}, {"0-17": True}, {}]:
            with self.assertRaises(RegistryError, msg=str(members)):
                self.registry.record_household(
                    "H-x", "Town", members, timestamp=TS)


class TestChainAndCli(RegistryTestCase):
    def test_tamper_detected_and_append_refused(self):
        self.registry.record_invention("Widget", "A", "d", timestamp=TS)
        self.registry.record_household(
            "H-1", "Town", {"18-34": 2}, timestamp=TS)
        self.assertTrue(self.registry.verify().ok)
        with open(self.path, encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle]
        lines[0]["data"]["inventor"] = "Someone Else"
        with open(self.path, "w", encoding="utf-8") as handle:
            for item in lines:
                handle.write(json.dumps(item, sort_keys=True) + "\n")
        result = self.registry.verify()
        self.assertFalse(result.ok)
        self.assertEqual(result.first_bad_seq, 0)
        with self.assertRaises(RegistryError):
            self.registry.record_invention("New", "B", "d", timestamp=TS2)

    def test_cli_end_to_end(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli_main([
                "--file", self.path, "invention", "record",
                "--title", "Demo filing", "--inventor", "Demo Inventor",
                "--description", "Umbrella prototype filing",
                "--timestamp", TS]), 0)
            self.assertEqual(cli_main([
                "--file", self.path, "census", "household",
                "--id", "H-1", "--locality", "Demo Town",
                "--member", "0-17=1", "--member", "35-54=2",
                "--timestamp", TS]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "census", "headcount"]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "verify"]), 0)
        self.assertIn('"headcount": 3', out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli_main([
                "--file", self.path, "invention", "first-claim",
                "--title", "missing"]), 1)
            self.assertEqual(cli_main([
                "--file", self.path, "disclosure", "record",
                "--ticker", "ACME", "--name", "Acme", "--period", "bad",
                "--metric", "revenue=1"]), 2)


if __name__ == "__main__":
    unittest.main()
