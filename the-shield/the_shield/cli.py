"""Command line interface for the-shield.

Usage:
  the-shield [--file PATH] food register --id ID --name N
      --category food|drug|device|other --maker M
  the-shield [--file PATH] food event --product ID
      --severity minor|serious|fatal --description D --reporter R
  the-shield [--file PATH] food recall --product ID --reason R
      --scope S
  the-shield [--file PATH] food recalls [--active]
  the-shield [--file PATH] food resolve --recall R-n
  the-shield [--file PATH] food needs-review
  the-shield [--file PATH] air file --id ID --origin A
      --destination B --band low|mid|high --start TS --end TS
  the-shield [--file PATH] air cancel --id ID
  the-shield [--file PATH] air flights [--active]
  the-shield [--file PATH] air conflicts
  the-shield [--file PATH] env record --station S --metric M
      --value V --unit U --limit L
  the-shield [--file PATH] env readings [--station S]
  the-shield [--file PATH] env exceedances
  the-shield [--file PATH] env stations
  the-shield [--file PATH] verify
  the-shield [--file PATH] head

Output is JSON. Exit codes: 0 success, 1 verification failure,
2 invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys

from .shield import Shield, ShieldError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="the-shield",
        description="Product safety, airspace conflicts, and "
                    "environmental exceedances over an append-only "
                    "hash-chained record file.")
    parser.add_argument("--file", default="shield.jsonl",
                        help="record file path (default: shield.jsonl)")
    sub = parser.add_subparsers(dest="command", required=True)

    food = sub.add_parser("food")
    act = food.add_subparsers(dest="action", required=True)
    register = act.add_parser("register")
    register.add_argument("--id", required=True)
    register.add_argument("--name", required=True)
    register.add_argument("--category", required=True)
    register.add_argument("--maker", required=True)
    register.add_argument("--timestamp", default=None)
    event = act.add_parser("event")
    event.add_argument("--product", required=True)
    event.add_argument("--severity", required=True)
    event.add_argument("--description", required=True)
    event.add_argument("--reporter", required=True)
    event.add_argument("--timestamp", default=None)
    recall = act.add_parser("recall")
    recall.add_argument("--product", required=True)
    recall.add_argument("--reason", required=True)
    recall.add_argument("--scope", required=True)
    recall.add_argument("--timestamp", default=None)
    recalls = act.add_parser("recalls")
    recalls.add_argument("--active", action="store_true")
    resolve = act.add_parser("resolve")
    resolve.add_argument("--recall", required=True)
    resolve.add_argument("--timestamp", default=None)
    act.add_parser("needs-review")
    act.add_parser("products")

    air = sub.add_parser("air")
    act = air.add_subparsers(dest="action", required=True)
    file_flight = act.add_parser("file")
    file_flight.add_argument("--id", required=True)
    file_flight.add_argument("--origin", required=True)
    file_flight.add_argument("--destination", required=True)
    file_flight.add_argument("--band", required=True)
    file_flight.add_argument("--start", required=True)
    file_flight.add_argument("--end", required=True)
    file_flight.add_argument("--timestamp", default=None)
    cancel = act.add_parser("cancel")
    cancel.add_argument("--id", required=True)
    cancel.add_argument("--timestamp", default=None)
    flights = act.add_parser("flights")
    flights.add_argument("--active", action="store_true")
    act.add_parser("conflicts")

    env = sub.add_parser("env")
    act = env.add_subparsers(dest="action", required=True)
    record = act.add_parser("record")
    record.add_argument("--station", required=True)
    record.add_argument("--metric", required=True)
    record.add_argument("--value", required=True, type=float)
    record.add_argument("--unit", required=True)
    record.add_argument("--limit", required=True, type=float)
    record.add_argument("--timestamp", default=None)
    readings = act.add_parser("readings")
    readings.add_argument("--station", default=None)
    act.add_parser("exceedances")
    act.add_parser("stations")

    sub.add_parser("verify")
    sub.add_parser("head")
    return parser


def _emit(value) -> int:
    print(json.dumps(value, sort_keys=True))
    return 0


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    shield = Shield(args.file)
    try:
        if args.command == "verify":
            result = shield.verify()
            _emit({"ok": result.ok,
                   "entries_checked": result.entries_checked,
                   "first_bad_seq": result.first_bad_seq,
                   "reason": result.reason,
                   "head": shield.head_hash() if result.ok else None})
            return 0 if result.ok else 1
        if args.command == "head":
            print(shield.head_hash())
            return 0
        if args.command == "food":
            if args.action == "register":
                return _emit(shield.register_product(
                    args.id, args.name, args.category, args.maker,
                    timestamp=args.timestamp))
            if args.action == "event":
                return _emit(shield.report_event(
                    args.product, args.severity, args.description,
                    args.reporter, timestamp=args.timestamp))
            if args.action == "recall":
                return _emit(shield.issue_recall(
                    args.product, args.reason, args.scope,
                    timestamp=args.timestamp))
            if args.action == "recalls":
                return _emit(shield.recalls(active_only=args.active))
            if args.action == "resolve":
                return _emit(shield.resolve_recall(
                    args.recall, timestamp=args.timestamp))
            if args.action == "products":
                return _emit(shield.products())
            return _emit(shield.needs_review())
        if args.command == "air":
            if args.action == "file":
                return _emit(shield.file_flight(
                    args.id, args.origin, args.destination, args.band,
                    args.start, args.end, timestamp=args.timestamp))
            if args.action == "cancel":
                return _emit(shield.cancel_flight(
                    args.id, timestamp=args.timestamp))
            if args.action == "flights":
                return _emit(shield.flights(active_only=args.active))
            return _emit(shield.conflicts())
        if args.command == "env":
            if args.action == "record":
                return _emit(shield.record_reading(
                    args.station, args.metric, args.value, args.unit,
                    args.limit, timestamp=args.timestamp))
            if args.action == "readings":
                return _emit(shield.readings(args.station))
            if args.action == "exceedances":
                return _emit(shield.exceedances())
            return _emit(shield.stations())
    except ShieldError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
