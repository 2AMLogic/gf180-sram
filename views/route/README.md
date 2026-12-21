# One macro instance, placed and routed against the LEF abstract (issue #855)

`views/sram_256x32.lef` exists so a place-and-route tool can drop the macro
into a block and reach its pins. This directory is the first time one did:
one `sram_256x32` instance, one standard cell on each of its 107 signal pins,
`klt place-and-route` to the `route` stage, and `klt drc` on the merged GDS.

## Verdict

| | |
|---|---|
| Stage reached | `route` (`status: ok`) |
| Detailed-routing violations | **0**, after 4 iterations (62, 18, 8, 0) |
| Unrouted / partially routed / open nets | **0 / 0 / 0** of 212 signal nets (229 nets checked) |
| Signal pins on a routed net that reaches the pin | **107 of 107** (`check_route.py`) |
| Supply-strap grid landings | **VDD 15, VSS 15** (`check_route.py`) |
| Antenna violations | 0 -- but the LEF carries no antenna properties, so this says nothing about the macro's own gates |
| Timing | not a verdict here: `timing_status: unconstrained` (no Liberty view was linked, see below) |
| **`klt drc --deck gf180mcu` on the merged GDS** | **`violations`: 112**, all N-well, all at the macro's left and right edges (see "DRC of the merged GDS") |
| Wall time | 40.4 s for place-and-route, one OpenROAD process, 2 threads |

So the abstract is **routable**: every pin is reached and the power grid
lands on both straps, with no routing violation. The assembled layout is
**not DRC clean**: the flow's row end caps put their N-well on top of the
macro's own, which runs to its left and right outline edges. Routing metal
has no violation; the control run without end caps is clean.

## What was run

`views/route/run.sh` is the whole run. It needs `openroad`, `uv` and the
gf180mcuD PDK, and takes about four minutes:

1. `gen_wrapper.py --check` -- the committed wrapper is what the generator
   writes.
2. `klt place-and-route par_sram_256x32_wrap.json` -- the run of record.
   Its report and routed DEF are committed.
3. `klt drc --deck gf180mcu` on that run's merged GDS.
4. The same two steps for `par_sram_256x32_wrap.no-endcap.json`, the DRC
   control: the same request with row end caps switched off and nothing else
   changed (`scripts/ci/test_check_route.py` holds the two requests to that).
5. `reports/sram_256x32_wrap.run.json` -- tool versions, wall times and the
   sha256 of every input and committed output.
6. `check_route.py` on the result.

`klt place-and-route par_sram_256x32_wrap.json --check
reports/sram_256x32_wrap.place-and-route.json --pdk gf180mcuD` returns
`status: match`, exit 0, for the committed pair, and for the control pair.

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
north-oriented, so its outline is (65.52, 110.88)-(734.85, 722.505) um. All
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
no pin centre is on a track; the router reached all of them anyway.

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
* the DRC reports say what "DRC of the merged GDS" below says: the control is
  clean, and every violation of the run of record is an N-well rule at the
  macro's left or right edge. A violation anywhere else, or in any other
  rule, fails;
* the run record contains all required input and output hashes, which match
  the committed files. When an alternate DEF, LEF or report path is passed
  on the command line, its hash must match the corresponding record entry
  as well.

The last one is a staleness gate. The run record pins

```
795ec4d49e4a212353daefb85189eeae3297e1c9d940dad5a7c44d5af789f110  views/sram_256x32.lef
6f676f00bea7d557c714a2cf58403ce512060a32fe4e0b88a5346166a3a9657c  layout/macro/sram_256x32.gds
```

and a change to either fails CI with "the route is stale, re-run
views/route/run.sh". A route of an abstract that no longer exists is not
evidence about the one that does.

The LEF is read through `views/lef_syntax.py`, the one reader
`views/check_lef.py` uses too (issue #875): a statement wrapped across
lines reads the same in both checks. Its coordinates are kept as `Decimal`
of the written text, since the grid test is exact and a `float` of a
coordinate such as `32.7600` falls off the DEF's 1/1000 um grid.

`scripts/ci/test_check_route.py` holds the check to its job: a copy of the
committed DEF with one pin's net removed fails naming the pin, as do a net
with its wiring removed, a macro moved one row, and a strap whose grid vias
are gone. Missing or misclassified supply pins fail by name. Incomplete
records and alternate artifact files with different hashes fail provenance.

## Routing inside the macro outline

The LEF obstructs drawn metal only, not the macro's area, so a router may use
whatever is left. Measured from the DEF (`check_route.py`, reported and not
graded), signal routing inside the outline is:

| Layer | Wire centreline |
|---|---|
| Metal2 | 64.335 um |
| Metal3 | 1086.375 um |
| Vias | 19 `Via2_VH` |

across 52 nets, and **all of it within 3.36 um of the bottom edge**. The
macro's lowest Metal2 and Metal3 obstruction is 6.025 um above that edge and
its lowest Metal1 17.11 um, so the router used the open strip the pins stand
in and went no deeper. It did not cross the array. This is one placement and
one seed: it shows what this run did, not that no run would go deeper.

The foundry's `gf180mcu_fd_ip_sram__sram256x8m8wm1` abstract takes the other
approach: one obstruction rectangle per layer covering everything but a 5 um
ring.

## DRC of the merged GDS

`klt drc --deck gf180mcu` (curated deck, 75 rules checked, deck
`sha256:7c0dac60...`) on the merged GDS of the run of record:
**`status: violations`, 112**.

| Rule | Count | Where (die frame, um) |
|---|---|---|
| `nwell.enclosing.comp.1` | 94 (86 in `sram_bitcell_6t`, 8 in `io_slice`) | 47 at the left edge, x 65.68-82.745; 47 at the right, x 717.625-734.69; y 305.365-700.235 |
| `nwell.space.1` | 18 | 9 at the left edge, x 64.951-66.779; 9 at the right, x 733.461-735.419; y 384.745-687.705 |

No metal rule is violated, in either run.

**Cause.** Two facts meet at the macro's left and right edges:

* The macro's N-well is drawn up to its outline on both sides (0 um margin),
  and its diffusion comes within 0.16 um, along 403.8 um of each side. The
  top and bottom edges have 7.26 um and 23.84 um of well margin.
* The flow cuts the standard-cell rows about 2 um from the macro and puts an
  end cap on each cut end: 252 of the 542 end caps face the macro, at
  x = 62.16 um and x = 736.96 um. `gf180mcu_fd_sc_mcu9t5v0__endcap` is
  1.12 um wide and draws its N-well 2.93 um past its own boundary. The rows
  end 2.24 um (left) and 2.11 um (right) from the macro, so that well stops
  0.69 um and 0.82 um *inside* the macro outline.

**Control.** `par_sram_256x32_wrap.no-endcap.json` is the same request with
`library.tapcell.endcap: null`. It also reaches `route` with 0 violations,
and `klt drc` on its merged GDS is **`clean`, 0 violations**. The end caps
are the whole cause. (A block without end caps is not a recommendation; it is
the experiment that isolates them.)

**What it would take.** Neither request control moves the row cut:
`macros[].halo` reaches the power grid and `macros[].keepout` placement, and
with `keepout` at 10.08 um the end caps stayed where they were. That is filed
as [klayout-tools#10203](https://github.com/2AMLogic/klayout-tools/issues/10203). The macro
side is this repo's, issue #867: a macro whose wells reach its outline
leaves every integrator to find the keep-away distance by DRC. The foundry's
`sram256x8m8wm1` abstract declares its well as an `OBS` on `Nwell` that stays
6.93 um or more inside its outline (8.87 um on the left, 9.69 um on the
right).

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

* a stock OpenROAD flow places the abstract, reaches all 107 signal pins and
  finishes detailed routing with 0 violations;
* the flow's power grid lands on both supply straps;
* the routed metal, merged with the macro GDS, passes the curated deck's
  metal rules.

**Does not prove:**

* **A DRC-clean block.** 112 N-well violations, above (issue #867).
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
  par_sram_256x32_wrap.no-endcap.json   the DRC control: the same, without end caps
  sram_256x32_wrap.def                  routed DEF of the run of record
  check_route.py                        the check (PDK-free, in CI)
  reports/
    sram_256x32_wrap.place-and-route.json            klt report, run of record
    sram_256x32_wrap.drc.json                        klt drc of its merged GDS
    sram_256x32_wrap.no-endcap.place-and-route.json  klt report, control
    sram_256x32_wrap.no-endcap.drc.json              klt drc of the control's merged GDS
    sram_256x32_wrap.run.json                        versions, wall times, sha256s
```

The two merged GDS files (1.7 MiB each) are not committed: they are derived,
and `run.sh` rebuilds them. The run record carries their sha256, and each DRC
report names the one it graded.

## Tool friction filed

* [klayout-tools#10203](https://github.com/2AMLogic/klayout-tools/issues/10203) -- no control over the row cut
  around a macro, and a green report while an end cap's well lands inside it.
* [klayout-tools#10204](https://github.com/2AMLogic/klayout-tools/issues/10204) -- a macro Liberty arc with
  no transition tables ends `place` in a SIGSEGV.
* [klayout-tools#10205](https://github.com/2AMLogic/klayout-tools/issues/10205) -- a macro LEF outside the
  working directory is read by klt and invisible to the OpenROAD launcher,
  which is why `run.sh` runs from the repository root.
