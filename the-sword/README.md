# the-sword

Security core of the Nation Kit, as a standalone module in this
repository. Python 3.10 or later, standard library only, no
dependencies. Not advice of any kind.

Three one-job classes over one append-only, hash-chained record
file:

- `Defense`: deter, and win if deterrence fails. Capability
  inventory: name, domain (`land`, `air`, `sea`, `space`,
  `cyber`), readiness (1 concept, 2 prototype, 3 fielded,
  4 sustained), quantity, home unit, and status (`registered`
  or `candidate`). The readiness summary counts candidates
  separately and never merges them into registered totals.
  Candidate capabilities can be imported from a Mergers and
  Acquisitions For Peace JSON document with `import_pairs`:
  each pair at or above a minimum screening score contributes
  its gap concepts as candidates at readiness 2, quantity 0,
  with the screening caveat recorded in the source field. The
  document shape is validated before any record is written; a
  malformed document stores nothing.
- `Border`: know who and what crosses. Pseudonymous crossing
  log (crosser id, direction `in`/`out`, port, flag categories).
  `border_summary` exports counts only, by port, direction, and
  flag; crosser ids never appear in a summary.
- `Justice`: the law is enforced. Case tracker with case id,
  statute, assigned office, and an explicit transition table:
  `open` to `charged` or `closed`, `charged` to `closed`,
  `closed` is terminal. Each case carries its timestamped
  transition history. `backlog` lists cases not closed.

## CLI

Run from this directory without installing. Output is JSON.
Exit codes: 0 success, 1 verification failure, 2 invalid input.

```bash
python3 -m the_sword --file sword.jsonl defense register \
  --name "Squadron A" --domain air --readiness 3 \
  --quantity 24 --home-unit "1st Wing"
python3 -m the_sword --file sword.jsonl defense inventory --domain air
python3 -m the_sword --file sword.jsonl defense readiness
python3 -m the_sword --file sword.jsonl defense import-pairs \
  --json mafp-pairs.json --domain air --min-score 90
python3 -m the_sword --file sword.jsonl border log \
  --crosser P-001 --direction in --port "Port A" --flag goods
python3 -m the_sword --file sword.jsonl border summary
python3 -m the_sword --file sword.jsonl justice open \
  --case-id 2026-001 --statute "Statute 1" --office "Office A"
python3 -m the_sword --file sword.jsonl justice transition \
  --case-id 2026-001 --status charged --note indictment
python3 -m the_sword --file sword.jsonl justice backlog
python3 -m the_sword --file sword.jsonl verify
python3 -m the_sword --file sword.jsonl head
```

Installing the package (`pip install .`) provides the same
interface as the `the-sword` command.

## Library

```python
from the_sword import Sword

sword = Sword("sword.jsonl")
sword.register_capability("Squadron A", "air", 3, 24, "1st Wing")
sword.import_pairs(document, domain="air", min_score=90)
sword.readiness_summary()
sword.log_crossing("P-001", "in", "Port A", flags=["goods"])
sword.border_summary()          # counts only, no crosser ids
sword.open_case("2026-001", "Statute 1", "Office A")
sword.transition_case("2026-001", "charged", note="indictment")
sword.backlog()
sword.verify()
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
update or delete operation; a case transition is a new record,
and current state is derived by replaying the file. Appending
and reading first verify the whole chain and refuse to proceed
on a broken one. The test suite exercises the edit case against
the raw file.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

10 tests, no network access. The MAFP import test uses a
synthetic document in the published shape.

## Limits

- These registries record and track. They do not command
  forces, close borders, or try cases.
- Readiness levels are the operator's assessment, not sensor
  truth. UNVERIFIED: no capability in any record has been
  inspected by this module.
- Imported MAFP candidates are screening input from capped
  patent portfolios (default 10 recent patents per company in
  the upstream tool), not capability audits and not fielded
  inventory. The caveat travels in each candidate's source
  field, and candidates are excluded from registered totals.
- The border log is pseudonymous by design: crosser ids are
  opaque tokens supplied by the caller. Summaries export counts
  only, but the raw record file contains the tokens.
- Tamper-evident, not tamper-proof. Rewriting the whole file and
  recomputing every hash produces a chain that verifies.
  Detection requires anchoring the head hash outside the file;
  the `head` command exists for that purpose.
- No signatures or authentication. Single writer; no file
  locking. Verification is O(n) per append and read, deliberate
  at this scale.

## License

Apache-2.0, as in the repository root.
