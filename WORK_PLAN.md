# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T23:49:06Z (snapshot; compare against live labels)_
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

- **#2259**: Declare each Liberty constraint mode and its source decks once

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#2248**: Stream Q-word rows in verdict-only simulation graders
- **#2250**: Count smoke latch crossing classes without storing them per bit-read
- **#2251**: Share the open_pdks revision lookup across write-margin verification and MC overlay generation
- **#2252**: Require a shared observer read for delivered-write population grading
- **#2254**: Count threshold reduction outcomes in one pass
- **#2255**: Remove the per-expansion move list from the periphery router
- **#2256**: Share coefficient names between observer wiring and Monte Carlo probes
- **#2258**: Precompute eligible Via1 heights for the precharge seam
- **#2260**: Select write-margin table minima without three temporary lists per row
- **#2261**: Keep only replay result lines in sense-amp unit evidence
- **#2262**: Bound static obstacle scans by the grid footprints
- **#2263**: Compute SNM rail tolerance during crossing detection
- **#2265**: Bound the macro LEF label index by declared pins

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#2270**: Select write-margin table minima without temporary lists
- **#2272**: Bound the macro LEF label index by declared pins
- **#2273**: Share coefficient names between observer wiring and Monte Carlo probes
- **#2275**: Precompute eligible Via1 heights for the precharge seam
- **#2276**: perf(sim): track output extrema during SNM crossing detection
- **#2277**: Remove the per-expansion move list from the periphery router
- **#2278**: Count smoke latch crossings without storing a class per bit-read

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#2268**: Keep only replay result lines in sense-amp unit evidence — closes #2261
- **#2269**: Share the write-margin open_pdks revision lookup — closes #2251
- **#2271**: Count threshold reduction outcomes in one pass — closes #2254
- **#2274**: fix: require a shared observer read for population grading — closes #2252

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
- **#1856**: Anchor the column seam to the emitted I/O band *(hermit)* *(held)*
- **#1911**: Drop the full report copy when archiving sense-amp load sweeps *(hermit)* *(held)*
- **#1924**: Retire the test-only clock-pattern grade_report wrapper *(hermit)* *(held)*
- **#1964**: Remove the far-cell reducer’s test-only corner override *(hermit)* *(held)*
- **#1971**: Keep one attachment count per bit-line net *(hermit)* *(held)*
- **#1972**: Stop storing wire centrelines for supply-net paths *(hermit)* *(held)*
- **#1986**: Retire the corner comparator’s test-only subset flag *(hermit)* *(held)*
- **#1995**: Make the Liberty CLI read the interface decision it cites *(hermit)* *(held)*
- **#1999**: Retire the unused slim subcommand and --slim-out from the bit-line load deriver *(hermit)* *(held)*
- **#2004**: Remove the redundant Metal2 coverage query from macro LVS cut preparation *(hermit)* *(held)*
- **#2027**: Stop periphery routing retries when the net order repeats *(hermit)* *(held)*
- **#2046**: Drop the unused design include path from record minter identity *(hermit)* *(held)*
- **#2082**: Use one capacitance entry per pin in the Liberty renderer *(hermit)* *(held)*
- **#2097**: Draw the macro array half without temporary pin labels *(hermit)* *(held)*
- **#2146**: Retire the silent skip for missing derived evidence inputs *(hermit)* *(held)*
- **#2176**: Drop the unused KLT status field from delivered write-margin results *(hermit)* *(held)*
- **#2224**: Reuse the SPICE body digest across write-margin populations *(hermit)* *(held)*
- **#2279**: Count nets inside the macro outline without retaining their names *(hermit)*
- **#2280**: Keep only timing extrema for valid Q edges *(hermit)*
- **#2281**: Draw periphery contacts directly from their grid range *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 13 |
| Held, no other bucket | 1 |
| PRs awaiting review | 7 |
| Approved PRs awaiting merge | 4 |
| Curated | 4 |
| Architect / Hermit proposals | 33 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
