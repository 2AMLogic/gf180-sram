# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T13:20:28Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against

## Important

`loom:important`; taken before unlabelled work.

- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1457**: Remove scratch JSON writes from sense-amp replay
- **#1462**: Compute the expected corner set once when checking far-cell operating widths
- **#1472**: Share the macro SPICE bias cards with the pin-capacitance generator
- **#1479**: Remove the unused FIRST_EDGE import from macro timing after #1418
- **#1485**: Skip Q-bit SPICE card construction when grading sense-latch polarity reports
- **#1489**: Accumulate the route extent without storing clipped points
- **#1492**: Reuse validated corner names in Liberty coverage
- **#1496**: Set corners once when assembling klt sim requests
- **#1498**: Read the ERC supply spec once in the connectivity ledger test
- **#1499**: Stream array schematic rows without buffering the entire sheet
- **#1500**: Derive bit-line complements and column selects in one device pass
- **#1502**: Reuse macro timing grading diagnostics in the Sources table

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1393**: sim/spec: correct the delivered far-cell write-margin fixture (#1006)
- **#1474**: Compute the expected corner set once when checking far-cell operating widths

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1476**: Remove scratch JSON writes from sense-amp replay — closes #1457
- **#1501**: Accumulate the route extent without storing clipped points — closes #1489
- **#1505**: sim: skip Q-bit card construction when grading sense-latch polarity reports — closes #1485
- **#1506**: perf: stream array schematic lines as they are generated — closes #1499
- **#1507**: test: read the ERC supply spec once in the connectivity ledger test — closes #1498
- **#1509**: refactor: set simulation corners when building requests — closes #1496
- **#1510**: Remove the unused FIRST_EDGE import from macro timing — closes #1479
- **#1512**: Reuse validated corner names in Liberty coverage — closes #1492
- **#1514**: Reuse macro timing grading diagnostics in the Sources table — closes #1502
- **#1515**: Share the macro SPICE bias cards with the pin-capacitance generator — closes #1472
- **#1521**: Derive bit-line complements and column selects in one device pass — closes #1500

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy *(hermit)* *(held)*
- **#1061**: Remove the unreachable unknown-deck fallback from macro timing followups *(hermit)* *(held)*
- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(hermit)* *(held)*
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(hermit)* *(held)*
- **#1257**: Use the minted record text in tests and retire the path-based parse_record wrapper *(hermit)* *(held)*
- **#1304**: Retire the test-only sha256_of re-export in artifact storage *(hermit)* *(held)*
- **#1387**: Retire the unused --allow-prefix pass-through in commit_report.py *(hermit)* *(held)*
- **#1388**: Drop unused DEF net USE metadata from the route checker *(hermit)* *(held)*
- **#1398**: Retire the test-only write-pulse labels() helper while keeping the matrix order check *(hermit)* *(held)*
- **#1430**: Run native column DRC through the pinned deck *(hermit)* *(held)*
- **#1485**: Skip Q-bit SPICE card construction when grading sense-latch polarity reports *(hermit)*
- **#1489**: Accumulate the route extent without storing clipped points *(hermit)*
- **#1492**: Reuse validated corner names in Liberty coverage *(hermit)*
- **#1496**: Set corners once when assembling klt sim requests *(hermit)*
- **#1498**: Read the ERC supply spec once in the connectivity ledger test *(hermit)*
- **#1499**: Stream array schematic rows without buffering the entire sheet *(hermit)*
- **#1508**: Remove the unused IMP_SPACE alias from the periphery engine *(hermit)*
- **#1511**: Use one millivolt key for pulse-sweep and CLK-pair rows *(hermit)*
- **#1513**: Reuse bus maxima when rendering pin-capacitance bit spread *(hermit)*
- **#1516**: Make latch read-path analysis optional in bl_load.py *(hermit)*
- **#1517**: Build Liberty timing tables in the shipped-entry loop *(hermit)*
- **#1518**: Remove the unreachable missing-pin assertion in the periphery schematic generator *(hermit)*
- **#1519**: Derive the CLK-cut LVS request from the intact request *(hermit)*
- **#1520**: Read each signoff pin wrapper once *(hermit)*
- **#1523**: Isolate the SNM parser test's scratch file *(hermit)*
- **#1524**: Remove the duplicate deck citation allowlist from the Liberty checker *(hermit)*
- **#1525**: Derive BL and BLB bindings once for paired SRAM slices *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 13 |
| Held, no other bucket | 1 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 11 |
| Curated | 4 |
| Architect / Hermit proposals | 27 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
