# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T00:43:40Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#1846**: Use KLayout’s text-only clear in the macro generator
- **#1855**: Index write-bench netlist closure entries by basename once

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1831**: Share the operation-to-PWL conversion across four macro benches
- **#1835**: Name emitted clock-pattern decks from the netlist field
- **#1837**: Fold graded_arc into the grade_deck dispatcher for setup and hold sweeps
- **#1838**: Drive periphery netlisting from the generator’s schematic list
- **#1841**: Reuse the source bounds when looking up macro pin X coordinates
- **#1843**: Build the periphery route sort key from one terminal traversal
- **#1845**: Remove string parsing from the deck adapter’s static family modes
- **#1847**: Run macro supply ERC from the shared report generator
- **#1848**: Declare fixed OpenSTA absence checks with one constructor
- **#1849**: Share write-variant corner selection across pulse requests, margin requests and grading
- **#1850**: Roll up Q-word verdict counts in one pass
- **#1852**: Use one delivered LEF read for macro abstract verification
- **#1853**: Generate the mismatch overlay from one observer cell snapshot
- **#1854**: Derive metal fill keep-out neighbors from the layer stack

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1865**: Run supply ERC at the end of the shared macro report sequence
- **#1864**: refactor: netlist periphery cells in generator order
- **#1863**: Derive metal fill keep-out neighbors from the layer stack
- **#1862**: Share the constructor for fixed OpenSTA absence checks
- **#1861**: Share the operation-to-PWL conversion across four macro benches
- **#1860**: refactor(write-pulse): share write-variant corner selection

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1859**: Fold setup and hold sweep grading into grade_deck
- **#1858**: Reuse the source bounds when looking up macro pin X coordinates

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)* *(held)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)*
- **#1835**: Name emitted clock-pattern decks from the netlist field *(curated)*

## Proposed (Architect / Hermit)

- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(hermit)* *(held)*
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(hermit)* *(held)*
- **#1257**: Use the minted record text in tests and retire the path-based parse_record wrapper *(hermit)* *(held)*
- **#1304**: Retire the test-only sha256_of re-export in artifact storage *(hermit)* *(held)*
- **#1387**: Retire the unused --allow-prefix pass-through in commit_report.py *(hermit)* *(held)*
- **#1388**: Drop unused DEF net USE metadata from the route checker *(hermit)* *(held)*
- **#1398**: Retire the test-only write-pulse labels() helper while keeping the matrix order check *(hermit)* *(held)*
- **#1430**: Run native column DRC through the pinned deck *(hermit)* *(held)*
- **#1644**: Derive the host DRC scratch filename from its report basename *(hermit)* *(held)*
- **#1654**: Import array and bitcell generators by qualified name *(hermit)* *(held)*
- **#1664**: Remove the empty-sweep fallback from macro timing records *(hermit)* *(held)*
- **#1691**: Should the Liberty generator still expose liberty_corner after #690? *(hermit)* *(held)*
- **#1755**: Drop the test-only stimulus cycle from macro timing trial descriptors *(hermit)* *(held)*
- **#1842**: Retire sampling_points and check batch-only selection through write-margin staging *(hermit)* *(held)*
- **#1856**: Anchor the column seam to the emitted I/O band *(hermit)* *(held)*
- **#1866**: Reuse the streaming file digest in macro LVS and fill-area checks *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 2 |
| In Progress (`loom:building`) | 14 |
| Held, no other bucket | 1 |
| PRs awaiting review | 6 |
| Approved PRs awaiting merge | 2 |
| Curated | 5 |
| Architect / Hermit proposals | 16 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
