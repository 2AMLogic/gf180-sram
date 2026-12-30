# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T18:43:47Z (snapshot; compare against live labels)_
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
- **#1058**: Use the shared macro DUT in clock-pattern decks and remove the local copy
- **#1624**: Build the ratified corner list once when reducing a deck report
- **#1637**: Share the verdict and word diagnostics for Liberty timing rows
- **#1641**: Build the macro timing test’s deck prefix directly and retire _DeckUpTo
- **#1642**: Use one slice count for macro band placement and pin numbering
- **#1643**: Share Monte Carlo mismatch switches with threshold planning and logs
- **#1645**: Use one write-pulse schedule for the SPICE deck and request windows
- **#1648**: Derive both Liberty Q deck families from the measured loads
- **#1651**: Reuse each far-cell floor delta across the record summary and table
- **#1652**: Pass write-margin banner lines directly to the write-pulse renderer
- **#1653**: Grade the routed wrapper from the same fields the checker prints
- **#1661**: Reuse the threshold reducer’s decisions in the sense-amp load sweep
- **#1665**: Derive socket-check pin counts from the descriptors it checks
- **#1666**: Use the sense-latch nominal tuple directly for grading and retire nominal_key()
- **#1667**: Share one stage banner parser across the two dispatch suites

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1680**: Reuse the threshold reducer’s decisions in the sense-amp load sweep
- **#1682**: feat: add a delivered-drive far-cell mismatch campaign
- **#1684**: Grade the routed wrapper from the values in its report summary
- **#1685**: perf: build ratified corner IDs once per deck report

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1656**: Build the macro timing test's deck prefix directly and retire _DeckUpTo
- **#1660**: Use one write-pulse schedule for the SPICE deck and request windows
- **#1662**: Pass write-margin banner lines directly to the write-pulse renderer
- **#1671**: Share the slice count between macro bands and pin stubs
- **#1673**: Use the sense-latch nominal tuple directly and retire nominal_key()
- **#1674**: Share the verdict and word diagnostics for Liberty timing rows
- **#1676**: Derive socket-check pin counts from the descriptors it checks
- **#1677**: Reuse each far-cell floor delta across the record summary and table
- **#1678**: Share stage banner parsing across dispatch tests
- **#1679**: Derive Liberty delay and slew decks from measured Q loads
- **#1681**: Share Monte Carlo mismatch switches with threshold planning and logs
- **#1685**: perf: build ratified corner IDs once per deck report

## Proposed

Issues carrying `loom:curated`.

- **#1006**: spec: state minimum clock pulse and input setup/hold bounds an integrator can design against *(curated)*
- **#1013**: Re-measure macro CLK-to-Q, setup and hold at the layout-derived bit-line load and regenerate the Liberty views *(curated)* *(held)*
- **#1015**: Measure the missing CEN and WEN setup and hold polarities and add them to the Liberty views *(curated)* *(held)*
- **#1098**: Correct the DUT include description in layout-load clock-pattern deck banners *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#1166**: Stop re-minting the uncited array layout envelope in signoff/regenerate.sh *(hermit)* *(held)*
- **#1191**: Use validate directly in LEF tests and retire the diagnostics-only check wrapper *(hermit)* *(held)*
- **#1257**: Use the minted record text in tests and retire the path-based parse_record wrapper *(hermit)* *(held)*
- **#1304**: Retire the test-only sha256_of re-export in artifact storage *(hermit)* *(held)*
- **#1387**: Retire the unused --allow-prefix pass-through in commit_report.py *(hermit)* *(held)*
- **#1388**: Drop unused DEF net USE metadata from the route checker *(hermit)* *(held)*
- **#1398**: Retire the test-only write-pulse labels() helper while keeping the matrix order check *(hermit)* *(held)*
- **#1430**: Run native column DRC through the pinned deck *(hermit)* *(held)*
- **#1644**: Derive the host DRC scratch filename from its report basename *(hermit)* *(held)*
- **#1654**: Import array and bitcell generators by qualified name *(hermit)* *(held)*
- **#1664**: Remove the empty-sweep fallback from macro timing records *(hermit)* *(held)*
- **#1689**: Reuse the corner totals in the minted simulation envelope *(hermit)*
- **#1690**: Share the BL/BLB stub plan across column slice generation and seam checks *(hermit)*
- **#1691**: Should the Liberty generator still expose liberty_corner after #690? *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 6 |
| In Progress (`loom:building`) | 16 |
| Held, no other bucket | 1 |
| PRs awaiting review | 4 |
| Approved PRs awaiting merge | 12 |
| Curated | 4 |
| Architect / Hermit proposals | 14 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
