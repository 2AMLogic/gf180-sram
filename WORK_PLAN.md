# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T09:56:00Z (snapshot; compare against live labels)_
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

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy *(hermit)* *(held)*
- **#1061**: Remove the unreachable unknown-deck fallback from macro timing followups *(hermit)* *(held)*
- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(hermit)* *(held)*
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(hermit)* *(held)*
- **#1257**: Use the minted record text in tests and retire the path-based parse_record wrapper *(hermit)* *(held)*
- **#1304**: Retire the test-only sha256_of re-export in artifact storage *(hermit)* *(held)*
- **#1370**: Derive the signoff aggregate from its rendered corner verdicts *(hermit)*
- **#1371**: Skip JSON-only metal measurements in the LEF flow *(hermit)*
- **#1382**: Reuse grown fill keep-outs by source layer and spacing *(hermit)*
- **#1383**: Transform the macro bounds directly in the clearance check *(hermit)*
- **#1384**: Build the periphery gate column index directly during placement *(hermit)*
- **#1386**: Use the shared bit-line classifier directly in request generation and retire bitline_nets *(hermit)*
- **#1387**: Retire the unused --allow-prefix pass-through in commit_report.py *(hermit)*
- **#1388**: Drop unused DEF net USE metadata from the route checker *(hermit)*
- **#1389**: Reuse the baseline smoke request for both bit-line load variants *(hermit)*
- **#1390**: Collect OpenSTA diagnostics while reading report blocks *(hermit)*
- **#1392**: Reuse the selected corner IDs when writing macro timing follow-ups *(hermit)*
- **#1394**: Apply each LEF antenna negative control to one pin *(hermit)*
- **#1395**: Share the synthetic SNM sweep fixture between extractor and deck adapter tests *(hermit)*
- **#1396**: Pass the resolved model path directly to the Monte Carlo corner renderer *(hermit)*
- **#1397**: Keep the extracted load consistent across each clock sweep *(hermit)*
- **#1398**: Retire the test-only write-pulse labels() helper while keeping the matrix order check *(hermit)*
- **#1399**: Count Liberty attribute names once per group *(hermit)*
- **#1400**: Check the five route input paths without hashing their files twice *(hermit)*
- **#1401**: Stop retaining unused MOS bulk nets in the periphery parser *(hermit)*
- **#1402**: Remove the unused sample-instant latch differential copy from read-path grading *(hermit)*
- **#1403**: Return SNM result text directly to the deck adapter *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 4 |
| Architect / Hermit proposals | 27 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
