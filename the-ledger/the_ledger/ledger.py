"""Append-only, hash-chained, double-entry ledger.

One job: the books balance, and any later edit to the record is
detectable. Each entry carries two or more postings whose amounts
sum to zero, the hash of the previous entry, and its own SHA-256
hash over a canonical JSON encoding of its contents. Entries are
stored one per line as JSON (JSONL). There is no update or delete
operation; corrections are new entries.

Amounts are integer cents. Floats are rejected so that no entry
can carry a rounding error.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Union

GENESIS_HASH = "0" * 64
_HEX = set("0123456789abcdef")
_ENTRY_KEYS = {"seq", "timestamp", "memo", "postings", "prev_hash", "hash"}


class LedgerError(ValueError):
    """Raised for invalid entries and for a broken chain."""


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_hash(value, field: str) -> str:
    if (not isinstance(value, str) or len(value) != 64
            or any(c not in _HEX for c in value)):
        raise LedgerError("%s must be 64 lowercase hex characters" % field)
    return value


def _check_timestamp(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LedgerError("timestamp must be a non-empty ISO 8601 string")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise LedgerError("timestamp is not ISO 8601: %r" % value)
    return value


@dataclass(frozen=True)
class Posting:
    """One leg of an entry: a signed amount against one account."""

    account: str
    amount_cents: int

    def __post_init__(self):
        if not isinstance(self.account, str) or not self.account.strip():
            raise LedgerError("account must be a non-empty string")
        if not _is_int(self.amount_cents):
            raise LedgerError(
                "amount_cents must be an integer, got %r" % (self.amount_cents,))
        if self.amount_cents == 0:
            raise LedgerError("amount_cents must not be zero")

    def to_dict(self) -> dict:
        return {"account": self.account, "amount_cents": self.amount_cents}


def _validate_postings(postings) -> tuple:
    postings = tuple(postings)
    if len(postings) < 2:
        raise LedgerError("an entry needs at least two postings")
    total = sum(p.amount_cents for p in postings)
    if total != 0:
        raise LedgerError(
            "postings must sum to zero, they sum to %d" % total)
    return postings


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def entry_hash(seq: int, timestamp: str, memo: str, postings,
               prev_hash: str) -> str:
    """SHA-256 over the canonical JSON of an entry without its hash."""
    payload = {
        "seq": seq,
        "timestamp": timestamp,
        "memo": memo,
        "postings": [p.to_dict() for p in postings],
        "prev_hash": prev_hash,
    }
    return hashlib.sha256(_canonical(payload)).hexdigest()


@dataclass(frozen=True)
class Entry:
    seq: int
    timestamp: str
    memo: str
    postings: tuple
    prev_hash: str
    hash: str

    def __post_init__(self):
        if not _is_int(self.seq) or self.seq < 0:
            raise LedgerError("seq must be a non-negative integer")
        _check_timestamp(self.timestamp)
        if not isinstance(self.memo, str) or not self.memo.strip():
            raise LedgerError("memo must be a non-empty string")
        object.__setattr__(self, "postings",
                           _validate_postings(self.postings))
        _check_hash(self.prev_hash, "prev_hash")
        _check_hash(self.hash, "hash")

    def computed_hash(self) -> str:
        return entry_hash(self.seq, self.timestamp, self.memo,
                          self.postings, self.prev_hash)

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "memo": self.memo,
            "postings": [p.to_dict() for p in self.postings],
            "prev_hash": self.prev_hash,
            "hash": self.hash,
        }

    @classmethod
    def from_dict(cls, data) -> "Entry":
        if not isinstance(data, dict) or set(data) != _ENTRY_KEYS:
            raise LedgerError(
                "entry must have exactly the keys %s" % sorted(_ENTRY_KEYS))
        raw = data["postings"]
        if not isinstance(raw, list):
            raise LedgerError("postings must be a list")
        postings = []
        for item in raw:
            if (not isinstance(item, dict)
                    or set(item) != {"account", "amount_cents"}):
                raise LedgerError(
                    "each posting must have exactly account and amount_cents")
            postings.append(Posting(item["account"], item["amount_cents"]))
        return cls(seq=data["seq"], timestamp=data["timestamp"],
                   memo=data["memo"], postings=tuple(postings),
                   prev_hash=data["prev_hash"], hash=data["hash"])


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    entries_checked: int
    first_bad_seq: Optional[int] = None
    reason: str = ""


PostingInput = Union[Posting, tuple, dict]


def _normalize_posting(item: PostingInput) -> Posting:
    if isinstance(item, Posting):
        return item
    if isinstance(item, dict):
        return Posting(item.get("account"), item.get("amount_cents"))
    account, amount = item
    return Posting(account, amount)


class Ledger:
    """A ledger backed by one append-only JSONL file.

    Appending and reading balances first verify the whole chain and
    refuse to proceed on a broken one, so a tampered file cannot be
    extended or reported as if it were sound. Verification is O(n)
    in the number of entries.
    """

    def __init__(self, path):
        self.path = Path(path)

    def _raw_lines(self) -> list:
        if not self.path.exists():
            return []
        return self.path.read_text(encoding="utf-8").splitlines()

    def entries(self) -> list:
        """All entries, parsed. Raises LedgerError on a malformed line."""
        out = []
        for index, line in enumerate(self._raw_lines()):
            try:
                out.append(Entry.from_dict(json.loads(line)))
            except (json.JSONDecodeError, LedgerError) as exc:
                raise LedgerError("line %d: %s" % (index, exc))
        return out

    def verify(self) -> VerificationResult:
        """Recompute the chain from the raw file.

        Checks, in order, for each line: valid JSON with exactly the
        entry keys, balanced postings, sequence number equal to the
        line index, prev_hash equal to the previous entry hash (the
        genesis hash for entry 0), and hash equal to the recomputed
        hash. The first failure is reported with its sequence number.
        Editing, deleting, inserting, or reordering any entry breaks
        at least one of these checks.
        """
        prev_hash = GENESIS_HASH
        lines = self._raw_lines()
        for index, line in enumerate(lines):
            try:
                entry = Entry.from_dict(json.loads(line))
            except (json.JSONDecodeError, LedgerError) as exc:
                return VerificationResult(False, index, index,
                                          "malformed entry: %s" % exc)
            if entry.seq != index:
                return VerificationResult(
                    False, index, index,
                    "seq is %d, expected %d" % (entry.seq, index))
            if entry.prev_hash != prev_hash:
                return VerificationResult(
                    False, index, index,
                    "prev_hash does not match the previous entry hash")
            if entry.hash != entry.computed_hash():
                return VerificationResult(
                    False, index, index,
                    "hash does not match the entry contents")
            prev_hash = entry.hash
        return VerificationResult(True, len(lines))

    def _verified_entries(self) -> list:
        result = self.verify()
        if not result.ok:
            raise LedgerError(
                "ledger chain is broken at seq %s: %s"
                % (result.first_bad_seq, result.reason))
        return self.entries()

    def append(self, memo: str, postings: Iterable[PostingInput],
               timestamp: Optional[str] = None) -> Entry:
        """Append one balanced entry and return it.

        postings items may be Posting objects, (account, cents)
        tuples, or {"account": ..., "amount_cents": ...} dicts.
        timestamp defaults to the current UTC time; pass an ISO 8601
        string to set it explicitly.
        """
        normalized = _validate_postings(
            [_normalize_posting(p) for p in postings])
        if timestamp is None:
            timestamp = datetime.now(timezone.utc).isoformat()
        existing = self._verified_entries()
        prev_hash = existing[-1].hash if existing else GENESIS_HASH
        seq = len(existing)
        entry = Entry(
            seq=seq, timestamp=timestamp, memo=memo, postings=normalized,
            prev_hash=prev_hash,
            hash=entry_hash(seq, timestamp, memo, normalized, prev_hash))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(entry.to_dict(), sort_keys=True,
                          ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return entry

    def head_hash(self) -> str:
        """Hash of the last entry, or the genesis hash when empty."""
        entries = self.entries()
        return entries[-1].hash if entries else GENESIS_HASH

    def balances(self) -> dict:
        """Net cents per account over all entries. Sums to zero."""
        totals = {}
        for entry in self._verified_entries():
            for posting in entry.postings:
                totals[posting.account] = (
                    totals.get(posting.account, 0) + posting.amount_cents)
        return totals

    def balance(self, account: str) -> int:
        return self.balances().get(account, 0)

    def __len__(self) -> int:
        return len(self._raw_lines())
