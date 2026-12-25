# layout

Layout for this repo is driven by
[klayout-tools](https://github.com/2AMLogic/klayout-tools) (`klt`), per
`CLAUDE.md`. This directory is T1 checklist item 2 ("Layout" —
`klayout-tools/docs/design-evidence-tiers.md`'s *Analog* column: "committed
GDS/OASIS, reproducibly generated or with documented provenance").

## Status (2026-08-16): real, device-level layout of the committed design

What is committed here is the **transistor-level 6T bitcell layout of
`design/bitcell_6t.sch` and the 256 x 32 array built from it** — not a
placeholder. The earlier placeholder box (PR #36, drawn before `design/`
existed) is gone.

| | |
|---|---|
| Bitcell | `bitcell/sram_bitcell_6t.gds` — 6 transistors, 4.46 x 5.40 um |
| Array | `sram_256x32/sram_256x32_array.gds` — 8,192 cells, 143.15 x 1382.40 um (0.1979 mm²): 142.72 um of tiled cells plus a 0.43 um wordline landing-pad strip at the left edge (issue #121) |
| DRC | `klt drc --deck gf180mcu`: **clean, 0 violations** — bitcell, 3x3 abutment tile, and the full 256 x 32 array. The PDK's **own native** deck (all 547 FEOL+BEOL rules, run directly per `reports/sram-rule-survey.md` "B.4") is also **clean, 0 violations** on all three |
| Devices | `klt extract --deck gf180mcu`: 6 devices in the bitcell, 49,152 (32,768 nfet + 16,384 pfet) in the array — exactly 6 x 8,192 |
| LVS | Bitcell: `klt lvs` vs. `design/netlist/bitcell_6t.spice`: **`status: match`** — 6/6 devices, 7/7 nets. Array: `klt lvs` vs. `design/netlist/sram_256x32_array.spice`, using `options.flatten_reference` (klayout-tools#1085, closed 2026-08-17): **`status: match`** — 49,152/49,152 devices, 16,706/16,706 nets, 322/322 pins; the sole `mismatches[]` entry is a `severity: warning` `topology.flattened` disclosure, not a defect (see "Known tool gaps" #2 and `layout/reports/lvs-array.json`, issue #108) |
| Column path (issue #205) | `periphery/column/` — `precharge_slice` (12 PMOS, 17.84 x 7.50 um) and `io_slice` (99 devices: 4:1 mux, sense amp, write driver, three flops; 17.84 x 58.50 um), each exactly four bitcell columns wide, plus a 32-slice band of each (570.88 um). `klt drc --deck gf180mcu`: **clean** on both slices, both bands, and on the bands abutted to the committed 64 x 128 array. The PDK's native deck (640 rule categories, `klt drc --engine klayout`): **clean** on both slices and on the abutted composite. `klt lvs` vs `design/netlist/{precharge,io}_slice.spice`: **`status: match`** — 12/12 and 99/99 devices, 14/14 and 59/59 nets, 14/14 and 26/26 pins (reference flattened, same `topology.flattened` disclosure as the array). See "The column path" |
| Macro (issues #326, #247) | `macro/sram_256x32.gds` — every block above placed and wired into one top cell, 676.530 x 611.625 um, 3.6 um of it an empty margin inside the left and right edges (issue #867). `klt drc --deck gf180mcu`: **clean, 0 violations**. The PDK's native deck at the pinned revision (`klt drc --engine klayout`, 771 rule categories): **8 violations, every one a die-level density minimum; no geometry rule fires** (`reports/drc-native-macro.json`, issue #849). `klt extract`: 53,628 devices (34,830 nfet + 18,798 pfet). `klt lvs` vs. `design/netlist/sram_256x32.spice` with the bitcell kept hierarchical on both sides: **`status: match`**, 0 errors — 4,476/4,476 peripheral devices, 1,863/1,863 nets, 109/109 pins and the wiring of all 8,192 bitcell instances; a cut `CLK` wire answers `mismatch`. See "The macro" |

Everything above is reproduced end-to-end by `./layout/verify.sh` (see
"Reproducing and re-checking"). What is *not* claimed is in "What this does
and does not prove".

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
  wide, 1.475 um deep; #202's ~1.12 x 5 um foundry-style macro pins are #206's).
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
the array are #206. The existing `sram_64x128/sram_64x128_array.gds` is
**left-fed and unchanged**.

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
  halves). The array's landing pads are `Metal1`; joining them is assembly's
  job (#206), as is any mirroring of the second half.
* `aq2..aq7`, `aqb2..aqb7`, `wl_en`: `Metal2` stubs on the bottom edge.
* `VDD`/`VSS`: `Metal2` straps (labelled) joined by two `Metal3` jumpers.

**Findings.**

* `klt drc --deck gf180mcu`: 0 violations. `klt lvs` against `row_path.spice`
  (inline extraction, `flatten_reference`): `status: match`, 528/528 devices,
  279/279 nets, 79/79 pins; the only `mismatches[]` entries are the
  `topology.flattened` disclosure and the "no bjt on either side" note. Reports:
  `reports/{drc,extract,lvs}-row-path.json`.
* **Not run: the PDK-native DRC deck.** This host has no `gf180mcuD`
  `run_drc.py` (`~/.ciel/gf180mcuD/libs.tech/klayout/tech/drc` is absent), so
  unlike the column path no native-deck result exists for the strip. The curated
  deck models none of the implant rules, so implant and well spacing on this
  strip is not checked by any deck run here.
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
  read/control timing, the rearranged layout's DRC/LVS) is still not run.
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
| `sram_ctrl` | 356 (178 n + 178 p): 10 `dff`, 51 `inv_dly`, 8 `inv`, 4 `inv_x8`, 2 `inv_x16`, 1 `inv_x4`, 3 `nand2`, 2 `nand3`, 2 `and2` | 171 | 35 | 37.78 x 171.78 |
| `col_decode` | 40: 4 `nand3`, 12 `inv_x16` | 27 | 15 | 22.80 x 50.23 |

New cell kinds for the placer: `dff` (the column path's `dff_chains` table
shifted to the cell's first column), `inv_dly` (two consecutive stages share
supply diffusion, five columns per pair) and the tall single-finger
`inv_x4/x8/x16` (`W` up to 16 um drawn as one transistor, as in the netlist).

**Pin edges (provisional, recorded here for #247).** Pins are `Metal2` stubs to
the cell edge, labelled on `Metal2`; `VDD` / `VSS` are labelled `Metal2` straps
at the left of the cell.

| cell | bottom edge | top edge |
| --- | --- | --- |
| `sram_ctrl` | `A0..A7`, `CEN`, `GWEN`, `CLK` (macro inputs); `clk_buf`, `wl_en`, `s_en`, `q_clk`, `wpn` (io-band buses sit below the array) | `aq0..aq7`, `aqb0..aqb7`, `wl_en` (row path, `col_decode`) |
| `col_decode` | `aq0`, `aqb0`, `aq1`, `aqb1`, `wl_en` | `csel0..3`, `cseln0..3` |

This is a choice made without a macro floorplan: assembly may need a different
edge, and moving a pin is a one-line change in `SRAM_CTRL_PINS` / `COL_DECODE_PINS` in the generator.

**Findings.**

* `klt drc --deck gf180mcu`: 0 violations on both. `klt lvs` (inline extraction,
  `flatten_reference`, as for `row_path`): `status: match` on both -- `sram_ctrl`
  356/356 devices, 171/171 nets, 35/35 pins; `col_decode` 40/40, 27/27, 15/15;
  the only `mismatches[]` entries are the `topology.flattened` disclosure and the
  "no bjt on either side" note. The extracted netlist carries 102 devices at
  `L = 0.6 um` (51 stages x 2). Reports: `reports/{drc,extract,lvs}-sram-ctrl.json`
  and `...-col-decode.json` (`reports/generate.sh --control`).
* Not run: the PDK-native DRC deck (not installed on the generating host), so the
  implant / well rules the curated deck does not model are unchecked here.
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

Like the schematic side (see `design/README.md`), this is the bitcell-array
**core**. Address decode, column mux, sense amps and write drivers — the rest
of `spec/sram.md`'s 1RW pin list (`A`, `CEN`, `CLK`, `D`, `Q`, `GWEN`, `WEN`)
— are periphery. The array's ports are the raw
per-row/per-column pins the ratified organization implies and the committed
netlist declares: `WL0..WL255`, `BL0..BL31`, `BLB0..BLB31`, `VDD`, `VSS`.
Port-for-port, cell-for-cell, this layout is the same 256 x 32 / 1RW
organization `spec/sram.md` ratifies and `design/sram_256x32_array.sch`
captures.

The periphery architecture, macro floorplan and pin placement are fixed in
[`spec/periphery-architecture.md`](../spec/periphery-architecture.md). Note it
proposes a 4:1 column mux, i.e. a 64 x 128 physical array rather than the
256 x 32 drawn here. The 64 x 128 re-tiling (571.31 x 345.60 um, `WL0..WL63`,
same bitcell and landing-pad strip) is `sram_64x128/sram_64x128_array.gds`
(issue #204), emitted by the same generator and checked by `verify.sh` steps 1,
2, 8 and 9 (DRC clean; LVS against `design/netlist/sram_64x128_array.spice`) --
committed evidence: `reports/drc-array-64x128.json`,
`reports/extract-array-64x128.json` and `reports/lvs-array-64x128.json`
(issue #327; the LVS input is a scratch extract of the committed GDS, see
#285).
The 256 x 32 pair is **kept** (issue #247's retire decision). The macro
(#326) assembles the 64 x 128 halves and nothing in it instantiates
`sram_256x32_array.gds`. Since issue #946 (2026-12-22, the ruling in
[`spec/t1-verdict-scope-decision.md`](../spec/t1-verdict-scope-decision.md))
the T1 signoff binds that macro: items 2, 3, 4 and 11 of
`signoff/block-manifest.json` cite `macro/layout.signoff.json`,
`reports/drc-macro.json`, `reports/lvs-macro.json` and
`reports/erc-macro-supply.json` + `reports/lvs-macro.json` -- see "The
macro" for what each rests on, and `signoff/README.md` rows 2, 3, 4 and 11
for the disclosures the tier carries. Until then those four items cited the
array core (`layout/layout.signoff.json`, `reports/drc-array.json`,
`reports/lvs-array.json`, `reports/erc-array-supply.json`); those reports
stay committed as dated evidence, cited by no T1 item, and `views/` still
builds its array-core LEF abstract from the array GDS. It costs nothing to
keep, being one more output of the same generator (`generate.py` with no
arguments).
Of the periphery, the **column path** (precharge, 4:1 mux, sense amp, write
driver, input/`Q` flops) and the **row decode / wordline-driver strip** are
drawn so far -- see "The column path" and "The row path" above; the control
block and column decoder (#246) and the macro assembly and pins (#326) are drawn
too -- see "Control block and column decoder" and "The macro".

## What this does and does not prove

**Proves** (all reproducible via `./layout/verify.sh`):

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
  single `VDD`/`VSS` nets.
* Structural power delivery (T1 item 11, issues #124, #159 and #635): `klt erc`'s
  supply read (`layout/sram_256x32/erc-supply-spec.json` →
  `layout/reports/erc-array-supply.json`, pinned klt 0.8.0 `--findings-only
  --omit-antenna-tables`; historical klt-0.6.0 baseline archived under
  `layout/reports/pre-issue-635/` and unabridged ~30 MB full run pinned in
  `layout/reports/erc-array-full.manifest.json`) proves each declared
  supply (`VDD`, `VSS`) resolves to exactly **one** electrical island on the
  pure metal-connectivity graph — zero `erc.unconnected_net`, zero
  `erc.supply_short` — with a negative control proving the check computes.
  The spec declares both ties in `ties[]`, and `erc.missing_tie` is computed
  for each, with zero findings: `nwell_tie` (Nwell 21/0, tap = Comp AND
  Nplus, net `VDD`) and `substrate_tie` (gf180mcu draws no p-well, so
  `well_layer: null` + one `well_boxes` entry per row, tap = Comp AND Pplus,
  net `VSS`). Both sit in `erc_coverage.checked` with `skipped` empty; the
  substrate tie is graded `checked_by_well_assertion` — its well region is
  the spec's own assertion (non-degenerate and falsifiable, but asserted, not
  drawn). A negative control (issue #159: `nwell_tie` declared on `VSS`)
  fires 256 `erc.missing_tie`, so the tie check can fail on this layout.
  The citation is compound: the ERC report plus item 4's `lvs-array.json`
  (`match`, `VDD`/`VSS` paired in `net_correspondence`), cited alongside it
  rather than in place of a tie check. Full field-by-field reading:
  `layout/reports/README.md` § "Item 11". That is the array core's reading,
  which T1 item 11 cited until issue #946; since then the item cites the
  macro's own supply ERC, `reports/erc-macro-supply.json`, beside
  `reports/lvs-macro.json` ("The macro" above, and the next bullet).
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
  (`reports/erc-macro-supply.json`, `erc_status: clean`) proves each of
  `VDD`/`VSS` is one labelled island on the metal graph and that every
  N-well and every asserted substrate region holds a tap wired to its
  supply, and fails on a cut strap or a supply short -- see "The macro".

**Does not prove**:

* **Sign-off DRC as a repeatable, committed check.** `klt`'s gf180mcu deck
  (`klt drc --deck gf180mcu`, run and committed as evidence in
  `layout/reports/` by issue #23) is explicitly a curated subset. It does
  not model implant (`Nplus`/`Pplus`) rules, poly-to-COMP and
  contact-to-poly spacing, density, antenna, latch-up, or the DRM's
  `SramCore` (108/5) marker-scoped SRAM rules. The PDK's *own* native deck
  **has** now been run against this cell (issue #103, `reports/sram-rule-
  survey.md` "B.4": 547 rules, 21 violations found and fixed, now 0 on the
  bitcell, the 3x3 abutment tile and the full 8,192-cell array) — so
  "satisfied by construction"
  is no longer the only claim. What is still missing is a *committed,
  schema-carrying, CI-runnable* form of that run: it is a manual
  `klayout -b -r` invocation because `klt drc --engine klayout` cannot
  drive this PDK's deck ([klayout-tools#1302](https://github.com/2AMLogic/klayout-tools/issues/1302)),
  so nothing in `layout/reports/` re-checks it automatically and a future
  geometry change can silently regress it again. Issue #8's
  [`layout/reports/sram-rule-survey.md`](reports/sram-rule-survey.md)
  surveys exactly which rule families the `SramCore` marker relaxes (poly/
  contact overlap and several Nwell/LVPWELL/COMP spacing rules -- **not**
  implant, density, antenna, or latch-up, contrary to what this bullet's
  wording might suggest), and runs both the curated deck and (directly,
  bypassing a `klt` gap it found and filed --
  [klayout-tools#1302](https://github.com/2AMLogic/klayout-tools/issues/1302))
  the PDK's real native deck against the foundry's own hardened bitcell
  macro for comparison. A standalone `klayout` binary is now present on
  this host (unlike when this bullet was first written for issue #23), but
  `klt drc --engine klayout` still cannot resolve or correctly drive
  gf180mcu's native deck end-to-end -- see the survey's "B.2" for the full
  chain of attempts and why.
* **Electrical behaviour.** The ratified `sim/` PVT results (`sim/<experiment>/records/`)
  still characterize the *schematic* only -- issue #23 produced one
  real PEX-adjacent artifact (a parasitic-annotated bitcell extraction,
  `sim/pex/`) but could not produce a per-corner schematic-vs-extracted
  delta against the ratified testbenches themselves. Issue #95 closed
  that for write/read access time (`klt pex`-native, `sim/pex/access-time/`)
  and write margin (a by-hand extraction workflow, `sim/pex/write-margin/`)
  as new, parallel evidence alongside (not replacing) the ratified
  schematic records, and documented -- with evidence -- that no
  PEX-compatible path exists for read/hold SNM given this layout's
  monolithic (non-partitionable) bitcell geometry. See `sim/pex/README.md`
  for the full per-measurement breakdown. `sim/pex/` was re-extracted
  against the current (post-issue-#103) bitcell geometry by issue #106 —
  `provenance.input.content_hash` now matches this committed GDS's
  sha256, and no PASS/FAIL verdict moved from the pre-#103 records
  (preserved, unedited, under `sim/pex/pre-issue-103/`); see
  `sim/pex/README.md` "Freshness" for the full re-run record.
* **The column path is a drawn, verified layout — not a characterised one.**
  Geometry, DRC and netlist agreement are proven (see "The column path"); no
  parasitic extraction, timing, or `sim/` result exists for it. Nothing here
  shows the sense amp resolves the bit-line differential, that the write
  driver wins against the bitcell, or that the 4:1 mux and flop timing meet
  the cycle — those need `klt pex` of these cells against the ratified
  testbenches, and the `io_slice` reference is compared *flattened* (the layout
  is drawn flat per slice), so no per-subcircuit hierarchy is verified.
* **A routed macro.** The control logic (`sram_ctrl`, `col_decode`, issue #246)
  and the macro assembly (`macro/sram_256x32.gds`, issue #326) are now drawn, and
  the row strip *is* placed against the array inside that macro, and the
  macro is DRC-clean, pin-checked and -- since issue #247 -- LVS-matched to its
  netlist (see "The macro" above), so its block-to-block connectivity is
  verified; but nothing here is routed, and no LEF or Liberty view exists for
  the macro itself. The LEF abstract
  (`views/sram_256x32_array.lef`, issues #120/#182) is generated by the
  released klt 0.6.0 and all 322 pins carry real drawn `PORT` geometry
  (klayout-tools#1614 fixed; the wordlines reach Metal1 since issue #121), but
  `klt place-and-route` has not been run against it, so it is not claimed
  routable. No Liberty view exists yet either. See `views/README.md`'s
  "Pin geometry" and "What this does and does not prove".
* **Array-level LVS.** Achieved — see "Known tool gaps" #2. `klt extract`
  itself stays flat-only (the layout side is always a single flat circuit),
  but `klt lvs`'s `options.flatten_reference` (klayout-tools#1085, closed
  2026-08-17) flattens the *hierarchical reference* netlist before comparing,
  so the two sides pair up: `layout/reports/lvs-array.json` reports
  `status: match`, 49,152/49,152 devices, 16,706/16,706 nets, 322/322 pins
  matched. The remaining `mismatch_count: 1` entry is a `severity: warning`
  `topology.flattened` disclosure of that flatten, not a real mismatch
  (issue #108).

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

Macro-level comparison is *not* meaningful here: the foundry 64x8 macro
(431.86 x 232.88 um for 512 bits) is periphery-dominated, and this array has
no periphery at all.

## Known tool gaps (friction protocol)

Filed generically against `2AMLogic/klayout-tools` per `CLAUDE.md` (1–4 predate the column path; 5–7 are from issue #205; 8 is from the macro LVS, issue #247):

1. **No tap/tie layer in the gf180mcu extraction deck — filed, and since
   fixed upstream, but the fix changed what this repo's compare needs to
   do.** The deck originally declared `tap=None`, so drawn well/substrate
   ties could not be recognised: every extracted NMOS body landed on a
   synthesized global substrate net and every PMOS body on an anonymous
   `Nwell` net, regardless of what the layout drew. Filed as
   [klayout-tools#1084](https://github.com/2AMLogic/klayout-tools/issues/1084)
   (related, already-closed precedent for sky130: klayout-tools#490);
   upstream fixed it in
   [klayout-tools#1113](https://github.com/2AMLogic/klayout-tools/pull/1113)
   ("derive gf180mcu well/substrate tap from Nplus/Pplus implants"), merged
   2026-08-17. Installed `klt` builds after that PR now fold this cell's
   drawn ties straight into the `VDD`/`VSS` nets they physically contact —
   the same nets the schematic reference already uses — so no bulk-terminal
   substitution is needed for a match today (`nets: layout=7 reference=7
   matched=7`). Because `klt` is installed unpinned
   (`uv tool install git+https://github.com/2AMLogic/klayout-tools`, see
   "Tool / PDK versions"), two hosts can report the *same* `klt --version`
   string (`0.2.0`) while running different behavior depending on when each
   installed it relative to #1113 — this is what happened in
   [gf180-sram#75](https://github.com/2AMLogic/gf180-sram/issues/75), where a
   hardcoded bulk-net rewrite of the reference broke a match that was
   already clean. The rewrite script that came out of that
   (`layout/lvs_reference.py`) was a no-op on current builds and was removed
   (gf180-sram#185): the bitcell LVS now compares against
   `design/netlist/bitcell_6t.spice` unmodified, verified on the CI-pinned
   `klayout-tools==0.8.0`. If the bulk-net naming ever regresses, that
   compare fails loudly.
2. **`klt extract` is flat-only**, by design ("Flat (not hierarchical)
   extraction, deliberately") — still true today, and not what closed this
   gap. The committed array GDS *is* hierarchical (one bitcell cell, one
   `CellInstArray`) and the committed reference netlist is too (one
   `.subckt bitcell_6t` + 8,192 calls); extraction alone flattens only the
   layout side to 49,152 top-level devices, leaving the reference
   hierarchical, so `klt lvs` used to be unable to pair the two sides at all
   (`topology: circuit could not be matched to a counterpart`, both sides).
   Filed as
   [klayout-tools#1085](https://github.com/2AMLogic/klayout-tools/issues/1085);
   **closed 2026-08-17**, landing `options.flatten_reference` /
   `options.flatten_layout` on `klt lvs`. The fix is on the *compare* side,
   not the extraction side: `klt extract` still only ever produces a flat
   layout-side netlist, but `options.flatten_reference: true` now flattens
   the *reference*'s hierarchy in-process (collapsing every subcircuit-call
   instance in place) before comparing, so the already-flat layout side gets
   a directly comparable counterpart. Re-run against this repo's committed
   array GDS/netlist (`layout/reports/generate.sh`, issue #108):
   `status: match`, 49,152/49,152 devices, 16,706/16,706 nets, 322/322 pins
   matched — `layout/reports/lvs-array.json`'s only remaining `mismatches[]`
   entry is the expected `severity: warning`, `category: topology.flattened`
   disclosure of that flatten, not a real defect. Array-level LVS is
   therefore achievable today via `options.flatten_reference`; it was a
   missing compare-side option, not a fundamentally unsolvable
   flat-vs-hierarchical mismatch. (At macro scale the flat compare does not
   finish at all -- that is #8 below.) (Historical caveat: the original `klt 0.2.0`
   mint of `layout/reports/lvs-array.json` predates klayout-tools#1205's
   `options` echo in the response JSON, so that earlier artifact did not
   literally carry an `options.flatten_reference: true` field — the flatten
   was visible only via the `topology.flattened` disclosure entry described
   above and the fully-matched device/net/pin counts. The currently
   committed report, re-minted with `klt 0.5.0` per its `provenance` block,
   echoes the full `options` object and does literally carry
   `flatten_reference: true`.)
3. **No bitcell/array generator, and no grid placement in `gen-compose`** (the
   finding PR #36 recorded): `klt gen`'s generators are generic matched-device
   analog primitives, and `gen-compose`'s placement strategies are `row` and
   `explicit` only, so a 256 x 32 tiling would need 8,192 explicit entries.
   Filed then as
   [klayout-tools#1053](https://github.com/2AMLogic/klayout-tools/issues/1053)
   — **closed as completed upstream since**, though the `klt 0.2.0` build used
   here still documents `"grid"` as "spike-scoped for a later phase". Worth
   revisiting on the next `klt` upgrade; the bespoke `klayout.db` generator
   here (the pattern the sibling `gf180-bandgap`'s
   `layout/bandgap_top/generate.py` establishes) remains the working approach
   in the meantime.
4. **`klt drc --engine klayout` silently runs zero rules against a PDK-native
   deck that needs `-rd` variables beyond `input`/`report`** (found running
   issue #8's foundry-bitcell native-DRC comparison). gf180mcu's native deck
   is assembled from Ruby fragments that gate every rule behind `$feol`/
   `$beol`/`$metal_top`/`$metal_level`/`$mim_option` globals; `klt`'s
   `--engine klayout` subprocess only ever sets `-rd input=`/`-rd report=`,
   so those globals default to false/unset and the deck completes
   "successfully" having checked nothing -- `status: clean, violation_count:
   0`, indistinguishable from a real clean pass. Filed as
   [klayout-tools#1302](https://github.com/2AMLogic/klayout-tools/issues/1302).
   `layout/reports/sram-rule-survey.md` "B.2" got a real answer by invoking
   `klayout -b -r` directly with the full variable set, bypassing `klt` for
   that one step.

5. **Pre-extracted `klt lvs` never raises `net.supply_fragmented`; a split
   supply is dozens of anonymous errors** (found by the column path, issue
   #205). Three unstrapped `VDD` rails in one cell extract as `VDD VDD$1
   VDD$2` with no warning, and `klt lvs` on that netlist reported 70 errors
   (`device.unmatched`, `net.merged`, `net.split` with layout names `\$13`…)
   and no supply finding; the finding exists (klayout-tools#2078) but only on
   the inline `layout.file` + `deck` form. Filed as
   [klayout-tools#3920](https://github.com/2AMLogic/klayout-tools/issues/3920).
   The column-path checks therefore use the inline form
   (`layout/verify.sh` 5c, `layout/reports/generate.sh` step 0), which also
   turns `body_verification` from `unchecked` to `verified`; the bitcell and
   array LVS above still use the extracted-netlist form.
6. **No netlist → placed/routed layout verb** (third instance of
   klayout-tools#346 / #1116, both closed as spikes). The column path needed a
   bespoke ~1,100-line `klayout.db` generator — shared-diffusion chains,
   rails/ties/wells/implants, a DRC-safe-by-construction multi-terminal grid
   router, port stubs at externally dictated x — because `klt gen`'s
   generators are uniform arrays and `gen-compose` cannot route nets of three
   or more terminals. Filed as
   [klayout-tools#3922](https://github.com/2AMLogic/klayout-tools/issues/3922)
   with the capability list and two pitfalls (the curated deck models neither
   the wide-metal nor the narrow-line end-of-line rules the pitch had to
   respect; see also the open klayout-tools#3796 and #2351).
7. **`klt drc --engine klayout` now works for gf180mcu, but only with the
   deck script built by hand.** Item 4's silent-zero-rules failure is closed
   (klayout-tools#1302): `--deck-file` + repeated `--deck-var` +
   `--expect-rule-categories 640` drives the PDK's native deck and fails if it
   runs fewer rule tables. `--pdk gf180mcuD` alone still answers "no PDK-native
   klayout DRC deck script found", because the deck is produced by the PDK's
   `run_drc.py --macro_gen` (which needs the `docopt` and `klayout` packages
   and a `--path` that exists but is unused). `layout/reports/generate.sh
   --column-path --native` does those steps. Not re-filed: it continues
   klayout-tools#1302 / #3816, not a new gap. At the pinned revision
   (`f6eeac7d`) the PDK ships a runnable `gf180mcu.drc` instead, which loads
   `rule_decks/*.rb` beside it, so there is no deck to build:
   `layout/reports/generate.sh --macro --native` drives it directly through
   `--deck-file` (issue #849), while `--column-path --native` still expects
   the earlier `run_drc.py` tree and stops under the pin.

8. **A GDS-start compare of a large regular array is not a one-flag request**
   (found by the macro LVS, issue #247, in three trips upstream). A flat
   compare of ~50k devices in thousands of identical cells never finished
   here: about 100 minutes of CPU across earlier runs, no verdict.
   [klayout-tools#5310](https://github.com/2AMLogic/klayout-tools/issues/5310)
   named the cause (the comparer cannot tell identical cells apart by their
   neighbourhood) and the route -- abstract the repeated cell on the layout
   side, keep a pin-only stub of it on the reference side --
   [klayout-tools#5322](https://github.com/2AMLogic/klayout-tools/issues/5322)
   found that route did not work from a GDS (the keep-list flattened the stub
   away, in-cell labels became top-level pins, and `hints.same_nets` could
   not name an unnamed layout net) and landed the fixes in #5326, #7674 and
   #9136. What that still left to the caller -- a scratch copy of the GDS
   with the leaf's pin texts restored, a second extraction to name the
   `hints.same_nets` pairs, pairs rebuilt on every run -- was filed as
   [klayout-tools#9144](https://github.com/2AMLogic/klayout-tools/issues/9144)
   and closed by #9145 (`layout.abstract_cell_pins`), #9146
   (`options.derive_net_anchors`), #9179 (its tear tolerance) and #9194
   (`pin.open`). The macro LVS adopted that route in issue #665: the committed
   GDS compared as it is, one request and one extraction a verdict, both
   compares in ~20 s each. Three things the adoption turned up are filed:
   no tagged release carried those changes, so `macro/klt-revision` stayed on
   a commit until v0.10.1 did (qualified in issue #835)
   ([klayout-tools#9927](https://github.com/2AMLogic/klayout-tools/issues/9927));
   with `anchor_top_level_pins` on, an open top-level pin is reported only
   as a refused pin anchor whose text blames a permuted bus and advises
   turning anchoring off -- the `pin.open` diagnosis appears only with
   anchoring off
   ([klayout-tools#9928](https://github.com/2AMLogic/klayout-tools/issues/9928));
   and `abstracted_cells[].resolution_source` reads `in_cell_labels` for
   pins the request declared
   ([klayout-tools#9929](https://github.com/2AMLogic/klayout-tools/issues/9929)).

## Install `klt`

```bash
uv tool install git+https://github.com/2AMLogic/klayout-tools
# or: pip install git+https://github.com/2AMLogic/klayout-tools
klt --version   # 0.2.0 as of this writing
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
#    re-mint the committed DRC report with the engine pinned on both sides:
uvx --from "klayout-tools==0.8.0" --with "klayout==0.30.12" \
    klt drc --deck gf180mcu --format json layout/macro/sram_256x32.gds \
    > layout/reports/drc-macro.json
#    or the whole block -- DRC with the host klt, then extract and LVS (~5 min):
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

Expected results, as committed (2026-08-16):

| Check | Result |
|---|---|
| `bitcell/generate.py` re-run | byte-identical to the committed GDS |
| `sram_256x32/generate.py` re-run | byte-identical to the committed GDS |
| `klt precheck` (both, `--grid-um 0.005`) | `status: pass` (offgrid, zero_area, cell_names, pin_labels_over_drawing) |
| `klt drc --deck gf180mcu` (bitcell) | `status: clean`, 0 violations |
| `klt drc --deck gf180mcu` (3x3 tile) | `status: clean`, 0 violations |
| `klt drc --deck gf180mcu` (full array) | `status: clean`, 0 violations (~66 s) |
| `klt extract` (bitcell) | 6 devices (4 nfet + 2 pfet), 7 nets, W/L per `design/netlist/bitcell_6t.spice` |
| `klt extract` (full 256 x 32 array; not run by `verify.sh`) | 49,152 devices, 16,706 nets, 322 pins, as recorded in [`reports/extract-array.json`](reports/extract-array.json) |
| `klt lvs` (bitcell vs. rewritten reference) | `status: match`, 0 mismatches |
| `periphery/column/generate.py` re-run | byte-identical to the committed three GDS files (also across `PYTHONHASHSEED`) |
| `klt drc --deck gf180mcu` (precharge_slice, io_slice, column_band) | `status: clean`, 0 violations |
| `klt drc --deck gf180mcu` (bands abutted to a 64 x 128 array, scratch) | `status: clean`, 0 violations (~1 min) |
| `klt drc --engine klayout` native deck (both slices, abutted composite) | `status: clean`, 0 violations, 640/640 rule categories |
| `klt drc --engine klayout` native deck (assembled macro, pinned `gf180mcu.drc`; `generate.sh --macro --native`) | `status: violations`, 8 violations, all die-level density minimums, 771/771 rule categories (~40 s) |
| `klt lvs` (precharge_slice / io_slice, reference flattened) | `status: match`; 12/12 and 99/99 devices, 14/14 and 59/59 nets, 14/14 and 26/26 pins; `mismatches[]` holds only warnings |
| `klt stats` (bitcell) | `bbox_um: (0.0, 0.0) - (4.46, 5.4)`, 38 polygons |
| `klt stats` (array) | `bbox_um: (0.0, 0.0) - (143.15, 1382.4)` |

## Tool / PDK versions

- `klt` 0.2.0 (KLayout module 0.30.10, reported by `klt lvs`'s
  `environment.engine_version`)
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

**Known gap, noted rather than fixed**: neither generator pins an exact
`klayout` package version, so a future run could pick up a release with
different default behaviour. The sibling `gf180-bandgap`'s
`layout/bandgap_top/generate.py` has the same property; this repo follows that
existing convention rather than diverging unilaterally. Pinning is a
reasonable follow-up, not this issue's scope. `klt` itself is installed the
same unpinned way (`uv tool install git+https://github.com/2AMLogic/klayout-tools`,
"Install `klt`" below) — a real instance of this gap already surfaced as
[gf180-sram#75](https://github.com/2AMLogic/gf180-sram/issues/75) (see "Known
tool gaps" #1), where an upstream extractor behavior change landed between two
installs without changing the reported `klt --version`.

## Freshness / staleness (per `design-evidence-tiers.md`)

This layout is derived from, and verified against, the design sources
committed by issue #21 (PR #37): `design/bitcell_6t.sch` /
`design/netlist/bitcell_6t.spice` for the device sizing and topology, and
`design/sram_256x32_array.sch` for the array organization. The `klt lvs`
`status: match` above **is** the freshness check, and `layout/verify.sh`
re-runs it on demand.

If the schematic or netlist changes — a device resize, a topology change, a
`--rows`/`--cols` change — this layout is **stale** until
`layout/bitcell/generate.py`'s sizing constants are updated to match, both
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
