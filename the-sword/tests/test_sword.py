"""Tests for the-sword. Tamper cases edit the raw file."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from the_sword import Sword, SwordError
from the_sword.cli import main as cli_main

TS = "2026-12-27T00:00:00+00:00"

MAFP_DOC = {
    "tool": "Mergers and Acquisitions For Peace",
    "version": "1.0",
    "sector": "aerospace",
    "pairs_scored": 2,
    "score_note": "screening",
    "pairs": [
        {"acquirer": "ACQ", "target": "TGT", "screening_score": 95,
         "gap_concepts_top": ["sensor fusion", "autonomy stack"]},
        {"acquirer": "LOW", "target": "SCO", "screening_score": 40,
         "gap_concepts_top": ["ignored concept"]},
    ],
}


class SwordTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "sword.jsonl")
        self.sword = Sword(self.path)

    def tearDown(self):
        self.tmp.cleanup()


class TestDefense(SwordTestCase):
    def test_inventory_and_readiness(self):
        self.sword.register_capability(
            "Squadron A", "air", 3, 24, "1st Wing", timestamp=TS)
        self.sword.register_capability(
            "Prototype drone", "air", 2, 1, "Test unit", timestamp=TS)
        self.sword.register_capability(
            "Patrol boats", "sea", 4, 6, "Harbor unit", timestamp=TS)
        self.assertEqual(len(self.sword.inventory(domain="air")), 2)
        summary = self.sword.readiness_summary()
        self.assertEqual(summary["air"]["registered"],
                         {"fielded": 1, "prototype": 1})
        self.assertEqual(summary["air"]["registered_quantity"], 25)
        self.assertEqual(summary["sea"]["candidate_count"], 0)

    def test_import_pairs_candidates_labeled_not_fielded(self):
        imported = self.sword.import_pairs(
            MAFP_DOC, domain="air", min_score=90, timestamp=TS)
        self.assertEqual([c["name"] for c in imported],
                         ["sensor fusion", "autonomy stack"])
        for candidate in imported:
            self.assertEqual(candidate["status"], "candidate")
            self.assertEqual(candidate["readiness"], 2)
            self.assertEqual(candidate["quantity"], 0)
            self.assertIn("mafp:ACQ->TGT", candidate["source"])
            self.assertIn("not fielded inventory", candidate["source"])
        summary = self.sword.readiness_summary()
        self.assertEqual(summary["air"]["candidate_count"], 2)
        self.assertEqual(summary["air"]["registered"], {})
        self.assertEqual(summary["air"]["registered_quantity"], 0)

    def test_import_pairs_drift_fails_and_stores_nothing(self):
        bad = dict(MAFP_DOC)
        bad["pairs"] = [{"acquirer": "A", "target": "T"}]
        with self.assertRaises(SwordError):
            self.sword.import_pairs(bad, domain="air", timestamp=TS)
        with self.assertRaises(SwordError):
            self.sword.import_pairs({"tool": "Other"}, domain="air",
                                    timestamp=TS)
        self.assertEqual(self.sword.inventory(), [])
        self.assertTrue(self.sword.verify().ok)
        self.assertEqual(self.sword.verify().entries_checked, 0)

    def test_invalid_capability_rejected(self):
        for kwargs in [dict(readiness=0), dict(readiness=5),
                       dict(readiness="3"), dict(quantity=-1),
                       dict(domain="orbital")]:
            args = dict(name="X", domain="air", readiness=3, quantity=1,
                        home_unit="Unit")
            args.update(kwargs)
            with self.assertRaises(SwordError, msg=str(kwargs)):
                self.sword.register_capability(timestamp=TS, **args)


class TestBorder(SwordTestCase):
    def test_summary_counts_only_no_ids(self):
        self.sword.log_crossing("P-001", "in", "Port A",
                                flags=["goods"], timestamp=TS)
        self.sword.log_crossing("P-002", "in", "Port A", timestamp=TS)
        self.sword.log_crossing("P-001", "out", "Port B",
                                flags=["goods", "vehicle"], timestamp=TS)
        summary = self.sword.border_summary()
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["in"], 2)
        self.assertEqual(summary["out"], 1)
        self.assertEqual(summary["by_port"]["Port A"]["total"], 2)
        self.assertEqual(summary["by_flag"], {"goods": 2, "vehicle": 1})
        self.assertNotIn("P-001", json.dumps(summary))
        self.assertEqual(len(self.sword.flagged("GOODS")), 2)
        self.assertEqual(
            self.sword.border_summary(port="Port B")["total"], 1)

    def test_invalid_crossing_rejected(self):
        with self.assertRaises(SwordError):
            self.sword.log_crossing("P-1", "sideways", "Port A",
                                    timestamp=TS)
        with self.assertRaises(SwordError):
            self.sword.log_crossing("P-1", "in", "Port A",
                                    flags="goods", timestamp=TS)


class TestJustice(SwordTestCase):
    def test_case_lifecycle_and_backlog(self):
        self.sword.open_case("2026-001", "Statute 1", "Office A",
                             timestamp=TS)
        self.sword.open_case("2026-002", "Statute 2", "Office B",
                             timestamp=TS)
        self.sword.transition_case("2026-001", "charged",
                                   note="indictment", timestamp=TS)
        cases = {c["case_id"]: c for c in self.sword.cases()}
        self.assertEqual(cases["2026-001"]["status"], "charged")
        self.assertEqual(
            [h["status"] for h in cases["2026-001"]["history"]],
            ["open", "charged"])
        self.assertEqual(len(self.sword.backlog()), 2)
        self.sword.transition_case("2026-001", "closed", timestamp=TS)
        self.assertEqual([c["case_id"] for c in self.sword.backlog()],
                         ["2026-002"])

    def test_illegal_transitions_rejected(self):
        self.sword.open_case("2026-001", "Statute 1", "Office A",
                             timestamp=TS)
        with self.assertRaises(SwordError):
            self.sword.transition_case("2026-001", "open", timestamp=TS)
        self.sword.transition_case("2026-001", "closed", timestamp=TS)
        with self.assertRaises(SwordError):
            self.sword.transition_case("2026-001", "charged",
                                       timestamp=TS)
        with self.assertRaises(SwordError):
            self.sword.open_case("2026-001", "S", "O", timestamp=TS)
        with self.assertRaises(SwordError):
            self.sword.transition_case("missing", "closed", timestamp=TS)


class TestChainAndCli(SwordTestCase):
    def test_tamper_detected(self):
        self.sword.open_case("2026-001", "Statute 1", "Office A",
                             timestamp=TS)
        with open(self.path, encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle]
        lines[0]["data"]["office"] = "Elsewhere"
        with open(self.path, "w", encoding="utf-8") as handle:
            for item in lines:
                handle.write(json.dumps(item, sort_keys=True) + "\n")
        self.assertFalse(self.sword.verify().ok)
        with self.assertRaises(SwordError):
            self.sword.open_case("2026-002", "S", "O", timestamp=TS)

    def test_cli_import_pairs_and_verify(self):
        pairs_path = os.path.join(self.tmp.name, "mafp-pairs.json")
        with open(pairs_path, "w", encoding="utf-8") as handle:
            json.dump(MAFP_DOC, handle)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli_main([
                "--file", self.path, "defense", "import-pairs",
                "--json", pairs_path, "--domain", "air",
                "--min-score", "90", "--timestamp", TS]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "defense", "readiness"]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "verify"]), 0)
        self.assertIn('"candidate_count": 2', out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli_main([
                "--file", self.path, "justice", "transition",
                "--case-id", "missing", "--status", "closed"]), 2)


if __name__ == "__main__":
    unittest.main()
