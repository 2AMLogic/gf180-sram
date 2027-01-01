#!/usr/bin/env bash
# Self-test for scripts/ci/check-signoff-pins.sh: it passes on a tree whose pins
# match and fails, naming the file and its wrapper, on each kind of drift.
set -euo pipefail
unset CDPATH
GATE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/check-signoff-pins.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
FX="$WORK/project"
ROOT="$FX" # the root the check is given
mkdir -p "$FX/design" "$FX/sim" "$WORK/clean"
WRAPPERS=(repo-hygiene.signoff.json design/design.signoff.json sim/testbenches.signoff.json)

# Each wrapper pins two files named after it, such as design.1 and design.2.
fixture() {
    local wrapper name
    for wrapper in "${WRAPPERS[@]}"; do
        name="$(basename "$wrapper" .signoff.json)"
        echo "$name one" >"$FX/$name.1"
        echo "$name two" >"$FX/$name.2"
        (cd "$FX" && sha256sum "$name.1" "$name.2") |
            jq -Rn '{provenance: {input: {paths: [inputs | split("  ") | {path: .[1], content_hash: "sha256:\(.[0])"}]}}}' \
                >"$FX/$wrapper"
    done
}

# expect_fail <label> <text the output must contain>...
expect_fail() {
    local label="$1" out text
    shift
    if out="$("$GATE" "$ROOT" 2>&1)"; then echo "FAIL: $label passed" >&2; exit 1; fi
    for text in "$@" ./signoff/regenerate.sh; do
        [[ "$out" == *"$text"* ]] || { echo "FAIL: $label: no '$text' in: $out" >&2; exit 1; }
    done
    echo "PASS: $label"
    fixture
}

fixture
"$GATE" "$FX"
echo "PASS: matching pins"
for wrapper in "${WRAPPERS[@]}"; do
    name="$(basename "$wrapper" .signoff.json)"
    echo drift >>"$FX/$name.2"
    expect_fail "changed file in $wrapper" "$name.2: FAILED" "$wrapper"
done
rm "$FX/design.1"
expect_fail "missing file" "design.1: FAILED open or read" design/design.signoff.json
echo drift >"$FX/repo-hygiene.1"
echo drift >"$FX/testbenches.1"
expect_fail "drift in two wrappers" repo-hygiene.1 testbenches.1
echo '{"provenance": {"input": {"paths": []}}}' >"$FX/sim/testbenches.signoff.json"
expect_fail "wrapper with no pins" sim/testbenches.signoff.json
rm "$FX/design/design.signoff.json"
expect_fail "missing wrapper" design/design.signoff.json
# From $WORK, `project` is the drifted tree; CDPATH offers clean/project instead.
cp -R "$FX" "$WORK/clean/"
echo drift >>"$FX/design.2"
cd "$WORK"
CDPATH=clean ROOT=project expect_fail "relative root with a clean namesake on CDPATH" \
    "design.2: FAILED" design/design.signoff.json
