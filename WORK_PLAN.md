# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-21T18:30:48Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#827**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#869**: Macro read returns 1 for a stored 0 at the layout-derived bit-line load, at all 27 corners

## Important

`loom:important`; taken before unlabelled work.

- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(held)*
- **#841**: Keep fractional temperatures out of ratified corner results
- **#849**: Check the assembled macro GDS with the gf180mcuD native DRC deck
- **#851**: Measure macro read and write at a layout-derived bit-line load
- **#854**: Measure how sense-latch precharge polarity affects SRAM reads and writes
- **#855**: Route a one-macro wrapper against the macro LEF abstract
- **#856**: Measure sense-amp input offset under device mismatch
- **#861**: Decide how the macro meets the PDK's global density rules (8 native-deck density violations)
- **#867**: The macro's N-well reaches its left and right outline edges: a stock flow's row end caps land on it (112 DRC violations in the routed wrapper) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#854**: Measure how sense-latch precharge polarity affects SRAM reads and writes
- **#863**: Share one exec-capable fixture directory helper across the Python tool-stub suites
- **#870**: Build the clock-pulse grader's stub reports in the test from one scenario table

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **#835**: Qualify the full macro LVS on released klt 0.10.1
- **#838**: Characterize Q output slew for the shipped Liberty timing views
- **#840**: Measure falling-data setup and rising-data hold for SRAM writes
- **#841**: Keep fractional temperatures out of ratified corner results
- **#843**: Correct the macro smoke record’s sampled-word count
- **#849**: Check the assembled macro GDS with the gf180mcuD native DRC deck
- **#850**: Account Monte Carlo infra failures from the request's unit manifest
- **#851**: Measure macro read and write at a layout-derived bit-line load
- **#855**: Route a one-macro wrapper against the macro LEF abstract
- **#856**: Measure sense-amp input offset under device mismatch
- **#857**: Read the Liberty views with klt liberty check

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#846**: chore(layout): run the macro LVS on released klt 0.10.1
- **#859**: fix(sim): stop fractional temperatures filling ratified corner rows
- **#860**: feat(macro-timing): add arc_d_zero deck and write its D brackets into the Liberty views
- **#864**: feat(views): check Liberty timing views against the macro LEF with klt

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#827**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*
- **#852**: fix(sim): regrade macro smoke record to seven sampled words — closes #843
- **#862**: fix: account for Monte Carlo failures using the request manifest — closes #850

## Proposed

Issues carrying `loom:curated`.

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)*
- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#847**: Record a spec decision for the macro cell name (sram_256x32 vs consumer's gf180_sram_256x32) *(architect)*
- **#848**: Measure far-cell write margin on the centre-fed wordline *(architect)* *(held)*
- **#858**: Decide whether the T1 verdict of record grades the assembled macro or the array core *(architect)* *(held)*
- **#837**: Render the macro bench deck body from one function in the smoke, pulse-width and timing generators *(hermit)* *(held)*
- **#870**: Build the clock-pulse grader's stub reports in the test from one scenario table *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 9 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 3 |
| In Progress (`loom:building`) | 12 |
| Held, no other bucket | 1 |
| PRs awaiting review | 4 |
| Approved PRs awaiting merge | 3 |
| Curated | 2 |
| Architect / Hermit proposals | 5 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
