# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-23T17:03:15Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#949**: docs: record chip-level density closure with a fill-area estimate *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#939**: Re-collect macro timing and minimum clock pulse on the committed netlist and regenerate the Liberty views

## Important

`loom:important`; taken before unlabelled work.

- **#861**: Record chip-level density closure and the integrator obligations for the macro (8 native-deck density violations)

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **#861**: Record chip-level density closure and the integrator obligations for the macro (8 native-deck density violations)
- **#939**: Re-collect macro timing and minimum clock pulse on the committed netlist and regenerate the Liberty views

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#949**: docs: record chip-level density closure with a fill-area estimate — closes #861 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)*
- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(curated)* *(held)*
- **#861**: Record chip-level density closure and the integrator obligations for the macro (8 native-deck density violations) *(curated)*
- **#939**: Re-collect macro timing and minimum clock pulse on the committed netlist and regenerate the Liberty views *(curated)*

## Proposed (Architect / Hermit)

- **#958**: Include the one checked-in macro DUT netlist from the timing and pulse-width decks and drop the two copies *(hermit)* *(held)*
- **#986**: Drop the unread full-array extraction (step 7) from the layout self-check *(hermit)* *(held)*
- **#991**: Drop the unused --key and --limit-min overrides from mc-reduce *(hermit)* *(held)*
- **#992**: Remove the Liberty checker's two test-only entry points (validate_out_dir, check_fresh) *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 2 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 4 |
| Architect / Hermit proposals | 4 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
