# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T03:12:18Z (snapshot; compare against live labels)_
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
- **#1148**: Share shell runner setup and launch across the three stubbed CI suites
- **#1153**: Reuse the characterization record parser for the far-cell ideal control
- **#1154**: Build write-pulse variants from the grader's existing clock map
- **#1155**: Remove grade_set_captured from FixtureGradingTest
- **#1156**: Reuse the shared PWL emitter for pin-capacitance stimulus
- **#1157**: Share the passing socket-check assertions across both scratch paths
- **#1160**: Remove the unused KLT_VERSION_FILE constant from the signoff grader
- **#1161**: Share rise and fall handling in the Liberty generator’s delay and transition rows
- **#1162**: Use one replacement rule for macro timing corner rows in merged()
- **#1164**: Index write-pulse rows during corner validation
- **#1165**: Check the Liberty checker’s shared corner_table binding and drop its unused formatter import

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1171**: Build write-pulse variants from the grader's existing clock map
- **#1172**: Remove unused signoff grader version-file constant
- **#1173**: Reuse the characterization record parser for the far-cell ideal control
- **#1174**: Share rise and fall handling in the Liberty generator's delay and transition rows
- **#1175**: Share the passing socket-check assertions across both scratch paths
- **#1176**: test(ci): share runner setup and launch across the three stubbed suites
- **#1177**: Index write-pulse rows during corner validation

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1167**: Reuse the shared PWL emitter for pin-capacitance stimulus — closes #1156
- **#1170**: test(liberty): check the checker's shared corner_table binding — closes #1165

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
- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(hermit)* *(held)*
- **#1168**: Remove the test-only corner axis exports from deck_adapter and check actual corner selection *(hermit)*
- **#1169**: Share the SNM prepare-and-score path across the CLI and deck adapter *(hermit)*
- **#1178**: Use one spacing value per fill script in the fill-area estimate *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 12 |
| Held, no other bucket | 1 |
| PRs awaiting review | 7 |
| Approved PRs awaiting merge | 2 |
| Curated | 5 |
| Architect / Hermit proposals | 6 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
