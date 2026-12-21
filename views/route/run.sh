#!/usr/bin/env bash
# The one-macro routing run of issue #855: place and route one sram_256x32
# instance against the committed LEF abstract, DRC the merged GDS, and commit
# what came out. Run from anywhere:
#
#     views/route/run.sh
#
# Two klt place-and-route runs, each followed by klt drc on its merged GDS:
#
#   1. par_sram_256x32_wrap.json            -- the run of record. Its routed
#      DEF and its two reports are copied into this directory.
#   2. par_sram_256x32_wrap.no-endcap.json  -- the DRC control: the same
#      request with the row end caps switched off. Only its two reports are
#      kept (README.md, "DRC of the merged GDS", says what it is for).
#
# then reports/sram_256x32_wrap.run.json (tool versions, wall times and the
# sha256 of every input and committed output) and views/route/check_route.py
# on the result.
#
# klt is the release named in views/route/klt-release, through uvx -- not the
# repo's T1 pin (signoff/klt-version) and never the host's klt: the pinned
# 0.8.0 routes the signal pins but writes no power grid for a macro, so no
# via lands on the macro's supply straps (README.md, "Tool versions"). Needs openroad, uv and the gf180mcuD
# PDK; one OpenROAD process on two threads, about 40 s a route and a minute a
# DRC.
#
# The run directories (views/route/.klt/, ignored by git) must not exist: a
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
CONTROL="$D/.klt/no-endcap"          # the control request's outputs.dir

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

hr "3. the control: the same request without row end caps"
t4="$(now)"
"${KLT[@]}" place-and-route "$D/par_$TOP.no-endcap.json" \
  --pdk "$PDK_VARIANT" --backend local --format json > "$WORK/par-control.json"
t5="$(now)"
cp "$WORK/par-control.json" "$D/reports/$TOP.no-endcap.place-and-route.json"
drc "$CONTROL/$TOP.gds" "$D/reports/$TOP.no-endcap.drc.json"

hr "4. the run record"
python3 - "$D" "$TOP" "$RUN" "$CONTROL" "$KLT_RELEASE" \
  "$(elapsed "$t0" "$t1")" "$(elapsed "$t2" "$t3")" "$(elapsed "$t4" "$t5")" <<'EOF'
import hashlib
import json
import sys

d, top, run, control, klt_release, route_s, drc_s, control_s = sys.argv[1:]


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


report = json.load(open(f"{d}/reports/{top}.place-and-route.json"))
inputs = [
    "views/sram_256x32.lef",
    "layout/macro/sram_256x32.gds",
    f"{d}/{top}.v",
    f"{d}/par_{top}.json",
    f"{d}/par_{top}.no-endcap.json",
]
outputs = [
    f"{d}/{top}.def",
    f"{d}/reports/{top}.place-and-route.json",
    f"{d}/reports/{top}.drc.json",
    f"{d}/reports/{top}.no-endcap.place-and-route.json",
    f"{d}/reports/{top}.no-endcap.drc.json",
]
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
        "control_place_and_route": float(control_s),
    },
    "inputs": {path: sha256(path) for path in inputs},
    "outputs": {path: sha256(path) for path in outputs},
    # Not committed: the merged streams the two DRC reports grade.
    "merged_gds_sha256": {
        "place_and_route": sha256(f"{run}/{top}.gds"),
        "control": sha256(f"{control}/{top}.gds"),
    },
}
path = f"{d}/reports/{top}.run.json"
with open(path, "w", encoding="utf-8") as handle:
    json.dump(record, handle, indent=2)
    handle.write("\n")
print(f"wrote {path}")
EOF

hr "5. views/route/check_route.py on what was just written"
python3 "$D/check_route.py"
