# layout

Layout for this repo is driven by
[klayout-tools](https://github.com/2AMLogic/klayout-tools) (`klt`), per
`CLAUDE.md`. This directory is T1 checklist item 2 ("Layout" —
`klayout-tools/docs/design-evidence-tiers.md`'s *Analog* column: "committed
GDS/OASIS, reproducibly generated or with documented provenance").

## Status

Every block is drawn at transistor level and matches its netlist. T1 grades the
macro. Sizes are the GDS bounding boxes.

| Block | GDS | Size (um) | Devices | DRC, LVS |
|---|---|---|---|---|
| **Macro** | `macro/sram_256x32.gds` | 676.530 x 611.625 | 53,628 | [DRC](reports/drc-macro.json), [LVS](reports/lvs-macro.json) |
| Bitcell | `bitcell/sram_bitcell_6t.gds` | 4.46 x 5.40 | 6 | [DRC](reports/drc-bitcell.json), [LVS](reports/lvs-bitcell.json) |
| 64 x 128 array | `sram_64x128/sram_64x128_array.gds` | 571.31 x 345.60 | 49,152 | [DRC](reports/drc-array-64x128.json), [LVS](reports/lvs-array-64x128.json) |
| 256 x 32 array, not in the macro | `sram_256x32/sram_256x32_array.gds` | 143.15 x 1382.40 | 49,152 | [DRC](reports/drc-array.json), [LVS](reports/lvs-array.json) |
| `precharge_slice` | `periphery/column/precharge_slice.gds` | 17.84 x 7.50 | 12 | [DRC](reports/drc-column-precharge-slice.json), [LVS](reports/lvs-column-precharge-slice.json) |
| `io_slice` | `periphery/column/io_slice.gds` | 17.84 x 58.50 | 99 | [DRC](reports/drc-column-io-slice.json), [LVS](reports/lvs-column-io-slice.json) |
| `row_path` | `periphery/row/row_path.gds` | 53.59 x 397.33 | 528 | [DRC](reports/drc-row-path.json), [LVS](reports/lvs-row-path.json) |
| `sram_ctrl` | `periphery/control/sram_ctrl.gds` | 37.79 x 171.78 | 356 | [DRC](reports/drc-sram-ctrl.json), [LVS](reports/lvs-sram-ctrl.json) |
| `col_decode` | `periphery/control/col_decode.gds` | 22.80 x 50.23 | 40 | [DRC](reports/drc-col-decode.json), [LVS](reports/lvs-col-decode.json) |

- **DRC**: 0 violations in every block on `klt`'s curated deck. The PDK's native
  deck reports 8 on the macro, all die-level density minimums
  ([report](reports/drc-native-macro.json)), and none on the bitcell, the
  256 x 32 array or the column slices.
- **LVS**: `status: match` with 0 errors in every block. The macro compare keeps
  the bitcell as a black box ("The macro").
- **Supply ERC**: clean on the macro ([report](reports/erc-macro-supply.json)).

`./layout/verify.sh` regenerates every GDS and re-runs the curated DRC and the
LVS. It does not run the native deck, the supply ERC, the macro extraction or
the 256 x 32 array LVS. Those are re-minted by `./layout/reports/generate.sh`.
"What this does and does not prove" has the limits.

## What's in this directory

```
layout/
  README.md                             this file
  verify.sh                             regenerate + re-run every check quoted here
  lvs_request.sh                        the shared `klt lvs` request formatters verify.sh and reports/generate.sh
                                        both source: `flat_block_lvs_request` (GDS layout; the five flat blocks
                                        row_path, sram_ctrl, col_decode, precharge_slice, io_slice; issue #569)
                                        and `pre_extracted_lvs_request` (extracted-netlist layout; the bitcell
                                        and the 64x128 / 256x32 arrays; issue #618)
  bitcell/
    generate.py                         draws the 6T bitcell (klayout.db API)
    sram_bitcell_6t.gds                 committed, deterministic GDS
  sram_256x32/
    generate.py                         tiles the bitcell into the 256 x 32 array
    sram_256x32_array.gds               committed, deterministic GDS
  periphery/column/
    generate.py                         draws the column path (netlist-driven, see below)
    precharge_slice.gds                 committed: 12 PMOS, one I/O's four columns
    io_slice.gds                        committed: mux + sense amp + write driver + 3 flops
    column_band.gds                     committed: 32-slice io_band / precharge_band
  periphery/row/
    generate.py                         draws the row decoder + wordline-driver strip (issue #204)
    row_path.gds                        committed: 16 predecoders + 64 rowdrv, one flat cell
  periphery/control/
    generate.py                         draws the control block + column decoder (issue #246)
    sram_ctrl.gds                       committed: 10 dff + 51 inv_dly + gates/drivers, one flat cell
    col_decode.gds                      committed: 4 nand3 + 12 inv_x16, one flat cell
  macro/
    generate.py                         assembles every block below into the macro (issue #326)
    check_pins.py                       macro GDS labels vs the 109-name #198 pin list
    sram_256x32.gds                     committed: top cell sram_256x32, 676.530 x 611.625 um
    lvs.sh                              macro LVS + its negative control: the one pipeline
                                        verify.sh and reports/generate.sh both run (issue #247),
                                        at the released klt in klt-version (issues #665, #835)
    klt-version                         the released klayout-tools that pipeline runs: 0.10.1,
                                        the first release with the native net anchors
    klt-revision                        the development commit it ran before that release,
                                        kept to reproduce the earlier evidence
    lvs_inputs.py                       its inputs: the request over the committed GDS (bitcell
                                        pins declared) and the bitcell-stubbed netlist
    lvs_verdict.py                      what each report must show beyond its status
    erc-supply-spec.json                the macro's `klt erc` supply spec (T1 item 11): VDD/VSS and
                                        the well/substrate ties, every layer and coordinate derived
                                        from the committed GDS; `_comment` says why (issue #946)
    layout.signoff.json                 the T1 item-2 envelope binding this GDS by path and content
                                        hash; its regeneration claim is minted by signoff/regenerate.sh
  reports/                              machine-readable DRC/LVS/extract/ERC evidence (README inside)
  sram_64x128/
    sram_64x128_array.gds               64 x 128 array (4:1 organization), emitted by
                                        sram_256x32/generate.py --rows 64 --cols 128
                                        --top-name sram_64x128_array (issue #204)
```

### The bitcell

Six devices, sized from `design/netlist/bitcell_6t.spice` (not invented in
the layout): pull-ups `W=0.22`/`L=0.28`, pull-downs `W=0.36`/`L=0.28`, access
devices `W=0.24`/`L=0.28` (um). Each `W` is drawn as the poly/COMP overlap of
that device's channel, so `klt extract` reads back exactly those numbers.

* One NMOS COMP strip carries all four NMOS devices with shared source/drain
  diffusions in schematic order (`BL | MAL | Q | MNL | VSS | MNR | QB | MAR |
  BLB`); a second strip inside `Nwell` carries the two pull-ups sharing the
  middle `VDD` diffusion. Because the three device widths differ, the strips
  are stepped (contact-bearing pads wider than the channel necks) rather than
  plain rectangles.
* Each inverter's n- and p-gate is a **single** vertical `Poly2` stripe.
* Cross-coupling is two horizontal `Poly2` jogs at different heights in the
  band between the rows, each ending in a contacted landing pad, tied to the
  opposite storage node by one L-shaped `Metal1` strap. The two straps
  occupy disjoint x/y bands, which is what makes a single-`Metal1`
  cross-couple work here.
* Well and substrate ties are drawn **inside** the cell (`Nplus`-in-`Nwell`
  for `VDD`, `Pplus`-on-substrate for `VSS`), not deferred to periphery tap
  rows.

Full geometric plan, with every rule constant cited to its DRM rule id, is in
`bitcell/generate.py`'s module docstring and constants block.

### The array, and why it needs almost no array-level routing

The bitcell tiles by **abutment**: the wires that must run through it span its
full pitch — `Poly2` wordline across the full width, `Metal1` bitlines and
`Metal2` supply rails across the full height, `Nwell` across the full width —
so a plain 256 x 32 instance array wires itself. Each row's 32 cells share one
continuous wordline (`WL<row>`); each column's 256 cells share one continuous
bitline pair (`BL<col>`/`BLB<col>`). Supplies run **vertically** in `Metal2`
precisely so they never cross the horizontal wordline.

The placements are a single `kdb.CellInstArray` (one hierarchical instance
covering all 8,192 sites), so the committed array GDS is 20 KB, not 8,192
copies of the cell.

There are two pieces of array-level geometry. The first is two `Metal3`
straps (one `VDD`, one `VSS`) that drop a `Via2` onto each column's
corresponding `Metal2` stripe — that is what makes `VDD`/`VSS` *single* nets
across the array instead of 32 isolated column rails. Extraction confirms it:
the full array extracts to 16,706 nets = 256 wordlines + 64 bitlines + 2
supplies + 16,384 storage nodes (every cell's well/substrate tie is folded
directly into those 2 supply nets — see "Known tool gaps" #1).

The second is the **wordline landing-pad strip** (issue #121). Abutment
leaves each `WL<row>` as bare `Poly2`, which is not a `TYPE ROUTING` layer in
gf180mcu's tech LEF — so a wordline carrying nothing but `Poly2` has no pin
geometry a router, an abstract, or a physical row decoder could land on (all
256 `WL<row>` pins came back `geometry_source: "none"` in the array's first
LEF abstract, issue #120). The array therefore reserves a 0.43 um strip of
periphery to the *left* of the tiled cells — where a row decoder would sit —
and draws, per row, a `Poly2` landing pad abutting that row's wordline
stripe, one `Poly2`-to-`Metal1` contact on it, and a `Metal1` pad flush with
the macro's left boundary. `WL<row>` is labelled on that `Metal1` pad rather
than on the `Poly2` stripe. Every dimension is derived from
`layout/bitcell/generate.py`'s own DRM-cited contact/enclosure constants
(`CO_SIZE`, `CO_ENC_POLY`, `CO_ENC_M1`, `M1_SPACE`), the same ones the
bitcell's own `Poly2` cross-couple landing pads use, so the strip is drawn to
the identical rule margins as the cell it abuts. It adds no devices and no
nets — LVS still matches the unchanged
`design/netlist/sram_256x32_array.spice` port-for-port.

### The column path (issue #205)

`periphery/column/generate.py` draws the two per-I/O cells
`spec/periphery-architecture.md` (#202) fixed and `design/netlist/` (#203)
captured, each exactly **4 x `W_CELL` = 17.84 um** wide (one I/O = four
bitcell columns, #202 row 3) so 32 of them tile into a band:

| Cell | Netlist | Devices | Size | Sits |
|---|---|---|---|---|
| `precharge_slice` | `precharge_slice.spice` | 12 PMOS (precharge + equalize, 4 columns) | 17.84 x 7.50 um | above the array |
| `io_slice` | `io_slice.spice` | 99: 8 `tg_mux`, `sa_latch`, `wdrv`, 3 `dff` (`D` and `WEN` capture, `Q` register) | 17.84 x 58.50 um | below the array |

A 32-slice band is 570.88 um wide (`column_band.gds`: `io_band`,
`precharge_band`), 33,396 um² and 4,282 um² respectively — about 19% on top of
the 64 x 128 array's 197,445 um². **That is not an optimised number**: devices
are single-finger and diffusion sits on a 0.65 um grid (below), and the flops
alone are four times the height they would be in a hand-packed standard cell.

**How it is drawn.** No polygon is hand-placed. `generate.py` parses and
flattens the netlist (device `W`/`L` come from the file; the layout must
extract back to them, and `klt lvs` compares them), places devices in
shared-diffusion *chains* whose order is the only hand-made input, builds
N-row/P-row strips between `Metal1` supply rails (mirrored so strips share a
rail and its tie strip), and routes every signal net with a small
deterministic maze router on a 0.65 um grid over `Metal1`/`2`/`3`. The grid
pitch is chosen so any two different-net shapes on different nodes already
meet the width/space/narrow-line/wide-metal rules, so the router only keeps
nets on distinct nodes; static geometry (contact bars, rails, bit-line stubs,
bus tracks) is entered as obstacles with computed clearance. The module
docstring has the full reasoning, including why `Metal1`/`2`/`3` wires are
0.35 um (just clear of the DRM's < 0.34 um narrow-line end-of-line rules) and
why the pitch is not 0.62 or 0.60.

**Interface** (checked by the seam DRC, below):

* `BL`/`BLB`: 0.30 um `Metal1` stubs at the array's own bit-line x
  (`bitcell.X_BL_C`/`X_BLB_C` + k * `W_CELL`), flush with the slice's
  array-facing edge, so the seam adds no new bit-line geometry. 512 bit-line
  crossings (2 seams x 32 slices x 8) are asserted to be one `Metal1` polygon
  across the array/band seam by `generate.py --abut` itself, which has a
  negative control (shifting the band by 1 um fails the check).
* `VDD`/`VSS`: full-width `Metal1` rails at the same y in every slice, with
  continuous tie strips (substrate and n-well). A slice's several rails of one
  supply are joined by one vertical `Metal2` strap per supply — without it each
  `VDD` rail is its own well and the slice does not compare (see "Known tool
  gaps" #5).
* Shared control inputs (`csel*`, `cseln*`, `clk`, `q_clk`, `s_en`,
  `wl_en`, `wpn`): full-width `Metal3` bus tracks at the same y in every
  slice, so a band forms one net per control line. `wl_en` gates the
  `sa_latch` pull-ups (`eqn`): off during an access, on in idle (#869).
* `d_in`, `wen_in`, `q_out` (#202 "Pin placement"): `Metal2` stubs at the
  bottom edge, at x = 2.745, 6.645 and 14.445 um within the slice (0.35 um
  wide, 1.475 um deep; #202's ~1.12 x 5 um foundry-style macro pins were not
  adopted, the macro prolongs these stubs ("The macro")).
* Everything lies inside `0 <= x <= 17.84`, and diffusion stays >= 0.6 um from
  the slice's left/right edge, so a slice keeps the Nwell overlap of PCOMP on
  its own and the first and last slice of a band need no end cap.

**Findings.**

* The three flops of `io_slice.spice` *do* fit in the 17.84 um width (each is
  one strip of 25 of the 26 grid columns); the netlist and #202 are unchanged.
* The curated deck models none of the implant rules, and this cell is mostly
  implant bands, tie strips and wells — so the same geometry is also checked
  against the **PDK's native deck** (640 rule categories, `klt drc --engine
  klayout`): **0 violations** on both slices and on the abutted composite,
  committed as `reports/drc-native-column-*.json` (each carries
  `coverage_assertion` with 640 expected = 640 observed categories, so a deck
  that silently ran fewer rules would have failed) and regenerated with
  `./layout/reports/generate.sh --column-path --native`.
* The 64 x 128 array this seam is checked against is the committed
  `sram_64x128/sram_64x128_array.gds` (issue #204); its own DRC and LVS are
  `verify.sh` steps 8 and 9, with the committed reports
  `reports/drc-array-64x128.json`, `reports/extract-array-64x128.json` and
  `reports/lvs-array-64x128.json` (issue #327) behind them. `verify.sh`
  step 10 and `reports/drc-column-abut.json` check the bands abutted to it
  (the composite itself is a scratch file built by
  `periphery/column/generate.py --abut`).
* Rails: strap columns 1 and 24 of the 26 are reserved for `Metal2`. Other
  columns are free.

### The row path (issue #204)

`periphery/row/generate.py` draws `design/netlist/row_path.spice` as one flat
cell `row_path`: two 3->8 predecoders (8 x `and4` for `wl_en` and the high
address bits, 8 x `and3` for the low bits) and 64 `rowdrv` wordline drivers --
528 devices (264 nfet + 264 pfet), 53.59 x 397.33 um. It draws with the same
engine as the column path -- netlist reader, strip placer and maze router (both
import the shared `periphery/engine.py`, #505, passing their own grid width as
the engine's `ncols` argument) -- so the 0.65 um grid argument above applies
here too.

**Scope.** The decoder strip only, for the center-fed 4:1 organization
(`spec/wordline-rc-decision.md`, ratified by the operator's ruling on #228).
Placing the 16 + 16 column slices, the second landing-pad strip and re-tiling
the array were #206, closed 2026-12-06: the macro ("The macro") does all
three, with clean DRC and a matching LVS. The existing
`sram_64x128/sram_64x128_array.gds` is **left-fed and unchanged**.

**Does `rowdrv` fit the 5.40 um row pitch? No.** Its 6 um PMOS / 3 um NMOS output
stage plus the 2 um NAND2 make it **13.65 um rail to rail** (smallest channel
that routes, `chan = 1`), 2.5 row pitches. The drivers are interleaved in 3
columns: driver `k` sits in column `k % 3`, so consecutive drivers of a column
are 16.2 um apart, and each `WL<k>` leaves on a `Metal3` track at row `k`'s
height. A predecoder/driver split into one 5.40 um column would need a smaller
output stage or a different cell topology, which is a design change, not
placement.

**Interface.**

* `WL<k>`: a `Metal3` track at `y = 48.750 + k * 5.40 + wl_y` (strip frame; the
  array's row 0 goes at strip y = 48.750 so each track is at its row's landing-pad
  height), spanning the strip's full width and ending in a labelled
  0.70 um-wide `Metal3` pin stub (`max(WL_PAD_BAND, ...)`) at **both** edges (the strip sits between the two
  halves). The array's landing pads are `Metal1`; the macro joins them and
  mirrors the left half ("The macro").
* `aq2..aq7`, `aqb2..aqb7`, `wl_en`: `Metal2` stubs on the bottom edge.
* `VDD`/`VSS`: `Metal2` straps (labelled) joined by two `Metal3` jumpers.

**Findings.**

* `klt drc --deck gf180mcu`: 0 violations. `klt lvs` against `row_path.spice`
  (inline extraction, `flatten_reference`): `status: match`, 528/528 devices,
  279/279 nets, 79/79 pins; the only `mismatches[]` entries are the
  `topology.flattened` disclosure and the "no bjt on either side" note. Reports:
  `reports/{drc,extract,lvs}-row-path.json`.
* The PDK-native DRC deck has not been run on the strip alone, but it has been
  run on the macro that contains it, with no geometry violation
  (`reports/drc-native-macro.json`; see "The macro").
* Not claimed: physical fit with the array or the column bands, abutment or
  connectivity of the assembled floorplan, parasitics, timing, or any validation
  result. **The far-cell write-margin collection of `spec/wordline-rc-decision.md`
  (27 corners, 15 ohm/sq) ran on 2026-12-22 under the operator's grant on #848
  and passes its criterion** (`sim/wordline-rc/records/20261222-102543-e0cb0aa8.md`:
  write trip voltage at the far cell of the centre-fed row strictly positive at
  every corner on the 2 ns floor pulse, minimum 1.530 V at `ss_125c_2.97v`). That
  is a schematic-level search on the extracted one-row ladder with an ideal
  driver input, not a timing claim for this strip; the rest of the decision
  record's validation matrix (predecoder slew and loading, integrated
  read/control timing) is still not run. Its DRC/LVS/abutment item is met by
  the assembled macro: DRC clean, LVS `match` ("The macro").
* The strip is area-naive (single-finger devices, 0.65 um grid, three driver
  columns with the gaps between them): it is a correct drawing, not an
  optimized one.

### Control block and column decoder (issue #246)

`periphery/control/generate.py` draws `design/netlist/sram_ctrl.spice` and
`design/netlist/col_decode.spice` as two separate flat cells (the macro top
instantiates them as `XXctrl` / `XXcol`; assembly, #247, places them separately).
Same flow as the row path -- the shared engine's (`periphery/engine.py`,
#505) netlist reader, strip placer and maze router, plus its per-strip rail /
implant / strap helpers, each block passing its own grid width. Poly width
follows each device's own `L`, so the `L = 0.6 um` delay inverter can be
drawn (the existing GDS are byte-for-byte unchanged).

| cell | devices | nets | pins | size (um) |
| --- | --- | --- | --- | --- |
| `sram_ctrl` | 356 (178 n + 178 p): 10 `dff`, 51 `inv_dly`, 8 `inv`, 4 `inv_x8`, 2 `inv_x16`, 1 `inv_x4`, 3 `nand2`, 2 `nand3`, 2 `and2` | 171 | 34 | 37.79 x 171.78 |
| `col_decode` | 40: 4 `nand3`, 12 `inv_x16` | 27 | 15 | 22.80 x 50.23 |

New cell kinds for the placer: `dff` (the column path's `dff_chains` table
shifted to the cell's first column), `inv_dly` (two consecutive stages share
supply diffusion, five columns per pair) and the tall single-finger
`inv_x4/x8/x16` (`W` up to 16 um drawn as one transistor, as in the netlist).

**Pin edges.** Pins are `Metal2` stubs to the cell edge, labelled on `Metal2`;
`VDD` / `VSS` are labelled `Metal2` straps at the left of the cell.

| cell | bottom edge | top edge |
| --- | --- | --- |
| `sram_ctrl` | `A0..A7`, `CEN`, `GWEN`, `CLK` (macro inputs); `clk_buf`, `wl_en`, `s_en`, `q_clk`, `wpn` (io-band buses sit below the array) | `aq0..aq7`, `aqb0..aqb7`, `wl_en` (row path, `col_decode`) |
| `col_decode` | `aq0`, `aqb0`, `aq1`, `aqb1`, `wl_en` | `csel0..3`, `cseln0..3` |

The macro assembles to these edges ("The macro"). Moving a pin is a one-line
change in `SRAM_CTRL_PINS` / `COL_DECODE_PINS` in the generator.

**Findings.**

* `klt drc --deck gf180mcu`: 0 violations on both. `klt lvs` (inline extraction,
  `flatten_reference`, as for `row_path`): `status: match` on both -- `sram_ctrl`
  356/356 devices, 171/171 nets, 34/34 pins; `col_decode` 40/40, 27/27, 15/15;
  the only `mismatches[]` entries are the `topology.flattened` disclosure and the
  "no bjt on either side" note. The extracted netlist carries 102 devices at
  `L = 0.6 um` (51 stages x 2). Reports: `reports/{drc,extract,lvs}-sram-ctrl.json`
  and `...-col-decode.json` (`reports/generate.sh --control`).
* The PDK-native DRC deck has not been run on either block alone, but it has
  been run on the macro that contains both, with no geometry violation
  (`reports/drc-native-macro.json`; see "The macro").
* **Not claimed:** timing, delay-chain calibration (the 35 / 6 / 6 / 4-stage
  chains are drawn to the netlist's device sizes only), wire RC, parasitics, or
  physical fit with the array, the bands or the row path. The blocks are
  area-naive (single-finger devices, 0.65 um grid, one rail pair per strip).

### The macro (issues #326, #247)

`macro/generate.py` places every committed block above into one hierarchical top
cell, `sram_256x32` (`macro/sram_256x32.gds`): two `sram_64x64_half` array halves,
the `row_path` strip, `sram_ctrl`, `col_decode`, and the `precharge_slice` /
`io_slice` column bands. Regeneration is byte-for-byte deterministic
(`verify.sh` step 1).

**Measured from the committed GDS** (top cell `sram_256x32`, 7 child cells):

| | |
| --- | --- |
| bounding box | `(0.000, -252.525)` to `(676.530, 359.100)` um |
| width x height | **676.530 x 611.625 um** |
| area | **0.413783 mm^2** |

This is the drawn bounding box of the assembled macro, nothing more: it is not a
sign-off area number, and no floorplan, utilisation or routability claim follows
from it. (`spec/area-clock-pulse-power-decision.md`'s "Macro area" row is left at
`not yet measured` — that row needs a decision record, which this does not touch.)

**Side margins (issue #867).** Everything drawn sits `SIDE_MARGIN` = 3.6 um
inside the left and right edges of that box; only the `VDD` / `VSS` straps
cross the margin, along the top edge. Measured on the committed GDS, the
nearest `Nwell` (21/0), `Poly2` (30/0) and `Metal1` (34/0) are 3.600 um from
each side edge, the nearest `COMP` (22/0) 3.760 um; the top and bottom edges
keep their 7.26 um and 23.84 um of well margin. Before the margin the two
array halves' N-well reached the side edges and their diffusion came within
0.16 um of them, and a stock place-and-route flow's row end caps — whose own
N-well is drawn 2.93 um past the end cap's boundary — landed on them: 112
N-well violations in the routed wrapper (`views/route/README.md`, "DRC of
the merged GDS"). Under the GF180 low-voltage rules, direct abutment of the
stock end cap leaves 0.67 um between the wells and meets NW.2a's 0.6 um at
the same potential. At different potentials NW.2b requires 1.4 um, so the end
cap must stand at least 0.73 um from the outline. The GDS grew 7.2 um wide,
every pin moved 3.6 um in the macro's frame, and the socket, LEF and layout
reports were regenerated with it. The design preserves the devices, nets
and pins.

**Pins.** `macro/check_pins.py` checks the GDS labels against the 109-name list
`design/check_macro_pins.py` derives from
[`spec/macro-interface-decision.md`](../spec/macro-interface-decision.md): 107
signals (`A[7:0]`, `D[31:0]`, `Q[31:0]`, `WEN[31:0]`, `CEN`, `GWEN`, `CLK`) on the
`Metal2` label layer along the bottom edge, plus `VDD` / `VSS` `Metal3` straps on
the top edge. It fails on any missing, extra or duplicated label, on a label that
is not over drawn metal of the right layer, on a label off its expected edge, and
on `D[i]`/`WEN[i]`/`Q[i]` not increasing along x with `i`. `verify.sh` step 5f
runs it.

**Findings.**

* `klt drc --deck gf180mcu` on the hierarchical top cell: **`status: clean`, 0
  violations** -- read from the committed report, 51 rules checked on 11
  layers, 77 inapplicable, 744 unmodeled and 4 approximated. Report:
  `reports/drc-macro.json`, last minted 2026-12-22 by the development build
  `klayout-tools 0.10.11.dev116` with `klayout 0.30.14`
  (`reports/generate.sh --macro`), which enumerates the unmodeled rules at
  native-deck rule granularity; the 2026-11-14 mint under the pinned 0.8.0
  read 63 inapplicable and 97 unmodeled. `verify.sh` step 11 re-runs the
  same check. A curated-deck `clean` is a clean against a deck with
  disclosed holes; the T1 item-3 row in `signoff/README.md` says so where
  the tier is claimed.
* **The PDK's own native deck** (issue #849): `klt drc --engine klayout` on
  the pinned gf180mcuD tree's `gf180mcu.drc`, every rule group, 771 rule
  categories declared and checked (`coverage_assertion` 771 = 771):
  **`status: violations`, 8 violations -- all of them the deck's die-level
  density minimums** (`DCF.1b`, `PL.8`, `M1.4` to `M5.4`, `MT.3`; the macro
  carries no fill, and their disposition is #861). No geometry rule reports
  anything on the assembled layout, block-to-block boundaries included. The
  macro draws no `SramCore` marker, so the 14 `S.*` SRAM variants run on
  empty scope and every rule applies at its generic threshold. Report:
  `reports/drc-native-macro.json` (`reports/generate.sh --macro --native`,
  minted at the pinned `klayout-tools==0.8.0` with `klayout==0.30.12`);
  `reports/README.md` "The macro against the PDK's native DRC deck" has the
  deck configuration and what the report does not claim.
* **The macro is its netlist: `klt lvs` vs. `design/netlist/sram_256x32.spice`
  reports `status: match`, 0 errors.** Every one of the 4,476 peripheral
  devices (2,062 nfet + 2,414 pfet, `W` and `L` compared), all 1,863 top-level
  nets, the 109 pins and the five connections of each of the 8,192 bitcell
  instances are matched; the only `mismatches[]` entries are the "no bjt on
  either side" note and three `severity: warning` disclosures --
  `topology.flattened`, `topology.top_level_pins_anchored` and
  `topology.net_anchors_derived`. With the leaf's own 6/6
  (`reports/lvs-bitcell.json`) that
  accounts for all 53,628 transistors `klt extract` finds in the committed
  GDS (34,830 nfet + 18,798 pfet; `reports/extract-macro.json`, no dead
  metal). Reports: `reports/lvs-macro.json` and `reports/extract-macro.json`
  (`reports/generate.sh --macro`, ~5 min); `verify.sh` step 12 re-runs the
  compare in ~1 min.
* **How the compare is made to finish.** A flat compare of this macro never
  did: its 8,192 identical bitcells cannot be told apart by their
  neighbourhood, and KLayout's comparer was still backtracking after about
  100 minutes of CPU (klayout-tools#5310, #5322). `macro/lvs.sh` therefore
  keeps the bitcell hierarchical on both sides and compares the macro around
  it, over the committed GDS as it is and in one `klt lvs` request a verdict
  -- the layout extracted once (issue #665):
  - `macro/lvs_inputs.py` builds the request and one scratch file: the
    netlist with `.subckt bitcell_6t` replaced by a pin-only stub named after
    the GDS cell. The layout side is `macro/sram_256x32.gds` itself; the
    array generator suppresses the bitcell's pin texts, so the request
    declares the five (`BL`, `BLB`, `WL`, `VDD`, `VSS`) to klt
    (`layout.abstract_cell_pins`) at the cell-local positions read from the
    standalone bitcell, whose drawing is asserted identical, layer for layer,
    to the leaf inside the macro. klt draws them in memory, so the report's
    layout hash is the committed file's.
  - `options.anchor_top_level_pins` asserts each of the 109 pins is the same
    net on both sides, and `options.derive_net_anchors` pairs the rest of
    the schematic's top subcircuit -- the wordlines, the bit-lines, the
    control nets -- inside the compare, from a joint connectivity refinement
    of the two circuits: 1,754 pairs, 37 rounds, nothing left ambiguous. klt
    takes every pair as a hard assertion: one the two nets contradict is
    refused and reported, so the anchors cannot turn a broken layout into a
    match, and a reversed bus cannot compare clean because every pin is
    anchored to its own name.
  - `macro/lvs_verdict.py` reads each report for what it rests on, not just
    its status: 4,476 peripheral devices and 109 pins a side, the committed
    GDS's sha256 as the layout hash, pairs actually derived, and exactly one
    extraction, counted in the compare's `--progress` log.
* **Negative control.** `verify.sh` step 12 also cuts a 100 nm gap across the
  top-level `Metal2` stub that carries `CLK` to the bottom edge, on a fresh
  copy of the committed GDS, and runs the same request on that copy: `status:
  mismatch`, exit 3, four errors -- the `CLK` pin anchor refused, the
  fragment behind the cut, and the two transistors of the first clock-buffer
  inverter. So the macro LVS fails on a broken wire.
* **What binds weakly.** `lvs-macro.json`'s reference hash is its scratch
  stub's, not the committed netlist's (its `_note` says so and names the
  committed netlist's sha256); the layout hash is the committed GDS's own.
  And the compare runs at its own released klt, `macro/klt-version` (`0.10.1`),
  not at the T1 pin `signoff/klt-version` names -- the native anchors and pin
  declarations it needs are klayout-tools#9145, #9146, #9179 and #9194, which
  0.10.1 is the first release to carry (issue #835; before that release it
  ran on the development commit `macro/klt-revision` still names). Both points
  are spelled out in `reports/README.md` "The macro LVS pair", with the
  recipes for the pre-#665 and pre-#835 reports.
* **Power delivery (T1 item 11, issue #946): the macro's supply ERC is
  clean.** `klt erc` over the committed GDS against `macro/erc-supply-spec.json`
  (pinned released klt 0.8.0, `--findings-only --omit-antenna-tables`;
  `./layout/reports/generate.sh --macro-erc`, ~15 s) reports `erc_status:
  clean`, `erc_finding_count: 0`. `VDD` and `VSS` each resolve to exactly
  **one** labelled island (`nets[].matched_islands: 1`; zero
  `erc.unconnected_net`, zero `erc.supply_short`), and `erc.missing_tie` is
  computed for all four declared ties with zero findings
  (`erc_coverage.skipped: []`). The spec's `_comment` derives every layer,
  label and coordinate from this GDS:
  - `nwell_tie` (drawn Nwell 21/0, tap = Comp AND Nplus AND Contact 33/0,
    net `VDD`): each of the 217 merged N-well shapes -- 64 per array half, 89 in the periphery
    -- is checked on its own and holds a tap wired to `VDD`.
  - `substrate_tie`, `substrate_rows`, `substrate_periphery` (three entries
    of the VSS class over a p+ tap, Comp AND Pplus AND Contact -- every tap
    needs the cut, because klt joins a tap region straight to overlapping
    Metal1; gf180mcu draws no
    p-well): `substrate_tie` is everything outside the N-wells
    (`well_complement_of`, the periphery included) -- one continuous polygon
    in this layout, so on its own it proves only that a tap reaches `VSS`
    somewhere. `substrate_rows` partitions the array part: 128 boxes, one per
    row gap of each half. Before minting, the generator rejects any row box
    that overlaps drawn N-well. ERC then checks each row for its own VSS tap.
    `substrate_periphery` takes one region per substrate pocket of the
    periphery blocks (14: four per `io_slice` band, the upper strip of each
    `precharge_slice` band, the row strip, `sram_ctrl`, two in
    `col_decode`), with the drawn N-wells cut out, so each pocket must hold
    contacted p+ outside every well. klt 0.8.0 cannot subtract a layer from
    asserted boxes, so these rectangles hold only for the GDS they were
    derived from: `macro/erc_periphery_boxes.py` derives them, and
    `generate.sh --macro-erc` fails before minting if the spec does not
    match the GDS. All three are graded `checked_by_well_assertion`: their
    regions are the spec's assertion, non-degenerate and falsifiable, but
    asserted, not drawn.
  - Disclosed: the substrate outside the asserted boxes -- 46.9% of its
    area: the side margins, the strap area above the bands, the lower strip
    of each precharge band, the channels around and below the control
    block -- is covered by `substrate_tie` only. Measured on the committed
    GDS, every diffusion and every p+ tap outside the N-wells lies inside
    an asserted box, so that remainder is field. And no metal in this macro
    belongs to one supply outright, so `nets[].roles` is not declared
    (`supply_unlabelled_islands: {}`, not measured): the island count
    counts *labelled* islands and the macro labels each supply once, so a
    severed supply fragment carrying no label is not seen by it. The macro
    LVS this item cites beside the ERC is the complementary evidence.
  - **Negative controls** (2026-12-22, scratch copies of the committed GDS,
    same spec and pin; the straps run along the top edge at y 357.6..359.1
    (`VDD`) and 355.1..356.6 (`VSS`), each carries one label at x = 338.265,
    and the left trunk joins them at x = 300.47 (`VDD`) and 301.67 (`VSS`),
    the right trunk at 381.66 and 380.46): a 0.1 um cut across the `VDD`
    strap at x = 320 reports **147 `erc.missing_tie` on `nwell_tie`** --
    every well fed through the left trunk -- while `matched_islands` still
    reads 1, the labelled piece being intact. The same cut on the `VSS`
    strap reports **64 on `substrate_rows` and 7 on `substrate_periphery`**
    and none on `substrate_tie`, which is why the substrate is partitioned.
    A Metal3 bar between the two straps reports **one `erc.supply_short`**.
  - **Body-tie controls** (2026-12-22, same scratch-copy method, both in
    `sram_ctrl`). Removing only the Contact cuts on its taps (252 on N-well
    taps, 264 on substrate taps; 955 other cuts and all metal kept) reports
    **12 `erc.missing_tie` on `nwell_tie` and one on
    `substrate_periphery`**. Removing Pplus from every substrate tap but one
    contacted strip (x 304.735..336.945, y -232.815..-232.435) and extending
    the adjacent N-well over that strip leaves no p+ tap outside a well:
    `erc_periphery_boxes.py` **rejects the committed spec** for that copy,
    and with the boxes re-derived from it (`--write` on a copy of the spec)
    klt reports **one `erc.missing_tie` on `substrate_periphery`**. Run
    against the committed boxes alone, klt reports that copy `clean`: the
    well exclusion is only as current as the derivation.
  - Extending the N-well over all 64 substrate taps in row 0 of the right
    array half leaves zero P+ diffusion outside the well in that row. The
    generator rejects the overlapping row box before writing a report.

  The pinned `klt erc --check <report>` verifies the recorded hashes. Add
  `--rerun` after the report path to repeat the ERC and compare the results.
* Not claimed: timing, parasitics, wordline RC, power, routability, or
  anything physical about the block-to-block wiring beyond its connectivity.
  The per-block LVS results above (`sram_ctrl`, `col_decode`, `row_path`, the
  column cells, the arrays) each prove their own cell against its own
  netlist; this compare adds the macro's wiring between and around them, with
  those blocks flattened and the bitcell a black box.

### Scope: the storage-array core, matching `design/`

The two standalone arrays are bitcells only. Their ports are the raw rows and
columns (`WL`, `BL`, `BLB`, `VDD`, `VSS`), as in `design/README.md`.

* `sram_64x128_array.gds` is the 4:1 organization
  [`spec/periphery-architecture.md`](../spec/periphery-architecture.md) fixes.
  The macro generator checks its two 64 x 64 halves against this file.
* `sram_256x32_array.gds` is the earlier 1:1 tiling. Nothing in the macro
  instantiates it. It is kept (#247) as one more output of the same generator,
  and `views/` builds the array-core LEF from it.

T1 items 2, 3, 4 and 11 grade the macro
([ruling](../spec/t1-verdict-scope-decision.md)). The array reports they cited
before 2026-12-22 stay committed as dated evidence.

## What this does and does not prove

**Proves** (`./layout/verify.sh` reproduces each bullet unless it says otherwise):

* The layout is DRC-clean **against the deck `klt` implements** — a curated
  subset of the gf180mcu DRM (width/space/enclosure across
  Poly2/COMP/Contact/Metal1-5/Via1-4, plus Nwell) — at the bitcell, at a 3x3
  abutment tile (so tiling itself introduces no violation), and across the
  full 8,192-cell array.
* The layout **is** the committed schematic: `klt lvs` reports
  `status: match`, 6/6 devices and 7/7 nets, against
  `design/netlist/bitcell_6t.spice`, with device `W`/`L` read back from the
  drawn geometry.
* The array tiles into the ratified organization with the right connectivity:
  49,152 devices, wordlines shared per row, bitline pairs shared per column,
  single `VDD`/`VSS` nets. Read from `reports/extract-array.json` and
  `reports/lvs-array.json`, which `./layout/reports/generate.sh` mints;
  `verify.sh` does not extract or compare the 256 x 32 array, only the
  64 x 128 one (step 9).
* Geometry is on a 5 nm grid and passes `klt precheck`'s hygiene battery.
* The assembled macro (`macro/sram_256x32.gds`, top cell `sram_256x32`) is
  DRC-clean against the same curated deck -- `reports/drc-macro.json`,
  `status: clean`, 0 violations -- and carries exactly the 109 pins
  `spec/macro-interface-decision.md` ratifies, on the right layers and edges
  (`macro/check_pins.py`). Its drawn bounding box is 676.530 x 611.625 um
  (0.413783 mm^2). It is also its netlist: `klt lvs` vs.
  `design/netlist/sram_256x32.spice`, with the bitcell kept hierarchical on
  both sides, reports `status: match`, 0 errors (`reports/lvs-macro.json`),
  and the same compare answers `mismatch` on a cut `CLK` wire (`verify.sh`
  step 12) -- see "The macro" for what it rests on. Its supply ERC
  (`./layout/reports/generate.sh --macro-erc`; `reports/erc-macro-supply.json`,
  `erc_status: clean`) proves each of `VDD`/`VSS` is one labelled island on
  the metal graph and that every N-well and every asserted substrate region
  holds a tap wired to its supply, and fails on a cut strap or a supply short
  -- see "The macro".

**Does not prove**:

* **Sign-off DRC.** `klt`'s gf180mcu deck is a curated subset:
  `reports/drc-macro.json` checked 51 rules and lists 744 it does not model,
  among them 38 of the PDK deck's 50 implant (`NP.*` / `PP.*`) categories and
  its density, antenna and `SramCore` (108/5) marker rules. The PDK's own deck
  has been run on the assembled macro (`reports/drc-native-macro.json`,
  `reports/generate.sh --macro --native`): no geometry rule fires, and the 8
  violations are die-level density minimums that the integrator closes
  ([`spec/density-fill-decision.md`](../spec/density-fill-decision.md)).
  Neither `verify.sh` nor CI re-runs the native deck, so re-mint that report
  after a geometry change.
* **Post-layout timing of the periphery or the whole macro.** Parasitic
  extraction covers the bitcell (access time and write margin), the macro's
  bit lines ([`sim/pex/README.md`](../sim/pex/README.md)) and one wordline row
  ([`sim/wordline-rc/README.md`](../sim/wordline-rc/README.md)). The macro
  simulations use the schematic netlist with a reduced array. With the
  bit-line load taken from this layout, that netlist returns the expected
  words at all 27 corners
  ([record](../sim/macro-smoke/records/20261222-033529-7051582.md)). Read and
  hold SNM have no post-layout path.
* **Per-subcircuit hierarchy.** The periphery cells are drawn flat, so their
  references are flattened before LVS.
* **A routed macro in a chip, beyond one placement.** The macro has a LEF
  abstract and 27 Liberty views ([`views/README.md`](../views/README.md)). One
  instance has been placed and routed with no routing violations
  ([`views/route/README.md`](../views/route/README.md)), which is one
  placement at one corner.

## Area: measured against the foundry's own bitcell

`spec/bitcell-decision.md` cites gf180mcu's hardened `gf180mcu_fd_ip_sram` as
the topology reference. Its **layout** ships in the PDK, so its bitcell is
directly measurable — done here with `klt cells` on
`libs.ref/gf180mcu_fd_ip_sram/gds/gf180mcu_fd_ip_sram__sram64x8m8wm1.gds`:

| | Column pitch | Row pitch | Area/bit |
|---|---|---|---|
| Foundry `018SRAM_cell1` | <= 3.68 um | 4.84 um | <= 17.8 um² |
| This repo's `sram_bitcell_6t` | 4.46 um | 5.40 um | 24.1 um² |

(The foundry cell's own drawn extent is 3.68 x 5.18 um; its mirrored-pair
container `018SRAM_cell1_2x` is 3.68 x 9.68 um for two cells, i.e. a 4.84 um
row pitch. 3.68 um is an *upper bound* on its column pitch — mirroring may
let adjacent columns share more than the bbox suggests — so 17.8 um²/bit is
an upper bound too.)

So this cell is roughly **1.35x** the foundry cell's area, from a first-cut
full-custom draw. The gap is understood, not mysterious:

1. **No mirroring.** Cells are tiled by plain translation, so nothing is
   shared between neighbours. Mirroring alternate rows/columns (what the
   foundry cell does — hence its `_2x` container) lets adjacent cells share
   bitline contacts, supply contacts and tie strips.
2. **Generic rules, not SRAM rules.** The DRM's `SramCore`-marker rules exist
   precisely to let a bitcell go tighter than the generic minimums; this cell
   uses generic minimums *plus* margin, because `klt`'s curated deck does not
   model the marker-scoped rules and drawing to unverifiable tighter numbers
   would be a worse trade.
3. **Single-`Metal1` cross-couple**, which costs a wider centre pad.

The macro-level comparison is made in
[`spec/kb-scale-integration.md`](../spec/kb-scale-integration.md): 0.41 mm²
for this macro against 0.59 mm² for the four foundry `256 x 8` macros that
hold the same bits. The per-bitcell figure above does not predict it, because
the foundry macro (431.86 x 232.88 um for 512 bits) is periphery-dominated,
and so is this one.

## Known tool gaps (friction protocol)

Drawing and checking this layout turned up eight gaps in `klt`. They were filed
generically against `2AMLogic/klayout-tools`, per `CLAUDE.md`, and every issue
below is now closed. The issues hold the history. This table says what each gap
means for the commands here today, on klt 0.8.0 (the release in
`signoff/klt-version`) unless a row names another release. Other files cite the
numbers, so do not renumber the rows.

| # | Gap | Upstream | Today |
|---|---|---|---|
| 1 | The extraction deck did not recognise drawn well and substrate ties, so transistor bodies landed on nets the schematic does not have | [#1084](https://github.com/2AMLogic/klayout-tools/issues/1084) | Fixed. Ties extract as `VDD` and `VSS`, and the bitcell LVS uses `design/netlist/bitcell_6t.spice` unmodified. This repo's workaround, a rewrite of the reference's body nets, broke the match on fixed builds ([gf180-sram#75](https://github.com/2AMLogic/gf180-sram/issues/75)) and was removed in gf180-sram#185 |
| 2 | Extraction flattens the array to 49,152 devices while its netlist keeps 8,192 bitcell calls, and `klt lvs` could not pair the two | [#1085](https://github.com/2AMLogic/klayout-tools/issues/1085) | Fixed by `options.flatten_reference`, which the array LVS sets. Each report discloses it as a `topology.flattened` warning, which is not a defect |
| 3 | `klt gen-compose` could not place a grid | [#1053](https://github.com/2AMLogic/klayout-tools/issues/1053) | Fixed by `placement.strategy: "array"`. The array keeps its own generator, which also draws the wordline landing pads and supply straps |
| 4 | `klt drc --engine klayout` could run none of a native deck's rules and report `clean` | [#1302](https://github.com/2AMLogic/klayout-tools/issues/1302) | `klt` now warns when a deck's variables are not supplied. `reports/generate.sh` passes them, and `--expect-rule-categories` fails a run that loads the wrong number of rules |
| 5 | A supply split into unconnected rails showed up only as dozens of unnamed LVS errors when the layout was extracted first | [#3920](https://github.com/2AMLogic/klayout-tools/issues/3920) | `klt extract` now warns and names the label. The periphery blocks still extract inside the LVS request, which reports `net.supply_fragmented` and also verifies the body ties |
| 6 | No command turned a transistor-level netlist into a placed and routed layout | [#3922](https://github.com/2AMLogic/klayout-tools/issues/3922) | `klt layout-plan execute` ([#3970](https://github.com/2AMLogic/klayout-tools/issues/3970)) now sizes the devices from a netlist, then places, routes and writes the GDS. It has not been tried on these blocks, so `periphery/` keeps its own generators |
| 7 | `--pdk gf180mcuD` did not find the PDK's native DRC deck | [#3816](https://github.com/2AMLogic/klayout-tools/issues/3816) | klt 0.9.0 and later find it at the pinned PDK revision. The pinned 0.8.0 does not, so `reports/generate.sh --macro --native` passes `--deck-file`. `--column-path --native` needs the `run_drc.py` of an earlier PDK revision and stops under the pin (gf180-sram#1430) |
| 8 | A flat LVS of the 53,628-device macro never finished | [#5310](https://github.com/2AMLogic/klayout-tools/issues/5310), [#5322](https://github.com/2AMLogic/klayout-tools/issues/5322), [#9144](https://github.com/2AMLogic/klayout-tools/issues/9144) | Solved by a different route, not a faster flat compare. Since klt 0.10.1, one `klt lvs` request can keep the bitcell as a black box on both sides. `macro/lvs.sh` does that at the release in `macro/klt-version`. See "The macro" |

## Install `klt`

```bash
uv tool install git+https://github.com/2AMLogic/klayout-tools
# or: pip install git+https://github.com/2AMLogic/klayout-tools
klt --version
```

`klt` runs fully headless via the pip `klayout` package's native `klayout.db`
primitives — no KLayout GUI/application binary, no `DISPLAY`, no Qt.

## Reproducing and re-checking

Everything in one command, from the repo root:

```bash
./layout/verify.sh            # ~40 min as last timed (klt 0.10.1): DRC of both full arrays, extraction and LVS
                              #   of the 64 x 128 one (step 9's flat compare is ~23 min of it), the column seam DRC,
                              #   the macro DRC, and the macro LVS with its negative control (~1 min)
./layout/verify.sh --quick    # ~1 min: bitcell, 3x3 tile, the column path (slices, bands, LVS), the row strip and the macro pin check
```

These two are the only accepted invocations. Any other argument — a typo such as
`--quik`, an empty argument, or a second argument — is rejected with usage on stderr
and exit status 2 before anything is regenerated (`scripts/ci/tests/test-verify-dispatch.sh`).

It regenerates all GDS files (bitcell, array, column path, row strip, control,
macro), fails if any differs from the committed bytes, then runs `klt precheck`,
`klt drc`, `klt extract` and `klt lvs` and prints each verdict. The periphery blocks
(column slices, row strip, control, column decoder) are extracted inline by their LVS
requests rather than by a separate `klt extract` call. Individually:

```bash
# 1. bitcell (byte-for-byte deterministic -- git diff stays empty)
uv run --with klayout python3 layout/bitcell/generate.py

# 2. 256 x 32 array, tiling that same bitcell cell
uv run --with klayout python3 layout/sram_256x32/generate.py
#    (--rows/--cols build a smaller tile without touching the committed file)

# 3. checks
klt precheck --deck gf180mcu --grid-um 0.005 layout/bitcell/sram_bitcell_6t.gds
klt drc --deck gf180mcu layout/bitcell/sram_bitcell_6t.gds
klt drc --deck gf180mcu layout/sram_256x32/sram_256x32_array.gds   # ~1 min
klt extract --deck gf180mcu layout/bitcell/sram_bitcell_6t.gds -o /tmp/bc.spice
klt lvs '{"layout":{"netlist":"/tmp/bc.spice","top":"sram_bitcell_6t"},
          "reference":{"netlist":"design/netlist/bitcell_6t.spice","form":"subckt-call"}}'

# 3b. column path (issue #205): slices, 32-slice bands, per-slice LVS
uv run --with klayout python3 layout/periphery/column/generate.py
klt drc --deck gf180mcu layout/periphery/column/io_slice.gds
klt drc --deck gf180mcu layout/periphery/column/column_band.gds
klt lvs '{"layout":{"file":"layout/periphery/column/io_slice.gds","deck":"gf180mcu","top":"io_slice"},
          "reference":{"netlist":"design/netlist/io_slice.spice","form":"subckt-call"},
          "options":{"flatten_reference":true}}'
#    bit-line seam against a scratch 64 x 128 array (~1 min):
uv run --with klayout python3 layout/sram_256x32/generate.py --rows 64 --cols 128 -o /tmp/a.gds
uv run --with klayout python3 layout/periphery/column/generate.py --abut /tmp/a.gds -o /tmp/abut.gds
klt drc --deck gf180mcu /tmp/abut.gds
#    the PDK-native deck too (writes layout/reports/drc-native-column-*.json):
./layout/reports/generate.sh --column-path --native

# 3c. the macro (issues #326, #247): assemble, check pins, DRC, LVS the top cell
uv run --with klayout python3 layout/macro/generate.py
uv run --with klayout python3 layout/macro/check_pins.py      # 107 signals + VDD/VSS
klt drc --deck gf180mcu layout/macro/sram_256x32.gds          # ~1 min
#    re-mint the committed reports -- DRC with the klt on PATH, then extract,
#    LVS and the supply ERC (~5 min). This is how drc-macro.json was made:
./layout/reports/generate.sh --macro
#    macro LVS and its negative control (about a minute). lvs.sh runs klt itself,
#    the released package in macro/klt-version -- the first with the native net
#    anchors and pin declarations (issue #835) -- so the committed lvs-macro.json
#    was minted with the package its provenance.klt_reinstall_spec names, through:
./layout/macro/lvs.sh "$(mktemp -d)" --cut
#    the macro's supply ERC (T1 item 11, issue #946), alone (~15 s) at the pinned
#    released klt -- it writes layout/reports/erc-macro-supply.json and prints
#    its own summary; --macro and the full run end with it:
./layout/reports/generate.sh --macro-erc
#    For a manual run, validate the substrate boxes before running ERC:
uvx --from "klayout-tools==$(cat signoff/klt-version)" python3 \
    layout/macro/erc_periphery_boxes.py layout/macro/sram_256x32.gds \
    layout/macro/erc-supply-spec.json && \
uvx --from "klayout-tools==$(cat signoff/klt-version)" klt erc \
    layout/macro/sram_256x32.gds layout/macro/erc-supply-spec.json \
    --findings-only --omit-antenna-tables --format json
uvx --from "klayout-tools==$(cat signoff/klt-version)" klt erc \
    --check layout/reports/erc-macro-supply.json --rerun

# 4. inspection
klt stats layout/bitcell/sram_bitcell_6t.gds
klt cells layout/sram_256x32/sram_256x32_array.gds
```

`uv run --with klayout` pulls the pip `klayout` package into an ephemeral venv
on first run — no repo-local Python environment to set up. Both generators
write GDS with GDSII header timestamps disabled, so re-running leaves
`git diff` empty (checked by step 1 of `verify.sh`).

The expected verdicts are the committed reports "Status" links to.

## Tool / PDK versions

- `klt`: no single version. Each committed `klt` report records the build
  that minted it in `provenance.klt_version`. The macro LVS runs the release
  named in `layout/macro/klt-version` (`macro/lvs.sh`), and the pinned steps
  of `layout/reports/generate.sh` run the release named in
  `signoff/klt-version`. Everything else uses the `klt` on `PATH`.
- `klayout` pip package, via `uv run --with klayout` (unpinned — see the
  note below)
- Python 3.12+ for the generators (stdlib + `klayout` only)
- PDK: `gf180mcuD`, `open_pdks` commit
  `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (pin: `sim/lib/pdk_pin.txt`; re-pinned from `c6d73a35f524070e85faff4a6a9eef49553ebc2b` by
  issue #173), installed via ciel 2.6.1 under `~/.ciel/gf180mcuD` — see `spec/pdk-variant-decision.md` for why
  `gf180mcuD`, not the `gf180mcuC` this section cited before. The PDK is
  read here only for the layer/datatype map and the foundry-bitcell area
  comparison — the generators themselves depend on nothing but
  `klayout.db`, so `verify.sh`'s DRC/LVS steps run without a PDK install,
  and neither the layer/datatype map nor the area comparison (both
  confirmed byte-identical between `gf180mcuC` and `gf180mcuD` in that
  decision record) changed as a result of the re-pin.

**Known gap, noted rather than fixed**: `verify.sh` pins neither `klayout`
nor `klt`. It runs the generators under `uv run --with klayout` and its checks
with the `klt` on `PATH`, so its result depends on the releases installed, as
[gf180-sram#75](https://github.com/2AMLogic/gf180-sram/issues/75) showed
("Known tool gaps" #1). The exception is step 12, the macro LVS, which
`macro/lvs.sh` runs at the release in `macro/klt-version`.

## Freshness / staleness (per `design-evidence-tiers.md`)

This layout is derived from, and verified against, the design sources
committed by issue #21 (PR #37): `design/bitcell_6t.sch` /
`design/netlist/bitcell_6t.spice` for the device sizing and topology, and
`design/sram_256x32_array.sch` for the array organization. The `klt lvs`
`status: match` above **is** the freshness check, and `layout/verify.sh`
re-runs it on demand.

If the schematic or netlist changes — a device resize, a topology change, a
`--rows`/`--cols` change — this layout is **stale** until
`layout/bitcell/generate.py`'s sizing constants are updated to match, the ten
GDS files are regenerated, and `./layout/verify.sh` reports a clean DRC and
an LVS `match` again. A resize that only changes `W` needs a constant edit
(`W_PU`/`W_PD`/`W_PG`) plus a regenerate; a topology change needs real
re-layout work.

## References

- `spec/sram.md` — ratified organization (256 x 32, 1RW) this layout targets.
- `spec/bitcell-decision.md` — the decision to draw a custom bitcell rather
  than integrate `gf180mcu_fd_ip_sram`, and the note that the custom
  bitcell's DRC waiver/special-rule status (the `SramCore`-marker rules
  discussed under "Area") is not yet established.
- `spec/pdk-variant-decision.md` — pins `gf180mcuD` as the PDK variant cited
  above, with direct evidence that this directory's DRC/LVS/area results
  (Metal1-Metal3 only, via `klt`'s variant-agnostic curated deck) do not
  depend on the C-vs-D Metal5 delta.
- `design/README.md` — the schematic side, including the device sizing table
  this layout draws from and the same core-vs-periphery scope boundary.
- Issue #23 — DRC/LVS/PEX sign-off, which consumes this layout: closed the
  DRC/LVS legs with committed reports in `layout/reports/`; the PEX leg
  produced one real artifact (`sim/pex/`) but not a full signoff. Issue #95
  closed the PEX leg per-measurement (write/read access time via `klt
  pex`, write margin via a by-hand extraction workflow; no PEX-compatible
  path for read/hold SNM) -- see `sim/pex/README.md`.
- `2AMLogic/gf180-bandgap`, `layout/bandgap_top/generate.py` — the sibling
  canary whose construction pattern (bespoke `klayout.db` generator,
  deterministic GDSII writer options, `uv run --with klayout` invocation)
  this directory follows.

## Stored evidence for new runs

New run output is stored in the fleet artifact store; git keeps only a manifest and summary under `manifests/artifacts/`. See [`manifests/README.md`](../manifests/README.md).
