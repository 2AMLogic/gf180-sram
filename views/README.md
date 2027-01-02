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

## Current state

What is committed here and what its checks say now. Each row names the
section or file that holds the figures and the limits. How a view came to
its present form is in Git history and, for the timing, in
[`../sim/README.md`](../sim/README.md) and
[`../sim/macro-timing/README.md`](../sim/macro-timing/README.md).

| View | Verdict | Detail |
|---|---|---|
| Macro LEF, `sram_256x32.lef` | **Generated and checked.** `klt lef-abstract`: 109 pins drawn, 0 synthesized, 0 unroutable, `self_check: pass`, `power_pins: pass`. `klt socket-check`: `status: pass`. `views/check_lef.py`: **pass** -- `PIN` + `OBS` equal the drawn metal, and the antenna areas on the signal pins equal a fresh measurement of the GDS | "The full-macro abstract" below; `reports/sram_256x32.lef-abstract.json`, `reports/sram_256x32.socket-check.json` |
| Array-core LEF, `sram_256x32_array.lef` | **Generated; the storage-array core only, not the macro's interface.** `klt lef-abstract`: 322 pins drawn, 0 synthesized, 0 unroutable. `klt socket-check`: `status: pass`. Not placed or routed | "Scope" and "Pin geometry" below; `reports/sram_256x32_array.lef-abstract.json`, `reports/sram_256x32_array.socket-check.json` |
| Liberty views, `liberty/sram_256x32__<corner>.lib` | **27 shipped, 0 omitted.** `views/check_liberty.py --fresh`: **pass**. `klt liberty check --lef`: **pass**, 0 findings. `views/check_liberty_sta.py` (not in CI: it needs `openroad` and the PDK): **pass** -- OpenSTA reads all 27 beside the macro LEF with no error and no warning. The numbers are schematic-level, on a reduced array with no wire RC | "The Liberty timing views" below, which has the measured ranges; `reports/sram_256x32.liberty-coverage.json`, `reports/sram_256x32.liberty-check.json` |
| Route, `route/` | **One macro instance placed, routed and timed against the macro LEF.** `status: ok`, 0 detailed-routing violations, 0 unrouted nets, 107 of 107 signal pins reached, `klt drc --deck gf180mcu` `clean` on the merged GDS, 0 setup and 0 hold violations at 20 ns on the `tt_025C_3v30` view. `route/check_route.py`: **pass**. One placement, one corner, ideal clock. **The LEF has no `Nwell` obstruction**, and its `SIZE` includes the 3.6 um margin inside the macro's left and right edges, so apply the lateral keep-away when placing a neighbour | [`route/README.md`](route/README.md): the verdict table, ["Lateral keep-away for an integrator"](route/README.md#verdict) under it, and "Antenna" |
| Verilog model, `sram_256x32.v` | **Functional only, no timing.** `views/check_model.sh`: **pass** -- the port list is the netlist's and the self-checking bench passes | "The behavioural Verilog model" below |

`./views/verify.sh` re-runs every check named above ("Reproducing and
re-checking" below). It checks the committed route without re-routing;
`views/route/run.sh` re-routes. What the views do not prove is in "What this
does not prove".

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
  record_flags.py                       the one owner of the six characterization record
                                         flags' spelling, taken by gen_liberty.py and
                                         check_liberty.py alike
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
                                         numbers, the two antenna statements of a
                                         PIN), read by check_lef.py,
                                         route/check_route.py and gen_liberty.py alike
                                         (issues #875, #901, #1059)
  antenna.py                            measures each pin's net on the macro GDS the
                                         way the PDK's antenna deck does and adds
                                         ANTENNAGATEAREA / ANTENNADIFFAREA to the
                                         signal pins of a klt lef-abstract output
                                         (issue #1059)
  check_lef.py                          checks sram_256x32.lef against the macro
                                         GDS (geometry and antenna areas), the #198
                                         pin list and the model, and the GDS pin
                                         labels against that list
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
  the 109-pin interface of `spec/macro-interface-decision.md`
  (`A[7:0] CEN GWEN CLK D[31:0] WEN[31:0] Q[31:0] VDD VSS`). The LEF macro,
  GDS top cell, behavioural model and Liberty `cell (...)` share the
  [macro cell name](../spec/macro-interface-decision.md#macro-cell-name)
  `sram_256x32` (#847). Consumers using another name map it to this master.
  See "The full-macro abstract" below.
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
  core-only per-bit area. Its own evidence is its row of "Current state"
  above and "Pin geometry" below.

The **behavioural model** exposes the 1RW macro pins
`A[7:0] CEN GWEN CLK D[31:0] WEN[31:0] Q[31:0] VDD VSS` in the order
defined by `design/netlist/sram_256x32.spice`. Their behaviour follows
`spec/macro-interface-decision.md`.
For RTL simulation, a consumer such as `gf180-riscv-soc` compiles this
file in place of its `sram_256x32` black-box declaration (issue #197).

## The behavioural Verilog model (`sram_256x32.v`, issue #468)

A **functional-only** model of the 1RW macro: one 256 x 32 memory array,
one registered read port, per-bit active-low write mask. It carries **no
timing**: no `specify` block, no delays, no setup/hold checks. The macro's
timing is in the Liberty views ("The Liberty timing views" below). It is
**not** transcribed from the foundry `gf180mcu_fd_ip_sram`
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
same `expected()` function `views/check_lef.py` holds the GDS labels and the
LEF pins to.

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
   bytes to the committed LEF. The full macro's comparison is made in step 4,
   because klt's file does not carry the antenna areas (issue #1059).
4. It runs `views/check_lef.py --abstract <klt's macro LEF> --controls`,
   which measures the macro GDS once (issue #1723). `views/antenna.py`'s
   `add_to_lef` adds the areas to the signal pins of klt's file, and that
   two-step output must equal the committed LEF byte for byte. Then the
   committed LEF is checked against the macro GDS, the #198 pin list and the
   behavioural model, the GDS pin labels against that list and the metal
   under them, its antenna statements against the same measurement,
   with three negative controls on those statements (the klayout module only,
   no PDK).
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
   LEF and requires the setup, hold, CLK-to-Q and pulse-width arcs and the
   `Q` slews OpenSTA lists to equal the coverage report's; it needs `openroad`
   on `PATH` and the PDK's tech LEF, and `SKIP_LIBERTY_STA=1` skips it.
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

# 5. the full macro: LEF abstract, its report minted like the array's. klt's
#    file goes to scratch, because step 5b adds the antenna statements
uvx --from "klayout-tools==$(cat views/klt-lef-version)" klt lef-abstract \
    layout/macro/sram_256x32.gds \
    --socket views/sram_256x32.socket.json \
    --macro-name sram_256x32 \
    --cell-library gf180mcu_fd_sc_mcu9t5v0 \
    --class BLOCK --pdk gf180mcuD --format json \
    -o sram_256x32.klt.lef \
  > views/reports/sram_256x32.lef-abstract.json

# 5b. the full macro: the antenna areas of its pins, measured on the GDS the
#     way the PDK's antenna deck measures a net, added to the signal pins
#     (the pinned klt lef-abstract writes none: #2430)
uv run --with klayout python3 views/antenna.py \
    --lef sram_256x32.klt.lef --gds layout/macro/sram_256x32.gds \
    -o views/sram_256x32.lef
rm sram_256x32.klt.lef

# 6. the full macro: the LEF against the GDS, the pin list and the model, the
#    GDS pin labels against that list, its antenna statements against the GDS,
#    and the three negative controls
uv run --with klayout python3 views/check_lef.py --controls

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
hand-edited, and since issue #1059 `views/antenna.py` adds one statement per
measured area to each signal pin after klt has written it:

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

**Antenna areas** (issue #1059, `spec/antenna-decision.md`). Between `USE`
and `PORT`, where the PDK's own SRAM LEF carries them, each signal pin has
the statements the GDS backs and no others: `ANTENNAGATEAREA 0.4200` on
`CLK` and on each `Q[*]`, `ANTENNADIFFAREA 1.0350` on every signal pin but
`CLK`; `VDD` and `VSS` have none. A router's antenna check reads them as the
thin-oxide gate area and the diffusion area the pin's net reaches inside the
macro. `views/antenna.py` measures them on the committed GDS with the PDK
antenna deck's own model -- the deck's `connect` calls for what is one net,
its `nom_gate` for the gate area and its `darea` for the diffusion area --
and a GDS that draws a layer changing those classes (Dualgate, the resistor
marker, deep N-well, the natural-Vt marker) is refused rather than
approximated. The pinned klt writes none of this (#2430), so `verify.sh`
step 4 compares the committed LEF with klt's output plus these lines, and
`views/check_lef.py` holds every value to the GDS. The metal inside the
macro is **not** stated in the LEF. The decision record says how much there
is and what an integrator must check because of it.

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
back and requires every `PIN` + `OBS` shape (42,347 of them) to equal the
drawn Metal1/Metal2/Metal3 once that origin is subtracted, each `PORT` to
contain its GDS label and reach its edge, `SIZE` to match the GDS bounding
box dimensions, and `FOREIGN` to match its lower-left. It checks all 109
pin names for missing entries and duplicates and compares each `DIRECTION`
with the model. It is also the one check of the GDS pin labels (issue #2703):
each pin has one label and the GDS holds no other text on any layer of any
cell, a signal's label is on 36/10 and a supply's on 42/10, the 4 x 4 dbu
square centred on a label is all drawn metal of its own layer (36/0 or 42/0,
so a label on the edge of its metal fails), a supply's label is itself in the
top 12 um, and `D[i]`, `WEN[i]` and `Q[i]` each run left to right as `i`
increases. Since issue #1059 it also requires each signal pin's
`ANTENNAGATEAREA` and `ANTENNADIFFAREA` to be exactly the statements the GDS
backs: a fresh `views/antenna.py` measurement of each pin's net, which
fails a missing statement, one the GDS does not back, a value more than
0.00005 um^2 off it, a `LAYER` qualifier, a second statement and any
statement on a supply pin. It needs only the klayout module, so it runs
without the PDK: in `views/verify.sh` (step 4, with `--controls`), and in CI's `harness` job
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

**Obstructions.** 42,238 `OBS` shapes (38,454 Metal1, 3,324 Metal2, 460
Metal3; 39,008 of them `POLYGON`s), exact to the drawn metal with the pin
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
  the route row of "Current state" above, `route/README.md`). One
  placement, one orientation and one seed were tried. The array core's
  abstract has not been placed or routed.
* **Timing.** None in the LEF or in the model; the Liberty timing views
  are "The Liberty timing views" below.
* **Antenna safety.** The antenna statements let a router count the macro's
  gates and diffusion; they do not make its check the deck's. The metal
  inside the macro is not stated, this OpenROAD checks a net only through
  an `INPUT` pin with gate area (so not a `Q` net on its own), and the one
  routed block has no wire long enough to violate. The PDK's antenna deck
  on the merged GDS is the integrator's check for the nets that reach `CLK`
  and `Q[*]` (`spec/antenna-decision.md`, `route/README.md` "Antenna").

**Tool friction filed** while generating it. All four issues are closed
upstream:

| Gap | What it means here today |
|---|---|
| [klayout-tools#9153](https://github.com/2AMLogic/klayout-tools/issues/9153): `FOREIGN` was always `0 0` | Fixed in the release the LEF step runs |
| [klayout-tools#9155](https://github.com/2AMLogic/klayout-tools/issues/9155): the report's `tech_lef` was an absolute host path | Fixed in the same release, which writes a `$PDK_ROOT`-relative path |
| [klayout-tools#9154](https://github.com/2AMLogic/klayout-tools/issues/9154): `klt socket-check` looked for a supply only on its label datatype | `socket-check` still runs the 0.8.0 repo pin, so the descriptor names `metal_layer` for `VDD` and `VSS` |
| [klayout-tools#11330](https://github.com/2AMLogic/klayout-tools/issues/11330): `klt lef-abstract` wrote no `ANTENNA` statement | klt 0.10.14 added `--antenna`. The pinned 0.10.1 does not have it, so `views/antenna.py` adds the areas. Whether to switch is [#2430](https://github.com/2AMLogic/gf180-sram/issues/2430) |

## The Liberty timing views (`liberty/`, issue #200)

**What they are.** 27 NLDM Liberty files, `sram_256x32__<corner>.lib`, one
per corner of the ratified set of `spec/sram.md`, each carrying the timing
the macro showed at its external pins: clock-to-`Q` and the `Q` output
transition, setup and hold on `A`, `CEN`, `GWEN`, `D` and `WEN`, and the
minimum `CLK` high and low widths.
Each file's `library (...)` is its file stem (`sram_256x32__tt_025C_3v30`,
the naming rule of `spec/macro-interface-decision.md`) and its cell is
`sram_256x32`, with the 109 pins of the macro LEF: the signals as `pin` and
`bus` groups, `VDD` and `VSS` as `pg_pin`.
`gen_liberty.py` writes them from committed evidence alone -- no PDK, no
`klt`, no simulation -- so, like `sim/signoff-summary.md`, they are a
derived artifact of the `sim/` records and are regenerated and byte-compared
on every run of the checker.

**The measured ranges, over the 27 corners.** One input slew (0.08 ns) and
two `Q` loads (20 fF and 100 fF per bit) were measured. Each view carries its
own corner's values, and `reports/sram_256x32.liberty-coverage.json` names
the record row behind each one.

| | |
|---|---|
| Clock-to-`Q` | rise 2.569 .. 6.039 ns and fall 2.546 .. 5.980 ns at 20 fF, rise 2.972 .. 6.885 ns and fall 2.923 .. 6.729 ns at 100 fF -- the last 50 % crossing of the slowest bit and read |
| `Q` transition | 10-90 % of VDD, the elapsed time between each bit's own threshold crossings (t90 - t10 for a rise, t10 - t90 for a fall): rise 0.272 .. 0.567 ns and fall 0.235 .. 0.484 ns at 20 fF, rise 1.136 .. 2.366 ns and fall 0.947 .. 1.923 ns at 100 fF -- the largest paired transition of all 32 bits and timed reads (#838); OpenSTA propagates these on `Q` instead of a zero slew |
| Setup / hold | the closed end of each bracket: `A`, `CEN` and `GWEN` 0.00 ns setup and 0.75 ns hold in read and in write mode; `D` setup -0.60 .. -0.30 ns for a rising input and -0.60 .. -0.20 ns for a falling one, hold 0.30 .. 0.70 ns for a falling input and 0.40 .. 0.80 ns for a rising one (the falling-setup and rising-hold tables at all 27 corners); `WEN` setup -0.60 .. -0.20 ns and hold 0.40 .. 0.70 ns. The `D` and `WEN` setup values are negative by measurement |
| `CLK` widths stated | one pair per corner, recorded passing with both phases applied (#1104): high / low 4 / 4 ns at 2 corners, 6 / 4 ns at 14, 8 / 4 ns at 2, 8 / 6 ns at 8 and 10 / 6 ns at `ss_125c_2.97v`. See "The `CLK` widths" below |
| Min `CLK` width per phase | each with the other phase at 10 ns, not usable together at 9 corners: high 6 ns at 20 corners, 8 ns at 5 and 4 ns at 2 (the sweep's grid floor); low 4 ns at 26 corners (grid floor) and 6 ns at `ss_125c_2.97v` |

**Where every number comes from.** The generator reads the graded record
`sim/macro-timing/records/20261222-123250-f385d44c.md` (issue #939: the
#559 delay and setup / hold decks, re-collected in one campaign on the
committed netlist), the `Q` transition record
`sim/macro-timing/records/20261222-143706-d6f81402.md` (issue #838, re-collected in the same
campaign), the applied-together `CLK` pair record
`sim/clk-pattern/records/20261226-022308-4771ff4c.md` (issue #1006, see "The
`CLK` widths" below) and the pulse-width record
`sim/min-clock-pulse/records/20261222-123251-f385d44c.md` (issue #328, re-collected) that
the timing record reuses -- one pin, `record_markdown.PULSE_RECORD`, names
that pulse record for this generator and the timing renderer alike; it does
not re-grade the raw `klt sim` reports. Before #939 the same decks were
read from `20261207-161405-0f6deee1.md` and `20261221-161745-b8267667.md`
(the merged 27-corner view of two collections each) on the netlist before
#869; those records stand as written. A corner ships only when every deck
the acceptance criteria list carries a *clean* PASS row for it -- a complete
sweep whose bracket carries no note, a CLK-to-Q row with every arc timed and
no glitch, a transition row with every edge paired and no ambiguous or
missing edge. Both `Q` formats time the same five reads of 32 bits, so each
is held to all 160 edges (`arcs timed` and `edges paired` alike: an equal
but short count such as `0/0` is not clean) and to a rise and a fall cell
whose every span is ordered, its minimum no above its maximum. Only a delay
cell may state two spans, a bit's first and last crossing, and the last
crossing's maximum is written (#2685). Any other corner would be written to
the coverage report as omitted with the cells of its own row, never
back-filled; against the committed records none is. Run against the first
record alone the generator ships nothing and names, for every corner, the
decks it lacks (`scripts/ci/test_gen_liberty.py` pins both outcomes).

The two `D` transitions those collections did not exercise -- setup of a
falling input and hold of a rising one -- come from a third record,
`sim/macro-timing/records/20261222-123920-f385d44c.md`
(issue #840, the `arc_d_zero` deck, re-collected in the same campaign as
the first: the target word is written all ones and read back, the edge must
capture zeros, and a read tells a missed write from a captured one). It was
measured on the same DUT revision, reduced array,
`Q` load, input slew and 32-point offset grid as `arc_d`; the generator
refuses a record that states another DUT revision or reduced array, a
different exercised transition, a summary that miscounts its table, a
missing or duplicated corner, or a second section naming the deck beside
its own, whichever of the two comes first (#2589: the independent check
keeps the last table under a deck's name, so the two readers would
otherwise take different tables). This deck is **not** a condition for shipping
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
pairs at each load. A per-phase minimum pulse width is the smallest swept width
that passed, so a corner at the sweep's 4 ns floor states 4 ns, which is the
floor and not a measured minimum; the coverage report marks those 28 axes.

**The `CLK` widths** (issue #1104). A timing tool reads the two values of a
`min_pulse_width` group as usable together, but each per-phase minimum was
found with the other phase at 10 ns, and applied together at the
layout-derived bit-line load the two minima failed at 9 of 27 corners. So a
view states a pair that was recorded **passing with both phases applied**,
never one graded `FAIL`; neither width is under the corner's minimum, and at
some corners one or both are above it. Each coverage entry names the choice in
its `CLK` tables' `pair.basis`:

| `pair.basis` | Pair | Corners | Evidence |
|---|---|---|---|
| `stated_pair` | the corner's two minima | 18 | that corner's `PASS` row in the pair record |
| `common_pair` | 8 ns high / 6 ns low | 8 (`ff_125c_2.97v`, `tt_25c_2.97v`, `tt_125c_2.97v`, `tt_125c_3.30v`, `tt_125c_3.63v`, `ss_-40c_2.97v`, `ss_25c_3.30v`, `ss_125c_3.30v`) | the pair record's 8 / 6 ns run, which fails only at `ss_125c_2.97v` |
| `sweep_point` | 10 ns high / 6 ns low | 1 (`ss_125c_2.97v`) | the low-axis sweep point of the layout-load record `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md` |

`min_pulse_width` implies that every wider clock passes. **That is not shown**:
only the clocks actually run are measured. `--pair-record` selects another
pair record, and `check_liberty.py` refuses a view stating a pair the selected
record grades `FAIL`, or one no record shows passing. It reads the pair at the
view's own corner (#2626): the two `CLK` tables must cite one pulse row, and
that row must name the corner's process, temperature and supply, so a pair
that failed there is not accepted on the row of a corner where it passed.
Those two tables are the only `min_pulse_width` tables a view may carry
(#2710): `CLK`'s unconditional `rise_constraint` from the sweep's high axis
and `fall_constraint` from its low axis. A width under another pin or under a
condition is refused and never read as the `CLK` width of its edge, so a copy
of a passing width cannot hide a failed pair.

Both commands read a row of the pair record only as the verdict of the run
its own widths name (#2681). The row's `variant` must be the tag of that
clock's deck at the layout-derived load -- `h06_l04_blload` for 6 / 4 ns --
whichever pair the row states and whether it is a `PASS` or a `FAIL`. A row
whose widths and variant disagree, by naming another clock's run or the
20 fF stand-in's deck (the tag without `_blload`), fails generation and the
check alike, so a failed pair is never written on the `PASS` of a different
clock. A custom `--pair-record` with such a row is refused, not read.

**Table shape: what was measured, stated.** One input slew (the bench's
0.1 ns linear ramp, 0 to 100 % of VDD, 0.08 ns at the library's 10-90 %
thresholds, which the header sets) and two `Q` loads (20 and 100 fF per
bit) were measured, so `cell_rise`, `cell_fall`, `rise_transition` and
`fall_transition` are one-row, two-column tables and every constraint is a
scalar. The header comment of each file says so and the checker holds the
files to it. Which index is which is the table template's statement, and the
checker reads it by attribute name (#2719): `variable_1` must be
`input_net_transition` and `variable_2` `total_output_net_capacitance`, in
every `lu_table_template` the file declares and on whichever line. With the
two numbers exchanged the one slew is read as the only load, and OpenSTA
then reports the same `Q` delay at 20 and at 100 fF. The generator keeps
that ramp once (`INPUT_RAMP_NS`) and writes
the header's ramp and slew, the tables' slew index and the coverage report's
`input_slew_ns` from it, and it is the ramp every record must state;
`scripts/ci/test_gen_liberty.py` holds each header's slew to the records'
ramp and to the index of its file's `Q` tables (#2410). The transitions are
measured, not modelled from the delays:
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
| `CLK` | `min_pulse_width` | -- | `rise_constraint` (the high width), `fall_constraint` (the low width) | `sim/min-clock-pulse`, `sim/clk-pattern` |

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
(`views/check_liberty_sta.py` as it was at `ce54676e`, which timed each mode;
today's script compares the arcs OpenSTA lists and sets no mode; OpenROAD
26Q3-1510):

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
* `min_pulse_width`'s `rise_constraint` is the high width and
  `fall_constraint` the low width of one pair recorded passing together (see
  "The `CLK` widths"), not necessarily each minimum.
* The 1 x 2 tables interpolate linearly between the two
  measured loads and a reader extrapolates outside them on its own.
* `Q` carries `rise_transition` / `fall_transition` (#838), so OpenSTA
  raises no `STA-1210` and propagates the table's slew to the output port:
  0.377 ns rising and 0.318 ns falling at 20 fF, 1.581 ns and 1.273 ns at
  100 fF at `tt_025C_3v30`, each read with `-fields {slew}` at exactly the
  load's table value; at a load between the two it interpolates linearly,
  as it does for the delay. Before #838 the file stated no `Q` transition,
  OpenSTA warned `STA-1210` twice per file and computed every downstream
  delay from a zero slew on `Q`.

**Input pin capacitance** (issue #1014). Every input pin and input bus
carries `rise_capacitance`, `fall_capacitance` and `capacitance` (the larger
of the two), from [`../sim/pin-cap/`](../sim/pin-cap/README.md): the device
load measured at that corner, **plus** the wire capacitance extracted from the
macro layout. The wire part is included; it is the same at every corner. A
data pin's value is the one measured with `CLK` low, where the pin also
drives its flop's transparent latch node; the `CLK`-high values are smaller
and are only in the record (a min-delay analysis of a path that moves a data
pin while `CLK` is high therefore overstates that path's delay). `CLK` carries
the larger of its two input states. A bus carries its largest bit; the
generator refuses a record whose stated bit spread exceeds 1 %.
`check_liberty.py` fails a view whose input pin lacks a value or differs from
the record. The record states each load once (#2712): a pin with two rows in
the wire table, or a corner with two rows in either device-load table the
values are summed from, stops the generator before it writes anything and
fails the checker's own read of the record, whichever row comes last. Both
used to keep the last wire row of a pin, so a second `CLK` row changed that
pin's load in all 27 views and the changed views passed.

**Clock period** (issue #1027). **No view states `min_period`**: the records
support no minimum at any corner, because shorter combinations of the two
phases were not all run. The shortest clock shown at all 27 corners is 10 ns
high and 6 ns low (16 ns); it is **not the minimum period**. The
[decision record](../spec/clock-pulse-bound-decision.md#clock-period) gives the
conditions of that run and the shorter clocks that passed per corner. The view
headers name 10 / 10 ns (20 ns), which also passes at all 27.

**What a view does not state.** Nothing that was not measured or not
supported: `max_capacitance`; `min_period`
and any cycle time (see "Clock period" above;
`spec/macro-interface-decision.md` ratifies none); any power; dependence on slew; the
opposite polarity of each single-polarity arc (`CEN`, `WEN`), and the
falling-setup and rising-hold `D` tables at any corner the coverage report
lists them as unmeasured for; and bit-to-bit equivalence
of `D` and `WEN` (each bit supplied one grid offset per sweep) or of `A`
(`A[2]`, `A[5]`, `A[6]` never moved, and only as a group). The numbers are
schematic-level and nominal: the macro top netlist
`design/netlist/sram_256x32.spice` at `70515821` with a reduced array
(rows 0, 15 and 41 populated, a 20 fF stand-in per bit line for the other
rows) and no wire RC -- a full-array or extracted run would move every
delay. Whether the committed layout is that netlist is the macro LVS
question; its verdict, and the limits it rests on, are stated in
[`layout/README.md` "The macro"](../layout/README.md#the-macro-issues-326-247),
which this guide links to rather than repeats.

**Checks.** The views are read back three ways:

1. `views/check_liberty.py` (CI, `npm run test:liberty`) does not import the
   generator (the two share only `views/liberty_corner.py`, the corner naming
   rule and the corner-table reader, `views/record_flags.py`, the spelling
   of the six record flags, and `views/check_liberty_sta.py`, the tables each
   view must carry). It regenerates the views twice,
   requires both runs and the committed files to be byte-identical, then
   reads each file with its own parser of the Liberty grammar -- the same
   parser reads the foundry's 60 `gf180mcu_fd_ip_sram` files, with their tabs,
   `memory()` groups, omitted semicolons and multi-row values -- and fails on a
   file that is not ASCII, does not parse, repeats an attribute, carries the
   wrong library name, corner or operating conditions, or departs from the
   109-pin interface or the model's directions. Every timing group must
   declare `CLK` as its `related_pin`. The checker rejects unknown timing
   attributes, repeated tables and values that do not fit the template.
   Each template must have a name and exactly two axes, `variable_1` for
   slew and `variable_2` for load (#2719). The required
   tables are the OpenSTA checker's own (`REQUIRED_TABLES`: 26 keys, without
   the two `arc_d_zero` tables a corner may list as unmeasured), each held by pin,
   timing type, `when` and table name, so a view and a coverage report that
   omit write-mode `CEN` setup together are refused and the read-mode table
   cannot stand in for it (#2677). The checker allows only those 26 keys
   and the two `arc_d_zero` keys. It rejects a write-mode table on `Q` even
   if the coverage report lists it too. It also rejects a read arc timed
   from `CEN` because every arc must reference `CLK` (#2718). It then holds
   every table to the coverage report, every coverage entry to the corner's
   own row of the record it cites, and the number in the file to the
   conservative end of that cell, re-read independently.
   A setup table is held to the row's `T_su` cell and a hold
   table to its `T_h` cell: the table's own timing type picks the cell and
   the sweep the entry must name, so a citation that calls itself the other
   sweep cannot put a setup bracket in a hold table (#2636). Which deck's
   row that is, is not the entry's choice either: the checker keeps the
   setup and hold rows of the table under "Which arcs, under which
   condition" as its own mapping
   (`CONSTRAINT_DECKS`: pin, timing type and `when`, then each edge's deck)
   and requires that deck of each table, in that deck's record, so a clean
   bracket of another pin or mode is refused even where the two numbers
   agree, and a setup or hold table no deck measured has nothing to cite
   (#2686). The coverage
   report itself must be the ratified matrix,
   each corner once, shipped with a file or omitted for cells its own row
   carries, and every shipped corner must account for the two `arc_d_zero`
   tables exactly once each: written and traced to a clean PASS row of that
   record, or listed as `unmeasured` with cells of its own row there (a
   table in neither place, in both, or listed although its row is a clean
   PASS fails). `scripts/ci/test_gen_liberty.py` (`npm run test`) pins each of
   these on a fault that changes one thing.
2. `views/check_liberty_sta.py` (`views/verify.sh` step 7) is the second,
   independent read #200's acceptance criteria name, "a parser such as
   OpenSTA read". OpenROAD's OpenSTA reads each view beside the committed
   macro LEF and lists every timing arc and `Q` slew at both output loads.
   That list must equal the corner's coverage entry: the same arcs on every
   bit, under the same `when`, with the same values to four digits. A missing
   arc, an extra one, any error and any warning (so also a pin in only one of
   LEF and Liberty) fail. So does an entry whose tables are not the macro's:
   the 26 every view has and the two of `arc_d_zero` where a corner carries
   them.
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
This repo's `sram_256x32__tt_025C_3v30.lib` states `CLK -> Q` 3.745 ns at
20 fF and 4.308 ns at 100 fF at one slew, scalar constraints, the widths as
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
(`klt-lef-version`, 0.10.1) **all 322 pins of the array core and all 109 of
the macro are `"drawn"`**, and `unroutable_pins[]` and `warnings[]` are empty.

Two things had to change before the array core got that answer. The wordlines
were bare Poly2, which is not a routing layer, so issue #121 added a Metal1
landing pad per row. `klt lef-abstract` also searched for metal on a pin's
label datatype, which
[klayout-tools#1614](https://github.com/2AMLogic/klayout-tools/issues/1614)
fixed in klt 0.6.0 (issue #182). That release also fixed a crash met on the
first run, [klayout-tools#1613](https://github.com/2AMLogic/klayout-tools/issues/1613).

The `PORT` geometry comes from drawn metal in the array core. Routability
of the array-core LEF remains untested with `klt place-and-route`.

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
| `OBS` shape count / form | A handful of large `RECT`s per layer (a coarse, macro-interior guard-box abstraction) | 32,896 shapes (32,832 Metal1 + 64 Metal2), a mix of `RECT` and `POLYGON` -- every individually-merged shape reported exactly, no coarsening. This is a real, honest difference in abstraction philosophy, not a defect in either: the foundry's own LEF trades precision for a small file (26 KB); `klt lef-abstract`'s default is exact and this repo keeps it, so this repo's abstract is exact but large (`sram_256x32_array.lef` is ~5 MB) | 42,238 shapes, mostly `POLYGON` -- exact as well, so large in proportion (`sram_256x32.lef` is ~7.1 MB); `--obs-mode coarse` is noted under "The full-macro abstract" |
| `FOREIGN`/`ORIGIN` | `FOREIGN gf180mcu_fd_ip_sram__sram256x8m8wm1 ; ORIGIN 0.000 0.000 ;` | `FOREIGN sram_256x32_array 0.0000 0.0000 ; ORIGIN 0 0 ;` (same convention, `klt`'s own formatting; the array GDS is drawn at the origin) | `FOREIGN sram_256x32 0.0000 -252.5250 ; ORIGIN 0 0 ;` places the GDS lower-left at the LEF origin |

Macro-level area comparison is not meaningful for the array core, for the
same reason `layout/README.md` "Area" already gives for the bitcell/array:
the foundry macro is periphery-dominated and the core has no periphery. The
full macro's own area is in its LEF (`SIZE`, 0.4138 mm²) and in
`spec/area-clock-pulse-power-decision.md`.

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

## What this does not prove

* **A routable array core, or a wiring cross-check.** The full macro's
  abstract has been placed and routed once (`route/README.md`: 107 of 107
  signal pins reached, 0 routing violations, and `klt drc` clean on the
  merged GDS with the flow's row end caps on). Place-and-route
  remains untested for the array core's abstract, and a LEF-vs-netlist
  wiring cross-check remains untested for both abstracts.
* **Timing of the shipped layout.** The Liberty views time the schematic
  netlist with a reduced array and no wire RC, not the committed layout:
  only the input pin capacitance includes extracted wire capacitance. They
  also state only what was measured -- no `max_capacitance`, no cycle time, no
  power, and no
  constraint for a polarity no deck exercised or a bracket the coverage
  report lists as unmeasured ("The Liberty timing
  views" above). The behavioural model is **not** a substitute for them
  either: it has no timing at all, no `specify` block, no delays.
* **Model-vs-SPICE equivalence.** The `OPS` replay is agreement on one
  recorded vector set, not a proof the two descriptions agree everywhere --
  see "What the bench checks" above.
