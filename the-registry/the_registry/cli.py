"""Command line interface for the-registry.

Usage:
  the-registry [--file PATH] invention record --title T --inventor I
      --description D [--timestamp TS]
  the-registry [--file PATH] invention list
  the-registry [--file PATH] invention first-claim --title T
  the-registry [--file PATH] disclosure record --ticker T --name N
      --period YYYY[-Qn] --metric NAME=NUMBER ...
  the-registry [--file PATH] disclosure list [--ticker T]
  the-registry [--file PATH] disclosure latest --ticker T
  the-registry [--file PATH] census household --id ID --locality L
      --member BAND=COUNT ...
  the-registry [--file PATH] census headcount [--locality L]
  the-registry [--file PATH] census summary
  the-registry [--file PATH] verify
  the-registry [--file PATH] head

Output is JSON. Exit codes: 0 success, 1 verification failure or
no such record for a lookup, 2 invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys

from .registry import Registry, RegistryError


def _pairs(items, field, convert):
    out = {}
    for item in items or []:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            raise RegistryError(
                "%s must be NAME=VALUE, got %r" % (field, item))
        try:
            out[key.strip()] = convert(value)
        except ValueError:
            raise RegistryError(
                "%s value must be a number, got %r" % (field, item))
    return out


def _metric_number(value):
    try:
        return int(value)
    except ValueError:
        return float(value)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="the-registry",
        description="Invention priority, disclosures, and census "
                    "over an append-only hash-chained record file.")
    parser.add_argument("--file", default="registry.jsonl",
                        help="record file path (default: registry.jsonl)")
    sub = parser.add_subparsers(dest="command", required=True)

    invention = sub.add_parser("invention")
    inv = invention.add_subparsers(dest="action", required=True)
    record = inv.add_parser("record")
    record.add_argument("--title", required=True)
    record.add_argument("--inventor", required=True)
    record.add_argument("--description", required=True)
    record.add_argument("--timestamp", default=None)
    inv.add_parser("list")
    first = inv.add_parser("first-claim")
    first.add_argument("--title", required=True)

    disclosure = sub.add_parser("disclosure")
    dis = disclosure.add_subparsers(dest="action", required=True)
    record = dis.add_parser("record")
    record.add_argument("--ticker", required=True)
    record.add_argument("--name", required=True)
    record.add_argument("--period", required=True)
    record.add_argument("--metric", action="append", required=True,
                        metavar="NAME=NUMBER")
    record.add_argument("--timestamp", default=None)
    listing = dis.add_parser("list")
    listing.add_argument("--ticker", default=None)
    latest = dis.add_parser("latest")
    latest.add_argument("--ticker", required=True)

    census = sub.add_parser("census")
    cen = census.add_subparsers(dest="action", required=True)
    household = cen.add_parser("household")
    household.add_argument("--id", required=True)
    household.add_argument("--locality", required=True)
    household.add_argument("--member", action="append", required=True,
                           metavar="BAND=COUNT")
    household.add_argument("--timestamp", default=None)
    headcount = cen.add_parser("headcount")
    headcount.add_argument("--locality", default=None)
    cen.add_parser("summary")

    sub.add_parser("verify")
    sub.add_parser("head")
    return parser


def _emit(value) -> int:
    print(json.dumps(value, sort_keys=True))
    return 0


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    registry = Registry(args.file)
    try:
        if args.command == "verify":
            result = registry.verify()
            _emit({"ok": result.ok,
                   "entries_checked": result.entries_checked,
                   "first_bad_seq": result.first_bad_seq,
                   "reason": result.reason,
                   "head": registry.head_hash() if result.ok else None})
            return 0 if result.ok else 1
        if args.command == "head":
            print(registry.head_hash())
            return 0
        if args.command == "invention":
            if args.action == "record":
                return _emit(registry.record_invention(
                    args.title, args.inventor, args.description,
                    timestamp=args.timestamp))
            if args.action == "list":
                return _emit(registry.inventions())
            claim = registry.first_claim(args.title)
            if claim is None:
                print("error: no invention record for that title",
                      file=sys.stderr)
                return 1
            return _emit(claim)
        if args.command == "disclosure":
            if args.action == "record":
                return _emit(registry.record_disclosure(
                    args.ticker, args.name, args.period,
                    _pairs(args.metric, "--metric", _metric_number),
                    timestamp=args.timestamp))
            if args.action == "list":
                return _emit(registry.disclosures(args.ticker))
            latest = registry.latest_disclosure(args.ticker)
            if latest is None:
                print("error: no disclosure for that ticker",
                      file=sys.stderr)
                return 1
            return _emit(latest)
        if args.command == "census":
            if args.action == "household":
                return _emit(registry.record_household(
                    args.id, args.locality,
                    _pairs(args.member, "--member", int),
                    timestamp=args.timestamp))
            if args.action == "headcount":
                return _emit({
                    "locality": args.locality,
                    "headcount": registry.headcount(args.locality)})
            return _emit(registry.census_summary())
    except RegistryError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
