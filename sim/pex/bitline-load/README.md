# sim/pex/bitline-load -- the load on one macro bit line, from the layout (issue #851)

Every macro deck in `sim/` replaces the array rows it leaves out with 20 fF on
each bit line. That figure was never derived from the layout. This directory
holds the extraction that measures what one bit line of
`layout/macro/sram_256x32.gds` (the macro layout of record) actually carries,
and the two deck values `sim/macro-smoke/bl_load.py` reads from it.

| File | What |
|---|---|
| `generate.sh` | the whole derivation, about 5 minutes on one core: two `klt extract` passes, then `derive.py` |
| `derive.py` | names the bit-line nets, writes the scoped extraction request, and reduces the report to `bitline-load.json` |
| `extract-report.json` | the committed `klt extract --parasitics` report (input hash = the committed macro GDS; bulk arrays omitted, see its `_note` and `_slim`) |
| `bitline-load.json` | per bit line: wire capacitance to substrate, to the other bit lines and to `VDD` / `VSS`, their sum, series resistance, and the access-device diffusion on the line; which lines the coupling is to (`wire.neighbours`); and the two deck values |

Offline checks (`sim/lib/test_bitline_load.py`): the report's input hash is
the committed GDS, `bitline-load.json` restates the report net by net, and the
deck holds exactly the values in `bitline-load.json`.

## Result

256 bit-line nets, 64 access devices on each. From `bitline-load.json`:

| Part | Per bit line | Where it comes from in the report |
|---|---|---|
| wire to substrate | 32.306001 .. 32.817549 fF | `parasitics.nets[].capacitance_ff` |
| wire to the other bit lines | 14.069007 .. 14.715197 fF on 252 lines; 0 on the 4 lines with no neighbouring column | `parasitics.nets[].coupled[]`, partner a bit line |
| wire to `VDD` / `VSS` metal | 2.88972 .. 4.444035 fF | `parasitics.nets[].coupled[]`, partner `VDD` or `VSS` |
| **wire, sum** | 49.350607 .. 51.576794 fF on 252 lines; 35.474199 .. 36.750036 fF on the 4 edge lines | the three rows above, added per net |
| series resistance | 109.1692 .. 111.1161 ohm | `parasitics.nets[].resistance_ohm` (recorded; not in the deck, see below) |
| junction | 64 access devices, each with 0.1684 um^2 / 1.72 um of diffusion on the line (0.1022 um^2 / 0.96 um on the storage side) | `devices[]` of the same run (omitted from the committed report; `bitline-load.json` `junction`) |

The heaviest net is `\$1412`, with 32.817549 + 14.409887 + 4.349358 = **51.576794 fF**.

The extraction was rerun with the same tool and deck after the macro gained
its lateral margins (issue #867). The extractor renumbered the heaviest net
from `\$1413` to `\$1410`. All 256 per-line measurements match by value,
and the macro-smoke deck regenerates byte for byte from the refreshed load.
The original extraction and load used for the smoke record are available
in [the original report directory](https://github.com/2AMLogic/gf180-sram/tree/518770e0488e889d37862609c4d44761b1d81061/sim/pex/bitline-load).

The extraction was rerun again after #869 moved the latch pull-ups to `wl_en`
and the control block and macro were regenerated (macro GDS sha256
`ac091fa9c7211ec88c437dd...`). That change touches no bit-line geometry: all
256 per-line measurements match by value, every per-part statistic in
`wire` is unchanged, and the extractor renumbered the heaviest net from
`\$1410` to `\$1412`. The deck value stands at **51.576794 fF** and the
macro-smoke decks regenerate byte for byte from the refreshed load.

Cross-check against an older, independent extraction: the committed bitcell
report `sim/pex/extract-report.json` gives 0.498113 fF to substrate for the
bit-line stub of one cell, and 64 x 0.498113 = 31.879 fF, against 32.3 to
32.8 fF for the whole macro line here (whose net also holds the wiring to the
four column-periphery devices on it). That report lists no coupling partner
for the bit line, so it has no counterpart for the other two rows.

## How each part enters the deck

`sim/macro-smoke/bl_load.py gen-klt` writes, per bit line, in place of the
committed `Cbl<p> BL<p> VSS 20f`:

- **Wire: one capacitor to `VSS`, `wire.deck_ff` = 51.576794 fF** -- the
  largest of the 256 per-net sums, so no line of the macro is loaded more
  lightly in the deck than the layout loads it. It is the whole line, not a
  per-row share: the populated rows are schematic cells with no wire
  capacitance of their own. The coupling to the other bit lines is lumped to
  ground with the rest, and `wire.neighbours` records why that is allowed
  here: classified from the same run's devices, **no line couples to its own
  complement (0 fF) and none to a line of a column on the same column select
  (0 fF)**. Every line a bit line runs beside belongs to a column with a
  different `A[1:0]`, which is not connected to a sense amp or write driver in
  that cycle and whose precharge devices stay on (`precharge_slice` is gated
  by the same `csel<k>`). A coupling capacitor to a line held at `VDD` loads
  the selected line exactly as a capacitor to `VSS` does. Had either figure
  been non-zero, that part would couple the two lines of a sensed pair, or two
  lines moving in the same cycle, and a capacitor to ground would misstate it.
- **Junction: one off access transistor per replaced row**, as the extracted
  device card with a multiplier (`m=61`: the deck populates rows 0, 15 and 41
  of 64). Wordline at `VSS`, storage side at `VDD`, bit-line side on the bit
  line, with the extracted `AS`/`AD`/`PS`/`PD` on the side they were
  extracted on. The PDK model then supplies the junction and overlap
  capacitance at each corner, temperature and bit-line voltage, so the deck
  holds no hand-chosen junction capacitance and this directory states none:
  the number is the model's, per corner. Tied to `VDD`, the stand-in devices
  carry no channel current off a precharged line -- the deck adds load, not
  the leakage of 61 unselected cells.

The three populated rows keep the schematic bitcell's own (smaller) diffusion
geometry, as in every other macro deck.

## Why two passes, and why this scope

The macro's bit lines carry no label, so the extractor names them `$N`, and
those names are not stable across tool versions. Pass 1 extracts connectivity
only; `derive.py request` names the bit lines by what is attached -- a net is
a bit line iff the source or drain of exactly 64 bitcell access devices lands
on it -- and writes the request for pass 2. `derive.py load` re-applies the
same rule to pass 2's own device list and refuses to write a table unless the
nets pass 2 measured are exactly the bit lines of that run plus `VDD` and
`VSS`.

Pass 2 is scoped (`parasitics_nets`) to the 256 bit lines and the two supply
nets, with the bit lines as `critical_nets`:

- a scoped pass couples a net only to other nets in the scope, and the metal a
  bit line runs beside inside every cell is `VDD` and `VSS`. A scope of the
  bit lines alone reports no supply coupling at all;
- lateral (same-layer) coupling is computed only for pairs naming a critical
  net, so without `critical_nets` the neighbour and supply terms would be
  absent;
- an unscoped pass over the whole 53,628-device layout was tried and stopped
  after more than ten minutes in the parasitic stage without finishing
  (klayout-tools#9372 tracks the cost of that stage).

Needing a first extraction just to learn the names of unlabelled nets is a
tool gap, filed generically as klayout-tools#10207. `klt` does report per-net
capacitance for these nets, so no fallback to the array-only layout was
needed.

## What this does not measure

- `klt extract --parasitics` is a first-order lumped model (its own
  description is in the report's `parasitics.model`): area and perimeter
  capacitance to substrate, vertical-overlap coupling, and sidewall coupling
  within the layer's minimum-spacing lookback, added on top of the substrate
  term. No fringe shielding, no field solver.
- Nets outside the scope do not couple. The wordlines that cross every bit
  line and the storage nodes are outside it, so their coupling to the bit line
  is not in the 51.6 fF.
- Nominal parasitic corner only (`deck.options.parasitic_corner`); the wire
  value is the same number at all 27 PVT corners of the deck.
- The series resistance (about 110 ohm per line) is recorded in the table and
  is **not** in the deck: wire RC is out of scope for issue #851.

## Regenerating

```bash
./sim/pex/bitline-load/generate.sh        # rewrites extract-report.json and bitline-load.json
python3 sim/macro-smoke/bl_load.py gen-klt  # rewrites the deck and request from bitline-load.json
```

The report's `provenance` records the `klt` version that ran. A different
version may name the nets differently (`wire.deck_net`) without changing the
values; if the values move, the deck moves with them and its record no longer
describes it -- collect a new record, do not edit the old one.
