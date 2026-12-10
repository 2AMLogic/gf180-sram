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
# Steps 1-5 need the PDK (step 4, views/check_lef.py, needs only the klayout
# module; step 7's first half needs nothing but python3 and its second half
# needs openroad plus the PDK's tech LEF); step 6 (views/check_model.sh) does
# not and can be run on its own from a fresh clone. SKIP_LIBERTY_STA=1 skips
# only the OpenSTA read of step 7.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

PY="uv run --with klayout python3"
# Released klt from the repo pin (signoff/klt-version) -- never the klt
# already on the host.
KLT_VERSION="$(cat "$ROOT/signoff/klt-version")"
KLT="uvx --from klayout-tools==$KLT_VERSION klt"
CELL_LIBRARY=gf180mcu_fd_sc_mcu9t5v0
PDK_VARIANT=gf180mcuD

hr() { printf '\n=== %s ===\n' "$1"; }

# The two committed views: the storage-array core (issue #120) and the full
# 1RW macro abstracted from layout/macro/sram_256x32.gds (issue #199).
ARRAY=sram_256x32_array
MACRO=sram_256x32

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

# klt socket-check + klt lef-abstract of one committed view, each re-run and
# the LEF compared byte for byte. The descriptor itself was regenerated in
# step 1.
check_view() { # step name gds pin_count
  local step=$1 name=$2 gds=$3 pins=$4
  local socket="views/$name.socket.json" lef="views/$name.lef"

  hr "$step. $name: klt socket-check (released klt $KLT_VERSION)"
  $KLT socket-check "$gds" --socket "$socket" --format json > "$WORK/$name.socket-check.json"
  python3 -c "import json; print(json.load(open('$WORK/$name.socket-check.json'))['status'])" \
    > "$WORK/$name.socket-check.status"
  if [ "$(cat "$WORK/$name.socket-check.status")" != "pass" ]; then
    echo "FAIL: klt socket-check status=$(cat "$WORK/$name.socket-check.status") (expected pass)"
    exit 1
  fi
  echo "PASS: klt socket-check status=pass (outline + all $pins pins)"

  hr "$step. $name: klt lef-abstract (released klt $KLT_VERSION)"
  $KLT lef-abstract "$gds" \
    --socket "$socket" \
    --macro-name "$name" \
    --cell-library "$CELL_LIBRARY" \
    --class BLOCK \
    --pdk "$PDK_VARIANT" \
    --format json \
    -o "$WORK/$name.regen.lef" > "$WORK/$name.lef-abstract.json"
  python3 views/set_lef_foreign.py "$socket" "$WORK/$name.regen.lef"
  echo "wrote $WORK/$name.regen.lef"
  require_abstract_verdicts "$WORK/$name.lef-abstract.json" "$name"

  if diff -q "$WORK/$name.regen.lef" "$lef" >/dev/null; then
    echo "PASS: regenerated LEF is byte-identical to the committed $lef"
  else
    echo "FAIL: regenerated LEF differs from the committed $lef"
    diff "$WORK/$name.regen.lef" "$lef" | head -60
    exit 1
  fi
}

hr "1. regenerate the socket descriptors in scratch (determinism: must match the checkout)"
# Generate into $WORK so the descriptors under test are never overwritten.
$PY views/gen_socket.py \
  --out "$WORK/$ARRAY.socket.json" \
  --macro-out "$WORK/$MACRO.socket.json"
for name in "$ARRAY" "$MACRO"; do
  socket="views/$name.socket.json"
  if cmp -s "$WORK/$name.socket.json" "$socket"; then
    echo "PASS: regenerated $socket is byte-identical to the committed descriptor"
  else
    echo "FAIL: regenerated $socket differs from the committed descriptor"
    diff "$WORK/$name.socket.json" "$socket" | head -60
    exit 1
  fi
done

check_view 2 "$ARRAY" layout/sram_256x32/sram_256x32_array.gds 322
check_view 3 "$MACRO" layout/macro/sram_256x32.gds 109

hr "4. $MACRO: the LEF against the GDS, the #198 pin list and the model (views/check_lef.py)"
# Independently compare the delivered FOREIGN offset with the GDS lower-left,
# the pin set with the ratified interface, each DIRECTION against
# views/sram_256x32.v, and every PIN + OBS coordinate against the drawn metal
# with the GDS origin subtracted. No PDK.
$PY views/check_lef.py

hr "5. $MACRO: the committed reports carry the verdicts just regenerated"
# The two reports under views/reports/ carry host-specific provenance (klt and
# klayout versions, PDK content hashes, the resolved tech LEF path) that is
# expected to vary by install, so they are not diffed. Everything else in them
# must equal this run's.
python3 - "$WORK/$MACRO.socket-check.json" "views/reports/$MACRO.socket-check.json" \
  "$WORK/$MACRO.lef-abstract.json" "views/reports/$MACRO.lef-abstract.json" <<'EOF'
import json
import sys

def load(path):
    with open(path) as handle:
        return json.load(handle)

def without(report, *fields):
    return {key: value for key, value in report.items() if key not in fields}

fresh_sc, committed_sc, fresh_la, committed_la = (load(path) for path in sys.argv[1:5])
# lef-abstract's provenance block and tech_lef path name this install, and
# its output names the scratch file this run regenerated.
pairs = [
    ("socket-check", fresh_sc, committed_sc, ()),
    ("lef-abstract", fresh_la, committed_la, ("provenance", "tech_lef", "output")),
]
failed = False
for label, fresh, committed, dropped in pairs:
    if without(fresh, *dropped) == without(committed, *dropped):
        print(f"PASS: committed {label} report equals this run's"
              f"{', apart from ' + ', '.join(dropped) if dropped else ''}")
    else:
        failed = True
        differs = sorted(k for k in set(fresh) | set(committed)
                         if k not in dropped and fresh.get(k) != committed.get(k))
        print(f"FAIL: committed {label} report is stale -- field(s) {differs} differ from this run's;"
              " re-mint it with the commands in views/README.md")
sys.exit(1 if failed else 0)
EOF

hr "6. behavioural model (PDK-free): pin check + self-checking Icarus bench"
./views/check_model.sh

hr "7. Liberty timing views: regenerate (twice), check, and read in OpenSTA"
# views/check_liberty.py --fresh regenerates the views twice, requires both
# runs and the committed files to be byte-identical, and reads every file
# back with its own Liberty parser (also in CI: npm run test:liberty).
# views/check_liberty_sta.py is the second read: OpenSTA reads each view
# beside the macro LEF and must use the view's numbers in its timing checks
# (needs openroad on PATH and the PDK's tech LEF; SKIP_LIBERTY_STA=1 skips).
python3 views/check_liberty.py --fresh
if [[ "${SKIP_LIBERTY_STA:-0}" == "1" ]]; then
  echo "SKIP: SKIP_LIBERTY_STA=1 -- the OpenSTA read of the Liberty views was not run"
else
  python3 views/check_liberty_sta.py
fi

echo
echo "All views/ checks passed."
echo "(The committed LEF reports under views/reports/ carry host-specific"
echo " provenance -- klt/klayout versions, PDK content hashes -- that is"
echo " expected to vary by install. The .lef and .socket.json files, and the"
echo " Liberty views with their coverage report, are checked byte-identical;"
echo " the $MACRO LEF reports' verdict fields are compared in step 5, the"
echo " $ARRAY reports were minted by an older klt and are not.)"
