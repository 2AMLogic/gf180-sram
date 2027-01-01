#!/usr/bin/env bash
# test-check-signoff-pins.sh — self-tests for scripts/ci/check-signoff-pins.sh
# (issue #750).
#
# Runs the real gate against this repo's tree (the clean pass) and against a
# temporary fixture tree holding the three real wrappers and every file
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
#   - a malformed or missing wrapper and usage errors exit 2, never 0,
#   - each wrapper is parsed once and fully validated before hashing,
#   - a filename containing a tab and a newline hashes normally.
#
# The fixture lives under TMPDIR (default /tmp) and is removed on exit.
# The gate takes the tree to check as its optional
# <root> argument, which is what lets the real script run against the
# fixture. Member paths are read from the wrappers rather than hardcoded, so
# the cases do not rot when a pinned file is renamed.

set -euo pipefail

TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GATE="$TEST_DIR/../check-signoff-pins.sh"
REPO_ROOT="$(cd "$TEST_DIR/../../.." && pwd -P)"

WRAPPERS=(repo-hygiene.signoff.json design/design.signoff.json sim/testbenches.signoff.json)

TMP_ROOT="$(cd -- "${TMPDIR:-/tmp}" && pwd -P)"
SCRATCH="$(mktemp -d "$TMP_ROOT/loom-test-signoff-pins.XXXXXXXX")"
trap 'rm -rf -- "$SCRATCH"' EXIT
FX="$SCRATCH/tree"
OUT="$SCRATCH/output"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1" >&2; FAIL=$((FAIL + 1)); }

require_member_path() {
    local root=$1 member=$2 resolved
    if [[ -n "$member" && "$member" != /* && "/$member/" != *"/../"* ]] &&
        resolved="$(realpath -m -- "$root/$member")" && [[ "$resolved" == "$root/"* ]]; then
        return 0
    fi
    printf 'unsafe fixture path under %s: %q\n' "$root" "$member" >&2
    return 1
}

# Read a fixture member into the named variable before a mutation.
member_of() {
    IFS= read -r -d '' "$3" < <(jq -j --argjson i "$2" \
        '.provenance.input.paths[$i].path | strings | . + "\u0000"' "$FX/$1") || return 1
    require_member_path "$FX" "${!3}"
}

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

copy_member() {
    local member=$1 dest="$FX/$1"
    require_member_path "$REPO_ROOT" "$member" || return 1
    require_member_path "$FX" "$member" || return 1
    mkdir -p -- "${dest%/*}" && cp -T -- "$REPO_ROOT/$member" "$dest"
}

# new_fixture builds the tree once, in section 2. Every later case shares it,
# so a case that changes a file restores it with copy_member before the next
# case that needs a clean tree. Section 8d leaves its rename in place: nothing
# after it reads the pins.
new_fixture() {
    rm -rf "$FX"
    mkdir -p "$FX"
    local wrapper member
    for wrapper in "${WRAPPERS[@]}"; do
        copy_member "$wrapper"
        while IFS= read -r -d '' member; do
            copy_member "$member"
        done < <(jq -j '.provenance.input.paths[].path + "\u0000"' "$FX/$wrapper")
    done
}

# drift <file>: same-length edit, flipping the first byte to a different
# byte -- the drift is content-only, no size, line-count or rename change.
drift() {
    local repl=X
    [[ "$(head -c 1 "$1")" == X ]] && repl=Y
    printf '%s' "$repl" | dd of="$1" bs=1 seek=0 conv=notrunc status=none
}

echo "=== 1. clean-ref pass: this repo's tree (no explicit root argument) ==="
if (cd "$SCRATCH" && "$GATE" >"$OUT" 2>&1); then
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
printf '\n      - name: pin-check drift\n        run: echo drift\n' >>"$FX/.github/workflows/ci.yml"
run_gate "an added CI step (the PR #747 shape) fails and names file, wrapper, item and fix" "$FX" 1 \
    "STALE: .github/workflows/ci.yml is content-hash-pinned by repo-hygiene.signoff.json (T1 item 10)" \
    "./signoff/regenerate.sh" \
    "signoff/signoff-report.json" \
    "signoff/block-manifest.json" \
    "FAILED — 1 of"
copy_member ".github/workflows/ci.yml"
run_gate "restoring the original ci.yml bytes returns the gate to success" "$FX" 0
drift "$FX/.github/workflows/ci.yml"
run_gate "a same-length edit to ci.yml fails too (content hash, not size)" "$FX" 1 \
    "STALE: .github/workflows/ci.yml is content-hash-pinned by repo-hygiene.signoff.json (T1 item 10)"
copy_member ".github/workflows/ci.yml"
run_gate "restoring ci.yml after the same-length edit returns the gate to success" "$FX" 0

echo "=== 4. design wrapper (item 1): a changed member ==="
member_of design/design.signoff.json 0 DESIGN_MEMBER
echo "drift" >>"$FX/$DESIGN_MEMBER"
run_gate "changed $DESIGN_MEMBER fails and names the design wrapper" "$FX" 1 \
    "STALE: $DESIGN_MEMBER is content-hash-pinned by design/design.signoff.json (T1 item 1)" \
    "./signoff/regenerate.sh"
copy_member "$DESIGN_MEMBER"
run_gate "restoring $DESIGN_MEMBER returns the gate to success" "$FX" 0

echo "=== 5. simulation wrapper (item 9): a changed member ==="
member_of sim/testbenches.signoff.json -1 SIM_MEMBER
drift "$FX/$SIM_MEMBER"
run_gate "same-length edit to $SIM_MEMBER fails and names the sim wrapper" "$FX" 1 \
    "STALE: $SIM_MEMBER is content-hash-pinned by sim/testbenches.signoff.json (T1 item 9)" \
    "./signoff/regenerate.sh"
copy_member "$SIM_MEMBER"
run_gate "restoring $SIM_MEMBER returns the gate to success" "$FX" 0

echo "=== 6. missing member ==="
member_of sim/testbenches.signoff.json 6 GONE_MEMBER
rm "$FX/$GONE_MEMBER"
run_gate "deleted $GONE_MEMBER fails as MISSING and names file and wrapper" "$FX" 1 \
    "MISSING: $GONE_MEMBER is content-hash-pinned by sim/testbenches.signoff.json (T1 item 9)" \
    "is not a regular file in the working tree"
copy_member "$GONE_MEMBER"
run_gate "restoring the deleted member returns the gate to success" "$FX" 0

echo "=== 7. drift in two wrappers is reported in one run ==="
member_of design/design.signoff.json 1 SECOND_DESIGN_MEMBER
drift "$FX/.github/workflows/ci.yml"
drift "$FX/$SECOND_DESIGN_MEMBER"
run_gate "one run names both the item-10 and the item-1 member" "$FX" 1 \
    "STALE: .github/workflows/ci.yml is content-hash-pinned by repo-hygiene.signoff.json (T1 item 10)" \
    "STALE: $SECOND_DESIGN_MEMBER is content-hash-pinned by design/design.signoff.json (T1 item 1)" \
    "FAILED — 2 of"

echo "=== 8. malformed / missing wrapper dies (exit 2) instead of passing ==="
copy_member .github/workflows/ci.yml
copy_member "$SECOND_DESIGN_MEMBER"
: >"$FX/repo-hygiene.signoff.json"
run_gate "empty wrapper exits 2 and is named" "$FX" 2 \
    "malformed wrapper" "repo-hygiene.signoff.json"
printf ' \t\n' >"$FX/repo-hygiene.signoff.json"
run_gate "whitespace-only wrapper exits 2 and is named" "$FX" 2 \
    "malformed wrapper" "repo-hygiene.signoff.json"
copy_member repo-hygiene.signoff.json
echo '{}' >"$FX/design/design.signoff.json"
run_gate "wrapper without provenance.input.paths exits 2 and is named" "$FX" 2 \
    "malformed wrapper" "design/design.signoff.json"
copy_member design/design.signoff.json
rm "$FX/sim/testbenches.signoff.json"
run_gate "deleted wrapper exits 2 and is named" "$FX" 2 \
    "wrapper not found" "sim/testbenches.signoff.json"

copy_member sim/testbenches.signoff.json
cat "$FX/design/design.signoff.json" "$FX/design/design.signoff.json" >"$SCRATCH/two-documents"
cp "$SCRATCH/two-documents" "$FX/design/design.signoff.json"
run_gate "wrapper holding two JSON documents exits 2 and is named" "$FX" 2 \
    "malformed wrapper" "design/design.signoff.json"

echo "=== 8b. whole-wrapper validation precedes hashing ==="
printf '%s\n' '{"provenance":{"input":{"paths":[]}}}' >"$FX/design/design.signoff.json"
run_gate "an empty member array exits 2" "$FX" 2 "malformed wrapper" "design/design.signoff.json"
cat >"$FX/design/design.signoff.json" <<'JSON'
{"provenance":{"input":{"paths":[{"path":"absent","content_hash":"unused"},{"path":"bad"}]}}}
JSON
run_gate "malformed final member exits 2 and names the wrapper" "$FX" 2 \
    "malformed wrapper" "design/design.signoff.json"
if grep -qF "MISSING: absent" "$OUT"; then
    fail "gate checked a member before validating the whole wrapper"
fi

# Python's default JSON decoder accepts non-standard constants even in an
# otherwise well-formed wrapper.
sed '1s/{/{"invalid":NaN,/' "$REPO_ROOT/design/design.signoff.json" >"$FX/design/design.signoff.json"
run_gate "invalid JSON next to valid pins exits 2" "$FX" 2 "malformed wrapper" "design/design.signoff.json"

cat >"$FX/design/design.signoff.json" <<'JSON'
{"provenance":{"input":{"paths":[{"path":"\ud800","content_hash":"unused"}]}}}
JSON
run_gate "a lone surrogate in a member path exits 2" "$FX" 2 "malformed wrapper" "design/design.signoff.json"

echo "=== 8c. one parse per wrapper and a wrapper read error ==="
copy_member design/design.signoff.json
# Instrument the system JSON reader only for these gate invocations.
mkdir "$SCRATCH/probe"
cat >"$SCRATCH/probe/sitecustomize.py" <<'PY'
import json
import os

load = json.load

def traced_load(source, *args, **kwargs):
    wrapper = os.path.relpath(source.name)
    with open(os.environ["PARSE_LOG"], "a") as log:
        print(wrapper, file=log)
    if wrapper == os.environ.get("FAIL_READ"):
        raise OSError("injected wrapper read failure")
    return load(source, *args, **kwargs)

json.load = traced_load
PY
export PARSE_LOG="$SCRATCH/parses"
PYTHONPATH="$SCRATCH/probe" run_gate "gate passes with JSON reads traced" "$FX" 0
if diff -u <(printf '%s\n' "${WRAPPERS[@]}") "$PARSE_LOG"; then
    pass "each wrapper is parsed exactly once in order"
else
    fail "unexpected wrapper parses"
fi
FAIL_READ=design/design.signoff.json PYTHONPATH="$SCRATCH/probe" \
    run_gate "wrapper read error exits 2" "$FX" 2 "injected wrapper read failure" "design/design.signoff.json"

echo "=== 8d. tab and newline in a member path ==="
wrapper="${WRAPPERS[0]}"
original=""
member_of "$wrapper" 0 original
odd_path=$'tab\tand\nnewline'
mv -- "$FX/$original" "$FX/$odd_path"
jq --arg path "$odd_path" '.provenance.input.paths[0].path = $path' "$FX/$wrapper" >"$SCRATCH/renamed.json"
cp "$SCRATCH/renamed.json" "$FX/$wrapper"
run_gate "the pin matches the file with a tab and newline in its name" "$FX" 0

echo "=== 9. usage / root errors ==="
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

echo "=== 10. fixture paths stay inside their roots ==="
mkdir -p "$SCRATCH/source" "$SCRATCH/destination" "$SCRATCH/sibling"
printf 'original\n' >"$SCRATCH/sibling/sentinel"
printf 'fixture data\n' >"$SCRATCH/source/dest-link"
ln -s ../sibling/sentinel "$SCRATCH/source/source-link"
ln -s ../sibling/sentinel "$SCRATCH/destination/dest-link"
for member in ../sibling/sentinel source-link dest-link; do
    if REPO_ROOT="$SCRATCH/source" FX="$SCRATCH/destination" copy_member "$member" >"$OUT" 2>&1; then
        fail "fixture copy accepted $member"
    elif grep -qF 'unsafe fixture path' "$OUT" &&
        [[ ! -e "$SCRATCH/destination/source-link" ]] && cmp -s "$SCRATCH/sibling/sentinel" <(printf 'original\n'); then
        pass "fixture copy rejected $member and preserved the sibling sentinel"
    else
        fail "unexpected fixture copy result for $member"
    fi
done

echo ""
echo "signoff pin check self-tests: $PASS passed, $FAIL failed"
(( FAIL == 0 ))
