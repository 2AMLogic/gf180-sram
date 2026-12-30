#!/usr/bin/env bash
# The one-macro routing run of issues #855 and #867: place and route one
# sram_256x32 instance against the committed LEF abstract with the stock flow,
# DRC the merged GDS, and commit what came out. Run from anywhere:
#
#     views/route/run.sh
#
# One klt place-and-route run, followed by klt drc on its merged GDS:
#
#   1. par_sram_256x32_wrap.json  -- the run of record, row end caps on (the
#      request sets no library.tapcell.endcap, so klt's own default stands),
#      and timed: it links the measured Liberty view
#      views/liberty/sram_256x32__tt_025C_3v30.lib as macros[].lib at the
#      request's corner (issue #896; klt takes a corner-to-path map there).
#      Its routed DEF and its two reports are copied into this directory.
#
# then reports/sram_256x32_wrap.run.json (tool versions, wall times, the
# sha256 of every input -- the Liberty view among them -- and committed
# output, and the lateral clearance that
# views/route/lateral_clearance.py measures on the merged GDS: how far the
# end caps' N-well reaches past the macro's outline and how far the macro's own
# N-well and diffusion stay inside it) and views/route/check_route.py on the
# result, which requires the DRC report to be clean. It is: since issue #867
# the macro keeps its N-well and diffusion 3.6 um inside its left and right
# edges, and the end caps' wells, which reach 0.7 um past the macro's outline,
# stop clear of them (README.md, "DRC of the merged GDS"). Before that the
# same run reported 112 N-well violations, and a second run with the end caps
# switched off isolated them as the cause; that control went with the
# allowance for them.
#
# klt is the release named in views/route/klt-release, through uvx -- not the
# repo's T1 pin (signoff/klt-version) and never the host's klt: the pinned
# 0.8.0 routes the signal pins but writes no power grid for a macro, so no
# via lands on the macro's supply straps (README.md, "Tool versions"). Needs openroad, uv and the gf180mcuD
# PDK; one OpenROAD process on two threads, about 40 s a route and a minute a
# DRC.
#
# The run directory (views/route/.klt/, ignored by git) must not exist: a
# stale one would be read back as this run's output.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# The repository root, not this directory: the OpenROAD launcher mounts only
# the working directory, and the request reaches ../sram_256x32.lef and
# ../../layout/macro/sram_256x32.gds.
cd "$ROOT"

D=views/route
TOP=sram_256x32_wrap
PDK_VARIANT=gf180mcuD
KLT_RELEASE="$(cat "$D/klt-release")"
KLT=(uvx --from "klayout-tools==$KLT_RELEASE" klt)
RUN="$D/.klt/place-and-route"        # klt's default: .klt/ beside the request

hr() { printf '\n=== %s ===\n' "$1"; }
now() { date +%s.%N; }
elapsed() { python3 -c "import sys; print(round(float(sys.argv[2]) - float(sys.argv[1]), 1))" "$1" "$2"; }

if [ -e "$D/.klt" ]; then
  echo "FAIL: $D/.klt exists -- remove it first; this run writes there and must not read a stale one"
  exit 1
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$D/reports"

hr "0. the wrapper is what gen_wrapper.py writes"
python3 "$D/gen_wrapper.py" --check

# klt drc exits 3 when it finds violations; that is a verdict, not a failure
# of the run. Anything else stops here.
drc() { # gds report
  local rc=0
  "${KLT[@]}" drc --deck gf180mcu --portable-paths --format json "$1" > "$2" || rc=$?
  if [ "$rc" != 0 ] && [ "$rc" != 3 ]; then
    echo "FAIL: klt drc exited $rc on $1"
    exit 1
  fi
  python3 -c "
import json, sys
r = json.load(open(sys.argv[1]))
print(f\"klt drc --deck gf180mcu: status {r['status']}, {r['violation_count']} violations {r['rule_counts']}\")
" "$2"
}

hr "1. klt place-and-route (released klt $KLT_RELEASE): the run of record"
t0="$(now)"
"${KLT[@]}" place-and-route "$D/par_$TOP.json" \
  --pdk "$PDK_VARIANT" --backend local --format json > "$WORK/par.json"
t1="$(now)"
cp "$WORK/par.json" "$D/reports/$TOP.place-and-route.json"
cp "$RUN/$TOP.def" "$D/$TOP.def"
echo "wrote $D/reports/$TOP.place-and-route.json and $D/$TOP.def in $(elapsed "$t0" "$t1") s"

hr "2. klt drc --deck gf180mcu on the merged GDS of step 1"
t2="$(now)"
drc "$RUN/$TOP.gds" "$D/reports/$TOP.drc.json"
t3="$(now)"

hr "3. the lateral clearance between the macro and its neighbours, on the same GDS"
uv run --with klayout python3 "$D/lateral_clearance.py" "$RUN/$TOP.gds" > "$WORK/lateral.json"

hr "4. the run record"
python3 - "$D" "$TOP" "$RUN" "$KLT_RELEASE" "$WORK/lateral.json" \
  "$(elapsed "$t0" "$t1")" "$(elapsed "$t2" "$t3")" <<'EOF'
import hashlib
import json
import sys
from pathlib import Path

# The checker's own list, so the record cannot lack an entry step 5
# requires. run.sh has cd'd to the repository root, which is where
# python3 - resolves in-tree modules.
from scripts.check_artifact_manifests import sha256_of
from views.route.check_route import RECORD_FILES, REPORT

d, top, run, klt_release, lateral, route_s, drc_s = sys.argv[1:]

report_bytes = Path(d, "reports", f"{top}.place-and-route.json").read_bytes()
report = json.loads(report_bytes)
report_sha256 = hashlib.sha256(report_bytes).hexdigest()
record = {
    "issue": 855,
    "klt_release": klt_release,
    "klt_version": report["provenance"]["klt_version"],
    "openroad_version": report["engine_version"],
    "pdk": report["provenance"]["pdk"]["name"],
    "pdk_version": report["provenance"]["pdk"]["version"],
    "threads": report["environment"]["threads"],
    "wall_time_s": {
        "place_and_route": float(route_s),
        "drc": float(drc_s),
    },
    "inputs": {path: sha256_of(Path(path)) for path in RECORD_FILES["inputs"]},
    "outputs": {
        path: report_sha256 if path == REPORT else sha256_of(Path(path))
        for path in RECORD_FILES["outputs"]
    },
    # Measured by lateral_clearance.py on the merged GDS the DRC report
    # grades: how far the neighbours' N-well reaches past the macro's outline
    # and how far the macro's own N-well and diffusion stay inside it.
    "lateral_clearance": json.load(open(lateral)),
    # Not committed: the merged stream the DRC report grades.
    "merged_gds_sha256": {"place_and_route": sha256_of(Path(f"{run}/{top}.gds"))},
}
path = f"{d}/reports/{top}.run.json"
with open(path, "w", encoding="utf-8") as handle:
    json.dump(record, handle, indent=2)
    handle.write("\n")
print(f"wrote {path}")
EOF

hr "5. views/route/check_route.py on what was just written"
python3 "$D/check_route.py"
