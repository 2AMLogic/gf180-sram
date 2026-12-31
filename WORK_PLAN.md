# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T13:15:20Z (snapshot; compare against live labels)_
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

- **#2033**: Use the scoped Layout patch in the LEF layer-enumeration test
- **#2041**: Limit receipt glob matching to the table’s literal directory
- **#2045**: Check LEF supply antenna statements before grouping signal values
- **#2047**: Reuse write-pulse grading windows by clock pair
- **#2048**: Read each column and control SPICE netlist once per build
- **#2049**: Reuse the A* distance bound across metal layers
- **#2053**: Draw the generated array half directly in the macro layout

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#2056**: Use a scoped Layout patch in the LEF layer-enumeration test — closes #2033
- **#2059**: Limit receipt glob matching to the table's literal directory — closes #2041
- **#2066**: Draw the generated array half directly in the macro layout — closes #2053
- **#2067**: Reuse write-pulse grading windows by clock pair — closes #2047
- **#2068**: Cache periphery A* distances by grid coordinate — closes #2049
- **#2073**: perf: parse each periphery netlist once per block build — closes #2048
- **#2079**: Check LEF supply antenna statements before grouping signal values — closes #2045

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
- **#2062**: Keep LEF numeric count checks only for RECT and ORIGIN *(hermit)*
- **#2064**: Pass the captured sweep text to the shared CLK pulse parser *(hermit)*
- **#2065**: Share wordline DUT port insertion between the two generators *(hermit)*
- **#2070**: Group consecutive gate straps directly in the periphery strip placer *(hermit)*
- **#2072**: Invoke the routed run-record writer directly from its test *(hermit)*
- **#2074**: Look up quoted Liberty record corners directly *(hermit)*
- **#2076**: Use one source lookup for CLK-to-Q delays and slews *(hermit)*
- **#2077**: Hoist fixed row-path risers out of the offset sweep *(hermit)*
- **#2082**: Use one capacitance entry per pin in the Liberty renderer *(hermit)*
- **#2083**: Derive grade_deck dispatch from Deck.name *(hermit)*
- **#2084**: Record common CLK pair verdicts during Liberty row parsing *(hermit)*
- **#2085**: Use path components to validate artifact manifest names *(hermit)*
- **#2086**: Tally layout-load smoke wrong bits only when printing the summary *(hermit)*
- **#2087**: Keep only the three gate voltages in the sense-latch formatter payload *(hermit)*
- **#2088**: Use the ratified pin list for macro schematic port declarations *(hermit)*
- **#2089**: Derive macro timing glitch and ambiguity counts from their diagnostics *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 7 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 7 |
| Curated | 4 |
| Architect / Hermit proposals | 41 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
