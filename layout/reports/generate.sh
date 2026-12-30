#!/usr/bin/env bash
# layout/reports/generate.sh -- issue #23 (T1 items 3/4: DRC clean, LVS
# clean). Regenerates every committed report in this directory from the
# committed layout + design sources and overwrites them in place -- these
# reports are a *current-state signoff snapshot*, not append-only evidence
# like sim/*/records/ (see layout/reports/README.md "Freshness" for why that
# distinction is deliberate here).
#
# Run from the repo root:
#     ./layout/reports/generate.sh                  # everything (array64 is ~1 h)
#     ./layout/reports/generate.sh --column-path    # only step 0, the column path (#205)
#     ./layout/reports/generate.sh --column-path --native   # ... plus the PDK-native DRC deck
#     ./layout/reports/generate.sh --row-path       # only the row decoder strip (#204)
#     ./layout/reports/generate.sh --control        # only sram_ctrl + col_decode (#246)
#     ./layout/reports/generate.sh --erc            # only step 5, the array supply ERC (#124, #159, #635)
#     ./layout/reports/generate.sh --macro          # only the assembled macro: DRC, extract, LVS (#326, #247), supply ERC (#946)
#     ./layout/reports/generate.sh --macro --native  # ... plus the PDK-native DRC deck on the macro (#849)
#     ./layout/reports/generate.sh --macro-erc      # only the assembled macro's supply ERC (#946)
#     ./layout/reports/generate.sh --array64        # only the 64 x 128 array trio (#327)
#
# Unknown flags (and --native without --column-path or --macro) are rejected
# with a usage message on stderr and exit status 2 (issue #500).
#
# Requires: klt (klayout-tools) on PATH, python3. No PDK install needed --
# klt's curated gf180mcu deck is bundled, same as layout/verify.sh -- except
# by the two --native blocks, which need the pinned gf180mcuD install.
#
# Steps 3-4 (klt lvs, T1 item 4) additionally need a klt that records LVS
# `provenance.input.content_hash` -- klayout-tools#1969-era or later; the
# released 0.5.0 predates it and would mint LVS reports whose input pin is
# `null`, silently regressing the signoff manifest's item-4 citation back
# to `stale_evidence` (issue #128 minted the committed reports with a
# post-#1969 checkout klt). Re-minting the LVS pair alone, ERC-style, is:
# bump PATH to a post-#1969 klt and re-run the step 3-4 blocks below.
#
# Step 5 (klt erc, issues #124/#159/#635 / T1 item 11) runs under the pinned
# released klt (`signoff/klt-version`) with `--findings-only
# --omit-antenna-tables` so the committed `erc-array-supply.json` is verbatim
# tool output with valid machine-readable `{id, reason}` coverage records
# (no post-hoc placeholder collapse) and finishes in ~15 s (the bbox-indexed
# `active_layer` fix shipped in klt 0.8.0). The unabridged non-`--findings-only`
# run (~30 MB, retaining all 16,640 `gates[]` and all 49,920/16,640 per-level
# antenna coverage records) exceeds the 8 MiB tracked-tree cap and is archived
# via `klt artifact` in `layout/reports/erc-array-full.manifest.json`.
#
# What this script commits is the reduced, graded record of each run; the
# unabridged tool output it leaves under $WORK is raw run output and is never
# committed (issue #262: layout/reports/README.md "Stored evidence").
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
# shellcheck source=../lvs_request.sh
source "$ROOT/layout/lvs_request.sh"

OUT="layout/reports"
BITCELL_GDS=layout/bitcell/sram_bitcell_6t.gds
ARRAY_GDS=layout/sram_256x32/sram_256x32_array.gds
BITCELL_REF=design/netlist/bitcell_6t.spice
ARRAY_REF=design/netlist/sram_256x32_array.spice
# The T1 release requirement every uvx call below selects. `|| true`: a missing
# pin must not stop argument checks or the modes that only use host tools.
T1_KLT_FROM="klayout-tools==$(cat "$ROOT/signoff/klt-version")" || true

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

hr() { printf '\n=== %s ===\n' "$1"; }

# --- the one path by which every report in this directory gets committed ----
# `commit_report <raw-json> <out-json> [--set F=V] [--drop F] [--print FMT]`
# rewrites this checkout's root and this run's scratch dir out of EVERY string
# in the report (any depth, any field -- no field list to keep in step), lints
# the result with `klt env-provenance lint-envelope` and refuses to commit a
# report that still carries an absolute path, then re-dumps with indent=2 + a
# trailing newline and prints the status line. Issue #340 collapsed ten inline
# `python3 -c` blocks -- each with its own hand-picked field list, which had
# already drifted apart -- into this. Issue #109 is the rule it implements;
# layout/reports/commit_report.py is the implementation and
# layout/reports/README.md "Provenance hygiene: one scrub path" the contract.
REPORT_PY="$OUT/commit_report.py"
commit_report() {
  python3 "$REPORT_PY" commit "$1" "$2" --root "$ROOT" --work "$WORK" "${@:3}"
}

# --- the flat-block sequence five cells share (issue #500) -------------------
# row_path, sram_ctrl, col_decode, precharge_slice, io_slice: flat single-top
# cells all checked the same way -- curated-deck DRC, extract, then LVS inline
# from the GDS (`layout.file` + `deck`; only the inline form carries the drawn
# labels `net.supply_fragmented` and the body-tie verification need -- a
# pre-extracted netlist with three disjoint `VDD`s compares without naming the
# cause, layout/README.md "Known tool gaps"). commit_report rewrites the echoed
# host-specific `layout`/`reference` paths to repo-relative names. `$cell`
# doubles as the scratch tag, keeping the committed extract reports'
# `netlist_path` basenames (`$cell.spice`) unchanged.
run_flat_block() {
  local gds="$1" cell="$2" prefix="$3"
  klt drc --deck gf180mcu --format json "$gds" > "$WORK/drc-$cell-raw.json"
  commit_report "$WORK/drc-$cell-raw.json" "$OUT/drc-$prefix.json" \
    --print "drc-$prefix: {status} | violations: {violation_count}"
  klt extract --deck gf180mcu --format json "$gds" -o "$WORK/$cell.spice" > "$WORK/extract-$cell-raw.json"
  commit_report "$WORK/extract-$cell-raw.json" "$OUT/extract-$prefix.json"
  flat_block_lvs_request "$gds" "$cell" > "$WORK/lvs-$cell-request.json"
  klt lvs "$WORK/lvs-$cell-request.json" --format json > "$WORK/lvs-$cell-raw.json"
  commit_report "$WORK/lvs-$cell-raw.json" "$OUT/lvs-$prefix.json" \
    --print "$cell LVS status: {status} | mismatches: {mismatch_count} | errors: {error_count}"
}

# --- the compact extraction report (steps 4, 0a, 0m share one policy) ------
# Three extractions are too big to commit verbatim -- the 256 x 32 array, the
# 64 x 128 array (8,192 bitcells either way, ~18 MB unabridged) and the macro
# -- so all three are committed through this one policy: drop the two bulk
# arrays `devices[]`/`nets[]`, keep every other field incl. counts and
# provenance, and say so in a `_note` templated from the report's own counts
# (`--set-format`, issue #371). `device_count`/`net_count`/`pin_count` are
# the count fields all three reports share, so those are what the note points
# readers to. `netlist_path` names the scratch extract, and the $WORK rewrite
# collapses it to its basename -- a temp-dir name that
# `netlist_sha256`/`provenance.input.content_hash` are what actually pin.
#   commit_compact_extract <raw-json> <out-json> <print-prefix> [regen-flag]
# <print-prefix> labels the status line (`status: ` for the full run's step 4,
# `extract-<name>: ` for the two flag-selected blocks); [regen-flag] is the
# flag that regenerates this one report, named in the note ('' for the full run).
commit_compact_extract() {
  local raw="$1" out="$2" prefix="$3" regen="${4:-}"
  commit_report "$raw" "$out" \
    --drop devices --drop nets \
    --set-format '_note=devices[]/nets[] omitted from this committed report ({device_count} devices / {net_count} nets -- see device_count/net_count/pin_count above); full output reproducible via layout/reports/generate.sh'"${regen:+ $regen}" \
    --print "$prefix"'{status} | devices: {device_count} | nets: {net_count} | pins: {pin_count}'
}

# --- the supply ERC report steps 5 and 0me share (issue #972) -------------
# The array's (step 5) and the macro's (0me) supply ERC are the same three
# steps over different inputs, so they have one owner here: the pinned
# released klt (`signoff/klt-version`) runs `klt erc` with `--findings-only
# --omit-antenna-tables`, commit_report commits the verbatim output, then
# the coverage-contract validator (#635) reads the committed file -- one
# call site, where each step used to be two to keep in sync.
#   run_supply_erc <gds> <spec> <report-basename> <summary-prefix>
# commits $OUT/<report-basename>.json and prints the caller's summary line
# (`status: ` for the array, `erc-macro-supply: ` for the macro). klt erc
# exits 4 when its overall status is not a clean antenna pass, which this
# run's antenna half reads as not_checked by design, so 0 and 4 both go on
# to the write; any other exit stops the run before it, and a validator
# failure stops after it. The stage banner stays with each caller, and so
# does 0me's N-well box check, which refuses the run before any of this.
run_supply_erc() {
  local gds="$1" spec="$2" name="$3" prefix="$4"
  local klt_erc=(uvx --from "$T1_KLT_FROM" klt)
  "${klt_erc[@]}" erc "$gds" "$spec" --findings-only --omit-antenna-tables \
    --format json > "$WORK/$name-raw.json" || test $? -eq 4
  commit_report "$WORK/$name-raw.json" "$OUT/$name.json" \
    --print "$prefix"'{status} | erc_status: {erc_status} | gates: {gate_count} | erc_findings: {erc_finding_count}'
  uvx --from "$T1_KLT_FROM" \
    python3 "$ROOT/scripts/ci/coverage_contract.py" "$OUT/$name.json"
}

# --- 0. column path (issue #205) -------------------------------------------
# precharge_slice / io_slice are checked per cell (DRC, extract, LVS against
# design/netlist/<cell>.spice), the 32-slice bands for DRC, and the bands
# abutted to the committed 64x128 array (issue #204) for the bit-line seam DRC.
# The abutted composite is a scratch file; the array and the bands are committed.
# `./layout/reports/generate.sh --column-path` runs only this block (~2 min);
# adding `--native` also runs it against the PDK's own DRC deck (~3 min more).
COLUMN_DIR=layout/periphery/column
# Said once instead of twice: the abutted composite is a scratch file that is
# never committed, so both DRC reports over it carry prose in `file`, not a
# path -- the one case where `commit_report --set` deliberately overrides the
# $ROOT/$WORK rewrite rather than letting it produce a bare basename.
ABUT_FILE_NOTE="(scratch composite) committed 64x128 array + io_band + precharge_band, $COLUMN_DIR/generate.py --abut"

# --- 0r. row decoder / wordline-driver strip (issue #204) -------------------
# One flat cell (16 predecoders + 64 rowdrv), checked against
# design/netlist/row_path.spice. Strip only: nothing here is a physical-fit or
# wordline-RC claim (layout/README.md "Row path").
# `./layout/reports/generate.sh --row-path` runs only this block (~10 s).
ROW_GDS=layout/periphery/row/row_path.gds

# --- 0m. the assembled macro (issues #326, #247) --------------------------
# One hierarchical top cell, `sram_256x32` (layout/macro/sram_256x32.gds), checked
# with the curated gf180mcu deck: DRC, a flat extraction, and the macro-level LVS.
# No timing, parasitic, wordline-RC or area claim (layout/README.md).
# `./layout/reports/generate.sh --macro` runs only this block (~5 min).
#
# The LVS (issue #247) is layout/macro/lvs.sh's pipeline, the one verify.sh
# step 12 runs: the bitcell is a black box on both sides -- compared once by
# step 3's bitcell request -- over the committed GDS itself, and klt pairs the
# nets of the schematic's top subcircuit inside the compare (issue #665). For
# that lvs.sh runs its own released klt, the one layout/macro/klt-version names
# (0.10.1, issue #835) -- not this block's host klt, nor the T1 pin in
# signoff/klt-version; the report's provenance.klt_reinstall_spec names it.
MACRO_GDS=layout/macro/sram_256x32.gds
MACRO_REF=design/netlist/sram_256x32.spice
# What lvs-macro.json's inputs are, in terms of the committed files. Its
# layout hash is the committed GDS's own; its reference hash is a scratch
# stub's, so the note names that stub's committed source by its own sha256,
# filled in below.
MACRO_LVS_NOTE='layout input is the committed layout/macro/sram_256x32.gds, compared as it is: environment.layout_sha256 and provenance.input.content_hash are its sha256 (the hash drc-macro.json and extract-macro.json record). `macro-with-stub.spice`, the reference, is design/netlist/sram_256x32.spice (sha256 __SHA256__) with .subckt bitcell_6t replaced by a pin-only stub at its 8,192 calls, so environment.reference_sha256 hashes the scratch copy, not the committed netlist. The five bitcell pin texts the array generator suppresses are declared to klt (abstract_cell_pins) at the cell-local positions of layout/bitcell/sram_bitcell_6t.gds, whose drawing layout/macro/lvs_inputs.py asserts identical to the macro leaf; klt draws them in memory, so the file on disk is the one hashed. The 8,192 bitcells are black boxes here (abstracted_cells): their 49,152 transistors are compared once, by lvs-bitcell.json. The 109 pins are anchored by name (top_level_pin_anchoring) and derived_net_anchors.pairs are the net pairs klt derived inside the compare (options.derive_net_anchors); the `$<id>` layout names belong to this one extraction. Minted with the released klt layout/macro/klt-version names (provenance.klt_version, provenance.klt_reinstall_spec) through layout/macro/lvs.sh. Regenerate via layout/reports/generate.sh --macro.'
run_macro() {
hr "0m. macro (issues #326, #247): DRC, extract, LVS"
klt drc --deck gf180mcu --format json "$MACRO_GDS" > "$WORK/drc-macro-raw.json"
commit_report "$WORK/drc-macro-raw.json" "$OUT/drc-macro.json" \
  --print 'drc-macro: {status} | violations: {violation_count}'
# Every transistor of the committed GDS, bitcells included (~2 min): the one
# macro report whose input hash is the committed file's own.
klt extract --deck gf180mcu --format json "$MACRO_GDS" -o "$WORK/macro-flat.spice" \
  > "$WORK/extract-macro-full.json"
commit_compact_extract "$WORK/extract-macro-full.json" "$OUT/extract-macro.json" \
  'extract-macro: ' --macro
bash layout/macro/lvs.sh "$WORK"
commit_report "$WORK/lvs-macro-raw.json" "$OUT/lvs-macro.json" \
  --set "_note=${MACRO_LVS_NOTE/__SHA256__/$(sha256sum "$MACRO_REF" | cut -d' ' -f1)}" \
  --print 'lvs-macro: {status} | mismatches: {mismatch_count} | errors: {error_count} | derived pairs: {derived_net_anchors[pair_count]}'
}

# --- 0mn. the assembled macro vs the PDK's native DRC deck (issue #849) ----
# `./layout/reports/generate.sh --macro --native` adds this block after 0m
# (~40 s more). The deck is the gf180mcuD install's own
# libs.tech/klayout/tech/drc/gf180mcu.drc, resolved at the pinned revision
# by sim/lib/pdk_env.sh and run as it ships: it loads rule_decks/*.rb beside
# it, and the pinned tree has no run_drc.py, so unlike 0n there is no deck to
# materialize. It is driven by `klt drc --engine klayout` at the T1 pin with
# the KLayout engine that release was tested against. The deck selects the
# top cell itself (`topcell`), so the file klt hashes is the committed GDS.
# --expect-rule-categories fails the run unless the deck declares exactly
# NATIVE_MACRO_RULE_CATEGORIES rule categories: the 763 it declares on an
# empty layout (`klt drc --list-rule-categories`, a post-0.8.0 klt) plus the
# 8 that rule_decks/density.rb declares only when a measured density is out
# of bounds. A re-derive is needed whenever the PDK pin moves. Violations are
# a recorded result, not a failed run: only klt's violations exit (3) is
# tolerated; an error, or an unsatisfied assertion, still fails.
NATIVE_MACRO_RULE_CATEGORIES=771
MACRO_NATIVE_NOTE='PDK-native deck: gf180mcu.drc from the gf180mcuD install sim/lib/pdk_env.sh resolves at the sim/lib/pdk_pin.txt revision, run as it ships (it loads rule_decks/*.rb beside it; nothing is materialized). provenance.input.content_hash is the committed layout/macro/sram_256x32.gds sha256, the hash drc-macro.json and extract-macro.json record; the deck selects topcell sram_256x32 itself, so the file on disk is the one hashed. Deck switches are provenance.deck.options: decks=all runs every rule group, including the SramCore (108/5) variants S.*, but the macro draws no 108/5 marker, so those scope to empty geometry and every rule is checked at its generic threshold (sram-rule-survey.md, Part A). coverage_assertion: {coverage_assertion[observed]} declared categories = the 763 the deck declares on an empty layout (klt drc --list-rule-categories) + the density categories rule_decks/density.rb declares only when a measured density is out of bounds. This run: {violation_count} violation(s), {rule_counts}. Regenerate via layout/reports/generate.sh --macro --native.'
run_macro_native() {
  hr "0mn. macro vs the PDK's native DRC deck (klt drc --engine klayout)"
  # shellcheck source=../../sim/lib/pdk_env.sh
  source "$ROOT/sim/lib/pdk_env.sh"
  local deck="$GF180_VARIANT_DIR/libs.tech/klayout/tech/drc/gf180mcu.drc"
  [ -f "$deck" ] || {
    echo "resolved PDK install ($GF180_VARIANT_DIR) has no libs.tech/klayout/tech/drc/gf180mcu.drc -- the native deck needs a full gf180mcuD install (ciel enable --pdk-family gf180mcu -l gf180mcu_fd_pr $(tr -d '[:space:]' < sim/lib/pdk_pin.txt))" >&2
    exit 1
  }
  local top=sram_256x32
  uv run --with klayout==0.30.12 python3 "$OUT/check_sramcore_scope.py" "$MACRO_GDS" "$top"
  local klt_native=(uvx --from "$T1_KLT_FROM" --with klayout==0.30.12 klt)
  "${klt_native[@]}" drc --engine klayout --deck-file "$deck" --min-klayout-version 0.30.12 \
    --deck-var "topcell=$top" \
    --deck-var variant=gf180mcuD --deck-var metal_top=11K --deck-var metal_level=5LM \
    --deck-var mim_option=B --deck-var decks=all --deck-var run_mode=deep --deck-var threads=2 \
    --expect-rule-categories "$NATIVE_MACRO_RULE_CATEGORIES" \
    --format json "$MACRO_GDS" > "$WORK/native-macro-raw.json" || test $? -eq 3
  # `deck` names the PDK's own deck file; the honest value is which PDK tree
  # it came from, not this host's install path.
  commit_report "$WORK/native-macro-raw.json" "$OUT/drc-native-macro.json" \
    --set "deck=gf180mcu.drc (gf180mcuD libs.tech/klayout/tech/drc at open_pdks $GF180_PDK_VERSION, the sim/lib/pdk_pin.txt revision)" \
    --set-format "_note=$MACRO_NATIVE_NOTE" \
    --print 'drc-native-macro: {status} | violations: {violation_count} | rule categories: {coverage_assertion[observed]}/{coverage_assertion[expected]}'
}

# --- 0me. the assembled macro's supply ERC (issue #946, T1 item 11) ---------
# `./layout/reports/generate.sh --macro-erc` runs only this block (~15 s); the
# --macro block and the full run end with it, so a regenerated macro never
# keeps a stale macro ERC. Since issue #946 re-based the verdict of record on
# the macro (spec/t1-verdict-scope-decision.md), item 11 cites
# erc-macro-supply.json beside lvs-macro.json. The same discipline as step
# 5's array ERC, through the same function (issue #972): the pinned released
# klt (`signoff/klt-version`), `--findings-only --omit-antenna-tables`,
# verbatim tool output through commit_report, then the coverage-contract
# validator. The spec's own `_comment` derives every layer, label and tie
# from the committed macro GDS.
# erc_finding_count counts erc.unconnected_net / erc.supply_short /
# erc.missing_tie -- zero is the pass condition, not the top-level status
# (not_checked: the antenna half is ungraded without --pdk; klt then exits 4).
MACRO_ERC_SPEC=layout/macro/erc-supply-spec.json
run_macro_erc() {
  hr "0me. macro ERC: supply + tie read of the committed macro GDS (klt erc, T1 item 11)"
  # Check the fixed row boxes and re-derive the periphery boxes from the GDS.
  # Both sets must exclude drawn N-well before klt can use them as substrate.
  uvx --from "$T1_KLT_FROM" \
    python3 "$ROOT/layout/macro/erc_periphery_boxes.py" "$MACRO_GDS" "$MACRO_ERC_SPEC"
  run_supply_erc "$MACRO_GDS" "$MACRO_ERC_SPEC" erc-macro-supply 'erc-macro-supply: '
}

# --- 0a. the 64 x 128 array (issue #327) -------------------------------------
# The 4:1 tiling the macro floorplan is built on (spec/periphery-architecture.md,
# layout/README.md "The array"), emitted by the same generator as the 256 x 32
# array. `./layout/reports/generate.sh --array64` runs only this block (~1 h,
# extract-dominated on 8,192 bitcells: the committed extract report's
# timing.total_seconds is 3,629 s for that stage alone on the generating host).
#
# Minted under the pinned released klt with the engine pinned on both sides
# (`--with klayout==0.30.12`), the same two-sided pin layout/README.md
# "Reproduce this locally" documents for drc-macro.json -- never the bare host
# `klt` the older blocks still call (signoff/README.md; converting them is out
# of scope for #327). Committed through the same one guarded path as every
# other report in this script (#340): the $ROOT/$WORK rewrite covers the
# object-or-string `file` form, extract's `netlist_path` and lvs's echoed
# `reference` with no field named anywhere, and `lint-envelope` vetoes each
# write itself -- issue #327's "no host path may reach a committed 64 x 128
# report" rule is structural now, enforced at every call rather than asserted
# once at the end of the block.
ARRAY64_GDS=layout/sram_64x128/sram_64x128_array.gds
ARRAY64_REF=design/netlist/sram_64x128_array.spice
run_array64() {
hr "0a. 64 x 128 array (issue #327): DRC, extract, LVS"
KLT64=(uvx --from "$T1_KLT_FROM" --with klayout==0.30.12 klt)
"${KLT64[@]}" drc --deck gf180mcu --format json "$ARRAY64_GDS" > "$WORK/drc-array64-raw.json"
commit_report "$WORK/drc-array64-raw.json" "$OUT/drc-array-64x128.json" \
  --print 'drc-array-64x128: {status} | violations: {violation_count}'
"${KLT64[@]}" extract --deck gf180mcu --format json "$ARRAY64_GDS" -o "$WORK/array64.spice" > "$WORK/extract-array64-full.json"
commit_compact_extract "$WORK/extract-array64-full.json" "$OUT/extract-array-64x128.json" \
  'extract-array-64x128: ' --array64
# `reference.netlist` must stay absolute for the run to work at all (klt lvs
# resolves it against the request document's own directory -- see step 4's
# comment); commit_report rewrites the echoed `reference` to its repo-relative
# form. `layout` names the scratch extract, NOT the committed GDS: its hash
# does not bind the GDS (the #285 defect, disclosed in layout/reports/README.md),
# so the _note states what the layout input actually binds to and the report
# cannot be read as GDS-fresh evidence.
pre_extracted_lvs_request "$WORK/array64.spice" sram_64x128_array "$ARRAY64_REF" flatten > "$WORK/lvs-array64-request.json"
"${KLT64[@]}" lvs "$WORK/lvs-array64-request.json" --format json > "$WORK/lvs-array64-raw.json"
commit_report "$WORK/lvs-array64-raw.json" "$OUT/lvs-array-64x128.json" \
  --set '_note=layout input is the scratch extracted netlist array64.spice (klt extract of the committed GDS into a temp dir at generation time): environment.layout_sha256 and provenance.input.content_hash hash that scratch netlist, not the GDS, and environment.extracted_netlist is null -- nothing in this report binds it to layout/sram_64x128/sram_64x128_array.gds (issue #285). Regenerate via layout/reports/generate.sh --array64.' \
  --print 'lvs-array-64x128: {status} | mismatches: {mismatch_count} | errors: {error_count}'
}

run_row_path() {
hr "0r. row path (issue #204): DRC, extract, LVS"
run_flat_block "$ROW_GDS" row_path row-path
}

# --- 0c. control block + column decoder (issue #246) ------------------------
# Two flat cells, each checked against its own design/netlist/<cell>.spice.
# Block level only: no timing, delay-chain calibration or parasitic claim.
# `./layout/reports/generate.sh --control` runs only this block (~1 min).
CTRL_DIR=layout/periphery/control

run_control() {
hr "0c. control block + column decoder (issue #246): DRC, extract, LVS"
for cell in sram_ctrl col_decode; do
  name="${cell//_/-}"
  run_flat_block "$CTRL_DIR/$cell.gds" "$cell" "$name"
done
}

run_column_path() {
hr "0. column path (issue #205): DRC, extract, LVS, bit-line seam"
for cell in precharge_slice io_slice; do
  name="${cell//_/-}"
  run_flat_block "$COLUMN_DIR/$cell.gds" "$cell" "column-$name"
done
klt drc --deck gf180mcu --format json "$COLUMN_DIR/column_band.gds" > "$WORK/drc-column-band-raw.json"
commit_report "$WORK/drc-column-band-raw.json" "$OUT/drc-column-band.json" \
  --print 'drc-column-band: {status} | violations: {violation_count}'
uv run --with klayout python3 "$COLUMN_DIR/generate.py" --abut layout/sram_64x128/sram_64x128_array.gds -o "$WORK/column_abut.gds"
klt drc --deck gf180mcu --format json "$WORK/column_abut.gds" > "$WORK/drc-column-abut-raw.json"
commit_report "$WORK/drc-column-abut-raw.json" "$OUT/drc-column-abut.json" \
  --set "file=$ABUT_FILE_NOTE" \
  --print "drc-column-abut: {status} | violations: {violation_count}"
if [ "${1:-}" = "--native" ]; then
  # The PDK's own native KLayout deck (all FEOL+BEOL rule tables), driven by
  # `klt drc --engine klayout`. Needs a gf180mcuD install (`klt pdk find`) and
  # the `docopt` and `klayout` packages (run_drc.py). The deck script is materialized
  # with the PDK's own `--macro_gen` (its --path must exist but is unused there); --expect-rule-categories fails the run if
  # the deck silently declared fewer rule tables than the 640 it should (the
  # failure mode klayout-tools#1302 documented).
  hr "0n. column path vs the PDK's native DRC deck (klt drc --engine klayout)"
  # PDK resolution + the sim/lib/pdk_pin.txt revision check have one tested
  # owner, sim/lib/pdk_env.sh (issue #500) -- source it rather than keep a
  # second drifting copy here. A full ciel/volare gf180mcuD install ships the
  # KLayout DRC deck; a models-only one does not, hence the explicit check.
  # shellcheck source=../../sim/lib/pdk_env.sh
  source "$ROOT/sim/lib/pdk_env.sh"
  RUN_DRC="$GF180_VARIANT_DIR/libs.tech/klayout/tech/drc/run_drc.py"
  [ -f "$RUN_DRC" ] || {
    echo "resolved PDK install ($GF180_VARIANT_DIR) has no libs.tech/klayout/tech/drc/run_drc.py -- the native deck needs a full gf180mcuD install (ciel enable --pdk-family gf180mcu -l gf180mcu_fd_pr $(tr -d '[:space:]' < sim/lib/pdk_pin.txt))" >&2
    exit 1
  }
  mkdir -p "$WORK/native"
  uv run --with docopt --with klayout python3 "$RUN_DRC" --macro_gen --variant=D \
    --run_dir="$WORK/native" --path="$COLUMN_DIR/io_slice.gds" > "$WORK/native/macro_gen.log" 2>&1 \
    || { cat "$WORK/native/macro_gen.log" >&2; exit 1; }
  NATIVE=(--engine klayout --deck-file "$WORK/native/main.drc"
          --deck-var feol=true --deck-var beol=true --deck-var metal_top=11K
          --deck-var metal_level=5LM --deck-var mim_option=B --deck-var offgrid=true
          --deck-var connectivity=false --expect-rule-categories 640)
  for target in "precharge-slice:$COLUMN_DIR/precharge_slice.gds" \
                "io-slice:$COLUMN_DIR/io_slice.gds" \
                "abut:$WORK/column_abut.gds"; do
    name="${target%%:*}"
    gds="${target#*:}"
    klt drc "${NATIVE[@]}" --format json "$gds" > "$WORK/native-$name-raw.json"
    # `deck` names the materialized deck script, which lives under $WORK; the
    # honest value is which PDK invocation produced it, not a scratch path.
    NATIVE_SET=(--set 'deck=main.drc (gf180mcuD tech/drc/run_drc.py --macro_gen --variant=D)')
    if [ "$name" = abut ]; then
      NATIVE_SET+=(--set "file=$ABUT_FILE_NOTE")
    fi
    commit_report "$WORK/native-$name-raw.json" "$OUT/drc-native-column-$name.json" \
      "${NATIVE_SET[@]}" \
      --print "drc-native-column-$name: {status} | violations: {violation_count}"
  done
fi
}

# --- 1-5. bitcell + array core, then ERC (issues #23, #124, #159) -----------
run_erc() {
hr "5. ERC: array supply + tie read vs erc-supply-spec.json (klt erc, T1 item 11)"
# T1 item 11 (power delivery, structural), issues #124, #159 and #635. The
# declared supplies (VDD/VSS) must each resolve to exactly ONE electrical
# island, and every declared tie (ties[]: the Nwell/VDD tap and the undrawn-well
# substrate/VSS tap) must be CHECKED and satisfied. erc_finding_count counts
# erc.unconnected_net/erc.supply_short/erc.missing_tie findings -- zero is the
# pass condition, not the report's top-level status (which reads "not_checked"
# because antenna limits are not graded; the antenna half of the report is
# distinct from connectivity). A zero count only counts if erc_coverage lists
# each tie as checked and none as skipped: a tie reported degenerate lands in
# erc_coverage.skipped[] and is NOT evidence.
#
# Minted under the pinned released klt (`signoff/klt-version`) with
# `--findings-only --omit-antenna-tables`: klt emits valid machine-readable
# `{id, reason}` coverage work records directly (~707 KB, under the 8 MiB
# tracked-tree cap) with zero post-hoc collapsing, keeping `erc_coverage`,
# `nets`, `erc_findings`, `erc_status`, `ties_disclosure` and `provenance`
# identical to the full unabridged run. (The historical klt-0.6.0 abridgement
# that replaced `coverage` arrays with placeholder strings is archived under
# `layout/reports/pre-issue-635/`; the unabridged ~30 MB full run without
# `--findings-only` is stored via `klt artifact` and pinned in
# `layout/reports/erc-array-full.manifest.json`.)
  ERC_SPEC=layout/sram_256x32/erc-supply-spec.json
  run_supply_erc "$ARRAY_GDS" "$ERC_SPEC" erc-array-supply 'status: '
}

run_core_and_erc() {
hr "1. DRC: bitcell (klt drc --deck gf180mcu)"
klt drc --deck gf180mcu --format json "$BITCELL_GDS" > "$WORK/drc-bitcell-raw.json"
commit_report "$WORK/drc-bitcell-raw.json" "$OUT/drc-bitcell.json" \
  --print 'status: {status} | violations: {violation_count}'

hr "2. DRC: full 256x32 array (klt drc --deck gf180mcu, ~30-60s)"
klt drc --deck gf180mcu --format json "$ARRAY_GDS" > "$WORK/drc-array-raw.json"
commit_report "$WORK/drc-array-raw.json" "$OUT/drc-array.json" \
  --print 'status: {status} | violations: {violation_count}'

hr "3. Extract + LVS: bitcell vs $BITCELL_REF"
klt extract --deck gf180mcu --format json "$BITCELL_GDS" -o "$WORK/bitcell.spice" > "$WORK/extract-bitcell-raw.json"
commit_report "$WORK/extract-bitcell-raw.json" "$OUT/extract-bitcell.json"
pre_extracted_lvs_request "$WORK/bitcell.spice" sram_bitcell_6t "$BITCELL_REF" > "$WORK/lvs-bitcell-request.json"
klt lvs "$WORK/lvs-bitcell-request.json" --format json > "$WORK/lvs-bitcell-raw.json"
commit_report "$WORK/lvs-bitcell-raw.json" "$OUT/lvs-bitcell.json" \
  --print 'status: {status} | mismatches: {mismatch_count}'

hr "4. Extract + LVS: full array vs $ARRAY_REF (flatten_reference -- klayout-tools#1085)"
klt extract --deck gf180mcu --format json "$ARRAY_GDS" -o "$WORK/array.spice" > "$WORK/extract-array-full.json"
commit_compact_extract "$WORK/extract-array-full.json" "$OUT/extract-array.json" 'status: '
# `klt lvs` resolves a request document's "reference.netlist" relative to
# the *request document's own directory* (verified empirically -- a
# repo-cwd-relative path here fails with "reference netlist not found",
# resolved against `$WORK`, not `$ROOT`), so the request has to carry
# `$ROOT/$ARRAY_REF` (absolute; `pre_extracted_lvs_request` prepends `$ROOT/`
# to the bare `$ARRAY_REF` passed here) for the run to work at all; `klt lvs` then echoes
# that argument back verbatim into the "reference" field of the JSON report
# below (klayout-tools#1205's response-echo behavior). Issue #109: rewrite
# just that one echoed field to the known repo-relative equivalent
# ($ARRAY_REF) before committing the report, rather than leak this host's
# absolute checkout path (previously e.g. a `.loom/worktrees/issue-N/...`
# path) -- the same "strip what shouldn't be committed" treatment this
# script's own extract-array.json step already applies to the bulk
# devices[]/nets[] arrays below.
pre_extracted_lvs_request "$WORK/array.spice" sram_256x32_array "$ARRAY_REF" flatten > "$WORK/lvs-array-request.json"
klt lvs "$WORK/lvs-array-request.json" --format json > "$WORK/lvs-array-raw.json"
commit_report "$WORK/lvs-array-raw.json" "$OUT/lvs-array.json" \
  --print 'status: {status} | mismatches: {mismatch_count}'

run_erc

run_array64

run_macro

run_macro_erc

hr "done -- reports written under $OUT/"
}

# --- dispatch (issue #500) ---------------------------------------------------
# One dispatcher instead of the old interleaved `if [ "${1:-}" != ... ]`
# guards, which ran the row-path and control blocks ahead of `--column-path`,
# kept a dead `!= "--row-path"` guard after `--row-path` had already exited,
# and silently ran the entire script on any unrecognized flag. `--native` is
# only meaningful as the second flag after `--column-path` or `--macro`.
usage() {
  cat >&2 <<'EOF'
usage: ./layout/reports/generate.sh [flag]
  (no flag)      everything: steps 0r, 0c, 0, 1-5, then array64 + macro + macro ERC
  --column-path  only step 0, the column path (#205); add --native to also
                 run it against the PDK's own DRC deck
  --row-path     only the row decoder strip (#204)
  --control      only sram_ctrl + col_decode (#246)
  --erc          only step 5, the array supply ERC (#124, #159, #635)
  --macro        only the assembled macro: DRC (#326), extract + LVS (#247), supply
                 ERC (#946); add --native to also run it against the PDK's own
                 DRC deck
  --macro-erc    only the assembled macro's supply ERC (#946)
  --array64      only the 64 x 128 array trio (#327)
EOF
}

if [ $# -gt 2 ] || { [ $# -eq 2 ] && { [ "$1" != "--column-path" ] && [ "$1" != "--macro" ] || [ "$2" != "--native" ]; }; }; then
  echo "layout/reports/generate.sh: bad arguments: $* (--native is only valid as '--column-path --native' or '--macro --native')" >&2
  usage
  exit 2
fi

# The full run is selected only by zero arguments: a single empty argument
# (e.g. an unset wrapper variable) must not fall through to a full regeneration.
if [ $# -eq 0 ]; then
  run_row_path; run_control; run_column_path ""; run_core_and_erc
  exit 0
fi

case "$1" in
  --row-path)    run_row_path ;;
  --control)     run_control ;;
  --column-path) run_column_path "${2:-}" ;;
  --erc)         run_erc ;;
  --macro)
    run_macro
    run_macro_erc
    if [ "${2:-}" = "--native" ]; then run_macro_native; fi ;;
  --macro-erc)   run_macro_erc ;;
  --array64)     run_array64 ;;
  *)             echo "layout/reports/generate.sh: unknown flag: $1" >&2; usage; exit 2 ;;
esac
