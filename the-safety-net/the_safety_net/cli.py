"""Command line interface for the-safety-net.

Usage:
  the-safety-net [--file PATH] benefits enroll --id ID
      --program retirement|disability|survivor|child|
      unemployment|other --amount-cents N
      --schedule weekly|monthly --first-due YYYY-MM-DD
  the-safety-net [--file PATH] benefits run --as-of YYYY-MM-DD
      [--paid-on YYYY-MM-DD]
  the-safety-net [--file PATH] benefits payments
  the-safety-net [--file PATH] benefits on-time --as-of YYYY-MM-DD
      [--window-days N]
  the-safety-net [--file PATH] benefits summary
  the-safety-net [--file PATH] disaster stock --depot D
      --resource water|food|medical|shelter --quantity N
  the-safety-net [--file PATH] disaster levels
  the-safety-net [--file PATH] disaster report --type T
      --locality L --severity 1-5
  the-safety-net [--file PATH] disaster incidents
  the-safety-net [--file PATH] disaster dispatch --incident INC-nnnn
  the-safety-net [--file PATH] disaster unmet --incident INC-nnnn
  the-safety-net [--file PATH] disaster resolve --incident INC-nnnn
  the-safety-net [--file PATH] diplomacy log --counterparty C
      --type treaty|communication|agreement|other
      --date YYYY-MM-DD --summary S [--review-date YYYY-MM-DD]
      [--status active|pending|closed]
  the-safety-net [--file PATH] diplomacy entries
  the-safety-net [--file PATH] diplomacy obligations
      --as-of YYYY-MM-DD [--within-days N]
  the-safety-net [--file PATH] diplomacy summary
  the-safety-net [--file PATH] verify
  the-safety-net [--file PATH] head

Output is JSON. Exit codes: 0 success, 1 verification failure,
2 invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys

from .safety_net import SafetyNet, SafetyNetError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="the-safety-net",
        description="Benefits payments, disaster dispatch, and "
                    "diplomacy obligations over an append-only "
                    "hash-chained record file.")
    parser.add_argument("--file", default="safety-net.jsonl",
                        help="record file path "
                             "(default: safety-net.jsonl)")
    sub = parser.add_subparsers(dest="command", required=True)

    benefits = sub.add_parser("benefits")
    act = benefits.add_subparsers(dest="action", required=True)
    enroll = act.add_parser("enroll")
    enroll.add_argument("--id", required=True)
    enroll.add_argument("--program", required=True)
    enroll.add_argument("--amount-cents", required=True, type=int)
    enroll.add_argument("--schedule", required=True)
    enroll.add_argument("--first-due", required=True)
    enroll.add_argument("--timestamp", default=None)
    run = act.add_parser("run")
    run.add_argument("--as-of", required=True)
    run.add_argument("--paid-on", default=None)
    run.add_argument("--timestamp", default=None)
    act.add_parser("payments")
    act.add_parser("beneficiaries")
    on_time = act.add_parser("on-time")
    on_time.add_argument("--as-of", required=True)
    on_time.add_argument("--window-days", type=int, default=0)
    act.add_parser("summary")

    disaster = sub.add_parser("disaster")
    act = disaster.add_subparsers(dest="action", required=True)
    stock = act.add_parser("stock")
    stock.add_argument("--depot", required=True)
    stock.add_argument("--resource", required=True)
    stock.add_argument("--quantity", required=True, type=int)
    stock.add_argument("--timestamp", default=None)
    act.add_parser("levels")
    report = act.add_parser("report")
    report.add_argument("--type", required=True)
    report.add_argument("--locality", required=True)
    report.add_argument("--severity", required=True, type=int)
    report.add_argument("--timestamp", default=None)
    act.add_parser("incidents")
    for name in ("dispatch", "unmet", "resolve"):
        item = act.add_parser(name)
        item.add_argument("--incident", required=True)
        if name != "unmet":
            item.add_argument("--timestamp", default=None)

    diplomacy = sub.add_parser("diplomacy")
    act = diplomacy.add_subparsers(dest="action", required=True)
    log = act.add_parser("log")
    log.add_argument("--counterparty", required=True)
    log.add_argument("--type", required=True)
    log.add_argument("--date", required=True)
    log.add_argument("--summary", required=True)
    log.add_argument("--review-date", default=None)
    log.add_argument("--status", default="active")
    log.add_argument("--timestamp", default=None)
    act.add_parser("entries")
    obligations = act.add_parser("obligations")
    obligations.add_argument("--as-of", required=True)
    obligations.add_argument("--within-days", type=int, default=90)
    act.add_parser("summary")

    sub.add_parser("verify")
    sub.add_parser("head")
    return parser


def _emit(value) -> int:
    print(json.dumps(value, sort_keys=True))
    return 0


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    net = SafetyNet(args.file)
    try:
        if args.command == "verify":
            result = net.verify()
            _emit({"ok": result.ok,
                   "entries_checked": result.entries_checked,
                   "first_bad_seq": result.first_bad_seq,
                   "reason": result.reason,
                   "head": net.head_hash() if result.ok else None})
            return 0 if result.ok else 1
        if args.command == "head":
            print(net.head_hash())
            return 0
        if args.command == "benefits":
            if args.action == "enroll":
                return _emit(net.enroll(
                    args.id, args.program, args.amount_cents,
                    args.schedule, args.first_due,
                    timestamp=args.timestamp))
            if args.action == "run":
                return _emit(net.run_payments(
                    args.as_of, paid_on=args.paid_on,
                    timestamp=args.timestamp))
            if args.action == "payments":
                return _emit(net.payments())
            if args.action == "beneficiaries":
                return _emit(net.beneficiaries())
            if args.action == "on-time":
                return _emit(net.on_time_rate(
                    args.as_of, window_days=args.window_days))
            return _emit(net.benefits_summary())
        if args.command == "disaster":
            if args.action == "stock":
                return _emit(net.add_stock(
                    args.depot, args.resource, args.quantity,
                    timestamp=args.timestamp))
            if args.action == "levels":
                return _emit(net.stock_levels())
            if args.action == "report":
                return _emit(net.report_incident(
                    args.type, args.locality, args.severity,
                    timestamp=args.timestamp))
            if args.action == "incidents":
                return _emit(net.incidents())
            if args.action == "dispatch":
                return _emit(net.dispatch(
                    args.incident, timestamp=args.timestamp))
            if args.action == "unmet":
                return _emit({"incident_id": args.incident,
                              "unmet": net.unmet_need(args.incident)})
            return _emit(net.resolve_incident(
                args.incident, timestamp=args.timestamp))
        if args.command == "diplomacy":
            if args.action == "log":
                return _emit(net.log_diplomacy(
                    args.counterparty, args.type, args.date,
                    args.summary, review_date=args.review_date,
                    status=args.status, timestamp=args.timestamp))
            if args.action == "entries":
                return _emit(net.diplomacy_entries())
            if args.action == "obligations":
                return _emit(net.obligations(
                    args.as_of, within_days=args.within_days))
            return _emit(net.diplomacy_summary())
    except SafetyNetError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
