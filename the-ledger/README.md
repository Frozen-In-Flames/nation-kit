# the-ledger

Append-only, hash-chained, double-entry ledger. Python 3.10 or
later, standard library only, no dependencies.

One job: the books balance, and any later edit to the record is
detectable. Every entry carries two or more postings whose amounts
sum to zero, the hash of the previous entry, and its own SHA-256
hash. Entries are stored one per line as JSON (JSONL). There is no
update or delete operation. A correction is a new entry that
reverses the old one.

## CLI

Run from this directory without installing:

```bash
python3 -m the_ledger --file ledger.jsonl add \
  --memo "seed revenue" \
  --posting cash:100000 --posting revenue:-100000
python3 -m the_ledger --file ledger.jsonl add \
  --memo "benefit payment" \
  --posting cash:-500 --posting expense:500
python3 -m the_ledger --file ledger.jsonl list
python3 -m the_ledger --file ledger.jsonl balance
python3 -m the_ledger --file ledger.jsonl verify
python3 -m the_ledger --file ledger.jsonl head
```

Amounts are integer cents. `--posting ACCOUNT:CENTS` repeats once
per leg, and the legs of one entry must sum to zero or the entry
is rejected. `add` prints the stored entry as one JSON object.
`list` and `balance` accept `--json`. `verify` prints
`OK entries=N head=HASH` and exits 0 on a sound chain; on a broken
chain it prints `FAIL seq=N reason=TEXT` and exits 1. Invalid
input exits 2.

Installing the package (`pip install .`) provides the same
interface as the `the-ledger` command.

## Library

```python
from the_ledger import Ledger

ledger = Ledger("ledger.jsonl")
ledger.append("seed revenue", [("cash", 100000), ("revenue", -100000)])
ledger.append("benefit payment", [("cash", -500), ("expense", 500)])

ledger.verify()          # VerificationResult(ok=True, entries_checked=2)
ledger.balances()        # {"cash": 99500, "expense": 500, "revenue": -100000}
ledger.balance("cash")   # 99500
ledger.head_hash()       # hash of the last entry
```

Postings may be `Posting` objects, `(account, cents)` tuples, or
`{"account": ..., "amount_cents": ...}` dicts. `append` accepts an
optional ISO 8601 `timestamp`; the default is the current UTC time.
Appending and reading balances verify the whole chain first and
raise `LedgerError` on a broken one, so a tampered file cannot be
extended or reported as sound.

## Record format

One JSON object per line, keys sorted:

| Field | Type | Meaning |
|---|---|---|
| `seq` | integer | Position in the file, starting at 0 |
| `timestamp` | string | ISO 8601 timestamp |
| `memo` | string | Non-empty description of the entry |
| `postings` | list | Two or more `{"account", "amount_cents"}` legs summing to zero |
| `prev_hash` | string | Hash of the previous entry; 64 zeros for entry 0 |
| `hash` | string | SHA-256 of this entry, defined below |

The hash is the SHA-256 hex digest of the canonical JSON encoding
of the entry without its `hash` field: keys sorted, separators
`,` and `:`, UTF-8, non-ASCII characters unescaped.

## Verification

`verify` recomputes the chain from the raw file and checks, for
each line in order: valid JSON with exactly the six entry fields,
balanced postings, `seq` equal to the line index, `prev_hash`
equal to the previous entry hash, and `hash` equal to the
recomputed hash. The first failure is reported with its sequence
number. Editing any field, deleting an entry, inserting an entry,
or reordering entries breaks at least one check. The test suite
exercises each of those cases against the raw file.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Limits

- Tamper-evident, not tamper-proof. An attacker who rewrites the
  whole file and recomputes every hash produces a chain that
  verifies. Detection of that case requires anchoring the head
  hash somewhere the attacker cannot rewrite, for example
  publishing it after each append. The `head` command exists for
  that purpose.
- No signatures or authentication. The chain proves the record was
  not edited after the fact; it does not prove who wrote an entry.
- Single writer. There is no file locking, so concurrent appends
  from multiple processes can interleave. Run one writer, or
  serialize appends externally.
- Amounts are integer cents in one unnamed unit. Currency,
  exchange rates, and account charts are the caller's concern.
- Verification is O(n) in the number of entries and runs on every
  append and balance read. That is deliberate at this scale: the
  file is never trusted without being checked.

## License

Apache-2.0, as in the repository root.
