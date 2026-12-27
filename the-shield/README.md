# the-shield

Safety core of the Nation Kit, as a standalone module in this
repository. Python 3.10 or later, standard library only, no
dependencies.

Three one-job classes over one append-only, hash-chained record
file:

- `FoodDrugSafety`: nothing sold kills people. Product registry
  (id, name, category `food`/`drug`/`device`/`other`, maker),
  adverse-event reports (`minor`/`serious`/`fatal`), and a recall
  tracker (issue, list, resolve). `needs_review` lists products
  with a serious or fatal event and no active recall.
- `AirSafety`: aircraft stay separated. Filed flights with an
  altitude band (`low` 0-10k ft, `mid` 10-25k ft, `high`
  25-60k ft) and a time window. `conflicts` flags pairs of filed
  flights in the same band with overlapping windows; windows
  that only touch at an endpoint do not conflict. Cancelled
  flights are excluded.
- `EnvironmentKeeper`: air and water stay within limits.
  Readings carry station, metric, value, unit, and the limit
  they are judged against. `exceedances` lists readings strictly
  above their recorded limit, with the margin.

## CLI

Run from this directory without installing. Output is JSON.
Exit codes: 0 success, 1 verification failure, 2 invalid input.

```bash
python3 -m the_shield --file shield.jsonl food register \
  --id P-001 --name PainAway --category drug --maker "Acme Pharma"
python3 -m the_shield --file shield.jsonl food event \
  --product P-001 --severity serious \
  --description "rash reports" --reporter "Clinic A"
python3 -m the_shield --file shield.jsonl food needs-review
python3 -m the_shield --file shield.jsonl food recall \
  --product P-001 --reason "contamination in lot 42" --scope "lot 42"
python3 -m the_shield --file shield.jsonl food resolve --recall R-1
python3 -m the_shield --file shield.jsonl air file \
  --id FL-101 --origin AAA --destination BBB --band high \
  --start 2026-10-16T08:00:00+00:00 --end 2026-10-16T10:00:00+00:00
python3 -m the_shield --file shield.jsonl air conflicts
python3 -m the_shield --file shield.jsonl env record \
  --station RIVER-1 --metric lead --value 22 --unit ppb --limit 15
python3 -m the_shield --file shield.jsonl env exceedances
python3 -m the_shield --file shield.jsonl verify
python3 -m the_shield --file shield.jsonl head
```

Installing the package (`pip install .`) provides the same
interface as the `the-shield` command.

## Library

```python
from the_shield import Shield

shield = Shield("shield.jsonl")
shield.register_product("P-001", "PainAway", "drug", "Acme Pharma")
shield.report_event("P-001", "serious", "rash reports", "Clinic A")
shield.needs_review()   # [{"product_id": "P-001", ...}]
shield.issue_recall("P-001", "contamination in lot 42", "lot 42")
shield.file_flight("FL-101", "AAA", "BBB", "high",
                   "2026-10-16T08:00:00+00:00",
                   "2026-10-16T10:00:00+00:00")
shield.conflicts()
shield.record_reading("RIVER-1", "lead", 22, "ppb", 15)
shield.exceedances()    # margin 7 over the recorded limit
shield.verify()
```

Write methods accept an optional ISO 8601 `timestamp`; the
default is the current UTC time.

## Record format

One JSON object per line (JSONL), keys sorted: `seq`,
`timestamp`, `kind`, `data`, `prev_hash`, and `hash`. The hash
is the SHA-256 hex digest of the canonical JSON encoding of the
record without its `hash` field: keys sorted, separators `,`
and `:`, UTF-8, non-ASCII characters unescaped. `prev_hash` is
the previous record's hash, 64 zeros for record 0. There is no
update or delete operation; resolving a recall or cancelling a
flight is a new record, and current state is derived by
replaying the file. Appending and reading first verify the
whole chain and refuse to proceed on a broken one. The test
suite exercises the edit case against the raw file.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

9 tests, no network access.

## Limits

- These are registries. They record and alert; they do not
  enforce. Issuing a recall record does not pull a product,
  detecting a conflict does not reroute an aircraft, and an
  exceedance does not clean up pollution.
- Conflict detection compares band and time window only. It does
  not model routes, speeds, or vertical separation inside a
  band. UNVERIFIED: no live airspace data is consumed.
- Exceedance is judged against the limit recorded with each
  reading, supplied by the caller. The module does not know the
  correct regulatory limit for any metric. UNVERIFIED: no
  sensor feed is consumed; readings are operator-entered.
- Tamper-evident, not tamper-proof. Rewriting the whole file and
  recomputing every hash produces a chain that verifies.
  Detection requires anchoring the head hash outside the file;
  the `head` command exists for that purpose.
- No signatures or authentication. The chain does not prove who
  wrote a record.
- Single writer; no file locking. Verification is O(n) per
  append and read, deliberate at this scale.

## License

Apache-2.0, as in the repository root.
