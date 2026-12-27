# the-commons

Infrastructure core of the Nation Kit, as a standalone module in
this repository. Python 3.10 or later, standard library only, no
dependencies.

Three one-job classes over one append-only, hash-chained record
file:

- `Post`: every address is reachable. Address registry (id,
  locality, type `residential`/`business`/`po_box`/`government`/
  `other`) plus route building that groups unrouted addresses by
  locality into deterministic routes (`R-<locality-slug>`, with
  a numeric suffix when taken). Rebuilding routes only new
  addresses; an address is never routed twice. `coverage`
  reports the share of registered addresses on an active route;
  deactivated routes drop out of the numerator, never out of
  the registry.
- `Grid`: the power stays on. Generator registry (name, fuel,
  capacity MW, status `online`/`maintenance`/`offline`) plus
  load observations. `grid_readout` compares the latest recorded
  demand against committed online capacity: margin, utilization,
  and `shortfall_risk`, true when demand is at or above 90
  percent of online capacity, above capacity, or positive with
  zero online capacity. With no load recorded, demand is null
  and `demand_known` is false: unknown, not safe.
- `Spectrum`: signals do not jam each other. Allocation registry
  over numeric frequency ranges in MHz (start, end, licensee,
  purpose, region). `spectrum_overlaps` flags active allocations
  in the same region, held by different licensees, whose ranges
  overlap; ranges that only touch at an endpoint do not
  overlap. Revoked allocations are excluded.

## CLI

Run from this directory without installing. Output is JSON.
Exit codes: 0 success, 1 verification failure, 2 invalid input.

```bash
python3 -m the_commons --file commons.jsonl post register \
  --id A-1 --locality Springfield --type residential
python3 -m the_commons --file commons.jsonl post build-routes
python3 -m the_commons --file commons.jsonl post coverage
python3 -m the_commons --file commons.jsonl post deactivate \
  --route R-springfield
python3 -m the_commons --file commons.jsonl grid add-gen \
  --name Sunfield --fuel solar --capacity 120
python3 -m the_commons --file commons.jsonl grid load --demand 100
python3 -m the_commons --file commons.jsonl grid readout
python3 -m the_commons --file commons.jsonl grid set-status \
  --name Sunfield --status maintenance
python3 -m the_commons --file commons.jsonl spectrum allocate \
  --start-mhz 700 --end-mhz 720 --licensee "Carrier One" \
  --purpose mobile --region North
python3 -m the_commons --file commons.jsonl spectrum overlaps
python3 -m the_commons --file commons.jsonl spectrum revoke --id A-1
python3 -m the_commons --file commons.jsonl verify
python3 -m the_commons --file commons.jsonl head
```

Installing the package (`pip install .`) provides the same
interface as the `the-commons` command.

## Library

```python
from the_commons import Commons

commons = Commons("commons.jsonl")
commons.register_address("A-1", "Springfield", "residential")
commons.build_routes()          # one route per locality
commons.coverage()              # {"addresses": 1, "covered": 1, ...}
commons.add_generator("Sunfield", "solar", 120)
commons.record_load(100)
commons.grid_readout()          # margin 20 MW, utilization 0.833
commons.allocate_spectrum(700, 720, "Carrier One", "mobile", "North")
commons.spectrum_overlaps()
commons.verify()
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
update or delete operation; deactivating a route, changing a
generator status, or revoking an allocation is a new record,
and current state is derived by replaying the file. Appending
and reading first verify the whole chain and refuse to proceed
on a broken one. The test suite exercises the edit case against
the raw file.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

11 tests, no network access.

## Limits

- These are registries. They record and alert; they do not
  carry mail, dispatch generation, shed load, or police the
  airwaves.
- Route building groups by locality only. It does not model
  distance, vehicle capacity, or delivery order within a route.
  UNVERIFIED: no address is checked against any postal database.
- The grid readout uses the latest recorded demand only; it
  does not forecast, and capacity is nameplate MW as registered.
  UNVERIFIED: no telemetry feed is consumed.
- Spectrum overlap is exact range overlap in the same region.
  Adjacent-band interference and signal propagation are not
  modeled.
- Tamper-evident, not tamper-proof. Rewriting the whole file and
  recomputing every hash produces a chain that verifies.
  Detection requires anchoring the head hash outside the file;
  the `head` command exists for that purpose.
- No signatures or authentication. Single writer; no file
  locking. Verification is O(n) per append and read, deliberate
  at this scale.

## License

Apache-2.0, as in the repository root.
