# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T22:12:19Z (snapshot; compare against live labels)_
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

- **#1796**: Share the macro supply top-edge tolerance between GDS and LEF checks

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1706**: Use one net order for macro top-channel pin lookup and routing (PR #1734)
- **#1711**: Hash the delivered-margin SPICE includes once per invocation (PR #1733)
- **#1754**: Read file type and size together when indexing artifact candidates (PR #1782)
- **#1762**: Build the fill-area repair command from parsed arguments (PR #1787)
- **#1763**: Share the synthetic manifest setup for artifact-store preflight probes (PR #1780)
- **#1772**: Remove the redundant _b wrapper from the bitcell generator (PR #1790)
- **#1779**: Keep integer columns through periphery gate-pad placement (PR #1820)
- **#1788**: Share Metal1–Metal3 GDS numbers between LEF validation and antenna extraction (PR #1806)
- **#1791**: Stop SNM bisection at floating-point convergence (PR #1810)
- **#1792**: Reuse the loaded macro layout during combined LEF verification (PR #1819)
- **#1793**: Keep PDK discovery scratch variables local to the sourced resolver (PR #1818)
- **#1794**: Inline request_specs in the sense-amp load sweep (PR #1809)
- **#1795**: Index terminal occurrences directly in nets_by_pin (PR #1812)
- **#1797**: Derive clock-pattern widths from the declared variant tags (PR #1816)
- **#1798**: Reuse scratch_file for raw baseline fixtures in evidence format tests (PR #1807)
- **#1799**: Share one clock schedule across each delivered write-margin deck and request (PR #1815)
- **#1800**: Use one set of headings for pin-capacitance records (PR #1814)
- **#1801**: Construct far-cell timeouts directly in the shared deck builders
- **#1802**: Read each evidence input pin once during signoff regeneration (PR #1808)
- **#1803**: Reuse the binding corner in the signoff aggregate and write-margin footnote (PR #1813)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1820**: Use grid columns directly for periphery gate pads
- **#1819**: fix: reuse the measured GDS layout for macro LEF checks
- **#1818**: Keep PDK discovery scratch variables local to the sourced resolver
- **#1816**: Derive clock-pattern widths from the declared variant tags
- **#1815**: refactor: share one clock schedule per write-margin variant
- **#1814**: Use one set of headings for pin-capacitance records
- **#1813**: Reuse the binding corner in the signoff aggregate and write-margin footnote
- **#1810**: perf(sim): stop SNM bisection at floating-point convergence
- **#1809**: refactor: read load-sweep corners directly from request metadata
- **#1808**: Read each evidence input pin once during signoff regeneration
- **#1806**: views: share the Metal1–Metal3 GDS numbers between LEF validation and antenna extraction

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1812**: Index route nets directly for each macro pin terminal
- **#1807**: Reuse scratch_file for raw baseline fixtures
- **#1790**: Use kdb.DBox directly in the bitcell generator
- **#1787**: Build the fill-area repair command from parsed arguments
- **#1782**: Index artifact candidates with one metadata lookup
- **#1780**: Share the synthetic manifest setup for artifact-store preflight probes
- **#1734**: Use one net order for macro top-channel pin lookup and routing
- **#1733**: Hash the delivered-margin SPICE includes once per invocation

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
- **#1804**: Build the macro LVS leaf-call matcher once per rewrite *(hermit)*
- **#1805**: Buffer wrapped LEF statements and split only the leading keyword *(hermit)*
- **#1811**: Stop rereading the Liberty views for every mismatch population *(hermit)*
- **#1817**: Reuse one measurement list for the main, empty and solo KLT requests *(hermit)*
- **#1821**: Remove the fixed indent argument from Liberty timing rendering *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 20 |
| Held, no other bucket | 1 |
| PRs awaiting review | 11 |
| Approved PRs awaiting merge | 8 |
| Curated | 4 |
| Architect / Hermit proposals | 18 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
