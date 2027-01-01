# Decision record: no numeric yield target for read SNM, hold SNM and write margin

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy: the operator's PR approval is the ratification act). Merged in PR #93
on 2026-08-21.
**Resolves**: #90
**Amends**: `spec/sram.md`, the "Statistical treatment" paragraph
**Rewritten**: 2027-01-01 (#2596). The decision is unchanged. The figures and
the reasons were brought up to date ([earlier figures](#earlier-figures)).

## Decision

Read SNM, hold SNM and write margin have no numeric `target_yield`.

Each of them needs a `klt yield` report with a recorded seed, a sample count, a
determinism control and a negative control. The report states Cpk,
sigma-to-spec and the exact (Clopper-Pearson) empirical-yield lower bound, with
confidence intervals, against the spec limit of more than 0 V.

Signoff is a separate rule and does not change: all three margins must be above
zero at all 27 corners.

## Why there is no number

1. **200 draws cannot support a target for the array.** With no failures in 200
   draws, the exact 95 % confidence interval puts per-cell yield at 98.17 % or
   more, so it leaves a failure rate of up to 1.83 % open. The array has 8,192
   cells. To illustrate the gap: for 99 % of arrays to have no failing cell,
   fewer than about 1.2 cells in a million may fail, assuming independent
   failures and no repair. That is about 15,000 times lower than 1.83 %.
2. **Cpk does not close that gap.** It extends a fitted normal curve into a tail
   that no draw reached. In the read SNM campaign
   [`20261117-124156-3aa0490`](../sim/read-snm/mc/records/20261117-124156-3aa0490.md)
   and the hold SNM campaign
   [`20261117-124200-3aa0490`](../sim/hold-snm/mc/records/20261117-124200-3aa0490.md),
   the normality test rejects that curve at 3 of the 9 corners each.
3. **One number would not suit all three.** In the campaigns the
   characterization report lists on 2027-01-01, read SNM has by far the lowest
   Cpk. A target it can meet would say little about the other two. There is no
   principled way to pick a number from this evidence alone.
4. **The repo has no outside source for one**, such as an industry defect rate
   for a macro of this size, and does not invent one here without that backing.

The current figures are in the
[characterization report](../measurements/characterization-report.md#monte-carlo--yield-summary-9-corner-subset).
This record does not copy them.

## What could change this

A later record can set a target if its evidence supports one. That means a
variance-reduced (importance-sampled) campaign sized for the yield of the whole
array.

## Earlier figures

The [original record](https://github.com/2AMLogic/gf180-sram/blob/93ea1973e83ea363155e748bdb735085c77d6cbe/spec/target-yield-decision.md)
quoted the campaigns of 2026-08-17. Do not use those numbers:

- Read and hold SNM were measured with
  [an extraction method that was wrong](../sim/README.md#earlier-snm-values-over-read-issue-213).
- Write margin came from
  [a bench that left the bitcell VSS floating](../sim/README.md#bitcell-vss-tie-2026-12-22-issue-950).
  The repeat with VSS grounded,
  [`20261222-153210-bd8afa6f`](../sim/write-margin/mc/records/20261222-153210-bd8afa6f.md)
  (#963), has a lowest Cpk of 12.5 instead of 74.2.
