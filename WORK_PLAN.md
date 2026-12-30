# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T14:30:49Z (snapshot; compare against live labels)_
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

- **#1526**: Reuse the first-row index for simulation deck coverage

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1511**: Use one millivolt key for pulse-sweep and CLK-pair rows
- **#1516**: Make latch read-path analysis optional in bl_load.py
- **#1518**: Remove the unreachable missing-pin assertion in the periphery schematic generator
- **#1519**: Derive the CLK-cut LVS request from the intact request
- **#1520**: Read each signoff pin wrapper once
- **#1524**: Remove the duplicate deck citation allowlist from the Liberty checker
- **#1527**: Use selected paths directly when citing Liberty records
- **#1528**: Inline the single-use fill_area JSON renderer
- **#1531**: Use each periphery row’s widest transistor for strip clearance
- **#1542**: Reuse the rendered column slice cells when writing GDS
- **#1549**: Derive Liberty header timing prose from the shipped tables

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1558**: Reuse rendered column slices for GDS output
- **#1393**: sim/spec: correct the delivered far-cell write-margin fixture (#1006)

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1554**: Derive Liberty header timing prose from shipped tables
- **#1552**: Read each signoff pin wrapper once
- **#1551**: Use each periphery row's widest transistor for strip clearance
- **#1550**: Reuse selected Liberty record paths for citations and shared parsing
- **#1545**: Make latch read-path analysis optional in bl_load.py
- **#1543**: Remove the duplicate deck citation allowlist from the Liberty checker
- **#1540**: refactor: serialize the fill-area report in main
- **#1539**: Derive the CLK-cut LVS request from the intact request
- **#1538**: Use one millivolt corner key for pulse-sweep and CLK-pair rows

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(held)*

## Proposed (Architect / Hermit)

- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy *(operator)*
- **#1061**: Remove the unreachable unknown-deck fallback from macro timing followups *(operator)*
- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(operator)*
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(operator)*
- **#1257**: Use the minted record text in tests and retire the path-based parse_record wrapper *(operator)*
- **#1304**: Retire the test-only sha256_of re-export in artifact storage *(operator)*
- **#1387**: Retire the unused --allow-prefix pass-through in commit_report.py *(operator)*
- **#1388**: Drop unused DEF net USE metadata from the route checker *(operator)*
- **#1398**: Retire the test-only write-pulse labels() helper while keeping the matrix order check *(operator)*
- **#1430**: Run native column DRC through the pinned deck *(operator)*
- **#1555**: Keep the matching column index in Liberty reason checks
- **#1556**: Reuse capacitance record rows across Liberty input checks
- **#1557**: Drop the folded-row buffer in minimum clock pulse grading

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 12 |
| Held, no other bucket | 1 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 9 |
| Curated | 4 |
| Architect / Hermit proposals | 13 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
