# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T03:28:38Z (snapshot; compare against live labels)_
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

- **#1883**: Declare Liberty characterization record flags once

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1898**: Declare Liberty characterization record flags once — closes #1883

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)* *(held)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)*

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
- **#1883**: Declare Liberty characterization record flags once *(hermit)*
- **#1904**: Index only negative-control samples when accounting for Monte Carlo failures *(hermit)*
- **#1907**: Skip tokenizing discarded LEF obstruction statements *(hermit)*
- **#1910**: Tally junction geometry without storing every access terminal *(hermit)*
- **#1911**: Drop the full report copy when archiving sense-amp load sweeps *(hermit)*
- **#1915**: Keep macro placement and wiring in one coordinate frame *(hermit)*
- **#1916**: Parse each validated Liberty pin capacitance once *(hermit)*
- **#1917**: Skip the fill-area polygon union when the dummy layer is empty *(hermit)*
- **#1918**: Render characterization provenance rows from the selected records *(hermit)*
- **#1919**: Stop the macro LEF regeneration diff after 60 lines *(hermit)*
- **#1920**: Store only planar wire edges in periphery routes *(hermit)*
- **#1921**: Format Liberty group paths only for repeated attributes *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 4 |
| Architect / Hermit proposals | 27 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
