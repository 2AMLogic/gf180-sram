# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-22T15:32:02Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#949**: docs: record chip-level density closure with a fill-area estimate *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#939**: Re-collect macro timing and minimum clock pulse on the committed netlist and regenerate the Liberty views

## Important

`loom:important`; taken before unlabelled work.

- **#861**: Record chip-level density closure and the integrator obligations for the macro (8 native-deck density violations)
- **#963**: Write-margin Monte Carlo yield and Cpk are still from the floating-VSS fixture

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **#837**: Render the macro bench deck body from one function in the smoke, pulse-width and timing generators
- **#861**: Record chip-level density closure and the integrator obligations for the macro (8 native-deck density violations)
- **#939**: Re-collect macro timing and minimum clock pulse on the committed netlist and regenerate the Liberty views
- **#963**: Write-margin Monte Carlo yield and Cpk are still from the floating-VSS fixture
- **#964**: Select the Liberty checker’s four record paths once per fresh run

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#967**: refactor: select the Liberty checker's four records once per run

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#949**: docs: record chip-level density closure with a fill-area estimate — closes #861 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)*
- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(curated)* *(held)*
- **#861**: Record chip-level density closure and the integrator obligations for the macro (8 native-deck density violations) *(curated)*
- **#939**: Re-collect macro timing and minimum clock pulse on the committed netlist and regenerate the Liberty views *(curated)*
- **#963**: Write-margin Monte Carlo yield and Cpk are still from the floating-VSS fixture *(curated)*

## Proposed (Architect / Hermit)

- **#958**: Include the one checked-in macro DUT netlist from the timing and pulse-width decks and drop the two copies *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 6 |
| Held, no other bucket | 1 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 5 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
