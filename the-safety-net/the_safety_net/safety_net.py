"""the-safety-net: welfare core.

Three one-job classes over one append-only, hash-chained record
file (see store.py for the format and its limits):

- Benefits: payments go out on time. Pseudonymous beneficiary
  records (id, program, amount in integer cents, schedule, first
  due date). A payment run pays every period due on or before a
  given date exactly once, and the on-time readout reports the
  share of due payments paid inside their window.
- Disaster: show up with resources when it hits. Depot stock,
  incident records, and a dispatch coordinator that allocates
  stock to an incident's planning-unit need and reports unmet
  need. Need comes from the severity table below; it is triage
  math in planning units, not a promise of what will arrive.
- Diplomacy: talk before fighting. Treaty and communications log
  with an upcoming-obligations readout keyed on review dates.

These are ledgers, not operations. Benefits tracks payments; it
does not fund programs or move money. Disaster coordinates stock
on the books; it does not drive trucks. Diplomacy keeps the log;
it does not negotiate. Beneficiary ids are pseudonymous by
design. State is derived by replaying the record file; nothing
is updated or deleted.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Optional

from .store import EventStore, SafetyNetError

PROGRAMS = ("retirement", "disability", "survivor", "child",
            "unemployment", "other")
SCHEDULES = ("weekly", "monthly")
RESOURCES = ("water", "food", "medical", "shelter")
# Planning units of need per resource, by incident severity 1 to 5.
NEED_TABLE = {
    1: {"water": 100, "food": 100, "medical": 10, "shelter": 10},
    2: {"water": 1000, "food": 1000, "medical": 100, "shelter": 100},
    3: {"water": 5000, "food": 5000, "medical": 500, "shelter": 500},
    4: {"water": 20000, "food": 20000, "medical": 2000,
        "shelter": 2000},
    5: {"water": 100000, "food": 100000, "medical": 10000,
        "shelter": 10000},
}
DIPLOMACY_TYPES = ("treaty", "communication", "agreement", "other")
DIPLOMACY_STATUSES = ("active", "pending", "closed")




def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SafetyNetError("%s must be a non-empty string" % field)
    return value.strip()


def _choice(value, field: str, allowed) -> str:
    value = _text(value, field).lower()
    if value not in allowed:
        raise SafetyNetError("%s must be one of %s, got %r"
                             % (field, ", ".join(allowed), value))
    return value


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_date(value, field: str) -> date:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise SafetyNetError("%s must be an ISO date, got %r"
                             % (field, value))
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise SafetyNetError("%s must be an ISO date (YYYY-MM-DD), "
                             "got %r" % (field, value))


def _add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def due_dates(first_due: date, schedule: str, as_of: date) -> list:
    """Every due date from first_due through as_of, inclusive."""
    out = []
    index = 0
    while True:
        if schedule == "weekly":
            due = first_due + timedelta(days=7 * index)
        else:
            due = _add_months(first_due, index)
        if due > as_of:
            return out
        out.append(due)
        index += 1


class SafetyNet:
    """One safety-net ledger backed by one append-only JSONL file."""

    def __init__(self, path):
        self.store = EventStore(path)

    def verify(self):
        return self.store.verify()

    def head_hash(self) -> str:
        return self.store.head_hash()

    def records(self) -> list:
        return self.store.verified_records()

    def _of_kind(self, kind: str) -> list:
        return [r for r in self.records() if r.kind == kind]

    @staticmethod
    def _view(record) -> dict:
        view = dict(record.data)
        view.update(seq=record.seq, timestamp=record.timestamp,
                    hash=record.hash)
        return view

    # -- Benefits ---------------------------------------------------------
    def enroll(self, beneficiary_id, program, amount_cents, schedule,
               first_due, timestamp: Optional[str] = None) -> dict:
        beneficiary_id = _text(beneficiary_id, "beneficiary_id")
        if any(b["beneficiary_id"] == beneficiary_id
               for b in self.beneficiaries()):
            raise SafetyNetError(
                "beneficiary already enrolled: %r" % beneficiary_id)
        if not _is_int(amount_cents) or amount_cents <= 0:
            raise SafetyNetError(
                "amount_cents must be a positive integer, got %r"
                % (amount_cents,))
        data = {"beneficiary_id": beneficiary_id,
                "program": _choice(program, "program", PROGRAMS),
                "amount_cents": amount_cents,
                "schedule": _choice(schedule, "schedule", SCHEDULES),
                "first_due": _parse_date(first_due, "first_due").isoformat()}
        return self._view(
            self.store.append("enrollment", data, timestamp))

    def beneficiaries(self) -> list:
        return [self._view(r) for r in self._of_kind("enrollment")]

    def payments(self) -> list:
        return [self._view(r) for r in self._of_kind("payment")]

    def run_payments(self, as_of, paid_on=None,
                     timestamp: Optional[str] = None) -> list:
        """Pay every period due on or before as_of, exactly once.

        paid_on defaults to as_of. A period already paid is never
        paid again, so re-running the same or an earlier date is a
        no-op. Returns the payment records created by this run.
        """
        as_of = _parse_date(as_of, "as_of")
        paid_on = _parse_date(paid_on, "paid_on") if paid_on else as_of
        already = {(p["beneficiary_id"], p["due_date"])
                   for p in self.payments()}
        created = []
        for beneficiary in self.beneficiaries():
            first_due = _parse_date(beneficiary["first_due"], "first_due")
            for due in due_dates(first_due, beneficiary["schedule"],
                                 as_of):
                key = (beneficiary["beneficiary_id"], due.isoformat())
                if key in already:
                    continue
                data = {"beneficiary_id": beneficiary["beneficiary_id"],
                        "program": beneficiary["program"],
                        "amount_cents": beneficiary["amount_cents"],
                        "due_date": due.isoformat(),
                        "paid_on": paid_on.isoformat()}
                created.append(self._view(
                    self.store.append("payment", data, timestamp)))
                already.add(key)
        return created

    def on_time_rate(self, as_of, window_days=0) -> dict:
        """Share of payments due by as_of that were paid on time.

        On time means paid_on is no later than due_date plus
        window_days. Due but unpaid periods count against the rate.
        With nothing due, the rate is null: unknown, not perfect.
        This measures the ledger's discipline, not whether amounts
        are adequate.
        """
        as_of = _parse_date(as_of, "as_of")
        if not _is_int(window_days) or window_days < 0:
            raise SafetyNetError("window_days must be a non-negative "
                                 "integer")
        paid = {(p["beneficiary_id"], p["due_date"]): p
                for p in self.payments()}
        due_count = on_time = paid_count = 0
        for beneficiary in self.beneficiaries():
            first_due = _parse_date(beneficiary["first_due"], "first_due")
            for due in due_dates(first_due, beneficiary["schedule"],
                                 as_of):
                due_count += 1
                payment = paid.get(
                    (beneficiary["beneficiary_id"], due.isoformat()))
                if payment is None:
                    continue
                paid_count += 1
                deadline = due + timedelta(days=window_days)
                if _parse_date(payment["paid_on"], "paid_on") <= deadline:
                    on_time += 1
        return {"due": due_count, "paid": paid_count,
                "on_time": on_time, "unpaid": due_count - paid_count,
                "window_days": window_days,
                "on_time_rate": (on_time / due_count) if due_count else None}

    def benefits_summary(self) -> dict:
        by_program = {}
        for beneficiary in self.beneficiaries():
            slot = by_program.setdefault(
                beneficiary["program"],
                {"beneficiaries": 0, "amount_cents_per_period": 0})
            slot["beneficiaries"] += 1
            slot["amount_cents_per_period"] += \
                beneficiary["amount_cents"]
        return {"beneficiaries": len(self.beneficiaries()),
                "payments_made": len(self.payments()),
                "total_paid_cents": sum(p["amount_cents"]
                                        for p in self.payments()),
                "by_program": by_program}

    # -- Disaster -----------------------------------------------------------
    def add_stock(self, depot, resource, quantity,
                  timestamp: Optional[str] = None) -> dict:
        if not _is_int(quantity) or quantity <= 0:
            raise SafetyNetError(
                "quantity must be a positive integer, got %r" % (quantity,))
        data = {"depot": _text(depot, "depot"),
                "resource": _choice(resource, "resource", RESOURCES),
                "quantity": quantity}
        return self._view(self.store.append("stock", data, timestamp))

    def stock_levels(self) -> dict:
        """Current stock by depot and resource, after dispatches."""
        levels = {}
        for record in self._of_kind("stock"):
            slot = levels.setdefault(record.data["depot"], {})
            resource = record.data["resource"]
            slot[resource] = slot.get(resource, 0) + record.data["quantity"]
        for record in self._of_kind("dispatch"):
            for allocation in record.data["allocations"]:
                slot = levels.setdefault(allocation["depot"], {})
                resource = allocation["resource"]
                slot[resource] = (slot.get(resource, 0)
                                  - allocation["quantity"])
        return levels

    def report_incident(self, incident_type, locality, severity,
                        timestamp: Optional[str] = None) -> dict:
        if not _is_int(severity) or severity not in NEED_TABLE:
            raise SafetyNetError(
                "severity must be an integer 1 to 5, got %r" % (severity,))
        incident_id = "INC-%04d" % (len(self._of_kind("incident")) + 1)
        data = {"incident_id": incident_id,
                "type": _text(incident_type, "type"),
                "locality": _text(locality, "locality"),
                "severity": severity,
                "need": dict(NEED_TABLE[severity])}
        return self._view(self.store.append("incident", data, timestamp))

    def resolve_incident(self, incident_id,
                         timestamp: Optional[str] = None) -> dict:
        incident_id = _text(incident_id, "incident_id")
        match = [i for i in self.incidents()
                 if i["incident_id"] == incident_id]
        if not match:
            raise SafetyNetError("unknown incident: %r" % incident_id)
        if match[0]["status"] == "resolved":
            raise SafetyNetError(
                "incident already resolved: %r" % incident_id)
        return self._view(self.store.append(
            "incident_resolved", {"incident_id": incident_id}, timestamp))

    def incidents(self) -> list:
        resolved = {r.data["incident_id"]
                    for r in self._of_kind("incident_resolved")}
        views = []
        for record in self._of_kind("incident"):
            view = self._view(record)
            view["status"] = ("resolved"
                              if view["incident_id"] in resolved
                              else "open")
            views.append(view)
        return views

    def _incident(self, incident_id) -> dict:
        incident_id = _text(incident_id, "incident_id")
        match = [i for i in self.incidents()
                 if i["incident_id"] == incident_id]
        if not match:
            raise SafetyNetError("unknown incident: %r" % incident_id)
        return match[0]

    def dispatched_totals(self, incident_id) -> dict:
        totals = {resource: 0 for resource in RESOURCES}
        for record in self._of_kind("dispatch"):
            if record.data["incident_id"] != incident_id:
                continue
            for allocation in record.data["allocations"]:
                totals[allocation["resource"]] += allocation["quantity"]
        return totals

    def unmet_need(self, incident_id) -> dict:
        incident = self._incident(incident_id)
        dispatched = self.dispatched_totals(incident["incident_id"])
        return {resource: max(0, incident["need"][resource]
                              - dispatched[resource])
                for resource in RESOURCES}

    def dispatch(self, incident_id,
                 timestamp: Optional[str] = None) -> dict:
        """Allocate depot stock toward an open incident's unmet need.

        Deterministic: resources in RESOURCES order, depots in
        sorted order, each allocation the smaller of stock on hand
        and remaining need. Stock is decremented on the books by
        the dispatch record itself. A dispatch with nothing to
        allocate still records an empty allocation list, so the
        attempt is on the record. Returns the dispatch record plus
        the unmet need remaining after it.
        """
        incident = self._incident(incident_id)
        if incident["status"] == "resolved":
            raise SafetyNetError(
                "cannot dispatch to a resolved incident: %r"
                % incident_id)
        levels = self.stock_levels()
        remaining = self.unmet_need(incident_id)
        allocations = []
        for resource in RESOURCES:
            for depot in sorted(levels):
                if remaining[resource] <= 0:
                    break
                on_hand = levels[depot].get(resource, 0)
                if on_hand <= 0:
                    continue
                quantity = min(on_hand, remaining[resource])
                allocations.append({"depot": depot, "resource": resource,
                                    "quantity": quantity})
                remaining[resource] -= quantity
        data = {"incident_id": incident["incident_id"],
                "allocations": allocations}
        view = self._view(self.store.append("dispatch", data, timestamp))
        view["unmet_after"] = remaining
        return view

    # -- Diplomacy ------------------------------------------------------------
    def log_diplomacy(self, counterparty, entry_type, entry_date, summary,
                      review_date=None, status="active",
                      timestamp: Optional[str] = None) -> dict:
        data = {"counterparty": _text(counterparty, "counterparty"),
                "type": _choice(entry_type, "type", DIPLOMACY_TYPES),
                "date": _parse_date(entry_date, "date").isoformat(),
                "summary": _text(summary, "summary"),
                "review_date": (_parse_date(review_date, "review_date")
                                .isoformat() if review_date else None),
                "status": _choice(status, "status", DIPLOMACY_STATUSES)}
        if (data["review_date"] is not None
                and data["review_date"] < data["date"]):
            raise SafetyNetError("review_date must not precede date")
        return self._view(
            self.store.append("diplomacy", data, timestamp))

    def diplomacy_entries(self) -> list:
        return [self._view(r) for r in self._of_kind("diplomacy")]

    def obligations(self, as_of, within_days=90) -> list:
        """Active entries whose review date falls in the window.

        The window is as_of through as_of + within_days, inclusive.
        Overdue review dates (before as_of) are included and marked
        overdue, so a slipped commitment stays visible.
        """
        as_of = _parse_date(as_of, "as_of")
        if not _is_int(within_days) or within_days < 0:
            raise SafetyNetError("within_days must be a non-negative "
                                 "integer")
        horizon = as_of + timedelta(days=within_days)
        out = []
        for entry in self.diplomacy_entries():
            if entry["status"] != "active" or not entry["review_date"]:
                continue
            review = _parse_date(entry["review_date"], "review_date")
            if review <= horizon:
                item = dict(entry)
                item["overdue"] = review < as_of
                item["days_until_review"] = (review - as_of).days
                out.append(item)
        out.sort(key=lambda e: (e["review_date"], e["seq"]))
        return out

    def diplomacy_summary(self) -> dict:
        by_status = {}
        by_counterparty = {}
        for entry in self.diplomacy_entries():
            by_status[entry["status"]] = by_status.get(entry["status"], 0) + 1
            by_counterparty[entry["counterparty"]] = \
                by_counterparty.get(entry["counterparty"], 0) + 1
        return {"entries": len(self.diplomacy_entries()),
                "by_status": by_status,
                "by_counterparty": by_counterparty}
