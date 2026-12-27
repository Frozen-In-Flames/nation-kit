"""the-sword: security core.

Three one-job classes over one append-only, hash-chained record
file (see store.py for the format and its limits):

- Defense: deter, and win if deterrence fails. Capability
  inventory with domain, readiness (1 concept, 2 prototype,
  3 fielded, 4 sustained), quantity, and home unit. Candidate
  capabilities can be imported from a Mergers and Acquisitions For
  Peace JSON document; imported candidates are screening input,
  never fielded inventory, and carry that label in the record.
- Border: know who and what crosses. Pseudonymous crossing log;
  summaries export counts only, never crosser ids.
- Justice: the law is enforced. Case tracker with an explicit
  status transition table and a timestamped history per case.

These registries record and track. They do not command forces,
close borders, or try cases. Readiness is the operator's
assessment, not sensor truth. State is derived by replaying the
record file; nothing is updated or deleted.
"""
from __future__ import annotations

from typing import Optional

from .store import EventStore, SwordError

DOMAINS = ("land", "air", "sea", "space", "cyber")
READINESS = {1: "concept", 2: "prototype", 3: "fielded", 4: "sustained"}
STATUSES = ("candidate", "registered")
DIRECTIONS = ("in", "out")
CASE_STATUSES = ("open", "charged", "closed")
# Closed is terminal. A case cannot go back to open.
TRANSITIONS = {"open": ("charged", "closed"),
               "charged": ("closed",),
               "closed": ()}
SCREENING_CAVEAT = (
    "Screening sample only: patent portfolios are capped per run "
    "(--limit, default 10 recent patents per company). Scores are "
    "screening scores from 0 to 100, not valuations and not advice. "
    "Candidates imported from this file are screening input, not "
    "fielded inventory.")




def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SwordError("%s must be a non-empty string" % field)
    return value.strip()


def _choice(value, field: str, allowed) -> str:
    value = _text(value, field).lower()
    if value not in allowed:
        raise SwordError("%s must be one of %s, got %r"
                         % (field, ", ".join(allowed), value))
    return value


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class Sword:
    """One security registry backed by one append-only JSONL file."""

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

    # -- Defense ----------------------------------------------------------
    def register_capability(self, name, domain, readiness, quantity,
                            home_unit, status="registered",
                            source="operator registration",
                            timestamp: Optional[str] = None) -> dict:
        if not _is_int(readiness) or readiness not in READINESS:
            raise SwordError(
                "readiness must be an integer 1 to 4, got %r" % (readiness,))
        if not _is_int(quantity) or quantity < 0:
            raise SwordError(
                "quantity must be a non-negative integer, got %r"
                % (quantity,))
        data = {"name": _text(name, "name"),
                "domain": _choice(domain, "domain", DOMAINS),
                "readiness": readiness,
                "readiness_label": READINESS[readiness],
                "quantity": quantity,
                "home_unit": _text(home_unit, "home_unit"),
                "status": _choice(status, "status", STATUSES),
                "source": _text(source, "source")}
        return self._view(
            self.store.append("capability", data, timestamp))

    def inventory(self, domain: Optional[str] = None,
                  status: Optional[str] = None) -> list:
        views = [self._view(r) for r in self._of_kind("capability")]
        if domain is not None:
            domain = _choice(domain, "domain", DOMAINS)
            views = [v for v in views if v["domain"] == domain]
        if status is not None:
            status = _choice(status, "status", STATUSES)
            views = [v for v in views if v["status"] == status]
        return views

    def readiness_summary(self) -> dict:
        """Counts and quantities by domain and readiness label.

        Candidates are counted separately and never merged into the
        registered totals.
        """
        summary = {}
        for view in self.inventory():
            slot = summary.setdefault(view["domain"], {
                "registered": {}, "candidate_count": 0,
                "registered_quantity": 0})
            if view["status"] == "candidate":
                slot["candidate_count"] += 1
            else:
                label = view["readiness_label"]
                slot["registered"][label] = (
                    slot["registered"].get(label, 0) + 1)
                slot["registered_quantity"] += view["quantity"]
        return summary

    def import_pairs(self, document, domain, min_score=0, limit=None,
                     timestamp: Optional[str] = None) -> list:
        """Import MAFP ranked pairs as candidate capabilities.

        Each pair at or above min_score contributes its gap concepts
        as candidates at readiness 2 (prototype), status candidate,
        source "mafp:ACQUIRER->TARGET". The document shape is
        validated first and the import fails loudly, storing
        nothing, on any drift. limit caps the number of pairs read.
        """
        domain = _choice(domain, "domain", DOMAINS)
        if not isinstance(document, dict):
            raise SwordError("MAFP document must be a JSON object")
        required = {"tool", "version", "sector", "pairs_scored",
                    "score_note", "pairs"}
        missing = required - set(document)
        if missing:
            raise SwordError("MAFP document missing fields: %s"
                             % sorted(missing))
        if document["tool"] != "Mergers and Acquisitions For Peace":
            raise SwordError("unexpected tool field: %r"
                             % (document["tool"],))
        if not isinstance(document["pairs"], list):
            raise SwordError("MAFP pairs must be a list")
        pairs = document["pairs"][:limit] if limit is not None \
            else document["pairs"]
        # Validate every pair before writing any record.
        planned = []
        for index, pair in enumerate(pairs):
            if not isinstance(pair, dict):
                raise SwordError("pair %d must be an object" % index)
            pair_missing = {"acquirer", "target", "screening_score",
                            "gap_concepts_top"} - set(pair)
            if pair_missing:
                raise SwordError("pair %d missing fields: %s"
                                 % (index, sorted(pair_missing)))
            score = pair["screening_score"]
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                raise SwordError(
                    "pair %d screening_score must be a number" % index)
            if score < min_score:
                continue
            concepts = pair["gap_concepts_top"]
            if (not isinstance(concepts, list)
                    or not all(isinstance(c, str) and c.strip()
                               for c in concepts)):
                raise SwordError(
                    "pair %d gap_concepts_top must be a list of "
                    "non-empty strings" % index)
            for concept in concepts:
                planned.append((concept.strip(), pair))
        imported = []
        for concept, pair in planned:
            imported.append(self.register_capability(
                name=concept, domain=domain, readiness=2, quantity=0,
                home_unit="unassigned", status="candidate",
                source="mafp:%s->%s (score %s). %s" % (
                    pair["acquirer"], pair["target"],
                    pair["screening_score"], SCREENING_CAVEAT),
                timestamp=timestamp))
        return imported

    # -- Border -------------------------------------------------------------
    def log_crossing(self, crosser, direction, port, flags=(),
                     timestamp: Optional[str] = None) -> dict:
        if isinstance(flags, str) or not all(
                isinstance(f, str) and f.strip() for f in flags):
            raise SwordError("flags must be a list of non-empty strings")
        data = {"crosser": _text(crosser, "crosser"),
                "direction": _choice(direction, "direction", DIRECTIONS),
                "port": _text(port, "port"),
                "flags": [f.strip().lower() for f in flags]}
        return self._view(self.store.append("crossing", data, timestamp))

    def crossings(self) -> list:
        return [self._view(r) for r in self._of_kind("crossing")]

    def border_summary(self, port: Optional[str] = None) -> dict:
        """Counts only. Crosser ids never appear in a summary."""
        summary = {"total": 0, "in": 0, "out": 0,
                   "by_port": {}, "by_flag": {}}
        for view in self.crossings():
            if port is not None and view["port"] != port:
                continue
            summary["total"] += 1
            summary[view["direction"]] += 1
            slot = summary["by_port"].setdefault(
                view["port"], {"total": 0, "in": 0, "out": 0})
            slot["total"] += 1
            slot[view["direction"]] += 1
            for flag in view["flags"]:
                summary["by_flag"][flag] = \
                    summary["by_flag"].get(flag, 0) + 1
        return summary

    def flagged(self, flag) -> list:
        flag = _text(flag, "flag").lower()
        return [v for v in self.crossings() if flag in v["flags"]]

    # -- Justice ------------------------------------------------------------
    def open_case(self, case_id, statute, office,
                  timestamp: Optional[str] = None) -> dict:
        case_id = _text(case_id, "case_id")
        if any(c["case_id"] == case_id for c in self.cases()):
            raise SwordError("case already open or recorded: %r" % case_id)
        data = {"case_id": case_id, "statute": _text(statute, "statute"),
                "office": _text(office, "office"), "status": "open"}
        return self._view(self.store.append("case", data, timestamp))

    def transition_case(self, case_id, status, note="",
                        timestamp: Optional[str] = None) -> dict:
        case_id = _text(case_id, "case_id")
        status = _choice(status, "status", CASE_STATUSES)
        match = [c for c in self.cases() if c["case_id"] == case_id]
        if not match:
            raise SwordError("unknown case: %r" % case_id)
        current = match[0]["status"]
        if status not in TRANSITIONS[current]:
            raise SwordError(
                "case %s cannot move from %s to %s; allowed: %s"
                % (case_id, current, status,
                   ", ".join(TRANSITIONS[current]) or "none (terminal)"))
        data = {"case_id": case_id, "from_status": current,
                "to_status": status, "note": note.strip()
                if isinstance(note, str) else ""}
        return self._view(
            self.store.append("case_transition", data, timestamp))

    def cases(self) -> list:
        transitions = {}
        for record in self._of_kind("case_transition"):
            transitions.setdefault(record.data["case_id"], []).append(record)
        views = []
        for record in self._of_kind("case"):
            view = self._view(record)
            history = [{"status": "open", "timestamp": record.timestamp,
                        "note": ""}]
            for step in transitions.get(view["case_id"], []):
                history.append({
                    "status": step.data["to_status"],
                    "timestamp": step.timestamp,
                    "note": step.data.get("note", "")})
                view["status"] = step.data["to_status"]
            view["history"] = history
            views.append(view)
        return views

    def backlog(self) -> list:
        """Cases not closed, oldest record first."""
        return [c for c in self.cases() if c["status"] != "closed"]
