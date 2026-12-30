# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T05:01:40Z (snapshot; compare against live labels)_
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

- **#1208**: Reuse the probed routing regions when measuring macro antenna areas
- **#1211**: Return only the top rail row from periphery strip placement
- **#1219**: Share read-path summaries between the smoke checker and evidence table
- **#1220**: Use one report-writing path for host-klt curated DRC
- **#1223**: Load one minimum-width table per clock-pattern generation run
- **#1228**: Require the two collected maps in Liberty coverage_report and drop empty fallbacks

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load
- **#1169**: Share the SNM prepare-and-score path across the CLI and deck adapter
- **#1186**: Check write-margin mint and store paths together in the runner test
- **#1194**: Use the declared GF180 include paths in deck-mode requests
- **#1204**: Share explicit corner serialization across simulation requests
- **#1232**: Remove unused fixture inputs from the far-cell reducer tests *(hermit)*

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1189**: docs(sim): diagnose nine CLK pair failures from stored Q samples
- **#1210**: Share explicit corner serialization across simulation requests
- **#1226**: Reuse want_count for the intact macro LVS net check
- **#1231**: Share missing-deck explanations in the Liberty generator
- **#1233**: Use one Monte Carlo record provenance path and retire minted_by()
- **#1234**: Share Monte Carlo command diagnostics and exit status
- **#1235**: Read both CLK pulse widths from one OpenSTA report
- **#1236**: views: use one pinned klt release for the Liberty report and controls
- **#1237**: Remove duplicate file reads from artifact hash tests

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1196**: test: check write-margin mint and store paths together
- **#1218**: Use the declared GF180 include paths in deck-mode requests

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
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 6 |
| In Progress (`loom:building`) | 15 |
| Held, no other bucket | 1 |
| PRs awaiting review | 9 |
| Approved PRs awaiting merge | 2 |
| Curated | 5 |
| Architect / Hermit proposals | 5 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
