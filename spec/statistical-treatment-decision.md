# Decision record: read SNM, hold SNM and write margin need Monte Carlo evidence

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy: the operator's PR approval is the ratification act). Merged in PR #91
on 2026-08-19.
**Resolves**: #20
**Amends**: `spec/sram.md`, which gained the "Statistical treatment" paragraph
**Rewritten**: 2027-01-01 (#2596). The decision is unchanged. The copied
campaign figures were removed ([why](target-yield-decision.md#earlier-figures)).

## Decision

Read SNM, hold SNM and write margin are statistical rows of the spec. Each needs
Monte Carlo evidence of device mismatch as well as the 27-corner sweep. Neither
replaces the other.

The evidence is a `klt yield` report with a recorded seed, a sample count, a
determinism control and a negative control. There is no numeric yield target
([`target-yield-decision.md`](target-yield-decision.md)).

Read and write access time are delays, and this record does not classify them as
statistical.

## Why

- **Mismatch is the main way these margins fail on silicon.** Each transistor in
  the cell has its own threshold and current offset. A corner sweep moves every
  transistor together, so it cannot show the effect.
- **The evidence rules require it.** Item 6 of the
  [klayout-tools evidence tiers](https://github.com/2AMLogic/klayout-tools/blob/main/docs/design-evidence-tiers.md)
  says "any accuracy, offset, or matching spec row is statistical", and that a
  corner matrix cannot validate one.

## Where the evidence is

The [characterization report](../measurements/characterization-report.md#monte-carlo--yield-summary-9-corner-subset)
lists the current campaign for each row, with its controls. The method is in
[`sim/README.md`](../sim/README.md#monte-carlo--yield-evidence-records).

The [original record](https://github.com/2AMLogic/gf180-sram/blob/93ea1973e83ea363155e748bdb735085c77d6cbe/spec/statistical-treatment-decision.md)
quoted the campaigns of 2026-08-17. Those figures are superseded, for the
[reasons given in the yield record](target-yield-decision.md#earlier-figures).
