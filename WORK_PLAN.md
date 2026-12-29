# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-29T00:42:29Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#1053**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (#1010) *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(held)*
- **#1010**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (follow-up to #1006)
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(held)*
- **#1027**: spec: state a clock period for the 256x32 macro (market finding F1 on #1009) *(held)*
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load *(held)*
- **#1104**: Liberty min_pulse_width tables state two CLK minima that fail when applied together *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#1010**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (follow-up to #1006) — open PR #1053 (held)

## In Progress

Issues currently being built (`loom:building`).

_None._

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1053**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (#1010) — closes #1010 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)* *(held)*
- **#1010**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (follow-up to #1006) *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1027**: spec: state a clock period for the 256x32 macro (market finding F1 on #1009) *(curated)* *(held)*
- **#1095**: State the measurement load of the Liberty CLK pulse-width tables *(curated)* *(held)*
- **#1097**: Track the nine CLK pair failures at the layout-derived bit-line load *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)* *(held)*
- **#1104**: Liberty min_pulse_width tables state two CLK minima that fail when applied together *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy *(hermit)* *(held)*
- **#1061**: Remove the unreachable unknown-deck fallback from macro timing followups *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 0 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 9 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
