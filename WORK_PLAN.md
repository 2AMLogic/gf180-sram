# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T04:26:14Z (snapshot; compare against live labels)_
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
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load
- **#1162**: Use one replacement rule for macro timing corner rows in merged()
- **#1169**: Share the SNM prepare-and-score path across the CLI and deck adapter
- **#1181**: Use the shared Liberty corner formatter to locate write-pulse views
- **#1182**: Reuse parsed pulse rows when Liberty selects the layout-load sweep
- **#1184**: Decode clock-pattern Q and wordline probes together
- **#1185**: Inline the signoff renderer’s default_repo_root wrapper while preserving relocation checks
- **#1186**: Check write-margin mint and store paths together in the runner test
- **#1188**: Inline the single-use bit voltage helper in ideal_word
- **#1193**: Return the whole-word trial status directly in macro timing
- **#1194**: Use the declared GF180 include paths in deck-mode requests
- **#1195**: Use one GDS input for macro LEF and antenna verification
- **#1204**: Share explicit corner serialization across simulation requests

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1189**: docs(sim): diagnose nine CLK pair failures from stored Q samples
- **#1210**: Share explicit corner serialization across simulation requests

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1180**: Simplify macro timing corner selection
- **#1196**: test: check write-margin mint and store paths together
- **#1200**: Inline bit voltage selection in ideal_word
- **#1201**: liberty: reuse parsed pulse rows when the layout-load sweep is selected
- **#1202**: Decode clock-pattern Q and wordline probes together
- **#1203**: Share SNM sweep grading between the CLI and deck adapter
- **#1206**: Use the shared Liberty corner formatter in the write-pulse bench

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
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(hermit)* *(held)*
- **#1207**: Reuse want_count for the intact macro LVS net check *(hermit)*
- **#1208**: Reuse the probed routing regions when measuring macro antenna areas *(hermit)*
- **#1209**: Read the selected CLK pair record once during Liberty validation *(hermit)*
- **#1211**: Return only the top rail row from periphery strip placement *(hermit)*
- **#1212**: Share missing-deck explanations across Liberty timing and slew records *(hermit)*
- **#1213**: Use one Monte Carlo record provenance path and retire minted_by() *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 14 |
| Held, no other bucket | 1 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 7 |
| Curated | 5 |
| Architect / Hermit proposals | 10 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
