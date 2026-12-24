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
in the committed extract report is 3,629 s for that stage alone; see the trio's
row below for the pin). Every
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

## Results (DRC/LVS/extract rows as of `db3fa5c`, 2026-08-21; `erc-array-supply.json` added 2026-09-21, issue #124, re-minted verbatim under klt 0.8.0 in issue #635; column-path rows added 2026-10-18, issue #205; `drc-macro.json` added 2026-11-14, issue #326, re-minted 2026-12-22, issue #869; 64 x 128 trio added 2026-11-15, issue #327; macro LVS pair added 2026-12-06, issue #247, `lvs-macro.json` re-minted over the committed GDS with klt's native anchors 2026-12-15, issue #665; `drc-native-macro.json` added 2026-12-21, issue #849; `erc-macro-supply.json` added 2026-12-22, issue #946; `fill-area-macro.json` added 2026-12-22, issue #861)

| Report | Command | Result |
|---|---|---|
| `drc-bitcell.json` | `klt drc --deck gf180mcu layout/bitcell/sram_bitcell_6t.gds` | `status: clean`, 0 violations |
| `drc-array.json` | `klt drc --deck gf180mcu layout/sram_256x32/sram_256x32_array.gds` | `status: clean`, 0 violations |
| `extract-bitcell.json` | `klt extract --deck gf180mcu layout/bitcell/sram_bitcell_6t.gds` | 6 devices (4 nfet + 2 pfet), 7 nets |
| `lvs-bitcell.json` | `klt lvs` vs. `design/netlist/bitcell_6t.spice` | `status: match`, 0 mismatches, 6/6 devices, 7/7 nets |
| `extract-array.json` | `klt extract --deck gf180mcu layout/sram_256x32/sram_256x32_array.gds` | 49,152 devices (32,768 nfet + 16,384 pfet), 16,706 nets, 322 pins -- `devices[]`/`nets[]` omitted from the committed file (~18 MB unabridged; every other field, including counts and provenance, is kept in full) |
| `lvs-array.json` | `klt lvs` vs. `design/netlist/sram_256x32_array.spice` (`options.flatten_reference: true`, see below) | `status: match`, 49,152/49,152 devices, 16,706/16,706 nets, 322/322 pins matched -- the sole `mismatches[]` entry is a `severity: warning` `topology.flattened` disclosure, not a defect (see "Known gap: array-level LVS" below) |
| `drc-foundry-bitcell.json` | `klt drc --deck gf180mcu` vs. the foundry's own `gf180mcu_fd_ip_sram__sram64x8m8wm1.gds` | `status: violations`, 2010 violations, all `comp.enclosing.contact.1` -- **expected**, see `sram-rule-survey.md` (issue #8) |
| `erc-array-supply.json` | `klt erc layout/sram_256x32/sram_256x32_array.gds layout/sram_256x32/erc-supply-spec.json --findings-only --omit-antenna-tables --format json` (pinned klt 0.8.0; `generate.sh --erc`) | `erc_status: clean`, `erc_finding_count: 0` -- declared supplies VDD/VSS each resolve to exactly one electrical island (`matched_islands: 1`), both declared ties (`nwell_tie`, `substrate_tie`) are checked, none skipped, valid machine-readable `{id, reason}` coverage records throughout (no placeholder strings); `status: not_checked` is the antenna half's rollup, not the supply verdict; unabridged ~30 MB full run pinned in [`erc-array-full.manifest.json`](erc-array-full.manifest.json) and historical klt-0.6.0 baseline archived under [`pre-issue-635/`](pre-issue-635/README.md) (see "Item 11" below) |
| `drc-column-precharge-slice.json`, `drc-column-io-slice.json`, `drc-column-band.json` | `klt drc --deck gf180mcu` on `layout/periphery/column/{precharge_slice,io_slice,column_band}.gds` (issue #205) | `status: clean`, 0 violations each |
| `drc-column-abut.json` | `klt drc --deck gf180mcu` on the scratch composite `periphery/column/generate.py --abut` builds: the committed 64 x 128 array with `io_band` below and `precharge_band` above (the composite is not committed; `file` says so) | `status: clean`, 0 violations -- the bit-line seam and the first/last slice against the array's edges |
| `drc-native-column-precharge-slice.json`, `drc-native-column-io-slice.json`, `drc-native-column-abut.json` | `klt drc --engine klayout` with the PDK's native deck (`generate.sh --column-path --native`) | `status: clean`, 0 violations, `coverage_assertion` 640 expected = 640 observed rule categories |
| [`drc-native-macro.json`](drc-native-macro.json) | `klt drc --engine klayout --deck-file <gf180mcuD>/libs.tech/klayout/tech/drc/gf180mcu.drc` on `layout/macro/sram_256x32.gds`, top cell `sram_256x32`: the pinned tree's own deck, run as it ships, at the pinned `klt 0.8.0` with `klayout 0.30.12` (issue #849; `generate.sh --macro --native`) | `status: violations`, 8 violations, every one a global-density rule (`DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3`; one marker over the whole macro each) and not one a geometry rule; `coverage_assertion` 771 expected = 771 observed rule categories (the 763 the deck declares on an empty layout + the 8 density rules that fired). All 14 `S.*` SramCore variants run, on empty scope: the macro draws no 108/5 marker. See "The macro against the PDK's native DRC deck" below |
| [`fill-area-macro.json`](fill-area-macro.json) | `uv run --with klayout==0.30.12 python3 layout/reports/fill_area.py --output layout/reports/fill-area-macro.json` on `layout/macro/sram_256x32.gds`, top cell `sram_256x32`: read-only, no PDK and no `klt`; not a `klt` report, and not written through `commit_report.py` (issue #861; `scripts/ci/test_fill_area.py` re-measures and compares it in CI) | A geometric estimate, not a demonstrated density, for `spec/density-fill-decision.md`. Drawn coverage of the macro per layer the native deck's density rules count: `COMP` 10.63 %, `Poly2` 8.67 %, `Metal1` 21.33 %, `Metal2` 14.39 %, `Metal3` 2.31 %, `Metal4` and `Metal5` 0 %; and the bounding box less the pinned PDK fill scripts' keep-outs, under the same-layer spacing alone (`COMP` 35.89 %, `Poly2` 35.25 %, `Metal1` 37.13 %, `Metal2` 13.73 %, `Metal3` 84.01 %, `Metal4` and `Metal5` 100 % of the box eligible) and under every keep-out of the script (34.74 %, 10.85 %, 11.90 %, 9.81 %, 10.58 %, 84.01 %, 100 %). `provenance.input.content_hash` is the committed GDS's sha256 (`ac091fa9...`); `marker_layers_drawn` is empty. See "Fill area inside the macro footprint" below |
| `drc-row-path.json`, `extract-row-path.json`, `lvs-row-path.json` | `klt drc --deck gf180mcu`, `klt extract`, and `klt lvs` (inline extraction, `options.flatten_reference: true`) on `layout/periphery/row/row_path.gds` vs. `design/netlist/row_path.spice` (issue #204; `generate.sh --row-path`) | DRC `status: clean`, 0 violations; 528 devices (264 nfet + 264 pfet), 279 nets, 79 pins; LVS `status: match`, 528/528 devices, 279/279 nets, 79/79 pins, `mismatches[]` only the `topology.flattened` disclosure and the "no bjt" note. Strip only -- no physical-fit, parasitic or wordline-RC claim; PDK-native deck not run (not installed on the generating host) |
| `drc-sram-ctrl.json`, `extract-sram-ctrl.json`, `lvs-sram-ctrl.json`, `drc-col-decode.json`, `extract-col-decode.json`, `lvs-col-decode.json` | `klt drc --deck gf180mcu`, `klt extract`, and `klt lvs` (inline extraction, `options.flatten_reference: true`) on `layout/periphery/control/{sram_ctrl,col_decode}.gds` vs. `design/netlist/{sram_ctrl,col_decode}.spice` (issue #246; `generate.sh --control`) | DRC `status: clean`, 0 violations on both; `sram_ctrl` 356 devices, 171 nets, 35 pins and `col_decode` 40 devices, 27 nets, 15 pins, each LVS `status: match` with everything matched and `mismatches[]` only the `topology.flattened` disclosure and the "no bjt" note. Block level only -- no timing, delay-calibration, parasitic or physical-fit claim; PDK-native deck not run |
| [`drc-macro.json`](drc-macro.json) | `klt drc --deck gf180mcu --format json layout/macro/sram_256x32.gds` on the assembled macro, hierarchical top cell `sram_256x32` (issue #326; `generate.sh --macro`) | `status: clean`, 0 violations -- 51 rules checked on 11 layers, 77 inapplicable, 744 unmodeled, 4 approximated. Its extract and LVS counterparts are the next row. Last minted 2026-12-22 (issue #869) by the host's development build `klayout-tools 0.10.11.dev116+g72919b52fe22` with `klayout 0.30.14`, not a release, which enumerates the unmodeled rules at native-deck rule granularity; the 2026-11-14 mint under the pinned 0.8.0 read 63 inapplicable and 97 unmodeled. It carries `schema_version: 3` and an object-valued `file` where the older rows carry `schema_version: 1`/`2` and a string |
| [`extract-macro.json`](extract-macro.json), [`lvs-macro.json`](lvs-macro.json) | `klt extract --deck gf180mcu` on the committed `layout/macro/sram_256x32.gds`; `klt lvs` on that same committed GDS, compared as it is, vs. `design/netlist/sram_256x32.spice` with the bitcell abstracted (`layout.abstract_cells`, its five pins declared through `layout.abstract_cell_pins` from the labelled standalone bitcell), the reference flattened except its pin-only bitcell stub (`options.flatten_reference: ["sram_bitcell_6t"]`), the 109 boundary pins anchored by name and 1,754 net pairs derived inside the compare (`options.derive_net_anchors`; issue #247, #665; `layout/macro/lvs.sh`, `generate.sh --macro`) | extract `status: extracted`, 53,628 devices (34,830 nfet + 18,798 pfet), 18,247 nets, 109 pins, no warnings and no dead metal, `devices[]`/`nets[]` omitted as in `extract-array.json`; LVS `status: match`, 0 errors -- 4,476/4,476 peripheral devices, 1,863/1,863 nets, 109/109 pins and the five connections of every one of the 8,192 bitcell instances, `mismatches[]` only the "no bjt on either side" note and three `severity: warning` disclosures (`topology.flattened`, `topology.top_level_pins_anchored`, `topology.net_anchors_derived`). `environment.layout_sha256` and `provenance.input.content_hash` are the committed GDS's own (`ac091fa9...`). Minted with the released klt `0.10.1` pinned in `layout/macro/klt-version`, not the `0.8.0` pin -- see "The macro LVS pair" below |
| [`erc-macro-supply.json`](erc-macro-supply.json) | `klt erc layout/macro/sram_256x32.gds layout/macro/erc-supply-spec.json --findings-only --omit-antenna-tables --format json` on the assembled macro (issue #946; pinned klt 0.8.0, `klayout 0.30.14`; `generate.sh --macro-erc`, and `--macro` ends with it) | `erc_status: clean`, `erc_finding_count: 0` -- declared supplies VDD/VSS each resolve to exactly one labelled island (`matched_islands: 1`), and all four declared ties (`nwell_tie`, `substrate_tie`, `substrate_rows`, `substrate_periphery`) are checked, none skipped; `status: not_checked` is the antenna half's rollup, not the supply verdict. `provenance.input.content_hash` is the committed macro GDS's own (`ac091fa9...`). Since #946 T1 item 11 cites this report beside `lvs-macro.json` (see "Item 11" below) |
| [`drc-array-64x128.json`](drc-array-64x128.json), [`extract-array-64x128.json`](extract-array-64x128.json), [`lvs-array-64x128.json`](lvs-array-64x128.json) | `klt drc --deck gf180mcu`, `klt extract` and `klt lvs` (scratch extract, `options.flatten_reference: true`) on `layout/sram_64x128/sram_64x128_array.gds` vs. `design/netlist/sram_64x128_array.spice` -- the 4:1 array the macro floorplan is built on (issue #327; `generate.sh --array64`, under the pinned `klt 0.8.0` with `klayout 0.30.12`) | DRC `status: clean`, 0 violations; extract `status: extracted`, 49,152 devices (32,768 nfet + 16,384 pfet), 16,706 nets, 322 pins, `devices[]`/`nets[]` omitted as in `extract-array.json`; LVS `status: match`, 49,152/49,152 devices, 16,706/16,706 nets, 322/322 pins, `mismatches[]` only the `severity: warning` `topology.flattened` disclosure. The LVS layout input is a scratch extract that does not bind the committed GDS -- see "The 64 x 128 array trio" below |
| `extract-column-precharge-slice.json`, `extract-column-io-slice.json` | `klt extract --deck gf180mcu` on the slices | 12 devices (pfet), 14 nets, 14 pins; 99 devices (50 nfet + 49 pfet), 59 nets, 26 pins |
| `lvs-column-precharge-slice.json`, `lvs-column-io-slice.json` | `klt lvs` (inline `layout.file` + `deck`, `options.flatten_reference: true`) vs. `design/netlist/{precharge,io}_slice.spice` | `status: match`; 12/12 and 99/99 devices, 14/14 and 59/59 nets, 14/14 and 26/26 pins. `mismatches[]` holds only `severity: warning` entries: the `topology.flattened` disclosure and "device class absent on both sides" notes -- no `net.supply_fragmented` |

`drc-foundry-bitcell.json` is generated and maintained separately from the
reports above -- it checks the *foundry's* macro, not this repo's own
layout, so it is not part of `generate.sh`'s regeneration loop (nothing in
`design/`/`layout/` changing would ever change it). See
[`sram-rule-survey.md`](sram-rule-survey.md) (issue #8) for the full survey
of gf180mcu's `SramCore` (108/5) marker-scoped rule allowances this result
is evidence for, and the separate native-engine (`klt drc --engine klayout`)
investigation.

Every report's own `provenance` block records `klt_version`, the deck's
`content_hash`, and (for DRC/extract) the input GDS's `content_hash` --
together with this table's git revision, that is what "fresh" means for
these reports: re-run `generate.sh` at a later commit and diff the
`content_hash`/`netlist_sha256` fields against the committed ones to detect
staleness, exactly as `sim/README.md`'s corner records use `netlist_sha256`
for the same purpose.

## Item 3 (DRC clean): what this does and does not cover

`klt drc --deck gf180mcu` is `klt`'s own curated Region-primitive deck (the
`--engine curated` default) -- **not** a PDK-native KLayout `.lydrc`/`.drc`
deck. `klt drc --engine klayout` (the PDK-native engine, issue #565 upstream)
remains unavailable in the environment this issue ran in: there is no
standalone `klayout` binary on `PATH`, and `--pdk gf180mcuD` resolves no
native deck script for this PDK variant without an explicit `--deck-file`
(same command layout/README.md flagged before this issue; still true today,
verified by re-running it here). Issue #23's own acceptance criterion for
item 3 asks specifically for the `klt drc --deck gf180mcu` report, which is
what these files are -- but a caller reading "DRC clean" here should read it
as "clean against `klt`'s curated deck," not "signed off against the
foundry's own DRC-DSL rule deck." `drc-bitcell.json`'s and
`drc-array.json`'s own `coverage.rules_skipped`/`deck_scope` fields enumerate
exactly which rule families the curated deck does not model (implant
spacing, density, antenna, latch-up, the DRM's `SramCore`-marker rules --
see `layout/README.md` "What this does and does not prove" for the same
list in prose).

## The macro against the PDK's native DRC deck (issue #849)

[`drc-native-macro.json`](drc-native-macro.json) is the assembled macro
checked with gf180mcu's own KLayout deck instead of klt's curated one. On
the same bytes, klt `0.10.11.dev116+g72919b52fe22` with KLayout `0.30.14`
reported the curated result as `clean` in [`drc-macro.json`](drc-macro.json).
It checked 51 rules, classified 77 as inapplicable and left 744 unmodeled.
The native report is the first native-deck evidence for the row, control and
array boundaries of the assembled layout (the earlier native runs covered
the bitcell, the arrays and the column slices). Regenerate it with
`./layout/reports/generate.sh --macro --native`: the `--macro` block, then
about 40 s more.

**The deck.** The pinned gf180mcuD install (`sim/lib/pdk_pin.txt`,
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, resolved by
`sim/lib/pdk_env.sh`) ships its deck as a runnable script,
`libs.tech/klayout/tech/drc/gf180mcu.drc`, which `require_relative`s five
Ruby files beside it and `load`s the 41 rule decks under `rule_decks/`.
That tree has no `run_drc.py`. The `--column-path --native` reports above
were minted from the earlier `c6d73a35` tree, whose fragments
`run_drc.py --macro_gen` had to assemble into a `main.drc`, and that block
stops at its `run_drc.py` check under the pin. This block runs the pinned
deck as it ships, through `klt drc --engine klayout` at the T1 pin
(`klayout-tools==0.8.0`, `klayout==0.30.12`), so the report carries
`klt_version: 0.8.0`, `klayout_version: 0.30.12` and
`klayout_version_mismatch: false`.

Two hashes in `provenance.deck` pin less of the deck than they appear to.
`content_hash` is `gf180mcu.drc` alone, and `tree.content_hash`
(`file_count: 6`) adds only the five `require_relative` files: klt does not
follow computed include paths, and `Dir[File.join(__dir__, 'rule_decks',
'*.{rb}')]` is one, so an edit to any rule deck is not drift
`klt drc --check` can see
([klayout-tools#10169](https://github.com/2AMLogic/klayout-tools/issues/10169);
klt's `docs/cli/drc.md`, "Deck tree identity"). The 41 rule
decks are pinned only through the PDK revision the report's `deck` field
names, which `pdk_env.sh` enforces at generation.

**Configuration** (`provenance.deck.options`): `topcell=sram_256x32`,
`variant=gf180mcuD` with its stack spelled out as the column flow's four
switches (`metal_top=11K`, `metal_level=5LM`, `mim_option=B`), `decks=all`,
`run_mode=deep`, `threads=2`. Three points a reader needs:

- **What runs.** `decks=all` is the deck's own default and selects every
  rule group (the cross-check run's `native_deck.deck_selection`: 177
  selected, 177 started, none unreached). The column flow's `feol=true
  beol=true offgrid=true` have no counterpart in this deck, and neither has
  its `connectivity=false`: here the deck builds connectivity itself
  because selected decks need it, so the connectivity-dependent rules that
  flow left out run in this one.
- **SramCore.** `decks=all` includes the `sram_3p3` and `sram_5p0` decks, so
  all 14 `S.*` rule variants execute and are declared. They scope to the
  `SramCore` (108/5) marker, and the macro draws none (`klt layers` lists
  13 layers; the deck log reads `sramcore has 0 polygons`), so they check
  empty geometry and every rule applies at its generic threshold -- the
  statement `sram-rule-survey.md` Part A makes for the bitcell. Regeneration
  checks the selected top cell and its descendants for geometry on 108/5.
  If it finds a marker, it stops before writing the native report so the
  SRAM rule scope can be reassessed.
- **The input.** The deck takes its top cell from its own `topcell` switch
  rather than from klt's `--top`, so klt hashes the committed file:
  `provenance.input.content_hash` is `sha256:ac091fa9...`, the
  `layout/macro/sram_256x32.gds` digest that `drc-macro.json` and
  `extract-macro.json` record.

**Coverage assertion.** `coverage_assertion` reads 771 expected = 771
observed, `coverage.known` is `true`, and `rules_checked` lists all 771.
The expected count is derived, not copied from the run:

- 763 is what the deck declares on an **empty layout**. `klt drc
  --list-rule-categories` runs it with the same switches (`topcell`
  excepted: an empty layout has no cell to select) against a
  tool-generated empty layout, so the list is every rule whose declaration
  does not depend on measured geometry. The macro run declares all 763.
  The listing was taken with klt `0.10.10.dev239`; the pinned 0.8.0
  predates the flag.
- 8 are the deck's global-density rules (`rule_decks/density.rb`), each
  declared only when the density it measures is out of bounds. `DCF.1d`
  (COMP above 70 %) is the ninth such rule at this stack and did not fire.

The 640 of the column reports is the earlier deck's count and does not
carry over. `NATIVE_MACRO_RULE_CATEGORIES` in `generate.sh` is this 771. It
is tied to the deck revision and to the macro's densities: a run that
declares anything else fails instead of writing a report, so re-derive it
when the PDK pin moves or a density rule starts or stops firing.

**Verdict: `status: violations`, 8 violations, all of them density.** No
rule that checks geometry reports anything on the assembled macro -- not
the FEOL or BEOL width, space, enclosure and off-grid rules, not the
antenna, latch-up or guard-ring rules, not the `S.*` variants. The 8
findings are one marker each over the whole macro (`(0, -252.525)` to
`(676.530, 359.100)` um, cell `sram_256x32`):

| Rule | Requires | Measured on the macro |
|---|---|---|
| `DCF.1b` | COMP + dummy COMP >= 25 % | 10.63 % |
| `PL.8` | Poly2 >= 14 % | 8.67 % |
| `M1.4` | Metal1 > 30 % | 21.33 % |
| `M2.4` | Metal2 > 30 % | 14.40 % |
| `M3.4` | Metal3 > 30 % | 2.30 % |
| `M4.4` | Metal4 > 30 % | 0 % (not drawn) |
| `M5.4` | Metal5 > 30 % | 0 % (not drawn) |
| `MT.3` | MetalTop > 30 % | 0 % (not drawn) |

The percentages are the deck's own log lines (`COMP ratio: ...`) of the
cross-check run below, kept with `--keep-deck-artifacts`. These are the
DRM's die-level density minimums; each rule text refers to the dummy-fill
guidelines, and the macro carries no fill. The report records them as the
deck reports them. Their disposition is decided: global density closure
belongs to chip integration, and the macro ships without fill.
[`spec/density-fill-decision.md`](../../spec/density-fill-decision.md)
records the decision, what it obliges of an integrator and the fill area
available inside the macro ("Fill area inside the macro footprint" below;
[#861](https://github.com/2AMLogic/gf180-sram/issues/861)).

**Cross-checks** (klt `0.10.11.dev33+gcaa7195755de`, standalone KLayout
0.30.12, the same switches; re-run on the GDS with the issue #867 side margins):

- A fresh run declared the same 771 categories and reported the same 8
  rules and counts. `klt drc --check --rerun` against the committed report
  differs only in `deck` and `_note`, the two fields the commit path sets,
  and in the `native_deck` block that build adds to its schema.
- `klt drc --check` re-hashes the input and the deck and answers `match`
  on `provenance.input.content_hash`, `provenance.deck.content_hash` and
  `provenance.deck.tree.content_hash`:

  ```bash
  source sim/lib/pdk_env.sh
  klt drc --check layout/reports/drc-native-macro.json --engine klayout \
      --deck-file "$GF180_VARIANT_DIR/libs.tech/klayout/tech/drc/gf180mcu.drc"
  ```

  The pinned 0.8.0 reads the deck path from the report's `deck` field and
  cannot re-hash it once that field is prose, so this check needs a klt
  that honors `--deck-file` under `--check`.

Not claimed by this report: that the macro meets the PDK's density rules;
that the deck checks every rule the DRM documents (the 771 are what the
PDK's deck declares, no more); anything about a filled or chip-level
integration of the block. How the eight findings are carried is the decision
record's to say, not this report's.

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

## Item 4 (LVS clean): bitcell only, by design

`lvs-bitcell.json` is a full, clean LVS: 6/6 devices, 7/7 nets, 0
mismatches, directly against the schematic-derived reference netlist, with no
rewrite of the reference (see `layout/README.md` "Known tool gaps" #1 for
the bulk-net history).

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
issue #285 records against `lvs-array.json`, reproduced here by construction
(making the LVS input bind a committed file is #285's deliverable, not this
report's). Read the trio as: DRC and extraction pin the committed GDS; the
LVS proves the *extract of it* matches `design/netlist/sram_64x128_array.spice`
topology under the disclosed `flatten_reference` option -- not GDS-fresh LVS
evidence beyond that.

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

`erc-array-supply.json` is the machine-readable artifact item 11 graded for
this block until #946: a `klt erc` supply-spec run
against the full array GDS, produced by `generate.sh` step 5 from the
committed spec `layout/sram_256x32/erc-supply-spec.json` (whose inline
`_comment` block justifies every stackup entry, via layer, label layer, and
deliberate omission from three verified sources: the block's own GDS, the
PDK's own `gf180mcu.lyp` at the pinned open_pdks revision, and klt's
curated gf180mcu deck layer table).

This block is ratified `analog` (`spec/block-kind-decision.md`), so item
11's *Analog* column applies: the `klt erc` supply evidence, plus item 4's
own LVS report having actually carried the supply nets in its compare.
Both halves of the array reading are committed here:

- the ERC report itself: `erc_finding_count: 0` -- zero
  `erc.unconnected_net` and zero `erc.supply_short` name VDD or VSS,
  which is exactly "each declared supply resolves to one electrical
  island" (the rule fires on **zero** matches, and on **more than one**, a
  split rail -- so zero findings is a positive one-island verdict, not an
  absence; the two `Metal3` straps are the array feature that makes each
  supply one island, and a run without them would show 32 per-column
  islands).
- `lvs-array.json`: `net_correspondence` pairs layout `VDD` -> reference
  `VDD` and layout `VSS` -> reference `VSS`, both `pin: true` -- a SPICE
  reference carries the supplies by construction, which is item 11's own
  stated satisfaction for the analog column.

What the other report fields do and do not mean:

- `status: "not_checked"` is **not** a supply verdict and **not** a fail:
  klt's status rollup (#2109/#2115) reports the antenna half, and klt has
  no transcribed gf180mcu antenna-limit table, so every antenna level
  reads `unchecked` and the rollup refuses to read `clean`. Item 11's pass
  conditions are the ERC finding rules, not the overall status -- and an
  antenna or floating-gate finding, were one to appear, is a real defect
  that does not block item 11 (klayout-tools#1994).
- `erc.missing_tie` IS computed by this run (issue #159). The spec declares
  two `ties[]` (derivation in the spec's `_comment`, from
  `layout/bitcell/generate.py` `X_TIE`/`Y_NTIE_*`/`Y_PTIE_*` and the GDS):
  `nwell_tie` (Nwell 21/0, tap = Comp 22/0 AND Nplus 32/0, net VDD) and
  `substrate_tie` (gf180mcu draws no p-well, so `well_layer: null` +
  one `well_boxes` entry per row, tap = Comp 22/0 AND Pplus 31/0, net VSS;
  klayout-tools#2255). The earlier omission (false `erc.supply_short`,
  klayout-tools#2169) is fixed upstream (#2186) and in the released klt
  0.6.0. In the committed report `erc_coverage` (scope `connectivity`) has
  `checked: 16644` (16,640 `erc.floating_gate` + `erc.missing_tie` for each
  tie + `erc.net_connectivity` for VDD and VSS), `skipped: []`,
  `inapplicable: []`, `layers_in_stream_without_declaration: []`, and
  `checked_by_well_assertion: ["erc.missing_tie:[\"substrate_tie\"]"]` (the
  substrate tie: its well region is the spec's assertion, which `klt erc`
  accepts only if non-degenerate and falsifiable; disclosed, not hidden).
  `erc_coverage.well_assertion_coverage` reports for `substrate_tie`
  (`tap_layer: "22/0"`): `drawn_tap_area_um2: 32971.1616`,
  `uncovered_tap_area_um2: 13808.4352` (`uncovered_tap_fraction: 0.418803`),
  `extent_uncovered_fraction: 0.366855`; `drawn_tap_area_um2` measures all
  drawn `Comp 22/0` before `Pplus 31/0` narrowing, and 100% of that
  `13808.4352 um^2` uncovered area lies inside `Nwell 21/0` (covered
  separately by `nwell_tie`), with `0.0 um^2` of substrate `Comp` outside
  `substrate_tie`'s `well_boxes`.
- **Verbatim tool output without placeholder collapse (issue #635).**
  `generate.sh --erc` (step 5) mints `erc-array-supply.json` directly with the
  pinned `klayout-tools==0.8.0` using `--findings-only --omit-antenna-tables`:
  `schema_version: 2`, `findings_only: true`, `antenna_tables_omitted: true`,
  `gates: []` (`gate_count: 16640`), valid machine-readable antenna `coverage`
  records (`skipped: [{"id": "antenna:[]", "reason": "findings_only"}]`,
  `inapplicable: [{"id": "antenna:[\"gate_reference_level\"]", "reason": "gate_reference_level"}]`),
  and full `erc_coverage`, `nets`, `erc_findings`, `erc_finding_count`,
  `ties_disclosure` and `provenance`. No post-hoc Python edits touch the
  coverage arrays, and `scripts/ci/coverage_contract.py` validates every
  versioned coverage block both at mint time and in CI (`check-signoff-freshness.sh`).
  While the manifest cited this report, both the pinned `klt signoff` 0.8.0
  and direct `klt signoff` 0.10.0 graded item 11 `met` (`11/11`,
  `input_verified: true`). The superseded klt-0.6.0
  abridgement and its `_note` are preserved verbatim under
  [`pre-issue-635/erc-array-supply.json`](pre-issue-635/erc-array-supply.json)
  (see [`pre-issue-635/README.md`](pre-issue-635/README.md)).
- **Complete unabridged full ERC report in the fleet artifact store.** The
  full non-`--findings-only` step-5 output (`klt erc` 0.8.0 without
  `--findings-only`, retaining all 16,640 `gates[]` rows and all 49,920
  per-(gate, level) `coverage.skipped` (`missing_antenna_pdk`) and 16,640
  `coverage.inapplicable` (`gate_reference_level`) work records) is
  30,339,633 bytes (28.93 MiB), exceeding the 8 MiB tracked-tree cap
  (`scripts/ci/check-repo-hygiene.sh`). It is stored via `klt artifact` and
  pinned by [`erc-array-full.manifest.json`](erc-array-full.manifest.json)
  (`sha256:43d929886dfa854ed202f1a2acb527e6a2bdbeb4138c04d6fffbad43fa452199`).
  On a host admitted to the fleet artifact broker (`$KLT_ARTIFACT_BROKER`),
  verify its digest and retrieve the verified bytes with:

  ```sh
  uvx --from "klayout-tools==$(cat signoff/klt-version)" klt artifact verify \
      layout/reports/erc-array-full.manifest.json
  uvx --from "klayout-tools==$(cat signoff/klt-version)" klt artifact get \
      layout/reports/erc-array-full.manifest.json#layout/reports/erc-array-full.json \
      -o /tmp/erc-array-full.json
  ```

  `klt artifact get` streams to a temporary file and moves it into place only
  after recomputing the manifest SHA-256 and byte size. Under `klt 0.10.0`,
  the stored URI can also be graded directly with
  `klt signoff --manifest <manifest> --artifact-manifest layout/reports/erc-array-full.manifest.json`.
  Until #946 `signoff/block-manifest.json` cited the committed
  `erc-array-supply.json` beside `lvs-array.json`, not this stored artifact,
  so offline CI (`check-signoff-freshness.sh`, 0.8.0) and direct root
  `klt signoff` (0.10.0) both ran without broker access. Since #946 its item
  11 cites `erc-macro-supply.json` beside `lvs-macro.json`, committed files
  too.
- **Remaining supply gaps (disclosed, not hidden):** `nets[].roles` is not
  declared in `erc-supply-spec.json`, so `power_delivery.supply_unlabelled_islands`
  is `{}` (severed unlabelled rail segments are not measured); `substrate_tie`
  relies on caller-asserted `well_boxes` with no recorded negative control on
  `substrate_tie`; antenna limits are ungraded (`status: not_checked`);
  `lvs-array.json` still binds a scratch extracted netlist rather than the
  committed GDS (tracked separately in #285); and this report reads the
  256 x 32 array core only -- the assembled macro's supply ERC is
  `erc-macro-supply.json`, above.
- The supply check demonstrably computes on this layout: declaring a net
  with no label anywhere in the GDS (negative control, `VDX`, issue #124)
  fires `erc.unconnected_net` on the same spec/run shape.
- Negative control for the tie check (issue #159). Tool: released
  `klayout-tools==0.6.0` (git tag `v0.6.0`, commit `c622e8ad`, klayout
  0.30.12) via `uvx`. Changed field: `ties[0].net` of the committed spec,
  `"VDD"` -> `"VSS"` (the N-well tap is then declared to be tied to the
  wrong supply); nothing else differs (spec saved temporarily as
  `spec-wrongnet.json`, content hash `sha256:b39bfb63...`; the committed
  spec is untouched). Command (run from the repo root, ~26 min on 0.6.0;
  ~15 s on 0.8.0+):

  ```sh
  uvx --from "klayout-tools==0.8.0" klt erc \
      layout/sram_256x32/sram_256x32_array.gds spec-wrongnet.json --format json
  ```

  Result: exit code 3, `erc_status: violations`, `erc_finding_count: 256`,
  every finding `{"rule": "erc.missing_tie", "layer": "nwell_tie", "net":
  "VSS", "description": "well/tub tap is not connected to declared net
  'VSS'"}` -- one per row (first finding bbox `left 430, bottom 1039960,
  right 143150, top 1041940` in nm); no other rule fires, and `erc_coverage`
  still lists both ties as checked. So the tie check computes and can
  fail on this layout. (The positive run's exit code is 4: the antenna half
  reads `not_checked` by design; `generate.sh` tolerates exactly that.)
  Only the N-well tie has a recorded negative control; no control has yet
  been run on `substrate_tie` (the asserted-well tie).
- `provenance.input.content_hash` matches the committed GDS
  (`sha256:c566b015...`, the same hash `drc-array.json` and
  `extract-array.json` grade), and `provenance.spec.content_hash`
  (`sha256:f4ff7786...`) pins the committed spec. The live report was minted
  with the pinned released `klayout-tools==0.8.0` (`klayout 0.30.14`); the
  archived historical baseline under `pre-issue-635/` was minted with
  `klayout-tools==0.6.0` (`klayout 0.30.12`).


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

Before issue #247 this section was "Known gap: macro-level LVS (no
`lvs-macro.json`)": no macro report existed and no macro connectivity claim
was made in either direction. Issue #665 replaced the caller-generated pairs
with klt's native anchors; the operator's decision reversing the earlier
choice is recorded on that issue.

## Known gap: array-level LVS (`lvs-array.json`)

`klt extract` is **flat-only** (`layout/README.md` "Known tool gaps" #2,
filed as
[klayout-tools#1085](https://github.com/2AMLogic/klayout-tools/issues/1085)):
extracting the hierarchical 256x32 array GDS (one bitcell cell + one
`CellInstArray`) flattens to 49,152 top-level devices, while the
hierarchical reference netlist (`design/netlist/sram_256x32_array.spice`,
one `.subckt bitcell_6t` + 8,192 calls) stays hierarchical. Until the
compare side learned to handle that asymmetry, `klt lvs` could not pair
the two circuit tops at all -- an earlier revision of this section quoted
a `"status": "mismatch"` result whose `circuit could not be matched to a
counterpart` topology mismatches were described as the expected outcome.

That compare-side failure is resolved. `klt lvs` grew a
`flatten_reference` option (klayout-tools#1085, **closed 2026-08-17**
upstream), and #112 adopted it here: `generate.sh` regenerates this report
with `options.flatten_reference: true`, which flattens the *reference*'s
hierarchy in-process -- collapsing every subcircuit-call instance in place
-- so the already-flat extracted layout side gets a directly comparable
counterpart. The committed report now reads:

```json
"status": "match",
"mismatch_count": 1,
"mismatches": [
  {
    "category": "topology.flattened",
    "severity": "warning",
    "description": "options.flatten_reference flattened the reference netlist before comparing: 2 circuit(s) were collapsed into 1 top-level circuit(s), substituting every subcircuit-call instance in place -- this compare verified topology only after removing the original hierarchy boundaries on this side (see docs/cli/lvs.md, \"topology.flattened\")",
    "side": "reference"
  }
],
"counts": {
  "nets": { "layout": 16706, "reference": 16706, "matched": 16706 },
  "devices": { "layout": 49152, "reference": 49152, "matched": 49152 },
  "pins": { "layout": 322, "reference": 0, "matched": 322 }
}
```

with `options.flatten_reference: true` echoed in the report's `options`
block, and 49,152/49,152 devices, 16,706/16,706 nets, and 322/322 pins
matched. The single `mismatches[]` entry is the expected
`severity: warning` `topology.flattened` **disclosure of the flatten
itself**, not a defect -- `mismatch_count` counts every `mismatches[]`
entry, warnings included, which is why a matched compare still carries a
`1`.

The *known gap* that remains is extraction-side: `klt extract` still only
ever produces a flat layout-side netlist, and the hierarchy reconciliation
happens inside `klt lvs`'s compare, not in extraction. That limitation is
still real and is what makes the reference-side flatten necessary at all,
but it no longer blocks a passing array-level compare: array-level LVS
is achievable today via `options.flatten_reference`, exactly as
`layout/README.md` "Known tool gaps" #2 states for these same reports
(its structural array-connectivity narrative now backs a *passing*
`klt lvs` run instead of standing in for the missing one). A flat compare
does not finish at macro scale, though: the macro keeps its bitcell
hierarchical instead -- see "The macro LVS pair" above.

Not resolved here: item 4's LVS provenance/freshness for the array report
(the `stale_evidence` grading reason, issue #128) is a separate, still-open
gap and stays tracked there.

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
   extraction JSON for the 256 × 32 array -- so the rewrite never walks and
   copies a bulk array only to throw it away (issue #651). The generating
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
is made, the fix is to re-run `generate.sh` (the first two) and delete the
corresponding baseline lines.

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
  the same known-gap list this file's "Known gap" section cites.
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
