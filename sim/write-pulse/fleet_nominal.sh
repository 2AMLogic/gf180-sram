#!/usr/bin/env bash
# Payload of a `repo-script` batch job: solve nominal margin variants on the
# instance with the klt of requirements-fleet.txt. See README.md.
#   fleet_nominal.sh h06_l10 [h08_l06 ...]
# Writes fleet-out/wrmargin_<tag>/report.json. It grades nothing: a corner that
# fails or errors still returns its report for `writemargin.py check-klt`.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 2
: "${PDK_ROOT:?submit with --needs pdk:gf180mcuD}"
[ "$#" -gt 0 ] || { echo "usage: fleet_nominal.sh <tag>..." >&2; exit 2; }
klt --version
workers=$(( ($(nproc) + 1) / 2 )) # one solve per physical core
rc=0
for tag in "$@"; do
    dir="fleet-out/wrmargin_$tag"
    mkdir -p "$dir"
    klt sim "sim/write-pulse/requests/wrmargin_$tag.json" --backend local-parallel \
        --max-workers "$workers" -o "$dir/klt" --format json >"$dir/report.json"
    echo "wrmargin_$tag: klt sim exit $?"
    jq -e '.corners | length > 0' "$dir/report.json" >/dev/null || { echo "wrmargin_$tag: no report" >&2; rc=1; }
done
exit "$rc"
