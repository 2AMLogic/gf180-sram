# Decision record: the `CLK` pulse widths shown so far, and the input setup/hold bound

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy — the operator's PR approval is the ratification act; see
"Ratification mechanism" below). Amended 2026-12-26 (issue #1010): see
"Amendment 2026-12-26" for what changed against the #1009 text. Amended
2026-12-29 (issue #1104): the Liberty `min_pulse_width` values now state pairs
recorded passing together; see "Amendment 2026-12-29". Amended 2026-12-29
(issue #1027): a demonstrated clock period is stated, and no minimum period is
derived; see "Clock period". Amended 2026-12-30 (issue #1006): the pulse the
write path receives is measured at the two offered clocks per corner; see
section 3. Amended 2027-01-01 (issue #1006): far-cell write headroom is
measured for nominal devices at the same 54 corner/clock rows; see section 3
and "Amendment 2027-01-01". Amended 2027-01-01 (issue #1006, device
mismatch): far-cell headroom is measured under per-instance mismatch at both
offered clocks of the corner with the lowest nominal headroom; see section 3
and "Amendment 2027-01-01, device mismatch". Amended 2027-01-01 (issue #1006,
device mismatch, second collection): a partial sample is added at both
offered clocks of `ss/2.970V/125C`; see section 3 and "Amendment 2027-01-01,
device mismatch, second collection". Amended 2027-01-01 (issue #1006, device
mismatch, third collection): the partial sample at `ss/2.970V/125C` grows and
a partial sample is added at both offered clocks of `tt/3.300V/25C`; see
section 3 and "Amendment 2027-01-01, device mismatch, third collection". No
stated bound changes.
**Part of**: #1006 ("spec: state minimum clock pulse and input setup/hold
bounds an integrator can design against"); its criterion 3 (write margin under
the pulse the write path receives) is met for nominal devices. Under device
mismatch it is measured at the corner with the lowest nominal headroom and,
in part, at `ss/2.970V/125C` and `tt/3.300V/25C`, and no sampled write fails.
It is OPEN for the draws not yet measured at those two corners (section 3).
**Amends**: nothing ratified. It states which measured values are the bound
behind the "Minimum clock pulse" row `spec/sram.md` carries as *recorded, no
pass threshold*, names the Liberty arcs that are the setup/hold bound, and
names what is not shown. Additive: a References entry in `spec/sram.md`, an
entry in `spec/README.md`, a dated addendum in each of the two records whose
statements went stale, and the new bench's decks in the testbench attestation.

## Question

An integrator that switches the macro's `CLK` between two sources (the clock
handover of 2AMLogic/gf180-tiny10-mcu#68) has no stated bound to design
against. The widths were measured (`sim/min-clock-pulse`) and the Liberty
views carry setup/hold arcs, but no decision record said which numbers are the
bound, what they leave uncovered, or whether an edge with `CEN` high needs any
pulse width at all.

## Answer

For the macro as delivered (`design/netlist/sram_256x32.spice`, unchanged
since `70515821`, read at `e84795e5`):

**Each `CLK` width below is shown alone, the other phase at 10 ns, at the
layout-derived bit-line load as well as at the 20 fF stand-in, and no row
moved between the two loads** (section 1). They are nominal-device widths at one
clock edge rate (a 0.1 ns ramp from an ideal source): no Monte Carlo run or slew
sweep stands behind them. **The two minimums applied together
are not a bound at 9 of 27 corners**: those corners fail their own pair at the
layout-derived load (section 2). The setup/hold row is the Liberty arcs, with
the limits of section 6.

**What the Liberty timing views (`views/liberty/`) may not be used to sign
off:**

- **Four input polarities are unconstrained: `CEN` rise in setup, `CEN` fall
  in hold, `WEN` rise in setup and `WEN` fall in hold.** The views are not
  signoff-usable for these four: a timing tool checks nothing there, so a
  clean report says nothing about them (section 6).
- **No minimum period.** No view states `min_period`: the records do not
  support one. A 20 ns clock is demonstrated at all 27 corners, which is not
  a minimum ("Clock period").
- **Only the stated `CLK` pair is shown, not every wider clock.** Each view's
  two `min_pulse_width` values are one pair recorded passing with both phases
  applied ("Amendment 2026-12-29"). The attribute implies that every wider
  clock passes; only the clocks run are measured. The values are not the
  per-phase minima at 9 of 27 corners, where those fail together (section 2).
- **Far-cell write margin under the delivered pulse is shown for nominal
  devices at all 54 rows, and under device mismatch at one corner, with
  partial samples at two more.** At each
  corner's Liberty pair, and at its `CLK` high minimum with `CLK` low at
  10 ns, every sampled write succeeds with at least 1.188 V of source-side
  low-line headroom in the tested model (54 of 54 rows). With per-instance
  mismatch on the far test cell at `ss/2.970V/25C`, the corner with the lowest
  nominal headroom, every measured draw is still written: 200 of 200 at
  8 / 4 ns and 200 of 200 at 8 / 10 ns, with at least 1.114 V of
  headroom. At `ss/2.970V/125C` a partial sample is measured and every
  measured draw is written: 168 of the 200 requested at the 10 / 6 ns Liberty
  pair and 184 of 200 at 8 / 10 ns, with at least 1.262 V. At
  `tt/3.300V/25C` a partial sample is measured and every measured draw is
  written: 40 of 200 at the 6 / 4 ns Liberty pair and 24 of 200 at
  6 / 10 ns, with at least 1.485 V. The draws not yet measured at those
  two corners are OPEN, so
  criterion 3 stays OPEN for them (section 3).

| Quantity | What is stated | Evidence |
|---|---|---|
| `CLK` high width, per corner | 4, 6 or 8 ns in the per-corner table, each shown **alone, `CLK` low at 10 ns**, at both loads. The layout-derived load omits about 110 ohm of bit-line series resistance per line and uses nominal devices only (section 1). Far-cell write headroom is shown for nominal devices at the two clocks of section 3, and under device mismatch at `ss/2.970V/25C`, with partial samples at `ss/2.970V/125C` and `tt/3.300V/25C` | `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md` (27 corners, layout-derived load); `records/20261222-123251-f385d44c.md` (stand-in). The Liberty `rise_constraint` is at or above this width ("Amendment 2026-12-29") |
| `CLK` low width, per corner | 4 ns, or 6 ns at `ss/2.970V/125C`, each shown **alone, `CLK` high at 10 ns**, at both loads. The layout-derived load omits about 110 ohm of bit-line series resistance per line and uses nominal devices only (section 1). Far-cell write headroom is shown for nominal devices at the two clocks of section 3, and under device mismatch at `ss/2.970V/25C`, with partial samples at `ss/2.970V/125C` and `tt/3.300V/25C` | `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md` and `records/20261222-123251-f385d44c.md`. The Liberty `fall_constraint` is at or above this width |
| The two together, per corner | **The corner's own pair is not a bound at 9 corners.** At the layout-derived load 18 of 27 corners pass their own pair. Nine fail on word mismatch even though each phase passes alone. The 8 ns high / 6 ns low pair passes at eight of those nine corners and fails at `ss/2.970V/125C` (section 2 lists the results) | `sim/clk-pattern/records/20261226-022308-4771ff4c.md`; section 2 |
| The write at the minimum high width | The write completes at every corner with `CLK` low at 10 ns, at both loads. With each corner's own pair applied at the layout-derived load, the **shortest active-cycle `wl_en` pulse per corner ranges from 2.46 to 4.84 ns**, at least 2 ns at all 27 corners. It is measured at `wl_en`, upstream of the row driver and the cell wordline where the write margin's 2 ns applies, so it does not show the pulse width there. It also does not establish or rule out a part for the wordline pulse in the 9 pair failures. Downstream of the row decoder, at the Liberty pair and at the high minimum with 10 ns low, both selected driver inputs overlap for at least 2.6 ns in every write at all 27 corners, which establishes the pulse width and readback at those 54 corner/clock rows. At the same 54 rows the **far cell is written with at least 1.188 V of source-side low-line headroom for nominal devices**. With per-instance mismatch on the far test cell at `ss/2.970V/25C`, **every measured draw is written at both offered clocks** (200 of 200 at 8 / 4 ns, 200 of 200 at 8 / 10 ns, at least 1.114 V). At `ss/2.970V/125C` a partial sample is measured with no failed write (168 of 200 requested at 10 / 6 ns, 184 of 200 at 8 / 10 ns, at least 1.262 V), and at `tt/3.300V/25C` likewise (40 of 200 at 6 / 4 ns, 24 of 200 at 6 / 10 ns, at least 1.485 V). The draws not yet measured at those two corners are OPEN (section 3) | the two sweep records; the `sim/clk-pattern` record; `sim/write-pulse/records/20261230-050300-e6bbf31a.md`, `records/20270101-060539-30e244e5.md`, `records/20270101-075146-157f4f2f.md`, `records/20270101-103346-8504e8a7.md` and `records/20270101-135340-601d59b4.md` |
| An edge with `CEN` high | the per-corner values apply to every edge, `CEN` high or low (a `CEN`-high edge was not varied on its own) | section 4 |
| One phase between normal cycles | **not covered**: every run uses one uniform clock | section 5 |
| `CEN`, `GWEN`, `WEN`, `A`, `D` against `CLK` | the Liberty `setup_rising` / `hold_rising` arcs of the corner. One bound for all 27 corners (the most demanding arc of each): setup at least 0.00 ns and hold at least 0.75 ns for `A`, `CEN`, `GWEN`; setup at least -0.20 ns and hold at least 0.80 ns for `D`; setup at least -0.20 ns and hold at least 0.70 ns for `WEN` (section 6 gives the range across corners). **No constraint at all** for a `CEN` rise in setup, a `CEN` fall in hold, a `WEN` rise in setup or a `WEN` fall in hold (section 6) | `views/liberty/sram_256x32__<corner>.lib`; `sim/macro-timing/records/20261222-123250-f385d44c.md`, `20261222-123920-f385d44c.md` |

The per-phase widths and setup/hold brackets come from passing sweep points.
Their scope is the tested conditions described below.

## 1. Minimum `CLK` high and low width

**Width definition.** The time between the 50 % crossings of the `CLK` pin,
driven by a 0.1 ns linear ramp (0 to 100 %), one uniform clock for the whole
run. Each width is the smallest swept width at which the macro completed the
`sim/macro-smoke` write/read sequence: two words written and read back, a
masked write, and reads after an idle cycle, every sampled word equal and no
bit undefined.

**Per corner** (`sim/min-clock-pulse/records/20261226-022307-4771ff4c.md`, the
layout-derived load; 243 corner-runs, 212 PASS and the 31 sub-minimum widths
FAIL; `records/20261222-123251-f385d44c.md` is the same table at the stand-in):

| `CLK` high | `CLK` low | Corners |
|---|---|---|
| 4 ns | 4 ns | `ff/3.300V/-40C`, `ff/3.630V/-40C` |
| 6 ns | 4 ns | `ff` at 2.970 V (all three temperatures) and at 3.300 V / 3.630 V, 25 C and 125 C; `tt` at every supply and -40 C / 25 C, and at 3.300 V / 3.630 V, 125 C; `ss` at every supply, -40 C, and at 3.300 V / 3.630 V, 25 C (20 corners) |
| 8 ns | 4 ns | `tt/2.970V/125C`, `ss/2.970V/25C`, `ss/3.300V/125C`, `ss/3.630V/125C` |
| 8 ns | 6 ns | `ss/2.970V/125C` |

This table gives each corner's minimum on each axis **separately**: the high
minimum was found with `CLK` low at 10 ns, the low minimum with `CLK` high at
10 ns. The Liberty views do not carry these numbers at the corners where they
fail together: see "Amendment 2026-12-29" (10 / 6 ns in
`sram_256x32__ss_125C_2v97.lib`).

**The sweep's shape, which is the bound's shape.** High and low were swept
separately, the other phase held at 10 ns: high in {4, 6, 8, 10, 12, 14} ns,
low in {4, 6, 8, 10} ns, on a 2 ns grid with a 4 ns floor. The high minimum
brackets at 25 of 27 corners and sits at the floor at 2; the low minimum
brackets at 1 corner and sits at the floor at 26. **No width below 4 ns is
claimed on either phase, and nothing between the grid points is claimed**: a
"4 ns" bound means 4 ns was shown to pass, not that 3 ns fails.

**The load, and what it still leaves out.** The layout-derived load
(`sim/pex/bitline-load/`, issue #851) puts 51.576794 fF of wire plus 61 off
access devices on each bit line in place of the 20 fF stand-in the sweep
first ran with. At that load every verdict at every swept width is the
stand-in's, corner for corner: no row of the table above and no per-axis map
moved. Two limits of that load stand. Its bit-line series resistance (about
110 ohm per line) is **not modelled**, so a width here is shown at the
layout's capacitance, not at its RC; and the reduced array's three populated
rows are schematic cells. Both are the same limits the stand-in sweep had
minus its missing capacitance, and both are why the bound is stated as the
sweep's own grid, not derated or refined.

**Sibling practice.** `sky130-sram` (PR #11, ratified) puts its timing rows on
a full-array extracted netlist, and has a reduced deck charge its worst
optimistic error against the margin. This record does not do that: its widths
come from a sweep on a reduced array with a lumped load, the row has no pass
threshold to hold a margin against, and no record measures the reduced deck's
error in `CLK` width. The bound is the sweep's grid, no finer. The sibling
specification ties its clock guarantee to a 50 % duty cycle at periods that pass
`f_MAX` and publishes the measured widths as Liberty `min_pulse_width`
values. This record reports uniform clocks at the measured high and low
widths in sections 1 and 2, including asymmetric clocks. It supplies no
guarantee at a particular duty cycle or clock frequency. The nine-corner
failure of section 2 is evidence against carrying that pattern over to this
macro: widths measured one phase at a time did not hold when applied
together. The clocks run here are not all 50 % duty, and they say nothing
about the sibling's own circuit.
[Sibling target specification](https://github.com/2AMLogic/sky130-sram/blob/cfd39462d0ca4427d4c4644ad329ce74e507930c/spec/target-spec.md#timing-rows)

## 2. The two widths applied together

**Shown at the layout-derived load, and failing at 9 corners.**
`sim/clk-pattern/records/20261226-022308-4771ff4c.md` runs each corner's own pair --
the table's high and low together, one uniform clock -- at exactly the corners
whose pair it is, plus 8 ns / 6 ns at all 27: 53 corner-runs. **18 corners
pass their own pair and 9 fail**, each on word mismatch with every `wl_en`
pulse at least 2 ns wide (section 3 states what that does not show):

| Pair | Corners that fail it | Corners that pass it |
|---|---|---|
| 6 ns / 4 ns | `ff/2.970V/125C`, `tt/2.970V/25C`, `tt/3.300V/125C`, `tt/3.630V/125C`, `ss/2.970V/-40C`, `ss/3.300V/25C` | the other 14 corners whose pair it is |
| 8 ns / 4 ns | `tt/2.970V/125C`, `ss/3.300V/125C` | `ss/2.970V/25C`, `ss/3.630V/125C` |
| 4 ns / 4 ns | none | `ff/3.300V/-40C`, `ff/3.630V/-40C` |
| 8 ns / 6 ns | `ss/2.970V/125C` (the corner whose own pair it is) | the other 26 |

At every failing corner **each phase alone passes**: its high minimum passes
with `CLK` low at 10 ns and its low minimum with `CLK` high at 10 ns (that is
what section 1's table states). The two short phases interact, and this record
does not characterise the interaction. The failing corners are not the slowest
ones only -- `ff/2.970V/125C` and `ss/2.970V/-40C` fail 6 ns / 4 ns while
every `ss` corner at -40 C but that one passes it -- so a reader cannot pick a
safe pair from the corner's process, supply or temperature alone.

**What the runs show.** At the 18 passing corners, the corner's own pair
works. The all-corner 8 ns high / 6 ns low run passes at 26 corners, including
eight whose own pair failed. At `ss/2.970V/125C` that clock fails. The
separate sweeps show 8 ns high / 10 ns low and 10 ns high / 6 ns low passing
there. These results apply to the uniform clocks tested.

**Not shown.** Other combinations with both phases under 10 ns, including
any such clock that passes at `ss/2.970V/125C`. The same pairs at the
20 fF stand-in lack a full corner run. `sim/clk-pattern`'s stand-in pair variants
were submitted on 2026-12-24 and every launch was refused for capacity
(`batch_no_capacity`, `shared_vcpu_budget`, 14:52 to 16:30 UTC); host policy
allows no local grid, so whether the 9 pairs fail at the stand-in too is not
known. Four single-corner local probes of the stand-in decks at
`tt/3.300V/25C` passed and are stored
(`manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.summary.md`);
one corner is not a record.

## 3. The wordline pulse at the minimum high width

In `sram_ctrl`, `p` is high from the buffered clock's rise until the output
of its 35-stage inverting delay chain (`dn`) falls, or until the buffered clock
falls,
whichever comes first, and `wl_en` is `p AND delayed(p) AND en_q`. A shorter
`CLK` high can therefore shorten the internal wordline pulse below the
2.46 to 5.84 ns the control block produces on a 10 ns clock
(`sim/macro-smoke/records/20261222-033730-7051582.md`). The ratified write
margin is a cell-level margin at a 2 ns pulse (`spec/write-pulse-width-decision.md`):
27 of 27 corners positive, minimum write-trip voltage 1.33762 V at
`ss/-40C/2.97V` (`sim/write-margin/records/20261222-140213-5fd05e0a.md`).
The margin covers the macro's write only while the macro's own pulse is at
least 2 ns.

**Shown at the layout-derived load.** `sim/clk-pattern`'s pair variants
measure `wl_en` at VDD/2 in every active cycle, with each corner's stated pair
applied (`records/20261226-022308-4771ff4c.md`). The shortest active-cycle pulse
at each corner ranges from **2.46 to 4.84 ns** across the 27 stated-pair runs.
The endpoints are `ff/3.630V/-40C` in `h04_l04` and `ss/2.970V/125C` in
`h08_l06`, respectively. At the two 4 ns / 4 ns corners, the shortest pulses
are 2.66 and 2.46 ns. Every stated-pair run has a `wl_en` pulse of at least
2 ns, the figure the ratified write margin uses; `pattern.py` grades any
shorter `wl_en` pulse as FAIL. Section 2 reports the functional failures.

**Where the 2 ns is read.** The margin's 2 ns is a width at the cell wordline
(`sim/write-margin`), or at the row driver's input (the far-cell bench below).
`wl_en` is upstream of both: in `row_path` eight `and4` gates, one per eight
rows, combine it with address bits 7 to 5, and each drives one of the two
inputs of those rows' `rowdrv` (the other is the address-only `and3` predecode
of bits 4 to 2). The pair record probes only `CLK` and
`wl_en`, so the pulse width at the driver input or at a wordline, at the
stated pairs, is **not measured**.

**The delivered pulse** (2026-12-30, issue #1006). In every write cycle,
`sim/write-pulse/` measures the assertion overlap of both selected row-driver
inputs and the pulse width at the selected wordline, at two clocks per corner:
the corner's Liberty `min_pulse_width` pair and its section 1 high minimum
with `CLK` low at 10 ns. `sim/write-pulse/records/20261230-050300-e6bbf31a.md` collected all 54
corner/clock rows: **54 PASS, 0 FAIL, 0 OPEN**. Each has a matching readback
and a driver-input overlap of at least 2 ns at VDD/2 in all three writes. The
shortest such overlap ranges over the rows from 2.606 ns (`ff/3.630V/-40C`) to
6.098 ns (`ss/2.970V/125C`); the shortest 90 % overlap in any row is 2.372 ns.

**Write margin under the delivered pulse** (2027-01-01, issue #1006). Closing
criterion 3 takes two forms of evidence. The first is collected. The second is
collected at the corner with the lowest nominal headroom and, in part, at
`ss/2.970V/125C` and `tt/3.300V/25C`, so **criterion 3 stays OPEN** for
what is not measured. Both are
judged against positive headroom,
because [`spec/sram.md`](sram.md) ratifies write margin as strictly positive at
every corner and sets no larger minimum.

1. **Nominal devices: shown.**
   [`20270101-060539-30e244e5`](../sim/write-pulse/records/20270101-060539-30e244e5.md)
   has **54 PASS, 0 FAIL, 0 OPEN** over the 27 corners at both offered clocks.
   Every row has matching readback, and all six sampled write cases succeed on
   a grounded far cell under the delivered row drive and bit-line timing. The
   record gives the headroom of each row. The smallest is at least **1.188 V**,
   at `ss/2.970V/25C` on its 8 / 4 ns Liberty pair. That corner has at least
   1.337 V at 8 / 10 ns. These 54 corner/clock combinations are the supported
   ones, in the tested model: the **Limits** below name two simplifications
   that can make the write easier. No write failed at any of them. The nine
   failures at the independent minima applied together (section 2) are
   different clocks, and they stand.
2. **Device mismatch: measured at the limiting corner and, in part, at
   `ss/2.970V/125C` and `tt/3.300V/25C`, with no failed write. OPEN for the
   draws not yet measured.**
   [`20270101-135340-601d59b4`](../sim/write-pulse/records/20270101-135340-601d59b4.md)
   reduces the whole campaign. It includes, unchanged, the draws of the two
   earlier collections, [`20270101-075146-157f4f2f`](../sim/write-pulse/records/20270101-075146-157f4f2f.md)
   and [`20270101-103346-8504e8a7`](../sim/write-pulse/records/20270101-103346-8504e8a7.md).
   The campaign
   samples per-instance mismatch on the six transistors of the far test cell
   under those delivered waveforms. One draw is used for all six write cases
   and all 21 floors. The plan takes both offered clocks at the corner with
   the lowest nominal headroom (`ss/2.970V/25C`), at `tt/3.300V/25C` as a
   typical reference, and at `ss/2.970V/125C`, where the two clocks differ in
   high width. Each population asks for 200 mismatch draws, 4 mismatch-off
   controls and 100 disabled-write controls.
   - **`ss/2.970V/25C`, Liberty pair 8 / 4 ns** (the limiting nominal row,
     at least 1.188 V): 200 of 200 measured draws are written and none fails. Headroom is at least 1.114 V in
     every draw. At 95 % confidence the probability that a sampled cell has
     positive headroom is at least 0.9817 (Clopper-Pearson).
   - **`ss/2.970V/25C`, 8 / 10 ns** (nominal at least 1.337 V): 200 of 200 measured draws are written and none fails.
     Headroom is at least 1.262 V in every draw, and the same
     bound is 0.9817.
   - **`ss/2.970V/125C`, Liberty pair 10 / 6 ns** (nominal at least 1.337 V): **partly
     measured.** 168 of the 200 requested draws have a measurement. All 168 are
     written and none fails, with at least 1.262 V of headroom. At 95 % confidence the probability that a sampled cell has positive
     headroom is at least 0.9783 (Clopper-Pearson, 168 draws).
     The other 32 draws are OPEN.
   - **`ss/2.970V/125C`, 8 / 10 ns** (nominal at least 1.337 V): **partly
     measured.** 184 of the 200 requested draws have a measurement. All 184 are
     written and none fails, with at least 1.262 V of headroom. At 95 % confidence the probability that a sampled cell has positive
     headroom is at least 0.9802 (Clopper-Pearson, 184 draws).
     The other 16 draws are OPEN.
   - **`tt/3.300V/25C`, Liberty pair 6 / 4 ns** (nominal at least 1.568 V): **partly
     measured.** 40 of the 200 requested draws have a measurement. All 40 are
     written and none fails, with at least 1.485 V of headroom. At 95 % confidence the probability that a sampled cell has positive
     headroom is at least 0.9119 (Clopper-Pearson, 40 draws).
     The other 160 draws are OPEN.
   - **`tt/3.300V/25C`, 6 / 10 ns** (nominal at least 1.568 V): **partly
     measured.** 24 of the 200 requested draws have a measurement. All 24 are
     written and none fails, with at least 1.485 V of headroom. At 95 % confidence the probability that a sampled cell has positive
     headroom is at least 0.8575 (Clopper-Pearson, 24 draws).
     The other 176 draws are OPEN.

   In the two complete populations the mismatch-off controls reproduce the
   nominal row in every case, and every disabled-write control fails to
   write (100 of 100 and 100 of 100), which `klt yield`
   detects as degradation. In the four partly measured populations the
   controls read the same way as far as they are measured:
   at `ss/2.970V/125C`, for the Liberty pair its 4 mismatch-off controls reproduce the nominal row and all 48 of its measured disabled-write controls (48 of 100 requested) fail to write;
   for 8 / 10 ns its 4 mismatch-off controls reproduce the nominal row and all 100 of its measured disabled-write controls (100 of 100 requested) fail to write.
   At `tt/3.300V/25C`, for the Liberty pair its 4 mismatch-off controls reproduce the nominal row and all 16 of its measured disabled-write controls (16 of 100 requested) fail to write;
   for 6 / 10 ns its 4 mismatch-off controls reproduce the nominal row and all 16 of its measured disabled-write controls (16 of 100 requested) fail to write.
   `klt yield` detects the degradation in all four. No write failed under mismatch.

   The `ss/2.970V/125C` and `tt/3.300V/25C` samples are partial because the
   fleet admitted few launches during each of the three collections (see the
   records). Their draws are
   independently seeded blocks of the planned populations, so a later
   collection adds the missing blocks to the same stage and seed.

   These are statements about one sampled cell, at the corners and clocks
   sampled, in the tested model. The headroom is a lower bound quantised in steps of 74 mV
   at 2.970 V and 82.5 mV at 3.300 V,
   so the record's fitted mean, standard deviation and Cpk describe a
   staircase. Read the empirical interval. Two hundred draws cannot resolve
   a failure rate below about 2 %, and a partial sample resolves less, so
   this is not an array yield. No numeric
   target yield is ratified ([yield decision](target-yield-decision.md)),
   and nothing is extrapolated to the corners or clocks that were not
   sampled. The record follows the
   [statistical treatment](statistical-treatment-decision.md). The existing
   [grounded-cell Monte Carlo record](../sim/write-margin/mc/records/20261222-153210-bd8afa6f.md)
   measures trip voltage under ideal drive. There is no verified bound
   relating that distribution to headroom with the delivered pulses, so it
   does not cover what is OPEN.

The [delivered-drive mismatch campaign](../sim/write-pulse/README.md#device-mismatch-under-the-delivered-drive)
tests one six-device cell draw across all six write cases and every floor.
Its two controls check nominal agreement and a disabled observer write. From
the nominal rows it selects both clocks at `ss/2.970V/25C`, `tt/3.300V/25C`
and `ss/2.970V/125C`. The fixed-draw fixture check establishes
device-parameter reuse only.

**How the nominal rows were collected.** The
[first attempt](../manifests/artifacts/write-pulse-20270101-041613-226b5583-probe.summary.md)
used the klt 0.10.9 of the fleet's `sim` image. It omits the process sections
and model-file hashes that `writemargin.py check-klt` requires, and the report
was refused. This record then said to wait for a `sim` image with a PyPI
release of klt 0.10.17 or later. The collection did not wait. It ran klt
0.10.17 from its git tag, in a venv local to each job, on the same fleet and
image. The reason for the condition was the missing evidence, and the
unchanged grader accepts these reports as complete.

The mismatch campaign's grader requires every measured row to trace to the
fleet job that produced it. It took only `klt sim --backend batch` reports, so
it refused these nominal reports. It now also takes a `local-parallel` report
found in the collected output of a finished `repo-script` job, after
recomputing the digest of that output and matching the one the job recorded
in its `run.json`
([bench README](../sim/write-pulse/README.md#device-mismatch-under-the-delivered-drive)).
The nominal reports and the mismatch draws both pass that check. A job has
one hour, so each 200-draw population is staged as independently seeded
blocks of 16 draws, one or two blocks per job. The
[image rollout](https://github.com/2AMLogic/klayout-tools/issues/12319) and
[fleet verification](https://github.com/2AMLogic/2am/issues/10621) would let
`klt sim --backend batch` collect the same rows with the job named in each
report.

The [historical record](../sim/write-pulse/records/20261230-091500-a6e0c751.md)
reported 54 passes and 1.188 V on a fixture with a shared high-side resistor
and an added far-cell gate load. It is superseded and supports no row.

The [bench description](../sim/write-pulse/README.md#write-margin-at-the-far-cell),
[fixture generator and grader](../sim/write-pulse/writemargin.py) and
[generated `tb_wrmargin_*` decks](../sim/write-pulse/testbench/) define the
measurement below.

- **Clocks under test.** At every ratified corner, both offered clocks: the
  Liberty `min_pulse_width` pair, and the section 1 high minimum with `CLK` low
  at 10 ns (at `ss/2.970V/125C`, 10 / 6 ns and 8 / 10 ns).
- **Drive.** Copies of the selected row driver's two delivered input waveforms
  drive a `rowdrv` into the extracted centre-fed row at 15 ohm/sq. The
  grounded test cell takes BL's access gate from `WL0__t120` and BLB's from
  `WL0__t19` for both write polarities. During the selected write cycle,
  each observer multiplies both taps by the same window. It rises from 0
  to 1 in the first 0.1 ns after the clock rise, stays at 1, and falls to 0
  in the last 0.1 ns before the next clock rise. The gates receive the full
  tap voltages while the window is at 1. A wordline tail that reaches the
  closing ramp is attenuated there and cut off at the next rise.
- **Bit lines.** Each trial sees the DUT's layout-loaded BL and BLB waveforms
  through its own 111.1 ohm resistors. Ops 1 and 2 each sample a write-0 and
  a write-1 on a previously unwritten word. Op 5 samples both bit 16, which
  holds 1, and bit 17, which switches from 0 to 1. Both masked-write waveforms
  enter the worst-case grade. Each observer starts in the opposite state to
  the target bit.
- **Metric.** Source-side low-line headroom is the highest floor at which
  the cell still writes minus the minimum voltage on the DUT's low bit line
  during the write cycle. The floor applies to the copied DUT waveform on
  the source side of the observer's 111.1 ohm series resistor. The cell's
  access-terminal voltage also reflects the instantaneous drop across
  that resistor. Floors rise from 0 to 0.20 × VDD in steps of 0.10 × VDD, then
  to 0.65 × VDD in steps of 0.025 × VDD. The floor-0 trial takes the actual
  waveform, unclipped (it can undershoot ground), and alone decides a failed
  test-cell write.
  The ladder gives a lower bound on headroom for the tested family of clipped
  source waveforms. Each trial uses the same clock and wordline schedule.
  Raising the floor can remove a bit-line threshold crossing.
- **Limits.** The bench covers nominal devices and uniform clocks. The write
  driver discharges lumped bit-line capacitance in the schematic reduced-array
  DUT. Only the observer path includes bit-line series resistance. The
  grounded test cell uses the schematic `bitcell_6t`. It omits the Q/QB
  interconnect parasitics in the [extracted cell](../sim/pex/extracted-netlist/sram_bitcell_6t.spice).
  The smaller storage-node load can make a short write easier and overstate
  headroom. Every BL and BLB port of the extracted row replicas is held at
  VDD. A falling bit line in a written column can increase channel charge
  in its access transistor as the wordline rises. The fixed bias can therefore
  underestimate the wordline load and give an optimistic rising edge.
  The prior DUT data in ops 1 and 2 is unknown. Only op 5 samples distinct
  known prior values for the same target.

**The write margin at the far cell.** The cell-level record above drives an
ideal wordline, and `sim/clk-pattern` has no wordline wire RC. The far-cell
bench of `spec/wordline-rc-decision.md` (#848) covers that step for the write:
with the same 2 ns pulse applied to both row-driver inputs, the extracted
centre-fed row at 15 ohm/sq writes the far cell at 27 of 27 corners, minimum
write-trip voltage 1.53032 V at `ss/125C/2.97V`
(`sim/wordline-rc/records/20261222-102543-e0cb0aa8.md`). Its limits are its
own: an ideal driver input edge, ideal bit-line sources held through the
wordline decay, and a **floating cell VSS**: it was collected on the untied
bitcell from before #950 and not re-collected (`sim/README.md`). The 1.53032 V
is not a grounded-cell value. On the ideal-wordline control, grounding VSS
lowered the trip voltage at `ss/2.970V/-40C` from 1.76978 V to 1.33762 V
(`sim/vss-tie/records/20261222-143535-cf8844d0.md`). This 2 ns ideal-drive
far-cell bench has not been re-run grounded (the delivered-pulse record above
is a different bench, with grounded test cells).

**What the `wl_en` width does not show.** The 2 ns belongs to a write margin of
the cell, not to a test of the rest of the read or write sequence, so a `wl_en`
pulse of 2 ns or more does not
establish or rule out a part for the wordline pulse in the nine pair failures.
`p = clk_buf AND dn` (`design/netlist/sram_ctrl.spice`, `XXpn` and `XXp`), so
either the delay chain or the fall of `CLK` can end the pulse. The pair record
measures only at the `CLK` pin and `wl_en`: it probes neither `p` nor
`clk_buf`, and so does not show which of the two ended any pulse. The cause of
the nine failures is not established.

A 4 ns low also delays the rise of `wl_en`: `CLK` rise to `wl_en` rise is
1.10 to 1.18 ns at the two `h04_l04` corners, 1.90 ns at `tt/3.300V/25C` on
6 ns / 4 ns, and 2.56 to 4.50 ns at the 9 corners whose pair fails
(section 2). The delay is recorded, not graded.

## 4. Edges with `CEN` high

`sram_ctrl` clocks its input flops and forms the one-shot `p` from the
buffered clock whatever `CEN` is; the registered `CEN` (`en_q`) gates `wl_en`
and the write decode. The gating alone does not show that such an edge is
free of a pulse-width requirement: if a runt `CLK` pulse left the registered
enable stuck, the macro would write on a cycle the integrator meant to be
idle.

**Not shown; the conservative rule applies.** The minimum-pulse bench's
`CEN`-high cycles use the same clock as every other cycle, so a `CEN`-high
edge was never varied on its own. Until a run isolates it, **the minimums of
section 1 apply to every `CLK` edge, whether `CEN` is high or low.** That is
the stricter reading, and the one the Liberty `min_pulse_width` already
encodes, being unconditional. `sim/clk-pattern`'s `idle` variant is the run
that would relax it: five `CEN`-high cycles between an active read and two
reads of the words written earlier, carrying a 0.5 ns high, a 1 ns high, a
10 ns high after a 1 ns low, no edge at all and a 3 ns high, with `GWEN` and
`WEN` low throughout so that a stuck registered enable would write zeros over
`0xFFFFBEEF`. It exists at the 20 fF stand-in only, where its single-corner
local probe at `tt/3.300V/25C` passed; one corner does not make the rule, and
nothing of it was run at the layout-derived load.

## 5. A single short or stretched phase between normal cycles

The minimum-pulse sweep uses one uniform clock for the whole run. A clock
handover is more likely to produce one altered phase between otherwise
normal 10 ns cycles.

**Not covered.** Every run behind sections 1 to 4 uses one uniform clock for
the whole transient. A clock handover that alters one phase between normal
cycles (one short low before the first edge from the new source, or one
stretched phase while the switch settles) has not been run: neither the
minimums of section 1 nor any smaller width is shown for a single phase, and
the longest phases any run shows are 14 ns high and 10 ns low on a uniform
clock. `sim/clk-pattern`'s `phase` variant is the run that would close this:
10/10 ns with one 8 ns high, one 6 ns low, one 100 ns low and one 100 ns high,
each alone between normal cycles. It exists at the 20 fF stand-in only, where
its single-corner local probe at `tt/3.300V/25C` passed; one corner is not a
bound.

## 6. Setup and hold against `CLK`

**The bound is the Liberty arc.** Each of the 27 `views/liberty/` files
carries, against the `CLK` rising 50 % crossing:

| Pin | `setup_rising` | `hold_rising` | Polarity exercised |
|---|---|---|---|
| `A` | 0.00 ns, read and write | 0.75 ns, read and write | rise and fall |
| `CEN` | 0.00 ns, read and write | 0.75 ns, read and write | setup: falling input; hold: rising input |
| `GWEN` | 0.00 ns, read and write | 0.75 ns, read and write | a rise against the read bracket, a fall against the write bracket |
| `D` | -0.60 to -0.20 ns | 0.30 to 0.80 ns | rise and fall (`arc_d`, `arc_d_zero`) |
| `WEN` | -0.60 to -0.20 ns | 0.40 to 0.70 ns | setup: falling input; hold: rising input |

Setup is the latest arrival that passed (negative: the pin may settle that
long **after** the edge); hold is the earliest departure that passed. Use
each corner's own file; the ranges above are the corners' extremes.

**Unconstrained, because not exercised.** The Liberty carries no constraint
for a `CEN` rise in setup or a `CEN` fall in hold, nor for a `WEN` rise in
setup or a `WEN` fall in hold. A reader reports no check for those four; the
opposite polarity's number is not a substitute for them. **The timing views
are not signoff-usable for these four polarities.**

**Measurement limits** (`sim/macro-timing/README.md`, "What each bracket
covers"):

- `A`, `CEN` and `GWEN` are bracketed only to a 0.75 ns window (offsets 0 and
  +0.75 ns); `D` and `WEN` to 0.1 ns. The `A`, `CEN`, `GWEN` numbers are the
  window's ends, not resolved limits.
- The address moved as a group (`0xA7 <-> 0x3C`), so `A[2]`, `A[5]` and
  `A[6]` never transition in these trials; each `D` and `WEN` bit supplied
  one grid offset, so a bit's offset and its position are confounded.
- Characterized at `CLK` 10 ns high / 10 ns low, one input slew (0.1 ns ramp),
  ideal input sources, and the reduced array (three rows populated, a 20 fF
  stand-in per bit line). The brackets at the minimum pulse widths of
  section 1 are not measured. What the minimum-pulse bench itself applied
  passed at every stated width: inputs change `min(6, low - 1)` ns before the
  edge (3 ns at a 4 ns low) and hold through the following cycle.
- Schematic level, nominal devices, no wire RC; not a Monte Carlo result.

## Clock period

*Added 2026-12-29 (issue #1027). It reads existing records and adds no
simulation.*

**Demonstrated: 10 ns high and 10 ns low (a 20 ns period), passing at all 27
corners** at the layout-derived bit-line load
(`sim/macro-smoke/records/20261222-033529-7051582.md`). This is a period that
was run, **not the minimum period**. The record reports the seven expected
words and states no clock; the clock is the stimulus: `V1CLK` in
`sim/macro-smoke/testbench/tb_macro_write_read_blload.klt.spice`, and
`PERIOD = 20.0`, `CLK_HIGH = 10.0` in `sim/macro-smoke/smoke.py`. The record
itself claims no pulse width, cycle time or access time.

Conditions of that run:

- schematic netlist, at all 27 corners, with nominal devices;
- reduced array (rows 0, 15 and 41 populated), with the layout-derived lumped
  load on each bit line and **no bit-line series resistance**;
- one data pattern sequence, written to and read from two addresses (`0xA7`,
  `0x3C`);
- `Q` sampled 9 ns after the edge (`SAMPLE`), inputs changing 6 ns before the
  edge (`SETUP`), 0.1 ns ramps.

**Shortest passing period among the clocks run.** Each row is one uniform
clock that passed with both phases applied, at the same load:

| `CLK` high / low | Period | Corners | Where it passed |
|---|---|---|---|
| 4 / 4 ns | 8 ns | 2: `ff/3.300V/-40C`, `ff/3.630V/-40C` | the pair record (section 2) |
| 6 / 4 ns | 10 ns | the 14 other corners that pass their own 6 / 4 ns pair | the pair record |
| 8 / 4 ns | 12 ns | 2: `ss/2.970V/25C`, `ss/3.630V/125C` | the pair record |
| 8 / 6 ns | 14 ns | the 8 corners other than `ss/2.970V/125C` that fail their own pair | the pair record's all-corner run |
| 10 / 6 ns | 16 ns | 1: `ss/2.970V/125C` | the low-axis run of the layout-load sweep record |

**No minimum period is derived, at any corner.**

- The shortest passing period is not bracketed. At the 9 corners that fail
  their own pair, shorter combinations were never run (6 / 6 ns or 8 / 4 ns
  where 6 / 4 ns fails, or 8 / 8 ns at `ss/2.970V/125C`). At the 18 corners
  that pass their own pair, those are the two per-phase minima, but no width
  below 4 ns was run, nor a width below a corner's minimum with the other
  phase shorter than 10 ns. A shorter period is neither shown to work nor
  shown to fail.
- `min_period` says that every clock at or above the value works (with the
  pulse widths met). Only the clocks listed above and in the two sweep records
  were run, and the cause of the pair failures is not established
  (section 3), so passing and failing clocks cannot be interpolated between.

So the table above is **not** a table of minimum periods, and no Liberty view
carries `min_period`. A view's two `min_pulse_width` values still imply a
period equal to their sum, with the limit of "Amendment 2026-12-29". A minimum
would need runs that sweep both phases together until each corner fails.

## Not covered

- Any pair of both phases under 10 ns outside the runs in section 2.
- The stand-in's pair variants (never collected), and the `phase` and `idle`
  shapes at the layout-derived load (generated at the stand-in only).
- Bit-line series resistance: every width here is at the layout's lumped
  capacitance, with about 110 ohm per line not modelled.
- Any `CLK` width below 4 ns on either phase, and any width between the 2 ns
  grid points.
- The upper end of the pulse-width claim: the longest uniform phases swept
  are 14 ns high and 10 ns low. A uniform clock slower than that, and any
  single phase stretched beyond it, was not run.
- A `CEN`-high edge on its own (section 4) and a single altered phase between
  normal cycles (section 5).
- Post-layout timing: every number here is schematic-level on the reduced
  array.
- A minimum period: the records do not support one ("Clock period"), no
  Liberty view states `min_period`, and this record ratifies none.
- Setup/hold polarities listed above as unconstrained: the timing views are
  not signoff-usable for them.
- `CLK` slew: every width is at one 0.1 ns ramp from an ideal source
  (`BCLK`). A slower or unequal edge, such as a clock handover or a real
  clock tree delivers, was not run.
- PDK revision: the fleet workers carry no revision stamp
  (`pdk_stamp_comparison: not_comparable` on the reports); the model library's
  hash matching the submitting host's is the only check.
- Device mismatch: every width and arc here is nominal-device. The one
  mismatch result is far-cell write headroom at the two offered clocks of
  `ss/2.970V/25C` (section 3), and it samples the test cell only. The sense latch
  that a shortened access has to drive has a mismatch-driven input-referred
  offset spread (`sim/sa-offset/mc/records/20261221-195243-52c52c32.md`), and no
  Monte Carlo run varies the `CLK` width.

## Relation to the stale statements

- `spec/area-clock-pulse-power-decision.md` carries the minimum clock pulse
  as "not yet measured", dated `68654da` (2026-10-29). That was true as of
  its own date; `sim/min-clock-pulse` has measured it since, on the current
  netlist in `records/20261222-123251-f385d44c.md` and at the layout-derived
  load in `records/20261226-022307-4771ff4c.md`. Its dated table is left as written
  and its addenda point here. The row stays *recorded, no pass threshold*:
  this record states what was swept, it does not turn the row into a Signoff
  criterion.
- `spec/macro-interface-decision.md` says the Liberty view "cannot state
  [setup/hold] until a real sense path is simulated", written when the
  netlist had no sense path. The sense path exists, `sim/macro-timing` has
  measured the arcs on it (#559, #840, re-collected on the current netlist by
  #939), and the 27 Liberty views carry them. What that sentence still
  forbids stands: no minimum cycle time or clock-to-`Q` target is ratified,
  and none is ratified here.

## What this record changes

- `spec/sram.md` gains a References entry for this record.
- `spec/README.md` gains an entry.
- `spec/area-clock-pulse-power-decision.md` and
  `spec/macro-interface-decision.md` each gain a dated addendum pointing
  here; their original text is unchanged.
- A new bench, `sim/clk-pattern/`, its generated decks attested in
  `sim/testbenches.signoff.json`, and the stored single-corner probes of its
  decks (sections 2 to 5).
- The generated Liberty header states the conditions of the pulse-width
  sweeps and points to section 2 for the combined-clock results.

## What this record does not change

- Any ratified row, corner, axis or Signoff threshold in `spec/sram.md`. The
  minimum clock pulse stays *recorded, no pass threshold*; no clock period,
  frequency or cycle time is ratified; `spec/write-pulse-width-decision.md`'s
  2 ns is unchanged.
- The Liberty timing arcs and `min_pulse_width` tables. (The tables were
  changed later, by issue #1104: "Amendment 2026-12-29".)
- Any committed `sim/` record. Nothing measured before is re-read, relaxed or
  removed.

## Amendment 2027-01-01, device mismatch, third collection (issue #1006)

`sim/write-pulse/records/20270101-135340-601d59b4.md` reduces the whole mismatch campaign. It
keeps every draw of the two earlier collections unchanged. At `ss/2.970V/125C`
the partial sample grows to 168 of the 200 requested draws at the 10 / 6 ns
Liberty pair and 184 of 200 at 8 / 10 ns. At `tt/3.300V/25C` a partial sample
is added: 40 of 200 at the 6 / 4 ns Liberty pair and 24 of 200 at
6 / 10 ns, with mismatch-off controls that reproduce the nominal rows. Every
measured draw is written, with at least 1.262 V at `ss/2.970V/125C` and
1.485 V at `tt/3.300V/25C`. The draws not yet measured at those two corners
stay OPEN, so criterion 3 is not closed. The fleet's shared vCPU budget again
admitted few launches; the record lists what did not run. No ratified row,
Liberty value or earlier record changes.

## Amendment 2027-01-01, device mismatch, second collection (issue #1006)

`sim/write-pulse/records/20270101-103346-8504e8a7.md` reduces the whole mismatch campaign. It
keeps the two `ss/2.970V/25C` populations of the first collection unchanged and
adds a partial sample at `ss/2.970V/125C`: 56 of the 200 requested draws are
measured at the 10 / 6 ns Liberty pair and 104 of 200 at 8 / 10 ns. Every
measured draw is written, with at least 1.262 V. The draws not yet measured
there and both populations at `tt/3.300V/25C` stay OPEN, so criterion 3 is not
closed. The fleet's shared vCPU budget admitted few launches during the
collection; the record lists what did not run. No ratified row, Liberty value
or earlier record changes.

## Amendment 2027-01-01, device mismatch (issue #1006)

`sim/write-pulse/records/20270101-075146-157f4f2f.md` measures far-cell write headroom with
per-instance mismatch on the test cell at `ss/2.970V/25C`, the corner with the
lowest nominal headroom: 200 of 200 measured draws are written at the 8 / 4 ns
Liberty pair and 200 of 200 at 8 / 10 ns, with at least 1.114 V. The
plan's other four populations (`tt/3.300V/25C` and `ss/2.970V/125C`, both
clocks) have no draws and stay OPEN, so criterion 3 is not closed. The
mismatch grader now also takes `repo-script` fleet jobs (section 3). No
ratified row, Liberty value or earlier record changes.

## Amendment 2027-01-01 (issue #1006)

`sim/write-pulse/records/20270101-060539-30e244e5.md` measures far-cell write
headroom for nominal devices at the two offered clocks of each corner: 54 PASS,
at least 1.188 V. Device mismatch under the delivered drive stays OPEN
(section 3). The collection used a job-local klt 0.10.17, not the `sim` image
release this record had named as its condition. No ratified row, Liberty value
or earlier record changes.

## Amendment 2026-12-30, write margin (issue #1006)

Criterion 3 stays OPEN pending both the corrected 54-row nominal collection
and Monte Carlo evidence for the far cell under delivered drive. Section 3
records the earlier measurement and the circuit corrections.

## Amendment 2026-12-30 (issue #1006)

`sim/write-pulse/records/20261230-050300-e6bbf31a.md` measures the pulse the
write path receives at the two offered clocks of each corner, with matching
readback. Write margin under that pulse stays OPEN at all 27 corners
(section 3). No ratified row, Liberty value or earlier record changes.

## Amendment 2026-12-29 (issue #1104)

The `min_pulse_width` group of each Liberty view now states a `CLK` high / low
pair recorded **passing with both applied** at the layout-derived load, so
that a timing tool is not given a combination measured to fail:

- 18 corners: the corner's two per-phase minima (its `PASS` row in
  `sim/clk-pattern/records/20261226-022308-4771ff4c.md`).
- 8 corners: 8 ns / 6 ns, that record's run that fails only at
  `ss/2.970V/125C`.
- `ss/2.970V/125C`: 10 ns / 6 ns, the low-axis point of
  `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md`.

This changes no measured value, ratified row or threshold, and adds no
simulation. The per-phase minima of this record's tables stand as measured.
`min_pulse_width` implies that every wider clock passes; that is not shown.

## Amendment 2026-12-26 (issue #1010)

The #1009 text withdrew every `CLK` width as an integrator bound because the
sweep had run at a 20 fF bit-line stand-in, about 40 % of the wire
capacitance extracted from the layout, and had no pair collection. This
amendment incorporates two records:

- `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md`: the same grid at the
  layout-derived load, all 27 corners, 243 corner-runs. No row of the
  per-corner table and no per-axis pass/fail map moved against the stand-in's
  record, so each phase's minimum (section 1) is now shown at the layout's
  capacitance and is offered as a bound **alone, the other phase at 10 ns**.
  The Liberty tables are left as they are, their numbers being these.
- `sim/clk-pattern/records/20261226-022308-4771ff4c.md`: the stated pairs applied
  together at the same load, 53 corner-runs. 18 corners pass their own pair
  and 9 fail it (section 2). The 8 ns / 6 ns run passes at 26 corners and
  fails at `ss/2.970V/125C`. The `wl_en` pulse at the stated pairs is
  measured and is at least 2 ns at every corner; the width at the row driver
  and wordline is not measured, and the cause of the failures is not
  established (section 3).

Sections 4 and 5 are unchanged: neither shape has run at 27 corners at
either load. The stand-in's pair variants remain uncollected, so the
amendment says nothing about the 9 failing pairs at the stand-in.

## Ratification mechanism

Per 2AMLogic/2am#357 (2026-08-19 operator ruling), ratification-via-PR is
standing policy for this repository: the operator's approval of the PR is the
ratification act. This record is proposed, and does not claim ratification
itself.

## References

- `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md` — the per-corner
  minimum `CLK` high and low width at the layout-derived bit-line load
  (#1010); `sim/min-clock-pulse/records/20261222-123251-f385d44c.md` — the
  same sweep at the 20 fF stand-in (#939 re-collection of #328's sweep), the
  record the Liberty views read; `sim/min-clock-pulse/README.md` — the
  sweep's shape.
- `sim/clk-pattern/records/20261226-022308-4771ff4c.md` — the stated pairs applied
  together at the layout-derived load (#1010);
  `sim/clk-pattern/README.md` — the bench for the clock shapes of sections 2
  to 5 (issue #1006), and
  `manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.summary.md` —
  its four single-corner local probes of the stand-in decks.
- `manifests/artifacts/min-clock-pulse-20261226-022307-4771ff4c.summary.md`,
  `manifests/artifacts/clk-pattern-20261226-022308-4771ff4c.summary.md` — the
  stored raw run output of the two records above.
- `sim/pex/bitline-load/README.md`,
  `sim/macro-smoke/records/20261222-033529-7051582.md` — the layout-derived
  bit-line load and the macro's read at it on a 10 ns / 10 ns clock.
- `sim/macro-smoke/records/20261222-033730-7051582.md` — the control block's
  pulse widths on a 10 ns clock.
- `sim/write-margin/records/20261222-140213-5fd05e0a.md`,
  `spec/write-pulse-width-decision.md` — the 2 ns write margin.
- `sim/wordline-rc/records/20261222-102543-e0cb0aa8.md`,
  `spec/wordline-rc-decision.md` — the same margin at the far cell of the
  extracted wordline.
- `sim/write-pulse/records/20261230-050300-e6bbf31a.md`,
  `sim/write-pulse/records/20270101-060539-30e244e5.md`,
  `sim/write-pulse/README.md` — the delivered write pulse, and far-cell write
  headroom under it for nominal devices (#1006).
- `sim/macro-timing/records/20261222-123250-f385d44c.md`,
  `sim/macro-timing/records/20261222-123920-f385d44c.md`,
  `sim/macro-timing/README.md`, `views/gen_liberty.py` (`CONSTRAINT_ARCS`) —
  the setup/hold brackets behind the Liberty arcs.
- `views/liberty/sram_256x32__<corner>.lib` — the arcs and the
  `min_pulse_width` tables.
- `spec/area-clock-pulse-power-decision.md`, `spec/macro-interface-decision.md`
  — the records whose dated statements this one supersedes in reading.
