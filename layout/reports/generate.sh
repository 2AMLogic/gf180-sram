#!/usr/bin/env bash
# layout/reports/generate.sh -- issue #23 (T1 items 3/4: DRC clean, LVS
# clean). Regenerates every committed report in this directory from the
# committed layout + design sources and overwrites them in place -- these
# reports are a *current-state signoff snapshot*, not append-only evidence
# like sim/*/records/ (see layout/reports/README.md "Freshness" for why that
# distinction is deliberate here).
#
# Run from the repo root:
#     ./layout/reports/generate.sh                  # everything (step 5 is ~26 min)
#     ./layout/reports/generate.sh --column-path    # only step 0, the column path (#205)
#     ./layout/reports/generate.sh --column-path --native   # ... plus the PDK-native DRC deck
#     ./layout/reports/generate.sh --row-path       # only the row decoder strip (#204)
#     ./layout/reports/generate.sh --control        # only sram_ctrl + col_decode (#246)
#     ./layout/reports/generate.sh --macro          # only the assembled macro: DRC, extract, LVS (#326, #247)
#     ./layout/reports/generate.sh --array64        # only the 64 x 128 array trio (#327)
#
# Unknown flags (and --native without --column-path) are rejected with a
# usage message on stderr and exit status 2 (issue #500).
#
# Requires: klt (klayout-tools) on PATH, python3. No PDK install needed --
# klt's curated gf180mcu deck is bundled, same as layout/verify.sh.
#
# Steps 3-4 (klt lvs, T1 item 4) additionally need a klt that records LVS
# `provenance.input.content_hash` -- klayout-tools#1969-era or later; the
# released 0.5.0 predates it and would mint LVS reports whose input pin is
# `null`, silently regressing the signoff manifest's item-4 citation back
# to `stale_evidence` (issue #128 minted the committed reports with a
# post-#1969 checkout klt). Re-minting the LVS pair alone, ERC-style, is:
# bump PATH to a post-#1969 klt and re-run the step 3-4 blocks below.
#
# Step 5 (klt erc, issues #124/#159 / T1 item 11) needs the released klt
# 0.6.0 (status+provenance block, #1968; ties[] incl. well_boxes, #2255;
# erc_coverage, #2179); the committed report was minted with it. It is also
# slow on this design (~26 min on the fleet host): klt erc walks every
# gate net x stackup level over the full array (16,640 gate nets).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

OUT="layout/reports"
BITCELL_GDS=layout/bitcell/sram_bitcell_6t.gds
ARRAY_GDS=layout/sram_256x32/sram_256x32_array.gds
BITCELL_REF=design/netlist/bitcell_6t.spice
ARRAY_REF=design/netlist/sram_256x32_array.spice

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
# `report_status <out-json> --print FMT` is the read-only half, for a status
# line printed from a report some earlier call already committed.
REPORT_PY="$OUT/commit_report.py"
commit_report() {
  python3 "$REPORT_PY" commit "$1" "$2" --root "$ROOT" --work "$WORK" "${@:3}"
}
report_status() { python3 "$REPORT_PY" status "$@"; }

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
  commit_report "$WORK/drc-$cell-raw.json" "$OUT/drc-$prefix.json"
  klt extract --deck gf180mcu --format json "$gds" -o "$WORK/$cell.spice" > "$WORK/extract-$cell-raw.json"
  commit_report "$WORK/extract-$cell-raw.json" "$OUT/extract-$prefix.json"
  cat > "$WORK/lvs-$cell-request.json" <<EOF
{"layout":{"file":"$ROOT/$gds","deck":"gf180mcu","top":"$cell"},
 "reference":{"netlist":"$ROOT/design/netlist/$cell.spice","form":"subckt-call"},
 "options":{"flatten_reference":true}}
EOF
  klt lvs "$WORK/lvs-$cell-request.json" --format json > "$WORK/lvs-$cell-raw.json"
  commit_report "$WORK/lvs-$cell-raw.json" "$OUT/lvs-$prefix.json" \
    --print "$cell LVS status: {status} | mismatches: {mismatch_count} | errors: {error_count}"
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
# step 3's bitcell request -- and the nets of the schematic's top subcircuit
# are paired for the comparer from connectivity. That needs a klt carrying
# klayout-tools#9136, which no release had when lvs-macro.json was first
# minted; the report's provenance.klt_reinstall_spec names the build.
MACRO_GDS=layout/macro/sram_256x32.gds
MACRO_REF=design/netlist/sram_256x32.spice
# What lvs-macro.json's inputs are, in terms of the committed files. Neither of
# its two recorded hashes (environment.layout_sha256, reference_sha256) is a
# committed file's, so the note names both committed inputs -- the GDS by the
# report that does bind it, the netlist by its own sha256, filled in below.
MACRO_LVS_NOTE='layout input `macro-leafpins.gds` is a scratch copy of the committed layout/macro/sram_256x32.gds (the file extract-macro.json binds by content hash) with the five bitcell pin texts restored in its sram_bitcell_6t cell (layout/macro/lvs_inputs.py asserts the drawing layers identical to layout/bitcell/sram_bitcell_6t.gds), and `macro-with-stub.spice` is design/netlist/sram_256x32.spice (sha256 __SHA256__) with .subckt bitcell_6t replaced by a pin-only stub at its 8,192 calls. environment.layout_sha256, environment.reference_sha256 and provenance.input.content_hash therefore hash the scratch copies, not the committed files. The 8,192 bitcells are black boxes here (abstracted_cells): their 49,152 transistors are compared once, by lvs-bitcell.json. hints.same_nets (same_nets_applied) are the pairs layout/macro/lvs_hints.py derives from connectivity; the `$<id>` layout names belong to this one extraction. Regenerate via layout/reports/generate.sh --macro.'
run_macro() {
hr "0m. macro (issues #326, #247): DRC, extract, LVS"
klt drc --deck gf180mcu --format json "$MACRO_GDS" > "$WORK/drc-macro-raw.json"
commit_report "$WORK/drc-macro-raw.json" "$OUT/drc-macro.json" \
  --print 'drc-macro: {status} | violations: {violation_count}'
# Every transistor of the committed GDS, bitcells included (~2 min): the one
# macro report whose input hash is the committed file's own.
klt extract --deck gf180mcu --format json "$MACRO_GDS" -o "$WORK/macro-flat.spice" \
  > "$WORK/extract-macro-full.json"
commit_report "$WORK/extract-macro-full.json" "$OUT/extract-macro.json" \
  --drop devices --drop nets \
  --set-format '_note=devices[]/nets[] omitted from this committed report ({device_count} devices / {net_count} nets -- see device_count/device_counts/net_count/pin_count above); full output reproducible via layout/reports/generate.sh --macro' \
  --print 'extract-macro: {status} | devices: {device_count} | nets: {net_count} | pins: {pin_count}'
bash layout/macro/lvs.sh "$WORK"
commit_report "$WORK/lvs-macro-raw.json" "$OUT/lvs-macro.json" \
  --set "_note=${MACRO_LVS_NOTE/__SHA256__/$(sha256sum "$MACRO_REF" | cut -d' ' -f1)}" \
  --print 'lvs-macro: {status} | mismatches: {mismatch_count} | errors: {error_count}'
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
KLT64=(uvx --from "klayout-tools==$(cat "$ROOT/signoff/klt-version")" --with klayout==0.30.12 klt)
"${KLT64[@]}" drc --deck gf180mcu --format json "$ARRAY64_GDS" > "$WORK/drc-array64-raw.json"
commit_report "$WORK/drc-array64-raw.json" "$OUT/drc-array-64x128.json" \
  --print 'drc-array-64x128: {status} | violations: {violation_count}'
"${KLT64[@]}" extract --deck gf180mcu --format json "$ARRAY64_GDS" -o "$WORK/array64.spice" > "$WORK/extract-array64-full.json"
# Same bulk omission step 4 applies to the 256 x 32 extract (8,192 bitcells
# either way -- ~18 MB unabridged): drop devices[]/nets[], keep every other
# field incl. counts and provenance. `netlist_path` names the scratch extract,
# and the $WORK rewrite collapses it to its basename -- a temp-dir name that
# `netlist_sha256`/`provenance.input.content_hash` are what actually pin.
commit_report "$WORK/extract-array64-full.json" "$OUT/extract-array-64x128.json" \
  --drop devices --drop nets \
  --set-format '_note=devices[]/nets[] omitted from this committed report ({device_count} devices / {net_count} nets -- see device_count/net_count/pin_count above); full output reproducible via layout/reports/generate.sh --array64' \
  --print 'extract-array-64x128: {status} | devices: {device_count} | nets: {net_count} | pins: {pin_count}'
# `reference.netlist` must stay absolute for the run to work at all (klt lvs
# resolves it against the request document's own directory -- see step 4's
# comment); commit_report rewrites the echoed `reference` to its repo-relative
# form. `layout` names the scratch extract, NOT the committed GDS: its hash
# does not bind the GDS (the #285 defect, disclosed in layout/reports/README.md),
# so the _note states what the layout input actually binds to and the report
# cannot be read as GDS-fresh evidence.
cat > "$WORK/lvs-array64-request.json" <<EOF
{"layout":{"netlist":"$WORK/array64.spice","top":"sram_64x128_array"},
 "reference":{"netlist":"$ROOT/$ARRAY64_REF","form":"subckt-call"},
 "options":{"flatten_reference":true}}
EOF
"${KLT64[@]}" lvs "$WORK/lvs-array64-request.json" --format json > "$WORK/lvs-array64-raw.json"
commit_report "$WORK/lvs-array64-raw.json" "$OUT/lvs-array-64x128.json" \
  --set '_note=layout input is the scratch extracted netlist array64.spice (klt extract of the committed GDS into a temp dir at generation time): environment.layout_sha256 and provenance.input.content_hash hash that scratch netlist, not the GDS, and environment.extracted_netlist is null -- nothing in this report binds it to layout/sram_64x128/sram_64x128_array.gds (issue #285). Regenerate via layout/reports/generate.sh --array64.' \
  --print 'lvs-array-64x128: {status} | mismatches: {mismatch_count} | errors: {error_count}'
}

run_row_path() {
hr "0r. row path (issue #204): DRC, extract, LVS"
run_flat_block "$ROW_GDS" row_path row-path
report_status "$OUT/drc-row-path.json" \
  --print 'drc-row-path: {status} | violations: {violation_count}'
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
  report_status "$OUT/drc-$name.json" \
    --print "drc-$name: {status} | violations: {violation_count}"
done
}

run_column_path() {
hr "0. column path (issue #205): DRC, extract, LVS, bit-line seam"
for cell in precharge_slice io_slice; do
  name="${cell//_/-}"
  run_flat_block "$COLUMN_DIR/$cell.gds" "$cell" "column-$name"
done
klt drc --deck gf180mcu --format json "$COLUMN_DIR/column_band.gds" > "$WORK/drc-column-band-raw.json"
commit_report "$WORK/drc-column-band-raw.json" "$OUT/drc-column-band.json"
uv run --with klayout python3 "$COLUMN_DIR/generate.py" --abut layout/sram_64x128/sram_64x128_array.gds -o "$WORK/column_abut.gds"
klt drc --deck gf180mcu --format json "$WORK/column_abut.gds" > "$WORK/drc-column-abut-raw.json"
commit_report "$WORK/drc-column-abut-raw.json" "$OUT/drc-column-abut.json" \
  --set "file=$ABUT_FILE_NOTE"
for f in precharge-slice io-slice band abut; do
  report_status "$OUT/drc-column-$f.json" \
    --print "drc-column-$f: {status} | violations: {violation_count}"
done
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
cat > "$WORK/lvs-bitcell-request.json" <<EOF
{"layout":{"netlist":"$WORK/bitcell.spice","top":"sram_bitcell_6t"},
 "reference":{"netlist":"$ROOT/$BITCELL_REF","form":"subckt-call"}}
EOF
klt lvs "$WORK/lvs-bitcell-request.json" --format json > "$WORK/lvs-bitcell-raw.json"
commit_report "$WORK/lvs-bitcell-raw.json" "$OUT/lvs-bitcell.json" \
  --print 'status: {status} | mismatches: {mismatch_count}'

hr "4. Extract + LVS: full array vs $ARRAY_REF (flatten_reference -- klayout-tools#1085)"
klt extract --deck gf180mcu --format json "$ARRAY_GDS" -o "$WORK/array.spice" > "$WORK/extract-array-full.json"
# The full per-device/per-net report is ~18 MB (49,152 devices) -- not
# useful to commit verbatim. Keep every field except the two bulk arrays;
# device_count/net_count/pin_count (still present) already summarize them.
commit_report "$WORK/extract-array-full.json" "$OUT/extract-array.json" \
  --drop devices --drop nets \
  --set-format '_note=devices[]/nets[] omitted from this committed report ({device_count} devices / {net_count} nets -- see device_count/net_count/pin_count above); full output reproducible via layout/reports/generate.sh' \
  --print 'status: {status} | devices: {device_count} | nets: {net_count} | pins: {pin_count}'
# `klt lvs` resolves a request document's "reference.netlist" relative to
# the *request document's own directory* (verified empirically -- a
# repo-cwd-relative path here fails with "reference netlist not found",
# resolved against `$WORK`, not `$ROOT`), so this has to stay `$ROOT/
# $ARRAY_REF` (absolute) for the run to work at all; `klt lvs` then echoes
# that argument back verbatim into the "reference" field of the JSON report
# below (klayout-tools#1205's response-echo behavior). Issue #109: rewrite
# just that one echoed field to the known repo-relative equivalent
# ($ARRAY_REF) before committing the report, rather than leak this host's
# absolute checkout path (previously e.g. a `.loom/worktrees/issue-N/...`
# path) -- the same "strip what shouldn't be committed" treatment this
# script's own extract-array.json step already applies to the bulk
# devices[]/nets[] arrays below.
cat > "$WORK/lvs-array-request.json" <<EOF
{"layout":{"netlist":"$WORK/array.spice","top":"sram_256x32_array"},
 "reference":{"netlist":"$ROOT/$ARRAY_REF","form":"subckt-call"},
 "options":{"flatten_reference":true}}
EOF
klt lvs "$WORK/lvs-array-request.json" --format json > "$WORK/lvs-array-raw.json"
commit_report "$WORK/lvs-array-raw.json" "$OUT/lvs-array.json" \
  --print 'status: {status} | mismatches: {mismatch_count}'

hr "5. ERC: array supply + tie read vs erc-supply-spec.json (klt erc, T1 item 11, ~26 min)"
# T1 item 11 (power delivery, structural), issues #124 and #159. The declared
# supplies (VDD/VSS) must each resolve to exactly ONE electrical island, and
# every declared tie (ties[]: the Nwell/VDD tap and the undrawn-well
# substrate/VSS tap) must be CHECKED and satisfied. erc_finding_count counts
# erc.unconnected_net/erc.supply_short/erc.missing_tie findings -- zero is the
# pass condition, not the report's top-level status (which reads
# "not_checked" because klt has no transcribed gf180mcu antenna-limit table;
# the antenna half of the report is informational). A zero count only counts
# if erc_coverage lists each tie as checked and none as skipped: a tie
# reported degenerate lands in erc_coverage.skipped[] and is NOT evidence.
# Needs the released klt 0.6.0 (ties[].well_layer:null + well_boxes,
# klayout-tools#2255; tie fix klayout-tools#2186), e.g. put
#     uvx --from "klayout-tools==$(cat signoff/klt-version)" klt
# in place of `klt` below.
ERC_SPEC=layout/sram_256x32/erc-supply-spec.json
klt erc "$ARRAY_GDS" "$ERC_SPEC" --format json > "$WORK/erc-array-full.json" || test $? -eq 4
# (klt erc exits 4 when its overall status is not a clean antenna pass; this
# run's antenna half reads not_checked by design -- see above.)
# The full report is ~30 MB (16,640 gate nets x 4 stackup levels in gates[],
# plus 66,560 antenna-coverage row entries). Bulk omission, same treatment
# extract-array.json applies to devices[]/nets[]:
#  * gates[] is kept as a list (klt signoff 0.6.0 recognizes a klt erc
#    envelope by a top-level `gates` list plus `gate_role`) but truncated to
#    its first GATES_KEPT real entries, verbatim; gate_count keeps the true
#    total and _note says so. No gate data is invented.
#  * coverage (antenna) row arrays are collapsed as before.
#  * erc_coverage (connectivity -- the tie-check evidence) is kept IN FULL,
#    as are erc_status, erc_findings, erc_finding_count, ties_disclosure and
#    provenance.
#  * the abridged file is written into $WORK and committed by commit_report
#    below, so it passes the same rewrite + lint-envelope guard as every other
#    report here (issue #340) -- hence ERC_WORK, and no ERC_OUT.
ERC_WORK="$WORK" python3 - <<'PYEOF'
import json, os

GATES_KEPT = 4
d = json.load(open(os.path.join(os.environ['ERC_WORK'], 'erc-array-full.json')))
gate_count = d['gate_count']
verdicts = sorted({g['antenna_verdict'] for g in d['gates']})
cov = d['coverage']
n_checked = len(cov.get('checked', []))
n_skipped = len(cov.get('skipped', []))
n_inapplicable = len(cov.get('inapplicable', []))
skip_reasons = sorted({e.get('reason') for e in cov.get('skipped', [])})
inapp_reasons = sorted({e.get('reason') for e in cov.get('inapplicable', [])})
for key in ('checked', 'skipped', 'inapplicable'):
    n = {'checked': n_checked, 'skipped': n_skipped, 'inapplicable': n_inapplicable}[key]
    cov[key] = ['<%d entries omitted as bulk -- see _note>' % n]
d['gates'] = d['gates'][:GATES_KEPT]
d['_note'] = (
    'gates[] is truncated to its first %d of %d entries (verbatim; ~29.7 MB '
    'unabridged at this array size: %d gate nets x 4 stackup levels, every '
    'antenna_verdict reading "%s") so the envelope stays recognizable to klt '
    'signoff (top-level gates list + gate_role) -- gate_count is the true total. '
    'The antenna `coverage` row arrays are collapsed (%d checked, %d skipped all '
    'reason %s, %d inapplicable all reason %s); its scalar summary is kept. '
    '`erc_coverage` (the connectivity half: which ERC work was checked, '
    'skipped, or inapplicable -- including each declared ties[] entry) is kept '
    'in full, as are status, erc_status, erc_findings, erc_finding_count, '
    'ties_disclosure and provenance (input content_hash matching the committed '
    'GDS; spec content_hash). Full output reproducible via '
    'layout/reports/generate.sh step 5.'
) % (GATES_KEPT, gate_count, gate_count, '", "'.join(verdicts), n_checked,
     n_skipped, '/'.join(skip_reasons), n_inapplicable, '/'.join(inapp_reasons))
ordered = {k: d[k] for k in ['schema_version', 'status', 'erc_status', 'file',
                             'spec', 'pdk', 'findings_only', 'gate_role',
                             'gate_count', 'gates', 'erc_finding_count',
                             'erc_findings', 'coverage', 'erc_coverage',
                             'ties_disclosure', 'provenance', '_note']
           if k in d}
out_path = os.path.join(os.environ['ERC_WORK'], 'erc-array-supply-abridged.json')
with open(out_path, 'w') as f:
    json.dump(ordered, f, indent=2)
    f.write('\n')
print('status:', d['status'], '| gates:', d['gate_count'],
      '| erc_findings:', d['erc_finding_count'],
      '| erc_checked:', len(d['erc_coverage']['checked']),
      '| erc_skipped:', len(d['erc_coverage']['skipped']))
PYEOF
# The abridgement above is bespoke (its own key ordering and _note), so it
# stays python -- but the file it produces is still committed through the one
# guarded path, which is what makes README.md's "every report in this
# directory is scrubbed and linted, without exception" true.
commit_report "$WORK/erc-array-supply-abridged.json" "$OUT/erc-array-supply.json"

run_array64

run_macro

hr "done -- reports written under $OUT/"
}

# --- dispatch (issue #500) ---------------------------------------------------
# One dispatcher instead of the old interleaved `if [ "${1:-}" != ... ]`
# guards, which ran the row-path and control blocks ahead of `--column-path`,
# kept a dead `!= "--row-path"` guard after `--row-path` had already exited,
# and silently ran the entire script on any unrecognized flag. `--native` is
# only meaningful as the second flag after `--column-path`.
usage() {
  cat >&2 <<'EOF'
usage: ./layout/reports/generate.sh [flag]
  (no flag)      everything: steps 0r, 0c, 0, 1-5, then array64 + macro
  --column-path  only step 0, the column path (#205); add --native to also
                 run it against the PDK's own DRC deck
  --row-path     only the row decoder strip (#204)
  --control      only sram_ctrl + col_decode (#246)
  --macro        only the assembled macro: DRC (#326), extract + LVS (#247)
  --array64      only the 64 x 128 array trio (#327)
EOF
}

if [ $# -gt 2 ] || { [ $# -eq 2 ] && { [ "$1" != "--column-path" ] || [ "$2" != "--native" ]; }; }; then
  echo "layout/reports/generate.sh: bad arguments: $* (--native is only valid as '--column-path --native')" >&2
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
  --macro)       run_macro ;;
  --array64)     run_array64 ;;
  *)             echo "layout/reports/generate.sh: unknown flag: $1" >&2; usage; exit 2 ;;
esac
