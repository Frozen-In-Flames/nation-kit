"""Command line interface for the-commons.

Usage:
  the-commons [--file PATH] post register --id ID --locality L
      --type residential|business|po_box|government|other
  the-commons [--file PATH] post build-routes
  the-commons [--file PATH] post routes
  the-commons [--file PATH] post deactivate --route R-id
  the-commons [--file PATH] post coverage
  the-commons [--file PATH] grid add-gen --name N --fuel F
      --capacity MW [--status online|maintenance|offline]
  the-commons [--file PATH] grid set-status --name N --status S
  the-commons [--file PATH] grid generators
  the-commons [--file PATH] grid load --demand MW
  the-commons [--file PATH] grid readout
  the-commons [--file PATH] spectrum allocate --start-mhz A
      --end-mhz B --licensee L --purpose P --region R
  the-commons [--file PATH] spectrum revoke --id A-n
  the-commons [--file PATH] spectrum allocations [--active]
  the-commons [--file PATH] spectrum overlaps
  the-commons [--file PATH] verify
  the-commons [--file PATH] head

Output is JSON. Exit codes: 0 success, 1 verification failure,
2 invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys

from .commons import Commons, CommonsError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="the-commons",
        description="Address routes, grid supply/demand, and "
                    "spectrum allocations over an append-only "
                    "hash-chained record file.")
    parser.add_argument("--file", default="commons.jsonl",
                        help="record file path (default: commons.jsonl)")
    sub = parser.add_subparsers(dest="command", required=True)

    post = sub.add_parser("post")
    act = post.add_subparsers(dest="action", required=True)
    register = act.add_parser("register")
    register.add_argument("--id", required=True)
    register.add_argument("--locality", required=True)
    register.add_argument("--type", required=True)
    register.add_argument("--timestamp", default=None)
    build = act.add_parser("build-routes")
    build.add_argument("--timestamp", default=None)
    act.add_parser("routes")
    act.add_parser("addresses")
    deactivate = act.add_parser("deactivate")
    deactivate.add_argument("--route", required=True)
    deactivate.add_argument("--timestamp", default=None)
    act.add_parser("coverage")

    grid = sub.add_parser("grid")
    act = grid.add_subparsers(dest="action", required=True)
    add_gen = act.add_parser("add-gen")
    add_gen.add_argument("--name", required=True)
    add_gen.add_argument("--fuel", required=True)
    add_gen.add_argument("--capacity", required=True, type=float)
    add_gen.add_argument("--status", default="online")
    add_gen.add_argument("--timestamp", default=None)
    set_status = act.add_parser("set-status")
    set_status.add_argument("--name", required=True)
    set_status.add_argument("--status", required=True)
    set_status.add_argument("--timestamp", default=None)
    act.add_parser("generators")
    load = act.add_parser("load")
    load.add_argument("--demand", required=True, type=float)
    load.add_argument("--timestamp", default=None)
    act.add_parser("readout")

    spectrum = sub.add_parser("spectrum")
    act = spectrum.add_subparsers(dest="action", required=True)
    allocate = act.add_parser("allocate")
    allocate.add_argument("--start-mhz", required=True, type=float)
    allocate.add_argument("--end-mhz", required=True, type=float)
    allocate.add_argument("--licensee", required=True)
    allocate.add_argument("--purpose", required=True)
    allocate.add_argument("--region", required=True)
    allocate.add_argument("--timestamp", default=None)
    revoke = act.add_parser("revoke")
    revoke.add_argument("--id", required=True)
    revoke.add_argument("--timestamp", default=None)
    allocations = act.add_parser("allocations")
    allocations.add_argument("--active", action="store_true")
    act.add_parser("overlaps")

    sub.add_parser("verify")
    sub.add_parser("head")
    return parser


def _emit(value) -> int:
    print(json.dumps(value, sort_keys=True))
    return 0


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    commons = Commons(args.file)
    try:
        if args.command == "verify":
            result = commons.verify()
            _emit({"ok": result.ok,
                   "entries_checked": result.entries_checked,
                   "first_bad_seq": result.first_bad_seq,
                   "reason": result.reason,
                   "head": commons.head_hash() if result.ok else None})
            return 0 if result.ok else 1
        if args.command == "head":
            print(commons.head_hash())
            return 0
        if args.command == "post":
            if args.action == "register":
                return _emit(commons.register_address(
                    args.id, args.locality, args.type,
                    timestamp=args.timestamp))
            if args.action == "build-routes":
                return _emit(commons.build_routes(
                    timestamp=args.timestamp))
            if args.action == "routes":
                return _emit(commons.routes())
            if args.action == "addresses":
                return _emit(commons.addresses())
            if args.action == "deactivate":
                return _emit(commons.deactivate_route(
                    args.route, timestamp=args.timestamp))
            return _emit(commons.coverage())
        if args.command == "grid":
            if args.action == "add-gen":
                return _emit(commons.add_generator(
                    args.name, args.fuel, args.capacity,
                    status=args.status, timestamp=args.timestamp))
            if args.action == "set-status":
                return _emit(commons.set_generator_status(
                    args.name, args.status, timestamp=args.timestamp))
            if args.action == "generators":
                return _emit(commons.generators())
            if args.action == "load":
                return _emit(commons.record_load(
                    args.demand, timestamp=args.timestamp))
            return _emit(commons.grid_readout())
        if args.command == "spectrum":
            if args.action == "allocate":
                return _emit(commons.allocate_spectrum(
                    args.start_mhz, args.end_mhz, args.licensee,
                    args.purpose, args.region,
                    timestamp=args.timestamp))
            if args.action == "revoke":
                return _emit(commons.revoke_allocation(
                    args.id, timestamp=args.timestamp))
            if args.action == "allocations":
                return _emit(commons.allocations(
                    active_only=args.active))
            return _emit(commons.spectrum_overlaps())
    except CommonsError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
