"""Command line interface for the-ledger.

Usage:
  the-ledger [--file PATH] add --memo TEXT --posting ACCOUNT:CENTS ...
  the-ledger [--file PATH] list [--json]
  the-ledger [--file PATH] verify [--json]
  the-ledger [--file PATH] balance [ACCOUNT] [--json]
  the-ledger [--file PATH] head

Exit codes: 0 success, 1 verification failure, 2 invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys

from .ledger import Ledger, LedgerError


def _parse_posting(text: str):
    account, sep, amount = text.rpartition(":")
    if not sep or not account:
        raise LedgerError(
            "posting must be ACCOUNT:CENTS, got %r" % text)
    try:
        cents = int(amount)
    except ValueError:
        raise LedgerError(
            "posting amount must be integer cents, got %r" % text)
    return (account, cents)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="the-ledger",
        description="Append-only, hash-chained, double-entry ledger.")
    parser.add_argument("--file", default="ledger.jsonl",
                        help="ledger file path (default: ledger.jsonl)")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="append one balanced entry")
    add.add_argument("--memo", required=True)
    add.add_argument("--posting", action="append", required=True,
                     metavar="ACCOUNT:CENTS",
                     help="repeat per leg; amounts must sum to zero")
    add.add_argument("--timestamp", default=None,
                     help="ISO 8601 timestamp (default: current UTC)")

    listing = sub.add_parser("list", help="list all entries")
    listing.add_argument("--json", action="store_true")

    verify = sub.add_parser("verify", help="verify the hash chain")
    verify.add_argument("--json", action="store_true")

    balance = sub.add_parser("balance", help="net cents per account")
    balance.add_argument("account", nargs="?", default=None)
    balance.add_argument("--json", action="store_true")

    sub.add_parser("head", help="print the head hash")
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    ledger = Ledger(args.file)
    try:
        if args.command == "add":
            entry = ledger.append(
                args.memo,
                [_parse_posting(p) for p in args.posting],
                timestamp=args.timestamp)
            print(json.dumps(entry.to_dict(), sort_keys=True))
            return 0
        if args.command == "list":
            entries = ledger.entries()
            if args.json:
                print(json.dumps([e.to_dict() for e in entries],
                                 sort_keys=True))
            else:
                for entry in entries:
                    legs = " ".join(
                        "%s:%+d" % (p.account, p.amount_cents)
                        for p in entry.postings)
                    print("#%d %s %s | %s | %s" % (
                        entry.seq, entry.timestamp, entry.memo, legs,
                        entry.hash))
            return 0
        if args.command == "verify":
            result = ledger.verify()
            if args.json:
                print(json.dumps({
                    "ok": result.ok,
                    "entries_checked": result.entries_checked,
                    "first_bad_seq": result.first_bad_seq,
                    "reason": result.reason,
                    "head": ledger.head_hash() if result.ok else None,
                }, sort_keys=True))
            elif result.ok:
                print("OK entries=%d head=%s"
                      % (result.entries_checked, ledger.head_hash()))
            else:
                print("FAIL seq=%s reason=%s"
                      % (result.first_bad_seq, result.reason))
            return 0 if result.ok else 1
        if args.command == "balance":
            balances = ledger.balances()
            if args.account is not None:
                balances = {args.account: balances.get(args.account, 0)}
            if args.json:
                print(json.dumps(balances, sort_keys=True))
            else:
                for account in sorted(balances):
                    print("%s: %d" % (account, balances[account]))
            return 0
        if args.command == "head":
            print(ledger.head_hash())
            return 0
    except LedgerError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
