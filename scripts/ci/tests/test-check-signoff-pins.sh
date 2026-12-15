#!/usr/bin/env bash
# test-check-signoff-pins.sh — self-tests for scripts/ci/check-signoff-pins.sh
# (issue #750).
#
# Runs the real gate against this repo's tree (the clean pass) and against a
# fixture tree under /tmp holding the three real wrappers and every file
# they pin, mirroring the issue's verification list:
#   - a clean tree passes, and the gate leaves the tree it checks
#     byte-identical on every run, pass or fail (it is read-only),
#   - the stale workflow pin that motivated the issue: an added line AND a
#     same-length edit to .github/workflows/ci.yml both fire and name the
#     file, the wrapper, the item and the fix,
#   - a changed member from each of the design (item 1) and simulation
#     (item 9) wrappers fires individually and names both,
#   - a missing member fires as MISSING,
#   - drift in two wrappers is reported in one run, not first-failure-only,
#   - restoring the original bytes returns the gate to success after each
#     case,
#   - a malformed or missing wrapper and usage errors exit 2, never 0.
#
# The fixture lives outside the repo and is removed on exit; nothing in the
# repository is modified. The gate takes the tree to check as its optional
# <root> argument, which is what lets the real script run against the
# fixture. Member paths are read from the wrappers rather than hardcoded, so
# the cases do not rot when a pinned file is renamed.

set -euo pipefail

TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GATE="$TEST_DIR/../check-signoff-pins.sh"
REPO_ROOT="$(cd "$TEST_DIR/../../.." && pwd)"

WRAPPERS=(repo-hygiene.signoff.json design/design.signoff.json sim/testbenches.signoff.json)

FX=/tmp/loom-test-signoff-pins.$$
OUT=/tmp/loom-test-signoff-pins.$$.out
trap 'rm -rf "$FX" "$OUT"' EXIT

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1" >&2; FAIL=$((FAIL + 1)); }

member_of() { jq -r ".provenance.input.paths[$2].path" "$REPO_ROOT/$1"; }

# fingerprint <root>: one digest over every file's content and path, so any
# write by the gate shows up.
fingerprint() {
    (cd "$1" && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum)
}

# run_gate <root> [expected exit] [expected-output-substring>...]
#   Runs the real gate on <root>, asserts the exit status, that the output
#   names every expected substring, and that <root> is byte-identical after.
run_gate() {
    local label="$1" root="$2" want_rc="$3" want missing=() before after rc
    shift 3
    before="$(fingerprint "$root")"
    rc=0
    "$GATE" "$root" >"$OUT" 2>&1 || rc=$?
    after="$(fingerprint "$root")"
    if (( rc != want_rc )); then
        fail "$label — exit $rc, expected $want_rc; output:"
        sed 's/^/    /' "$OUT" >&2
        return
    fi
    for want in "$@"; do
        grep -qF -- "$want" "$OUT" || missing+=("$want")
    done
    if (( ${#missing[@]} > 0 )); then
        fail "$label — exited $rc but output does not name: ${missing[*]}"
        sed 's/^/    /' "$OUT" >&2
        return
    fi
    if [[ "$before" != "$after" ]]; then
        fail "$label — gate modified the tree it checked"
        return
    fi
    pass "$label"
}

new_fixture() {
    rm -rf "$FX"
    mkdir -p "$FX"
    local wrapper member
    for wrapper in "${WRAPPERS[@]}"; do
        mkdir -p "$FX/$(dirname "$wrapper")"
        cp "$REPO_ROOT/$wrapper" "$FX/$wrapper"
        while IFS= read -r member; do
            mkdir -p "$FX/$(dirname "$member")"
            cp "$REPO_ROOT/$member" "$FX/$member"
        done < <(jq -r '.provenance.input.paths[].path' "$REPO_ROOT/$wrapper")
    done
}
restore() { cp "$REPO_ROOT/$1" "$FX/$1"; }

# drift <file>: same-length edit, flipping the first byte to a different
# byte -- the drift is content-only, no size, line-count or rename change.
drift() {
    local repl=X
    [[ "$(head -c 1 "$1")" == X ]] && repl=Y
    printf '%s' "$repl" | dd of="$1" bs=1 seek=0 conv=notrunc status=none
}

echo "=== 1. clean-ref pass: this repo's tree (no explicit root argument) ==="
if (cd "$REPO_ROOT" && "$GATE" >"$OUT" 2>&1); then
    pass "gate is green on the current repo tree"
else
    fail "gate is not green on the current repo tree:"
    sed 's/^/    /' "$OUT" >&2
fi

echo "=== 2. clean fixture: three real wrappers, every pinned member ==="
new_fixture
run_gate "clean fixture passes" "$FX" 0 "3 wrappers"
run_gate "second run on the untouched fixture still passes" "$FX" 0

echo "=== 3. stale workflow pin (item 10): .github/workflows/ci.yml ==="
new_fixture
printf '\n      - name: pin-check drift\n        run: echo drift\n' >>"$FX/.github/workflows/ci.yml"
run_gate "an added CI step (the PR #747 shape) fails and names file, wrapper, item and fix" "$FX" 1 \
    "STALE: .github/workflows/ci.yml is content-hash-pinned by repo-hygiene.signoff.json (T1 item 10)" \
    "./signoff/regenerate.sh" \
    "signoff/signoff-report.json" \
    "signoff/block-manifest.json" \
    "FAILED — 1 of"
restore ".github/workflows/ci.yml"
run_gate "restoring the original ci.yml bytes returns the gate to success" "$FX" 0
drift "$FX/.github/workflows/ci.yml"
run_gate "a same-length edit to ci.yml fails too (content hash, not size)" "$FX" 1 \
    "STALE: .github/workflows/ci.yml is content-hash-pinned by repo-hygiene.signoff.json (T1 item 10)"
restore ".github/workflows/ci.yml"
run_gate "restoring ci.yml after the same-length edit returns the gate to success" "$FX" 0

echo "=== 4. design wrapper (item 1): a changed member ==="
new_fixture
DESIGN_MEMBER="$(member_of design/design.signoff.json 0)"
echo "drift" >>"$FX/$DESIGN_MEMBER"
run_gate "changed $DESIGN_MEMBER fails and names the design wrapper" "$FX" 1 \
    "STALE: $DESIGN_MEMBER is content-hash-pinned by design/design.signoff.json (T1 item 1)" \
    "./signoff/regenerate.sh"
restore "$DESIGN_MEMBER"
run_gate "restoring $DESIGN_MEMBER returns the gate to success" "$FX" 0

echo "=== 5. simulation wrapper (item 9): a changed member ==="
new_fixture
SIM_MEMBER="$(member_of sim/testbenches.signoff.json -1)"
drift "$FX/$SIM_MEMBER"
run_gate "same-length edit to $SIM_MEMBER fails and names the sim wrapper" "$FX" 1 \
    "STALE: $SIM_MEMBER is content-hash-pinned by sim/testbenches.signoff.json (T1 item 9)" \
    "./signoff/regenerate.sh"
restore "$SIM_MEMBER"
run_gate "restoring $SIM_MEMBER returns the gate to success" "$FX" 0

echo "=== 6. missing member ==="
new_fixture
GONE_MEMBER="$(member_of sim/testbenches.signoff.json 6)"
rm "$FX/$GONE_MEMBER"
run_gate "deleted $GONE_MEMBER fails as MISSING and names file and wrapper" "$FX" 1 \
    "MISSING: $GONE_MEMBER is content-hash-pinned by sim/testbenches.signoff.json (T1 item 9)" \
    "is not a regular file in the working tree"
restore "$GONE_MEMBER"
run_gate "restoring the deleted member returns the gate to success" "$FX" 0

echo "=== 7. drift in two wrappers is reported in one run ==="
new_fixture
SECOND_DESIGN_MEMBER="$(member_of design/design.signoff.json 1)"
drift "$FX/.github/workflows/ci.yml"
drift "$FX/$SECOND_DESIGN_MEMBER"
run_gate "one run names both the item-10 and the item-1 member" "$FX" 1 \
    "STALE: .github/workflows/ci.yml is content-hash-pinned by repo-hygiene.signoff.json (T1 item 10)" \
    "STALE: $SECOND_DESIGN_MEMBER is content-hash-pinned by design/design.signoff.json (T1 item 1)" \
    "FAILED — 2 of"

echo "=== 8. malformed / missing wrapper dies (exit 2) instead of passing ==="
new_fixture
echo '{}' >"$FX/design/design.signoff.json"
run_gate "wrapper without provenance.input.paths exits 2 and is named" "$FX" 2 \
    "malformed wrapper" "design/design.signoff.json"
new_fixture
rm "$FX/sim/testbenches.signoff.json"
run_gate "deleted wrapper exits 2 and is named" "$FX" 2 \
    "wrapper not found" "sim/testbenches.signoff.json"

echo "=== 9. usage / root errors ==="
new_fixture
rc=0
"$GATE" "$FX" extra >"$OUT" 2>&1 || rc=$?
if (( rc == 2 )) && grep -qF "usage:" "$OUT"; then
    pass "a second argument is rejected with the usage line"
else
    fail "a second argument must exit 2 with the usage line; got exit $rc"
    sed 's/^/    /' "$OUT" >&2
fi
rc=0
"$GATE" "$FX/no-such-dir" >"$OUT" 2>&1 || rc=$?
if (( rc == 2 )) && grep -qF "not a directory" "$OUT"; then
    pass "a nonexistent root is rejected"
else
    fail "a nonexistent root must exit 2; got exit $rc"
    sed 's/^/    /' "$OUT" >&2
fi

echo ""
echo "signoff pin check self-tests: $PASS passed, $FAIL failed"
(( FAIL == 0 ))
