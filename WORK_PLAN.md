# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-26T00:57:12Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views

## Important

`loom:important`; taken before unlabelled work.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(held)*
- **#1010**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (follow-up to #1006) *(held)*
- **#1014**: Measure input pin capacitance and write it into the 27 Liberty views
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(held)*
- **#1027**: spec: state a clock period for the 256x32 macro (market finding F1 on #1009) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views
- **#1044**: Share the stub-tool scaffolding among the three runner control-flow suites

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#1014**: Measure input pin capacitance and write it into the 27 Liberty views — open PR #1039 (fix in progress)

## In Progress

Issues currently being built (`loom:building`).

- **#1045**: Reuse the artifact store’s streaming SHA-256 loop in the manifest checker

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1047**: refactor: share one streaming SHA-256 reader between the artifact store and the manifest checker

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)* *(held)*
- **#1010**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (follow-up to #1006) *(curated)* *(held)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)*
- **#1014**: Measure input pin capacitance and write it into the 27 Liberty views *(curated)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1027**: spec: state a clock period for the 256x32 macro (market finding F1 on #1009) *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#1026**: Remove the --skip-lint bypass from commit_report.py, which only its tests use *(hermit)* *(held)*
- **#1029**: Retire the gen-variant generator for the finished #869 read-path diagnosis, keeping its committed files *(hermit)* *(held)*
- **#1042**: Build the sim benches' PWL source strings with one shared helper *(hermit)* *(held)*
- **#1045**: Reuse the artifact store’s streaming SHA-256 loop in the manifest checker *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 2 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 1 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 0 |
| Curated | 6 |
| Architect / Hermit proposals | 4 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
