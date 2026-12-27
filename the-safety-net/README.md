# the-safety-net

Welfare core of the Nation Kit, as a standalone module in this
repository. Python 3.10 or later, standard library only, no
dependencies.

Three one-job classes over one append-only, hash-chained record
file:

- `Benefits`: payments go out on time. Pseudonymous beneficiary
  records (id, program, amount in integer cents, schedule
  `weekly` or `monthly`, first due date). Monthly due dates
  clamp to the last day of shorter months (Jan 31, Feb 28,
  Mar 31). `run_payments(as_of)` pays every period due on or
  before `as_of` exactly once; re-running the same or an earlier
  date is a no-op. `on_time_rate(as_of, window_days)` reports
  due, paid, on-time, and unpaid counts; due but unpaid periods
  count against the rate, and with nothing due the rate is null:
  unknown, not perfect.
- `Disaster`: show up with resources when it hits. Depot stock
  by resource (`water`, `food`, `medical`, `shelter`), incident
  records with severity 1 to 5, and a dispatch coordinator.
  Need per resource comes from a severity table in planning
  units (severity 2: water 1000, food 1000, medical 100,
  shelter 100). `dispatch` allocates stock deterministically
  (resources in fixed order, depots sorted, each allocation the
  smaller of stock on hand and remaining need), decrements stock
  on the books, and reports unmet need remaining. Dispatching to
  a resolved incident is rejected.
- `Diplomacy`: talk before fighting. Treaty and communications
  log (counterparty, type, date, summary, optional review date,
  status). `obligations(as_of, within_days)` lists active
  entries whose review date falls in the window, including
  overdue ones, marked overdue with days until review, so a
  slipped commitment stays visible.

## CLI

Run from this directory without installing. Output is JSON.
Exit codes: 0 success, 1 verification failure, 2 invalid input.

```bash
python3 -m the_safety_net --file safety-net.jsonl benefits enroll \
  --id BEN-001 --program retirement --amount-cents 120000 \
  --schedule monthly --first-due 2027-01-01
python3 -m the_safety_net --file safety-net.jsonl benefits run \
  --as-of 2027-02-01
python3 -m the_safety_net --file safety-net.jsonl benefits on-time \
  --as-of 2027-02-01
python3 -m the_safety_net --file safety-net.jsonl benefits summary
python3 -m the_safety_net --file safety-net.jsonl disaster stock \
  --depot north --resource water --quantity 10000
python3 -m the_safety_net --file safety-net.jsonl disaster report \
  --type flood --locality Riverside --severity 2
python3 -m the_safety_net --file safety-net.jsonl disaster dispatch \
  --incident INC-0001
python3 -m the_safety_net --file safety-net.jsonl disaster unmet \
  --incident INC-0001
python3 -m the_safety_net --file safety-net.jsonl diplomacy log \
  --counterparty Atlantis --type treaty --date 2026-01-15 \
  --summary "Mutual recognition and trade" --review-date 2027-01-15
python3 -m the_safety_net --file safety-net.jsonl diplomacy \
  obligations --as-of 2027-01-01 --within-days 90
python3 -m the_safety_net --file safety-net.jsonl verify
python3 -m the_safety_net --file safety-net.jsonl head
```

Installing the package (`pip install .`) provides the same
interface as the `the-safety-net` command.

## Library

```python
from the_safety_net import SafetyNet

net = SafetyNet("safety-net.jsonl")
net.enroll("BEN-001", "retirement", 120000, "monthly", "2027-01-01")
net.run_payments("2027-02-01")        # pays Jan 1 and Feb 1 periods
net.run_payments("2027-02-01")        # no-op, already paid
net.on_time_rate("2027-02-01")        # {"due": 2, "on_time": 2, ...}
net.add_stock("north", "water", 10000)
incident = net.report_incident("flood", "Riverside", 2)
net.dispatch(incident["incident_id"]) # allocations + unmet_after
net.log_diplomacy("Atlantis", "treaty", "2026-01-15",
                  "Mutual recognition and trade",
                  review_date="2027-01-15")
net.obligations("2027-01-01", within_days=90)
net.verify()
```

Write methods accept an optional ISO 8601 `timestamp`; the
default is the current UTC time. Dates are ISO calendar dates
(`YYYY-MM-DD`); there are no time zones in due-date math.

## Record format

One JSON object per line (JSONL), keys sorted: `seq`,
`timestamp`, `kind`, `data`, `prev_hash`, and `hash`. The hash
is the SHA-256 hex digest of the canonical JSON encoding of the
record without its `hash` field: keys sorted, separators `,`
and `:`, UTF-8, non-ASCII characters unescaped. `prev_hash` is
the previous record's hash, 64 zeros for record 0. There is no
update or delete operation; a payment, dispatch, or incident
resolution is a new record, and current state is derived by
replaying the file. Appending and reading first verify the
whole chain and refuse to proceed on a broken one. The test
suite exercises the edit case against the raw file.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

12 tests, no network access.

## Limits

- These are ledgers, not operations. `Benefits` tracks
  payments; it does not fund programs or move money, and a
  payment record is not proof money reached anyone. UNVERIFIED:
  no payment rail is integrated. `Disaster` coordinates stock
  on the books; it does not drive trucks or own warehouses.
  `Diplomacy` keeps the log; it does not negotiate.
- Beneficiary ids are pseudonymous by design. Identity
  management and eligibility determination are separate jobs
  this module does not attempt.
- Disaster need is estimated from the severity table in
  planning units. It is triage math, labeled as such, never a
  promise of what will arrive, and the table is a planning
  assumption, not a measured requirement.
- The on-time rate measures the ledger's own discipline, not
  whether amounts are adequate.
- Amounts are integer cents in one unnamed unit. Currency and
  exchange rates are the caller's concern.
- Tamper-evident, not tamper-proof. Rewriting the whole file and
  recomputing every hash produces a chain that verifies.
  Detection requires anchoring the head hash outside the file;
  the `head` command exists for that purpose.
- No signatures or authentication. Single writer; no file
  locking. Verification is O(n) per append and read, deliberate
  at this scale.

## License

Apache-2.0, as in the repository root.
