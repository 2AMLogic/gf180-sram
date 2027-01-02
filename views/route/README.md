# One macro instance, placed and routed against the LEF abstract

This run tests whether OpenROAD can reach every pin in `views/sram_256x32.lef`.
A small wrapper connects one standard cell to each of the 107 signal pins of a
single `sram_256x32`. `klt place-and-route` takes it to the `route` stage, and
`klt drc` checks the merged GDS.

## Verdict

| | |
|---|---|
| Signal pins reached | **107 of 107** |
| Routing violations, and unrouted, partly routed or open nets | **None** |
| Power-grid vias on the supply straps | 15 on `VDD`, 15 on `VSS` |
| `klt drc --deck gf180mcu` on the merged GDS, with row end caps | **clean**, 75 rules checked |
| OpenROAD antenna check | 0 violations. **Not sufficient for signoff**, see [Antenna](#antenna) |
| Timing at `tt_025C_3v30`, 20 ns clock | **No setup or hold violation**, see [Timing](#timing) |

This is one placement, one orientation, one seed and one corner. It does not
cover a rotated macro, a macro next to another block, or the array-only
abstract. The wrapper was not checked with LVS, and no IR drop was computed.

The [run record](reports/sram_256x32_wrap.run.json) has the tool versions, wall
times and the SHA-256 of every input and output. Changing the LEF, the GDS or
the linked Liberty view, even in a comment, makes the record stale. CI then
fails until `run.sh` is run again.

## For integrators: side clearance

Everything in the macro sits at least 3.6 um inside its left and right edges,
except the two supply straps. Take how far the neighbour's N-well extends past
its own boundary towards the macro (its overhang). The gap between the two
boundaries must be at least:

| The two N-wells are at | Minimum gap | Rule |
|---|---|---|
| the same potential | overhang - 3.0 um, or 0 if negative | NW.2a, 0.6 um |
| different potentials | overhang - 2.2 um, or 0 if negative | NW.2b, 1.4 um |

The `gf180mcu_fd_sc_mcu9t5v0` end cap has a 2.93 um overhang. It can touch the
macro at the same potential and needs a 0.73 um gap at a different one.

## DRC of the merged GDS

OpenROAD cuts the cell rows about 2 um from the macro and puts an end cap on
each cut end. Their N-wells reach past the macro's outline. `lateral_clearance.py`
measures what is left:

| | Left | Right |
|---|---|---|
| End-cap N-well past the macro's outline | 0.69 um | 0.74 um |
| Macro N-well to end-cap N-well | **2.91 um** | **2.86 um** |
| Macro diffusion to end-cap N-well | 3.07 um | 3.02 um |

Before the macro had its 3.6 um side margin, the same run gave 112 N-well
violations at these edges (#855, #867). `macros[].halo` and `macros[].keepout`
in the request do not move the row cut.

## Timing

The request links the measured view
`views/liberty/sram_256x32__tt_025C_3v30.lib`. Worst slacks on the committed
route:

| | klt report | `timing.tcl`, ideal clock | `timing.tcl`, real clock tree |
|---|---:|---:|---:|
| Setup | 15.8485 ns | 15.655 ns | 15.970 ns |
| Hold | 0.16883 ns | 0.181 ns | **0.510 ns** |

The klt column is the report's `worst_setup_slack_ns` and
`worst_hold_slack_ns`. klt assumes an ideal clock and estimates the wires from
the global route. `timing.tcl` extracts the routed wires with the PDK's nominal
OpenRCX rules, in the OpenROAD build that routed them.

The report's `worst_slack_ns` and `nominal_hold_slack_ns`, 16.0364 and
0.12152 ns, include no wire delay
([klayout-tools#12633](https://github.com/2AMLogic/klayout-tools/issues/12633)).
`timing.tcl` reproduces them before it extracts.

In both `timing.tcl` columns the worst hold path ends at the macro's `A[0]`.
The real clock tree adds 0.33 ns to it. The clock reaches the macro 0.22 ns
before the flop that drives `A[0]`, and the flop's output is 0.11 ns slower on
the real clock edge. Another clock tree can do the opposite.

**Check hold on the macro's inputs in your own design.** The view asks for
0.75 ns of hold on `A`, `CEN` and `GWEN` and 0.50 ns on `D` and `WEN`. A flop
in this library asks for 0.105 ns with the ideal clock and 0.208 ns with the
real one. The address pins have the least margin.

These slacks are only as good as the Liberty view. It comes from a reduced
schematic array with a 20 fF stand-in on each bit line, and its `CLK`-to-`Q`
delays [may be too short](../../sim/macro-timing/README.md), which would make
the setup slack too good. Paths through the block's own ports are not timed.

## Antenna

The LEF gives the gate and diffusion areas on the signal pins, so OpenROAD
checks the net to `CLK`: 31.58 on Metal2 against a limit of 400. The net from
`Q[0]` reaches 7.79 on Metal3. The router inserted one diode in the block.

**Run the PDK's antenna deck on your merged GDS.** OpenROAD does not see the
metal inside the macro and skips some `Q` nets. The
[antenna record](../../spec/antenna-decision.md) says which nets need care.
`antenna.tcl` repeats the check on the committed route.

## Routing inside the macro outline

The LEF blocks only drawn metal, so a router may use the space between. In this
run 53 nets did, with 43.97 um of Metal2, 312.455 um of Metal3 and 10 vias, all
within 1.12 um of the bottom edge. The pins start at that edge. The macro's
other Metal2 and Metal3 start 6.025 um above it.

## Running it

```bash
views/route/run.sh                     # about three minutes; rewrites the DEF and reports
python3 views/route/check_route.py     # checks the committed files; runs in CI
```

`run.sh` needs `openroad`, `uv` and the gf180mcuD PDK. The docstring of
`check_route.py` lists what it checks. The merged GDS is not committed; the run
record has its SHA-256.

`timing.tcl` and `antenna.tcl` are run by hand on the committed DEF. Each has
its command in its first lines. `run.sh` does not run them, so run both after a
new route and update the numbers on this page.

### Tool versions

`run.sh` uses klt 0.10.9 from [`klt-release`](klt-release), not the signoff pin.
klt 0.8.0 writes no power grid for a macro, so neither supply strap would be
connected. Three klt gaps found here are fixed in later releases:

| Gap | Fixed in |
|---|---|
| No control over the row cut around a macro ([klayout-tools#10203](https://github.com/2AMLogic/klayout-tools/issues/10203)) | 0.10.11, `library.tapcell.row_cut_halo` |
| A macro Liberty view without `Q` transition tables crashes OpenROAD ([klayout-tools#10204](https://github.com/2AMLogic/klayout-tools/issues/10204)) | 0.10.14, which refuses the request and names the missing tables |
| OpenROAD in Docker cannot see a LEF outside the working directory ([klayout-tools#10205](https://github.com/2AMLogic/klayout-tools/issues/10205)) | 0.10.11, once the launcher is reinstalled |
