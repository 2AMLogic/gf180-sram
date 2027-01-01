# layout/reports -- DRC, LVS, and ERC supply signoff evidence (issues #23, #124)

Machine-readable `klt drc`/`klt lvs`/`klt extract` reports for the layout
committed in `layout/` (issue #22), checked against the schematic sources
committed in `design/` (issue #21), plus the `klt erc` supply reads
klayout-tools' T1 item 11 grades (issue #124 for the array core; issue #946
for the assembled macro, the one the signoff manifest cites). `layout/README.md`
already quoted these numbers in prose; this directory is the committed,
provenance-carrying artifact those numbers cite, per issue #23's
acceptance criteria ("All three reports committed under `layout/` ... each
carrying provenance (klt version, deck/PDK content hash, design revision)
sufficient to detect staleness").

Regenerate everything here with `./layout/reports/generate.sh` (from the
repo root). It re-runs `klt drc`/`klt extract`/`klt lvs`/`klt erc` against
whatever `layout/*.gds` and `design/netlist/*.spice` are currently checked
out and overwrites the files below in place. `./layout/reports/generate.sh
--column-path` regenerates only the column-path reports (~2 min), and adding
`--native` also runs them against the PDK's native DRC deck (~3 min more);
`./layout/reports/generate.sh --erc` regenerates only step 5
([`erc-array-supply.json`](erc-array-supply.json), ~15 s under the pinned
`klayout-tools==0.8.0`); `./layout/reports/generate.sh --macro` regenerates only
[`drc-macro.json`](drc-macro.json), [`extract-macro.json`](extract-macro.json),
[`lvs-macro.json`](lvs-macro.json) and
[`erc-macro-supply.json`](erc-macro-supply.json) (~5 min; DRC and extract run the
host `klt`, the LVS runs the released klt pinned in
`layout/macro/klt-version`, and the supply ERC runs the `0.8.0` pin -- see "The
macro LVS pair" and "Item 11" below); `./layout/reports/generate.sh --macro-erc`
regenerates only `erc-macro-supply.json` (~15 s); `./layout/reports/generate.sh
--array64` regenerates only the 64 x 128 array trio (~1 h, dominated by
`klt extract` on 8,192 bitcells under the pinned engine -- `timing.total_seconds`
in the committed extract report is 3,629 s for that stage alone; see "The
64 x 128 array trio" below for the pin). Every
report it writes goes through one scrub-and-lint path -- see "Provenance
hygiene: one scrub path" below -- and that path refuses to write a report
carrying a host-absolute path, so a run that would leak one fails rather than
committing it.

`./layout/reports/generate.sh --macro --native` runs the `--macro` block and
then also checks the assembled macro with the pinned gf180mcuD tree's own
DRC deck (~40 s more), writing
[`drc-native-macro.json`](drc-native-macro.json); it needs the pinned PDK
install that `sim/lib/pdk_env.sh` resolves. See "The macro against the PDK's
native DRC deck" below.

[`fill-area-macro.json`](fill-area-macro.json) is not minted by `generate.sh`.
`uv run --with klayout==0.30.12 python3 layout/reports/fill_area.py --output
layout/reports/fill-area-macro.json` re-measures it (a few seconds, read-only
on the committed macro GDS; no PDK, no `klt`), and `--check
layout/reports/fill-area-macro.json` in place of `--output` exits 1 unless the
committed file is what a fresh run writes. It supports the fill decision in
[`spec/density-fill-decision.md`](../../spec/density-fill-decision.md); see
"Fill area inside the macro footprint" below.

## Results

Each row is one layout and the reports on it. Every DRC report in this table is
`clean` on klt's curated deck, and every LVS report is `match` with 0 errors.

| Layout | Devices / nets / pins | DRC | Extraction | LVS | `generate.sh` flag |
|---|---|---|---|---|---|
| **Macro**, `macro/sram_256x32.gds` | 53,628 / 18,247 / 109 | [DRC](drc-macro.json) | [extract](extract-macro.json) | [LVS](lvs-macro.json) | `--macro` |
| Bitcell | 6 / 7 / 7 | [DRC](drc-bitcell.json) | [extract](extract-bitcell.json) | [LVS](lvs-bitcell.json) | none (full run) |
| 64 x 128 array | 49,152 / 16,706 / 322 | [DRC](drc-array-64x128.json) | [extract](extract-array-64x128.json) | [LVS](lvs-array-64x128.json) | `--array64` |
| 256 x 32 array, not in the macro | 49,152 / 16,706 / 322 | [DRC](drc-array.json) | [extract](extract-array.json) | [LVS](lvs-array.json) | none (full run) |
| `precharge_slice` | 12 / 14 / 14 | [DRC](drc-column-precharge-slice.json) | [extract](extract-column-precharge-slice.json) | [LVS](lvs-column-precharge-slice.json) | `--column-path` |
| `io_slice` | 99 / 59 / 26 | [DRC](drc-column-io-slice.json) | [extract](extract-column-io-slice.json) | [LVS](lvs-column-io-slice.json) | `--column-path` |
| `column_band`, 32 slices side by side | | [DRC](drc-column-band.json) | | | `--column-path` |
| 64 x 128 array with both column bands, a scratch layout | | [DRC](drc-column-abut.json) | | | `--column-path` |
| `row_path` | 528 / 279 / 79 | [DRC](drc-row-path.json) | [extract](extract-row-path.json) | [LVS](lvs-row-path.json) | `--row-path` |
| `sram_ctrl` | 356 / 171 / 34 | [DRC](drc-sram-ctrl.json) | [extract](extract-sram-ctrl.json) | [LVS](lvs-sram-ctrl.json) | `--control` |
| `col_decode` | 40 / 27 / 15 | [DRC](drc-col-decode.json) | [extract](extract-col-decode.json) | [LVS](lvs-col-decode.json) | `--control` |

- **The macro LVS compares 4,476 devices, not 53,628.** The bitcells are black
  boxes in it ("The macro LVS pair" below).
- **The warnings in the LVS reports are disclosures, not mismatches.** They say
  that the reference was flattened, that pins or nets were anchored, or that a
  device class is absent on both sides.
- **The array and macro extractions leave out `devices[]` and `nets[]`**, which
  are about 18 MB per array.
- **Each report's `provenance` names the klt build and the hash of its input.**
  Every DRC and extraction report here matches the committed GDS, except the
  scratch layout, which is not committed. Three LVS reports hash a scratch
  extraction instead of the GDS: the bitcell and the two arrays. The LVS reports
  of `row_path`, `col_decode` and `precharge_slice` name an earlier netlist hash.
  Only the path comments in those netlists have changed since.

The other reports:

| Report | What it checks | Result |
|---|---|---|
| [`erc-macro-supply.json`](erc-macro-supply.json) | Macro supplies, for T1 item 11 | `erc_status: clean` ("Item 11" below) |
| [`erc-array-supply.json`](erc-array-supply.json) | 256 x 32 array supplies | `erc_status: clean` ("Item 11" below) |
| [`drc-native-macro.json`](drc-native-macro.json) | Macro on the PDK's own deck | 8 violations, all die-level density minimums ("The macro against the PDK's native DRC deck" below) |
| [`drc-native-column-precharge-slice.json`](drc-native-column-precharge-slice.json) | `precharge_slice` on an earlier PDK revision's deck | `clean` |
| [`drc-native-column-io-slice.json`](drc-native-column-io-slice.json), [`drc-native-column-abut.json`](drc-native-column-abut.json) | `io_slice` and the scratch layout on that earlier deck | `clean`, but **on the layout before #869** ("Freshness note" below). `drc-native-macro.json` covers the current slices as placed in the macro |
| [`drc-foundry-bitcell.json`](drc-foundry-bitcell.json) | The foundry's 64 x 8 SRAM macro on klt's curated deck | 2,010 violations, none a real defect ([`sram-rule-survey.md`](sram-rule-survey.md), "B.1"). `generate.sh` does not produce it |
| [`fill-area-macro.json`](fill-area-macro.json) | Room for dummy fill in the macro | An estimate, not a DRC result ("Fill area inside the macro footprint" below) |

## Item 3 (DRC clean): what this does and does not cover

"DRC clean" in the `drc-*.json` reports means clean against klt's own curated
deck, not the foundry's. On the macro, that deck checked 51 rules, found 77
inapplicable, approximated 4 and named 744 it does not model, the
`SramCore`-marker rules among them. Each report's `coverage` block has its own
list. Older klt builds grouped the unmodeled rules, so their counts are lower
(97 in klt 0.8.0).

The `drc-native-*.json` reports use the PDK's own deck instead. The bitcell and
the 256 x 32 array were also run on it by hand, with no committed report
([`sram-rule-survey.md`](sram-rule-survey.md), "B.2" and "B.4").

## The macro against the PDK's native DRC deck (issue #849)

[`drc-native-macro.json`](drc-native-macro.json) checks the committed macro with
gf180mcu's own KLayout deck at the PDK pin. **No geometry rule reports anything.**
It has 8 violations, each a density minimum meant for a whole die (`DCF.1b`,
`PL.8`, `M1.4` to `M5.4`, `MT.3`), because the macro ships without fill. The
deck's log measures 10.63 % COMP, 8.67 % Poly2, 21.33 % Metal1, 14.40 % Metal2,
2.30 % Metal3, and no Metal4 or Metal5.
[`spec/density-fill-decision.md`](../../spec/density-fill-decision.md) gives each
minimum and leaves density to the chip integrator.

- **Rules run.** All 771 categories the deck declares for this macro: 763 that it
  declares on an empty layout, and the 8 density rules, which it declares only
  when they fail. `generate.sh` refuses any other count. Derive
  `NATIVE_MACRO_RULE_CATEGORIES` again when the PDK pin moves or a density rule
  starts or stops failing.
- **SRAM rules.** The deck's 14 `S.*` variants apply only under the `SramCore`
  (108/5) marker. The macro draws none, so every rule applies at its normal
  threshold. `generate.sh` stops if the marker appears.
- **The deck hashes are partial.** They cover `gf180mcu.drc` and the five files it
  requires, not the 41 rule decks it loads by directory. Only the PDK revision in
  the report's `deck` field pins those
  ([klayout-tools#10169](https://github.com/2AMLogic/klayout-tools/issues/10169)).
- **Not claimed:** anything about a filled macro or a finished chip.

`./layout/reports/generate.sh --macro --native` regenerates it, about 40 s after
the `--macro` run. To check its hashes without running the deck:

```bash
source sim/lib/pdk_env.sh
uvx --from klayout-tools==0.10.1 --with klayout==0.30.12 klt drc --check \
    layout/reports/drc-native-macro.json --engine klayout \
    --deck-file "$GF180_VARIANT_DIR/libs.tech/klayout/tech/drc/gf180mcu.drc"
```

All three lines should read `[OK]`. The pinned 0.8.0 reports the deck as drifted
here, because it ignores `--deck-file`.

`--column-path --native` does not run at the current PDK pin, which has no
`run_drc.py` ([#1430](https://github.com/2AMLogic/gf180-sram/issues/1430)).

## Fill area inside the macro footprint (issue #861)

[`spec/density-fill-decision.md`](../../spec/density-fill-decision.md)
leaves global density closure to the chip integrator and states what the
macro leaves available to them. The numbers come from
[`fill_area.py`](fill_area.py), recorded in
[`fill-area-macro.json`](fill-area-macro.json), which binds the committed
GDS's sha256 (`ac091fa9...`, the digest `drc-native-macro.json` records):
**a geometric estimate, not a demonstrated density**. No fill was placed and
no DRC was run.

Inside the macro's bounding box (676.53 x 611.625 um) the script takes, for
each layer the density deck counts, the drawn coverage and the area left
after subtracting what the pinned PDK's fill scripts keep clear:
`fill_comp.rb`, `fill_poly2.rb` and `fill_metal.rb` under
`libs.tech/klayout/tech/scripts`, each term named in the JSON with the
script's own variable and value.

| Layer | Drawn | Eligible, same-layer spacing only | Eligible, every keep-out of the script |
|---|---|---|---|
| `COMP` | 10.63 % | 35.89 % | 34.74 % |
| `Poly2` | 8.67 % | 35.25 % | 10.85 % |
| `Metal1` | 21.33 % | 37.13 % | 11.90 % |
| `Metal2` | 14.39 % | 13.73 % | 9.81 % |
| `Metal3` | 2.31 % | 84.01 % | 10.58 % |
| `Metal4` | 0 % | 100 % | 84.01 % |
| `Metal5` | 0 % | 100 % | 100 % |

- **Same-layer spacing only** clears the layer's own shapes grown by the
  script's same-layer spacing (`COMP` 3.5 um, `Poly2` 5 um, each metal 2 um)
  and nothing else: an upper bound.
- **Every keep-out of the script** also clears, for a metal, the metals below
  and above it; for `COMP` and `Poly2`, the other layer, the wells as rings
  and the marker layers.

Not applied: the scripts' 26 um scribe-line margin, a die-edge margin that
does not belong to the macro's boundary, and `fill_comp.rb`'s tile-border
term. Not modelled: the fill pattern's pitch and cell size, whether an
eligible region is wide enough for a whole fill cell, and DRC on fill shapes.

Two facts an integrator needs beside the areas. The macro draws none of the
ten marker, fuse and pad layers those scripts clear wherever drawn, and the
scripts read no cell boundary and no block layer: a chip-level run of them
does not stay out of the macro's footprint. And the drawn coverage the script
measures agrees with the deck's own log lines above to within 0.01 percentage
points, so the two records agree on what the macro draws.

Freshness. `fill_area.py --check layout/reports/fill-area-macro.json` exits 1
unless the committed file is what a fresh run writes, and
`scripts/ci/test_fill_area.py` runs that check in CI, so the JSON cannot go
stale against the GDS or the PDK pin (`pdk.pin` in the JSON is
`sim/lib/pdk_pin.txt`). When either moves, re-measure with the `--output`
command above and commit the result. With the pinned PDK installed, the same
test also asserts every spacing the script assumes against the fill scripts'
own values.

## Item 4 (LVS clean): the macro, with the bitcell compared on its own

T1 item 4 cites [`lvs-macro.json`](lvs-macro.json) (since #946): the committed
macro GDS against `design/netlist/sram_256x32.spice`, `status: match`. That
compare keeps the bitcell as a black box, so
[`lvs-bitcell.json`](lvs-bitcell.json) covers the inside of the cell: 6/6
devices, 7/7 nets, 0 mismatches, with no rewrite of the reference (see
`layout/README.md` "Known tool gaps" #1 for the bulk-net history). "The macro
LVS pair" below says what each rests on. `lvs-array.json` and
`lvs-array-64x128.json` also match, but no T1 item cites them.

## The 64 x 128 array trio (issue #327): what the LVS input binds to

`drc-array-64x128.json`, `extract-array-64x128.json` and
`lvs-array-64x128.json` are minted by `generate.sh --array64` under the
pinned released `klayout-tools==0.8.0` with `klayout==0.30.12` -- the engine
pinned on both sides (layout/README.md "Reproducing and re-checking"), never
the host `klt` (signoff/README.md). The trio carries the pinned release's report shapes:
`schema_version` 3 (DRC), 4 (extract) and 2 (LVS). The DRC and extract
reports pin the committed GDS directly via `provenance.input.content_hash`;
the extract report's `devices[]`/`nets[]` bulk arrays are omitted exactly as
`extract-array.json`'s are (same 8,192-bitcell array size either way).

The LVS report's layout input is **the scratch extracted netlist** the script
writes into its temp dir, not the committed GDS:
`provenance.input.content_hash` and `environment.layout_sha256` hash that
scratch netlist, `environment.extracted_netlist` is `null`, and the report's
own `_note` says so -- nothing in `lvs-array-64x128.json` binds it to
`layout/sram_64x128/sram_64x128_array.gds`. That is the same structural gap
issue #285 recorded against `lvs-array.json`, reproduced here by construction;
#285 is closed as superseded by the macro LVS (see "Array-level LVS" below).
Read the trio as: DRC and extraction pin the committed GDS; the LVS proves the
*extract of it* matches `design/netlist/sram_64x128_array.spice` topology under
the disclosed `flatten_reference` option -- not GDS-fresh LVS evidence beyond
that.

## Item 11 (power delivery, structural): the macro supply read, and the array read before it

klayout-tools' T1 item 11 ("Power delivery (structural)", added 2026-09-17,
klayout-tools#2025) grades a `klt erc` supply read. Since issue #946
(2026-12-22, `spec/t1-verdict-scope-decision.md`) item 11 of
`signoff/block-manifest.json` cites the assembled macro's supply read,
[`erc-macro-supply.json`](erc-macro-supply.json), beside `lvs-macro.json`.
Until then it cited `erc-array-supply.json` beside `lvs-array.json`: both
stay committed, and their reading is kept below as dated evidence the
manifest no longer cites.

### The macro supply read (`erc-macro-supply.json`, cited since #946)

A `klt erc` supply-spec run over the committed macro GDS
(`layout/macro/sram_256x32.gds`) against the committed spec
`layout/macro/erc-supply-spec.json`, minted by `generate.sh --macro-erc`
(~15 s; `--macro` and the full run end with it) with step 5's discipline:
the pinned released klt in `signoff/klt-version`, `--findings-only
--omit-antenna-tables`, verbatim tool output, then
`scripts/ci/coverage_contract.py`. Read from the committed report:

- `erc_status: clean`, `erc_finding_count: 0`; `nets[]` has `VDD` and `VSS`
  each at `matched_islands: 1` (`expected_islands: 1`).
- `erc_coverage` (scope `connectivity`) has `checked: 17437` -- 17,431
  `erc.floating_gate`, `erc.missing_tie` for each of the four declared ties
  (`nwell_tie`, `substrate_tie`, `substrate_rows`, `substrate_periphery`)
  and `erc.net_connectivity` for VDD and VSS -- with `skipped: []`,
  `inapplicable: []` and `layers_in_stream_without_declaration: []`.
  `checked_by_well_assertion` names the three substrate ties, whose regions
  are the spec's assertion, not drawn wells, and `well_assertion_coverage`
  reports `uncovered_tap_fraction: 0.899376` for `substrate_periphery` and
  `0.564217` for `substrate_rows`.
- `status: not_checked` is the antenna half's rollup, as in the array
  report below, not the supply verdict (`findings_only: true`,
  `antenna_tables_omitted: true`, `gate_count: 17431`).
- `provenance.klt_version` is `0.8.0` (`klayout_version: 0.30.14`).
  `provenance.input.content_hash` is the committed macro GDS's sha256
  (`sha256:ac091fa9...`, the hash `drc-macro.json` and `lvs-macro.json`
  record), and `provenance.spec.content_hash` (`sha256:6f46a8d5...`) is the
  committed spec's.

What each tie proves, what the asserted boxes leave uncovered and the
negative controls run on scratch copies of the GDS are read out in
`signoff/README.md` row 11 and `layout/README.md` "The macro"; they are not
repeated here.

### The array supply read (`erc-array-supply.json`, cited until #946)

`erc-array-supply.json` is the `klt erc` supply read of the 256 x 32 array
core, which item 11 cited until #946. No signoff item cites it now.
`generate.sh --erc` mints it at the `signoff/klt-version` pin from
`layout/sram_256x32/erc-supply-spec.json`, whose `_comment` explains each
layer, via and tie.

- **Result:** `erc_status: clean`, `erc_finding_count: 0`. `VDD` and `VSS` each
  resolve to one island, which the two `Metal3` straps provide: without them
  the array would have 32 per-column islands. `erc.missing_tie` is checked for
  `nwell_tie` and `substrate_tie`, with no findings. `lvs-array.json` pairs both
  supplies in `net_correspondence`.
- **Antenna is not graded:** that is why `status` reads `not_checked`. The run
  passes no `--pdk`, because the pinned klt 0.8.0 has no gf180mcu antenna
  limits. klt 0.10.1 has them.
- **Limits:** `nets[].roles` is not declared, so a severed supply piece with no
  label is not seen. `substrate_tie` rests on `well_boxes` the spec asserts
  (gf180mcu draws no p-well), and `well_assertion_coverage` gives
  `uncovered_tap_fraction: 0.418803` for it. All of that uncovered Comp lies
  inside `Nwell`, which `nwell_tie` covers.
- **The checks can fail on this layout:** declaring a net that has no label
  (`VDX`, issue #124) fires `erc.unconnected_net`. Changing `ties[0].net` from
  `VDD` to `VSS` (issue #159, klt 0.6.0) gives exit 3 and 256
  `erc.missing_tie` findings on `nwell_tie`, one per row, and no others.
  `substrate_tie` has no negative control on the array. The macro's
  `substrate_rows` and `substrate_periphery` ties do (`signoff/README.md` row 11).

Two related files are kept: the klt 0.6.0 report this one replaced, in
[`pre-issue-635/`](pre-issue-635/README.md), and the full 30 MB report with every
per-gate row, in the fleet artifact store under
[`erc-array-full.manifest.json`](erc-array-full.manifest.json). On a host
admitted to the artifact broker (`$KLT_ARTIFACT_BROKER`), fetch and verify it with:

```sh
uvx --from "klayout-tools==$(cat signoff/klt-version)" klt artifact get \
    layout/reports/erc-array-full.manifest.json#layout/reports/erc-array-full.json \
    -o /tmp/erc-array-full.json
```

## The macro LVS pair (issue #247): what it compares, and what it rests on

`extract-macro.json` is a flat extraction of the committed macro -- every
transistor, bitcells included -- and `provenance.input.content_hash` is the
committed GDS's own (`sha256:ac091fa9...`, the hash `drc-macro.json` records).
Its 53,628 devices are 8,192 x 6 bitcell transistors plus 4,476 in the periphery.

`lvs-macro.json` compares the committed macro -- `layout/macro/sram_256x32.gds`
as it is, no scratch copy -- against `design/netlist/sram_256x32.spice` and
reports `status: match`, 0 errors. Its `environment.layout_sha256` and
`provenance.input.content_hash` are that GDS's digest, the same one
`extract-macro.json` and `drc-macro.json` record: all three macro reports
now bind the committed file. A flat compare of this macro reaches no
verdict: its 8,192 identical bitcells cannot be told apart by their
neighbourhood, and KLayout's comparer was still backtracking after about 100
minutes of CPU (klayout-tools#5310, #5322). So the request keeps the bitcell
hierarchical on both sides and compares the macro around it, one `klt lvs`
request a verdict -- extraction, net pairing and compare in one process, the
layout extracted once (issue #665):

- **Layout side**: `layout.abstract_cells: ["sram_bitcell_6t"]`. The 8,192
  instances become black boxes with five pins each. The array generator
  suppresses the bitcell's pin texts (layout/README.md "The array"), and a
  black box's pins come only from labels, so the request declares the five --
  `layout.abstract_cell_pins: {"sram_bitcell_6t": {"BL": [[34, 10, 350, 2700]],
  ...}}` -- at the cell-local positions `layout/macro/lvs_inputs.py` reads from
  the labelled standalone bitcell, `layout/bitcell/sram_bitcell_6t.gds`, after
  asserting that cell's drawing identical, layer for layer, to the leaf inside
  the macro. klt draws the declared texts in memory: the file on disk is the
  one hashed. What is left at the top is the periphery: 4,476 devices, all
  compared (`W` and `L`; `AS`/`AD`/`PS`/`PD` are secondary and not compared),
  `body_verification: verified` on every one of them.
- **Reference side**: `options.flatten_reference: ["sram_bitcell_6t"]`, the
  keep-list. Every other subcircuit is flattened, as the periphery blocks are
  drawn flat; the bitcell stays a pin-only stub named after the GDS cell, and
  its pins are paired by name. The stub is the committed netlist with
  `.subckt bitcell_6t` replaced by `.subckt sram_bitcell_6t BL BLB WL VDD VSS`
  at its 8,192 calls, every other byte kept (`lvs_inputs.py`).
- **What that covers**: all 4,476 peripheral transistors, all 1,863 top-level
  nets, the 109 boundary pins, and the five connections of every bitcell
  instance. The leaf's own six transistors are `lvs-bitcell.json`'s 6/6, and
  the leaf inside the macro is asserted identical, drawing layer for drawing
  layer, to the standalone bitcell that report compares -- so every one of
  the 53,628 transistors in `extract-macro.json` is accounted for. No bitcell
  instance is inspected individually: all 8,192 are one GDS cell by
  construction.
- **The anchors**: the 109 pins are anchored by name
  (`options.anchor_top_level_pins`; `top_level_pin_anchoring` reports 109
  anchored), so a reversed bus cannot compare clean. The rest of the
  schematic's top subcircuit -- the wordlines, the bit-lines and the control
  nets -- is paired by klt itself inside the compare
  (`options.derive_net_anchors`, klayout-tools#9146): a joint connectivity
  refinement of the two prepared circuits asserts every pair that is unique on
  both sides, as `hints.same_nets` would, without a caller having to name the
  nets of an extraction before it exists. The report's `derived_net_anchors`
  block records 1,754 pairs in 37 rounds, 109 more skipped because the pin
  anchors already named them, and no class left ambiguous or one-sided:
  1,754 + 109 = the 1,863 nets of the top subcircuit, every one asserted. The
  layout half of a pair is an anonymous `$<id>` name of this one extraction;
  the pairs are derived afresh on every run and never stated by the caller.
  Each is a hard assertion: a pair the two nets contradict is refused and
  reported, so the anchors cannot turn a broken layout into a match.

The compare demonstrably fails. `layout/verify.sh` step 12 cuts a 100 nm gap
across the top-level `Metal2` stub that carries `CLK` to the bottom edge, on a
fresh copy of the committed GDS, and runs the same request on that copy: the
two requests differ only in their layout path. `status: mismatch`, exit 3,
four errors -- the `CLK` pin anchor refused (`hints.rejected` with
`details.anchored_top_level_pin: "CLK"`), the isolated fragment behind the cut
(`net.unmatched`), and the two transistors of the first clock-buffer inverter
(`device.unmatched`). The refinement keeps 1,754 pairs on the cut layout too
(klayout-tools#9179's tear tolerance; before it a cut left no pair asserted
and the compare reached no verdict in an hour), so the negative control
finishes in the same ~20 s as the intact compare.

`layout/macro/lvs.sh` owns both compares and checks what each verdict rests
on, not just its status (`lvs_verdict.py`): 4,476 devices and 109 pins a
side, the committed GDS's sha256 as the intact report's layout hash, pairs
actually derived, and exactly one extraction per verdict, counted in the
`--progress` log.

Issue #835 moved the compare from that development commit to the released
package, and only after both controls passed on it (0.10.1, KLayout 0.30.14,
the engine that release expects): on the same requests the intact compare and
the cut gave the development build's verdicts, re-run the same day beside
them -- `status: match`, 0 errors, 4,476 devices, 109 pins, 1,754 pairs in 37
rounds, the committed GDS's sha256; then `mismatch`, exit 3, the `CLK` anchor
refused alone -- with the same 1,868 net correspondences and no
verdict-bearing field moved. All the release adds is `layout_structural_id` /
`reference_structural_id` on the `net` of each `net_correspondence` entry and
mismatch, and `environment.reference_netlist_closure`; two runs of the release
on 2026-12-21 gave byte-identical reports.

Two things bind more weakly than the rest of this directory, and are
disclosed rather than hidden:

- `lvs-macro.json`'s `environment.reference_sha256` is the scratch stub's, not
  the committed netlist's: the stub is rebuilt from
  `design/netlist/sram_256x32.spice` on every run and never committed. The
  report's `_note` says so and names the committed netlist's sha256.
- `lvs-macro.json` is minted with the released klt `0.10.1` pinned in
  `layout/macro/klt-version` (KLayout 0.30.14), which `lvs.sh` runs through
  `uvx` -- not the `0.8.0` pin the 64 x 128 trio and `erc-macro-supply.json`
  are minted under, and `drc-macro.json` and `extract-macro.json` were
  minted with the host's development build (`0.10.11.dev116+g72919b52fe22`,
  the one issue #869 re-minted both under). The request needs
  klayout-tools#9145 (`abstract_cell_pins`), #9146 (derived anchors), #9179
  (tear tolerance) and #9194 (`pin.open`); 0.10.1 is the first tagged release
  to carry them, and until it shipped the report was minted from a
  development commit ("The report before issue #835" below).
  `provenance.klt_reinstall_spec` names the exact package.

### Reproducing the macro LVS reports

From the repo root; `lvs.sh` resolves klt itself, at the released package
`layout/macro/klt-version` names and with the KLayout engine that release was
tested against:

```bash
./layout/macro/lvs.sh "$(mktemp -d)" --cut     # intact then cut, about a minute
./layout/reports/generate.sh --macro           # re-mints drc-macro, extract-macro, lvs-macro, erc-macro-supply
```

To re-verify the committed `lvs-macro.json` without comparing (cheap mode),
with the same klt `lvs.sh` selects:

```bash
uvx --from "klayout-tools==$(cat layout/macro/klt-version)" \
    --with klayout==0.30.14 klt lvs --check layout/reports/lvs-macro.json
```

This re-hashes the committed GDS (`[OK] environment.layout_sha256`) and the
deck; the reference side is `[UNVERIFIABLE]` (exit 4) because the stub lived
in the mint's scratch dir, so pass a regenerated one --
`--reference <WORKDIR>/macro-with-stub.spice`, after `uv run --with klayout
python3 layout/macro/lvs_inputs.py <WORKDIR>` -- and all three checks read
`[OK]`. Before issue #665 both sides were unverifiable.

### The report before issue #665

`lvs-macro.json` was first minted on 2026-12-06 (issue #247, commit
`5e6087fd`) by a different pipeline, unchanged on `main` through `bf915a72`:
a scratch copy of the GDS with the five bitcell pin texts restored, 459
`hints.same_nets` pairs that `layout/macro/lvs_hints.py` derived from a second,
standalone `klt extract` of that copy, and the intact pairs ported onto the
cut's own extraction by hand. Each compare extracted the layout twice, and
the report's `layout_sha256` (`f7e66869...`) was the scratch copy's, not the
committed file's. `git show bf915a72:layout/reports/lvs-macro.json` is that
report; it reproduces from its recorded source and tool revisions:

```bash
git worktree add /tmp/gf180-sram-pre665 bf915a72 && cd /tmp/gf180-sram-pre665
uv venv /tmp/klt-7f7de7a5
uv pip install --python /tmp/klt-7f7de7a5/bin/python \
    "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@7f7de7a5d7cba7c00277988609d18544999344f9" \
    klayout==0.30.13
PATH="/tmp/klt-7f7de7a5/bin:$PATH" ./layout/macro/lvs.sh "$(mktemp -d)" --cut
```

Verified 2026-12-15: both verdicts come back, and the intact report's
`environment.layout_sha256` is the historical one, `f7e66869...`.

### The report before issue #835

From issue #665 (commit `f0dcfd5a`) the verdict was minted from a development
build, because no tagged release carried the request's features yet
(klayout-tools#9927): the commit `layout/macro/klt-revision` still names,
`2a47560fb31d` (`0.10.1.dev779+g2a47560fb31d`, KLayout 0.30.13), whose merge
base with `v0.10.1` is that commit itself. `git show
8bb55827:layout/reports/lvs-macro.json` is that report, unchanged on `main`
from `f0dcfd5a` to `8bb55827`. It reproduces on the request
`layout/macro/lvs_inputs.py` builds (`uv run --with klayout python3
layout/macro/lvs_inputs.py <WORKDIR>` first), from that development build:

```bash
uvx --from "git+https://github.com/2AMLogic/klayout-tools@$(cat layout/macro/klt-revision)" \
    --with klayout==0.30.13 klt lvs <WORKDIR>/lvs-macro-request.json --progress --format json
```

Verified 2026-12-21: on the same request the development build answers
`status: match` with the same counts, pairs and layout hash as the released
package, and its report equals the pre-#835 one on every field but `_note`;
run the same way on `lvs-macro-cut-request.json`, it answers `mismatch`, exit
3, the `CLK` anchor refused. `klt-revision` is kept for this command only; the
entry point reads `klt-version`.

Not claimed: timing, parasitics, wordline RC, power, or anything physical
about the block-to-block wiring beyond its connectivity.

Issue #665 replaced the caller-generated pairs with klt's native anchors; the
operator's decision reversing the earlier choice is recorded on that issue.

## Array-level LVS (`lvs-array.json`)

The 256 x 32 array core matches its netlist: 49,152/49,152 devices,
16,706/16,706 nets and all 322 pins. The extracted side is flat, so the request
sets `options.flatten_reference: true` to flatten the reference as well
(klayout-tools#1085, adopted in #112). The only `mismatches[]` entry is the
`severity: warning` `topology.flattened` note that discloses this.

The layout input is a scratch extracted netlist, so nothing in the report binds
it to the committed array GDS. #285 asked for that binding. The operator closed
it on 2026-12-24 as superseded by the macro LVS (#946): this report is dated
evidence that no T1 item cites. The same flat compare does not finish at macro
scale; "The macro LVS pair" above describes the route used there.

## Provenance hygiene: one scrub path

Every report `generate.sh` writes is written by exactly one piece of code --
[`commit_report.py`](commit_report.py), called from `generate.sh` as
`commit_report <raw-json> <out-json> [--set F=V] [--set-format F=TEMPLATE]
[--drop F] [--print FMT]`. There is no second path, and that is the point.
The one report in this directory *outside* that path is
`drc-foundry-bitcell.json`, hand-maintained separately because it checks the
foundry's macro rather than this repo's own layout -- see the table above and
"The CI half, and what is grandfathered" below. For everything
`generate.sh` mints, `commit_report.py` does three things to every report, in
order:

1. **Drop, then rewrite the retained fields.** Each `--drop`ped top-level
   field leaves the document *first* -- the 256 × 32 array, 64 × 128 array and
   macro extractions all drop `devices` and `nets`, roughly 18 MB of unabridged
   extraction JSON for the 256 × 32 array -- so the rewrite never walks a
   bulk array only to throw it away (issue #651). The generating
   checkout's root (`$ROOT`) and the run's scratch directory (`$WORK`) are
   then stripped out of *every string in every field that remains* -- any
   nesting depth, any field, including fields `klt` has not invented yet.
   A `$ROOT`-rooted path becomes its repo-relative form
   (`layout/periphery/row/row_path.gds`); a `$WORK`-rooted path collapses to
   its basename (`row_path.spice`), because the scratch directory does not
   survive the run and `netlist_sha256` / `provenance.input.content_hash` are
   what actually pin that file's content. **No field is named anywhere in the
   script**, so no field can be left off a list.
2. **Check, with the tool's own linter.** The rewritten report is handed to
   `klt env-provenance lint-envelope` *before* it is moved into place. A report
   that still holds any absolute path is **not written** -- the run fails, with
   the offending field named. Two fields are deliberate prose rather than paths
   and are set explicitly with `--set`: the scratch abutted composite's `file`
   (`drc-column-abut.json`, `drc-native-column-abut.json`) and the PDK-native
   `deck` (`drc-native-column-*.json`, `drc-native-macro.json`). A third
   form, `--set-format
   F=TEMPLATE`, sets a field from a `str.format` template over the report's
   other top-level fields -- applied after `--drop`, the rewrite and `--set`,
   the same template `--print` applies -- so the array reports' `_note`s cite
   the report's own `{device_count}`/`{net_count}` instead of hand-copied
   numbers (issue #371), and `drc-native-macro.json`'s its own
   `{violation_count}` and `{coverage_assertion[observed]}`. If `--set` and `--set-format` target the same field,
   `--set-format` wins. The stages therefore run `--drop`, rewrite, `--set`,
   `--set-format`: a dropped field is gone before any later stage can see it,
   and a `--set` value is written after the rewrite, unscrubbed.
3. **Re-dump** with `indent=2` and a trailing newline, then print the status
   line (`--print` is a `str.format` template over the report's top-level
   fields).

Before issue #340 this was ten inline `python3 -c` blocks in `generate.sh`,
each with its own hand-picked list of fields to rewrite. The lists drifted, as
hand-maintained lists do, and the three reports named in the baseline below are
what that drift left behind. `python3 layout/reports/test_commit_report.py`
asserts the two properties that matter: that the rewrite reaches fields nobody
listed, and that the guard refuses to commit a leak.

This implements issue #109's ratified rule -- repo-relative paths in committed
evidence, and existing records never rewritten retroactively -- with one
implementation instead of one per block.

### The CI half, and what is grandfathered

[`scripts/ci/check-provenance-hygiene.sh`](../../scripts/ci/check-provenance-hygiene.sh)
runs `klt env-provenance scan` over the tracked JSON reports under
`layout/reports/` and `views/reports/` on every PR (the `provenance-hygiene`
job, on the same pinned `klayout-tools==0.8.0` as the `signoff` job).

It asks a **narrower** question than the mint-time guard above: `scan` reports
home-directory-shaped paths ("does this record name a person"), while
`lint-envelope` reports *any* absolute path ("does every reference still
resolve on another checkout"). Mint time can afford the stricter question
because nothing is grandfathered there -- the report does not exist yet. PR
time cannot, because three reports were already leaking when the check landed
and #109 forbids rewriting them:

| Report | Field | Why it is still there |
|---|---|---|
| `drc-foundry-bitcell.json` | `file` | The foundry's own macro GDS, read from the generating host's PDK install (`~/.volare`). Not produced by `generate.sh` at all -- it checks the foundry macro, not this repo's layout -- so no generator change covers it. |
| `extract-array.json` | `file` | Minted by issue #128 from an agent worktree, before `klt` emitted a repo-relative `file` and before the #109 rule existed. |
| `extract-bitcell.json` | `file` | Same vintage, same cause. |

Those three are named in
[`scripts/ci/provenance-leak-baseline.txt`](../../scripts/ci/provenance-leak-baseline.txt)
and **printed on every run, pass or fail**, so a green build still shows that
three known leaks exist rather than hiding them in a narrowed glob. Anything
not in that file fails the build; a baseline entry that no longer matches a
real finding *also* fails it, so the list cannot rot into a blanket exemption.
Whether to re-mint the three is an operator call, not a cleanup -- and when it
is made, the fix is to re-run `generate.sh` for the two `extract-*` reports
(it does not produce the foundry one) and delete the corresponding baseline
lines.

Two more absolute paths survive in committed reports that `scan` does not
flag, because they name no user: `lvs-array.json`'s `layout` and
`lvs-bitcell.json`'s `layout`/`reference` hold `/tmp/tmp.<random>/...` scratch
paths from the run that minted them. `commit_report` collapses those today
(they are `$WORK`-rooted), so the next legitimate re-mint clears them; they are
left as-is here for the same append-only reason.

## Freshness note: snapshot, not append-only

Unlike `sim/*/records/` (append-only per `sim/README.md`), the files in this
directory are **overwritten in place** by every `generate.sh` run. That is
deliberate: DRC/LVS signoff is a property of "the layout as it stands
today," not a PVT measurement series where every historical result stays
relevant -- there is exactly one current answer to "is the committed layout
DRC-clean and LVS-matched," and re-running `generate.sh` after any
`design/`/`layout/` change is how a caller re-establishes it. Git history
(`git log -- layout/reports/`) is the append-only trail here, not a
directory-naming convention.

**Re-minted for #869** (the latch pull-ups moved to `wl_en`; `io_slice.gds`,
`column_band.gds`, `sram_ctrl.gds` and `layout/macro/sram_256x32.gds`
regenerated): `drc-column-io-slice`, `extract-column-io-slice`,
`lvs-column-io-slice`, `drc-column-band`, `drc-column-abut`, `drc-sram-ctrl`,
`extract-sram-ctrl`, `lvs-sram-ctrl`, `drc-macro`, `extract-macro`,
`lvs-macro` and `drc-native-macro`, each `clean` / `match` as before, the
macro's native deck reporting the same eight rules as the committed report.
The reports of every cell whose GDS did not change are left as committed.
**Not re-minted: `drc-native-column-io-slice.json` and
`drc-native-column-abut.json`.** Their input hashes are those of the
pre-#869 files. `generate.sh --column-path --native` materializes its deck
with the PDK's `tech/drc/run_drc.py`, which the models-only gf180mcuD install
on the minting host does not ship, and the same deck through
`gf180mcu.drc` declares 538 rule categories, not the 640 those reports carry.
The curated-deck reports above are the re-minted evidence for those two
layouts.

## Stored evidence: what stays committed, what goes to the store (issue #262)

New run output goes to the fleet artifact store; git keeps a manifest and a
summary per run ([`../manifests/README.md`](../../manifests/README.md)). For
this directory the rule was asked to say which files it treats as raw run
output. The answer: none of the reports. Everything `generate.sh` commits
here is a reduced, graded record, and it stays committed.

| Output | Where it goes | Why |
|---|---|---|
| Every report `generate.sh` writes through [`commit_report.py`](commit_report.py): the `drc-*`, `lvs-*`, `extract-*` and `erc-*-supply` reports in the table above | Committed, re-minted in place | They are the evidence the T1 signoff grades: items 3, 4 and 11 cite the macro reports by path and content hash ([`../signoff/README.md`](../../signoff/README.md)), and CI's `klt signoff` job re-grades them from the committed bytes with no artifact broker. Each is already the reduced form of what the tool printed -- `commit_report.py` drops the bulk `devices[]`/`nets[]` arrays (~18 MB per array extraction) and scrubs every host path before anything is written ("Provenance hygiene" above). They are snapshots of the layout as it stands, meant to change on a re-mint ("Freshness note" above). |
| `fill-area-macro.json`, `drc-foundry-bitcell.json`, `pre-issue-635/` | Committed | Reduced or hand-maintained records not written by `generate.sh`: a geometric estimate, the foundry macro survey and a historical baseline. |
| The unabridged tool output a run leaves in its scratch directory: each report before `commit_report.py` reduces it (the `devices[]`/`nets[]` arrays, the full ERC tables), the scratch extracted netlists, the materialized native deck | Never committed; reproducible, and stored only where it must be kept | This is the flow's raw run output. `generate.sh` writes it under a `mktemp -d` tree that is removed on exit, so a re-run commits no raw bytes. The committed report keeps every count and the `netlist_sha256`/`content_hash` that pin what was dropped, and `generate.sh` reproduces the unabridged form from the committed GDS and the pinned deck. The one unabridged report kept on record is the ~30 MB array ERC, stored by hand and pinned by [`erc-array-full.manifest.json`](erc-array-full.manifest.json) ("Item 11" above); anything else that must be kept unabridged is stored the same way with [`../scripts/store_artifacts.py`](../../scripts/store_artifacts.py), never committed. |

CI enforces the split rather than trusting it. The `evidence-format` job's
raw-run-output check (check 2 of
[`../scripts/ci/check_evidence_format.py`](../../scripts/ci/check_evidence_format.py))
refuses a `klt sim` report, a `batch-*.json`, a `.log` or a `.raw` anywhere
under `layout/` unless its path is grandfathered in
[`../scripts/ci/raw-run-output-baseline.txt`](../../scripts/ci/raw-run-output-baseline.txt),
and no `layout/` path is: a run that tried to leave raw bytes here would
fail. The 8 MiB tracked-blob cap of
[`../scripts/ci/check-repo-hygiene.sh`](../../scripts/ci/check-repo-hygiene.sh)
bounds what an unabridged report could ever be.

## References

- `layout/README.md` -- the layout this directory verifies, its scope, and
  the "Known tool gaps" list this file cites.
- `design/README.md` -- the schematic/netlist sources these reports compare
  against.
- Issue #23 -- the acceptance criteria this directory satisfies (items 3, 4;
  item 7, post-layout PEX, is `sim/pex/`'s job, not this directory's -- see
  `sim/pex/README.md`).
- [`commit_report.py`](commit_report.py) -- the single scrub-and-lint path
  every report here is written by, and
  [`test_commit_report.py`](test_commit_report.py) its tests (issue #340).
- Issues #109 and #340 -- the provenance-hygiene rule these reports follow
  (#109 ratified it; #340 gave it one implementation and the CI guard
  described in "Provenance hygiene: one scrub path" above).
- Issue #262 and [`../../manifests/README.md`](../../manifests/README.md) -- the
  artifact store: which of this directory's outputs are committed graded
  records and which are stored raw run output ("Stored evidence" above).
