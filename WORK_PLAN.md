# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T01:00:00Z (snapshot; compare against live labels)_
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

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1835**: Name emitted clock-pattern decks from the netlist field
- **#1841**: Reuse the source bounds when looking up macro pin X coordinates
- **#1845**: Remove string parsing from the deck adapter’s static family modes
- **#1846**: Use KLayout’s text-only clear in the macro generator
- **#1849**: Share write-variant corner selection across pulse requests, margin requests and grading
- **#1850**: Roll up Q-word verdict counts in one pass
- **#1852**: Use one delivered LEF read for macro abstract verification
- **#1853**: Generate the mismatch overlay from one observer cell snapshot
- **#1855**: Index write-bench netlist closure entries by basename once

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1858**: Reuse the source bounds when looking up macro pin X coordinates — closes #1841
- **#1860**: refactor(write-pulse): share write-variant corner selection — closes #1849
- **#1867**: refactor: store deck family modes as structured fields — closes #1845
- **#1869**: Roll up Q-word verdict counts in one pass — closes #1850
- **#1870**: Generate the mismatch overlay from one observer cell snapshot — closes #1853
- **#1874**: Compare and validate a single read of the delivered macro LEF — closes #1852
- **#1875**: perf: index write-bench netlist closure entries once — closes #1855
- **#1876**: Name generated clock-pattern decks from their request netlists — closes #1835
- **#1878**: Clear macro subtree labels with KLayout’s text mask — closes #1846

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
- **#1868**: Measure macro and neighbour geometry together in each clearance window *(hermit)*
- **#1873**: Read only the leading token for ordinary macro LVS statements *(hermit)*
- **#1877**: Merge local macro geometry only for anchor exclusion *(hermit)*
- **#1879**: Skip unused bit-line differential grading in the smoke read-path table *(hermit)*
- **#1880**: Size the first wordline driver without drawing a scratch strip *(hermit)*
- **#1881**: Reuse the fixture digest in the stale Liberty route test *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 9 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 9 |
| Curated | 5 |
| Architect / Hermit proposals | 22 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
