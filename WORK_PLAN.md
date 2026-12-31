# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T16:56:09Z (snapshot; compare against live labels)_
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

- **#2110**: Import route test modules by their normal Python names
- **#2116**: Render Monte Carlo control agreement and notes from one comparison
- **#2124**: Draw macro supply shapes from the rectangles that passed clearance
- **#2125**: Remove the reasons sentinel from Liberty deck grading
- **#2126**: Carry reference layer indices through the macro half-array comparison
- **#2129**: Iterate measurement windows directly in pincap.grade_corner
- **#2131**: Render the threshold control verdict once without parsing its own label
- **#2132**: Read Monte Carlo campaign claims and labels from the shared family tables
- **#2134**: Generate the OpenSTA bench from the ratified signal ports
- **#2135**: Drop the unpassed --repo-root option from farcell build, reduce and mint
- **#2136**: Compare sense-amp arm identities directly before archiving
- **#2137**: Collect unreached crossing statuses in the scalar measurement reader
- **#2139**: Check required Liberty timing tables from one grouped lookup
- **#2140**: Build the write benches’ shared Q readback request once
- **#2141**: Locate D, WEN, and Q stubs from I/O slice transforms
- **#2143**: Pass the existing deck to GradeTest.arc_corner
- **#2144**: Use one set of crossing probes for deck requests and voltage admission
- **#2145**: Use the checker filenames and graded GDS in the route record writer
- **#2148**: Drop the test-only numeric key from layout-load smoke verdict rows
- **#2149**: Reuse publication paths in the Monte Carlo mint collision check

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#2169**: Unify Liberty deck grading and preserve omission order — closes #2125
- **#2170**: Grade pin-capacitance windows directly — closes #2129
- **#2175**: refactor: check Monte Carlo IDs against the publication paths — closes #2149
- **#2179**: Compare sense-amp arm identities directly before archiving — closes #2136

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#2151**: Drop the test-only numeric key from layout-load smoke verdict rows — closes #2148
- **#2152**: Use one set of crossing probes for deck requests and voltage admission — closes #2144
- **#2154**: Derive macro bus stubs from I/O slice placements — closes #2141
- **#2155**: Read Monte Carlo campaign claims and labels from the shared family tables — closes #2132
- **#2157**: Check required Liberty tables with one grouped lookup — closes #2139
- **#2158**: Drop the unpassed --repo-root option from farcell build, reduce and mint — closes #2135
- **#2159**: Carry reference layer indices through the macro half-array comparison — closes #2126
- **#2161**: Generate the OpenSTA bench from the ratified signal ports — closes #2134
- **#2162**: Render the threshold control verdict once per corner — closes #2131
- **#2163**: Collect unreached crossing statuses in the scalar measurement reader — closes #2137
- **#2164**: Draw macro supply shapes from the rectangles that passed clearance — closes #2124
- **#2165**: Build the write benches' shared Q readback request once — closes #2140
- **#2166**: Reuse the caller's deck in macro timing arc tests — closes #2143
- **#2168**: Render Monte Carlo control agreement and notes from one comparison — closes #2116
- **#2171**: Import route test modules by their normal Python names — closes #2110

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)* *(held)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)*

## Proposed (Architect / Hermit)

Issues carrying `loom:architect` or `loom:hermit`.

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
- **#2160**: Carry threshold draw infrastructure status out of the log parser *(hermit)*
- **#2172**: Capture the access-time PEX exit status at the command *(hermit)*
- **#2173**: Consume delivered-write Monte Carlo draw IDs from the existing index *(hermit)*
- **#2174**: Reuse the shared file digest for T1 signoff pins *(hermit)*
- **#2176**: Drop the unused KLT status field from delivered write-margin results *(hermit)*
- **#2177**: Assemble the shared socket fields and sort pins once in gen_socket.py *(hermit)*
- **#2178**: Use one deck report status check in the threshold and far-cell reducers *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 20 |
| Held, no other bucket | 1 |
| PRs awaiting review | 4 |
| Approved PRs awaiting merge | 15 |
| Curated | 4 |
| Architect / Hermit proposals | 35 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
