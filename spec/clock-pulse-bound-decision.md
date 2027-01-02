# Decision record: the `CLK` pulse widths shown so far, and the input setup/hold bound

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy: the operator's PR approval is the ratification act).
**Part of**: #1006. Its write-margin criterion is met in the tested model
(section 3).
**Amends**: nothing ratified. `spec/sram.md` keeps the minimum clock pulse as
*recorded, no pass threshold*.
**Rewritten**: 2027-01-02. No bound or measured value changed
([history](#history)).

This page says which `CLK` widths, clock period and setup/hold values an
integrator can design against, and what the evidence leaves out. It covers the
macro as delivered: `design/netlist/sram_256x32.spice` at `70515821`.

## Answer

**Use each corner's Liberty view: its `min_pulse_width` pair and its setup and
hold arcs.** The shortest single clock that passed at all 27 corners is 10 ns high
and 6 ns low ([Clock period](#clock-period)).

**What the Liberty views (`views/liberty/`) may not be used to sign off:**

- **Four input edges have no check:** `CEN` rise in setup, `CEN` fall in hold,
  `WEN` rise in setup and `WEN` fall in hold. A clean timing report says nothing
  about them (section 6).
- **A minimum period.** None is known, and no view states `min_period`.
- **Every wider clock.** `min_pulse_width` implies that any wider clock works.
  Only the clocks listed here were run.
- **Array yield.** The write results in section 3 are for one far cell in a
  simplified model.

| Quantity | What is stated | Evidence |
|---|---|---|
| `CLK` high width, per corner | 4, 6 or 8 ns (section 1), each shown **alone, `CLK` low at 10 ns**, at the 20 fF and the layout-derived bit-line load. The layout-derived load omits about 110 ohm of bit-line series resistance per line and uses nominal devices only | `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md` (layout-derived), `sim/min-clock-pulse/records/20261222-123251-f385d44c.md` (20 fF) |
| `CLK` low width, per corner | 4 ns, or 6 ns at `ss/2.970V/125C`, each shown **alone, `CLK` high at 10 ns**, at the 20 fF and the layout-derived bit-line load. The layout-derived load omits about 110 ohm of bit-line series resistance per line and uses nominal devices only | `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md`, `sim/min-clock-pulse/records/20261222-123251-f385d44c.md` |
| The two together, per corner | **The corner's own pair is not a bound at 9 corners.** At the layout-derived load 18 of 27 corners pass their own pair and nine fail. At every corner the Liberty view states a pair that passed there (section 2) | `sim/clk-pattern/records/20261226-022308-4771ff4c.md` |
| The write at the minimum high width | The shortest `wl_en` pulse at each corner's own pair is 2.46 to 4.84 ns. At the two clocks offered per corner, both row-driver inputs overlap for at least 2.6 ns and the far cell is written with at least 1.188 V of headroom for nominal devices. Every mismatch draw at the three sampled corners is also written (section 3) | `sim/write-pulse/records/20261230-050300-e6bbf31a.md`, `sim/write-pulse/records/20270101-060539-30e244e5.md`, `sim/write-pulse/records/20270101-204746-71318898.md` |
| An edge with `CEN` high | The same widths apply to every edge, `CEN` high or low | section 4 |
| One altered phase between normal cycles | **Not covered.** Every run uses one uniform clock | section 5 |
| `CEN`, `GWEN`, `WEN`, `A`, `D` against `CLK` | The corner's Liberty `setup_rising` and `hold_rising` arcs. One bound for all 27 corners: setup at least 0.00 ns and hold at least 0.75 ns for `A`, `CEN`, `GWEN`; setup at least -0.20 ns and hold at least 0.80 ns for `D`; setup at least -0.20 ns and hold at least 0.70 ns for `WEN`. **No constraint** for a `CEN` rise in setup, a `CEN` fall in hold, a `WEN` rise in setup or a `WEN` fall in hold | the corner's file in `views/liberty/`, section 6 |

## 1. Minimum `CLK` high and low width

A width is the time between the 50 % crossings at the `CLK` pin, driven by an
ideal source with 0.1 ns ramps. Each value is the smallest swept width at which
the macro completed the `sim/macro-smoke` sequence: two writes, a masked write,
an idle cycle and five reads, with every sampled bit correct and defined.

| `CLK` high | `CLK` low | Corners |
|---|---|---|
| 4 ns | 4 ns | `ff/3.300V/-40C`, `ff/3.630V/-40C` |
| 6 ns | 4 ns | every corner not named in another row (20 corners) |
| 8 ns | 4 ns | `tt/2.970V/125C`, `ss/2.970V/25C`, `ss/3.300V/125C`, `ss/3.630V/125C` |
| 8 ns | 6 ns | `ss/2.970V/125C` |

**How the widths were found.** Each phase was swept alone with the other at
10 ns: high at 4, 6, 8, 10, 12 and 14 ns, low at 4, 6, 8 and 10 ns. The table is
the same at both bit-line loads. Nothing below 4 ns or between grid points was
run, so "4 ns" means that 4 ns passed, not that 3 ns fails.

**A high width that failed is not shown to be too short for the macro.** The
bench samples `Q` 1 ns before `CLK` starts to fall
([`SAMPLE = high - 1`](../sim/min-clock-pulse/README.md#what-is-swept), counted
from the start of the rising ramp). A 4 ns high is therefore sampled 2.95 ns
after the rising 50 % crossing, and a 6 ns high 4.95 ns after it. The
`CLK`-to-`Q` delay in the Liberty views is measured from the same crossing, on a
10 / 10 ns clock with 20 fF on each bit line and on `Q`. By that delay, `Q`
crosses 50 % after the sample at 26 of the 30 failing points, and less than
0.05 ns before it at the other 4. At every passing point it crosses at least
0.2 ns before the sample. The high minimums may therefore reflect read delay and
not a pulse-width limit. The delays come from a different bench with a lighter
bit-line load, so this is a comparison and not a measured cause. No shorter
width is shown to work.

**The load.** The [layout-derived load](../sim/pex/bitline-load/README.md) is
51.576794 fF of wire plus 61 off access devices on each bit line. It leaves out
about 110 ohm of series resistance per line. The array is reduced to three
populated rows of schematic cells.

## 2. The two widths applied together

`sim/clk-pattern/records/20261226-022308-4771ff4c.md` ran each corner's own pair
from section 1 as one uniform clock, and 8 / 6 ns at all 27 corners, at the
layout-derived load. **18 corners pass their own pair and 9 fail:**

| Pair (high / low) | Corners that fail it | Corners that pass it |
|---|---|---|
| 4 / 4 ns | none | `ff/3.300V/-40C`, `ff/3.630V/-40C` |
| 6 / 4 ns | `ff/2.970V/125C`, `tt/2.970V/25C`, `tt/3.300V/125C`, `tt/3.630V/125C`, `ss/2.970V/-40C`, `ss/3.300V/25C` | the other 14 corners whose pair it is |
| 8 / 4 ns | `tt/2.970V/125C`, `ss/3.300V/125C` | `ss/2.970V/25C`, `ss/3.630V/125C` |
| 8 / 6 ns (run at all 27) | `ss/2.970V/125C`, whose own pair it is | the other 26 |

**The Liberty views avoid the nine failing pairs** (#1104). They state the
corner's own pair at the 18 corners that pass it, 8 / 6 ns at eight of the other
nine, and 10 / 6 ns at `ss/2.970V/125C`. Each pair passed with both phases
applied.

**The cause of the nine failures is not established.** All five reads are wrong
at those corners and both hold samples are right. The
[per-read diagnosis](../sim/clk-pattern/pair-failures.md) lists the bits and the
possible causes, including a sample taken before the read settles. The failing
corners are not simply the slowest, so process, supply and temperature alone do
not tell a reader which pairs are safe.

**Not run:** other pairs with both phases under 10 ns, and these pairs at all
27 corners with the 20 fF load.

## 3. The wordline pulse at the minimum high width

The ratified write margin is a cell margin at a 2 ns pulse
([decision](write-pulse-width-decision.md)). It covers the macro only while the
macro's own write pulse is at least 2 ns. In `sram_ctrl` the pulse ends when its
delay chain runs out or when the buffered clock falls, whichever comes first, so
a short `CLK` high can shorten it.

**The pulse is long enough at both clocks offered per corner.** These are the
corner's Liberty pair, and its section 1 high minimum with 10 ns low.

| Where | Shortest pulse at VDD/2 | Clocks | Record |
|---|---|---|---|
| `wl_en`, upstream of the row driver | 2.46 to 4.84 ns | each corner's own pair | `sim/clk-pattern/records/20261226-022308-4771ff4c.md` |
| Overlap of both selected row-driver inputs | 2.606 to 6.098 ns | both offered clocks, 54 of 54 pass | `sim/write-pulse/records/20261230-050300-e6bbf31a.md` |

The second row includes the 18 pairs that pass in section 2. At the nine failing
pairs only `CLK` and `wl_en` were probed. Their `wl_en` pulses are 3.00 to
4.84 ns, which neither blames nor clears the wordline pulse.

**The far cell is written at all 54 corner and clock combinations, for nominal
devices**, with at least **1.188 V** of headroom
([record](../sim/write-pulse/records/20270101-060539-30e244e5.md)). The smallest
is at `ss/2.970V/25C` on its 8 / 4 ns Liberty pair. `spec/sram.md` asks only for a
positive margin.

Headroom is how far the low bit line can be raised before the write fails. It is
measured on the source side of a 111.1 ohm series resistor, on a grounded test
cell that sees the macro's own row drive and bit-line waveforms. It is a lower
bound, in steps of 0.025 × VDD.

**Every device-mismatch draw is also written**
([record](../sim/write-pulse/records/20270101-204746-71318898.md)). Each draw
varies the six transistors of the far test cell. The corners are the one with
the least nominal headroom, a typical one, and `ss/2.970V/125C`, where the two
clocks differ in high width.

| Corner | `CLK` high / low | Draws written | Smallest headroom, at least | Nominal headroom, at least |
|---|---|---|---|---|
| `ss/2.970V/25C` | 8 / 4 ns (Liberty) | 200 of 200 | 1.114 V | 1.188 V |
| `ss/2.970V/25C` | 8 / 10 ns | 200 of 200 | 1.262 V | 1.337 V |
| `ss/2.970V/125C` | 10 / 6 ns (Liberty) | 200 of 200 | 1.262 V | 1.337 V |
| `ss/2.970V/125C` | 8 / 10 ns | 200 of 200 | 1.262 V | 1.337 V |
| `tt/3.300V/25C` | 6 / 4 ns (Liberty) | 200 of 200 | 1.485 V | 1.568 V |
| `tt/3.300V/25C` | 6 / 10 ns | 200 of 200 | 1.485 V | 1.568 V |

In each row all 4 mismatch-off controls match the nominal result, and all 100
controls with the write disabled fail to write, as they should. For each row, the
95 % lower bound on the share of cells with positive headroom is 0.9817
(Clopper-Pearson). 200 draws cannot resolve a failure rate below about 2 %, so
this is not an array yield, and no target yield is ratified
([decision](target-yield-decision.md)). Headroom moves in steps of 74 mV at
2.970 V and 82.5 mV at 3.300 V, so do not use the record's fitted mean, sigma or
Cpk.

**Limits of the far-cell model:**

- Two simplifications can make the write look easier. The test cell is the
  schematic `bitcell_6t`, without the `Q`/`QB` wiring of the
  [extracted cell](../sim/pex/extracted-netlist/sram_bitcell_6t.spice). The bit
  lines of the extracted row are held at VDD, which can understate the wordline
  load.
- The write driver discharges a lumped bit-line capacitance. The effect of
  bit-line resistance on the driver is not modelled.
- Mismatch covers only the test cell, at three corners. The write driver, row
  driver and sense path are nominal.
- The target cell's previous data is known only for the masked write (op 5).

The [bench README](../sim/write-pulse/README.md#write-margin-at-the-far-cell)
describes the circuit, the grading and how the runs were collected.

**An earlier far-cell bench** applied an ideal 2 ns pulse to the row driver. It
writes at 27 of 27 corners, with a minimum trip voltage of 1.53032 V at
`ss/125C/2.97V` (`sim/wordline-rc/records/20261222-102543-e0cb0aa8.md`). Its
bit-line sources were ideal and held through the wordline decay, and its cell
VSS was floating, so do not quote that voltage for the grounded cell.

## 4. Edges with `CEN` high

**The section 1 widths apply to every `CLK` edge, whether `CEN` is high or
low.** `sram_ctrl` clocks its input flops on every edge. If a very short pulse
left the registered enable stuck, the macro could write in a cycle meant to be
idle. No 27-corner run isolates a `CEN`-high edge. The `idle` variant of
`sim/clk-pattern` would. It has passed only a single-corner probe at
`tt/3.300V/25C` with the 20 fF load
([summary](../manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.summary.md)).

## 5. A single short or stretched phase between normal cycles

**Not covered.** A clock handover can shorten or stretch one phase between
normal cycles, and every run behind this page uses one uniform clock. The `phase`
variant of `sim/clk-pattern` would test it. It too has passed only the
single-corner probe. The longest phases swept are 14 ns high and 10 ns low.

## 6. Setup and hold against `CLK`

**The bound is the Liberty arc of the corner.** Times are relative to the 50 %
crossing of the rising `CLK` edge. The ranges are over the 27 views:

| Pin | `setup_rising` | `hold_rising` | Edges measured |
|---|---|---|---|
| `A` | 0.00 ns | 0.75 ns | rise and fall |
| `CEN` | 0.00 ns | 0.75 ns | setup: fall; hold: rise |
| `GWEN` | 0.00 ns | 0.75 ns | rise for reads, fall for writes |
| `D` | -0.60 to -0.20 ns | 0.30 to 0.80 ns | rise and fall |
| `WEN` | -0.60 to -0.20 ns | 0.40 to 0.70 ns | setup: fall; hold: rise |

Setup is the latest arrival that passed. A negative value means the input may
settle after the edge. Hold is the earliest departure that passed.

**Four edges are not measured, so the views have no check for them:** `CEN` rise
in setup, `CEN` fall in hold, `WEN` rise in setup and `WEN` fall in hold (#1015).
Do not substitute the opposite edge's value.

**Limits** ([bench README](../sim/macro-timing/README.md)):

- `A`, `CEN` and `GWEN` were tried at 0 and +0.75 ns only. `D` and `WEN` were
  swept in 0.1 ns steps.
- The address moved between `0xA7` and `0x3C`, so `A[2]`, `A[5]` and `A[6]` never
  switched. Each `D` and `WEN` bit supplied one offset, so differences between
  bits are not separated from the offset.
- The clock was 10 / 10 ns with 20 fF on each bit line, one 0.1 ns input slew,
  nominal devices and no wire RC. #1013 tracks the layout-derived load. Setup and
  hold at the section 1 widths are not measured. There, inputs changed
  `min(6, low - 1)` ns before the edge and held through the next cycle.

## Clock period

**Shortest clock shown at all 27 corners: 10 ns high and 6 ns low, a 16 ns
period**, at the layout-derived load (`h10_l06` in
`sim/min-clock-pulse/records/20261226-022307-4771ff4c.md`). It is a clock that was
run, **not the minimum period**.

| `CLK` high / low, run at all 27 corners | Period | Corners that pass |
|---|---|---|
| 4 / 10 ns | 14 ns | 2: `ff/3.300V/-40C`, `ff/3.630V/-40C` |
| 8 / 6 ns | 14 ns | 26; fails at `ss/2.970V/125C` |
| 10 / 4 ns | 14 ns | 26; fails at `ss/2.970V/125C` |
| 6 / 10 ns | 16 ns | 22; fails at the five corners whose high minimum is 8 ns |
| **10 / 6 ns** | **16 ns** | **27** |
| 8 / 10 ns, 10 / 8 ns | 18 ns | 27 each |
| 10 / 10 ns | 20 ns | 27; also `sim/macro-smoke/records/20261222-033529-7051582.md` |

In the 10 / 6 ns run, `Q` was sampled 9 ns after the edge and inputs changed 5 ns
before it. The run used one data sequence at two addresses (`0xA7`, `0x3C`), with
the circuit limits of section 1. The Liberty delays, setup and hold were measured
at 10 / 10 ns. Far-cell write headroom was measured at 10 / 6 ns only at
`ss/2.970V/125C`.

**Shortest passing period at each corner, among the clocks run** (both phases
applied, layout-derived load):

| `CLK` high / low | Period | Corners |
|---|---|---|
| 4 / 4 ns | 8 ns | 2: `ff/3.300V/-40C`, `ff/3.630V/-40C` |
| 6 / 4 ns | 10 ns | the 14 corners that pass it as their own pair |
| 8 / 4 ns | 12 ns | 2: `ss/2.970V/25C`, `ss/3.630V/125C` |
| 8 / 6 ns | 14 ns | the 8 corners other than `ss/2.970V/125C` that fail their own pair |
| 10 / 6 ns | 16 ns | 1: `ss/2.970V/125C` |

**These are not minimum periods.** At every corner some shorter combinations were
never run, and passing clocks cannot be interpolated while the cause of the pair
failures is unknown. A minimum needs runs that shorten both phases together
until each corner fails.

## Not covered

- Any width below 4 ns, between the 2 ns grid points, or longer than 14 ns high
  or 10 ns low.
- Any `CLK` edge rate but the 0.1 ns ramp. A real clock tree or a clock handover
  is slower.
- Post-layout timing. All of this is schematic-level on a reduced array, with
  the lumped loads stated above.
- Device mismatch in any width or arc. The sense latch has a mismatch offset
  (`sim/sa-offset/mc/records/20261221-195243-52c52c32.md`), and no Monte Carlo run
  varies the `CLK` width.
- The PDK revision on the fleet workers, which carry no revision stamp. The model
  library's hash is checked instead.

## History

Git keeps the full text of each version.

| Date | Issue | Change |
|---|---|---|
| 2026-12-24 | #1006 | First version |
| 2026-12-26 | #1010 | Widths and pairs measured at the layout-derived load |
| 2026-12-29 | #1104 | Liberty `min_pulse_width` changed to pairs that passed together |
| 2026-12-29 | #1027 | Clock period added |
| 2026-12-30 to 2027-01-01 | #1006 | Delivered write pulse, then far-cell headroom for nominal devices and under mismatch |
| 2027-01-01 | #2588 | 10 / 6 ns named as the shortest clock shown at all 27 corners |
| 2027-01-02 | #2707 | Rewritten: amendments folded in, `Q` sample time stated |
