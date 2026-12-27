# the-registry

Records core of the Nation Kit, as a standalone module in this
repository. Python 3.10 or later, standard library only, no
dependencies.

Three one-job classes over one append-only, hash-chained record
file:

- `PatentOffice`: prove who invented what first, within this log.
  Invention disclosures are timestamped records. `first_claim`
  returns the earliest record for a normalized title (lowercase,
  whitespace collapsed), by timestamp then sequence number.
- `Discloser`: public companies publish true numbers. Disclosure
  records carry a ticker, a period (`YYYY` or `YYYY-Qn`), and
  numeric metrics exactly as supplied. One record per ticker and
  period; a duplicate is rejected. `latest_disclosure` returns
  the greatest period label.
- `Census`: count every person, know where they live. Household
  records carry a locality and member counts by age band
  (`0-17`, `18-34`, `35-54`, `55-74`, `75+`). Headcount and the
  summary by locality and age band are computed from the records.
  Household ids are unique.

## CLI

Run from this directory without installing. Output is JSON.
Exit codes: 0 success, 1 verification failure or lookup with no
record, 2 invalid input.

```bash
python3 -m the_registry --file registry.jsonl invention record \
  --title "Water valve" --inventor "A. Maker" \
  --description "A valve that passes water one way."
python3 -m the_registry --file registry.jsonl invention first-claim \
  --title "water valve"
python3 -m the_registry --file registry.jsonl disclosure record \
  --ticker ACME --name "Acme Inc." --period 2026-Q2 \
  --metric revenue=1250000 --metric headcount=42
python3 -m the_registry --file registry.jsonl disclosure latest \
  --ticker ACME
python3 -m the_registry --file registry.jsonl census household \
  --id H-001 --locality Northfield --member 0-17=2 --member 35-54=2
python3 -m the_registry --file registry.jsonl census summary
python3 -m the_registry --file registry.jsonl verify
python3 -m the_registry --file registry.jsonl head
```

Installing the package (`pip install .`) provides the same
interface as the `the-registry` command.

## Library

```python
from the_registry import Registry

registry = Registry("registry.jsonl")
registry.record_invention("Water valve", "A. Maker", "One-way valve.")
registry.first_claim("water valve")     # earliest matching record
registry.record_disclosure("ACME", "Acme Inc.", "2026",
                           {"revenue": 1250000})
registry.record_household("H-001", "Northfield",
                          {"0-17": 2, "35-54": 2})
registry.headcount()                    # 4
registry.census_summary()
registry.verify()                       # chain check from raw file
```

Write methods accept an optional ISO 8601 `timestamp`; the
default is the current UTC time.

## Record format

One JSON object per line (JSONL), keys sorted: `seq`,
`timestamp`, `kind` (`invention`, `disclosure`, or `household`),
`data`, `prev_hash`, and `hash`. The hash is the SHA-256 hex
digest of the canonical JSON encoding of the record without its
`hash` field: keys sorted, separators `,` and `:`, UTF-8,
non-ASCII characters unescaped. `prev_hash` is the previous
record's hash, 64 zeros for record 0. There is no update or
delete operation. Appending and reading first verify the whole
chain and refuse to proceed on a broken one, so editing,
deleting, inserting, or reordering a record is detected at the
first broken sequence number. The test suite exercises the edit
case against the raw file.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

12 tests, no network access.

## Limits

- Tamper-evident, not tamper-proof. Rewriting the whole file and
  recomputing every hash produces a chain that verifies.
  Detection requires anchoring the head hash outside the file;
  the `head` command exists for that purpose.
- No signatures or authentication. The chain proves a record was
  not edited after the fact; it does not prove who wrote it.
- `first_claim` answers priority within this log only. It does
  not prove an invention works, is novel, or belongs to the
  claimant, and it is not a patent grant. UNVERIFIED: no live
  patent-office corroboration is performed by this module.
- `Discloser` stores what the caller supplies. It does not fetch
  filings and does not audit whether the numbers are true.
  UNVERIFIED: no external disclosure source is checked.
- `Census` counts what was recorded. It does not find people who
  were never recorded, and household records carry counts only,
  no personal data.
- Single writer. There is no file locking, so concurrent appends
  from multiple processes can interleave.
- Verification is O(n) in the number of records and runs on
  every append and read. That is deliberate at this scale.

## License

Apache-2.0, as in the repository root.
