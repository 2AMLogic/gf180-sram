# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T16:14:44Z (snapshot; compare against live labels)_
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

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1569**: Restore the Liberty freshness fixtures from their original bytes
- **#1571**: Return only the vertical bounds of macro supply straps
- **#1575**: Remove the unused LEF path from views/antenna.py
- **#1576**: Share Q-word grading between macro timing trials and OPS reports
- **#1577**: Avoid temporary sets in periphery obstacle checks
- **#1578**: Score macro top-channel risers directly from their source-block map
- **#1579**: Reuse farcell nanosecond conversion and formatting in format_ns
- **#1581**: Drop unused transistor polarity from periphery device maps
- **#1582**: Import the macro pin checker directly in LVS preparation and its unit tests
- **#1583**: Stop the column bit-line seam check at the first crossing polygon
- **#1584**: Compute strip implant extents without rescanning gate columns
- **#1585**: Share the deck loader’s source read and token check
- **#1586**: Share the column and control layout routing retry loop
- **#1587**: Index threshold yield report rows once per mint

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1393**: sim/spec: correct the delivered far-cell write-margin fixture (#1006)
- **#1591**: Import the macro pin checker directly in LVS preparation and its unit tests
- **#1600**: Share the deck loader's source read and token check
- **#1602**: Share the column and control layout routing retry loop
- **#1606**: Derive strip implant extents from the widest devices
- **#1608**: Drop unused transistor polarity from periphery device maps

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1588**: Reuse farcell nanosecond conversion and formatting in format_ns
- **#1590**: Restore Liberty freshness fixtures from their original bytes
- **#1592**: Remove the unused LEF path from views/antenna.py
- **#1593**: Return only the vertical bounds of macro supply straps
- **#1595**: Stop the column bit-line seam check at the first crossing polygon
- **#1596**: Share Q-word grading between macro timing trials and OPS reports
- **#1597**: Index threshold yield report rows once per mint
- **#1599**: Score macro top-channel risers directly from their source-block map
- **#1601**: Avoid temporary sets in periphery router obstacle checks

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy *(hermit)* *(held)*
- **#1061**: Remove the unreachable unknown-deck fallback from macro timing followups *(hermit)* *(held)*
- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(hermit)* *(held)*
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(hermit)* *(held)*
- **#1257**: Use the minted record text in tests and retire the path-based parse_record wrapper *(hermit)* *(held)*
- **#1304**: Retire the test-only sha256_of re-export in artifact storage *(hermit)* *(held)*
- **#1387**: Retire the unused --allow-prefix pass-through in commit_report.py *(hermit)* *(held)*
- **#1388**: Drop unused DEF net USE metadata from the route checker *(hermit)* *(held)*
- **#1398**: Retire the test-only write-pulse labels() helper while keeping the matrix order check *(hermit)* *(held)*
- **#1430**: Run native column DRC through the pinned deck *(hermit)* *(held)*
- **#1607**: Use corner_matrix.corner_ids for sense-amp replay validation *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 15 |
| Held, no other bucket | 1 |
| PRs awaiting review | 6 |
| Approved PRs awaiting merge | 9 |
| Curated | 4 |
| Architect / Hermit proposals | 11 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
