# Nation Kit: Federal Agencies as Classes

Starting-a-new-nation starter kit. Each federal agency is modeled as a class
with ONE job (not everything it claims to do, just its core function).
Each class's methods are actual working tools. Agencies with overlapping
machinery are centralized into single builds.

Every build ships the full pattern: repo + engine + CLI + tests + release.

## Build 1: the-ledger (Treasury core)

- `Treasury` - one job: the books balance. Every public dollar in and out is
  recorded. Tool: double-entry public ledger.
- `TaxCollector` (IRS) - one job: revenue comes in. Tool: tax calculator and
  filer.
- `SpendingPublisher` - one job: anyone can see where the money went.
  Tool: spending feed (USAspending pattern; partially built in
  sp500-corporate-stack/live_data.py).
- `Mint` (Federal Reserve) - one job: the currency holds its value.
  Tool: money-supply and price tracker.

## Build 2: the-registry (record-keeping core)

- `PatentOffice` (USPTO) - one job: prove who invented what first.
  Tool: invention timestamp log (BUILT: patent-portfolio-apis).
- `Discloser` (SEC) - one job: public companies publish true numbers.
  Tool: disclosure registry (EDGAR pull pattern built in
  sp500-corporate-stack/live_data.py).
- `Census` - one job: count every person, know where they live.
  Tool: population registry.

## Build 3: the-shield (safety core)

- `FoodDrugSafety` (FDA) - one job: nothing sold kills people.
  Tool: product safety registry + recall tracker.
- `AirSafety` (FAA) - one job: aircraft stay separated.
  Tool: airspace and flight registry.
- `EnvironmentKeeper` (EPA) - one job: air and water stay within limits.
  Tool: environmental reading registry.

## Build 4: the-sword (security core)

- `Defense` (DoD) - one job: deter, and win if deterrence fails.
  Tool: capability inventory (fed by mergers-and-acquisitions-for-peace).
- `Border` (CBP) - one job: know who and what crosses.
  Tool: crossing log.
- `Justice` (DOJ/FBI) - one job: the law is enforced.
  Tool: case tracker.

## Build 5: the-commons (infrastructure core)

- `Post` (USPS) - one job: every address is reachable.
  Tool: address registry + route optimizer.
- `Grid` (Energy) - one job: the power stays on.
  Tool: grid status monitor.
- `Spectrum` (FCC) - one job: signals don't jam each other.
  Tool: spectrum allocation registry.

## Build 6: the-safety-net (welfare core)

- `Benefits` (SSA) - one job: payments go out on time.
  Tool: benefits ledger.
- `Disaster` (FEMA) - one job: show up with resources when it hits.
  Tool: resource inventory + dispatch coordinator.
- `Diplomacy` (State) - one job: talk before fighting.
  Tool: treaty and communications log.

## Already built

- `PatentOffice`: patent-portfolio-apis (TRL 8).
- `SpendingPublisher` + `Discloser` patterns: sp500-corporate-stack/live_data.py
  (TRL 7).
- `Defense` intelligence feed: mergers-and-acquisitions-for-peace (in build,
  target TRL 8).

## Rules for every build

- One job per class. If a method doesn't serve the one job, it doesn't ship.
- Live-first data with labeled fallback, same as the sp500 builds.
- Every figure labeled with source and date. Estimates never presented
  as exacts.
- No em dashes in public copy.
