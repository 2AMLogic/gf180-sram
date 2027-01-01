# One macro instance, placed and routed against the LEF abstract

This run tests whether OpenROAD can reach every pin in `views/sram_256x32.lef`.
The wrapper connects one standard cell to each of the 107 signal pins on a
single `sram_256x32` instance. After `klt place-and-route` reaches the `route`
stage, `klt drc` checks the merged GDS.

The run of record is `views/route/run.sh` on the committed LEF, GDS and
Liberty view. The [run record](reports/sram_256x32_wrap.run.json) lists
their SHA-256 hashes. Every number below comes from this run unless stated
otherwise. Any change to one of those files, even a comment in the Liberty
header, makes the record stale and requires a re-run.

## Verdict

| | |
|---|---|
| Stage reached | `route` (`status: ok`, `timing_status: constrained`) |
| Detailed-routing violations | **0**, after 4 iterations (70, 18, 7, 0) |
| Unrouted / partially routed / open nets | **0 / 0 / 0** of 212 signal nets (229 nets checked) |
| Signal pins on a routed net that reaches the pin | **107 of 107** (`check_route.py`) |
| Supply-strap grid landings | **VDD 15, VSS 15** (`check_route.py`) |
| Antenna violations | **0**, after one diode, with the macro's antenna areas read from the LEF (issue #1059): the net to its `CLK` is now checked, at 31.58 on Metal2 against 400. The router does not see the metal inside the macro and does not check a `Q` net on its own, so its zero is not the deck's -- see "Antenna" |
| Timing, on the measured view at `tt_025C_3v30` | **0 setup and 0 hold violations**: worst setup slack 15.85 ns, worst hold slack **168.8 ps**, at `A[3]`. Ideal clock, one corner, one placement (see "The measured Liberty view, linked") |
| **`klt drc --deck gf180mcu` on the merged GDS** | **`clean`, 0 violations**, row end caps on (see "DRC of the merged GDS") |
| Wall time | See `wall_time_s` in the [run record](reports/sram_256x32_wrap.run.json) for place-and-route and DRC. OpenROAD ran as one process with 2 threads. |

So the abstract is **routable** -- every pin is reached and the power grid
lands on both straps, with no routing violation -- the assembled block is
**DRC clean** under the curated deck at this placement: standard cells,
row end caps and routing over the macro GDS, 75 rules checked, none
violated -- and the measured Liberty view is **usable** by a stock
timing-driven flow: `place` runs its resizer against the `Q` arc, where the
view without transition tables crashed it, and the block closes setup and
hold at 20 ns. The hold margin, 168.8 ps, is what the macro's own hold
time on its inputs leaves; see the timing section before reusing this view where
hold matters.

**Lateral keep-away for an integrator.** Measure the neighbour's N-well
overhang from its own boundary toward the macro. The minimum gap between
the boundaries is `max(0, overhang + required well spacing - 3.6 um)`.
For the GF180 low-voltage rules, use `max(0, overhang - 3.0 um)` for wells
at the same potential (NW.2a, 0.6 um spacing), and
`max(0, overhang - 2.2 um)` for wells at different potentials (NW.2b,
1.4 um spacing). The `gf180mcu_fd_sc_mcu9t5v0` end cap has a 2.93 um
overhang. It can abut the macro at the same well potential and needs a
0.73 um boundary gap at a different potential. See [DRC of the merged GDS](#drc-of-the-merged-gds)
for the measured clearances and how klt controls the row cut.

## What was run

`views/route/run.sh` is the whole run. It needs `openroad`, `uv` and the
gf180mcuD PDK, and takes about three minutes:

1. `gen_wrapper.py --check` -- the committed wrapper is what the generator
   writes.
2. `klt place-and-route par_sram_256x32_wrap.json` -- the run of record, the
   stock request: it sets no `library.tapcell.endcap`, so klt's own row end
   caps stand, and it links the measured Liberty view,
   `views/liberty/sram_256x32__tt_025C_3v30.lib`, as `macros[].lib` at the
   request's corner (issue #896). Its report and routed DEF are committed.
3. `klt drc --deck gf180mcu` on that run's merged GDS.
4. `lateral_clearance.py` on the same GDS -- how far the neighbours' N-well
   comes past the macro's outline and how far the macro's own stays inside
   it.
5. `reports/sram_256x32_wrap.run.json` -- tool versions, wall times, the
   sha256 of every input (the Liberty view among them) and committed
   output, and the lateral clearance.
6. `check_route.py` on the result.

`klt place-and-route par_sram_256x32_wrap.json --check
reports/sram_256x32_wrap.place-and-route.json --pdk gf180mcuD` returns
`status: match`, exit 0, for the committed pair.

### Tool versions

| | |
|---|---|
| klt | **0.10.9** from PyPI through `uvx` (`klt-release`), git `af42680` |
| OpenROAD | 26Q3-1510-g6cb3f2b704 |
| KLayout | 0.30.14 |
| PDK | gf180mcuD, open_pdks `f6eeac7`; library `gf180mcu_fd_sc_mcu9t5v0`, `tt_025C_3v30` |

**Why routing has its own pin.** The T1 release in `signoff/klt-version`
(0.8.0) writes no power grid for a macro, so no via lands on either supply
strap. It also ignores `macros[].halo` and `macros[].keepout`. For routing,
`run.sh` uses the release in `klt-release` through `uvx`.

## The wrapper

`sram_256x32_wrap.v`, written by `gen_wrapper.py` from the ratified pin list
(`design/check_macro_pins.py`) and the directions in `views/sram_256x32.v`:

* 74 `dffq_1` flops, one driving each input pin (`A[7:0]`, `CEN`, `GWEN`,
  `D[31:0]`, `WEN[31:0]`);
* 32 `dffq_1` flops, one loaded by each `Q[31:0]`;
* one `clkbuf_8` whose output is the net on the macro's `CLK`.

107 signal pins, 107 cells, no pin shared and none left open. `VDD` and `VSS`
are not in the netlist: the flow's global connections take them.

## The floorplan

Die 800.8 x 750.96 um, core inset 10.08 um, macro fixed at (65.52, 110.88) um
north-oriented, so its outline is (65.52, 110.88)-(742.05, 722.505) um. All
107 signal pins are on the macro's bottom edge; the block's own ports are on
the south die edge; the tool placed all 130 logic cells in the 100 um below
the macro: the 107, the clock tree's 22 (15 buffers and 7 dummy loads),
plus one antenna diode. The clock reaches the macro's `CLK` through its own branch
of the tree, three delay buffers CTS added to balance it against the
registers'.
`macros[].halo` (the power-grid halo) is 2 um and `macros[].keepout`
(placement) 10.08 um on every side. Power is the `gf180mcu_9t_6M` preset:
Metal1 rails, Metal4 and Metal5 straps, and a Metal3-Metal4 connection over
the macro.

The signal pins as the router met them (from the LEF): all Metal2, 0.35 um
wide; 96 are 195.025 um long and 11 are 16.3 um. Centre-to-centre spacings:
1.95 um (10), 3.9 um (32), 6.14 um (30), 7.8 um (32), and two wider gaps of
21.22 um and 63.22 um. Metal2's track pitch is 0.56 um, and at this placement
no pin centre is on a track (the nearest comes 0.005 um from one); the
router reached all of them anyway.

## What `check_route.py` checks

Pure Python, no PDK and no tools, in CI as `npm run test:route` and as step 8
of `views/verify.sh`. It reads the DEF, the LEF's `PIN` blocks, the reports
and the run record, and fails unless:

* the macro is placed once, north-oriented, inside the die;
* each of the 107 signal pins is on exactly one net, that net has another
  terminal and routed wiring, and a routed point or via on the pin's layer
  lies on the pin's `PORT` rectangle as placed (106 pins are reached by a
  wire end, one by a via);
* VDD is present with `USE POWER` and VSS with `USE GROUND`. Each supply
  strap has at least one via of its special net, defined on the strap's
  layer, centred on the strap's `PORT` rectangle;
* the place-and-route report says `ok`, `route`, 0 routing violations, and
  no unrouted, partially routed or open net; that it is `constrained`, with
  the macro linked to the committed Liberty view at the request's corner
  (issue #896: the timing verdict below is about that view, and a report of
  a run without it carries none); the same placement as the DEF; and that
  the wrapper netlist it hashed is the committed one;
* the DRC report of the merged GDS is clean: `status: clean`,
  `violation_count` 0 and an empty `violations` list. A violation in any
  rule fails, an N-well marker at the macro's left or right edge included --
  before issue #867 the check accepted exactly those;
* the run record contains all required input and output hashes, which match
  the committed files. The Liberty view is one of the inputs: a record
  without its hash fails, and so does a view changed after the run. When an
  alternate DEF, LEF or report path is passed on the command line, its hash
  must match the corresponding record entry as well. `write_run_record.py`
  hashes the artifacts listed in the checker's `RECORD_FILES` tuples, so
  both use the same required entries in the same order (issue #918).

The run record pins the SHA-256 hashes of the LEF, GDS and linked Liberty
view under `inputs`. If any hash changes, CI reports "the route is stale,
re-run views/route/run.sh".

The LEF is read through `views/lef_syntax.py`, the one reader
`views/check_lef.py` uses too (issue #875): a statement wrapped across
lines reads the same in both checks. Its coordinates are kept as `Decimal`
of the written text, since the grid test is exact and a `float` of a
coordinate such as `32.7600` falls off the DEF's 1/1000 um grid.

It also prints two things it measures and does not grade: the signal routing
inside the macro outline (below), and the record's `lateral_clearance`, which
`lateral_clearance.py` measured on the merged GDS, a file the check cannot
read back.

`scripts/ci/test_check_route.py` holds the check to its job: a copy of the
committed DEF with one pin's net removed fails naming the pin, as do a net
with its wiring removed, a macro moved one row, and a strap whose grid vias
are gone. Missing or misclassified supply pins fail by name. A DRC report
with one violation fails wherever the marker lies -- at the macro's left or
right edge, where the end caps stand, like anywhere else -- and so does a
`clean` status with a violation listed or a count that is not zero. An
`unconstrained` report fails, and so does one whose macro linked no Liberty
view at the request's corner or another corner's view. Incomplete records
and alternate artifact files with different hashes fail provenance: a
record without the Liberty view's hash among them, and a committed view
changed after the run. The request must link the view measured at its own
corner. The record's N-well margin must equal the generator's `SIDE_MARGIN`,
and the measured N-well-to-N-well clearance must be at least NW.2a's 0.6 um.
The test invokes `python3 -m views.route.write_run_record` from the repository
root, just as `run.sh` does. With the committed report and a stand-in for the
merged GDS, the scratch record matches the committed record byte for byte
except for the stand-in's digest.

## Routing inside the macro outline

The LEF obstructs drawn metal only, not the macro's area, so a router may use
whatever is left. Measured from the DEF (`check_route.py`, reported and not
graded), signal routing inside the outline is:

| Layer | Wire centreline |
|---|---|
| Metal2 | 43.97 um |
| Metal3 | 312.455 um |
| Vias | 10 `Via2_VH` |

across 53 nets, and **all of it within 1.12 um of the bottom edge**. The
macro's lowest Metal2 and Metal3 obstruction is 6.025 um above that edge and
its lowest Metal1 17.11 um, so the router used the open strip the pins stand
in and went no deeper. It did not cross the array, nor the left and right
margins. This is one placement and one seed: it shows what this run did, not
that no run would go deeper.

The foundry's `gf180mcu_fd_ip_sram__sram256x8m8wm1` abstract takes the other
approach: one obstruction rectangle per layer covering everything but a 5 um
ring.

## DRC of the merged GDS

`klt drc --deck gf180mcu` (curated deck, 75 rules checked, deck
`sha256:7c0dac60...`) on the merged GDS of the run of record:
**`status: clean`, 0 violations**, with the flow's row end caps on.

**What was wrong (issue #855).** Two facts met at the macro's left and right
edges, and the first run of this request reported **112 violations**:
`nwell.enclosing.comp.1` 94 (86 in `sram_bitcell_6t`, 8 in `io_slice`) and
`nwell.space.1` 18, all at x 65.68-82.745 and x 717.625-735.419 um, inside
the macro's y-range:

* The macro's N-well was drawn up to its outline on both sides (0 um margin),
  and its diffusion came within 0.16 um, along 403.8 um of each side. The top
  and bottom edges had 7.26 um and 23.84 um of well margin.
* With klt 0.10.9, OpenROAD cuts rows about 2 um from the macro and puts an
  end cap on each cut end. `gf180mcu_fd_sc_mcu9t5v0__endcap` is 1.12 um wide
  and draws its N-well 2.93 um past its own boundary, so that well came
  0.69 um (left) and 0.82 um (right) *inside* the macro outline: onto the
  diffusion of the macro's edge cells, which the deck grades as an N-well
  not enclosing them, and within 0.6 um of well pieces it did not cover.

A control run of the same request with `library.tapcell.endcap: null` was
clean, which isolated the end caps as the cause. That control, its request
and its two reports are gone: with the margin the run of record is clean
without it, and `check_route.py` no longer allows an N-well marker at an
edge.

**What changed (issue #867).** `layout/macro/generate.py` places everything
it draws `SIDE_MARGIN` = 3.6 um inside the left and right edges of the
outline; only the two supply straps cross the margin, along the top edge.
The margin leaves 0.67 um of N-well spacing when the stock end cap abuts
the outline. Under the GF180 low-voltage rules, that meets NW.2a's 0.6 um
for wells at the same potential. For different potentials, NW.2b requires
1.4 um between the wells, so this end cap needs a 0.73 um boundary gap.
The macro's bounding box grew from 669.330 to 676.530 um wide, every pin
moved 3.6 um right in its own frame, and the GDS, the socket, the LEF, the
Liberty views' `area` and the layout reports were regenerated together
(`layout/README.md`, "The macro"; `views/README.md`). The GDS before the
margin had sha256 `6f676f00...`; the one this route used is the record's.

**Measured lateral clearance** (`lateral_clearance.py` on the merged GDS,
recorded in `reports/sram_256x32_wrap.run.json`):

| | Left | Right |
|---|---|---|
| End caps beside the macro (of 542 in the block) | 123, their boundary 2.24 um from the outline | 123, 2.19 um |
| The end caps' N-well past the macro's outline | 0.69 um | 0.74 um |
| The macro's N-well inside its outline | 3.6 um | 3.6 um |
| The macro's diffusion (COMP) inside its outline | 3.76 um | 3.76 um |
| Macro N-well to end-cap N-well | **2.91 um** | **2.86 um** |
| Macro diffusion to end-cap N-well | 3.07 um | 3.02 um |

The end caps' N-well extends into the macro's side margin. The smallest
gap between the wells, 2.86 um, exceeds both NW.2a's 0.6 um and NW.2b's
1.4 um. In klt 0.10.9, `macros[].halo` controls the power grid and
`macros[].keepout` controls placement. Neither moves the row cut. Starting
with klt 0.10.11, [`library.tapcell.row_cut_halo`](#tool-gaps-now-fixed)
controls the cut around the macro.

For comparison, the foundry's `gf180mcu_fd_ip_sram__sram256x8m8wm1` abstract
declares its well as an `OBS` on `Nwell` that stays 8.87 um (left) and
9.69 um (right) inside its outline. This repo's abstract states its margin in
`SIZE` alone: `klt lef-abstract` represents no layer that is not `TYPE
ROUTING` (`views/README.md`, "Comparison against the foundry's own
abstract").

## The measured Liberty view, linked (issue #896)

The request links `views/liberty/sram_256x32__tt_025C_3v30.lib` as
`macros[].lib`, keyed on the request's own corner:
`"lib": {"tt_025C_3v30": "../liberty/sram_256x32__tt_025C_3v30.lib"}`. klt
reads the field as a corner-to-path map and refuses a bare path at request
validation ("`macros[0].lib must be an object mapping a corner name to a
liberty path`"), before any stage runs. The report gives
`timing_status: constrained` at the top level, at every stage and at the
request's corner.

The view needs `rise_transition` and `fall_transition` tables on the `Q` arc
(issue #838). Without them, OpenROAD crashes in `place` with the pinned
klt 0.10.9.

**What the timing-driven flow did with it.** `tt_025C_3v30`, 20 ns clock,
one placement and one seed, from the run's reports and stage logs:

| Stage | Setup | Hold |
|---|---|---|
| `place` | no violation; worst slack 15.7687 ns | no violation, no hold buffer needed; worst hold slack +0.1650 ns |
| `cts` | no violation; worst slack 16.0155 ns | no violation; worst hold slack +0.4182 ns |
| `route` | worst slack **15.8485 ns**, 0 violations | worst slack **0.16883 ns**: **168.8 ps** at `A[3]`, 0 violations |

0 setup and 0 hold violations at the end, 0 max-transition and
0 max-capacitance violations, `fmax_mhz` 252.294 (the report's own metric),
clock skew 0.0729 ns (`report_clock_skew_metric -setup`, measured across the
tree CTS built and reported beside the slacks, not applied to them),
107 clocked registers: the 106 flops and the macro's `CLK`, which the view
declares a clock pin.

The hold margin is spent by the macro's own hold time. Its inputs carry
0.75 ns on `A`, `CEN` and `GWEN` and 0.50 ns on `D` and `WEN`; the flow's
`dffq_1` holds 0.10 ns at these slews. A flop driving a macro input
directly brings its clock-to-Q against that, and the wire decides the rest.

On the run of record, with input loads in the view, the six worst hold
paths into the macro are all address bits (a one-off OpenSTA probe of the
routed ODB, ideal clock): `A[3]` +168.8 ps, `A[0]` +170.5 ps, `A[5]`
+176.4 ps, `A[7]` +180.2 ps, `A[2]` +180.4 ps and `A[1]` +181.4 ps.

All slacks above use an ideal clock. The klt stage scripts do not call
`set_propagated_clock`, and timing with a propagated clock has not been
measured on the current route.

**Limits of every timing number above.** They come from a reduced-array
schematic characterization with no wire RC -- rows 0, 15 and 41 populated,
a 20 fF stand-in per bit line for the other 61 rows -- at nominal devices
and one corner, `tt_025C_3v30`, as the view's own header and
`views/reports/sram_256x32.liberty-coverage.json` state. The run is one
placement and one seed, one wire-RC corner (`nom`), parasitics estimated
from the global route, an ideal clock in every slack, and no input or
output delay: only the 106 flop-to-macro and macro-to-flop paths are
timed. The input pin capacitances the view states (issue #1014) are
schematic device loads plus an extracted wire term, the `CLK`-low value of
each data pin (`sim/pin-cap/README.md`). The `Q` tables cover one input slew
(0.080 ns) and two loads (20 and 100 fF), so **values outside that range
are extrapolated by the reader**: here the `CLK` slew the flow presents is
0 ns (ideal clock), below the table's one point, so the delay read is the
table's own row, and the `Q` loads lie between the two measured points.
No hold time or `Q` delay at another corner, at another load, or with
extracted parasitics is shown by any of it.

## Antenna (issue #1059)

The LEF carries `ANTENNAGATEAREA` and `ANTENNADIFFAREA` on its signal pins,
measured on the macro GDS the way the PDK's antenna deck measures a net
(`spec/antenna-decision.md`): a 0.42 um^2 gate on `CLK` and on each `Q`,
a 1.035 um^2 diffusion on every signal pin but `CLK`. The flow's
`check_antennas` reads them. Seen on the committed DEF with this OpenROAD,
once with the LEF as it was before those statements and once with it as
committed (`antenna.tcl`, run by hand; not part of `run.sh`):

| Net | What the router saw before | After |
|---|---|---|
| `clknet_1_0__leaf_clk_i`, a CTS buffer to the macro's `CLK` | no gate on the net: not checked | checked through `u_sram/CLK`: partial side ratio 31.58 on Metal2, 0.47 on Metal3, against 400 |
| `q_m[0]`, the macro's `Q[0]` to a flop's `D` | the flop's gate alone: 154.18 on Metal3 | the macro's gate and diffusion areas in the denominator: 7.79 |

Both runs end at 0 violations on every net, so the run of record is
unchanged. Three things this check does **not** do, each a reason the
geometry-level deck stays the integrator's:

* **It does not see the metal inside the macro.** For `CLK` that metal is
  118.29 um^2 of side area on Metal2 (perimeter x 0.54 um), 24.17 on Metal1
  and 8.36 on Poly2, which the deck counts and the router does not
  (`ANTENNAPARTIALMETALSIDEAREA` would state it, and this OpenROAD does not
  read it). Against the pin's own 0.42 um^2 gate it is a ratio of 282.
* **It checks a net through an `INPUT` pin with gate area, and no other.**
  `Q[*]` are `OUTPUT`, so the macro's `Q` areas count only on a net that has
  such a gate elsewhere, as this wrapper's do; a `Q` net that drives only a
  port or another macro is not checked, with or without the statements.
* **It is one small block.** A wire long enough to violate is not in this
  die; the record that matters is the deck's on the integrated design.

## What this does and does not prove

**Proves**, for the committed LEF, GDS and Liberty view, at this one
placement and this one corner:

* a stock OpenROAD flow, its row end caps on, places the abstract, reaches
  all 107 signal pins and finishes detailed routing with 0 violations;
* the flow's power grid lands on both supply straps;
* the routed metal and the flow's cells, merged with the macro GDS, pass
  every rule of the curated deck (75 checked): the end caps' N-well comes
  0.7 um past the macro's outline and 2.9 um short of its wells;
* the measured view is read by the flow's timing-driven stages without the
  crash the view without `Q` transition tables caused, and the block
  closes setup and hold at 20 ns on it -- with 168.8 ps of hold at `A[3]`
  under an ideal clock.

**Does not prove:**

* **Other neighbours.** At direct abutment, a well overhang greater than
  3.0 um at the same potential violates NW.2a. At a different potential,
  an overhang greater than 2.2 um violates NW.2b. The integration guidance
  above gives the required boundary gap for each case.
* **Timing at any other corner, load or clock.** One corner, one period,
  an ideal clock and estimated parasitics: see
  the limits at the end of the timing section. A 168.8 ps ideal-clock hold
  margin is a pass of this run, not a hold-closing of the macro's interface.
* **Antenna safety.** The router's 0 counts the gates the LEF names on
  `CLK` and `Q[*]` and the diffusion on every signal pin, and neither the
  metal inside the macro nor a `Q` net without another gate on it (see
  "Antenna"). The PDK's antenna deck on the merged GDS is the integrator's
  check for those nets.
* **An LVS-clean block.** The wrapper was not extracted or compared.
* **The power grid's quality.** A landing is a via on the strap; no IR drop
  or current was computed.
* **Other placements.** One orientation, one position, one seed, pins facing
  open rows. A macro abutting another block, or rotated, was not tried.
* **The array-core abstract** (`views/sram_256x32_array.lef`), which has not
  been placed or routed.

## Files

```
views/route/
  README.md                             this record
  run.sh                                the whole run (needs openroad, uv, the PDK)
  klt-release                           the klt release run.sh uses (not signoff/klt-version)
  gen_wrapper.py                        writes sram_256x32_wrap.v; --check compares
  sram_256x32_wrap.v                    the wrapper: one cell on each signal pin
  par_sram_256x32_wrap.json             klt place-and-route request, the run of record
  sram_256x32_wrap.def                  routed DEF of the run of record
  check_route.py                        the check (PDK-free, in CI)
  lateral_clearance.py                  the macro-to-neighbour clearance on the merged GDS (klayout module)
  antenna.tcl                           OpenROAD's antenna check, net by net, on the committed DEF (by hand)
  reports/
    sram_256x32_wrap.place-and-route.json   klt report, run of record
    sram_256x32_wrap.drc.json               klt drc of its merged GDS
    sram_256x32_wrap.run.json                versions, wall times, sha256s, lateral clearance
```

The merged GDS (1.7 MiB) is not committed: it is derived, and `run.sh`
rebuilds it. The run record carries its sha256, the DRC report names the one
it graded, and `lateral_clearance.py` measured the same one.

## Tool gaps, now fixed

All three gaps found during routing are closed upstream. This run uses
klt 0.10.9, pinned in [`klt-release`](klt-release), which predates all three fixes.

| Gap | Fixed by |
|---|---|
| No control over the row cut around a macro and no warning when an end cap's well extends inside the outline ([klayout-tools#10203](https://github.com/2AMLogic/klayout-tools/issues/10203)) | 0.10.11 adds `library.tapcell.row_cut_halo` (4 um in x by default for this library and end cap) and the `physical_only_well_overlap` check. |
| A macro Liberty output arc with delay tables but no matching transition tables crashes OpenROAD in `place` ([klayout-tools#10204](https://github.com/2AMLogic/klayout-tools/issues/10204)) | 0.10.14 rejects the request before any stage runs and names the file, the arc and the missing tables. |
| The OpenROAD Docker launcher cannot see a macro LEF outside the working directory ([klayout-tools#10205](https://github.com/2AMLogic/klayout-tools/issues/10205)) | 0.10.11 mounts the file once the launcher is reinstalled. `run.sh` still runs from the repository root, which works with either launcher. |
