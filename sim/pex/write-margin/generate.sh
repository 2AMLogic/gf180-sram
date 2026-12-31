#!/usr/bin/env bash
# sim/pex/write-margin/generate.sh -- issue #95. Regenerates the by-hand
# write-margin PEX evidence end to end:
#   1. (re)extracts a --pdk-bound parasitic netlist (./dut/generate.sh)
#   2. runs the schematic-side and extracted-side testbenches
#      (./testbench/tb_write_margin_*.spice) through the deck-mode path
#      (#437): `deck_adapter.py build` stages each leg's DUT file per unit,
#      `klt sim` runs the 27-corner grid on the batch fleet, `reduce` grades
#      it, `mint_corner_records.py` mints the append-only record, and
#      `scripts/store_artifacts.py` stores the leg's raw run outputs in the
#      fleet artifact store (issue #262)
#   3. writes the per-corner delta table, delta/<schematic-id>_vs_<extracted-id>.md,
#      from the two minted records (sim/lib/compare_corner_records.py)
#
# See ../README.md for why this by-hand workflow exists instead of `klt
# pex` itself (write-margin's bisection search has no `.meas`-only
# equivalent klt sim's request format can express), and for the deck-mode
# migration history (#230 cutover, #437 port).
#
# Run from the repo root:
#     ./sim/pex/write-margin/generate.sh
#
# Grids go through `klt sim --backend batch --wait-for-capacity 600` --
# never a local ngspice loop (host policy; sim/README.md "Staged migration
# to `klt sim` deck mode"). A leg mints its record only when its full-grid
# grading is `recorded` -- an OPEN grid refuses rather than minting a
# partially-open regeneration of append-only evidence.
#
# Each leg's raw run outputs (the `klt sim` report, the request as run, the
# reducer's grading and everything under the run's outdir) go to the fleet
# artifact store once its record is minted (issue #262, manifests/README.md):
# git keeps only the manifest and summary under manifests/artifacts/. The
# store is checked first, so a run that could not be stored refuses before
# the extraction and two fleet grids are spent; a store failure after a mint
# exits 10 and keeps the scratch tree -- never a fallback to committing the
# bytes.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"

scratch="$(mktemp -d)"
keep_scratch=0
# The scratch tree is removed on exit -- unless a store failed: the staged
# bytes are what a retry of the store needs, and the leg's record must not be
# committed without them (issue #262).
trap 'if [ "$keep_scratch" -eq 1 ]; then echo "scratch kept for a store retry: $scratch" >&2; else rm -rf "$scratch"; fi' EXIT

# One leg: build -> fleet run -> grade -> mint -> store. Invoked as a plain
# command, never captured: its progress streams, and `set -e` aborts it on any
# non-zero step before the mint -- `reduce` exits 1 on any grading but
# `recorded`, so its exit status is the gate. Only the minter's stdout is
# kept, teed to a per-leg log for record_id(). The id is read once, and the
# one the store accepted is assigned to the caller's variable named by $4.
run_leg() {
  local family="$1" leg="$2" claim="$3" id_var="$4" id
  # The leg's artifact staging tree. The run writes its unit tree straight
  # into $staged/out, so it is never copied; `klt sim` creates that directory.
  local staged="$scratch/store-$family"
  echo "--- $leg leg ($family) ---"
  python3 sim/lib/deck_adapter.py build "$family" \
    --stage-dir "$scratch/$family" \
    --request-out "$scratch/$family/request.json"

  mkdir -p "$staged"
  klt sim "$scratch/$family/request.json" \
    --backend batch --wait-for-capacity 600 \
    -o "$staged/out" \
    --report-out "$scratch/report-$family.json" --format json

  python3 sim/lib/deck_adapter.py reduce "$family" "$scratch/report-$family.json" \
    --request "$scratch/$family/request.json" \
    --outdir "$staged/out" \
    --json-out "$scratch/reduced-$family.json"

  python3 sim/lib/mint_corner_records.py "$family" "$scratch/reduced-$family.json" \
    --request "$scratch/$family/request.json" \
    --report "$scratch/report-$family.json" \
    --unit-dir "$staged/out" \
    --corner-logs-to "$staged" \
    --claim "$claim" | tee "$scratch/mint-$family.log"
  id="$(record_id "$scratch/mint-$family.log")"

  # Post-step (issue #262): the leg's raw run outputs -- what the minted
  # record's Result rows were graded from -- are stored, not committed. The
  # record id names the run, so the manifest sits beside its record. The
  # per-corner logs are minted straight into this staging tree
  # (--corner-logs-to): CI refuses a new corners/<id>/*.log as raw run
  # output. Staging and storing are one guarded group: any failure after the
  # mint, a copy or a missing unit tree included, keeps scratch and disowns
  # the record. The unit tree carries inputs the repo already holds (the
  # staged DUT, the composed deck the mint snapshots), hence --skip-committed.
  {
    [ -d "$staged/out" ] &&
    cp "$scratch/$family/request.json" "$staged/request.json" &&
    cp "$scratch/reduced-$family.json" "$staged/reduced.json" &&
    cp "$scratch/report-$family.json" "$staged/klt-sim-report.json" &&
    python3 scripts/store_artifacts.py "$family" "$id" "$staged" --skip-committed \
      --note "raw run outputs behind sim/pex/write-margin/records/$id.md ($leg leg of the by-hand PEX write-margin workflow, issue #95)"
  } || {
    echo "record $id was minted but its raw run outputs are NOT stored: do NOT commit it." >&2
    echo "once the cause is fixed, store $staged as run '$id' with --skip-committed (manifests/README.md), then commit both." >&2
    echo "if staging itself failed, re-stage request, reduced and report from $scratch first; the unit tree is $staged/out." >&2
    keep_scratch=1
    exit 10
  }
  printf -v "$id_var" '%s' "$id"
}

# record_id <mint-log> -- echo the id the minter announced. The minter
# prints `record-id: <id>` as its last line once the record is written
# (sim/lib/mint_corner_records.py); a mint log without it names no record,
# so this refuses rather than handing the comparator an empty id.
record_id() {
  local id
  id="$(awk '$1 == "record-id:" { id = $2 } END { print id }' "$1")"
  if [ -z "$id" ]; then
    echo "no record-id line in $1 -- the mint wrote no record; not comparing" >&2
    return 1
  fi
  printf '%s\n' "$id"
}

echo "=== 0/3: artifact store preflight (issue #262) ==="
python3 scripts/store_artifacts.py --preflight

echo "=== 1/3: (re)extract --pdk-bound parasitic netlist ==="
./sim/pex/write-margin/dut/generate.sh

echo
echo "=== 2/3: deck-mode 27-corner grid + record mint, per leg ==="
sch_family=pex-write-margin-schematic
run_leg "$sch_family" SCHEMATIC \
  "spec/sram.md Characterization -- write margin (write trip voltage), post-layout PEX by-hand workflow (issue #95), SCHEMATIC leg" \
  sch_record_id

ext_family=pex-write-margin-extracted
run_leg "$ext_family" EXTRACTED \
  "spec/sram.md Characterization -- write margin (write trip voltage), post-layout PEX by-hand workflow (issue #95), EXTRACTED leg" \
  ext_record_id

echo
echo "=== 3/3: compare_corner_records.py ==="
# written to scratch first: a failed comparison leaves no table in delta/
python3 sim/lib/compare_corner_records.py sim/pex/write-margin/records \
  "$sch_record_id" "$ext_record_id" write_trip_voltage_v \
  --labels schematic extracted >"$scratch/delta.md"
delta="sim/pex/write-margin/delta/${sch_record_id}_vs_${ext_record_id}.md"
mkdir -p "$(dirname "$delta")"
mv "$scratch/delta.md" "$delta"
echo "Wrote $delta"
