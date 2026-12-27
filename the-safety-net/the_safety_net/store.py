"""Append-only, hash-chained JSONL event store.

Shared record format for this module: one JSON object per line with
seq, timestamp, kind, data, prev_hash, and hash. The hash is the
SHA-256 hex digest of the canonical JSON encoding of the record
without its hash field (keys sorted, separators "," and ":",
UTF-8, non-ASCII unescaped). There is no update or delete
operation; a correction is a new record. Appending first verifies
the whole chain and refuses to extend a broken one.

Tamper-evident, not tamper-proof: rewriting the whole file and
recomputing every hash produces a chain that verifies. Detection
of that case requires anchoring the head hash outside the file.
No signatures: the chain does not prove who wrote a record.
Single writer: there is no file locking.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

GENESIS_HASH = "0" * 64
_HEX = set("0123456789abcdef")
_RECORD_KEYS = {"seq", "timestamp", "kind", "data", "prev_hash", "hash"}


class SafetyNetError(ValueError):
    """Raised for invalid records and for a broken chain."""


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_timestamp(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SafetyNetError("timestamp must be a non-empty ISO 8601 string")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise SafetyNetError("timestamp is not ISO 8601: %r" % value)
    return value


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def record_hash(seq, timestamp, kind, data, prev_hash) -> str:
    payload = {"seq": seq, "timestamp": timestamp, "kind": kind,
               "data": data, "prev_hash": prev_hash}
    return hashlib.sha256(_canonical(payload)).hexdigest()


@dataclass(frozen=True)
class Record:
    seq: int
    timestamp: str
    kind: str
    data: dict
    prev_hash: str
    hash: str

    def __post_init__(self):
        if not _is_int(self.seq) or self.seq < 0:
            raise SafetyNetError("seq must be a non-negative integer")
        check_timestamp(self.timestamp)
        if not isinstance(self.kind, str) or not self.kind.strip():
            raise SafetyNetError("kind must be a non-empty string")
        if not isinstance(self.data, dict):
            raise SafetyNetError("data must be an object")
        for field in ("prev_hash", "hash"):
            value = getattr(self, field)
            if (not isinstance(value, str) or len(value) != 64
                    or any(c not in _HEX for c in value)):
                raise SafetyNetError(
                    "%s must be 64 lowercase hex characters" % field)

    def computed_hash(self) -> str:
        return record_hash(self.seq, self.timestamp, self.kind,
                           self.data, self.prev_hash)

    def to_dict(self) -> dict:
        return {"seq": self.seq, "timestamp": self.timestamp,
                "kind": self.kind, "data": self.data,
                "prev_hash": self.prev_hash, "hash": self.hash}

    @classmethod
    def from_dict(cls, data) -> "Record":
        if not isinstance(data, dict) or set(data) != _RECORD_KEYS:
            raise SafetyNetError(
                "record must have exactly the keys %s"
                % sorted(_RECORD_KEYS))
        return cls(seq=data["seq"], timestamp=data["timestamp"],
                   kind=data["kind"], data=data["data"],
                   prev_hash=data["prev_hash"], hash=data["hash"])


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    entries_checked: int
    first_bad_seq: Optional[int] = None
    reason: str = ""


class EventStore:
    """One append-only JSONL file. Verification is O(n) per append."""

    def __init__(self, path):
        self.path = Path(path)

    def _raw_lines(self) -> list:
        if not self.path.exists():
            return []
        return self.path.read_text(encoding="utf-8").splitlines()

    def records(self) -> list:
        out = []
        for index, line in enumerate(self._raw_lines()):
            try:
                out.append(Record.from_dict(json.loads(line)))
            except (json.JSONDecodeError, SafetyNetError) as exc:
                raise SafetyNetError("line %d: %s" % (index, exc))
        return out

    def verify(self) -> VerificationResult:
        prev_hash = GENESIS_HASH
        lines = self._raw_lines()
        for index, line in enumerate(lines):
            try:
                record = Record.from_dict(json.loads(line))
            except (json.JSONDecodeError, SafetyNetError) as exc:
                return VerificationResult(False, index, index,
                                          "malformed record: %s" % exc)
            if record.seq != index:
                return VerificationResult(
                    False, index, index,
                    "seq is %d, expected %d" % (record.seq, index))
            if record.prev_hash != prev_hash:
                return VerificationResult(
                    False, index, index,
                    "prev_hash does not match the previous record hash")
            if record.hash != record.computed_hash():
                return VerificationResult(
                    False, index, index,
                    "hash does not match the record contents")
            prev_hash = record.hash
        return VerificationResult(True, len(lines))

    def verified_records(self) -> list:
        result = self.verify()
        if not result.ok:
            raise SafetyNetError(
                "record chain is broken at seq %s: %s"
                % (result.first_bad_seq, result.reason))
        return self.records()

    def append(self, kind: str, data: dict,
               timestamp: Optional[str] = None) -> Record:
        if timestamp is None:
            timestamp = now_iso()
        check_timestamp(timestamp)
        try:
            _canonical({"data": data})
        except (TypeError, ValueError) as exc:
            raise SafetyNetError("data is not JSON serializable: %s" % exc)
        existing = self.verified_records()
        prev_hash = existing[-1].hash if existing else GENESIS_HASH
        seq = len(existing)
        record = Record(
            seq=seq, timestamp=timestamp, kind=kind, data=data,
            prev_hash=prev_hash,
            hash=record_hash(seq, timestamp, kind, data, prev_hash))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record.to_dict(), sort_keys=True,
                          ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return record

    def head_hash(self) -> str:
        records = self.records()
        return records[-1].hash if records else GENESIS_HASH

    def __len__(self) -> int:
        return len(self._raw_lines())
