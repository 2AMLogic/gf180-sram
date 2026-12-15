# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-15T07:51:34Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#642**: chore(loom): resync installed Loom to v0.20.136 *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **#723**: Reuse one GDS list for layout regeneration and grid precheck
- **#725**: Read the socket-check verdict without a status file
- **#726**: Reuse one Tcl script for all Liberty verification corners
- **#734**: Run macro report comparison tests without parsing verify.sh
- **#737**: Import the shared macro pin checker directly in view tools
- **#742**: Reject malformed layout self-check arguments before regeneration
- **#743**: Resolve literal receipt paths directly from the tracked set
- **#744**: Share the compact extraction report policy

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#264**: feat: store new evidence bytes in the artifact store, commit manifests only *(held)*
- **#730**: fix(views): capture the socket-check status once from stdin *(held)*
- **#745**: refactor: import the macro pin checker directly in the view tools

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#642**: chore(loom): resync installed Loom to v0.20.136 *(held: champion merge-risk hold)*
- **#733**: fix(layout): check regenerated GDS against HEAD from one list — closes #723
- **#735**: refactor(views): reuse one Tcl script across OpenSTA sessions — closes #726
- **#739**: refactor: move the verify.sh report comparison to a shared script — closes #734

## Proposed

Issues carrying `loom:curated`.

- **#247**: Assemble the sram_256x32 macro GDS with pins, macro DRC and LVS *(curated)* *(held)*
- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)*
- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(curated)* *(held)*
- **#437**: Migrate the pex write-margin by-hand legs off the retired run_corner_sweep.sh (deck-mode port + parity receipt) *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#665**: Use native klt anchors for macro LVS *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 9 |
| Held, no other bucket | 1 |
| PRs awaiting review | 3 |
| Approved PRs awaiting merge | 4 |
| Curated | 4 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
