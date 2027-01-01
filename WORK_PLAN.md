# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2027-01-01T11:32:38Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#2401**: Grade nominal write-margin corners as each variant report is read *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against

## Important

`loom:important`; taken before unlabelled work.

- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(held)*
- **#2336**: Cut a tagged release with layout renders and signoff files (Bronze requirement) *(held)*
- **#2442**: Remove copied WEN brackets from Liberty fault fixtures
- **#2455**: Use one rule for reading minimum clock widths from sweep records
- **#2456**: Replace the six dated status sections in views/README.md with one current-state table
- **#2463**: Stop the signoff reports from saying a retired script ran the corner sweeps
- **#2466**: Use one rule for the last CLK-to-Q crossing in Liberty tests
- **#2467**: Shorten the finished deck-mode migration history in sim/README.md and drop its claim that minting is future work
- **#2468**: Use the measured D brackets in Liberty setup and hold tests
- **#2470**: Correct layout/README.md, which still says the macro has no LEF, Liberty views or routing
- **#2476**: Stop copying whole Monte Carlo records, with their outdated status text, into the characterization report *(held)*
- **#2480**: Correct sim/pex/README.md, which still says klt pex silently passes the SNM testbenches

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#2333**: Emit periphery symbol pin boxes and labels in one port traversal
- **#2359**: Grade nominal write-margin corners as each variant report is read
- **#2407**: Avoid repeated Python startup in Liberty record tests
- **#2418**: Keep only diagnostics for uncollected macro timing corners
- **#2442**: Remove copied WEN brackets from Liberty fault fixtures
- **#2449**: Remove temporary JSON files and path cleanup from macro timing GradeTest
- **#2455**: Use one rule for reading minimum clock widths from sweep records
- **#2456**: Replace the six dated status sections in views/README.md with one current-state table
- **#2460**: Check each malformed Liberty pulse record once through the CLI
- **#2462**: Use one fixture-directory search for the Python and shell dispatch tests
- **#2463**: Stop the signoff reports from saying a retired script ran the corner sweeps
- **#2464**: Call writepulse.main directly in Grade.assert_refused
- **#2466**: Use one rule for the last CLK-to-Q crossing in Liberty tests
- **#2467**: Shorten the finished deck-mode migration history in sim/README.md and drop its claim that minting is future work
- **#2468**: Use the measured D brackets in Liberty setup and hold tests
- **#2470**: Correct layout/README.md, which still says the macro has no LEF, Liberty views or routing
- **#2478**: Remove the extra copy and recount of far-cell Monte Carlo draws when joining blocks
- **#2480**: Correct sim/pex/README.md, which still says klt pex silently passes the SNM testbenches

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#2482**: Correct layout/README.md's limits: the macro has a LEF, Liberty views, a routed instance and a native DRC run
- **#2483**: docs(views): replace the six dated status sections with one current-state table
- **#2484**: Call writepulse.main directly in Grade.assert_refused
- **#2485**: Check each malformed Liberty pulse record once through the CLI
- **#2486**: test(ci): use one fixture-directory search for the Python and shell dispatch suites
- **#2487**: Shorten the finished deck-mode migration history in sim/README.md

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#2380**: Emit periphery symbol pin boxes and labels in one port traversal — closes #2333
- **#2401**: Grade nominal write-margin corners as each variant report is read — closes #2359 *(held: champion merge-risk hold)*
- **#2444**: Keep only diagnostics for uncollected macro timing corners — closes #2418
- **#2451**: Run the Liberty record mutations in the suite's own interpreter — closes #2407

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*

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
- **#2341**: Write Monte Carlo requests directly into the temporary stage *(hermit)* *(held)*
- **#2363**: Use the expected Q word for per-bit D and WEN timing checks *(hermit)* *(held)*
- **#2367**: Retire the LEF abstract of the superseded 256 x 32 array tiling *(hermit)* *(held)*
- **#2409**: Drop the klt URI-scheme probe that no released klt can fail *(hermit)* *(held)*
- **#2419**: Remove the 20 fF clock-pair decks that the layout-load runs replaced *(hermit)* *(held)*
- **#2427**: Refuse off-grid Monte Carlo corners before simulation instead of at minting *(hermit)* *(held)*
- **#2430**: Let klt write the macro LEF's antenna areas and retire the add_to_lef step *(hermit)* *(held)*
- **#2431**: Retire the sense-latch precharge script now that its comparison is finished *(hermit)* *(held)*
- **#2432**: Retire the sense-amp load sweep script now that its comparison is finished *(hermit)* *(held)*
- **#2440**: Freeze the macro fill-area report and retire the script that measured it *(hermit)* *(held)*
- **#2452**: Freeze the 64 x 128 array reports and retire the hour-long step that re-mints them *(hermit)* *(held)*
- **#2454**: Replace the unchecked-receipt-table warning with one test *(hermit)* *(held)*
- **#2457**: Retire this repo's patched copy of Loom's bash command guard and its nine test suites *(hermit)* *(held)*
- **#2458**: Skip the continuation buffer for single-line LEF statements *(hermit)*
- **#2459**: Retire the far-cell write-margin script now that its one run is finished *(hermit)* *(held)*
- **#2465**: Stop pinning the simulation deck adapter as T1 signoff evidence *(hermit)* *(held)*
- **#2469**: Retire the macro smoke read-path grader now that #869 is fixed *(hermit)* *(held)*
- **#2471**: Stop re-measuring the macro-to-neighbour clearance on every routing run *(hermit)* *(held)*
- **#2472**: Scan the fleet output tree once per write-margin reduction *(hermit)* *(held)*
- **#2473**: Stop saving two copies of each KLT write-margin report *(hermit)* *(held)*
- **#2474**: Freeze the 256 x 32 array reports and stop generate.sh from overwriting them *(hermit)* *(held)*
- **#2475**: Build the write-margin measurement list once per Monte Carlo population *(hermit)*
- **#2476**: Stop copying whole Monte Carlo records, with their outdated status text, into the characterization report *(hermit)* *(held)*
- **#2477**: Refuse mismatch campaigns that do not record how their points were selected *(hermit)* *(held)*
- **#2479**: Regenerate the periphery netlists with standard xschem and retire the xschemrc.lvs workaround *(hermit)* *(held)*
- **#2481**: Build Q crossing names and thresholds once per macro timing deck *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 13 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 19 |
| Held, no other bucket | 1 |
| PRs awaiting review | 6 |
| Approved PRs awaiting merge | 4 |
| Curated | 3 |
| Architect / Hermit proposals | 56 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
