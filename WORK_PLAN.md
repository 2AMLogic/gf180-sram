# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T22:46:52Z (snapshot; compare against live labels)_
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

- **#1763**: Share the synthetic manifest setup for artifact-store preflight probes (PR #1780)
- **#1754**: Read file type and size together when indexing artifact candidates (PR #1782)
- **#1795**: Index terminal occurrences directly in nets_by_pin (PR #1812)
- **#1800**: Use one set of headings for pin-capacitance records (PR #1814)
- **#1799**: Share one clock schedule across each delivered write-margin deck and request (PR #1815)
- **#1797**: Derive clock-pattern widths from the declared variant tags (PR #1816)
- **#1792**: Reuse the loaded macro layout during combined LEF verification (PR #1819)
- **#1779**: Keep integer columns through periphery gate-pad placement (PR #1820)
- **#1796**: Share the macro supply top-edge tolerance between GDS and LEF checks (PR #1825)
- **#1801**: Construct far-cell timeouts directly in the shared deck builders (PR #1826)
- **#1817**: Reuse one measurement list for the main, empty and solo KLT requests (PR #1828)
- **#1824**: Select macro smoke reads directly in read_ops and retire is_read (PR #1829)
- **#1821**: Remove the fixed indent argument from Liberty timing rendering (PR #1830)
- **#1823**: Compare Liberty regenerations one file at a time (PR #1832)
- **#1805**: Buffer wrapped LEF statements and split only the leading keyword (PR #1833)
- **#1804**: Build the macro LVS leaf-call matcher once per rewrite (PR #1834)
- **#1805**: Buffer wrapped LEF statements and split only the leading keyword (PR #1833)
- **#1817**: Reuse one measurement list for the main, empty and solo KLT requests (PR #1828)
- **#1821**: Remove the fixed indent argument from Liberty timing rendering (PR #1830)
- **#1823**: Compare Liberty regenerations one file at a time (PR #1832)
- **#1824**: Select macro smoke reads directly in read_ops and retire is_read (PR #1829)
- **#1827**: Reuse the observer sample index for Monte Carlo readback (PR #1836)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1836**: Reuse the observer float index for Monte Carlo readback
- **#1834**: Compile the macro LVS leaf-call matcher once per rewrite
- **#1833**: Buffer wrapped LEF statements and split only the leading keyword
- **#1832**: Compare Liberty regenerations one file at a time
- **#1830**: Remove the fixed indent argument from Liberty timing rendering
- **#1826**: Construct far-cell deck requests with their timeout

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1829**: Select macro smoke reads directly in read_ops and retire is_read
- **#1828**: Reuse one measurement list for the main, empty and solo KLT requests
- **#1825**: refactor: share the supply strap tolerance across macro pin checks
- **#1820**: Use grid columns directly for periphery gate pads
- **#1819**: fix: reuse the measured GDS layout for macro LEF checks
- **#1816**: Derive clock-pattern widths from the declared variant tags
- **#1815**: refactor: share one clock schedule per write-margin variant
- **#1814**: Use one set of headings for pin-capacitance records
- **#1812**: Index route nets directly for each macro pin terminal
- **#1782**: Index artifact candidates with one metadata lookup
- **#1780**: Share the synthetic manifest setup for artifact-store preflight probes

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
- **#1831**: Share the operation-to-PWL conversion across four macro benches *(hermit)*
- **#1835**: Name emitted clock-pattern decks from the netlist field *(hermit)*
- **#1837**: Fold graded_arc into the grade_deck dispatcher for setup and hold sweeps *(hermit)*
- **#1838**: Drive periphery netlisting from the generator’s schematic list *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 17 |
| Held, no other bucket | 1 |
| PRs awaiting review | 6 |
| Approved PRs awaiting merge | 11 |
| Curated | 4 |
| Architect / Hermit proposals | 17 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
