#!/usr/bin/env bash
# Fail the build on a NEW host-path leak in a committed evidence report
# (issue #340, enforcing issue #109's provenance-hygiene rule).
#
# Usage: scripts/ci/check-provenance-hygiene.sh [--self-test]
#
# Runs `klt env-provenance scan` over the tracked JSON evidence reports under
# layout/reports/ and views/reports/ and compares its findings, as
# path:line:kind, with scripts/ci/provenance-leak-baseline.txt. A finding the
# baseline does not name fails. So does a baseline line that no longer matches
# a finding, so the list cannot rot into a blanket exemption. The known leaks
# are printed on every run, pass or fail, so a green build still shows which
# ones exist. sim/ is deliberately not scanned: its records are append-only and
# carry their own documented exceptions. `--self-test` checks that the guard
# can actually fail, on synthetic fixtures. Background: layout/reports/README.md,
# "The CI half, and what is grandfathered".
#
# Exit: 0 pass; 1 new leak or stale baseline line, or klt/jq missing; 2 the
# scan did not run.
#
# Requires jq, and klt on PATH — the pinned released version, installed by
# .github/workflows/ci.yml's `provenance-hygiene` job. `env-provenance scan`
# has shipped since klayout-tools 0.8.0.
set -euo pipefail
export LC_ALL=C # sort and comm must agree on order

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v klt >/dev/null 2>&1; then
    KLT_VERSION="$(cat "$SCRIPT_DIR/../../signoff/klt-version")"
    echo "FATAL: klt (klayout-tools) is required on PATH." >&2
    echo "       pip install \"klayout-tools==$KLT_VERSION\"   # pinned released version (signoff/klt-version)" >&2
    exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
    echo "FATAL: jq is required on PATH." >&2
    exit 1
fi

# check BASELINE FILE... -- compare the scan of the FILEs with BASELINE.
# Prints path:line:kind only, never the scan's own text: its findings quote
# the leaked path, and a CI log outlives the host it names.
check() {
    local baseline=$1 report allowed found known new stale rc=0
    shift
    if [[ $# -eq 0 ]]; then
        echo "FATAL: no reports to scan; this is not a pass." >&2
        return 2
    fi
    # 0 = clean, 3 = findings. Anything else, or no output, is not a pass.
    report="$(klt env-provenance scan --format json "$@")" || rc=$?
    if [[ -z "$report" || ($rc -ne 0 && $rc -ne 3) ]]; then
        echo "FATAL: klt env-provenance scan did not run (exit $rc); this is not a pass." >&2
        return 2
    fi
    # jq's own errors can quote the value they choked on, so they are dropped.
    found="$(jq -r '.files[] | .file as $f | .leaks[] | "\($f):\(.line):\(.kind)"' <<<"$report" 2>/dev/null | sort -u)" || {
        echo "FATAL: could not read the scan's JSON; this is not a pass." >&2
        return 2
    }
    allowed="$(sed 's/#.*//; s/^[[:space:]]*//; s/[[:space:]]*$//; /^$/d' "$baseline" | sort -u)" || {
        echo "FATAL: could not read the baseline $baseline; this is not a pass." >&2
        return 2
    }
    known="$(comm -12 <(echo "$allowed") <(echo "$found"))"
    new="$(comm -13 <(echo "$allowed") <(echo "$found"))"
    stale="$(comm -23 <(echo "$allowed") <(echo "$found"))"
    printf 'scanned %d report(s); known leaks, listed in %s:\n%s\n' "$#" "$baseline" "${known:-(none)}"
    [[ -z "$new" ]] || printf 'FAIL: NEW leak -- fix what wrote the report, not the baseline:\n%s\n' "$new" >&2
    [[ -z "$stale" ]] || printf 'FAIL: STALE line in %s -- delete it:\n%s\n' "$baseline" "$stale" >&2
    if [[ -n "$new$stale" ]]; then
        echo "See layout/reports/README.md, \"The CI half, and what is grandfathered\"." >&2
        return 1
    fi
    echo "ok: no new leak, no stale baseline line"
}

# The guard has to be able to fail, or a green status check means nothing.
self_test() {
    tmp="$(mktemp -d)" # global: the EXIT trap reads it
    trap 'rm -rf "$tmp"' EXIT
    cd "$tmp"
    echo '{"file": "a.gds"}' >clean.json
    echo '{"file": "/home/someone/a.gds"}' >leaky.json
    : >none.txt
    echo 'leaky.json:1:home-path  # known' >known.txt
    echo 'leaky.json:2:home-path  # right file, wrong line' >moved.txt
    fail() {
        echo "self-test FAILED: $*" >&2
        exit 1
    }
    local out # set by expect: what the last check printed
    # expect WANT BASELINE FILE...
    expect() {
        local want=$1 rc=0
        shift
        out="$(check "$@" 2>&1)" || rc=$?
        echo "$out"
        [[ $rc -eq $want ]] || fail "check $* exited $rc, want $want"
        [[ "$out" != *someone* ]] || fail "check $* printed the leaked path"
        echo "  [ok] check $* -> exit $rc"
    }
    expect 0 none.txt clean.json
    expect 1 none.txt leaky.json
    expect 0 known.txt leaky.json
    grep -qx 'leaky.json:1:home-path' <<<"$out" || fail "the known leak was not printed"
    expect 1 known.txt clean.json
    expect 1 moved.txt leaky.json
    expect 2 none.txt missing.json
    expect 2 none.txt
    expect 2 missing.txt clean.json
    echo "self-test: ok"
}

case "$*" in
    "")
        cd "$SCRIPT_DIR/../.."
        while IFS= read -r report; do
            set -- "$@" "$report"
        done < <(git ls-files -- 'layout/reports/*.json' 'views/reports/*.json')
        check scripts/ci/provenance-leak-baseline.txt "$@"
        ;;
    --self-test) self_test ;;
    *)
        echo "usage: $0 [--self-test]" >&2
        exit 2
        ;;
esac
