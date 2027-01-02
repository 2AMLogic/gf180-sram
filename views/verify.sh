#!/usr/bin/env bash
# Regenerate the socket descriptors + LEF abstracts (the storage-array core's
# and the full 1RW macro's), the Liberty timing views, re-run every check
# views/README.md reports a number for, and re-run the PDK-free behavioural
# model check (issue #468). Run from the repo root:
#
#     ./views/verify.sh
#
# Mirrors layout/verify.sh's own "regenerate, diff, re-check" shape. This is
# a *views self-check*, not a substitute for reading views/README.md's own
# "Pin geometry" section on what geometry_source: synthesized/none mean here.
# Steps 1-5 use the PDK (step 4, views/check_lef.py, needs only the klayout
# module). Step 6 (views/check_model.sh) is PDK-free. Step 7 uses python3
# for the repository parser, uvx for klt, and openroad plus the PDK's tech
# LEF for OpenSTA. SKIP_LIBERTY_STA=1 skips only the OpenSTA read.
# Step 8 uses python3 to check the committed route of one macro instance
# (views/route/, issue #855). Run views/route/run.sh to regenerate the route.
# The full macro's LEF is klt lef-abstract's output with the antenna areas
# views/antenna.py measures on the GDS added to its signal pins (issue #1059,
# spec/antenna-decision.md): the pinned klt writes none, so the committed LEF is
# compared with the two-step result, not with klt's file alone. Step 4 makes
# that comparison and the checks of the committed LEF from one measurement of
# the GDS (issue #1723).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

PY="uv run --with klayout python3"
# Released klt from a repo pin, never the klt already on the host: the repo
# pin (signoff/klt-version) for socket-check, and views/klt-lef-version for
# lef-abstract, whose 0.8.0 output wrote FOREIGN <macro> 0 0 for a block not
# drawn at the origin (klayout-tools#9153).
KLT_VERSION="$(cat "$ROOT/signoff/klt-version")"
KLT="uvx --from klayout-tools==$KLT_VERSION klt"
LEF_KLT_VERSION="$(cat "$ROOT/views/klt-lef-version")"
LEF_KLT="uvx --from klayout-tools==$LEF_KLT_VERSION klt"
CELL_LIBRARY=gf180mcu_fd_sc_mcu9t5v0
PDK_VARIANT=gf180mcuD

hr() { printf '\n=== %s ===\n' "$1"; }

# The two committed views: the storage-array core (issue #120) and the full
# 1RW macro abstracted from layout/macro/sram_256x32.gds (issue #199).
ARRAY=sram_256x32_array
MACRO=sram_256x32
MACRO_GDS=layout/macro/sram_256x32.gds

# Every verdict a klt lef-abstract report must carry for its LEF to be an
# abstract a router can use: every declared pin found on drawn metal (an
# unroutable pin has no PORT at all), the file's own structural self-check,
# and the supply-pin verdict. Exits 1 naming anything that does not hold.
require_abstract_verdicts() { # report label
  python3 - "$1" "$2" <<'EOF'
import json
import sys

report = json.load(open(sys.argv[1]))
problems = []
if report["unroutable_pins"]:
    problems.append(f"unroutable_pins is not empty: {report['unroutable_pins']}")
undrawn = [pin["name"] for pin in report["pins"] if pin["geometry_source"] != "drawn"]
if undrawn:
    problems.append(f"{len(undrawn)} pin(s) not drawn, e.g. {undrawn[:6]}")
if report["warnings"]:
    problems.append(f"warnings: {report['warnings'][:3]}")
if report["self_check"]["status"] != "pass":
    problems.append(f"self_check: {report['self_check']}")
if report["power_pins"]["status"] != "pass":
    problems.append(f"power_pins: {report['power_pins']}")
print(f"{sys.argv[2]}: {report['pin_count']} pins, {report['obs_shape_count']} OBS shapes, "
      f"unroutable_pins {report['unroutable_pins']}, self_check {report['self_check']['status']}, "
      f"power_pins {report['power_pins']['status']}")
for problem in problems:
    print("FAIL: " + problem)
sys.exit(1 if problems else 0)
EOF
}

# Byte comparison of a regenerated file with its committed copy. On a mismatch,
# show the first 60 lines of the diff and return 1: the diff is diagnostic only,
# so its status (SIGPIPE when head stops reading early) must not replace ours.
compare_bytes() { # fresh committed pass-message fail-message
  if cmp -s "$1" "$2"; then
    echo "PASS: $3"
  else
    echo "FAIL: $4"
    diff "$1" "$2" | head -60 || true
    return 1
  fi
}

# klt socket-check + klt lef-abstract of one committed view, each re-run and
# the LEF compared byte for byte. The descriptor itself was regenerated in
# step 1. The full macro's LEF is compared in step 4, which adds the antenna
# areas to klt's output first.
check_view() { # step name gds
  local step=$1 name=$2 gds=$3
  local socket="views/$name.socket.json" lef="views/$name.lef"

  hr "$step. $name: klt socket-check (released klt $KLT_VERSION)"
  $KLT socket-check "$gds" --socket "$socket" --format json > "$WORK/$name.socket-check.json"
  # The PASS line's pin count is that of the descriptor just checked.
  python3 -c '
import json, sys

status = json.load(sys.stdin)["status"]
if status != "pass":
    print(f"FAIL: klt socket-check status={status} (expected pass)")
    sys.exit(1)
pins = len(json.load(open(sys.argv[1]))["pins"])
print(f"PASS: klt socket-check status=pass (outline + all {pins} pins)")
' "$socket" < "$WORK/$name.socket-check.json"

  hr "$step. $name: klt lef-abstract (released klt $LEF_KLT_VERSION)"
  $LEF_KLT lef-abstract "$gds" \
    --socket "$socket" \
    --macro-name "$name" \
    --cell-library "$CELL_LIBRARY" \
    --class BLOCK \
    --pdk "$PDK_VARIANT" \
    --format json \
    -o "$WORK/$name.regen.lef" > "$WORK/$name.lef-abstract.json"
  echo "wrote $WORK/$name.regen.lef"
  require_abstract_verdicts "$WORK/$name.lef-abstract.json" "$name"
  # The pinned klt lef-abstract writes no antenna statement (#2430), so
  # the macro's output is not the committed LEF until step 4 has added them.
  if [[ "$name" == "$MACRO" ]]; then
    return 0
  fi

  compare_bytes "$WORK/$name.regen.lef" "$lef" \
    "regenerated LEF is byte-identical to the committed $lef" \
    "regenerated LEF differs from the committed $lef"
}

hr "1. regenerate the socket descriptors in scratch (determinism: must match the checkout)"
# Generate into $WORK so the descriptors under test are never overwritten.
$PY views/gen_socket.py \
  --out "$WORK/$ARRAY.socket.json" \
  --macro-out "$WORK/$MACRO.socket.json"
for name in "$ARRAY" "$MACRO"; do
  socket="views/$name.socket.json"
  compare_bytes "$WORK/$name.socket.json" "$socket" \
    "regenerated $socket is byte-identical to the committed descriptor" \
    "regenerated $socket differs from the committed descriptor"
done

check_view 2 "$ARRAY" layout/sram_256x32/sram_256x32_array.gds
check_view 3 "$MACRO" "$MACRO_GDS"

hr "4. $MACRO: the LEF against the GDS, the #198 pin list and the model (views/check_lef.py)"
# First add the antenna areas measured on the GDS to step 3's klt output and
# compare the result byte for byte with the committed LEF. Then, from the same
# measurement, independently compare the delivered FOREIGN offset with the GDS lower-left,
# the pin set with the ratified interface, the GDS pin labels with that set
# and with the metal under them, each DIRECTION against
# views/sram_256x32.v, every PIN + OBS coordinate against the drawn metal
# with the GDS origin subtracted, and each signal pin's ANTENNAGATEAREA and
# ANTENNADIFFAREA with the area measured on the GDS; --controls then requires
# the antenna check to report a gate area 0.01 um^2 off, a missing diffusion
# area and a statement on VDD. No PDK.
$PY views/check_lef.py --gds "$MACRO_GDS" --abstract "$WORK/$MACRO.regen.lef" --controls

hr "5. $MACRO: the committed reports carry the verdicts just regenerated"
# The two reports under views/reports/ carry host-specific provenance (klt and
# klayout versions, PDK content hashes, the resolved tech LEF path) that is
# expected to vary by install, so they are not diffed. Everything else in them
# must equal this run's.
python3 views/compare_reports.py \
  "$WORK/$MACRO.socket-check.json" "views/reports/$MACRO.socket-check.json" \
  "$WORK/$MACRO.lef-abstract.json" "views/reports/$MACRO.lef-abstract.json"

hr "6. behavioural model (PDK-free): pin check + self-checking Icarus bench"
./views/check_model.sh

hr "7. Liberty timing views: regenerate (twice), check with klt, and read in OpenSTA"
# views/check_liberty.py --fresh regenerates the views twice, requires both
# runs and the committed files to be byte-identical, and reads every file
# back with its own Liberty parser (also in CI: npm run test:liberty).
# klt reads the same files beside the macro LEF and must reject both controls.
# OpenSTA reads each view
# beside the macro LEF and must list the coverage report's arcs and values
# (needs openroad on PATH and the PDK's tech LEF; SKIP_LIBERTY_STA=1 skips).
python3 views/check_liberty.py --fresh
python3 views/check_liberty_klt.py
if [[ "${SKIP_LIBERTY_STA:-0}" == "1" ]]; then
  echo "SKIP: SKIP_LIBERTY_STA=1 -- the OpenSTA read of the Liberty views was not run"
else
  python3 views/check_liberty_sta.py
fi

hr "8. routed wrapper (PDK-free): the committed route of one $MACRO instance"
# views/route/ holds one $MACRO instance placed and routed against this LEF
# (issue #855). This reads the committed DEF and reports and requires them to
# describe the LEF and GDS checked above; a regenerated LEF or GDS makes the
# route stale, and views/route/run.sh -- not this script -- re-runs it, with
# its own released klt (views/route/klt-release).
python3 views/route/gen_wrapper.py --check
python3 views/route/check_route.py

echo
echo "All views/ checks passed."
echo "(The committed LEF reports under views/reports/ carry host-specific"
echo " provenance -- klt/klayout versions, PDK content hashes -- that is"
echo " expected to vary by install. The .lef and .socket.json files, and the"
echo " Liberty views with their coverage report, are checked byte-identical;"
echo " the $MACRO reports are compared in step 5; the $ARRAY reports are"
echo " not.)"
