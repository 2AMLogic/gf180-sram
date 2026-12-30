# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T07:29:55Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against

## Important

`loom:important`; taken before unlabelled work.

- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(held)*
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#1302**: Derive the far-cell write-trip minimum and its corner from the same row

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load
- **#1232**: Remove unused fixture inputs from the far-cell reducer tests
- **#1250**: Decode write-pulse Q and width samples once per passing corner
- **#1258**: Validate each Liberty pulse row at lookup and read its axis once per trace
- **#1262**: Inline the wl0 label lookup and fix the periphery bottom-pin endpoint at row 2
- **#1290**: Return the periphery device map directly from the shared netlist engine
- **#1292**: Emit corner evidence from the validated grading rows
- **#1293**: Remove the receipt warning’s backward heading scan
- **#1298**: Use a frequency count to report duplicate pin names
- **#1301**: Find the stable CLK minimum after the last failing grid point

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1189**: docs(sim): diagnose nine CLK pair failures from stored Q samples
- **#1281**: Inline the wl0 lookup and fix bottom pins at row 2
- **#1325**: Remove the receipt warning's backward heading scan

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1279**: Decode write-pulse Q and width samples once per passing corner — closes #1250
- **#1296**: Remove unused fixture inputs from the far-cell reducer tests — closes #1232
- **#1310**: Count pin label names once in the macro pin checker — closes #1298
- **#1317**: Emit corner evidence from validated grading rows — closes #1292
- **#1318**: Validate Liberty pulse rows at lookup and read each traced axis once — closes #1258
- **#1323**: Find the stable CLK minimum after the last failing grid point — closes #1301

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load *(curated)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)* *(held)*
- **#1302**: Derive the far-cell write-trip minimum and its corner from the same row *(curated)*

## Proposed (Architect / Hermit)

- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy *(hermit)* *(held)*
- **#1061**: Remove the unreachable unknown-deck fallback from macro timing followups *(hermit)* *(held)*
- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(hermit)* *(held)*
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(hermit)* *(held)*
- **#1257**: Use the minted record text in tests and retire the path-based parse_record wrapper *(hermit)* *(held)*
- **#1302**: Derive the far-cell write-trip minimum and its corner from the same row *(hermit)*
- **#1304**: Retire the test-only sha256_of re-export in artifact storage *(hermit)* *(held)*
- **#1306**: Use the scored coordinates to draw macro top-channel risers *(hermit)*
- **#1307**: Select clock-pattern request corners directly from the recorded pairs *(hermit)*
- **#1308**: Keep reduced Monte Carlo samples and seed labels in one batch map *(hermit)*
- **#1315**: Remove the always-true with_90 filter from the wordline RC request builder *(hermit)*
- **#1319**: Use the ratified pin order in the shared SRAM bench renderer *(hermit)*
- **#1320**: Remove the redundant staging flag from simulation unit writers *(hermit)*
- **#1321**: Reuse the shared Metal2 geometry for row-decoder trunks *(hermit)*
- **#1322**: Generate the 20 fF macro-smoke control without reading the layout load *(hermit)*
- **#1324**: Build Liberty Q delay and slew tables with one shared loop *(hermit)*
- **#1326**: Drop the redundant uniqueness check on shipped and omitted PVT IDs *(hermit)*
- **#1327**: Group threshold Monte Carlo draws by corner before emitting levels *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 11 |
| Held, no other bucket | 1 |
| PRs awaiting review | 3 |
| Approved PRs awaiting merge | 6 |
| Curated | 6 |
| Architect / Hermit proposals | 18 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
