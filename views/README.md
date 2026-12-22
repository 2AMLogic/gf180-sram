# views

Generated abstract (`LEF`) views of the 256 x 32 storage-array core and of
the full 256 x 32 1RW macro, the generated Liberty timing views of that
macro, plus the behavioural Verilog model of it, driven by
[klayout-tools](https://github.com/2AMLogic/klayout-tools) (`klt`) where a
`klt` verb exists, per `CLAUDE.md`. This directory is where `spec/sram.md`'s
"Deliverables: GDS, LEF abstract, Liberty timing" row lands: the LEF
abstracts (the array core's with issue #120, the full macro's with issue
#199) and the Liberty timing views (`spec/sram.md` deliverable 3, issue
#200, read from the macro pin-timing records of issue #559 and the `Q`
transition record of issue #838). The behavioural
model (issue #468) is a *functional* view for consumers' RTL simulation, not
one of the three deliverables -- see "The behavioural Verilog model" below.

## Status (2026-12-22, later): the views after #869 moved the latch pull-ups to `wl_en`

The fix regenerated `layout/macro/sram_256x32.gds` (sha256
`ac091fa9c7211ec88c437dda35237fb6898ee71948b0f85f221e1a5c4a27c5fe`): the
`io_slice` bus label, `sram_ctrl`'s internal routing and the control-block
region of the macro changed; the outline, the 109 pins and every pin's
geometry did not.

| View | Since the fix |
|---|---|
| `sram_256x32.lef` | **Regenerated** from the new GDS with the released klt in `klt-lef-version` (`klt lef-abstract`: 109 pins drawn, 0 synthesized, 0 unroutable, `self_check: pass`, `power_pins: pass`, `reports/sram_256x32.lef-abstract.json`). The obstruction polygons in the control-block region differ from the pre-fix LEF (42,238 shapes, 42,246 before); `check_lef.py` finds PIN + OBS equal to the drawn metal, and the socket-check report is unchanged |
| `sram_256x32.socket.json`, `sram_256x32_array.*` | Unchanged: the pins and the array core did not move |
| `route/` | **Re-run** (`views/route/run.sh`, klt 0.10.9, OpenROAD 26Q3-1510) against the new GDS and the unchanged Liberty view: `status: ok`, `stage_reached: route`, `timing_status: constrained`, 0 detailed-routing violations, 0 unrouted nets, all 107 signal pins, the merged GDS `clean` under `klt drc --deck gf180mcu`; `check_route.py` passes |
| `liberty/` | **Not regenerated.** The 27 Liberty views are generated from the `sim/macro-timing` and `sim/min-clock-pulse` records, which were collected on the pre-fix netlist, and stay consistent with them (`check_liberty.py --fresh` passes). With the 64 pull-up gates on `wl_en` the internal `s_en` and `q_clk` crossings move about 120 ps later at `tt/3.300V/25C` and the control pulses 80-180 ps over the corners (`sim/README.md`, "Macro records before and after #869's fix"); no ratified timing value depends on them. A re-collection of those benches and a regeneration of the views is tracked in its own issue |

## Status (2026-12-22): one macro instance placed, routed and timed against the abstract

`route/` holds the place-and-route run against `sram_256x32.lef` (issue #855,
re-run for issue #867, and for issue #896 with the measured Liberty view
linked): one `sram_256x32` instance with one standard cell on each of its
107 signal pins, through `klt place-and-route` (released klt 0.10.9,
OpenROAD 26Q3-1510) to the `route` stage, the stock flow with its row end
caps on.

| | |
|---|---|
| Route | **`status: ok`, 0 detailed-routing violations, 0 unrouted nets** |
| Pins | **107 of 107** signal pins on a routed net that reaches the pin; the power grid lands on both supply straps (VDD 15 vias, VSS 15) |
| `klt drc --deck gf180mcu` on the merged GDS | **`clean`, 0 violations** (issue #867). The macro keeps its N-well and diffusion 3.6 um inside its left and right edges; the end caps' well still comes 0.69 um (left) and 0.74 um (right) past the outline, and stops 2.91 um and 2.86 um short of the macro's own |
| Timing | **`timing_status: constrained`** on the measured view `liberty/sram_256x32__tt_025C_3v30.lib`, linked as `macros[].lib` (issue #896): the flow reads it where the view without a `Q` slew crashed it (issue #838); 0 setup and 0 hold violations at 20 ns, worst setup slack 15.96 ns, worst hold slack **7.1 ps** at `A[2]` -- ideal clock, one corner, one placement, reduced-array characterization (`route/README.md`, "The measured Liberty view, linked") |

The record, with what it does not prove, is `route/README.md`.
`route/check_route.py` holds the committed DEF and reports to it in CI
(`npm run test:route`) and in `./views/verify.sh` (step 8).

**Lateral keep-away for an integrator.** Measure the neighbour's N-well
overhang from its own boundary toward the macro. The minimum gap between
the boundaries is `max(0, overhang + required well spacing - 3.6 um)`.
For the GF180 low-voltage rules, use `max(0, overhang - 3.0 um)` for wells
at the same potential (NW.2a, 0.6 um spacing), and
`max(0, overhang - 2.2 um)` for wells at different potentials (NW.2b,
1.4 um spacing). The `gf180mcu_fd_sc_mcu9t5v0` end cap has a 2.93 um
overhang. It can abut the macro at the same well potential and needs a
0.73 um boundary gap at a different potential. The LEF `SIZE` includes the
3.6 um margin. Apply the keep-away when placing neighbours because the LEF
has no `Nwell` obstruction. See [DRC of the merged GDS](route/README.md#drc-of-the-merged-gds)
for the measured clearances.

## Status (2026-12-21): Liberty timing views of the full 1RW macro

`liberty/sram_256x32__<corner>.lib` holds one NLDM Liberty view per ratified
corner, 27 files, generated (not hand-written) by `gen_liberty.py` from the
append-only `sim/` records alone. Every number in them is the conservative
end of a cell in a clean PASS row of the record it cites, and
`reports/sram_256x32.liberty-coverage.json` names that row for each value.

| | |
|---|---|
| Records | `sim/macro-timing/records/20261207-161405-0f6deee1.md` (#559, the merged 27-corner view of both collections) for CLK-to-Q and the setup / hold brackets; `sim/macro-timing/records/20261221-161745-b8267667.md` (#838) for the `Q` transitions, measured on the CLK-to-Q decks' own circuit, stimulus and load; `sim/min-clock-pulse/records/20261115-010427-185a422.md` (#328) for the external `CLK` widths; `sim/macro-timing/records/20261221-162319-8bb55827.md` (#840) for `D` setup of a falling input and `D` hold of a rising one |
| Corners | **27 shipped, 0 omitted.** Every deck the #200 acceptance criteria list carries a clean PASS row at every corner; any other corner would be in the coverage report as omitted with the cells of its own row |
| Names | `spec/macro-interface-decision.md`'s rule `<macro>__<process>_<temp>_<volt>` (`sram_256x32__tt_025C_3v30`); `library (...)` equals the file stem; the cell is `sram_256x32`, the LEF `MACRO` and the model's module |
| Interface | `A[7:0]`, `CEN`, `GWEN`, `CLK`, `D[31:0]`, `WEN[31:0]`, `Q[31:0]` as `pin` / `bus` groups and `VDD` / `VSS` as `pg_pin` -- the 109 pins of `design/check_macro_pins.py`'s `expected()`, the list the LEF is held to |
| Clock-to-Q | one input slew (0.08 ns) by two `Q` loads (20 fF, 100 fF per bit): rise 2.485 .. 5.845 ns and fall 2.466 .. 5.795 ns at 20 fF, 2.888 .. 6.691 ns and 2.843 .. 6.544 ns at 100 fF over the 27 corners -- the last 50 % crossing of the slowest bit and read |
| `Q` transition | one input slew (0.08 ns) by the same two `Q` loads, 10-90 % of VDD, the elapsed time between each bit's own threshold crossings (t90 - t10 for a rise, t10 - t90 for a fall): rise 0.272 .. 0.567 ns and fall 0.236 .. 0.487 ns at 20 fF, 1.136 .. 2.366 ns rise and 0.947 .. 1.923 ns fall at 100 fF over the 27 corners -- the largest paired transition of all 32 bits and timed reads (#838); OpenSTA now propagates these on `Q` instead of a zero slew |
| Setup / hold | the closed end of each bracket: `A`, `CEN` and `GWEN` 0.00 ns setup and 0.75 ns hold in read and in write mode; `D` setup -0.60 .. -0.30 ns for a rising input and -0.60 .. -0.20 ns for a falling one, hold 0.30 .. 0.70 ns for a falling input and 0.40 .. 0.80 ns for a rising one (the falling-setup and rising-hold tables at all 27 corners); `WEN` setup -0.60 .. -0.20 ns and hold 0.40 .. 0.70 ns. The `D` and `WEN` setup values are negative by measurement: the capture edge is the macro's buffered clock |
| Min `CLK` width | high 6 ns at 20 corners, 8 ns at 5 and 4 ns at 2 (the sweep's grid floor); low 4 ns at 26 corners (grid floor) and 6 ns at `ss_125c_2.97v` |
| `views/check_liberty.py --fresh` | **pass** -- regenerates the views twice (byte-identical to each other and to the committed files) and reads every file back with its own Liberty parser: the 109-pin interface, each corner's own operating conditions, every timing check the acceptance criteria list, every value traced to a clean PASS row of the record it cites, and each shipped corner's two `arc_d_zero` tables either written or listed as unmeasured with the cells of its own row. Runs in CI (`npm run test:liberty`); its tests are `scripts/ci/test_gen_liberty.py` (`npm run test`) |
| `views/check_liberty_sta.py` | **pass** -- OpenROAD's OpenSTA reads all 27 views beside the macro LEF (no pin in one and not the other, no error, no warning -- the `STA-1210` a view without `Q` transitions raised is gone) and uses the views' own numbers in 41 checks per corner: setup / hold, CLK-to-Q, the `Q` slew OpenSTA propagates to the output port for a rise and a fall at both loads, and the pulse widths, the falling-`D` setup and rising-`D` hold among them wherever the corner carries the table. Not in CI: it needs `openroad` and the PDK |
| `klt liberty check --lef` | **pass** across all 27 views, with zero findings and matching pin sets for every corner. See [the committed report](reports/sram_256x32.liberty-check.json). |

Everything above is reproduced end-to-end by `./views/verify.sh` (step 7,
with the repository parser also run in CI). What the views do and do not state is in
"The Liberty timing views" and "What this does and does not prove" below.

## Status (2026-12-06): a generated LEF abstract of the full 1RW macro

`sram_256x32.lef` is `klt lef-abstract`'s abstract of the committed macro
GDS (`layout/macro/sram_256x32.gds`) -- the view a consumer places as a hard
macro (issue #199, the `consumes` edge of the #197 consumer request). It is
generated, not hand-written, and named `sram_256x32` like the GDS top cell
and the behavioural model.

| | |
|---|---|
| Socket descriptor | `sram_256x32.socket.json` -- the 109 pins of `design/check_macro_pins.py`'s `expected()` (`A[7:0]`, `CEN`, `GWEN`, `CLK`, `D[31:0]`, `WEN[31:0]`, `Q[31:0]`, `VDD`, `VSS`), placed where the GDS labels them, by `gen_socket.py`; each `direction` is the behavioural model's own port declaration |
| `klt socket-check` | **`status: pass`** -- outline pass, all 109 pins matched, both supply ports edge-accessible (`reports/sram_256x32.socket-check.json`) |
| LEF abstract | `sram_256x32.lef` -- `MACRO sram_256x32`, `CLASS BLOCK`, `SIZE 676.5300 BY 611.6250` (the GDS bounding box, 3.6 um of empty margin inside the left and right edges included since issue #867), 109 `PIN` blocks, 42,246 `OBS` shapes across Metal1/Metal2/Metal3 |
| `klt lef-abstract` | **109 drawn, 0 synthesized, 0 none -- `unroutable_pins[]` and `warnings[]` are empty**, `self_check: pass`, `power_pins: pass` (`reports/sram_256x32.lef-abstract.json`) |
| `views/check_lef.py` | **pass** -- `FOREIGN` matches the GDS lower-left, the pin set is exactly the 109 with no duplicate, every `DIRECTION` is the model's, and every `PIN` + `OBS` coordinate is the drawn metal with the GDS origin subtracted |

Everything above is reproduced end-to-end by `./views/verify.sh` (steps 1
and 3-5). What the abstract does and does not prove is in "The full-macro
abstract" and "What this does and does not prove" below.

## Status (2026-09-10): a real, generated LEF abstract of the array core

What is committed here is a **`klt`-generated LEF abstract of the storage-
array core** (`layout/sram_256x32/sram_256x32_array.gds`) -- not a hand-typed
placeholder, and not the foundry's own `gf180mcu_fd_ip_sram` LEF. It is the
first artifact in this directory (`views/README.md` previously read "Empty
until the first work lands here").

| | |
|---|---|
| Socket descriptor | `sram_256x32_array.socket.json` -- 322 pins (`WL0..WL255`, `BL0..BL31`, `BLB0..BLB31`, `VDD`, `VSS`), generated by `gen_socket.py` from the array generator's own drawn geometry |
| `klt socket-check` | **`status: pass`** -- outline check pass, all 322 declared pins matched (`reports/sram_256x32_array.socket-check.json`) |
| LEF abstract | `sram_256x32_array.lef` -- `MACRO sram_256x32_array`, `CLASS BLOCK`, `SIZE 143.1500 BY 1382.4000` (matches the GDS bbox exactly), 322 `PIN` blocks, 32,896 `OBS` shapes across Metal1/Metal2 |
| `klt lef-abstract` | Run unmodified under the released `klayout-tools` that `klt-lef-version` names (0.10.1, through `uvx`, never the host `klt`); the committed LEF/JSON are its output. Issue #182 retired the runtime-patch wrapper that earlier releases needed for klayout-tools#1613; issue #887 moved this step off the 0.8.0 repo pin once klt wrote `FOREIGN` itself (klayout-tools#9153) |
| Pin geometry | **322 drawn, 0 synthesized, 0 none -- `unroutable_pins[]` is empty, `warnings[]` is empty** (was 322 synthesized under klt 0.4.0 -- klayout-tools#1614 fixed; see "Pin geometry" below) |

Everything above is reproduced end-to-end by `./views/verify.sh` (step 2).
What is *not* claimed is in "What this does and does not prove".

## What's in this directory

```
views/
  README.md                             this file
  verify.sh                             regenerate + re-run every check quoted here
  gen_socket.py                         generates both socket descriptors:
                                         sram_256x32_array.socket.json from
                                         layout/sram_256x32/generate.py's own drawn
                                         label geometry, sram_256x32.socket.json
                                         from the committed macro GDS
  gen_liberty.py                        generates the Liberty timing views from the
                                         sim/ records: liberty/*.lib (one per corner)
                                         and reports/sram_256x32.liberty-coverage.json
  check_liberty.py                      regenerates the Liberty views and checks every
                                         file with its own Liberty parser (runs in CI)
  check_liberty_klt.py                  verifies the klt report and two negative controls
  klt-lef-version                       released klt pin for the two LEF abstracts
  klt-liberty-version                   released klt pin for the Liberty read
  check_liberty_sta.py                  reads every Liberty view in OpenSTA (OpenROAD)
                                         beside the macro LEF and checks its arcs' numbers
  liberty_corner.py                     the one owner of the Liberty corner naming rule
                                         (sim/ corner id -> Liberty corner name) and of the
                                         reading of the decision record's corner table, read
                                         by gen_liberty.py and check_liberty.py alike
  sram_256x32.socket.json               committed socket descriptor of the full
                                         macro (109 pins, issue #199)
  sram_256x32.lef                       committed LEF abstract of the full macro
  sram_256x32_array.socket.json         committed, deterministic socket descriptor
  sram_256x32_array.lef                 committed LEF abstract, array core only
  liberty/                              committed Liberty timing views of the full
                                         macro, sram_256x32__<corner>.lib x 27 (#200)
  lef_syntax.py                         the one reader of the LEF subset klt lef-abstract
                                         emits (statements across line breaks, the
                                         MACRO/PIN/PORT/OBS nesting, RECT and POLYGON
                                         numbers), read by check_lef.py,
                                         route/check_route.py and gen_liberty.py alike
                                         (issues #875, #901)
  check_lef.py                          checks sram_256x32.lef against the macro
                                         GDS, the #198 pin list and the model
  compare_reports.py                    compares this run's klt socket-check and
                                         lef-abstract reports of the full macro
                                         with the committed ones (verify.sh step 5)
  sram_256x32.v                         behavioural (functional-only) Verilog model
                                         of the 1RW macro, written from
                                         spec/macro-interface-decision.md (issue #468)
  tb_sram_256x32.v                      self-checking Icarus bench for the model,
                                         incl. the sim/macro-smoke OPS replay
  fv_sram_256x32.json                   klt functional-verification request that
                                         runs the bench (engine: icarus)
  check_model.sh                        the one command: pin check + bench, no PDK
  route/                                one macro instance placed and routed against
                                         sram_256x32.lef (issue #855): the wrapper, the
                                         klt place-and-route requests, the routed DEF,
                                         the reports, check_route.py and the record
                                         (route/README.md)
  reports/
    sram_256x32.liberty-check.json      klt Liberty report for all corners against the macro LEF
    sram_256x32.socket-check.json       committed klt socket-check response
    sram_256x32.lef-abstract.json       committed klt lef-abstract response
    sram_256x32_array.socket-check.json committed klt socket-check response
    sram_256x32_array.lef-abstract.json committed klt lef-abstract response
    sram_256x32.liberty-coverage.json   committed coverage and provenance report of
                                         the Liberty views: every corner shipped or
                                         omitted, and the record row behind each value
```

## Scope: two LEF abstracts -- the full macro's, and the array core's

Two **LEF abstracts** are committed here, both generated by `klt
lef-abstract` under the released `klayout-tools` that `klt-lef-version`
names (0.10.1):

* **`sram_256x32.lef` -- the full 1RW macro (issue #199), the consumer's
  view.** Generated from the committed macro GDS
  `layout/macro/sram_256x32.gds` and `sram_256x32.socket.json`, it exposes
  the ratified 109-pin interface of `spec/macro-interface-decision.md`
  (`A[7:0] CEN GWEN CLK D[31:0] WEN[31:0] Q[31:0] VDD VSS`). The LEF macro,
  the GDS top cell and the behavioural model are all named `sram_256x32`;
  a consumer that instantiates the block under another name maps that name
  to this master. The name is decided by the 2026-12-21 addendum to
  `spec/macro-interface-decision.md` (#847), which also fixes the Liberty
  `cell (...)`. See "The full-macro abstract" below.
* **`sram_256x32_array.lef` -- the storage-array core only, kept and
  labelled core-only.** Generated from
  `layout/sram_256x32/sram_256x32_array.gds`, it exposes the array's raw
  322 pins (`WL0..WL255`, `BL0..BL31`, `BLB0..BLB31`, `VDD`, `VSS`): no
  periphery, no decode, no sense -- **not** the macro's interface. It is
  kept rather than retired because it is not superseded: `WL*`/`BL*`/`BLB*`
  stay array-internal in the macro abstract, and
  `spec/periphery-architecture.md` ("Pin placement and layers") relies on
  "the array abstract still expos[ing] them for array-level checks";
  `spec/area-clock-pulse-power-decision.md` cites this file for the
  core-only per-bit area. Its own evidence is the "Status (2026-09-10)"
  section and "Pin geometry" below.

The **behavioural model** exposes the 1RW macro pins
`A[7:0] CEN GWEN CLK D[31:0] WEN[31:0] Q[31:0] VDD VSS` in the order
defined by `design/netlist/sram_256x32.spice`. Their behaviour follows
`spec/macro-interface-decision.md`.
For RTL simulation, a consumer such as `gf180-riscv-soc` compiles this
file in place of its `sram_256x32` black-box declaration (issue #197).

## The behavioural Verilog model (`sram_256x32.v`, issue #468)

A **functional-only** model of the 1RW macro: one 256 x 32 memory array,
one registered read port, per-bit active-low write mask. It carries **no
timing**: no `specify` block, no delays, no setup/hold checks -- none of
those exist until the Liberty view of #200 has real data to state them
from. It is **not** transcribed from the foundry `gf180mcu_fd_ip_sram`
Verilog model (this repo's comparison-not-copy stance): it is written from
`spec/macro-interface-decision.md`'s decision table and "Behavior the
record fixes" section, and the file header cites the row each behaviour
comes from. It is not evidence for any spec row and does not ratify
anything -- the record's status line is untouched.

Behaviours the model implements explicitly (none implicit):

* **Read** (decision rows 5, 6, 8): `CEN` = 0, `GWEN` = 1 at a rising
  `CLK` edge loads the word at `A` into `Q`; `Q` holds it until the next
  read. `WEN` is ignored on a read.
* **Write** (rows 4, 6, 7): `CEN` = 0, `GWEN` = 0 at a rising edge writes
  `D[i]` into bit `i` of the word at `A` wherever `WEN[i]` = 0; bits with
  `WEN[i]` = 1 keep their value. `WEN` all ones with `GWEN` = 0 is a no-op
  write (the masked assignment reduces to the word's own value).
* **`Q` across writes and idle cycles**: `Q` is **X before the first
  read**, holds the last read value across writes and idle cycles, and a
  write never drives write-through data onto `Q`.
* **`CEN` at reset** is the consumer's responsibility. The macro has no
  reset pin. The consumer holds `CEN` high during reset and may assert it
  before the first rising edge, even if the clock was stopped throughout
  reset. The model samples `CEN` on each rising edge and accepts a read
  or write on that first edge.

Port names, widths and order follow `design/netlist/sram_256x32.spice`'s
top `.subckt` (`A[7:0] CEN GWEN CLK D[31:0] WEN[31:0] Q[31:0] VDD VSS`;
`VDD`/`VSS` are `inout`); `design/check_macro_pins.py` checks the model's
expanded port list against the same expected list as the netlist, from the
same `expected()` function `layout/macro/check_pins.py` imports.

### Running the bench (one command, fresh clone, no PDK)

```bash
./views/check_model.sh        # or: npm run test:model
```

It runs the pin check, then the self-checking bench
`views/tb_sram_256x32.v` through the pinned `klt functional-verification`
(`klayout-tools==0.8.0`, `engine: icarus`, request
`views/fv_sram_256x32.json`; the verdict requires the bench's
`TB-RESULT: PASS` marker -- a silently-finished bench fails). The bench
needs only `iverilog`/`vvp` (Icarus) on `PATH` plus the pinned `klt`
(`uvx` resolves it; a `klt` on `PATH` at the same version works too, which
is how CI provides it). No PDK, no klayout, no ngspice. In CI it runs in
the `harness` job (`npm run check:ci`); the pin check also runs in the
`array-schematics` job next to the netlist's own pin check
(`scripts/ci/check-array-schematics.sh`).

### What the bench checks, and the limit of the SPICE cross-check

The startup test holds `CEN` high with `CLK` low, selects a write before
the first rising edge, and reads that word on the next edge. A separate
model instance replays the ten `sim/macro-smoke/smoke.py` `OPS` rows on ten
consecutive rising edges. The bench samples `Q` on each following falling
edge, after its registered update. It checks that every bit of `Q` is X
through the first two writes and compares the next seven outputs with the
recorded SPICE words, including the value held across the deselected write.

The mask `WEN = 32'hFFFFFEFE` enables only bits 0 and 8. Reading back
`32'h00000101` after writing all ones to a cleared word catches a model
that writes whole bytes. A separate readback checks that a write with all
mask bits set preserves the word. The comparison with the reduced-array
SPICE simulation establishes functional agreement only on the recorded
vectors. Timing and behaviour on other vectors are outside that comparison.

## Reproducing and re-checking

```bash
./views/verify.sh
```

1. It regenerates both socket descriptors in a scratch directory (fails if
   either differs from the committed bytes; the checkout is not rewritten).
2. For the array core, then 3. for the full macro, it runs `klt
   socket-check` (fails unless `status: pass`) under the released
   `klayout-tools==0.8.0` and `klt lef-abstract` under the release
   `klt-lef-version` names (both through `uvx`), fails unless every
   pin is `drawn`, `unroutable_pins[]` and `warnings[]` are empty and the
   `self_check` and `power_pins` verdicts pass, and compares the LEF's
   bytes to the committed LEF.
4. It runs `views/check_lef.py`: the full macro's LEF against the macro
   GDS, the #198 pin list and the behavioural model (the klayout module
   only, no PDK).
5. It fails if anything but the host provenance in the two committed
   `sram_256x32` reports differs from this run's.
6. The PDK-free model check of "The behavioural Verilog model" above
   (`views/check_model.sh`, which also runs standalone and in CI's `harness`
   job).
7. The Liberty timing views: `views/check_liberty.py --fresh` regenerates
   them twice, requires both runs and the committed files to be
   byte-identical, and reads every committed file back with its own Liberty
   parser (the same command runs in CI as `npm run test:liberty`).
   `views/check_liberty_klt.py` checks the klt report against the committed
   JSON and runs the two negative controls described below. Finally,
   `views/check_liberty_sta.py` reads each view in OpenSTA beside the macro
   LEF and requires OpenSTA to use the view's own numbers in its setup, hold,
   CLK-to-Q and pulse-width checks; it needs `openroad` on `PATH` and the
   PDK's tech LEF, and `SKIP_LIBERTY_STA=1` skips it.
8. The routed wrapper: `views/route/check_route.py` reads the committed
   routed DEF and reports of `route/` and requires them to describe the LEF
   and GDS checked above (PDK-free; the same command runs in CI as `npm run
   test:route`). It does not re-route: `views/route/run.sh` does, with its
   own released klt.

The commands individually, from the repo root (relative paths, so the
reports carry no host path):

```bash
# 1. socket descriptor (byte-for-byte deterministic -- git diff stays empty)
uv run --with klayout python3 views/gen_socket.py

# 2. validate it against the committed array GDS
uvx --from klayout-tools==0.8.0 klt socket-check \
    layout/sram_256x32/sram_256x32_array.gds \
    --socket views/sram_256x32_array.socket.json --format json

# 3. LEF abstract (the JSON response goes to stdout; views/klt-lef-version is
#    the release the LEF step runs, not the repo pin the socket-check uses)
uvx --from "klayout-tools==$(cat views/klt-lef-version)" klt lef-abstract \
    layout/sram_256x32/sram_256x32_array.gds \
    --socket views/sram_256x32_array.socket.json \
    --macro-name sram_256x32_array \
    --cell-library gf180mcu_fd_sc_mcu9t5v0 \
    --class BLOCK --pdk gf180mcuD --format json \
    -o views/sram_256x32_array.lef \
  > views/reports/sram_256x32_array.lef-abstract.json

# 4. the full macro: its descriptor against the committed macro GDS
uvx --from klayout-tools==0.8.0 klt socket-check \
    layout/macro/sram_256x32.gds \
    --socket views/sram_256x32.socket.json --format json \
  > views/reports/sram_256x32.socket-check.json

# 5. the full macro: LEF abstract, its report minted like the array's
uvx --from "klayout-tools==$(cat views/klt-lef-version)" klt lef-abstract \
    layout/macro/sram_256x32.gds \
    --socket views/sram_256x32.socket.json \
    --macro-name sram_256x32 \
    --cell-library gf180mcu_fd_sc_mcu9t5v0 \
    --class BLOCK --pdk gf180mcuD --format json \
    -o views/sram_256x32.lef \
  > views/reports/sram_256x32.lef-abstract.json

# 6. the full macro: the LEF against the GDS, the pin list and the model
uv run --with klayout python3 views/check_lef.py

# 7. the Liberty timing views: regenerate (deterministic), then check. No PDK,
# no klt, no openroad
python3 views/gen_liberty.py
python3 views/check_liberty.py --fresh

# 8. reproduce the standalone klt report, then verify it and its controls
uvx --from "klayout-tools==$(cat views/klt-liberty-version)" klt liberty check \
    --lef views/sram_256x32.lef views/liberty/*.lib --format json \
    > views/reports/sram_256x32.liberty-check.json
python3 views/check_liberty_klt.py

# 9. every view in OpenSTA beside the macro LEF (openroad +
# the PDK's tech LEF, resolved from $PDK_ROOT or `klt pdk find`)
python3 views/check_liberty_sta.py
```

## The full-macro abstract (`sram_256x32.lef`, issue #199)

**What it is.** The abstract of the committed macro GDS
`layout/macro/sram_256x32.gds` (issue #201): its outline, its 109 pins'
access, and the routing metal a router must stay off, in the form a hard
macro is placed by. `klt lef-abstract` writes it from two inputs, neither
hand-edited:

* `sram_256x32.socket.json`, written by `gen_socket.py` from the GDS
  itself: the top cell's bounding box, and one entry per pin of
  `design/check_macro_pins.py`'s `expected()` at the position of its GDS
  label -- `Metal2_Label` (36, 10) for the 107 signals along the bottom
  edge, `Metal3_Label` (42, 10) for `VDD`/`VSS` along the top. A pin
  without exactly one label, a label that is not a macro pin, or a model
  whose ports differ from the pin list stops the generator.
* The GDS, for the geometry: each `PIN` is the drawn conductor under its
  label, and `OBS` is every other Metal1/Metal2/Metal3 shape, clipped to
  the outline.

**Pins.** 109 `PIN` blocks, each one `PORT` with one rectangle:

| Pins | `DIRECTION` / `USE` | `PORT` |
|---|---|---|
| `A[7:0]`, `CEN`, `GWEN`, `CLK` (11) | `INPUT` / `SIGNAL` | Metal2 rectangle at the bottom edge, 0.35 um wide, 16.3 um deep |
| `D[31:0]`, `WEN[31:0]` (64) | `INPUT` / `SIGNAL` | Metal2 rectangle at the bottom edge, 0.35 um wide, 195.025 um deep |
| `Q[31:0]` (32) | `OUTPUT` / `SIGNAL` | as `D`/`WEN` |
| `VDD` | `INOUT` / `POWER` | Metal3 strap across the full 676.53 um width at the top, touching the top edge |
| `VSS` | `INOUT` / `GROUND` | Metal3 strap under `VDD`'s, its top 2.5 um short of the edge |

The slice pins' stubs are far longer than the foundry's 5 um because the
control block sits below the array bands (`layout/macro/generate.py`).
`DIRECTION` is the behavioural model's port declaration
(`verilog_port_directions()` in `design/check_macro_pins.py`), so the LEF
and `sram_256x32.v` cannot disagree; the vocabulary is the foundry LEF's,
which `spec/periphery-architecture.md` reads the same `INPUT`/`OUTPUT`/
`INOUT` and `SIGNAL`/`POWER`/`GROUND` from. Placement follows that record's
"Pin placement and layers": signals on Metal2 at the bottom edge with
`D[i]`/`WEN[i]`/`Q[i]` in slice `i` increasing along `x`, supplies as
Metal3 straps at the top. `klt socket-check` grades the two supplies as
edge-accessible ports: `VDD` on the left, right and top edges, `VSS` on the
left and right (its top corridor is `VDD`'s strap).

**Coordinates: the GDS is not drawn at the origin.** The GDS top cell
spans (0, -252.525) to (676.530, 359.100) um, and `klt lef-abstract` moves
every coordinate into the macro's own frame: a LEF `x` is the GDS `x`, a
LEF `y` is the GDS `y` + 252.525, the lower-left corner is (0, 0), and
`SIZE` is the bounding box's 676.5300 BY 611.6250. `D[0]`, labelled at
(18.695, -251.875) in the GDS, is `RECT 18.5200 0.0000 18.8700 195.0250`
in the LEF. `views/check_lef.py` is the check on this. It reads the LEF
back and requires every `PIN` + `OBS` shape (42,355 of them) to equal the
drawn Metal1/Metal2/Metal3 once that origin is subtracted, each `PORT` to
contain its GDS label and reach its edge, `SIZE` to match the GDS bounding
box dimensions, and `FOREIGN` to match its lower-left. It checks all 109
pin names for missing entries and duplicates and compares each `DIRECTION`
with the model. It needs only the klayout module, so it runs
without the PDK: in `views/verify.sh` (step 4), and in CI's `harness` job
(`npm run test:lef`, a leg of `npm run check:ci` -- not of `npm run test`,
which stays runnable without klayout). Its own tests are
`scripts/ci/test_check_lef.py`; they skip when klayout is absent.

**DEF placement.** The delivered LEF records
`FOREIGN sram_256x32 0.0000 -252.5250`: the GDS lower-left, which
`klt lef-abstract` writes itself at the release `klt-lef-version` names
(0.10.1). klt 0.8.0 wrote `0 0` here
([klayout-tools#9153](https://github.com/2AMLogic/klayout-tools/issues/9153), closed), and until issue
#887 `verify.sh` rewrote the statement from the socket outline after the
run.

The placement test in `scripts/ci/test_check_lef.py` reads a one-instance DEF
through KLayout with the committed LEF and GDS. For a north-oriented placement
at (40, 40) µm, it checks that the physical instance's lower-left lands at
(40, 40) µm. The original zero offset placed it at (40, −212.525) µm.

**Obstructions.** 42,246 `OBS` shapes (38,469 Metal1, 3,322 Metal2, 455
Metal3; 39,027 of them `POLYGON`s), exact to the drawn metal with the pin
rectangles removed -- the same no-coarsening behaviour the array abstract
has, so the file is 7.08 MiB (the array core's is 4.97 MiB). The release the
LEF step runs does have `--obs-mode coarse`
([klayout-tools#4283](https://github.com/2AMLogic/klayout-tools/issues/4283), landed after the 0.8.0 repo pin), but
both abstracts are kept `detailed`: `views/check_lef.py` requires every
`OBS` shape to be drawn metal, so a coarser mode would need that check to
change with it. The size is under the 8 MiB tracked-blob cap of
`scripts/ci/check-repo-hygiene.sh`, with 0.92 MiB to spare.

**What it does not prove:**

* **A DRC-clean placed macro, beyond the one placement.** `klt
  place-and-route` has been run against this abstract with the flow's row
  end caps on: the instance routes with every signal pin reached, both
  supply straps landed and 0 routing violations, and `klt drc` on the merged
  GDS is clean since the macro's left and right margins (issue #867;
  "Status (2026-12-21)" above, `route/README.md`). One placement, one
  orientation and one seed were tried. The array core's abstract has not
  been placed or routed.
* **Timing.** None in the LEF or in the model; the Liberty timing views
  are "The Liberty timing views" below.

**Tool friction filed** while generating it, each reproduced on the then
pinned 0.8.0; all three are closed upstream (2026-12-07):
[klayout-tools#9153](https://github.com/2AMLogic/klayout-tools/issues/9153) -- the `FOREIGN` origin above: the
release the LEF step now runs writes the GDS lower-left itself, so the
local rewrite is gone (issue #887);
[klayout-tools#9154](https://github.com/2AMLogic/klayout-tools/issues/9154) -- `klt socket-check`'s `power_ports` facts
look only at a pin's declared label datatype, so a supply labelled on a
label-purpose datatype reads `geometry_source: none` although
`klt lef-abstract` finds its conductor (the descriptor here names
`metal_layer` for `VDD`/`VSS`, which is what makes the supply verdict
true; `socket-check` still runs the 0.8.0 repo pin, so nothing here
depends on the fix);
[klayout-tools#9155](https://github.com/2AMLogic/klayout-tools/issues/9155) -- the `lef-abstract` report's
`tech_lef` is a home-absolute path, which klt's own
`klt env-provenance lint-envelope` rejects: the 0.10.1 report writes a
`$PDK_ROOT`-relative path there instead, so the `sed` the reproduce
commands used to carry is gone.

## The Liberty timing views (`liberty/`, issue #200)

**What they are.** 27 NLDM Liberty files, `sram_256x32__<corner>.lib`, one
per corner of the ratified set of `spec/sram.md`, each carrying the timing
the macro showed at its external pins: clock-to-`Q` and the `Q` output
transition, setup and hold on `A`, `CEN`, `GWEN`, `D` and `WEN`, and the
minimum `CLK` high and low widths.
`gen_liberty.py` writes them from committed evidence alone -- no PDK, no
`klt`, no simulation -- so, like `sim/signoff-summary.md`, they are a
derived artifact of the `sim/` records and are regenerated and byte-compared
on every run of the checker.

**Where every number comes from.** The generator reads the graded record
`sim/macro-timing/records/20261207-161405-0f6deee1.md` (issue #559), the
`Q` transition record `sim/macro-timing/records/20261221-161745-b8267667.md`
(issue #838) and the pulse-width record
`sim/min-clock-pulse/records/20261115-010427-185a422.md` (issue #328) that
the timing record reuses; it does not re-grade the raw
`klt sim` reports. The #559 record is the merged 27-corner view of both of
its collections: the first, `20261207-002231-6b85c777.md`, stands as written
with 73 corner-runs not collected and its 100 fF deck not run, and the
second re-collected all 73 and ran that deck, so every deck now has 27 of 27
corners with none failed or unmeasured. A corner ships only when every deck
the acceptance criteria list carries a *clean* PASS row for it -- a complete
sweep whose bracket carries no note, a CLK-to-Q row with every arc timed and
no glitch, a transition row with every edge paired and no ambiguous or
missing edge. Any other corner would be written to the coverage report as
omitted with the cells of its own row, never back-filled; against the
committed records none is. Run against the first record alone the generator
ships nothing and names, for every corner, the decks it lacks
(`scripts/ci/test_gen_liberty.py` pins both outcomes).

The two `D` transitions those collections did not exercise -- setup of a
falling input and hold of a rising one -- come from a third record,
`sim/macro-timing/records/20261221-162319-8bb55827.md`
(issue #840, the `arc_d_zero` deck: the target word is written all ones and
read back, the edge must capture zeros, and a read tells a missed write from
a captured one). It was measured on the same DUT revision, reduced array,
`Q` load, input slew and 32-point offset grid as `arc_d`; the generator
refuses a record that states another DUT revision or reduced array, a
different exercised transition, a summary that miscounts its table, or a
missing or duplicated corner. This deck is **not** a condition for shipping
a corner: the views predate it. A shipped corner whose `arc_d_zero` row is a
clean PASS carries the deck's two tables; any other shipped corner carries
neither, and its coverage entry lists both under `unmeasured` with the cells
of its own row, so a bracket that was not measured is stated, never
back-filled and never silently absent. Against the committed record the
two tables are written at all 27 corners. The rising-setup and
falling-hold values are `arc_d`'s as before; the new record changes none
of them.

The record is read defensively, the pulse table included (#585: that table
was imported elsewhere by a rounded label, so a wrong-voltage or duplicated
row could slip in). Its 27 rows must be the ratified matrix, each once,
joined by numeric axes at millivolt precision: an off-grid supply, a
duplicated or a missing row, a minimum that its own pass/fail map
contradicts, and a misstated grid-floor marker each stop the run. So do a
copy of that table inside the timing record that disagrees with the pulse
record, a deck table that disagrees with the record's own summary line, a
corner that appears twice or not at all, a renamed column, a bracket whose
open end is not below its closed end, and an "Exercised patterns" row that
no longer states the transition the arc table below assumes. A record whose
shape changed fails the generator rather than feeding it a wrong number.

For the transition decks, the collection summary counts corners with
measurement values. The result table grades their paired edges. A passing
collection can contain an ambiguous or missing crossing, and the generator
omits that corner with its observed edge counts in coverage.

**Which end of a bracket is written.** The record brackets each
constraint: `-0.50 < T_su <= -0.40 ns` for a setup sweep, `+0.40 < T_h <=
+0.50 ns` for a hold sweep, the closed end being the measured pass bound and
the open end the first failing grid point. The view writes the closed end,
which asks the more of the input in both cases: the latest arrival that
passed for setup, the earliest departure that passed for hold. `T_su` is
negative at the slow corners because the capture edge is the macro's
buffered clock, one inverter pair behind the pin. Clock-to-`Q` is the *last*
50 % crossing of each `Q` bit, the slowest over all 32 bits and every timed
read (the record's own advice), which equals the first crossing here: no
bit crossed twice at any corner. A `Q` transition is the *largest* 10-90 %
transition, the same rule (take the slowest) applied to the edge's own
duration: the transition record pairs the 10 % and 90 % crossings of one
bit's own edge in one read, and the view takes the slowest of those 160
pairs at each load. A pulse width is the smallest swept width
that passed, so a corner at the sweep's 4 ns floor states 4 ns, which is the
floor and not a measured minimum; the coverage report marks those 28 axes.

**Table shape: what was measured, stated.** One input slew (the bench's
0.1 ns linear ramp, 0 to 100 % of VDD, 0.08 ns at the library's 10-90 %
thresholds, which the header sets) and two `Q` loads (20 and 100 fF per
bit) were measured, so `cell_rise`, `cell_fall`, `rise_transition` and
`fall_transition` are one-row, two-column tables and every constraint is a
scalar. The header comment of each file says so and the checker holds the
files to it. The transitions are measured, not modelled from the delays:
#838 collected every `Q` bit's 10 % and 90 % crossing series on the CLK-to-Q
deck's own circuit, stimulus and load, and the 50 % crossings collected in
the same runs give the delay record's CLK-to-Q numbers at every corner.

**Which arcs, under which condition.** Every `timing()` group carries the
state its deck measured it under as its `when`, so one file serves read,
write and idle cycles:

| Pin | `timing_type` | `when` | Tables | Decks |
|---|---|---|---|---|
| `Q` (bus) | `rising_edge`, `non_unate` | `!CEN & GWEN` | `cell_rise`, `cell_fall`, `rise_transition`, `fall_transition`: 1 slew x 2 loads | `clkq_c20`, `clkq_c100`, `clkq_slew_c20`, `clkq_slew_c100` |
| `A` (bus) | `setup_rising`, `hold_rising` | `!CEN & GWEN` (read) | rise and fall constraint | `arc_a_r` |
| `A` (bus) | `setup_rising`, `hold_rising` | `!CEN & !GWEN` (write) | rise and fall constraint | `arc_a_w` |
| `CEN` | `setup_rising` / `hold_rising` | `GWEN` (read), `!GWEN` (write) | `fall_constraint` / `rise_constraint` | `arc_cen_r`, `arc_cen_w` |
| `GWEN` | `setup_rising` | `!CEN` | `rise_constraint` (a rise reads: the read bracket), `fall_constraint` (a fall writes: the write bracket) | `arc_gwen_r`, `arc_gwen_w` |
| `GWEN` | `hold_rising` | `!CEN` | `fall_constraint` (read), `rise_constraint` (write) | `arc_gwen_r`, `arc_gwen_w` |
| `D` (bus) | `setup_rising` / `hold_rising` | `!CEN & !GWEN` | `rise_constraint` / `fall_constraint` (the edge captures 1) | `arc_d` |
| `D` (bus) | `setup_rising` / `hold_rising` | `!CEN & !GWEN` | `fall_constraint` / `rise_constraint` (the edge captures 0), only at a corner whose row is a clean PASS | `arc_d_zero` |
| `WEN` (bus) | `setup_rising` / `hold_rising` | `!CEN & !GWEN` | `fall_constraint` / `rise_constraint` | `arc_wen` |
| `CLK` | `min_pulse_width` | -- | `rise_constraint` (the high width), `fall_constraint` (the low width) | `sim/min-clock-pulse` |

`A` carries both rise and fall because its deck moved the address
`0xA7 <-> 0x3C` as a group, bits `A[0]`, `A[1]`, `A[7]` falling while
`A[3]`, `A[4]` rose. `CEN`, `GWEN` and `WEN` carry only the polarity
their deck exercised -- `CEN` falls into a capture and rises out of it,
`WEN` falls for setup and rises for hold -- because the record lists the
opposite polarity as not exercised and #200 forbids claiming it. `D` has a
deck for each polarity: `arc_d` moved a rising `D` into the edge and a
falling one out of it, `arc_d_zero` the reverse, and each table is the
bracket of its own deck. The two are separate measurements with separate
values; neither is inferred from the other.

**Using a view.** `CEN` and `GWEN` select the arc. `set_case_analysis 0 CEN`
with `set_case_analysis 1 GWEN` (read) or `0 GWEN` (write) resolves every
`when`. What OpenSTA then does, read from its own reports on these files
(`views/check_liberty_sta.py`, OpenROAD 26Q3-1510):

* A negative setup is honoured as measured: with `D` setup `-0.40` the
  data required time is 0.40 ns *after* the clock edge.
* A `when` that case analysis leaves unknown does not drop the check: with
  no case analysis at all every check of every mode is reported.
* `D` is checked in both polarities in write mode, each against its own
  deck's bracket, and in neither in read mode. The two polarities are not
  interchangeable: at `ss_125C_2v97` a falling `D` must stay until 0.70 ns
  and a rising one until 0.80 ns (both setup tables read -0.60 ns there);
  at `tt_025C_3v30` both setup tables read -0.40 ns and both hold tables
  0.50 ns; the two polarities differ in setup or in hold at 19 of the 27
  corners. A corner whose coverage entry lists the
  falling-setup and rising-hold tables as `unmeasured` has no check for
  those two edges; read the entry before relying on them.
* An unexercised polarity has no check -- a rising `WEN` gets no setup
  check, a falling `WEN` no hold check, likewise `CEN` -- and a pin held by
  `set_case_analysis` has none either. A consumer whose `WEN` or `CEN`
  changes in the other polarity gets no report on it; that is the honest
  content of the evidence, not an oversight.
* `rise_constraint` is the minimum high pulse and `fall_constraint` the
  minimum low pulse; the 1 x 2 tables interpolate linearly between the two
  measured loads (3.80 ns at 0.06 pF between 3.622 and 4.185 ns) and a
  reader extrapolates outside them on its own.
* `Q` carries `rise_transition` / `fall_transition` (#838), so OpenSTA
  raises no `STA-1210` and propagates the table's slew to the output port:
  0.377 ns rising and 0.320 ns falling at 20 fF, 1.581 ns and 1.273 ns at
  100 fF at `tt_025C_3v30`, each read with `-fields {slew}` at exactly the
  load's table value; at a load between the two it interpolates linearly
  (0.979 ns rising and 0.797 ns falling at 0.060 pF), as it does for the
  delay. Before #838 the file stated no `Q` transition, OpenSTA warned
  `STA-1210` twice per file and computed every downstream delay from a zero
  slew on `Q`.

**What a view does not state.** Nothing that was not measured: any pin
capacitance or `max_capacitance`; `min_period`
and any cycle time (`spec/macro-interface-decision.md` ratifies none; the
two pulse widths bound it instead); any power; dependence on slew; the
opposite polarity of each single-polarity arc (`CEN`, `WEN`), and the
falling-setup and rising-hold `D` tables at any corner the coverage report
lists them as unmeasured for; and bit-to-bit equivalence
of `D` and `WEN` (each bit supplied one grid offset per sweep) or of `A`
(`A[2]`, `A[5]`, `A[6]` never moved, and only as a group). The numbers are
schematic-level and nominal: the macro top netlist
`design/netlist/sram_256x32.spice` at `8b483b6d` with a reduced array
(rows 0, 15 and 41 populated, a 20 fF stand-in per bit line for the other
rows) and no wire RC -- a full-array or extracted run would move every
delay. Whether the committed layout is that netlist is the macro LVS
question; its verdict, and the limits it rests on, are stated in
[`layout/README.md` "The macro"](../layout/README.md#the-macro-issues-326-247),
which this guide links to rather than repeats.

**Checks.** The views are read back three ways:

1. `views/check_liberty.py` (CI, `npm run test:liberty`) does not import the
   generator (the two share only `views/liberty_corner.py`, the corner naming
   rule and the corner-table reader). It regenerates the views twice,
   requires both runs and the committed files to be byte-identical, then
   reads each file with its own parser of the Liberty grammar -- the same
   parser reads the foundry's 60 `gf180mcu_fd_ip_sram` files, with their tabs,
   `memory()` groups, omitted semicolons and multi-row values -- and fails on a
   file that is not ASCII, does not parse, repeats an attribute, carries the
   wrong library name, corner or operating conditions, departs from the 109-pin
   interface or the model's directions, has a `when` or `related_pin` naming no
   pin, an unknown timing type or attribute, a repeated table, a table whose
   values do not fit its template, or lacks a timing check the acceptance
   criteria list. It then holds every table to the coverage report, every
   coverage entry to the corner's own row of the record it cites, and the
   number in the file to the conservative end of that cell, re-read
   independently. The coverage report itself must be the ratified matrix,
   each corner once, shipped with a file or omitted for cells its own row
   carries, and every shipped corner must account for the two `arc_d_zero`
   tables exactly once each: written and traced to a clean PASS row of that
   record, or listed as `unmeasured` with cells of its own row there (a
   table in neither place, in both, or listed although its row is a clean
   PASS fails). `scripts/ci/test_gen_liberty.py` (`npm run test`) pins each of
   these on a fault that changes one thing.
2. `views/check_liberty_sta.py` (`views/verify.sh` step 7) is the second,
   independent read #200's acceptance criteria name, "a parser such as
   OpenSTA read": OpenROAD's OpenSTA reads each view beside the committed
   macro LEF and fails on a session that exits unsuccessfully, on a pin in
   one and not the other, on any error and on any warning (the `STA-1210`
   that a view without `Q` transitions raised is no longer expected); it
   then must use the view's own numbers in 41 checks per corner -- `A`,
   `CEN`, `GWEN`, `D` and `WEN` setup and hold in the mode each was
   measured, `Q` rise and fall at both loads, the `Q` slew OpenSTA
   propagates to the output port for a rise and for a fall at both loads,
   the high and low pulse widths -- and must report none where the record
   has no arc. The falling-`D` setup and rising-`D` hold checks follow each
   corner's own coverage entry: OpenSTA must use the table's number in write
   mode where the corner carries it, must report no check where the corner
   lists it as `unmeasured`, and must report neither in read mode.
3. `klt liberty check` parses the files, checks each library name against
   its filename, checks timing table dimensions and numeric values, and
   compares the expanded bus bits, scalar pins and supply pins with the
   macro LEF. The klt report records the declared corner and timing arcs.
   The repository parser checks those declarations against the ratified
   corner matrix, required arcs and measured values in the cited records.
   Step 7 also tests two scratch copies of the typical view. Removing the
   `VSS` pin gives `lef_only_pins`. Removing one value from the two-load
   `cell_rise` table gives `table_shape`. klt must exit 1 for each copy.

**Comparison against the foundry's Liberty** (a cited sanity check, per
#200's out-of-scope row; comparison, not copy). The nearest foundry macro's
`gf180mcu_fd_ip_sram__sram256x8m8wm1__tt_025C_3v30.lib`
(`~/.ciel/gf180mcuD/libs.ref/gf180mcu_fd_ip_sram/lib/`) states `CLK -> Q`
6.50 .. 7.71 ns (`cell_rise`, 49 values) over seven slew points
(0.02 .. 3.18 ns) and seven loads (0.010 .. 1.042 pF), two-dimensional
setup / hold tables over
slew, the clock widths as pin attributes (`min_pulse_width_high :
3.287265`, `min_pulse_width_low : 3.891015`) and `min_period : 8.55972`.
This repo's `sram_256x32__tt_025C_3v30.lib` states `CLK -> Q` 3.622 ns at
20 fF and 4.185 ns at 100 fF at one slew, scalar constraints, the widths as
a `min_pulse_width` timing group (6 ns and 4 ns, the 2 ns grid of a
functional sweep), and no `min_period`. Same order of magnitude at the same
corner; faster because it is a reduced-array schematic simulation with no
wire RC rather than a characterized layout, and wider (32 bits against 8).
Nothing more is concluded from the comparison.

**Tool friction resolved.** The released klt pinned in `klt-liberty-version`
provides the standalone Liberty read requested in #200. It needs only the
Liberty files and the macro LEF. [klayout-tools#9384](https://github.com/2AMLogic/klayout-tools/issues/9384)

## Pin geometry: every pin comes back `drawn`

`klt lef-abstract`'s response reports, per pin, a `geometry_source` --
`"drawn"` (real metal found at the declared position), `"synthesized"` (a
placeholder box), or `"none"` (no `PORT` at all, echoed in
`unroutable_pins[]`). Under the release the LEF step pins
(`klt-lef-version`, 0.10.1) **all 322
pins are `"drawn"`**, `unroutable_pins[]` is empty and `warnings[]` is empty.
History, since the answer changed twice:

* **Issue #120 (klt 0.4.0): 66 `synthesized`, 256 `none`.** The 256
  `WL<row>` pins were labelled on Poly2, which is not a `TYPE ROUTING` layer
  in gf180mcu's tech LEF, so there was no metal to find. A **design gap**.
* **Issue #121: 322 `synthesized`, 0 `none`.** `layout/sram_256x32/
  generate.py` reserves a 0.43 um strip at the array's left edge (where a row
  decoder would sit) and draws, per row, a Poly2 landing pad, a
  Poly2-to-Metal1 contact and a Metal1 pad flush with the macro boundary,
  then labels `WL<row>` on the Metal1 pad. Every pin still came back
  `synthesized`, because `klt lef-abstract` reused the socket's `layer`
  field (the label datatype, `Metal1_Label` (34, 10) / `Metal3_Label`
  (42, 10), which is what `klt socket-check` needs) to search for drawn
  polygons and so never looked at the drawing datatype. A **tool gap**,
  filed as klayout-tools#1614.
* **Issue #182 (klt 0.6.0): 322 `drawn`.** klayout-tools#1614 is closed and
  released; no change to the socket descriptor or the layout was needed.

What moved in the committed LEF between the synthesized and drawn
generations (`diff` of the `PIN` blocks): each `PORT` is now the real
conductor the label sits on instead of a small box around the label point.
For example `WL0` `RECT 0.0700 0.8950 0.3000 1.1250` -> `RECT 0.0000 0.8000
0.3700 1.2200` (exactly the Metal1 landing pad), `BL0` `RECT 0.6650 2.5850
0.8950 2.8150` -> `RECT 0.6300 0.0000 0.9300 5.4000` (the full bitline strap
across the bottom cell), `VDD`/`VSS` placeholders at the middle of the strap
-> the full-width Metal3 strap (e.g. `VDD` `RECT 0.4300 1377.8800 143.1500
1378.2600`). `OBS` follows: the Metal3 `OBS` shapes (2) are gone because
the supply straps are now entirely `PORT`, and Metal1 `OBS` drops from 33,088
to 32,832, exactly 256 fewer (the wordline landing-pad remainders:
each whole pad is now its pin's `PORT`, so nothing is left over for `OBS`). `SIZE` is unchanged.

The `PORT` geometry comes from drawn metal in the array core. Routability
of this LEF remains untested with `klt place-and-route`.

The full macro's abstract gets the same answer for the same reason: its
pins are labelled on `Metal2_Label`/`Metal3_Label` and drawn on the sibling
datatypes, so all 109 come back `drawn`.

## Comparison against the foundry's own abstract

`spec/sram.md` "Corner set" already takes a comparison-not-copy stance for
Liberty; the same applies here. Read directly from the PDK's shipped
`libs.ref/gf180mcu_fd_ip_sram/lef/gf180mcu_fd_ip_sram__sram256x8m8wm1.lef`
(`~/.ciel/gf180mcuD`) against this repo's own generated abstract:

| | Foundry `sram256x8m8wm1` | This repo's `sram_256x32_array` (core) | This repo's `sram_256x32` (full macro) |
|---|---|---|---|
| Scope | Full 1RW macro (`A[7:0]`, `CEN`, `CLK`, `D[7:0]`, `GWEN`, `Q[7:0]`, `WEN[7:0]`, `VDD`, `VSS` -- 37 pins) with periphery | Storage-array core only (`WL0..WL255`, `BL0..BL31`, `BLB0..BLB31`, `VDD`, `VSS` -- 322 pins), no periphery -- **not the same interface**, see "Scope" above | Full 1RW macro (`A[7:0]`, `CEN`, `GWEN`, `CLK`, `D[31:0]`, `WEN[31:0]`, `Q[31:0]`, `VDD`, `VSS` -- 109 pins) with periphery: the same interface at 32 bits, the 72 extra pins being the wider `D`/`Q` and the per-bit `WEN` (`spec/macro-interface-decision.md`) |
| `CLASS` | `BLOCK` | `BLOCK` (same) | `BLOCK` (same) |
| `SIZE` | 431.860 BY 340.880 um (0.1472 mm²) | 143.1500 BY 1382.4000 um (0.1979 mm²) -- exactly the GDS bbox (`layout/README.md`); 142.72 um of tiled cells plus the 0.43 um wordline landing-pad strip issue #121 added | 676.5300 BY 611.6250 um (0.4138 mm²) -- exactly the GDS bbox, 3.6 um of margin inside the left and right edges included (issue #867) |
| `SYMMETRY` | `X Y R90` | **none declared.** The foundry macro's rows/columns are built to be mirror-safe by construction; this array's cells are tiled by plain translation only (`layout/README.md` "Area" #1: "No mirroring"), and mirrored placement of this abstract has never been checked, so this repo does not claim a symmetry it has not verified -- consistent with "no claim without a testbench" | **none declared**, for the same reason: the macro's two array halves are mirror images of one drawn half (`layout/macro/generate.py`), which is a statement about how it was assembled, and mirrored placement of the whole macro has not been checked |
| Pin `USE`/`DIRECTION` | Standard LEF vocabulary: `INPUT`/`OUTPUT`/`INOUT`, `SIGNAL`/`POWER`/`GROUND` | Same vocabulary, this repo's own name-based heuristic (issue #120 Scope item 1): `WL*` `INPUT`/`SIGNAL`, `BL*`/`BLB*` `INOUT`/`SIGNAL`, `VDD` `INOUT`/`POWER`, `VSS` `INOUT`/`GROUND` | Same vocabulary, from two stated sources: `DIRECTION` is the behavioural model's port declaration, `USE` is `SIGNAL` or, for `VDD`/`VSS`, `POWER`/`GROUND` |
| Pin `geometry_source` | 100% real drawn geometry (a hand/tool-authored macro LEF, not `klt`-generated) | 100% (322/322) drawn, 0% synthesized, 0% none (klt 0.10.1) -- see "Pin geometry" above | 100% (109/109) drawn, 0% synthesized, 0% none (klt 0.10.1) |
| `OBS` layers | `Nwell`, `Metal1`, `Metal2`, `Metal3` | `Metal1`, `Metal2` (`Metal3` is entirely `PORT`; `Poly2` and `Nwell` excluded -- neither is `TYPE ROUTING` in the resolved tech LEF, so `klt lef-abstract` never represents them, matching its own documented scope: "irrelevant to a digital router working only in metal") | `Metal1`, `Metal2`, `Metal3` (`Poly2`/`Nwell` excluded as before) |
| `OBS` shape count / form | A handful of large `RECT`s per layer (a coarse, macro-interior guard-box abstraction) | 32,896 shapes (32,832 Metal1 + 64 Metal2), a mix of `RECT` and `POLYGON` -- every individually-merged shape reported exactly, no coarsening. This is a real, honest difference in abstraction philosophy, not a defect in either: the foundry's own LEF trades precision for a small file (26 KB); `klt lef-abstract`'s default is exact and this repo keeps it, so this repo's abstract is exact but large (`sram_256x32_array.lef` is ~5 MB) | 42,246 shapes, mostly `POLYGON` -- exact as well, so large in proportion (`sram_256x32.lef` is ~7.1 MB); `--obs-mode coarse` is noted under "The full-macro abstract" |
| `FOREIGN`/`ORIGIN` | `FOREIGN gf180mcu_fd_ip_sram__sram256x8m8wm1 ; ORIGIN 0.000 0.000 ;` | `FOREIGN sram_256x32_array 0.0000 0.0000 ; ORIGIN 0 0 ;` (same convention, `klt`'s own formatting; the array GDS is drawn at the origin) | `FOREIGN sram_256x32 0.0000 -252.5250 ; ORIGIN 0 0 ;` places the GDS lower-left at the LEF origin |

Macro-level area comparison is not meaningful for the array core, for the
same reason `layout/README.md` "Area" already gives for the bitcell/array:
the foundry macro is periphery-dominated and the core has no periphery. The
full macro's own area is now on record in its LEF (`SIZE`, 0.4138 mm²);
`spec/area-clock-pulse-power-decision.md`'s "Macro area" row still reads
"not yet measured" because it is a dated record -- updating it is a `spec/`
change, not this directory's.

## Reproducibility and hygiene

- `klt` from PyPI through `uvx --from`, never the `klt` on the host:
  `klayout-tools==0.10.1` (`klt-lef-version`) for `lef-abstract`, and the
  repo pin 0.8.0 (`signoff/klt-version`, the one `signoff/regenerate.sh`
  uses) for `socket-check`
- `klayout` pip package 0.30.14 (resolved by the `uvx` environment) for
  both abstracts' reports; 0.30.12 when the array core's were first minted
- PDK: `gf180mcuD`, tech LEF resolved via `--cell-library
  gf180mcu_fd_sc_mcu9t5v0` (the 9-track standard-cell library). Both
  libraries' tech LEFs declare the same Metal1-Metal3 `TYPE ROUTING` and
  `WIDTH` values used by the array-core abstract.
- **PDK search-root drift, disclosed rather than pinned away.** The committed
  report's `provenance.pdk` now reads `search root: ~/.ciel`, `open_pdks
  f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` -- not the
  `c6d73a35f524070e85faff4a6a9eef49553ebc2b` under `~/.volare` that
  `layout/README.md` and `spec/pdk-variant-decision.md` pin, and that issue
  #120's report recorded. The host's PDK install moved from `volare` to its
  successor `ciel` between the two runs, and `klt` resolves whichever search
  root it finds. This changes nothing in the abstract, and that is checked,
  not assumed: the only difference between the two revisions' resolved tech
  LEFs is `ANTENNAGATEPLUSDIFF 2` -> `15` on four layers (an antenna
  parameter `klt lef-abstract` never reads), and regenerating with an
  explicit `--pdk-root ~/.volare` (the pinned `c6d73a35` tree) produces a
  **byte-identical** `sram_256x32_array.lef`. `views/verify.sh` deliberately
  does not pin a `--pdk-root`, so it keeps reproducing whatever this host
  actually has.
  *Note 2026-10-27 (issue #173):* the repo pin is now `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
  (`sim/lib/pdk_pin.txt`, ciel, `~/.ciel`), so the drift described above is
  resolved going forward; the paragraph is left as the historical disclosure it was.
- No absolute host paths in any committed artifact (the #109 rule):
  `views/reports/sram_256x32_array.socket-check.json` has no PDK-derived
  field at all (`klt socket-check` never resolves one); `views/reports/
  sram_256x32_array.lef-abstract.json`'s `provenance` block already reports
  no raw path (`klayout_tools._provenance.build_provenance`: `pdk.source`
  is the literal string `"search root: ~/.ciel"`, `deck`/`input` are
  content hashes), and the one field that used to leak a resolved absolute
  path, the top-level `tech_lef`, is now written by klt itself as
  `$PDK_ROOT/ciel/gf180mcu/versions/<open_pdks commit>/gf180mcuD/...`
  (klayout-tools#9155, closed; 0.8.0 printed the host's absolute path
  there, and the reproduce commands piped the report through
  `sed "s#$HOME#~#g"` because `klt env-provenance lint-envelope`, klt's
  own absolute-path linter, rejected the un-rewritten report on exactly
  that field). The full macro's two reports are minted the same way
  (commands above, from the repo root with relative paths);
  `views/verify.sh` step 5 fails if anything in them but that provenance
  differs from a fresh run.

## What this does and does not prove

**Proves** (all reproducible via `./views/verify.sh`):

* A real socket descriptor exists for the array's full 322-port interface,
  generated (not hand-typed) from the array generator's own drawn label
  geometry, and validated clean by `klt socket-check` against the committed
  GDS -- outline and all 322 pins.
* A real LEF abstract exists: `MACRO sram_256x32_array`, `SIZE` matching
  the GDS bbox exactly, one `PIN` per declared port, `OBS` covering every
  routing-layer shape not claimed by a pin.
* A real LEF abstract of the full 1RW macro exists: `MACRO sram_256x32`,
  `SIZE` matching the macro GDS bounding box, exactly the 109 ratified pins
  with the behavioural model's directions, every pin backed by drawn metal
  (`unroutable_pins[]` empty), and `PIN` + `OBS` covering exactly the drawn
  routing metal once the GDS origin is subtracted (`views/check_lef.py`).
* Every declared port has routing-layer metal on its net: `unroutable_pins[]`
  is empty and no pin reports `geometry_source: "none"`. The 256 wordlines
  reach Metal1 through a real Poly2-to-Metal1 contact per row, and that
  geometry carries its own DRC/LVS evidence (`layout/README.md`: `klt drc`
  clean on the curated *and* the PDK's own 547-rule native deck, `klt lvs`
  `status: match`, 322/322 pins).
* Two real gaps in the current tool/design surface, found by pointing `klt`
  at this design for the first time (exactly `CLAUDE.md`'s stated purpose
  for this repo) and reported honestly: a crash bug (klayout-tools#1613,
  worked around by a runtime-patch wrapper until fixed) and a pin-layer gap
  (klayout-tools#1614, disclosed as 322 `synthesized` pins until fixed).
  Both are closed upstream and released in klt 0.6.0; issue #182 removed the
  wrapper and regenerated the LEF, and **all 322 pins now carry real, drawn
  `PORT` geometry**.
* A behavioural model of the 1RW macro interface exists, its port list
  checked identical (names, widths, order) to the committed netlist's by
  the same guard CI runs on the netlist, and its function pinned by a
  self-checking Icarus bench. The bench checks first-edge access after
  reset, per-bit masking, output hold and the seven expected words in the
  reduced-array SPICE smoke trace.
* Liberty timing views of the 1RW macro exist at all 27 ratified corners,
  generated from the `sim/` records by `gen_liberty.py`, byte-deterministic,
  and read back three ways: by this repo's own Liberty parser against the
  ratified interface, the decision record's corner table and every value's
  record row (`views/check_liberty.py`, in CI), by klt against the macro
  LEF pin set and the timing table dimensions, and by OpenSTA beside the
  macro LEF, every arc used at its stated number and every absent arc
  absent (`views/check_liberty_sta.py`).
* One instance of the full macro places and routes against its abstract in
  a stock OpenROAD flow with its row end caps on: all 107 signal pins
  reached, both supply straps landed, 0 routing violations, and `klt drc`
  clean on the merged GDS (`route/README.md`; issue #867). `./views/verify.sh`
  re-checks the committed DEF and reports (step 8) but does not re-route;
  `views/route/run.sh` does.

**Does not prove**:

* **A routable array core, or a wiring cross-check.** The full macro's
  abstract has been placed and routed once (`route/README.md`: 107 of 107
  signal pins reached, 0 routing violations, and `klt drc` clean on the
  merged GDS with the flow's row end caps on). Place-and-route
  remains untested for the array core's abstract, and a LEF-vs-netlist
  wiring cross-check remains untested for both abstracts.
* **Timing of the shipped layout.** The Liberty views time the schematic
  netlist with a reduced array and no wire RC, not the committed layout:
  nothing was extracted for them. They also state only what was measured --
  no pin capacitance, no cycle time, no power, and no
  constraint for a polarity no deck exercised or a bracket the coverage
  report lists as unmeasured ("The Liberty timing
  views" above). The behavioural model is **not** a substitute for them
  either: it has no timing at all, no `specify` block, no delays.
* **Model-vs-SPICE equivalence.** The `OPS` replay is agreement on one
  recorded vector set, not a proof the two descriptions agree everywhere --
  see "What the bench checks" above.

## References

- `spec/sram.md` -- ratified deliverables list this abstract is the first
  entry of.
- `spec/macro-interface-decision.md` -- the record `sram_256x32.v` is
  written from (decision rows 1-9 and "Behavior the record fixes").
- `sim/macro-smoke/smoke.py` -- the `OPS` vector table the bench replays.
- `layout/README.md` -- the array GDS, its DRC/LVS evidence, and the "A
  routed macro" bullet this issue updates.
- `layout/sram_256x32/generate.py` -- the array generator `gen_socket.py`
  reads its geometry from directly (not by re-deriving formulas by hand).
- [2AMLogic/klayout-tools#1613](https://github.com/2AMLogic/klayout-tools/issues/1613) --
  the `klt lef-abstract` crash bug the removed wrapper worked around (closed).
- [2AMLogic/klayout-tools#1614](https://github.com/2AMLogic/klayout-tools/issues/1614) --
  the pin-layer gap that made every metal-backed pin report `synthesized`
  (closed).
- `layout/macro/sram_256x32.gds` and `layout/macro/check_pins.py` -- the
  macro the full abstract is generated from, and the GDS-side pin check
  (`layout/verify.sh` step 5f) whose rules `views/check_lef.py` mirrors on
  the LEF.
- [klayout-tools#9153](https://github.com/2AMLogic/klayout-tools/issues/9153),
  [klayout-tools#9154](https://github.com/2AMLogic/klayout-tools/issues/9154),
  [klayout-tools#9155](https://github.com/2AMLogic/klayout-tools/issues/9155) -- the three gaps met while abstracting
  the full macro (`FOREIGN` origin, `power_ports` label datatype,
  `tech_lef` home path).
- [gf180-sram#199](https://github.com/2AMLogic/gf180-sram/issues/199) --
  the full-macro LEF abstract; [gf180-sram#201](https://github.com/2AMLogic/gf180-sram/issues/201)
  the macro GDS it abstracts.
- [gf180-sram#121](https://github.com/2AMLogic/gf180-sram/issues/121) --
  added the Metal1 wordline landing pads that closed the
  `unroutable_pins[]` gap (all 256 `WL<row>` pins).
- `sim/macro-timing/records/20261207-161405-0f6deee1.md`,
  `sim/min-clock-pulse/records/20261115-010427-185a422.md` and
  `sim/macro-timing/records/20261221-162319-8bb55827.md` -- the records
  every Liberty number is read from (issues #559, #328 and #840);
  `reports/sram_256x32.liberty-coverage.json` names the row behind each.
- [gf180-sram#200](https://github.com/2AMLogic/gf180-sram/issues/200) --
  the Liberty timing views; [gf180-sram#585](https://github.com/2AMLogic/gf180-sram/issues/585) --
  the rounded-label pulse-table import this directory's generator checks
  instead of trusting; [gf180-sram#247](https://github.com/2AMLogic/gf180-sram/issues/247) --
  macro LVS, still open, which the Liberty views do not wait for and do not
  claim.
- [klayout-tools#9384](https://github.com/2AMLogic/klayout-tools/issues/9384) --
  delivered the standalone Liberty and LEF pin check now run alongside
  this repo's parser and OpenSTA in `views/verify.sh` step 7.
- [gf180-sram#468](https://github.com/2AMLogic/gf180-sram/issues/468) --
  published the behavioural model, its bench and its pin guard (this
  directory's `sram_256x32.v` / `tb_sram_256x32.v` / `fv_sram_256x32.json`
  / `check_model.sh`). `klt functional-verification`'s `verilog_top` bench
  form ran it unmodified -- no klt gap was met, none filed.
