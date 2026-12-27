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

## Modules in this repository

This repository also carries the six Nation Kit modules as
standalone packages, each pure Python (standard library only),
each with its own library, CLI, tests, record format, and stated
limits in its own README. The umbrella runner above is unchanged
and does not import them. The agency class map the modules are
built from is `AGENCY_CLASSES.md` in this repository root.

| Module | Core | Named capability |
|---|---|---|
| `the-ledger/` | treasury | Append-only, hash-chained, double-entry ledger; postings sum to zero, `verify` recomputes the chain from the raw JSONL file |
| `the-registry/` | records | Invention first-claim priority, disclosure registry (one record per ticker and period), census headcount and summary by locality and age band |
| `the-shield/` | safety | Product registry with adverse events, recalls, and needs-review flags; airspace conflict detection by band and time window; environmental exceedances against recorded limits |
| `the-sword/` | security | Capability inventory with candidates kept out of registered totals, MAFP candidate import with the screening caveat in each record, counts-only border summary, justice case transitions with a terminal closed state |
| `the-commons/` | infrastructure | Address routes by locality with coverage readout, grid supply/demand readout with shortfall risk, spectrum overlap detection over MHz ranges by region and licensee |
| `the-safety-net/` | welfare | Benefits payment runs that pay each due period exactly once with an on-time rate, disaster dispatch against a severity need table with unmet need, diplomacy obligations including overdue review dates |

The five modules after the-ledger were added December 27, 2026.
Each stores records one per line as JSON (JSONL) in an
append-only, hash-chained file: each record hashes the previous
record's hash into its own SHA-256 hash, there is no update or
delete operation, and current state is derived by replaying the
file. Appending and reading verify the whole chain first, so
editing, deleting, inserting, or reordering a record is detected
at the first broken sequence number. Each module README states
its limits, including what is UNVERIFIED: no module consumes a
live external feed, moves money, or operates the function it
records.

```bash
cd the-registry
python3 -m the_registry --file registry.jsonl invention record \
  --title "Demo capability filing" --inventor "Demo Inventor" \
  --description "Umbrella prototype filing"
python3 -m the_registry --file registry.jsonl verify
python3 -m unittest discover -s tests -v
```

Module test counts at addition: the-ledger 27, the-registry 12,
the-shield 9, the-sword 10, the-commons 11, the-safety-net 12.
CI runs every module suite plus the umbrella end to end test.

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
