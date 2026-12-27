"""the-commons: infrastructure core.

Three one-job classes over one append-only, hash-chained record
file (see store.py for the format and its limits):

- Post: every address is reachable. Address registry plus route
  building that groups addresses by locality, and a coverage
  readout: the share of registered addresses on an active route.
- Grid: the power stays on. Generator registry plus load
  observations. The readout compares the latest recorded demand
  against committed online capacity and flags shortfall risk.
- Spectrum: signals do not jam each other. Allocation registry
  over numeric frequency ranges (MHz) with an overlap detector
  for ranges in the same region held by different licensees.

These are registries. They record and alert; they do not carry
mail, dispatch generation, or police the airwaves. State is
derived by replaying the record file; nothing is updated or
deleted.
"""
from __future__ import annotations

import re
from typing import Optional

from .store import EventStore, CommonsError

ADDRESS_TYPES = ("residential", "business", "po_box", "government",
                 "other")
GENERATOR_STATUSES = ("online", "maintenance", "offline")
# Demand at or above this share of online capacity is flagged.
RISK_THRESHOLD = 0.9




def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CommonsError("%s must be a non-empty string" % field)
    return value.strip()


def _choice(value, field: str, allowed) -> str:
    value = _text(value, field).lower()
    if value not in allowed:
        raise CommonsError("%s must be one of %s, got %r"
                           % (field, ", ".join(allowed), value))
    return value


def _number(value, field: str):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CommonsError("%s must be a number, got %r" % (field, value))
    return value


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "route"


class Commons:
    """One infrastructure registry backed by one JSONL file."""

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

    # -- Post ---------------------------------------------------------------
    def register_address(self, address_id, locality, address_type,
                         timestamp: Optional[str] = None) -> dict:
        address_id = _text(address_id, "address_id")
        if any(a["address_id"] == address_id for a in self.addresses()):
            raise CommonsError(
                "address already registered: %r" % address_id)
        data = {"address_id": address_id,
                "locality": _text(locality, "locality"),
                "type": _choice(address_type, "type", ADDRESS_TYPES)}
        return self._view(self.store.append("address", data, timestamp))

    def addresses(self) -> list:
        return [self._view(r) for r in self._of_kind("address")]

    def build_routes(self, timestamp: Optional[str] = None) -> list:
        """One route per locality over addresses not yet routed.

        Deterministic: localities and address ids are sorted. An
        address already on a route, active or deactivated, is not
        routed again, so rebuilding after new registrations only
        routes the new addresses. Route ids are R-<locality-slug>,
        with a numeric suffix if that id is already taken.
        """
        routed = set()
        taken_ids = set()
        for route in self.routes():
            routed.update(route["address_ids"])
            taken_ids.add(route["route_id"])
        by_locality = {}
        for address in self.addresses():
            if address["address_id"] not in routed:
                by_locality.setdefault(address["locality"], []).append(
                    address["address_id"])
        built = []
        for locality in sorted(by_locality):
            base = "R-" + _slug(locality)
            route_id, suffix = base, 2
            while route_id in taken_ids:
                route_id = "%s-%d" % (base, suffix)
                suffix += 1
            taken_ids.add(route_id)
            data = {"route_id": route_id, "locality": locality,
                    "address_ids": sorted(by_locality[locality])}
            built.append(self._view(
                self.store.append("route", data, timestamp)))
        return built

    def deactivate_route(self, route_id,
                         timestamp: Optional[str] = None) -> dict:
        route_id = _text(route_id, "route_id")
        match = [r for r in self.routes() if r["route_id"] == route_id]
        if not match:
            raise CommonsError("unknown route: %r" % route_id)
        if match[0]["status"] == "inactive":
            raise CommonsError("route already inactive: %r" % route_id)
        return self._view(self.store.append(
            "route_deactivated", {"route_id": route_id}, timestamp))

    def routes(self) -> list:
        inactive = {r.data["route_id"]
                    for r in self._of_kind("route_deactivated")}
        views = []
        for record in self._of_kind("route"):
            view = self._view(record)
            view["status"] = ("inactive" if view["route_id"] in inactive
                              else "active")
            views.append(view)
        return views

    def coverage(self) -> dict:
        """Share of registered addresses on an active route."""
        total = len(self.addresses())
        covered = set()
        for route in self.routes():
            if route["status"] == "active":
                covered.update(route["address_ids"])
        return {
            "addresses": total,
            "covered": len(covered),
            "uncovered": total - len(covered),
            "coverage_ratio": (len(covered) / total) if total else 0.0,
        }

    # -- Grid -----------------------------------------------------------------
    def add_generator(self, name, fuel, capacity_mw, status="online",
                      timestamp: Optional[str] = None) -> dict:
        name = _text(name, "name")
        if any(g["name"] == name for g in self.generators()):
            raise CommonsError("generator already registered: %r" % name)
        capacity_mw = _number(capacity_mw, "capacity_mw")
        if capacity_mw <= 0:
            raise CommonsError("capacity_mw must be positive")
        data = {"name": name, "fuel": _text(fuel, "fuel"),
                "capacity_mw": capacity_mw,
                "status": _choice(status, "status", GENERATOR_STATUSES)}
        return self._view(
            self.store.append("generator", data, timestamp))

    def set_generator_status(self, name, status,
                             timestamp: Optional[str] = None) -> dict:
        name = _text(name, "name")
        status = _choice(status, "status", GENERATOR_STATUSES)
        match = [g for g in self.generators() if g["name"] == name]
        if not match:
            raise CommonsError("unknown generator: %r" % name)
        if match[0]["status"] == status:
            raise CommonsError(
                "generator %r is already %s" % (name, status))
        data = {"name": name, "status": status}
        return self._view(self.store.append(
            "generator_status", data, timestamp))

    def generators(self) -> list:
        latest = {}
        for record in self._of_kind("generator_status"):
            latest[record.data["name"]] = record.data["status"]
        views = []
        for record in self._of_kind("generator"):
            view = self._view(record)
            view["status"] = latest.get(view["name"], view["status"])
            views.append(view)
        return views

    def record_load(self, demand_mw,
                    timestamp: Optional[str] = None) -> dict:
        demand_mw = _number(demand_mw, "demand_mw")
        if demand_mw < 0:
            raise CommonsError("demand_mw must not be negative")
        return self._view(self.store.append(
            "load", {"demand_mw": demand_mw}, timestamp))

    def grid_readout(self) -> dict:
        """Latest demand against committed online capacity.

        Uses the most recently recorded load observation only; it
        does not forecast. shortfall_risk is true when demand is at
        or above 90 percent of online capacity (including demand
        above capacity, and any positive demand with zero online
        capacity). With no load recorded, demand fields are null
        and shortfall_risk is false: unknown, not safe.
        """
        online = [g for g in self.generators() if g["status"] == "online"]
        capacity = sum(g["capacity_mw"] for g in online)
        loads = self._of_kind("load")
        if not loads:
            return {"online_capacity_mw": capacity,
                    "online_generators": len(online),
                    "demand_mw": None, "margin_mw": None,
                    "utilization": None, "shortfall_risk": False,
                    "demand_known": False}
        demand = loads[-1].data["demand_mw"]
        utilization = (demand / capacity) if capacity else None
        risk = demand > 0 and (capacity == 0
                               or utilization >= RISK_THRESHOLD)
        return {"online_capacity_mw": capacity,
                "online_generators": len(online),
                "demand_mw": demand,
                "margin_mw": capacity - demand,
                "utilization": utilization,
                "shortfall_risk": risk,
                "demand_known": True}

    # -- Spectrum -------------------------------------------------------------
    def allocate_spectrum(self, start_mhz, end_mhz, licensee, purpose,
                          region, timestamp: Optional[str] = None) -> dict:
        start_mhz = _number(start_mhz, "start_mhz")
        end_mhz = _number(end_mhz, "end_mhz")
        if start_mhz < 0 or end_mhz <= start_mhz:
            raise CommonsError(
                "frequency range must satisfy 0 <= start_mhz < end_mhz")
        allocation_id = "A-%d" % (len(self._of_kind("allocation")) + 1)
        data = {"allocation_id": allocation_id,
                "start_mhz": start_mhz, "end_mhz": end_mhz,
                "licensee": _text(licensee, "licensee"),
                "purpose": _text(purpose, "purpose"),
                "region": _text(region, "region")}
        return self._view(
            self.store.append("allocation", data, timestamp))

    def revoke_allocation(self, allocation_id,
                          timestamp: Optional[str] = None) -> dict:
        allocation_id = _text(allocation_id, "allocation_id")
        match = [a for a in self.allocations()
                 if a["allocation_id"] == allocation_id]
        if not match:
            raise CommonsError("unknown allocation: %r" % allocation_id)
        if match[0]["status"] == "revoked":
            raise CommonsError(
                "allocation already revoked: %r" % allocation_id)
        return self._view(self.store.append(
            "allocation_revoked", {"allocation_id": allocation_id},
            timestamp))

    def allocations(self, active_only: bool = False) -> list:
        revoked = {r.data["allocation_id"]
                   for r in self._of_kind("allocation_revoked")}
        views = []
        for record in self._of_kind("allocation"):
            view = self._view(record)
            view["status"] = ("revoked"
                              if view["allocation_id"] in revoked
                              else "active")
            views.append(view)
        if active_only:
            views = [v for v in views if v["status"] == "active"]
        return views

    def spectrum_overlaps(self) -> list:
        """Active allocations, same region, different licensees,
        overlapping frequency ranges. Ranges that only touch at an
        endpoint do not overlap. Adjacent-band interference and
        propagation are not modeled.
        """
        active = self.allocations(active_only=True)
        out = []
        for i, first in enumerate(active):
            for second in active[i + 1:]:
                if first["region"] != second["region"]:
                    continue
                if first["licensee"] == second["licensee"]:
                    continue
                overlap_start = max(first["start_mhz"],
                                    second["start_mhz"])
                overlap_end = min(first["end_mhz"], second["end_mhz"])
                if overlap_start < overlap_end:
                    out.append({
                        "allocations": [first["allocation_id"],
                                        second["allocation_id"]],
                        "licensees": [first["licensee"],
                                      second["licensee"]],
                        "region": first["region"],
                        "overlap_start_mhz": overlap_start,
                        "overlap_end_mhz": overlap_end,
                    })
        return out
