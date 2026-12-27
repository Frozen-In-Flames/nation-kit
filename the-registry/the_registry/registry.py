"""the-registry: records core.

Three one-job classes over one append-only, hash-chained record
file (see store.py for the format and its limits):

- PatentOffice: prove who invented what first, within this log.
  Invention disclosures are timestamped records; first_claim
  returns the earliest record for a normalized title.
- Discloser: public companies publish true numbers. Disclosure
  records carry a ticker, a period, and numeric metrics exactly as
  supplied by the caller. This module stores them; it does not
  fetch or audit them.
- Census: count every person, know where they live. Household
  records carry a locality and member counts by age band;
  headcount and summary are computed from the records.

State is derived by replaying the record file. Nothing is updated
or deleted; a correction is a new record, and the replay rules
below state which record wins where that matters.
"""
from __future__ import annotations

import re
from typing import Optional

from .store import EventStore, RegistryError

AGE_BANDS = ("0-17", "18-34", "35-54", "55-74", "75+")
_PERIOD = re.compile(r"^\d{4}(-Q[1-4])?$")
_TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,11}$")




def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RegistryError("%s must be a non-empty string" % field)
    return value.strip()


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def normalize_title(title: str) -> str:
    """Lowercase, collapse whitespace, strip surrounding punctuation."""
    return " ".join(_text(title, "title").lower().split()).strip(" .")


class Registry:
    """One registry backed by one append-only JSONL file."""

    def __init__(self, path):
        self.store = EventStore(path)

    # -- chain passthroughs -------------------------------------------
    def verify(self):
        return self.store.verify()

    def head_hash(self) -> str:
        return self.store.head_hash()

    def records(self) -> list:
        return self.store.verified_records()

    def _of_kind(self, kind: str) -> list:
        return [r for r in self.records() if r.kind == kind]

    # -- PatentOffice ---------------------------------------------------
    def record_invention(self, title, inventor, description,
                         timestamp: Optional[str] = None) -> dict:
        data = {
            "title": _text(title, "title"),
            "title_normalized": normalize_title(title),
            "inventor": _text(inventor, "inventor"),
            "description": _text(description, "description"),
        }
        record = self.store.append("invention", data, timestamp)
        return self._invention_view(record)

    @staticmethod
    def _invention_view(record) -> dict:
        view = dict(record.data)
        view.update(seq=record.seq, timestamp=record.timestamp,
                    hash=record.hash)
        return view

    def inventions(self) -> list:
        return [self._invention_view(r) for r in self._of_kind("invention")]

    def first_claim(self, title) -> Optional[dict]:
        """Earliest invention record for a title, or None.

        Priority is by record timestamp, then by sequence number, so
        two records with the same timestamp resolve to the one
        written first. This answers priority within this log only.
        """
        wanted = normalize_title(title)
        matches = [v for v in self.inventions()
                   if v["title_normalized"] == wanted]
        if not matches:
            return None
        return min(matches, key=lambda v: (v["timestamp"], v["seq"]))

    # -- Discloser ------------------------------------------------------
    def record_disclosure(self, ticker, name, period, metrics,
                          timestamp: Optional[str] = None) -> dict:
        ticker = _text(ticker, "ticker").upper()
        if not _TICKER.match(ticker):
            raise RegistryError("ticker has an invalid shape: %r" % ticker)
        period = _text(period, "period")
        if not _PERIOD.match(period):
            raise RegistryError(
                "period must be YYYY or YYYY-Qn, got %r" % period)
        if not isinstance(metrics, dict) or not metrics:
            raise RegistryError("metrics must be a non-empty object")
        clean = {}
        for key, value in metrics.items():
            key = _text(key, "metric name")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise RegistryError(
                    "metric %r must be a number, got %r" % (key, value))
            clean[key] = value
        for existing in self.disclosures(ticker):
            if existing["period"] == period:
                raise RegistryError(
                    "disclosure already recorded for %s %s; record a "
                    "correction under a new period label or accept the "
                    "existing record" % (ticker, period))
        data = {"ticker": ticker, "name": _text(name, "name"),
                "period": period, "metrics": clean}
        record = self.store.append("disclosure", data, timestamp)
        return self._disclosure_view(record)

    @staticmethod
    def _disclosure_view(record) -> dict:
        view = dict(record.data)
        view.update(seq=record.seq, timestamp=record.timestamp,
                    hash=record.hash)
        return view

    def disclosures(self, ticker: Optional[str] = None) -> list:
        views = [self._disclosure_view(r)
                 for r in self._of_kind("disclosure")]
        if ticker is not None:
            ticker = _text(ticker, "ticker").upper()
            views = [v for v in views if v["ticker"] == ticker]
        return views

    def latest_disclosure(self, ticker) -> Optional[dict]:
        """Disclosure with the greatest period label for a ticker."""
        views = self.disclosures(ticker)
        if not views:
            return None
        return max(views, key=lambda v: (v["period"], v["seq"]))

    # -- Census ---------------------------------------------------------
    def record_household(self, household_id, locality, members,
                         timestamp: Optional[str] = None) -> dict:
        household_id = _text(household_id, "household_id")
        if any(h["household_id"] == household_id
               for h in self.households()):
            raise RegistryError(
                "household already recorded: %r" % household_id)
        if not isinstance(members, dict) or not members:
            raise RegistryError("members must be a non-empty object")
        clean = {}
        for band, count in members.items():
            if band not in AGE_BANDS:
                raise RegistryError(
                    "unknown age band %r; bands are %s"
                    % (band, ", ".join(AGE_BANDS)))
            if not _is_int(count) or count < 0:
                raise RegistryError(
                    "member count for %s must be a non-negative "
                    "integer, got %r" % (band, count))
            clean[band] = count
        if sum(clean.values()) == 0:
            raise RegistryError("a household needs at least one member")
        data = {"household_id": household_id,
                "locality": _text(locality, "locality"),
                "members": clean}
        record = self.store.append("household", data, timestamp)
        return self._household_view(record)

    @staticmethod
    def _household_view(record) -> dict:
        view = dict(record.data)
        view["size"] = sum(record.data["members"].values())
        view.update(seq=record.seq, timestamp=record.timestamp,
                    hash=record.hash)
        return view

    def households(self) -> list:
        return [self._household_view(r) for r in self._of_kind("household")]

    def headcount(self, locality: Optional[str] = None) -> int:
        total = 0
        for household in self.households():
            if locality is None or household["locality"] == locality:
                total += household["size"]
        return total

    def census_summary(self) -> dict:
        """Households, headcount, and age bands, overall and by locality."""
        by_locality = {}
        by_band = {band: 0 for band in AGE_BANDS}
        households = self.households()
        for household in households:
            slot = by_locality.setdefault(
                household["locality"],
                {"households": 0, "headcount": 0})
            slot["households"] += 1
            slot["headcount"] += household["size"]
            for band, count in household["members"].items():
                by_band[band] += count
        return {
            "households": len(households),
            "headcount": sum(h["size"] for h in households),
            "by_age_band": by_band,
            "by_locality": by_locality,
        }
