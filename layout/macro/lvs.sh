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
# once, on its own, by verify.sh step 5. Four steps:
#
#   1. lvs_inputs.py builds the inputs from the committed files -- the macro
#      with its bitcell pin texts restored, the netlist with the bitcell as a
#      pin-only stub -- and the klt lvs request over them;
#   2. klt extract abstracts the bitcell (8,192 instances -> one black box);
#   3. lvs_hints.py pairs the nets of the schematic's top subcircuit with the
#      extracted nets, from connectivity, into the request's hints.same_nets;
#   4. klt lvs extracts and compares from the GDS in one request.
#
# With --cut the four steps run again on a copy whose top-level Metal2 CLK stub
# has a 100 nm gap (lvs_inputs.py --cut-net): step 3 then carries the intact
# pairs over (lvs_hints.py --port-to) and the compare must answer `mismatch`.
# A compare that cannot fail on a broken wire proves nothing.
#
# Left in WORKDIR: lvs-macro-request.json and lvs-macro-raw.json (plus
# lvs-macro-cut-*.json with --cut). Fails unless the intact compare exits 0
# with `status: match` and, with --cut, the cut compare exits 3 with
# `status: mismatch`.
#
# Needs a klt that carries klayout-tools#9136 (hints.same_nets naming an
# unnamed layout net; no release had it when this was written -- see
# layout/reports/README.md "The macro"), python3, and uv with the klayout
# module. About 1 min a compare.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

W="${1:?usage: layout/macro/lvs.sh WORKDIR [--cut]}"
CUT="${2:-}"
MACRO_DIR=layout/macro
PY="uv run --with klayout python3"
TOP=sram_256x32
LEAF=sram_bitcell_6t
CUT_NET=CLK

# verdict <raw.json> <wanted status> <label> -- PASS line, or FAIL and exit 1.
verdict() {
  python3 - "$1" "$2" "$3" <<'PYEOF'
import json, sys
report = json.load(open(sys.argv[1]))
wanted, label = sys.argv[2], sys.argv[3]
counts = report["counts"]
summary = (f"devices {counts['devices']['layout']}/{counts['devices']['reference']}, "
           f"nets {counts['nets']['layout']}/{counts['nets']['reference']}, "
           f"pins {counts['pins']['layout']}/{counts['pins']['reference']}, "
           f"errors {report['error_count']}")
if report["status"] != wanted:
    sys.exit(f"FAIL: {label}: `status: {report['status']}`, want `{wanted}` ({summary})")
errors = report["category_error_counts"]
detail = f", {', '.join(f'{k} {v}' for k, v in sorted(errors.items()))}" if errors else ""
print(f"PASS: {label}: `status: {report['status']}` -- {summary}{detail}")
PYEOF
}

mkdir -p "$W"
$PY $MACRO_DIR/lvs_inputs.py "$W" ${CUT:+--cut-net "$CUT_NET"}

# 2 + 3 + 4, the intact macro.
klt extract --deck gf180mcu --top "$TOP" --top-cell-pins --abstract-cells "$LEAF" \
  "$W/macro-leafpins.gds" -o "$W/macro-abstract.spice"
python3 $MACRO_DIR/lvs_hints.py "$W/macro-abstract.spice" "$W/macro-with-stub.spice" \
  --into "$W/lvs-macro-request.json"
if ! klt lvs "$W/lvs-macro-request.json" --format json > "$W/lvs-macro-raw.json"; then
  echo "FAIL: klt lvs on the macro did not exit 0 (3 = mismatch, 4 = inconclusive, 1 = error)" >&2
  exit 1
fi
verdict "$W/lvs-macro-raw.json" match "macro LVS vs design/netlist/sram_256x32.spice"

if [ -n "$CUT" ]; then
  klt extract --deck gf180mcu --top "$TOP" --top-cell-pins --abstract-cells "$LEAF" \
    "$W/macro-leafpins-cut.gds" -o "$W/macro-abstract-cut.spice"
  python3 $MACRO_DIR/lvs_hints.py "$W/macro-abstract.spice" "$W/macro-with-stub.spice" \
    --port-to "$W/macro-abstract-cut.spice" --into "$W/lvs-macro-cut-request.json"
  rc=0
  klt lvs "$W/lvs-macro-cut-request.json" --format json > "$W/lvs-macro-cut-raw.json" || rc=$?
  if [ "$rc" -ne 3 ]; then
    echo "FAIL: klt lvs on the macro with the $CUT_NET stub cut exited $rc, want 3 (mismatch)" >&2
    exit 1
  fi
  verdict "$W/lvs-macro-cut-raw.json" mismatch "negative control, $CUT_NET stub cut"
fi
