# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-22T02:28:35Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#827**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#869**: Macro read returns 1 for a stored 0 at the layout-derived bit-line load, at all 27 corners

## Important

`loom:important`; taken before unlabelled work.

- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(held)*
- **#861**: Decide how the macro meets the PDK's global density rules (8 native-deck density violations) *(held)*
- **#876**: Sense latch carries a systematic input offset of about 0.3 V under the io_slice loading

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#906**: Use the shared scalar measurement reader for macro timing arc trials

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **#876**: Sense latch carries a systematic input offset of about 0.3 V under the io_slice loading
- **#919**: Share scalar sample decoding in the access-power and sense-latch polarity graders
- **#922**: Read a shared delay and slew record once during Liberty generation
- **#923**: Share the access-charge measurement cards between access-power and sense-latch polarity

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#921**: feat(sim): record the sense-latch load comparison at nine corners
- **#924**: fix(sim): reject invalid scalar probes in power and polarity grading

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#827**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#262**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)*
- **#285**: T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null) *(curated)* *(held)*
- **#869**: Macro read returns 1 for a stored 0 at the layout-derived bit-line load, at all 27 corners *(curated)*
- **#876**: Sense latch carries a systematic input offset of about 0.3 V under the io_slice loading *(curated)*

## Proposed (Architect / Hermit)

- **#848**: Measure far-cell write margin on the centre-fed wordline *(architect)* *(held)*
- **#858**: Decide whether the T1 verdict of record grades the assembled macro or the array core *(architect)* *(held)*
- **#837**: Render the macro bench deck body from one function in the smoke, pulse-width and timing generators *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 5 |
| Held, no other bucket | 1 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 1 |
| Curated | 4 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
