#!/usr/bin/env bash
# check-signoff-pins.sh — offline gate against pinned-file drift (issue #750).
#
# Three T1 checklist items cite "generic" evidence wrappers whose
# provenance.input.paths set content-hash-pins ordinary repo files:
#
#   item  1  design/design.signoff.json    design/README.md, the schematics, the netlists
#   item  9  sim/testbenches.signoff.json  sim/README.md, sim/lib/, every testbench deck
#   item 10  repo-hygiene.signoff.json     README.md, LICENSE, .github/workflows/ci.yml
#
# Each member pin is a pure SHA-256 over the file's raw bytes, so ANY edit to
# a pinned file -- including the workflow that runs this check -- makes the
# committed pin stale, and `klt signoff` grades that item
# `unmet/stale_evidence` until ./signoff/regenerate.sh has been run and its
# output committed. That verdict surfaces only in the slowest CI job, after
# a pip install and a full re-grade, as a symptom (`T1 item 10: status
# met/None -> unmet/stale_evidence`) rather than the one-line cause. The
# prose warning at the top of ci.yml (#459) did not stop the recurrence
# (PR #747; d5c537b2, fc81e06f, 4ed8b115 and 31c8eb6c were all the same
# mechanical re-pin after the fact), so the gate is mechanical here instead:
# re-hash every pinned member and, on drift, name the file, the wrapper that
# pins it and the fix.
#
# This proves a strict subset of what the signoff job proves -- the member
# hashes, not the bytewise-sorted set digest and not the manifest grade --
# so it adds no new authority. It fails earlier (seconds), with the cause,
# and runs locally before pushing: bash + jq + sha256sum, no klt, no pip, no
# network, no layout generation. The hash is the same derivation
# signoff/regenerate.sh step 1 performs (hashlib.sha256 over
# Path(path).read_bytes()), so a tree this script accepts is one a
# regeneration leaves byte-identical.
#
# Usage: scripts/ci/check-signoff-pins.sh [<root>]
#   <root> defaults to the repo this script lives in. The argument exists
#   so the self-test can run this exact script against fixture trees (see
#   scripts/ci/tests/test-check-signoff-pins.sh), not as a feature.
#
# Out of scope (issue #750): the single-`source` wrappers (items 2 and 8),
# which regenerate.sh refreshes through a different code path, and pre-push
# wiring.
#
# Exit: 0 every pin matches; 1 drift (every drifting member is reported,
# then the fix); 2 usage, unreadable wrapper or partial enumeration.

set -euo pipefail

die() {
    echo "check-signoff-pins: $*" >&2
    exit 2
}

(( $# <= 1 )) || die "usage: $0 [<root>]  (default: this repo)"
ROOT="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
[[ -d "$ROOT" ]] || die "not a directory: $ROOT"
cd "$ROOT"

for tool in jq sha256sum; do
    command -v "$tool" >/dev/null 2>&1 \
        || die "$tool is required on PATH (both ship on the GitHub ubuntu-latest runner image)"
done

# <wrapper>|<T1 item that cites it>: the three multi-member wrappers
# signoff/regenerate.sh step 1 refreshes from `paths`. Item 8's wrapper
# names a single `source` instead and is not checked here.
WRAPPERS=(
    "repo-hygiene.signoff.json|10"
    "design/design.signoff.json|1"
    "sim/testbenches.signoff.json|9"
)

violations=0
members=0
report() { # report <state> <wrapper> <item> <member> <what is wrong>
    echo "check-signoff-pins: $1: $4 is content-hash-pinned by $2 (T1 item $3) and $5"
    violations=$((violations + 1))
}

short() { printf '%s…' "${1:0:19}"; } # "sha256:" + 12 hex digits

for entry in "${WRAPPERS[@]}"; do
    wrapper="${entry%%|*}"
    item="${entry##*|}"
    [[ -f "$wrapper" ]] || die "wrapper not found under $ROOT: $wrapper"

    # One jq reads each wrapper once, so the count and the members come from
    # the same bytes. It emits the member count, then a (hash, path) pair per
    # member, all NUL-delimited so a path can hold any byte but NUL. --slurp
    # makes "exactly one JSON document" part of the validation.
    exec {records}< <(jq -j -s '
        if length != 1 then error("expected exactly one JSON document") else .[0] end
        | (.provenance.input.paths? // null)
        | if (type != "array") or (length == 0) then
            error("provenance.input.paths must be a non-empty array")
          elif all(.[]; (.path | type == "string") and (.content_hash | type == "string")) then
            "\(length)\u0000", (.[] | "\(.content_hash)\u0000\(.path)\u0000")
          else
            error("every member needs a string path and content_hash")
          end' "$wrapper")
    producer=$!

    count=""
    IFS= read -r -d '' -u "$records" count || true
    [[ "$count" =~ ^[1-9][0-9]*$ ]] \
        || die "malformed wrapper, expected a non-empty provenance.input.paths array of {path, content_hash}: $wrapper"

    seen=0
    while IFS= read -r -d '' -u "$records" expected && IFS= read -r -d '' -u "$records" member; do
        seen=$((seen + 1))
        members=$((members + 1))
        if [[ ! -f "$member" ]]; then
            report "MISSING" "$wrapper" "$item" "$member" "is not a regular file in the working tree"
            continue
        fi
        # Hashed from stdin so the digest never depends on how sha256sum
        # renders or escapes the file name.
        actual="$(sha256sum < "$member")" || die "cannot read $member to hash it"
        actual="sha256:${actual%% *}"
        if [[ "$actual" != "$expected" ]]; then
            report "STALE" "$wrapper" "$item" "$member" \
                "has changed: pinned $(short "$expected"), working tree $(short "$actual")"
        fi
    done
    exec {records}<&-

    # A partial enumeration must never look like a pass (the stance of
    # check-repo-hygiene.sh): the loop cannot see how jq exited, so collect
    # its status (bash >= 4.4) and cross-check the count.
    wait "$producer" || die "jq failed while reading $wrapper — refusing to report a verdict"
    (( seen == count )) || die "read $seen of $count members of $wrapper — refusing to report a verdict on a partial enumeration"
done

(( members > 0 )) || die "no pinned members found across ${#WRAPPERS[@]} wrappers — refusing to pass vacuously"

if (( violations > 0 )); then
    echo "check-signoff-pins: FAILED — $violations of $members pinned members drifted"
    echo "check-signoff-pins: fix — run ./signoff/regenerate.sh and commit everything it refreshes"
    echo "check-signoff-pins:       (the wrapper pins, signoff/block-manifest.json and signoff/signoff-report.json) in this PR."
    echo "check-signoff-pins:       Restore a MISSING member, or drop it from its wrapper's provenance.input.paths before regenerating."
    exit 1
fi

echo "check-signoff-pins: ${#WRAPPERS[@]} wrappers, $members pinned members match the working tree"
