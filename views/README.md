# views

The files a chip integrator needs to use the 256 x 32 SRAM macro, and the
scripts that generate and check them.

| View | File | What the checks show |
|---|---|---|
| Macro LEF | `sram_256x32.lef` | 109 pins, all on drawn metal. Every pin and obstruction shape equals the GDS, and so do the pin antenna areas |
| Liberty timing | `liberty/sram_256x32__<corner>.lib` | 27 files, one per ratified corner. Every value is traced to a simulation record. klt and OpenSTA read all 27 beside the LEF |
| Verilog model | `sram_256x32.v` | Ports match the netlist and its self-checking bench passes. It has no timing |
| Trial route | [`route/`](route/README.md) | One macro placed and routed with OpenROAD: every signal pin reached, no routing or curated DRC violation, no setup or hold violation at 20 ns on the `tt_025C_3v30` view |
| Array-core LEF | `sram_256x32_array.lef` | The bare bitcell array, for area and array-level checks. **Do not place it**: it has no periphery |

## Before you use these views

- **The `CLK`-to-`Q` delays may be too short.** They were simulated with 20 fF
  on each bit line in place of 61 missing rows. The layout has
  [up to 51.6 fF of wire](../sim/pex/bitline-load/README.md) there, plus those
  rows' devices. The setup, hold and `Q` transition values come from the same
  setup. #1013 tracks the re-measurement.
- **All timing is from the schematic**, with nominal devices and no wire RC.
  Only the input pin capacitances include extracted wire.
- **Four input edges have no check:** setup of a rising `CEN` or `WEN`, and hold
  of a falling one. A clean timing report says nothing about them (#1015).
- **`A`, `CEN` and `GWEN` need 0.75 ns of hold**, `D` up to 0.80 ns and `WEN`
  up to 0.70 ns. The trial route met this with only 0.17 ns to spare on an
  ideal clock.
- **No minimum clock period is known.** The shortest clock shown at all 27
  corners is 10 ns high and 6 ns low. Wider clocks than those run are not shown
  either, although `min_pulse_width` implies them
  ([clock record](../spec/clock-pulse-bound-decision.md#clock-period)).
- **Run the PDK's antenna deck on the merged GDS.** A clean router result is not
  enough for nets on `CLK`, `Q`, `CEN`, `A[1]`, `A[5]` or `A[7]`. A `Q` pin wired
  to a very small gate without using Metal3 fails however short the wire is
  ([antenna record](../spec/antenna-decision.md#what-integrators-must-check)).
- **The LEF does not show the macro's N-wells.** Its `SIZE` includes a 3.6 um
  margin on the left and right. Some neighbours need an extra gap
  ([lateral keep-away](route/README.md#for-integrators-side-clearance)).
- **Mirrored or rotated placement has not been checked**, so the LEF declares no
  `SYMMETRY`.

The views also state no `max_capacitance`, no power and no dependence on input
slew, because none was measured.

## Scope: the two LEF abstracts

`klt lef-abstract` writes both from the GDS and a pin list (`*.socket.json`)
that `gen_socket.py` generates. `views/antenna.py` then adds the antenna areas to
the macro's signal pins, because the pinned klt cannot (#2430).

**Macro pins.** Signals are on the bottom edge and supplies at the top.
`D[i]`, `WEN[i]` and `Q[i]` sit together in slice `i`, which increases with `x`.

| Pins | Direction | Shape |
|---|---|---|
| `A[7:0]`, `CEN`, `GWEN`, `CLK` | input | Metal2, 0.35 um wide, 16.3 um deep |
| `D[31:0]`, `WEN[31:0]`, `Q[31:0]` | `Q` output, others input | Metal2, 0.35 um wide, 195.025 um deep |
| `VDD` | inout, power | Metal3 strap across the top, touching the left, right and top edges |
| `VSS` | inout, ground | Metal3 strap below it, touching the left and right edges |

**Macro outline.** 676.53 x 611.625 um (0.4138 mm²). The GDS is not drawn at the
origin: LEF `y` is GDS `y` + 252.525, and `FOREIGN sram_256x32 0 -252.525` tells
a tool so. Obstructions are 42,238 exact shapes on Metal1 to Metal3, which makes
the file 7.08 MiB. CI refuses files over 8 MiB.

**Array core.** 322 pins (`WL0..255`, `BL0..31`, `BLB0..31`, `VDD`, `VSS`) on
143.15 x 1382.40 um. It has never been placed or routed.

### Pin geometry: every pin comes back `drawn`

klt reports a `geometry_source` for each pin: `drawn` is real metal at the pin's
position, `synthesized` a placeholder box, and `none` no shape at all. All 109
macro pins and all 322 array pins are `drawn`. `verify.sh` fails on anything else.

## The Liberty timing views

`gen_liberty.py` writes the 27 files from committed simulation records, without
running a simulation. `reports/sram_256x32.liberty-coverage.json` names the record
row behind each value, and each file's header states its conditions.

| Over the 27 corners | Rise (ns) | Fall (ns) |
|---|---|---|
| `CLK`-to-`Q`, 20 fF on `Q` | 2.569 .. 6.039 | 2.546 .. 5.980 |
| `CLK`-to-`Q`, 100 fF | 2.972 .. 6.885 | 2.923 .. 6.729 |
| `Q` transition (10-90 %), 20 fF | 0.272 .. 0.567 | 0.235 .. 0.484 |
| `Q` transition, 100 fF | 1.136 .. 2.366 | 0.947 .. 1.923 |
| `D` setup | -0.60 .. -0.30 | -0.60 .. -0.20 |
| `D` hold | 0.40 .. 0.80 | 0.30 .. 0.70 |
| `WEN` setup | not measured | -0.60 .. -0.20 |
| `WEN` hold | 0.40 .. 0.70 | not measured |
| `CEN` setup / hold | not measured / 0.75 | 0.00 / not measured |
| `A`, `GWEN` setup / hold | 0.00 / 0.75 | 0.00 / 0.75 |

- **Each value is the cautious end of what was measured:** the last crossing of
  the slowest bit and read for delays, the slowest edge for transitions, and the
  tightest time that still passed for setup and hold.
- **A negative setup is real.** The input may arrive after the `CLK` edge at the
  pin, because the flops run on a later, buffered clock.
- **Only one input slew was run**, a 0.1 ns ramp (0.08 ns at 10-90 %), and two
  `Q` loads. Tools interpolate between the loads and extrapolate beyond them.
- **Bits were not all tested alone.** `A` moved as a group, and `A[2]`, `A[5]`
  and `A[6]` never moved.

### The `CLK` widths

`min_pulse_width` holds one high and low pair that passed **together**. The
smallest high and low widths were each found with the other phase at 10 ns, and
they fail together at nine corners. Those nine state a wider pair.

| High / low (ns) | Corners |
|---|---|
| 4 / 4 | 2 |
| 6 / 4 | 14 |
| 8 / 4 | 2 |
| 8 / 6 | 8 |
| 10 / 6 | 1 (`ss_125C_2v97`) |

### Using a view

`CEN` and `GWEN` select the mode, through each arc's `when`:

| Mode | Case analysis | Inputs checked |
|---|---|---|
| Read | `set_case_analysis 0 CEN`, `set_case_analysis 1 GWEN` | `A` |
| Write | `set_case_analysis 0 CEN`, `set_case_analysis 0 GWEN` | `A`, `D`, `WEN` |

- A pin held by `set_case_analysis` is not checked itself. To check `CEN` and
  `GWEN`, leave them free. OpenSTA then reports the checks of every mode.
- `capacitance` on an input includes the macro's wire. Data pins use the larger
  value, measured with `CLK` low, so a min-delay path that switches one while
  `CLK` is high is reported slower than it is
  ([`sim/pin-cap/`](../sim/pin-cap/README.md)).

## The behavioural Verilog model (`sram_256x32.v`, issue #468)

Compile it in place of a `sram_256x32` black box for RTL simulation. It follows
the [interface record](../spec/macro-interface-decision.md):

- **Read** (`CEN` 0, `GWEN` 1): the word at `A` appears on `Q` at the rising
  `CLK` edge. `WEN` is ignored.
- **Write** (`CEN` 0, `GWEN` 0): each bit whose `WEN` is 0 is written.
- **`Q`** is X until the first read, then holds the last word read through writes
  and idle cycles.
- **There is no reset pin.** Hold `CEN` high during reset. The first rising edge
  with `CEN` low is a real access.

The bench replays the ten operations of the SPICE smoke test and compares `Q` with
the simulated words. That shows agreement on those operations only.

## Reproducing and re-checking

```bash
./views/verify.sh        # everything; needs uv, iverilog, openroad and the PDK
./views/check_model.sh   # the Verilog model only; needs iverilog and klt or uv
```

`verify.sh` regenerates each view in a scratch directory, compares it with the
committed file and runs every check in the first table. `SKIP_LIBERTY_STA=1` skips
OpenSTA. It checks the committed route but does not redo it; `route/run.sh` does.
CI runs the checks that need no PDK (`npm run check:ci`). Each script's opening
comment says what it checks.

To write new files after a layout or record change, run from the repository root:

```bash
LEF_KLT="uvx --from klayout-tools==$(cat views/klt-lef-version) klt"
LIB_KLT="uvx --from klayout-tools==$(cat views/klt-liberty-version) klt"
KLT="uvx --from klayout-tools==$(cat signoff/klt-version) klt"

# Pin lists, then both LEFs and their reports
uv run --with klayout python3 views/gen_socket.py
abstract() { # name gds output
  $KLT socket-check "$2" --socket "views/$1.socket.json" --format json \
    > "views/reports/$1.socket-check.json"
  $LEF_KLT lef-abstract "$2" --socket "views/$1.socket.json" --macro-name "$1" \
    --cell-library gf180mcu_fd_sc_mcu9t5v0 --class BLOCK --pdk gf180mcuD \
    --format json -o "$3" > "views/reports/$1.lef-abstract.json"
}
abstract sram_256x32_array layout/sram_256x32/sram_256x32_array.gds views/sram_256x32_array.lef
abstract sram_256x32 layout/macro/sram_256x32.gds sram_256x32.klt.lef
uv run --with klayout python3 views/antenna.py --lef sram_256x32.klt.lef \
  --gds layout/macro/sram_256x32.gds -o views/sram_256x32.lef
rm sram_256x32.klt.lef

# Liberty views, then the klt report on them
python3 views/gen_liberty.py
$LIB_KLT liberty check --lef views/sram_256x32.lef views/liberty/*.lib --format json \
  > views/reports/sram_256x32.liberty-check.json
```

The reports also record tool versions and PDK hashes, which vary by machine.

## Comparison against the foundry's own abstract

The nearest foundry macro is `gf180mcu_fd_ip_sram__sram256x8m8wm1`. It is a
comparison only; nothing was copied from it.

| | Foundry, 256 x 8 | This macro, 256 x 32 |
|---|---|---|
| Pins | 37 | 109: the same interface with 32 data bits |
| Area | 0.1472 mm² | 0.4138 mm² |
| `CLK`-to-`Q`, `tt_025C_3v30` | 6.50 .. 7.71 ns, over seven slews and seven loads | 3.75 ns at 20 fF and 4.31 ns at 100 fF, schematic only |
| `SYMMETRY` | `X Y R90` | none |
| Obstructions | a few large boxes, including `Nwell` | every drawn shape on Metal1 to Metal3. klt leaves out `Nwell` because it is not a routing layer |
