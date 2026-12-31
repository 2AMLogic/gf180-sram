#!/usr/bin/env bash
# design/regen_periphery.sh -- regenerate the 4:1 array + periphery schematics
# and netlist every new block with `klt netlist` (never raw xschem).
#
# Usage: design/regen_periphery.sh [--check]
#   (default)  rewrite design/*.sch, *.sym and design/netlist/*.spice
#   --check    regenerate the schematics, then verify each committed netlist
#              still matches (`klt netlist --check`, exit 3 on drift)
#
# Netlists use design/xschemrc.lvs so each sheet's .subckt is live and a wrapped
# pin list keeps its '+' continuation lines.
set -euo pipefail
cd "$(dirname "$0")/.."
export PDK_ROOT="${PDK_ROOT:-$HOME/.ciel}" PDK="${PDK:-gf180mcuD}"

python3 design/generate_array.py --rows 64 --cols 128 --out design/sram_64x128_array.sch
block_list="$(mktemp)"
trap 'rm -f -- "$block_list"' EXIT
python3 design/generate_periphery.py --outdir design --block-list "$block_list"

BLOCKS=(sram_64x128_array)
while IFS= read -r block; do
  BLOCKS+=("$block")
done < "$block_list"
extra=()
[[ "${1:-}" == "--check" ]] && extra=(--check)
for b in "${BLOCKS[@]}"; do
  klt netlist "design/$b.sch" -o "design/netlist/$b.spice" \
      --rcfile design/xschemrc.lvs "${extra[@]}" >/dev/null
done
echo "design: ${#BLOCKS[@]} netlists ${1:-regenerated}"
