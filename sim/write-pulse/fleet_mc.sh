#!/usr/bin/env bash
# Payload of a `repo-script` batch job: solve blocks of one delivered-drive
# mismatch population with the klt of requirements-fleet.txt. See README.md.
#   fleet_mc.sh <seed> <samples> <controls> <negative> <block> <corner> <clock> <kind>:<index>...
# `margin_mc.py shards <stage>` prints one such argument list per job. The job
# stages the point again at the submitter's path, because the deck path a
# request names is part of its identity. Writes fleet-out/<stem>/report.json.
# It grades nothing: `check_margin_mc.py` replays every draw from the campaign.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 2
: "${PDK_ROOT:?submit with --needs pdk:gf180mcuD}"
[ "$#" -ge 8 ] || { echo "usage: fleet_mc.sh <seed> <samples> <controls> <negative> <block> <corner> <clock> <kind>:<index>..." >&2; exit 2; }
seed=$1 samples=$2 controls=$3 negative=$4 block=$5 corner=$6 clock=$7
shift 7
klt --version
stage=.artifact-scratch/write-pulse-mc/stage
rm -rf "$stage"
python3 sim/write-pulse/margin_mc.py stage "$stage" --point "$corner" "$clock" --seed "$seed" \
    --samples "$samples" --controls "$controls" --negative "$negative" --block "$block" || exit 2
workers=$(( ($(nproc) + 1) / 2 )) # one solve per physical core
rc=0
for part in "$@"; do
    stem="${corner//\//_}_${clock}_${part%%:*}_b$(printf '%02d' "${part#*:}")"
    dir="fleet-out/$stem"
    mkdir -p "$dir"
    klt sim "$stage/requests/$stem.json" --backend local-parallel \
        --max-workers "$workers" -o "$dir/klt" --format json >"$dir/report.json"
    echo "$stem: klt sim exit $?"
    jq -e '.corners | length > 0' "$dir/report.json" >/dev/null || { echo "$stem: no report" >&2; rc=1; }
done
exit "$rc"
