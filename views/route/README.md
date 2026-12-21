# One macro instance, placed and routed against the LEF abstract (issues #855, #867)

`views/sram_256x32.lef` exists so a place-and-route tool can drop the macro
into a block and reach its pins. This directory is where one did: one
`sram_256x32` instance, one standard cell on each of its 107 signal pins,
`klt place-and-route` to the `route` stage, and `klt drc` on the merged GDS.

Issue #855 made the first run and found the assembled block not DRC clean:
the flow's row end caps put their N-well on the macro's own, which reached
its left and right outline edges, 112 violations. Issue #867 is the fix: the
macro now keeps a 3.6 um margin inside those two edges, and the same run
with the same end caps is clean. The evidence below is that re-run.

## Verdict

| | |
|---|---|
| Stage reached | `route` (`status: ok`) |
| Detailed-routing violations | **0**, after 6 iterations (95, 11, 4, 1, 1, 0) |
| Unrouted / partially routed / open nets | **0 / 0 / 0** of 212 signal nets (229 nets checked) |
| Signal pins on a routed net that reaches the pin | **107 of 107** (`check_route.py`) |
| Supply-strap grid landings | **VDD 15, VSS 15** (`check_route.py`) |
| Antenna violations | 0 -- but the LEF carries no antenna properties, so this says nothing about the macro's own gates |
| Timing | not a verdict here: `timing_status: unconstrained` (no Liberty view was linked, see below) |
| **`klt drc --deck gf180mcu` on the merged GDS** | **`clean`, 0 violations**, row end caps on (see "DRC of the merged GDS") |
| Wall time | 55.4 s for place-and-route and 74.0 s for the DRC, one OpenROAD process, 2 threads |

So the abstract is **routable** -- every pin is reached and the power grid
lands on both straps, with no routing violation -- and the assembled block
is **DRC clean** under the curated deck at this placement: standard cells,
row end caps and routing over the macro GDS, 75 rules checked, none
violated.

**Keep-away for an integrator: none, up to the margin.** A neighbour's
N-well may reach 3.0 um past the macro's outline before it comes within
NW.2a's 0.6 um of the macro's well (2.2 um if the two wells are at different
potentials, NW.2b's 1.4 um). `gf180mcu_fd_sc_mcu9t5v0`'s end cap draws its
N-well 2.93 um past its own boundary, so at the same potential a row of that
library may be cut anywhere, at the outline included. A neighbour whose well
reaches further needs that further reach minus 3.0 um of clearance from the
outline, and nothing in the request can state it (klayout-tools#10203, below).
"DRC of the merged GDS" has the measurement.

## What was run

`views/route/run.sh` is the whole run. It needs `openroad`, `uv` and the
gf180mcuD PDK, and takes about three minutes:

1. `gen_wrapper.py --check` -- the committed wrapper is what the generator
   writes.
2. `klt place-and-route par_sram_256x32_wrap.json` -- the run of record, the
   stock request: it sets no `library.tapcell.endcap`, so klt's own row end
   caps stand. Its report and routed DEF are committed.
3. `klt drc --deck gf180mcu` on that run's merged GDS.
4. `lateral_clearance.py` on the same GDS -- how far the neighbours' N-well
   comes past the macro's outline and how far the macro's own stays inside
   it.
5. `reports/sram_256x32_wrap.run.json` -- tool versions, wall times, the
   sha256 of every input and committed output, and the lateral clearance.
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

**Not the repo's pinned klt.** `signoff/klt-version` pins 0.8.0 for the T1
evidence. 0.8.0 was tried first on this wrapper and floorplan: it reaches
`route` with 0 violations and routes all 107 signal pins, but it writes no
power grid for a macro (its floorplan script has no `define_pdn_grid
-macro`), so no via lands on either supply strap -- `check_route.py` reports
`VDD: 0, VSS: 0` and fails. It also drops `macros[].halo` and
`macros[].keepout` without a word. That trial is not committed. The run of
record therefore uses the newest release, named in `klt-release` -- a file of
its own, so nothing that reads `signoff/klt-version` moves. The host's own
klt was not used.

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
the south die edge; the tool placed all 129 logic cells (the 107, plus the
clock tree's and the router's own) in the 100 um below the macro.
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
  no unrouted, partially routed or open net, for the committed wrapper;
* the DRC report of the merged GDS is clean: `status: clean`,
  `violation_count` 0 and an empty `violations` list. A violation in any
  rule fails, an N-well marker at the macro's left or right edge included --
  before issue #867 the check accepted exactly those;
* the run record contains all required input and output hashes, which match
  the committed files. When an alternate DEF, LEF or report path is passed
  on the command line, its hash must match the corresponding record entry
  as well.

The last one is a staleness gate. The run record pins

```
4a75f030e1852d722ab192ddaf1331c4672b2393612d8b86a2c655c93a8adf0d  views/sram_256x32.lef
3c76850d0922adcf8635e8687324e6c1ff45c773a8abdef23df52761200b8260  layout/macro/sram_256x32.gds
```

and a change to either fails CI with "the route is stale, re-run
views/route/run.sh". A route of an abstract that no longer exists is not
evidence about the one that does.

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
`clean` status with a violation listed or a count that is not zero. Incomplete
records and alternate artifact files with different hashes fail provenance.
The record's N-well margin must equal the generator's `SIDE_MARGIN`, and the
measured N-well-to-N-well clearance must be at least NW.2a's 0.6 um.

## Routing inside the macro outline

The LEF obstructs drawn metal only, not the macro's area, so a router may use
whatever is left. Measured from the DEF (`check_route.py`, reported and not
graded), signal routing inside the outline is:

| Layer | Wire centreline |
|---|---|
| Metal2 | 74.915 um |
| Metal3 | 1453.785 um |
| Vias | 31 `Via2_VH` |

across 54 nets, and **all of it within 3.36 um of the bottom edge**. The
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
* The flow cuts the standard-cell rows about 2 um from the macro and puts an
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
The margin is the end cap's 2.93 um reach, plus NW.2a's 0.6 um of N-well
spacing between wells that do not merge, plus 0.07 um: an end cap may abut
the outline and its well still stops clear of everything the macro draws.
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

So the rows are still cut where they were, and the end caps' well still comes
past the outline by as much as before; what changed is that nothing of the
macro is there any more. The 2.9 um between the wells is 4.8 times NW.2a's
0.6 um and twice NW.2b's 1.4 um for wells at different potentials, and the
flow offers no control that moves the cut: `macros[].halo` reaches the power
grid and `macros[].keepout` placement, and with `keepout` at 10.08 um the end
caps stayed where they were. That is filed as
[klayout-tools#10203](https://github.com/2AMLogic/klayout-tools/issues/10203), and stays open: a tool
that could hold the row cut back would let the margin shrink, but nothing
here needs it.

For comparison, the foundry's `gf180mcu_fd_ip_sram__sram256x8m8wm1` abstract
declares its well as an `OBS` on `Nwell` that stays 8.87 um (left) and
9.69 um (right) inside its outline. This repo's abstract states its margin in
`SIZE` alone: `klt lef-abstract` represents no layer that is not `TYPE
ROUTING` (`views/README.md`, "Comparison against the foundry's own
abstract").

## No Liberty view was linked

The request has no `macros[].lib`, so the report is `timing_status:
unconstrained` and nothing here is a timing result. That was not the first
attempt. With `"lib": "../liberty/sram_256x32__tt_025C_3v30.lib"` OpenROAD
exits 139 (SIGSEGV) in the `place` stage, inside
`sta::GateTableModel::driveResistance`, called from the resizer during
timing-driven placement. An A/B at the `place` stage pins the cause: the
committed view crashes; a scratch copy with `rise_transition` and
`fall_transition` tables added to the `Q` arc completes with timing
constrained. The views state no `Q` slew because none was measured
(`views/README.md`, "The Liberty timing views"); that gap is issue #838. The
crash instead of a named error is
[klayout-tools#10204](https://github.com/2AMLogic/klayout-tools/issues/10204).

## What this does and does not prove

**Proves**, for the committed LEF and GDS, at this one placement:

* a stock OpenROAD flow, its row end caps on, places the abstract, reaches
  all 107 signal pins and finishes detailed routing with 0 violations;
* the flow's power grid lands on both supply straps;
* the routed metal and the flow's cells, merged with the macro GDS, pass
  every rule of the curated deck (75 checked): the end caps' N-well comes
  0.7 um past the macro's outline and 2.9 um short of its wells.

**Does not prove:**

* **Other neighbours.** One whose N-well reaches more than 3.0 um past its
  own boundary toward the macro (2.2 um at another potential) violates
  NW.2a unless it is held off the outline; no such neighbour was placed.
* **Timing.** No Liberty view was linked.
* **Antenna safety.** The LEF has no antenna properties.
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
  reports/
    sram_256x32_wrap.place-and-route.json   klt report, run of record
    sram_256x32_wrap.drc.json               klt drc of its merged GDS
    sram_256x32_wrap.run.json                versions, wall times, sha256s, lateral clearance
```

The merged GDS (1.7 MiB) is not committed: it is derived, and `run.sh`
rebuilds it. The run record carries its sha256, the DRC report names the one
it graded, and `lateral_clearance.py` measured the same one.

## Tool friction filed

* [klayout-tools#10203](https://github.com/2AMLogic/klayout-tools/issues/10203) -- no control over the row cut
  around a macro, and a green report while an end cap's well lands past the
  macro's outline. The macro now keeps clear of it; the control is still
  missing.
* [klayout-tools#10204](https://github.com/2AMLogic/klayout-tools/issues/10204) -- a macro Liberty arc with
  no transition tables ends `place` in a SIGSEGV.
* [klayout-tools#10205](https://github.com/2AMLogic/klayout-tools/issues/10205) -- a macro LEF outside the
  working directory is read by klt and invisible to the OpenROAD launcher,
  which is why `run.sh` runs from the repository root.
