"""Command line interface for the-sword.

Usage:
  the-sword [--file PATH] defense register --name N
      --domain land|air|sea|space|cyber --readiness 1-4
      --quantity N --home-unit U
  the-sword [--file PATH] defense inventory [--domain D]
      [--status candidate|registered]
  the-sword [--file PATH] defense readiness
  the-sword [--file PATH] defense import-pairs --json PATH
      --domain D [--min-score S] [--limit N]
  the-sword [--file PATH] border log --crosser ID
      --direction in|out --port P [--flag F ...]
  the-sword [--file PATH] border summary [--port P]
  the-sword [--file PATH] border flagged --flag F
  the-sword [--file PATH] justice open --case-id ID --statute S
      --office O
  the-sword [--file PATH] justice transition --case-id ID
      --status charged|closed [--note N]
  the-sword [--file PATH] justice cases
  the-sword [--file PATH] justice backlog
  the-sword [--file PATH] verify
  the-sword [--file PATH] head

Output is JSON. Exit codes: 0 success, 1 verification failure,
2 invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys

from .sword import Sword, SwordError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="the-sword",
        description="Capability inventory, border crossing log, and "
                    "justice case tracker over an append-only "
                    "hash-chained record file.")
    parser.add_argument("--file", default="sword.jsonl",
                        help="record file path (default: sword.jsonl)")
    sub = parser.add_subparsers(dest="command", required=True)

    defense = sub.add_parser("defense")
    act = defense.add_subparsers(dest="action", required=True)
    register = act.add_parser("register")
    register.add_argument("--name", required=True)
    register.add_argument("--domain", required=True)
    register.add_argument("--readiness", required=True, type=int)
    register.add_argument("--quantity", required=True, type=int)
    register.add_argument("--home-unit", required=True)
    register.add_argument("--timestamp", default=None)
    inventory = act.add_parser("inventory")
    inventory.add_argument("--domain", default=None)
    inventory.add_argument("--status", default=None)
    act.add_parser("readiness")
    import_pairs = act.add_parser("import-pairs")
    import_pairs.add_argument("--json", required=True, dest="json_path")
    import_pairs.add_argument("--domain", required=True)
    import_pairs.add_argument("--min-score", type=float, default=0)
    import_pairs.add_argument("--limit", type=int, default=None)
    import_pairs.add_argument("--timestamp", default=None)

    border = sub.add_parser("border")
    act = border.add_subparsers(dest="action", required=True)
    log = act.add_parser("log")
    log.add_argument("--crosser", required=True)
    log.add_argument("--direction", required=True)
    log.add_argument("--port", required=True)
    log.add_argument("--flag", action="append", default=[])
    log.add_argument("--timestamp", default=None)
    summary = act.add_parser("summary")
    summary.add_argument("--port", default=None)
    flagged = act.add_parser("flagged")
    flagged.add_argument("--flag", required=True)

    justice = sub.add_parser("justice")
    act = justice.add_subparsers(dest="action", required=True)
    open_case = act.add_parser("open")
    open_case.add_argument("--case-id", required=True)
    open_case.add_argument("--statute", required=True)
    open_case.add_argument("--office", required=True)
    open_case.add_argument("--timestamp", default=None)
    transition = act.add_parser("transition")
    transition.add_argument("--case-id", required=True)
    transition.add_argument("--status", required=True)
    transition.add_argument("--note", default="")
    transition.add_argument("--timestamp", default=None)
    act.add_parser("cases")
    act.add_parser("backlog")

    sub.add_parser("verify")
    sub.add_parser("head")
    return parser


def _emit(value) -> int:
    print(json.dumps(value, sort_keys=True))
    return 0


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    sword = Sword(args.file)
    try:
        if args.command == "verify":
            result = sword.verify()
            _emit({"ok": result.ok,
                   "entries_checked": result.entries_checked,
                   "first_bad_seq": result.first_bad_seq,
                   "reason": result.reason,
                   "head": sword.head_hash() if result.ok else None})
            return 0 if result.ok else 1
        if args.command == "head":
            print(sword.head_hash())
            return 0
        if args.command == "defense":
            if args.action == "register":
                return _emit(sword.register_capability(
                    args.name, args.domain, args.readiness,
                    args.quantity, args.home_unit,
                    timestamp=args.timestamp))
            if args.action == "inventory":
                return _emit(sword.inventory(domain=args.domain,
                                             status=args.status))
            if args.action == "readiness":
                return _emit(sword.readiness_summary())
            try:
                with open(args.json_path, encoding="utf-8") as handle:
                    document = json.load(handle)
            except (OSError, json.JSONDecodeError) as exc:
                print("error: cannot read MAFP JSON: %s" % exc,
                      file=sys.stderr)
                return 2
            return _emit(sword.import_pairs(
                document, domain=args.domain, min_score=args.min_score,
                limit=args.limit, timestamp=args.timestamp))
        if args.command == "border":
            if args.action == "log":
                return _emit(sword.log_crossing(
                    args.crosser, args.direction, args.port,
                    flags=args.flag, timestamp=args.timestamp))
            if args.action == "summary":
                return _emit(sword.border_summary(port=args.port))
            return _emit(sword.flagged(args.flag))
        if args.command == "justice":
            if args.action == "open":
                return _emit(sword.open_case(
                    args.case_id, args.statute, args.office,
                    timestamp=args.timestamp))
            if args.action == "transition":
                return _emit(sword.transition_case(
                    args.case_id, args.status, note=args.note,
                    timestamp=args.timestamp))
            if args.action == "cases":
                return _emit(sword.cases())
            return _emit(sword.backlog())
    except SwordError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
