# Decision record: the `CLK` pulse widths shown so far, and the input setup/hold bound

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy — the operator's PR approval is the ratification act; see
"Ratification mechanism" below)
**Part of**: #1006 ("spec: state minimum clock pulse and input setup/hold
bounds an integrator can design against"); its criteria 1 to 3 are not met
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
views carry setup/hold arcs, but no decision record said which numbers are
the bound, what they leave uncovered, or whether an edge with `CEN` high
needs any pulse width at all.

## Answer

For the macro as delivered (`design/netlist/sram_256x32.spice`, unchanged
since `70515821`, read at `e84795e5`):

**The `CLK` widths below are characterization results at a 20 fF bit-line
stand-in, about 40 % of the wire capacitance extracted from the layout. They
are not a bound an integrator may design the macro's clock against** (section
1). The setup/hold row is the Liberty arcs, with the limits of section 6.

**What the Liberty timing views (`views/liberty/`) may not be used to sign
off:**

- **Four input polarities are unconstrained: `CEN` rise in setup, `CEN` fall
  in hold, `WEN` rise in setup and `WEN` fall in hold.** The views are not
  signoff-usable for these four: a timing tool checks nothing there, so a
  clean report says nothing about them (section 6).
- **No minimum period.** No view states `min_period`, and this record supplies
  none. The consumer must supply one.
- **The 4 to 8 ns `min_pulse_width` arcs are not a bound at the extracted
  bit-line load.** They were swept at the 20 fF stand-in (section 1), so
  meeting them does not show that the macro works at the layout's load.

| Quantity | What is stated | Evidence |
|---|---|---|
| `CLK` high width, per corner | 4, 6 or 8 ns: the per-corner table below, **at the 20 fF bit-line stand-in only**; not shown at the layout-derived bit-line load, so not an integrator bound (section 1) | `sim/min-clock-pulse/records/20261222-123251-f385d44c.md` (27 corners); the Liberty `min_pulse_width` `rise_constraint` of that corner |
| `CLK` low width, per corner | 4 ns, or 6 ns at `ss/2.970V/125C`, **at the same 20 fF stand-in only**; not shown at the layout-derived load, so not an integrator bound (section 1) | the same record; the Liberty `fall_constraint` |
| The two together, per corner | **not shown, not claimed**: no run applies a corner's high and low minimum at the same time. Each width is shown with the other phase at 10 ns | the same record; section 2 |
| The write at the minimum high width | the write completes at every corner (20 fF stand-in); positive margin at the wordline pulse the macro produces at that width is **not shown**, and that pulse is expected to be marginal at the two 4 ns corners | the same record; section 3 |
| An edge with `CEN` high | the per-corner values apply to every edge, `CEN` high or low (a `CEN`-high edge was not varied on its own) | section 4 |
| One phase between normal cycles | **not covered**: every run uses one uniform clock | section 5 |
| `CEN`, `GWEN`, `WEN`, `A`, `D` against `CLK` | the Liberty `setup_rising` / `hold_rising` arcs of the corner. One bound for all 27 corners (the most demanding arc of each): setup at least 0.00 ns and hold at least 0.75 ns for `A`, `CEN`, `GWEN`; setup at least -0.20 ns and hold at least 0.80 ns for `D`; setup at least -0.20 ns and hold at least 0.70 ns for `WEN` (section 6 gives the range across corners). **No constraint at all** for a `CEN` rise in setup, a `CEN` fall in hold, a `WEN` rise in setup or a `WEN` fall in hold (section 6) | `views/liberty/sram_256x32__<corner>.lib`; `sim/macro-timing/records/20261222-123250-f385d44c.md`, `20261222-123920-f385d44c.md` |

Every number is the smallest width or the latest arrival that **passed** a
sweep; none is a derived limit. Where a sweep stopped, the bound stops with
it (see "Not covered").

## 1. Minimum `CLK` high and low width

**Width definition.** The time between the 50 % crossings of the `CLK` pin,
driven by a 0.1 ns linear ramp (0 to 100 %), one uniform clock for the whole
run. Each width is the smallest swept width at which the macro completed the
`sim/macro-smoke` write/read sequence: two words written and read back, a
masked write, and reads after an idle cycle, every sampled word equal and no
bit undefined.

**Per corner** (`sim/min-clock-pulse/records/20261222-123251-f385d44c.md`,
the current netlist; 243 corner-runs, 212 PASS and the 31 sub-minimum widths
FAIL):

| `CLK` high | `CLK` low | Corners |
|---|---|---|
| 4 ns | 4 ns | `ff/3.300V/-40C`, `ff/3.630V/-40C` |
| 6 ns | 4 ns | `ff` at 2.970 V (all three temperatures) and at 3.300 V / 3.630 V, 25 C and 125 C; `tt` at every supply and -40 C / 25 C, and at 3.300 V / 3.630 V, 125 C; `ss` at every supply, -40 C, and at 3.300 V / 3.630 V, 25 C (20 corners) |
| 8 ns | 4 ns | `tt/2.970V/125C`, `ss/2.970V/25C`, `ss/3.300V/125C`, `ss/3.630V/125C` |
| 8 ns | 6 ns | `ss/2.970V/125C` |

That record is the authority for the per-corner split; the Liberty views
carry the same numbers as an unconditional `min_pulse_width` on `CLK` (8 /
6 ns in `sram_256x32__ss_125C_2v97.lib`). This record leaves those tables
unchanged; their 4 to 8 ns values are not a bound at the extracted bit-line
load (below).

**The sweep's shape, which is the bound's shape.** High and low were swept
separately, the other phase held at 10 ns: high in {4, 6, 8, 10, 12, 14} ns,
low in {4, 6, 8, 10} ns, on a 2 ns grid with a 4 ns floor. The high minimum
brackets at 25 of 27 corners and sits at the floor at 2; the low minimum
brackets at 1 corner and sits at the floor at 26. **No width below 4 ns is
claimed on either phase, and nothing between the grid points is claimed**: a
"4 ns" bound means 4 ns was shown to pass, not that 3 ns fails.

**The load these widths were shown at, which is lighter than the layout's.**
Every run of the sweep loads each bit line with a 20 fF stand-in for the rows
the reduced array leaves out. The extraction of the macro layout
(`sim/pex/bitline-load/`) puts 51.576794 fF of wire plus 61 off access devices
on a line. At that load `sim/macro-smoke/records/20261222-033529-7051582.md`
passes all 27 corners on a 10 ns / 10 ns clock, and measures the latch slower:
at `ff/3.300V/-40C` the stored bit's side crosses half of VDD 0.199 to 0.200 ns
(stored 0) and 0.164 ns (stored 1) after `s_en`, against 0.054 to 0.055 ns and
0.031 to 0.032 ns at the stand-in. No record sweeps the `CLK` width at the
layout-derived load. **So no width in the table above, high or low, is shown at
that load**, and a minimum there may be longer. The 4 ns high at the two
`ff`/-40 C corners is the most exposed (section 3). Closing this takes the
width sweep re-run at the layout-derived load. The Liberty `min_pulse_width`
tables carry the same stand-in values and are not evidence for that load
either.

**Sibling practice.** `sky130-sram` (PR #11, proposed) puts its timing rows on
a full-array extracted netlist, and has a reduced deck charge its worst
optimistic error against the margin. This record does not do that: its widths
come from a sweep on the stand-in, the row has no pass threshold to hold a
margin against, and no record measures the reduced deck's error in `CLK` width
(the latch-crossing differences above are not that number). That is why the
widths are withdrawn as an integrator bound and not derated.

## 2. The two widths applied together

**Not shown, and not claimed.** No run on the current netlist applies a
corner's high minimum and low minimum at the same time: the sweep varied one
phase with the other held at 10 ns (`sim/min-clock-pulse/README.md`). What is
shown is each width alone, with the other phase at 10 ns. The two Liberty
`min_pulse_width` tables carry the widths separately in the same way, and a
clock that meets both tables at once has not been demonstrated.

The bench for this is `sim/clk-pattern` (issue #1006). It loads each bit line
with the same 20 fF stand-in, so **its results will not close the load gap of
section 1**: they can show a pair only at the stand-in. It runs each stated
pair as one uniform clock, at exactly the corners whose pair it is, and
8 ns / 6 ns at all 27 corners as a single bound for every corner. Its
107 corner-runs went to the batch fleet on 2026-12-24 (`klt sim
--wait-for-capacity 600`, then per request with `--capacity-retries`) and
every launch was refused for capacity (`batch_no_capacity`,
`shared_vcpu_budget`) from 14:52 to 16:30 UTC; host policy allows no local
grid.
Four single-corner local probes of its decks at `tt/3.300V/25C` passed and are
stored
(`manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.summary.md`);
one corner is not a record. Until that collection lands, an integrator who
needs both phases shorter than 10 ns has no shown pair.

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

**Not shown at the minimum high width.** No record reports the `wl_en` width
the macro produces at a `CLK` high of 4, 6 or 8 ns; the control-block record
used a 10 ns clock and capacitor stand-ins. What is shown is functional: at
each corner's stated minimum high width the macro wrote and read back its
words correctly (section 1). Positive write margin at the pulse the macro
produces at that width is not shown. `sim/clk-pattern`'s pair variants
measure that pulse inside the macro in every active cycle (section 2 gives
their state); the `tt/3.300V/25C` probes read 3.30 ns at a 6 ns high and
3.62 ns at an 8 ns high.

The two 4 ns / 4 ns corners are the most exposed. On the 10 ns clock of the
control-block record `wl_en` ends (`wr_clk_to_wl_en` + `wr_wl_en_width`)
3.82 ns after the edge at `ff/3.300V/-40C` and 3.56 ns at `ff/3.630V/-40C`,
only 0.18 and 0.44 ns inside a 4 ns high. A 4 ns low also delayed the rise of
`wl_en` in the probes (1.92 ns after the edge in `h06_l04` against 1.62 ns in
`h08_l06`, at `tt`). The `wl_en` width at those two corners on a 4 ns / 4 ns
clock is not measured, and neither is it at the layout-derived bit-line load
(section 1).

**Expected to be marginal (an extrapolation, not a measurement).** If a 4 ns
low delays the rise of `wl_en` at these corners by the 0.30 ns seen at `tt`,
while the delay chain still fixes where it ends, the 10 ns widths of 2.64 ns
(`ff/3.300V/-40C`) and 2.46 ns (`ff/3.630V/-40C`) narrow to about 2.34 and
2.16 ns: only 0.34 and 0.16 ns above the 2 ns of the write margin. The 0.30 ns
comes from one corner and from two probes that differ in both phases.
`pattern.py` grades each pair variant's shortest `wl_en` against 2 ns.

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
`0xFFFFBEEF`. Its single-corner local probe at `tt/3.300V/25C` passed; one
corner does not make the rule.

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
each alone between normal cycles. Its single-corner local probe at
`tt/3.300V/25C` passed; one corner is not a bound.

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

## Not covered

- Any `CLK` width at the layout-derived bit-line load (section 1): every width
  here was swept with the 20 fF stand-in, and `sim/clk-pattern` uses it too.
- Any `CLK` width below 4 ns on either phase, and any width between the 2 ns
  grid points.
- The upper end of the pulse-width claim: the longest uniform phases swept
  are 14 ns high and 10 ns low. A uniform clock slower than that, and any
  single phase stretched beyond it, was not run.
- The two minimums applied together (section 2), the wordline pulse at the
  minimum high width (section 3), a `CEN`-high edge on its own (section 4)
  and a single altered phase between normal cycles (section 5).
- Post-layout timing: every number here is schematic-level on the reduced
  array.
- A minimum period: no Liberty view states `min_period`, and this record
  ratifies none. The consumer must supply one.
- Setup/hold polarities listed above as unconstrained: the timing views are
  not signoff-usable for them.
- Device mismatch: every width and arc here is nominal-device. The sense latch
  that a shortened access has to drive has a mismatch-driven input-referred
  offset spread (`sim/sa-offset/mc/records/20261221-195243-52c52c32.md`), and no
  Monte Carlo run varies the `CLK` width.

## Relation to the stale statements

- `spec/area-clock-pulse-power-decision.md` carries the minimum clock pulse
  as "not yet measured", dated `68654da` (2026-10-29). That was true as of
  its own date; `sim/min-clock-pulse` has measured it since, on the current
  netlist in `records/20261222-123251-f385d44c.md`. Its dated table is left
  as written and its addendum points here. The row stays *recorded, no pass
  threshold*: this record states what was swept, it does not turn the row
  into a Signoff criterion.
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

## What this record does not change

- Any ratified row, corner, axis or Signoff threshold in `spec/sram.md`. The
  minimum clock pulse stays *recorded, no pass threshold*; no clock period,
  frequency or cycle time is ratified; `spec/write-pulse-width-decision.md`'s
  2 ns is unchanged.
- The Liberty views: this record points at their arcs and adopts their
  `min_pulse_width` tables as they stand, stand-in load included.
- Any committed `sim/` record. Nothing measured before is re-read, relaxed or
  removed.

## Ratification mechanism

Per 2AMLogic/2am#357 (2026-08-19 operator ruling), ratification-via-PR is
standing policy for this repository: the operator's approval of the PR is the
ratification act. This record is proposed, and does not claim ratification
itself.

## References

- `sim/min-clock-pulse/records/20261222-123251-f385d44c.md` — the per-corner
  minimum `CLK` high and low width on the current netlist (#939 re-collection
  of #328's sweep); `sim/min-clock-pulse/README.md` — the sweep's shape.
- `sim/clk-pattern/README.md` — the bench for the clock shapes of sections 2
  to 5 (issue #1006), and
  `manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.summary.md` —
  its four single-corner local probes.
- `sim/pex/bitline-load/README.md`,
  `sim/macro-smoke/records/20261222-033529-7051582.md` — the layout-derived
  bit-line load and the macro's read at it on a 10 ns / 10 ns clock.
- `sim/macro-smoke/records/20261222-033730-7051582.md` — the control block's
  pulse widths on a 10 ns clock.
- `sim/write-margin/records/20261222-140213-5fd05e0a.md`,
  `spec/write-pulse-width-decision.md` — the 2 ns write margin.
- `sim/macro-timing/records/20261222-123250-f385d44c.md`,
  `sim/macro-timing/records/20261222-123920-f385d44c.md`,
  `sim/macro-timing/README.md`, `views/gen_liberty.py` (`CONSTRAINT_ARCS`) —
  the setup/hold brackets behind the Liberty arcs.
- `views/liberty/sram_256x32__<corner>.lib` — the arcs and the
  `min_pulse_width` tables.
- `spec/area-clock-pulse-power-decision.md`, `spec/macro-interface-decision.md`
  — the records whose dated statements this one supersedes in reading.
