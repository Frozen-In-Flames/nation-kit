"""Tests for the-ledger. Tamper cases edit the raw file directly,
the way an attacker with file access would, and require verify()
to catch every one of them."""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from the_ledger import GENESIS_HASH, Ledger, LedgerError, Posting
from the_ledger.cli import main as cli_main

TS = "2026-12-27T00:00:00+00:00"


class LedgerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "ledger.jsonl")
        self.ledger = Ledger(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def seed(self, count=3):
        entries = []
        for i in range(count):
            entries.append(self.ledger.append(
                "entry %d" % i,
                [("cash", 1000 + i), ("revenue", -(1000 + i))],
                timestamp=TS))
        return entries

    def rewrite(self, mutate):
        lines = []
        with open(self.path, encoding="utf-8") as handle:
            for line in handle:
                lines.append(json.loads(line))
        mutate(lines)
        with open(self.path, "w", encoding="utf-8") as handle:
            for item in lines:
                if isinstance(item, str):
                    handle.write(item + "\n")
                else:
                    handle.write(json.dumps(item, sort_keys=True) + "\n")


class TestAppendAndVerify(LedgerTestCase):
    def test_empty_ledger_verifies(self):
        result = self.ledger.verify()
        self.assertTrue(result.ok)
        self.assertEqual(result.entries_checked, 0)
        self.assertEqual(self.ledger.head_hash(), GENESIS_HASH)
        self.assertEqual(self.ledger.balance("cash"), 0)

    def test_append_chains_to_previous(self):
        entries = self.seed(3)
        self.assertEqual(entries[0].prev_hash, GENESIS_HASH)
        self.assertEqual(entries[1].prev_hash, entries[0].hash)
        self.assertEqual(entries[2].prev_hash, entries[1].hash)
        self.assertEqual([e.seq for e in entries], [0, 1, 2])
        result = self.ledger.verify()
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.entries_checked, 3)
        self.assertEqual(self.ledger.head_hash(), entries[2].hash)

    def test_hash_format_is_locked(self):
        # Recompute the expected hash independently of the library so
        # a silent change to the canonical form fails this test.
        entry = self.ledger.append(
            "seed", [("cash", 500), ("revenue", -500)], timestamp=TS)
        payload = {
            "seq": 0, "timestamp": TS, "memo": "seed",
            "postings": [{"account": "cash", "amount_cents": 500},
                         {"account": "revenue", "amount_cents": -500}],
            "prev_hash": GENESIS_HASH,
        }
        expected = hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False).encode("utf-8")).hexdigest()
        self.assertEqual(entry.hash, expected)

    def test_balances_net_to_zero(self):
        self.seed(3)
        self.ledger.append("spend", [("cash", -250), ("expense", 250)],
                           timestamp=TS)
        balances = self.ledger.balances()
        self.assertEqual(balances["cash"], 1000 + 1001 + 1002 - 250)
        self.assertEqual(balances["revenue"], -(1000 + 1001 + 1002))
        self.assertEqual(sum(balances.values()), 0)

    def test_persistence_across_instances(self):
        self.seed(2)
        reopened = Ledger(self.path)
        self.assertEqual(len(reopened), 2)
        self.assertTrue(reopened.verify().ok)
        third = reopened.append("more", [("cash", 1), ("revenue", -1)],
                                timestamp=TS)
        self.assertEqual(third.seq, 2)
        self.assertTrue(Ledger(self.path).verify().ok)

    def test_posting_input_forms(self):
        self.ledger.append("tuples", [("a", 5), ("b", -5)], timestamp=TS)
        self.ledger.append("dicts",
                           [{"account": "a", "amount_cents": 5},
                            {"account": "b", "amount_cents": -5}],
                           timestamp=TS)
        self.ledger.append("objects", [Posting("a", 5), Posting("b", -5)],
                           timestamp=TS)
        self.assertEqual(self.ledger.balance("a"), 15)


class TestValidation(LedgerTestCase):
    def test_unbalanced_rejected(self):
        with self.assertRaises(LedgerError):
            self.ledger.append("bad", [("a", 100), ("b", -99)],
                               timestamp=TS)
        self.assertEqual(len(self.ledger), 0)

    def test_single_posting_rejected(self):
        with self.assertRaises(LedgerError):
            self.ledger.append("bad", [("a", 0)], timestamp=TS)

    def test_zero_amount_rejected(self):
        with self.assertRaises(LedgerError):
            self.ledger.append("bad", [("a", 100), ("b", -100), ("c", 0)],
                               timestamp=TS)

    def test_float_and_bool_amounts_rejected(self):
        for amount in (10.5, True, "100"):
            with self.assertRaises(LedgerError):
                self.ledger.append("bad", [("a", amount), ("b", -100)],
                                   timestamp=TS)

    def test_empty_memo_and_account_rejected(self):
        with self.assertRaises(LedgerError):
            self.ledger.append("  ", [("a", 1), ("b", -1)], timestamp=TS)
        with self.assertRaises(LedgerError):
            self.ledger.append("ok", [("", 1), ("b", -1)], timestamp=TS)

    def test_bad_timestamp_rejected(self):
        with self.assertRaises(LedgerError):
            self.ledger.append("ok", [("a", 1), ("b", -1)],
                               timestamp="not a date")


class TestTamperDetection(LedgerTestCase):
    def assert_broken_at(self, seq):
        result = Ledger(self.path).verify()
        self.assertFalse(result.ok)
        self.assertEqual(result.first_bad_seq, seq)
        return result

    def test_edited_amount_detected(self):
        self.seed(3)
        def mutate(lines):
            lines[1]["postings"][0]["amount_cents"] += 1
            lines[1]["postings"][1]["amount_cents"] -= 1
        self.rewrite(mutate)
        self.assert_broken_at(1)

    def test_edited_memo_detected(self):
        self.seed(3)
        self.rewrite(lambda lines: lines[0].update(memo="forged"))
        self.assert_broken_at(0)

    def test_edited_timestamp_detected(self):
        self.seed(3)
        self.rewrite(lambda lines: lines[2].update(
            timestamp="2020-01-01T00:00:00+00:00"))
        self.assert_broken_at(2)

    def test_edited_hash_detected(self):
        self.seed(3)
        self.rewrite(lambda lines: lines[1].update(hash="f" * 64))
        self.assert_broken_at(1)

    def test_edited_prev_hash_detected(self):
        self.seed(3)
        self.rewrite(lambda lines: lines[2].update(prev_hash=GENESIS_HASH))
        self.assert_broken_at(2)

    def test_deleted_entry_detected(self):
        self.seed(3)
        self.rewrite(lambda lines: lines.pop(1))
        self.assert_broken_at(1)

    def test_reordered_entries_detected(self):
        self.seed(3)
        def mutate(lines):
            lines[1], lines[2] = lines[2], lines[1]
        self.rewrite(mutate)
        self.assert_broken_at(1)

    def test_inserted_entry_detected(self):
        self.seed(3)
        def mutate(lines):
            lines.insert(1, dict(lines[0]))
        self.rewrite(mutate)
        self.assert_broken_at(1)

    def test_garbage_line_detected(self):
        self.seed(2)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write("not json\n")
        self.assert_broken_at(2)

    def test_extra_field_detected(self):
        self.seed(2)
        self.rewrite(lambda lines: lines[0].update(note="extra"))
        self.assert_broken_at(0)

    def test_append_refuses_broken_chain(self):
        self.seed(2)
        self.rewrite(lambda lines: lines[0].update(memo="forged"))
        with self.assertRaises(LedgerError):
            Ledger(self.path).append("more", [("a", 1), ("b", -1)],
                                     timestamp=TS)

    def test_balances_refuse_broken_chain(self):
        self.seed(2)
        self.rewrite(lambda lines: lines[1].update(memo="forged"))
        with self.assertRaises(LedgerError):
            Ledger(self.path).balances()


class TestCli(LedgerTestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = cli_main(["--file", self.path] + list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_add_verify_balance_list_head(self):
        code, out, _ = self.run_cli(
            "add", "--memo", "seed revenue",
            "--posting", "cash:100000", "--posting", "revenue:-100000",
            "--timestamp", TS)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["seq"], 0)

        code, out, _ = self.run_cli(
            "add", "--memo", "benefit payment",
            "--posting", "cash:-500", "--posting", "expense:500",
            "--timestamp", TS)
        self.assertEqual(code, 0)

        code, out, _ = self.run_cli("verify")
        self.assertEqual(code, 0)
        self.assertIn("OK entries=2", out)

        code, out, _ = self.run_cli("balance", "cash")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "cash: 99500")

        code, out, _ = self.run_cli("balance", "--json")
        self.assertEqual(json.loads(out),
                         {"cash": 99500, "expense": 500,
                          "revenue": -100000})

        code, out, _ = self.run_cli("list", "--json")
        self.assertEqual(len(json.loads(out)), 2)

        code, out, _ = self.run_cli("head")
        self.assertEqual(out.strip(), Ledger(self.path).head_hash())

    def test_cli_verify_fails_on_tamper(self):
        self.seed(2)
        self.rewrite(lambda lines: lines[0].update(memo="forged"))
        code, out, _ = self.run_cli("verify")
        self.assertEqual(code, 1)
        self.assertIn("FAIL seq=0", out)

    def test_cli_unbalanced_add_is_input_error(self):
        code, _, err = self.run_cli(
            "add", "--memo", "bad",
            "--posting", "a:100", "--posting", "b:-99")
        self.assertEqual(code, 2)
        self.assertIn("sum to zero", err)
        self.assertEqual(len(Ledger(self.path)), 0)


if __name__ == "__main__":
    unittest.main()
