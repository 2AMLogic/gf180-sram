#!/usr/bin/env bash
# test-verify-dispatch.sh — regression guard for the argument-dispatch
# contract of layout/verify.sh (issue #742).
#
# verify.sh has exactly two invocations: zero arguments for the full layout
# self-check (~40 min as last timed) and the single argument --quick for
# the short one (~1 min). Its parser used to read only the first argument
# and default to the full run, so a typo (--quik), an empty argument (an
# unset wrapper variable) or a trailing argument after --quick started the
# GDS regeneration and ran on into full-array extraction and macro LVS.
# The contract is now the same as layout/reports/generate.sh's (issue
# #500): exactly those two forms are accepted, anything else prints usage
# on stderr and exits 2 without invoking a tool.
#
# uv, uvx, python3, git and klt are replaced by stubs on PATH that append
# "<tool> <argv>" to a call log. Two modes, as in test-generate-dispatch.sh:
#   fail-fast (exit 1) — the script runs under `set -e`, so the first
#     stubbed call proves stage 1 was entered and stops the run before
#     anything is written;
#   pass-through (exit 0) — every stubbed tool "succeeds" writing nothing,
#     letting each accepted form play through to its own stage boundary:
#     --quick must stop after step 5f (the `skipped` banner, exit 0, the
#     pin check its last call), the no-arg run must go through step 12,
#     the macro LVS, which runs the real layout/macro/lvs.sh under the
#     same stubs. lvs.sh invokes klt through uvx at the released package in
#     layout/macro/klt-version, and fails unless the cut negative control's
#     compare exits 3 (`status: mismatch`), so the uvx stub (the klt stub
#     under a second name) models exactly that one exit code; everything
#     else follows STUB_EXIT. Section 4 also pins what the macro LVS must
#     not do again (issue #665): a standalone `klt extract` of the macro, or
#     a compare run twice -- and the format of layout/macro/klt-version
#     (issue #780): a bare release version, since the trace is checked against
#     whatever that file says; klt-revision stays a full commit sha for the
#     development-build evidence it reproduces (issue #835).
#
# The stubs live under an exec-capable fixture directory that
# scripts/ci/fixture_dir.py selects: on a noexec tmp dir a PATH lookup
# would skip a stub for the real tool (issue #621), so the klt stub is
# executed through its absolute path first, and the suite aborts if it
# does not run.
#
# Section 5 re-introduces the defect (a single empty argument taken as a
# full run) in a scratch COPY of the script and asserts the '' row's
# expectations now fail — proving this guard catches the regression it
# exists for. The copy's ROOT resolves outside the repo, so it cannot
# touch anything committed either.
#
# Needs no PDK, no klt, no network; runs in seconds. Nothing here ever
# invokes a real generator: the accepted forms run only under stubs.

set -euo pipefail

TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERIFY="$TEST_DIR/../../../layout/verify.sh"
REPO_ROOT="$(cd "$TEST_DIR/../../.." && pwd)"

# shellcheck source=fixture-dir.sh
source "$TEST_DIR/fixture-dir.sh"
# shellcheck source=stage-banners.sh
source "$TEST_DIR/stage-banners.sh"

# make_stubs <dir> — build the stub set under <dir>/bin. No stub touches
# the filesystem beyond the call log: that is what makes a played-through
# run safe.
make_stubs() {
    mkdir -p "$1/bin" "$1/tmp"
    cat > "$1/bin/stub" <<'STUB'
#!/usr/bin/env bash
printf '%s %s\n' "${0##*/}" "$*" >> "$STUB_LOG"
exit "${STUB_EXIT:-1}"
STUB
    # klt (and uvx, which layout/macro/lvs.sh invokes it through): the same
    # log line, but a compare on the macro negative-control request exits 3
    # (mismatch) -- the code lvs.sh requires from the cut compare, without
    # which it fails the full run.
    cat > "$1/bin/klt" <<'STUB'
#!/usr/bin/env bash
printf '%s %s\n' "${0##*/}" "$*" >> "$STUB_LOG"
case "$*" in *lvs-macro-cut-request.json*) exit 3 ;; esac
exit "${STUB_EXIT:-1}"
STUB
    chmod +x "$1/bin/stub" "$1/bin/klt"
    ln -s klt "$1/bin/uvx"
    local tool
    for tool in uv python3 git; do ln -s stub "$1/bin/$tool"; done
}

# Take an exec-capable fixture dir (the default tmp dir may be noexec) from
# the search the Python suites use; it prints the abort line and fails if
# none is. Real python3: the stubs are not on PATH yet.
FX="$(python3 "$TEST_DIR/../fixture_dir.py" test-verify-dispatch loom-test-verify-dispatch. "the real self-check")"
trap 'rm -rf "$FX"' EXIT
# Keep make_stubs a plain command. On the left of `||`, bash turns `set -e`
# off inside it, and a half-built stub set would let a later call reach the
# real tool (issue #621).
make_stubs "$FX"
stubs_exec "$FX" || { echo "test-verify-dispatch: ABORT — the klt stub does not execute; the real self-check was NOT run" >&2; exit 1; }

CALL_LOG="$FX/calls.log"
RC=0

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1" >&2; FAIL=$((FAIL + 1)); }

# run_verify <ff|pt> [args...] — run the real script with stubbed tools,
# capturing stdout/stderr/rc and the call trace in $FX/trace. ff =
# fail-fast stubs (exit 1), pt = pass-through stubs (exit 0). Sets RC.
# TMPDIR puts verify.sh's mktemp scratch dir under the fixture, so the
# random path can be reduced to WORK for comparison.
run_verify() {
    local mode="$1" rc=0
    shift
    : > "$CALL_LOG"
    STUB_LOG="$CALL_LOG" \
    STUB_EXIT="$([ "$mode" = pt ] && echo 0 || echo 1)" \
    TMPDIR="$FX/tmp" \
    PATH="$FX/bin:$PATH" \
    "$VERIFY" "$@" >"$FX/out" 2>"$FX/err" || rc=$?
    RC="$rc"
    sed "s#$FX/tmp/tmp\.[A-Za-z0-9]*#WORK#g" "$CALL_LOG" > "$FX/trace"
}

# line_of <fixed string> — the 1-based line of the current trace carrying
# <string>, or empty.
line_of() { grep -nF -- "$1" "$FX/trace" | head -n1 | cut -d: -f1 || true; }

# ff_row <label> [args...] — accepted form under fail-fast stubs: rc 1
# (the first stub stops the run), exactly the stage-1 banner, and exactly
# one stubbed call, the first generator.
ff_row() {
    local label="$1"
    shift
    run_verify ff "$@"
    [ "$RC" -eq 1 ] || { fail "$label — rc $RC, want 1 (fail-fast stub)"; return; }
    [ "$(keys_line "$FX/out")" = "1." ] || { fail "$label — stage banners '$(keys_line "$FX/out")', want '1.'"; return; }
    [ "$(cat "$FX/trace")" = "uv run --with klayout python3 layout/bitcell/generate.py" ] \
        || { fail "$label — call trace '$(head -n1 "$FX/trace")', want only the bitcell generator"; return; }
    pass "$label"
}

# rej_row <label> <expected-stderr-substring> [args...] — rejected form:
# rc 2, nothing on stdout, the diagnostic + usage on stderr, and an EMPTY
# call log (no tool ran at all).
rej_row() {
    local label="$1" want="$2"
    shift 2
    run_verify ff "$@"
    [ "$RC" -eq 2 ] || { fail "$label — rc $RC, want 2"; return; }
    [ -s "$FX/out" ] && { fail "$label — wrote to stdout: '$(head -n1 "$FX/out")'"; return; }
    [ -s "$CALL_LOG" ] && { fail "$label — a stubbed tool ran ($(head -n1 "$CALL_LOG"))"; return; }
    if grep -qF -- "$want" "$FX/err" && grep -qF 'usage: ./layout/verify.sh' "$FX/err"; then
        pass "$label"
    else
        fail "$label — stderr lacks '$want' + usage:"
        sed 's/^/    /' "$FX/err" >&2
    fi
}

BEFORE="$(git -C "$REPO_ROOT" status --porcelain -- layout)"

echo "=== 1. accepted forms: stage 1 entered, stopped by the first stub (fail-fast, rc 1) ==="
ff_row "no args start the full run at stage 1"
ff_row "--quick starts the short run at the same stage 1" --quick

echo "=== 2. rejected forms: rc 2, usage on stderr, no tool invoked ==="
rej_row "typo --quik is rejected, not a full run" "unknown flag: '--quik'" --quik
rej_row "single EMPTY argument is rejected (an unset wrapper variable)" "unknown flag: ''" ''
rej_row "--quick with a trailing argument is bad arguments" "bad arguments: --quick extra" --quick extra
rej_row "-h is rejected like any unknown flag" "unknown flag: '-h'" -h

echo "=== 3. --quick: stops after step 5f (pass-through stubs, rc 0) ==="
run_verify pt --quick
QUICK_BANNERS="$(keys_line "$FX/out")"
cp "$FX/trace" "$FX/trace.quick"
QUICK_LAST="$(tail -n1 "$FX/trace")"
QUICK_WANT="1. 2. 3. 4. 5. 5b. 5c. 5d. 5e. 5f. skipped"
if [ "$RC" -ne 0 ]; then
    fail "--quick pass-through — rc $RC, want 0 (stubs succeed, nothing to write)"
    sed 's/^/    /' "$FX/err" >&2
elif [ "$QUICK_BANNERS" != "$QUICK_WANT" ]; then
    fail "--quick — stage banners '$QUICK_BANNERS', want '$QUICK_WANT'"
elif [ "$QUICK_LAST" != "uv run --with klayout python3 layout/macro/check_pins.py" ]; then
    fail "--quick — last call '$QUICK_LAST', want the step-5f pin check (a full-run stage ran)"
else
    pass "--quick — banners 1..5f then skipped; the last call is the 5f pin check, no full-run stage entered"
fi

echo "=== 4. no args: the full run through step 12, macro LVS included (pass-through stubs, rc 0) ==="
run_verify pt
FULL_BANNERS="$(keys_line "$FX/out")"
FULL_WANT="1. 2. 3. 4. 5. 5b. 5c. 5d. 5e. 5f. 6. 8. 9. 10. 11. 12."
NQUICK="$(wc -l < "$FX/trace.quick")"
NQUICK=$((NQUICK + 0))
NFULL="$(wc -l < "$FX/trace")"
NFULL=$((NFULL + 0))
INTACT="$(line_of 'klt lvs WORK/lvs-macro-request.json')"
CUT="$(line_of 'klt lvs WORK/lvs-macro-cut-request.json')"
# What the macro LVS must look like in the trace (issue #665): two compares,
# each a single `klt lvs` reached through uvx at the released package pinned
# in layout/macro/klt-version (issue #835), and no standalone `klt extract`
# of the macro -- the layout is extracted once, inside each compare.
KLT_VERSION="$(cat "$REPO_ROOT/layout/macro/klt-version")"
# The pin must be a bare release version (issue #780's rule for the commit
# pin it replaced): the pin comparison below is against whatever this file
# says, so a git URL, a branch name or an empty file would still reach the
# stub verbatim and count as pinned.
if [[ "$KLT_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    pass "layout/macro/klt-version is a bare release version"
else
    fail "layout/macro/klt-version is '$KLT_VERSION', want MAJOR.MINOR.PATCH"
fi
# The development commit the entry point ran before that release is kept for
# reproducing that evidence only (layout/reports/README.md, "The report before
# issue #835"); the retained command splices it into a git+ URL, so it must
# stay a full commit sha -- and must not be what lvs.sh selects.
KLT_REVISION="$(cat "$REPO_ROOT/layout/macro/klt-revision")"
if [[ "$KLT_REVISION" =~ ^[0-9a-f]{40}$ ]]; then
    pass "layout/macro/klt-revision is a full lowercase commit sha"
else
    fail "layout/macro/klt-revision is '$KLT_REVISION', want 40 lowercase hex characters"
fi
MACRO_LVS_PIN="uvx --from klayout-tools==$KLT_VERSION "
MACRO_COMPARES="$(grep -cE '^uvx .*klt lvs WORK/lvs-macro(-cut)?-request\.json' "$FX/trace" || true)"
PINNED="$(grep -cF -- "$MACRO_LVS_PIN" "$FX/trace" || true)"
STANDALONE="$(grep -cE '^klt extract .*(WORK/macro-|layout/macro/sram_256x32\.gds)' "$FX/trace" || true)"
if [ "$RC" -ne 0 ]; then
    fail "no-arg pass-through — rc $RC, want 0 (stubs succeed, nothing to write)"
    sed 's/^/    /' "$FX/err" >&2
elif [ "$FULL_BANNERS" != "$FULL_WANT" ]; then
    fail "no args — stage banners '$FULL_BANNERS', want '$FULL_WANT'"
elif [ "$NFULL" -le "$NQUICK" ] || [ "$(head -n "$NQUICK" "$FX/trace")" != "$(cat "$FX/trace.quick")" ]; then
    fail "no args — the --quick call trace ($NQUICK calls) is not a strict prefix of the full run's ($NFULL calls)"
elif [ -z "$INTACT" ] || [ -z "$CUT" ] || [ "$INTACT" -ge "$CUT" ]; then
    fail "no args — macro LVS not played through: intact compare at line '${INTACT:-none}', cut compare at '${CUT:-none}', want both, intact first"
elif [ "$MACRO_COMPARES" != 2 ] || [ "$PINNED" != 2 ]; then
    fail "no args — $MACRO_COMPARES macro compare(s) through uvx, $PINNED at the pinned release ($KLT_VERSION), want 2 and 2:"
    grep -E 'lvs-macro' "$FX/trace" | sed 's/^/    /' >&2
elif [ "$STANDALONE" != 0 ]; then
    fail "no args — $STANDALONE standalone klt extract call(s) on the macro, want none (one extraction a verdict):"
    grep -E '^klt extract .*(WORK/macro-|layout/macro/)' "$FX/trace" | sed 's/^/    /' >&2
else
    pass "no args — banners 1..12; the --quick trace is its strict prefix; macro LVS intact then cut compare ran, each once, through uvx at klt ==$KLT_VERSION, no standalone extract"
fi

echo "=== 5. mutation self-check: '' taken as a full run (the pre-#742 defect) is caught ==="
MUT="$FX/mut"
mkdir -p "$MUT/layout"
sed -e 's/^if \[ \$# -eq 1 \]; then$/if [ $# -eq 1 ] \&\& [ -n "$1" ]; then/' \
    "$VERIFY" > "$MUT/layout/verify.sh"
if ! grep -q '^if \[ \$# -eq 1 \] && \[ -n "$1" ]; then$' "$MUT/layout/verify.sh"; then
    fail "mutation template drifted — sed no longer matches verify.sh's dispatch; update it"
else
    cp "$REPO_ROOT/layout/lvs_request.sh" "$MUT/layout/lvs_request.sh"
    chmod +x "$MUT/layout/verify.sh"
    : > "$CALL_LOG"
    mrc=0
    STUB_LOG="$CALL_LOG" STUB_EXIT=1 PATH="$FX/bin:$PATH" \
        "$MUT/layout/verify.sh" '' >"$FX/out" 2>"$FX/err" || mrc=$?
    if [ "$mrc" -eq 1 ] && [ "$(keys_line "$FX/out")" = "1." ] && [ -s "$CALL_LOG" ]; then
        pass "mutated dispatch takes '' as a full run (rc 1, stage 1. entered, tool called) — the section-2 row fails on it"
    else
        fail "mutated dispatch no longer exhibits the regression (rc $mrc) — mutation check is vacuous; update it"
    fi
fi

echo "=== 6. committed layout untouched ==="
AFTER="$(git -C "$REPO_ROOT" status --porcelain -- layout)"
if [ "$BEFORE" = "$AFTER" ]; then
    pass "git status --porcelain -- layout unchanged (stubs never write a committed file)"
else
    fail "layout/ changed during the test:"
    echo "$AFTER" | sed 's/^/    /' >&2
fi

echo
if [ "$FAIL" -eq 0 ]; then
    echo "test-verify-dispatch: $PASS passed, 0 failed"
else
    echo "test-verify-dispatch: $PASS passed, $FAIL FAILED" >&2
    exit 1
fi
