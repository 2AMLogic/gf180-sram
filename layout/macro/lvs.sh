#!/usr/bin/env bash
# Macro-level LVS: layout/macro/sram_256x32.gds against
# design/netlist/sram_256x32.spice (issue #247).
#
# One owner of the pipeline for layout/verify.sh (step 12) and
# layout/reports/generate.sh (--macro). Run from anywhere:
#
#     layout/macro/lvs.sh WORKDIR            # the intact macro
#     layout/macro/lvs.sh WORKDIR --cut      # ... then the negative control
#
# A flat compare of the ~53k-device macro reaches no verdict
# (klayout-tools#5310), so the bitcell is a black box here and is compared
# once, on its own, by verify.sh step 5. Two steps:
#
#   1. lvs_inputs.py builds the inputs from the committed files -- the
#      netlist with the bitcell as a pin-only stub, and the klt lvs request
#      over it and the committed macro GDS, whose five suppressed bitcell pin
#      texts the request declares (layout.abstract_cell_pins) rather than a
#      scratch copy drawing;
#   2. klt lvs extracts the GDS, pairs the nets of the schematic's top
#      subcircuit itself (options.derive_net_anchors, under the top-level pin
#      anchors of options.anchor_top_level_pins) and compares -- one request,
#      one extraction a verdict.
#
# With --cut step 2 runs again on a copy whose top-level Metal2 CLK stub has a
# 100 nm gap (lvs_inputs.py --cut-net); the pin anchor makes the cut an
# explicit CLK assertion, which the comparer refuses, and the compare must
# answer `mismatch`. A compare that cannot fail on a broken wire proves
# nothing.
#
# Left in WORKDIR: lvs-macro-request.json, lvs-macro-raw.json and
# lvs-macro-progress.log (plus lvs-macro-cut-* with --cut). Fails unless the
# intact compare exits 0 with `status: match`, all 4,476 peripheral devices
# and 109 pins a side, binds the committed GDS by its sha256, and extracts
# the layout exactly once; with --cut, the cut compare must exit 3 with
# `status: mismatch` and one refused CLK pin anchor, the same counts, again
# on one extraction (lvs_verdict.py).
#
# Runs the released klt that layout/macro/klt-version names, through uvx with
# the KLayout engine that release was tested against, so the report carries no
# klayout_version_mismatch. 0.10.1 is the first release carrying
# klayout-tools#9145 (abstract_cell_pins), #9146 (derived anchors), #9179 (tear
# tolerance, without which the cut reaches no verdict) and #9194 (pin.open);
# issue #835 qualified it on this request and this cut. It is not the shared T1
# pin in signoff/klt-version, which stays where it is. layout/macro/klt-revision
# keeps the development commit the report was minted from before that release
# (issue #665), for reproducing that evidence (layout/reports/README.md, "The
# report before issue #835"). Also needs python3, and uv with the klayout
# module for lvs_inputs.py. Under a minute a compare.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

W="${1:?usage: layout/macro/lvs.sh WORKDIR [--cut]}"
CUT="${2:-}"
MACRO_DIR=layout/macro
MACRO_GDS=$MACRO_DIR/sram_256x32.gds
PY="uv run --with klayout python3"
CUT_NET=CLK
KLT_KLAYOUT_ENGINE=0.30.14          # what the klt release below was tested against
KLT=(uvx --from "klayout-tools==$(cat "$MACRO_DIR/klt-version")" \
     --with "klayout==$KLT_KLAYOUT_ENGINE" klt)

# What each verdict must show, beyond its status: the whole periphery (every
# transistor outside the 8,192 black boxes) and every top-level pin.
EXPECT_DEVICES=4476
EXPECT_PINS=109

verdict() {
  python3 $MACRO_DIR/lvs_verdict.py "$1" "$2" "$3" "$4" \
    --devices "$EXPECT_DEVICES" --pins "$EXPECT_PINS" "${@:5}"
}

mkdir -p "$W"
$PY $MACRO_DIR/lvs_inputs.py "$W" ${CUT:+--cut-net "$CUT_NET"}

# 2, the intact macro.
if ! "${KLT[@]}" lvs "$W/lvs-macro-request.json" --progress --format json \
    > "$W/lvs-macro-raw.json" 2> "$W/lvs-macro-progress.log"; then
  echo "FAIL: klt lvs on the macro did not exit 0 (3 = mismatch, 4 = inconclusive, 1 = error)" >&2
  exit 1
fi
verdict "$W/lvs-macro-raw.json" "$W/lvs-macro-progress.log" match \
  "macro LVS vs design/netlist/sram_256x32.spice" --gds "$MACRO_GDS"

if [ -n "$CUT" ]; then
  rc=0
  "${KLT[@]}" lvs "$W/lvs-macro-cut-request.json" --progress --format json \
    > "$W/lvs-macro-cut-raw.json" 2> "$W/lvs-macro-cut-progress.log" || rc=$?
  if [ "$rc" -ne 3 ]; then
    echo "FAIL: klt lvs on the macro with the $CUT_NET stub cut exited $rc, want 3 (mismatch)" >&2
    exit 1
  fi
  verdict "$W/lvs-macro-cut-raw.json" "$W/lvs-macro-cut-progress.log" mismatch \
    "negative control, $CUT_NET stub cut" --refused "$CUT_NET"
fi
