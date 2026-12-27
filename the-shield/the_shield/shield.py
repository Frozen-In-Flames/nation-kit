"""the-shield: safety core.

Three one-job classes over one append-only, hash-chained record
file (see store.py for the format and its limits):

- FoodDrugSafety: nothing sold kills people. Product registry,
  adverse-event reports, and a recall tracker (issue, list,
  resolve). Products with a serious or fatal event and no active
  recall are reported as needing review.
- AirSafety: aircraft stay separated. Filed flights plus a
  conflict detector over altitude band and time window.
- EnvironmentKeeper: air and water stay within limits.
  Environmental readings with exceedance detection against the
  limit recorded with each reading.

These are registries. They record and alert; they do not enforce,
reroute aircraft, or clean up pollution. State is derived by
replaying the record file; nothing is updated or deleted.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from .store import EventStore, ShieldError, check_timestamp

CATEGORIES = ("food", "drug", "device", "other")
SEVERITIES = ("minor", "serious", "fatal")
BANDS = ("low", "mid", "high")  # 0-10k ft, 10-25k ft, 25-60k ft




def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ShieldError("%s must be a non-empty string" % field)
    return value.strip()


def _choice(value, field: str, allowed) -> str:
    value = _text(value, field).lower()
    if value not in allowed:
        raise ShieldError("%s must be one of %s, got %r"
                          % (field, ", ".join(allowed), value))
    return value


def _number(value, field: str):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ShieldError("%s must be a number, got %r" % (field, value))
    return value


def _parse_time(value, field: str) -> datetime:
    try:
        check_timestamp(value)
    except ShieldError:
        raise ShieldError("%s must be an ISO 8601 timestamp, got %r"
                          % (field, value))
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Shield:
    """One safety registry backed by one append-only JSONL file."""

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

    # -- FoodDrugSafety -------------------------------------------------
    def register_product(self, product_id, name, category, maker,
                         timestamp: Optional[str] = None) -> dict:
        product_id = _text(product_id, "product_id")
        if any(p["product_id"] == product_id for p in self.products()):
            raise ShieldError("product already registered: %r" % product_id)
        data = {"product_id": product_id, "name": _text(name, "name"),
                "category": _choice(category, "category", CATEGORIES),
                "maker": _text(maker, "maker")}
        return self._view(self.store.append("product", data, timestamp))

    def products(self) -> list:
        return [self._view(r) for r in self._of_kind("product")]

    def _require_product(self, product_id) -> str:
        product_id = _text(product_id, "product_id")
        if not any(p["product_id"] == product_id for p in self.products()):
            raise ShieldError("unknown product: %r" % product_id)
        return product_id

    def report_event(self, product_id, severity, description, reporter,
                     timestamp: Optional[str] = None) -> dict:
        data = {"product_id": self._require_product(product_id),
                "severity": _choice(severity, "severity", SEVERITIES),
                "description": _text(description, "description"),
                "reporter": _text(reporter, "reporter")}
        return self._view(self.store.append("adverse_event", data, timestamp))

    def events(self, product_id: Optional[str] = None) -> list:
        views = [self._view(r) for r in self._of_kind("adverse_event")]
        if product_id is not None:
            views = [v for v in views if v["product_id"] == product_id]
        return views

    def issue_recall(self, product_id, reason, scope,
                     timestamp: Optional[str] = None) -> dict:
        product_id = self._require_product(product_id)
        recall_id = "R-%d" % (len(self._of_kind("recall")) + 1)
        data = {"recall_id": recall_id, "product_id": product_id,
                "reason": _text(reason, "reason"),
                "scope": _text(scope, "scope")}
        return self._view(self.store.append("recall", data, timestamp))

    def resolve_recall(self, recall_id,
                       timestamp: Optional[str] = None) -> dict:
        recall_id = _text(recall_id, "recall_id")
        match = [r for r in self.recalls() if r["recall_id"] == recall_id]
        if not match:
            raise ShieldError("unknown recall: %r" % recall_id)
        if match[0]["status"] == "resolved":
            raise ShieldError("recall already resolved: %r" % recall_id)
        data = {"recall_id": recall_id}
        return self._view(
            self.store.append("recall_resolved", data, timestamp))

    def recalls(self, active_only: bool = False) -> list:
        resolved = {r.data["recall_id"]
                    for r in self._of_kind("recall_resolved")}
        views = []
        for record in self._of_kind("recall"):
            view = self._view(record)
            view["status"] = ("resolved" if view["recall_id"] in resolved
                              else "active")
            views.append(view)
        if active_only:
            views = [v for v in views if v["status"] == "active"]
        return views

    def needs_review(self) -> list:
        """Products with a serious/fatal event and no active recall."""
        recalled = {r["product_id"] for r in self.recalls(active_only=True)}
        flagged = {}
        for event in self.events():
            if (event["severity"] in ("serious", "fatal")
                    and event["product_id"] not in recalled):
                slot = flagged.setdefault(
                    event["product_id"],
                    {"product_id": event["product_id"],
                     "serious_events": 0, "fatal_events": 0})
                slot[event["severity"] + "_events"] += 1
        return [flagged[key] for key in sorted(flagged)]

    # -- AirSafety --------------------------------------------------------
    def file_flight(self, flight_id, origin, destination, band,
                    start, end, timestamp: Optional[str] = None) -> dict:
        flight_id = _text(flight_id, "flight_id")
        if any(f["flight_id"] == flight_id for f in self.flights()):
            raise ShieldError("flight already filed: %r" % flight_id)
        start_dt = _parse_time(start, "start")
        end_dt = _parse_time(end, "end")
        if end_dt <= start_dt:
            raise ShieldError("flight end must be after its start")
        data = {"flight_id": flight_id,
                "origin": _text(origin, "origin"),
                "destination": _text(destination, "destination"),
                "band": _choice(band, "band", BANDS),
                "start": start, "end": end}
        return self._view(self.store.append("flight", data, timestamp))

    def cancel_flight(self, flight_id,
                      timestamp: Optional[str] = None) -> dict:
        flight_id = _text(flight_id, "flight_id")
        match = [f for f in self.flights() if f["flight_id"] == flight_id]
        if not match:
            raise ShieldError("unknown flight: %r" % flight_id)
        if match[0]["status"] == "cancelled":
            raise ShieldError("flight already cancelled: %r" % flight_id)
        return self._view(self.store.append(
            "flight_cancelled", {"flight_id": flight_id}, timestamp))

    def flights(self, active_only: bool = False) -> list:
        cancelled = {r.data["flight_id"]
                     for r in self._of_kind("flight_cancelled")}
        views = []
        for record in self._of_kind("flight"):
            view = self._view(record)
            view["status"] = ("cancelled"
                              if view["flight_id"] in cancelled else "filed")
            views.append(view)
        if active_only:
            views = [v for v in views if v["status"] == "filed"]
        return views

    def conflicts(self) -> list:
        """Pairs of filed flights, same band, overlapping windows.

        Windows that only touch at an endpoint do not conflict.
        Routes, speeds, and separation inside a band are not modeled.
        """
        active = self.flights(active_only=True)
        out = []
        for i, first in enumerate(active):
            for second in active[i + 1:]:
                if first["band"] != second["band"]:
                    continue
                overlap_start = max(_parse_time(first["start"], "start"),
                                    _parse_time(second["start"], "start"))
                overlap_end = min(_parse_time(first["end"], "end"),
                                  _parse_time(second["end"], "end"))
                if overlap_start < overlap_end:
                    out.append({
                        "flights": [first["flight_id"],
                                    second["flight_id"]],
                        "band": first["band"],
                        "overlap_start": overlap_start.isoformat(),
                        "overlap_end": overlap_end.isoformat(),
                    })
        return out

    # -- EnvironmentKeeper ------------------------------------------------
    def record_reading(self, station, metric, value, unit, limit,
                       timestamp: Optional[str] = None) -> dict:
        data = {"station": _text(station, "station"),
                "metric": _text(metric, "metric"),
                "value": _number(value, "value"),
                "unit": _text(unit, "unit"),
                "limit": _number(limit, "limit")}
        return self._view(self.store.append("reading", data, timestamp))

    def readings(self, station: Optional[str] = None) -> list:
        views = [self._view(r) for r in self._of_kind("reading")]
        if station is not None:
            views = [v for v in views if v["station"] == station]
        return views

    def exceedances(self) -> list:
        """Readings strictly above their recorded limit, with margin."""
        out = []
        for view in self.readings():
            if view["value"] > view["limit"]:
                item = dict(view)
                item["margin"] = view["value"] - view["limit"]
                out.append(item)
        return out

    def stations(self) -> list:
        return sorted({v["station"] for v in self.readings()})
