# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2027-01-01T04:03:07Z (snapshot; compare against live labels)_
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
- **#2336**: Cut a tagged release with layout renders and signoff files (Bronze requirement) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners
- **#2304**: Keep one position per expected pin in the macro socket generator
- **#2305**: Index only requested artifact candidate sizes
- **#2306**: Store both latch voltages together in the precharge polarity grader
- **#2309**: Compute threshold note bracket endpoints once
- **#2310**: Read macro LVS pins from the rendered reference stub
- **#2313**: Use the shared Metal1 helper for column bit-line stubs
- **#2314**: Reuse the graded reference error in pin-capacitance records

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#2331**: Read macro LVS pins from the rendered reference stub — closes #2310
- **#2334**: Reuse the graded reference error in pin-capacitance records — closes #2314 *(under review)*

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#2318**: Keep one macro socket position per expected pin — closes #2304
- **#2321**: Use the shared Metal1 helper for column bit-line stubs — closes #2313
- **#2325**: Compute threshold note bracket endpoints once — closes #2309
- **#2327**: Index only requested artifact candidate sizes — closes #2305
- **#2328**: Store sense-latch voltages and their differential together — closes #2306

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
- **#2224**: Reuse the SPICE body digest across write-margin populations *(hermit)*
- **#2326**: Keep only voltage extrema and latch minima in the smoke read-path table *(hermit)*
- **#2329**: Encode sense-amp archive logs one corner at a time *(hermit)*
- **#2332**: Check read counts during the clock-pulse record replay *(hermit)*
- **#2333**: Emit periphery symbol pin boxes and labels in one port traversal *(hermit)*
- **#2335**: Build access-time PEX paths from one testbench-relative prefix *(hermit)*
- **#2337**: Reuse one clock-pattern corner map for validation, units and fold output *(hermit)*
- **#2338**: Reuse the span accumulator for setup and hold envelopes *(hermit)*
- **#2339**: Build only the needed axes in explicit simulation requests *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 8 |
| Held, no other bucket | 1 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 5 |
| Curated | 4 |
| Architect / Hermit proposals | 38 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
