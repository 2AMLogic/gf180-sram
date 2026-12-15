#!/usr/bin/env bash
# Regenerate the committed layout and re-run every check layout/README.md
# reports a number for. Run from the repo root:
#
#     ./layout/verify.sh            # bitcell + 3x3 tile + full arrays + column path + macro LVS
#     ./layout/verify.sh --quick    # skip the full-array, column-seam and macro DRC/LVS steps (minutes)
#
# Any other argument (a typo, an empty argument, a trailing one) is rejected
# with a usage message on stderr and exit status 2 before anything is
# regenerated (issue #742).
#
# This is a *layout self-check*, not the signoff flow: DRC/LVS/PEX sign-off
# evidence (with a recorded, append-only evidence trail) is issue #23's job.
# Nothing here writes into sim/.
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
usage: ./layout/verify.sh [--quick]
  (no argument)  everything: steps 1-12, the full arrays' DRC/LVS, the column
                 seam and the macro LVS (~40 min)
  --quick        stop after step 5f: bitcell, 3x3 tile, column path, row strip
                 and the macro pin check only (~1 min)
EOF
}

if [ $# -gt 1 ]; then
  echo "layout/verify.sh: bad arguments: $* (at most one argument, --quick)" >&2
  usage
  exit 2
fi

# The full run is selected only by zero arguments, and --quick only as the
# single argument: a typo (--quik), an empty argument (an unset wrapper
# variable) or a trailing argument must not start a ~40 min regeneration
# (issue #742; the same contract as layout/reports/generate.sh, issue #500).
QUICK=0
if [ $# -eq 1 ]; then
  case "$1" in
    --quick) QUICK=1 ;;
    *)       echo "layout/verify.sh: unknown flag: '$1'" >&2; usage; exit 2 ;;
  esac
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# shellcheck source=lvs_request.sh
source "$ROOT/layout/lvs_request.sh"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

PY="uv run --with klayout python3"
BITCELL_GDS=layout/bitcell/sram_bitcell_6t.gds
ARRAY_GDS=layout/sram_256x32/sram_256x32_array.gds
COLUMN_DIR=layout/periphery/column
PRECHARGE_GDS=$COLUMN_DIR/precharge_slice.gds
IO_GDS=$COLUMN_DIR/io_slice.gds
BAND_GDS=$COLUMN_DIR/column_band.gds
ARRAY64_GDS=layout/sram_64x128/sram_64x128_array.gds
ROW_GDS=layout/periphery/row/row_path.gds
CTRL_DIR=layout/periphery/control
CTRL_GDS=$CTRL_DIR/sram_ctrl.gds
COLDEC_GDS=$CTRL_DIR/col_decode.gds
MACRO_DIR=layout/macro
MACRO_GDS=$MACRO_DIR/sram_256x32.gds

hr() { printf '\n=== %s ===\n' "$1"; }

hr "1. regenerate (determinism: the committed GDS must not change)"
$PY layout/bitcell/generate.py
$PY layout/sram_256x32/generate.py
$PY $COLUMN_DIR/generate.py
# The ratified 4:1 organization (spec/periphery-architecture.md): same
# generator, 64 rows x 128 cols (issue #204).
$PY layout/sram_256x32/generate.py --rows 64 --cols 128 \
  --top-name sram_64x128_array -o "$ARRAY64_GDS"
# The row-decoder + wordline-driver strip (issue #204).
$PY layout/periphery/row/generate.py
# The control block and the column decoder (issue #246).
$PY $CTRL_DIR/generate.py
# The macro: every block above placed and wired into one top cell (issue #326).
$PY $MACRO_DIR/generate.py
GENERATED_GDS="$BITCELL_GDS $ARRAY_GDS $ARRAY64_GDS $PRECHARGE_GDS $IO_GDS $BAND_GDS $ROW_GDS $CTRL_GDS $COLDEC_GDS $MACRO_GDS"
if git diff --quiet -- $GENERATED_GDS; then
  echo "PASS: re-running the generators reproduced the committed GDS byte-for-byte"
else
  echo "FAIL: regenerated GDS differs from the committed GDS"
  git diff --stat -- $GENERATED_GDS
  exit 1
fi

hr "2. layout hygiene (klt precheck, 5 nm grid)"
klt precheck --deck gf180mcu --grid-um 0.005 "$BITCELL_GDS"
klt precheck --deck gf180mcu --grid-um 0.005 "$ARRAY_GDS"
klt precheck --deck gf180mcu --grid-um 0.005 "$ARRAY64_GDS"
for gds in "$PRECHARGE_GDS" "$IO_GDS" "$BAND_GDS" "$ROW_GDS" "$CTRL_GDS" "$COLDEC_GDS" "$MACRO_GDS"; do
  klt precheck --deck gf180mcu --grid-um 0.005 "$gds"
done

hr "3. DRC: bitcell (klt drc --deck gf180mcu)"
klt drc --deck gf180mcu "$BITCELL_GDS"

hr "4. DRC: 3x3 abutment tile (proves tiling adds no violation)"
$PY layout/sram_256x32/generate.py --rows 3 --cols 3 -o "$WORK/tile3x3.gds" >/dev/null
klt drc --deck gf180mcu "$WORK/tile3x3.gds"

hr "5. device extraction + LVS: bitcell vs design/netlist/bitcell_6t.spice"
klt extract --deck gf180mcu "$BITCELL_GDS" -o "$WORK/bitcell.spice"
klt lvs "$(pre_extracted_lvs_request "$WORK/bitcell.spice" sram_bitcell_6t design/netlist/bitcell_6t.spice)"

hr "5b. DRC: column path -- both slices and the 32-slice bands (issue #205)"
for gds in "$PRECHARGE_GDS" "$IO_GDS" "$BAND_GDS"; do
  klt drc --deck gf180mcu "$gds"
done

hr "5c. LVS (inline extraction): column slices vs design/netlist/{precharge,io}_slice.spice"
# The reference netlists are hierarchical (dff -> inv/tg_s); the layout is
# drawn flat per slice, so the reference is flattened (same option, and the same
# disclosed topology.flattened warning, as the array LVS -- see README). The
# layout side is extracted inline (layout.file + deck): only that form carries
# the drawn labels `net.supply_fragmented` needs, which matters here because
# each slice has several same-net supply rails.
for cell in precharge_slice io_slice; do
  klt lvs "$(flat_block_lvs_request "$COLUMN_DIR/$cell.gds" "$cell")"
done

hr "5d. DRC + LVS (inline extraction): row decoder / wordline-driver strip vs design/netlist/row_path.spice (issue #204)"
# Strip only: 16 predecoders + 64 rowdrv, one flat cell. This says nothing about
# the strip fitting the array or the wordline RC (README "Row path").
klt drc --deck gf180mcu "$ROW_GDS"
klt lvs "$(flat_block_lvs_request "$ROW_GDS" row_path)"

hr "5e. DRC + LVS (inline extraction): sram_ctrl and col_decode vs design/netlist/{sram_ctrl,col_decode}.spice (issue #246)"
# Block level only: two flat cells, each its own top. Says nothing about timing,
# delay-chain calibration or parasitics, nor about how the macro places or routes
# to the pins (README "Control block and column decoder").
for cell in sram_ctrl col_decode; do
  klt drc --deck gf180mcu "$CTRL_DIR/$cell.gds"
  klt lvs "$(flat_block_lvs_request "$CTRL_DIR/$cell.gds" "$cell")"
done

hr "5f. macro pins: GDS labels vs the #198 pin list (issue #326)"
# 107 signals on Metal2 along the bottom edge + VDD/VSS Metal3 straps on the top edge;
# fails on any missing, extra or duplicate label.
$PY $MACRO_DIR/check_pins.py

if [ "$QUICK" = "1" ]; then
  hr "skipped (--quick): macro DRC and LVS, full-array DRC and extraction, column-seam DRC"
  exit 0
fi

hr "6. DRC: full 256x32 array (~1 min)"
klt drc --deck gf180mcu "$ARRAY_GDS"

hr "7. device extraction: full 256x32 array (~1.5 min)"
klt extract --deck gf180mcu "$ARRAY_GDS" -o "$WORK/array.spice"

hr "8. DRC: full 64x128 array (~1 min)"
klt drc --deck gf180mcu "$ARRAY64_GDS"

hr "9. device extraction + LVS: full 64x128 array vs design/netlist/sram_64x128_array.spice"
klt extract --deck gf180mcu "$ARRAY64_GDS" -o "$WORK/array64.spice"
klt lvs "$(pre_extracted_lvs_request "$WORK/array64.spice" sram_64x128_array design/netlist/sram_64x128_array.spice flatten)"

hr "10. DRC: column bands abutted to the committed 64x128 array (bit-line seam, ~1 min)"
# #202 row 1: the 4:1 array is 64 rows x 128 columns (committed, step 8).
# `generate.py --abut` places io_slice x32 under it and precharge_slice x32
# above it at the array's own column x, so the Metal1 bit-line seam (and the
# first/last slice against the array's edges) is checked in one run. The
# composite is a scratch file; only its inputs are committed.
$PY $COLUMN_DIR/generate.py --abut "$ARRAY64_GDS" -o "$WORK/column_abut.gds" >/dev/null
klt drc --deck gf180mcu "$WORK/column_abut.gds"

hr "11. DRC: the macro, hierarchical top cell sram_256x32 (~1 min)"
klt drc --deck gf180mcu "$MACRO_GDS"

hr "12. extraction + LVS: the macro vs design/netlist/sram_256x32.spice, then a cut CLK wire as the negative control (issue #247; ~2 min)"
# The bitcell is a black box on both sides -- step 5 compares it once -- and the
# nets of the schematic's top subcircuit are paired for the comparer from
# connectivity: a flat compare of the ~53k-device macro reaches no verdict.
# macro/lvs.sh owns the pipeline and prints both verdicts.
bash $MACRO_DIR/lvs.sh "$WORK" --cut
