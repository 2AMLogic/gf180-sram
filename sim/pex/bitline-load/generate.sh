#!/usr/bin/env bash
# sim/pex/bitline-load/generate.sh -- issue #851. Regenerates the per-bit-line
# load of the macro layout of record:
#
#   extract-report.json   `klt extract --parasitics` on layout/macro/sram_256x32.gds,
#                         scoped to its 256 bit-line nets and VDD / VSS (bulk arrays
#                         omitted, see _note)
#   bitline-load.json     the per-net table and the two deck values derived from it,
#                         read by sim/macro-smoke/bl_load.py
#
# Two extraction passes, about 2.5 minutes each on one core: the macro's bit
# lines are unlabelled, so pass 1 (no parasitics) names them by what is
# attached, and pass 2 measures exactly those nets. See README.md.
#
# Run from anywhere:
#     ./sim/pex/bitline-load/generate.sh
#
# Needs klt (the version on PATH is recorded in the report's provenance) and
# python3. No PDK: the parasitic coefficients are the deck's own.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"

OUT=sim/pex/bitline-load
GDS=layout/macro/sram_256x32.gds
DERIVE="python3 $OUT/derive.py"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "== pass 1: connectivity only, to name the bit-line nets"
klt extract --deck gf180mcu --format json "$GDS" -o "$WORK/macro-flat.spice" \
  > "$WORK/plain-raw.json"
$DERIVE request "$WORK/plain-raw.json" --gds "$ROOT/$GDS" \
  --netlist-out "$WORK/macro-bitlines.pex.spice" -o "$WORK/extract-request.json"

echo "== pass 2: parasitics on those nets and VDD / VSS (ground, vertical overlap, lateral)"
klt extract "$WORK/extract-request.json" --format json > "$WORK/pex-raw.json"

# The same rule, applied to pass 2's own devices[]: fails unless the nets it
# measured are the bit lines of that very run.
$DERIVE load "$WORK/pex-raw.json" --report "$OUT/extract-report.json" -o "$OUT/bitline-load.json"

$DERIVE slim "$WORK/pex-raw.json" -o "$WORK/pex-slim.json"
python3 layout/reports/commit_report.py commit "$WORK/pex-slim.json" "$OUT/extract-report.json" \
  --root "$ROOT" --work "$WORK" \
  --drop devices --drop nets \
  --set-format '_note=devices[]/nets[] omitted from this committed report ({device_count} devices / {net_count} nets -- see device_count/net_count/pin_count above), and see _slim; parasitics.nets[] is the 256 bit-line nets, named by this extraction, and the VDD and VSS nets this run was scoped to (parasitics.parasitics_nets). Full output reproducible via sim/pex/bitline-load/generate.sh' \
  --print 'extract-report: {status} | devices: {device_count} | nets: {net_count}'
