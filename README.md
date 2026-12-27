# nation-kit

The umbrella for the Nation Kit: a thin, process level runner that
executes the six core command line interfaces against one shared
data directory, in build order, with the-ledger as the settlement
layer and the only cash book.

The six cores are the-ledger (treasury), the-registry (records),
the-shield (safety), the-sword (security), the-commons
(infrastructure), and the-safety-net (welfare). Each core remains a
separate repository with its own tests and its own stated limits.
The umbrella runner adds no shared library and changes no core
code. It invokes each core CLI as a subprocess with an absolute
`--data-dir`
path under one data root, one subdirectory per core, and owns only
the cross core rules: run order, settlement, and the Mergers and
Acquisitions For Peace feed into the-sword.

## Run

```bash
python3 nation_kit_runner.py CORES_DIR DATA_ROOT
```

CORES_DIR holds checkouts of the six cores. The demo scenario seeds
ledger revenue of 100,000 NCU, records one registry filing, one
shield product, the MAFP candidate import into the-sword, one
commons post point, and one safety net enrollment of 500 NCU, then
books the matching settlement expense in the-ledger in the same run.
The closing oracle, reproduced by the test suite, is revenue
$100,000.00 NCU, expenditure $500.00 NCU, cash $99,500.00 NCU.

The MAFP feed is prepared by `mafp_adapter.py`, a validating
normalizer over Mergers and Acquisitions For Peace JSON output. It
checks the required fields, fails loudly on drift, and attaches the
screening caveat to the file itself.

## the-ledger module

This repository also carries the first shippable Nation Kit module,
`the-ledger/`, added December 27, 2026: an append-only,
hash-chained, double-entry ledger library and CLI in pure Python
(standard library only). Each entry's postings sum to zero, each
entry hashes the previous entry's hash into its own SHA-256 hash,
and `verify` recomputes the chain from the raw JSONL file, so
editing, deleting, inserting, or reordering an entry is detected
at the first broken sequence number. The umbrella runner above is
unchanged and does not import it. Specification, record format,
and stated limits: `the-ledger/README.md`. The agency class map
the module is built from is `AGENCY_CLASSES.md` in this repository
root.

```bash
cd the-ledger
python3 -m the_ledger --file ledger.jsonl add \
  --memo "seed revenue" \
  --posting cash:100000 --posting revenue:-100000
python3 -m the_ledger --file ledger.jsonl verify
python3 -m unittest discover -s tests -v
```

## Decisions applied

The Priority 3 design note left four questions open. Two were
resolved by the mandate of November 21, 2026 and are recorded here
for later reversal. Settlement is booked at enrollment time, in the
same run that creates the obligation, keeping the umbrella write
only and never reading core files. The runner lives in its own thin
repository, this one, rather than inside the-ledger. The remaining
questions, demo dataset content beyond the prototype records and
any deeper integration, remain open by design.

## Demo

Live recorded run: https://frozen-in-flames.github.io/nation-kit/

One umbrella session across all six cores, run December 6, 2026
and committed as `demo/recorded-run.txt`: every core executes
against one shared data root, the safety-net enrollment settles
in the-ledger in the same run, and the books close at the
prototype oracle figure (cash $99,500.00 NCU). The same run's
adapter step validates and converts the shipped MAFP sample.
With the run published where a user can inspect it, this closes
the register gap: TRL 4 to TRL 7 in the Dec 6, 2026 TRL
register. (Each core's own recorded run is published in its own
repository; the umbrella grade here covers the kit running
together.)

## Honest limits

This runner is a local demonstration harness over local files. It
is not a server, not a deployment, and not an operating government.
The cores record and track; they do not operate the functions they
record, and this umbrella inherits that limit unchanged. The MAFP
import carries a screening caveat: patent portfolios are capped per
run (default 10 recent patents per company), so imported records
are screening candidates, not capability audits and not fielded
inventory. The end to end test reproduces the prototype closing
figure against real core checkouts; since December 6, 2026 it
fails, never skips and never fakes, when the six checkouts are
not present, and `mafp_adapter.py` carries its own test module
(tests/test_mafp_adapter.py).

## License

Apache-2.0.
