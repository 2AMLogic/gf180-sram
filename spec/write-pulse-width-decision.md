# Decision record: measure write margin with a fixed 2 ns write pulse

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy: the operator's PR approval is the ratification act). Merged in PR #102
on 2026-08-22.
**Resolves**: #7
**Amends**: the write-margin row of `spec/sram.md`, which cited a "timing
target" that no document defined
**Rewritten**: 2027-01-01 (#2629). The decision is unchanged. The measured
figures were out of date ([what changed](#earlier-figures)).

## Decision

Write margin is measured with a fixed **2 ns** write pulse. This project sets no
separate write timing target. A later decision record can add one.

The pulse is the one in
[`tb_write_margin.spice`](../sim/write-margin/testbench/tb_write_margin.spice):
2 ns from the start of the rise to the end of the fall, with 0.1 ns edges.

## Why

- **There is no clock target to derive a pulse from.** The spec ratifies no clock
  period, frequency or cycle time. The
  [clock bounds](clock-pulse-bound-decision.md) published since then are
  measurements, not targets.
- **2 ns is long enough for the cell.** The slowest single-cell write takes
  103 ps, at `ss_125c_2.97v`
  ([record](../sim/access-time/records/20261222-140214-5fd05e0a.md)). That is a
  check on the choice. The 2 ns was not derived from it.

## What it means for the macro

The write margin applies to the macro only while the macro's own write pulse is
at least 2 ns. Otherwise the margin must be measured again at the shorter pulse
([periphery decision 12](periphery-architecture.md#decisions)).

In simulation the macro meets this at both clock settings offered per corner. Both
row-driver inputs stay above half supply for at least 2.606 ns
([record](../sim/write-pulse/records/20261230-050300-e6bbf31a.md)). The
[clock-bound record](clock-pulse-bound-decision.md) covers the far cell on the row
and device mismatch.

## Evidence

- [27-corner sweep](../sim/write-margin/records/20261222-140213-5fd05e0a.md):
  positive at every corner. The lowest write trip voltage is 1.338 V, at
  `ss_-40c_2.97v`.
- [Mismatch campaign](../sim/write-margin/mc/records/20261222-153210-bd8afa6f.md)
  at nine corners.

## Earlier figures

The [original record](https://github.com/2AMLogic/gf180-sram/blob/84019c00a02edfa8db1e1cc37c86c9305bea35f5/spec/write-pulse-width-decision.md)
said the write-margin runs of 2026-08-17 "remain valid evidence exactly as
recorded". They don't: those benches
[left the bitcell's VSS floating](../sim/vss-tie/README.md) (#950, #963). With
VSS grounded:

| | 2026-08-17 | Now |
|---|---|---|
| Lowest write trip voltage | 1.641 V at `ff_125c_2.97v` | 1.338 V at `ss_-40c_2.97v` |
| Slowest single-cell write | 85 ps | 103 ps |

Every corner was positive in both sweeps, so the decision stands.
