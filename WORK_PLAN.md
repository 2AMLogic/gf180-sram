# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T12:17:24Z (snapshot; compare against live labels)_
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

- **#1458**: Keep antenna pin probes with their routing-layer region
- **#1472**: Share the macro SPICE bias cards with the pin-capacitance generator
- **#1478**: Use vdd_fraction directly for CLK and retire the single-use half_vdd wrapper
- **#1479**: Remove the unused FIRST_EDGE import from macro timing after #1418
- **#1480**: Read each macro timing report’s netlist identity once

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1439**: Use direct terminal lookups for bit-line diffusion geometry
- **#1448**: Validate each Liberty capacitance header once
- **#1452**: Drop unused unit labels from far-cell result key lists
- **#1453**: Use dictionary key views for the macro report field union
- **#1454**: Reuse the stored write-margin record ID for the delta
- **#1455**: Fold macro timing sweeps without rewalking the sorted offsets
- **#1457**: Remove scratch JSON writes from sense-amp replay
- **#1459**: Share the in-cycle crossing formatter in macro smoke probes
- **#1461**: Reuse the periphery router’s immutable terminal sets
- **#1462**: Compute the expected corner set once when checking far-cell operating widths
- **#1463**: Use census mode for bit-line net discovery

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1468**: refactor: validate each Liberty capacitance header once
- **#1469**: Reuse the stored write-margin record ID for the delta
- **#1471**: refactor: fold macro timing sweeps in one traversal
- **#1474**: Compute the expected corner set once when checking far-cell operating widths
- **#1475**: refactor: share the in-cycle crossing formatter in macro smoke probes
- **#1476**: Remove scratch JSON writes from sense-amp replay
- **#1477**: refactor: reuse the periphery router's immutable terminal sets
- **#1482**: refactor: use census mode for bit-line net discovery

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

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
- **#1481**: Remove SPICE card construction from clock-pattern grading *(hermit)*
- **#1483**: Use one OpenSTA Tcl formatter for setup and hold constraints *(hermit)*
- **#1484**: Simplify signoff voltage and time formatters with bound str.format methods *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 5 |
| In Progress (`loom:building`) | 12 |
| Held, no other bucket | 1 |
| PRs awaiting review | 8 |
| Approved PRs awaiting merge | 0 |
| Curated | 4 |
| Architect / Hermit proposals | 13 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
