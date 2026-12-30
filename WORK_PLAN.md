# Work Plan

Loom Guide generates this backlog snapshot from GitHub labels. Each update
replaces the section between the markers. For project milestones and priorities,
see the [roadmap](ROADMAP.md).

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T18:57:38Z (snapshot; compare against live labels)_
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
- **#1642**: Use one slice count for macro band placement and pin numbering
- **#1645**: Use one write-pulse schedule for the SPICE deck and request windows
- **#1648**: Derive both Liberty Q deck families from the measured loads
- **#1651**: Reuse each far-cell floor delta across the record summary and table
- **#1653**: Grade the routed wrapper from the same fields the checker prints
- **#1661**: Reuse the threshold reducer’s decisions in the sense-amp load sweep
- **#1666**: Use the sense-latch nominal tuple directly for grading and retire nominal_key()
- **#1667**: Share one stage banner parser across the two dispatch suites
- **#1668**: Inline the two private _load calls in mint_mc
- **#1672**: Reuse the duplicate-corner diagnostic in macro timing records
- **#1675**: Return the pinned testbench path set directly from pinned_attestation_paths
- **#1686**: Reuse one write-case list in the delivered margin grader
- **#1687**: Share the deterministic SNM sweep lookup between grading and record minting
- **#1688**: Use one item index for both sides of the signoff freshness diff
- **#1689**: Reuse the corner totals in the minted simulation envelope
- **#1690**: Share the BL/BLB stub plan across column slice generation and seam checks

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1682**: feat: add a delivered-drive far-cell mismatch campaign
- **#1683**: Use the shared macro DUT in clock-pattern decks
- **#1696**: Reuse corner counts in the simulation evidence envelope
- **#1700**: Inline the two private _load calls in mint_mc
- **#1701**: Share deterministic SNM sweep lookup between grading and record minting
- **#1702**: Reuse the duplicate-corner diagnostic in macro timing records
- **#1703**: Use one item index for both sides of the signoff freshness diff

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1660**: Use one write-pulse schedule for the SPICE deck and request windows — closes #1645
- **#1671**: Share the slice count between macro bands and pin stubs — closes #1642
- **#1673**: Use the sense-latch nominal tuple directly and retire nominal_key() — closes #1666
- **#1677**: Reuse each far-cell floor delta across the record summary and table — closes #1651
- **#1678**: Share stage banner parsing across dispatch tests — closes #1667
- **#1679**: Derive Liberty delay and slew decks from measured Q loads — closes #1648
- **#1680**: Reuse the threshold reducer’s decisions in the sense-amp load sweep — closes #1661
- **#1684**: Grade the routed wrapper from the values in its report summary — closes #1653
- **#1694**: refactor: return pinned testbench paths as a set — closes #1675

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
- **#1691**: Should the Liberty generator still expose liberty_corner after #690? *(hermit)* *(held)*
- **#1693**: Share GDS paths between the layout generator stubs and precheck expectations *(hermit)*
- **#1697**: Choose the row DUT once per wordline RC topology *(hermit)*
- **#1698**: Use one DUT selection when rendering wordline-RC decks *(hermit)*
- **#1699**: Read the operating widths once in the far-cell staging test *(hermit)*
- **#1704**: Reuse iter_cell_texts for the array socket’s two label layers *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 18 |
| Held, no other bucket | 1 |
| PRs awaiting review | 7 |
| Approved PRs awaiting merge | 9 |
| Curated | 4 |
| Architect / Hermit proposals | 17 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
