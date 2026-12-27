"""Tests for the-safety-net. Tamper cases edit the raw file."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from the_safety_net import SafetyNet, SafetyNetError, due_dates
from the_safety_net.cli import main as cli_main

TS = "2026-12-27T00:00:00+00:00"


class SafetyNetTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "safety-net.jsonl")
        self.net = SafetyNet(self.path)

    def tearDown(self):
        self.tmp.cleanup()


class TestBenefits(SafetyNetTestCase):
    def seed(self):
        self.net.enroll("BEN-1", "other", 50000, "monthly",
                        "2027-01-01", timestamp=TS)
        self.net.enroll("BEN-2", "retirement", 120000, "monthly",
                        "2027-01-15", timestamp=TS)

    def test_payment_run_pays_due_once(self):
        self.seed()
        created = self.net.run_payments("2027-02-01", timestamp=TS)
        # BEN-1 due Jan 1 and Feb 1; BEN-2 due Jan 15 only.
        self.assertEqual(len(created), 3)
        self.assertEqual(
            sorted((p["beneficiary_id"], p["due_date"]) for p in created),
            [("BEN-1", "2027-01-01"), ("BEN-1", "2027-02-01"),
             ("BEN-2", "2027-01-15")])
        # Re-running the same date pays nothing again.
        self.assertEqual(self.net.run_payments("2027-02-01",
                                               timestamp=TS), [])
        summary = self.net.benefits_summary()
        self.assertEqual(summary["payments_made"], 3)
        self.assertEqual(summary["total_paid_cents"], 50000 * 2 + 120000)

    def test_on_time_rate_counts_unpaid_and_late(self):
        self.seed()
        self.net.run_payments("2027-01-01", paid_on="2027-01-01",
                              timestamp=TS)
        rate = self.net.on_time_rate("2027-02-01")
        self.assertEqual(rate["due"], 3)
        self.assertEqual(rate["paid"], 1)
        self.assertEqual(rate["on_time"], 1)
        self.assertEqual(rate["unpaid"], 2)
        self.assertAlmostEqual(rate["on_time_rate"], 1 / 3)
        # Pay the rest late on Feb 5: BEN-2 was due Jan 15 (21 days
        # late), BEN-1 was due Feb 1 (4 days late).
        self.net.run_payments("2027-02-01", paid_on="2027-02-05",
                              timestamp=TS)
        self.assertAlmostEqual(
            self.net.on_time_rate("2027-02-01")["on_time_rate"], 1 / 3)
        self.assertAlmostEqual(
            self.net.on_time_rate("2027-02-01",
                                  window_days=20)["on_time_rate"], 2 / 3)
        self.assertEqual(
            self.net.on_time_rate("2027-02-01",
                                  window_days=21)["on_time_rate"], 1.0)

    def test_on_time_rate_nothing_due_is_null(self):
        self.seed()
        rate = self.net.on_time_rate("2026-12-01")
        self.assertEqual(rate["due"], 0)
        self.assertIsNone(rate["on_time_rate"])

    def test_due_dates_month_end_and_weekly(self):
        self.assertEqual(
            [d.isoformat() for d in due_dates(
                date(2027, 1, 31), "monthly", date(2027, 4, 30))],
            ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30"])
        self.assertEqual(
            [d.isoformat() for d in due_dates(
                date(2027, 1, 1), "weekly", date(2027, 1, 15))],
            ["2027-01-01", "2027-01-08", "2027-01-15"])

    def test_invalid_enrollment_rejected(self):
        self.seed()
        with self.assertRaises(SafetyNetError):
            self.net.enroll("BEN-1", "other", 100, "monthly",
                            "2027-01-01", timestamp=TS)
        for kwargs in [dict(program="lottery"), dict(amount_cents=0),
                       dict(amount_cents=10.5), dict(schedule="daily"),
                       dict(first_due="Jan 1")]:
            args = dict(beneficiary_id="BEN-9", program="other",
                        amount_cents=100, schedule="monthly",
                        first_due="2027-01-01")
            args.update(kwargs)
            with self.assertRaises(SafetyNetError, msg=str(kwargs)):
                self.net.enroll(timestamp=TS, **args)


class TestDisaster(SafetyNetTestCase):
    def seed(self):
        self.net.add_stock("north", "water", 10000, timestamp=TS)
        self.net.add_stock("north", "food", 10000, timestamp=TS)
        self.net.add_stock("south", "water", 500, timestamp=TS)

    def test_dispatch_allocates_and_reports_unmet(self):
        self.seed()
        incident = self.net.report_incident(
            "flood", "Riverside", 2, timestamp=TS)
        self.assertEqual(incident["incident_id"], "INC-0001")
        self.assertEqual(incident["need"]["water"], 1000)
        result = self.net.dispatch("INC-0001", timestamp=TS)
        allocations = {(a["depot"], a["resource"]): a["quantity"]
                       for a in result["allocations"]}
        # Sorted depots: north covers water before south is touched.
        self.assertEqual(allocations[("north", "water")], 1000)
        self.assertEqual(allocations[("north", "food")], 1000)
        self.assertNotIn(("south", "water"), allocations)
        self.assertEqual(result["unmet_after"],
                         {"water": 0, "food": 0, "medical": 100,
                          "shelter": 100})
        levels = self.net.stock_levels()
        self.assertEqual(levels["north"]["water"], 9000)
        self.assertEqual(levels["south"]["water"], 500)
        # Second dispatch: nothing left to allocate toward the need.
        again = self.net.dispatch("INC-0001", timestamp=TS)
        self.assertEqual(again["allocations"], [])
        self.assertEqual(self.net.unmet_need("INC-0001")["medical"], 100)

    def test_dispatch_partial_stock(self):
        self.net.add_stock("only", "water", 300, timestamp=TS)
        self.net.report_incident("fire", "Town", 1, timestamp=TS)
        result = self.net.dispatch("INC-0001", timestamp=TS)
        self.assertEqual(result["unmet_after"]["water"], 0)
        self.assertEqual(self.net.stock_levels()["only"]["water"], 200)
        self.net.report_incident("fire", "Town", 2, timestamp=TS)
        result = self.net.dispatch("INC-0002", timestamp=TS)
        self.assertEqual(result["unmet_after"]["water"], 800)

    def test_invalid_disaster_input_rejected(self):
        with self.assertRaises(SafetyNetError):
            self.net.add_stock("north", "gold", 10, timestamp=TS)
        with self.assertRaises(SafetyNetError):
            self.net.add_stock("north", "water", 0, timestamp=TS)
        with self.assertRaises(SafetyNetError):
            self.net.report_incident("flood", "Town", 6, timestamp=TS)
        with self.assertRaises(SafetyNetError):
            self.net.dispatch("INC-9999", timestamp=TS)
        self.net.report_incident("flood", "Town", 1, timestamp=TS)
        self.net.resolve_incident("INC-0001", timestamp=TS)
        with self.assertRaises(SafetyNetError):
            self.net.dispatch("INC-0001", timestamp=TS)


class TestDiplomacy(SafetyNetTestCase):
    def seed(self):
        self.net.log_diplomacy(
            "Atlantis", "treaty", "2026-01-15",
            "Mutual recognition and trade",
            review_date="2027-01-15", timestamp=TS)
        self.net.log_diplomacy(
            "Borealis", "communication", "2026-06-01", "Border note",
            review_date="2026-12-01", timestamp=TS)
        self.net.log_diplomacy(
            "Caldera", "agreement", "2026-06-01", "Far future review",
            review_date="2028-01-01", timestamp=TS)
        self.net.log_diplomacy(
            "Deltana", "treaty", "2026-06-01", "Closed matter",
            review_date="2027-01-10", status="closed", timestamp=TS)

    def test_obligations_window_and_overdue(self):
        self.seed()
        obligations = self.net.obligations("2027-01-01", within_days=90)
        self.assertEqual([o["counterparty"] for o in obligations],
                         ["Borealis", "Atlantis"])
        self.assertTrue(obligations[0]["overdue"])
        self.assertEqual(obligations[0]["days_until_review"], -31)
        self.assertFalse(obligations[1]["overdue"])
        self.assertEqual(obligations[1]["days_until_review"], 14)
        summary = self.net.diplomacy_summary()
        self.assertEqual(summary["entries"], 4)
        self.assertEqual(summary["by_status"],
                         {"active": 3, "closed": 1})

    def test_invalid_diplomacy_rejected(self):
        with self.assertRaises(SafetyNetError):
            self.net.log_diplomacy(
                "Atlantis", "ultimatum", "2026-01-15", "s",
                timestamp=TS)
        with self.assertRaises(SafetyNetError):
            self.net.log_diplomacy(
                "Atlantis", "treaty", "2026-01-15", "s",
                review_date="2025-01-15", timestamp=TS)


class TestChainAndCli(SafetyNetTestCase):
    def test_tamper_detected(self):
        self.net.enroll("BEN-1", "other", 50000, "monthly",
                        "2027-01-01", timestamp=TS)
        with open(self.path, encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle]
        lines[0]["data"]["amount_cents"] = 999999
        with open(self.path, "w", encoding="utf-8") as handle:
            for item in lines:
                handle.write(json.dumps(item, sort_keys=True) + "\n")
        self.assertFalse(self.net.verify().ok)
        with self.assertRaises(SafetyNetError):
            self.net.run_payments("2027-02-01", timestamp=TS)

    def test_cli_end_to_end(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli_main([
                "--file", self.path, "benefits", "enroll",
                "--id", "BEN-1", "--program", "other",
                "--amount-cents", "50000", "--schedule", "monthly",
                "--first-due", "2027-01-01", "--timestamp", TS]), 0)
            self.assertEqual(cli_main([
                "--file", self.path, "benefits", "run",
                "--as-of", "2027-01-01", "--timestamp", TS]), 0)
            self.assertEqual(cli_main([
                "--file", self.path, "benefits", "on-time",
                "--as-of", "2027-01-01"]), 0)
            self.assertEqual(cli_main(
                ["--file", self.path, "verify"]), 0)
        self.assertIn('"on_time_rate": 1.0', out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli_main([
                "--file", self.path, "disaster", "dispatch",
                "--incident", "INC-9999"]), 2)


if __name__ == "__main__":
    unittest.main()
