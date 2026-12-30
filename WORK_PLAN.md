# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T02:26:17Z (snapshot; compare against live labels)_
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

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1127**: Parse each delivered Liberty view once for timing and capacitance checks
- **#1128**: Use one CLK sweep snapshot for widths and load attribution
- **#1134**: Reuse the manifest checker’s streaming SHA-256 reader for raw evidence pins
- **#1138**: Build clock-deck load banners and cards from one file read
- **#1139**: Derive both bit-line PEX outputs from one raw report read
- **#1140**: Use one ordered sweep list per SNM CLI and adapter parity case
- **#1141**: Reuse the signoff metric lookup in corner-record comparisons
- **#1142**: Scan shared access-time records once per signoff evidence load
- **#1143**: Index layout-load smoke measurements once per corner

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1137**: Parse each shipped Liberty view once during validation
- **#1147**: Scan shared signoff records once per evidence load
- **#1149**: perf: reuse the parsed bit-line extraction for the slim report
- **#1150**: sim: reuse the signoff metric lookup in corner-record comparisons
- **#1151**: test: use one ordered sweep list per SNM CLI and adapter parity case
- **#1152**: Build clock-deck load banners and cards from one file read

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1131**: Use one CLK sweep snapshot for widths and load attribution
- **#1145**: Reuse the manifest checker's SHA-256 reader for raw evidence pins

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load *(curated)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy *(hermit)* *(held)*
- **#1061**: Remove the unreachable unknown-deck fallback from macro timing followups *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 10 |
| Held, no other bucket | 1 |
| PRs awaiting review | 6 |
| Approved PRs awaiting merge | 2 |
| Curated | 5 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
