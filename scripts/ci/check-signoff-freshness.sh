#!/usr/bin/env bash
# Grade signoff/block-manifest.json again with the klt pinned in
# signoff/klt-version and require the result to equal
# signoff/signoff-report.json, the verdict of record, byte for byte. On a
# difference it prints the changed lines under the title of their checklist item.
#
# Not caught here: an edit to design/netlist/sram_256x32.spice after the macro
# LVS ran (that report hashes a scratch copy of it), and a number edited inside
# a cited report that the graded report does not repeat. The corner records and
# the characterization report behind items 5 and 8 are kept fresh by
# check_evidence_format.py.
#
# Usage: scripts/ci/check-signoff-freshness.sh
set -euo pipefail
unset CDPATH
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."

if ! command -v klt >/dev/null 2>&1; then
    echo "FATAL: klt (klayout-tools) is required on PATH." >&2
    echo "       pip install \"klayout-tools==$(cat signoff/klt-version)\"   # pinned released version (signoff/klt-version)" >&2
    exit 1
fi

# The pinned klt still grades item 11 `met` on a damaged coverage block (issue #635).
# A citation that is missing or not a JSON object is left to the grade below.
if ! files="$(jq -r '[.evidence[]] | flatten | map(.file? // strings) | unique[]' signoff/block-manifest.json)"; then
    echo "FATAL: jq could not list the files cited in signoff/block-manifest.json." >&2
    exit 1
fi
cited=()
while read -r file; do
    if jq -e 'type == "object"' "$file" >/dev/null 2>&1; then cited+=("$file"); fi
done <<<"$files"
if [ "${#cited[@]}" -gt 0 ] && ! python3 scripts/ci/coverage_contract.py "${cited[@]}"; then
    echo "FATAL: the reports cited in signoff/block-manifest.json did not pass the coverage check above." >&2
    exit 1
fi

graded="$(mktemp)"
trap 'rm -f "$graded"' EXIT
python3 scripts/ci/signoff_grader.py --klt klt >"$graded"
if ! diff -u -F '"title":' --label committed --label graded signoff/signoff-report.json "$graded"; then
    echo "FATAL: signoff/signoff-report.json is stale: a cited file, the manifest or the pinned klt has changed." \
        "Run ./signoff/regenerate.sh and commit the result." >&2
    exit 1
fi
echo "signoff report fresh: $(jq -r '"T1 \(.t1_met_count)/\(.t1_item_count) items met"' "$graded"), byte-identical to signoff/signoff-report.json"
