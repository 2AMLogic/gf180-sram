#!/usr/bin/env bash
# test-generate-dispatch.sh — regression guard for the flag-dispatch
# contract of layout/reports/generate.sh (issue #504).
#
# PR #502 (issue #500) replaced generate.sh's interleaved negative `if`
# guards with one `case` dispatcher whose contract is explicit: exactly
# one flag selects exactly one block, zero arguments selects the full
# run, anything else prints usage on stderr and exits 2 without invoking
# any tool. That contract regressed once inside the PR's own lifetime —
# the first head (7eb73ea) routed a single EMPTY argument to the
# full-run branch, so `generate.sh "$mode"` with an unset `mode` would
# have overwritten the entire committed report set; caught by review,
# not by a test, and fixed in 0d20c24. A mis-dispatch here overwrites
# committed signoff reports in place (layout/reports/README.md
# "Freshness"), so this table is pinned by a test, in the same
# fault-injection style as test-check-repo-hygiene.sh.
#
# klt, uv, uvx and python3 are replaced by stubs on PATH that append
# "<tool> <argv>" to a call log and then exit $STUB_EXIT -- except a call
# whose "<tool> <argv>" equals STUB_FAIL_CALL, which exits
# STUB_FAIL_CALL_RC instead (the fault injection of sections 9 and 10). Two
# modes:
#   fail-fast (exit 1) — the script runs under `set -e`, so the first
#     stubbed call both proves a work function was entered and stops the
#     run before anything is written; this covers every row of the table
#     measured during review of PR #502 at 0d20c242;
#   pass-through (exit 0) — every stubbed tool "succeeds" writing
#     nothing (commit_report IS python3, so no committed report can be
#     written), letting the run play through for the checks fail-fast
#     cannot observe: the no-arg full-run ORDER (0r,0c,0,1-5,0a,0m,done
#     — the trailing `done` banner is printed only by the full-run
#     branch), and each `--native` form reaching its native sub-branch
#     (`0n.`; `0mn.` for `--macro --native`, section 9), with GF180_PDK_PATH
#     pointed at a nonexistent dir so sim/lib/pdk_env.sh refuses the install
#     check right after the banner — deterministic, no PDK needed. Sections
#     7–9 check the destinations and --print arguments on each DRC write,
#     including native writes against a fixture PDK (issues #661, #1220).
#     Section 8 pins tool selection:
#     the --macro block's LVS alone reaches klt through uvx at the released
#     package in layout/macro/klt-version (issues #665, #835), and every other
#     uvx call still selects klt through the T1 pin in signoff/klt-version --
#     the macro supply ERC (0me., issue #946) included. Section 10 runs the
#     supply ERC table issue #972 gave for `--erc` and `--macro-erc`: a `klt
#     erc` exit of 0 or 4 goes on to one write and one validation, exit 3
#     stops before the write, a failing validator stops after it, and a
#     failed `--macro-erc` box check skips all three -- then that the
#     generator has one call site for each of those steps.
#
# The stubs live under an exec-capable fixture directory that
# scripts/ci/fixture_dir.py selects: on a noexec tmp dir a PATH lookup
# would skip a stub for the real tool (issue #621), so the klt stub is
# executed through its absolute path first, and the suite aborts if it
# does not run. Section 6 pins that gate.
#
# The last section re-introduces the pre-0d20c24 defect (empty first
# argument routed to the full run) in a scratch COPY of the script and
# asserts the `''` row's expectations now fail — proving this guard
# catches the exact regression it exists for. The copy's ROOT resolves
# outside the repo, so it cannot touch anything committed either.
#
# Needs no PDK, no klt, no network; runs in seconds.

set -euo pipefail

TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GEN="$TEST_DIR/../../../layout/reports/generate.sh"
REPO_ROOT="$(cd "$TEST_DIR/../../.." && pwd)"

# shellcheck source=fixture-dir.sh
source "$TEST_DIR/fixture-dir.sh"
# shellcheck source=stage-banners.sh
source "$TEST_DIR/stage-banners.sh"

# make_stubs <dir> — build the stub set under <dir>/bin. One stub under
# four names. It never touches the filesystem beyond the test logs —
# that is what makes a played-through run safe.
make_stubs() {
    mkdir -p "$1/bin"
    cat > "$1/bin/stub" <<'STUB'
#!/usr/bin/env bash
printf '%s %s\n' "${0##*/}" "$*" >> "$STUB_LOG"
if [[ -n "${STUB_FAIL_CALL:-}" && "${0##*/} $*" == "$STUB_FAIL_CALL" ]]; then exit "${STUB_FAIL_CALL_RC:-1}"; fi
# Record one row per DRC write, even when --print is absent. Read the
# template as one argument so an unquoted, word-split summary fails too.
if [[ -n ${DRC_LOG:-} && ${0##*/} == python3 && ${1:-} == */commit_report.py &&
      ${2:-} == commit && ${4:-} == layout/reports/drc-* ]]; then
    {
        printf '%s' "$4"
        shift 4
        while (( $# )); do
            if [[ $1 == --print ]]; then printf '\t%s' "${2:-}"; fi
            shift
        done
        printf '\n'
    } >> "$DRC_LOG"
fi
exit "${STUB_EXIT:-1}"
STUB
    chmod +x "$1/bin/stub"
    local tool
    for tool in klt uv uvx python3; do ln -s stub "$1/bin/$tool"; done
}

# Take an exec-capable fixture dir (the default tmp dir may be noexec) from
# the search the Python suites use; it prints the abort line and fails if
# none is. Real python3: the stubs are not on PATH yet.
FX="$(python3 "$TEST_DIR/../fixture_dir.py" test-generate-dispatch loom-test-generate-dispatch. "the real generator")"
trap 'rm -rf "$FX"' EXIT
# Keep make_stubs a plain command. On the left of `||`, bash turns `set -e`
# off inside it, and a half-built stub set would let a later call reach the
# real tool (issue #621).
make_stubs "$FX"
stubs_exec "$FX" || { echo "test-generate-dispatch: ABORT — the klt stub does not execute; the real generator was NOT run" >&2; exit 1; }

CALL_LOG="$FX/calls.log"
RC=0

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1" >&2; FAIL=$((FAIL + 1)); }

# run_gen <ff|pt> [args...] — run the real script with stubbed tools,
# capturing stdout/stderr/rc. ff = fail-fast stubs (exit 1),
# pt = pass-through stubs (exit 0). Sets RC.
run_gen() {
    local mode="$1" rc=0
    shift
    : > "$CALL_LOG"
    : > "$FX/drc-writes"
    STUB_LOG="$CALL_LOG" DRC_LOG="$FX/drc-writes" \
    STUB_EXIT="$([ "$mode" = pt ] && echo 0 || echo 1)" \
    PATH="$FX/bin:$PATH" \
    "$GEN" "$@" >"$FX/out" 2>"$FX/err" || rc=$?
    RC="$rc"
}

# run_gen_except <call> <rc> [args...] — as run_gen pt, except that the one
# stubbed call whose "<tool> <argv>" equals <call> exits <rc>. Sets RC and
# leaves $CALL_LOG.
run_gen_except() {
    local rc=0
    : > "$CALL_LOG"
    STUB_LOG="$CALL_LOG" STUB_EXIT=0 STUB_FAIL_CALL="$1" STUB_FAIL_CALL_RC="$2" \
    PATH="$FX/bin:$PATH" \
    "$GEN" "${@:3}" >"$FX/out" 2>"$FX/err" || rc=$?
    RC="$rc"
}

# ff_row <label> <expected-stage-keys|none> [args...] — accepted form
# under fail-fast stubs: rc 1 (the first stub stops the run), exactly
# the named stage banners, and at least one stubbed call.
ff_row() {
    local label="$1" want="$2" got
    shift 2
    run_gen ff "$@"
    [ "$RC" -eq 1 ] || { fail "$label — rc $RC, want 1 (fail-fast stub)"; return; }
    got="$(keys_line "$FX/out")"
    [ "$got" = "$want" ] || { fail "$label — stage banners '$got', want '$want'"; return; }
    [ -s "$CALL_LOG" ] || { fail "$label — no stubbed tool ran (stage never entered)"; return; }
    pass "$label"
}

# rej_row <label> <expected-stderr-substring> [args...] — rejected form:
# rc 2, no stage banner, the diagnostic + usage on stderr, and an EMPTY
# call log (no tool ran at all).
rej_row() {
    local label="$1" want="$2" got
    shift 2
    run_gen ff "$@"
    [ "$RC" -eq 2 ] || { fail "$label — rc $RC, want 2"; return; }
    got="$(keys_line "$FX/out")"
    [ -z "$got" ] || { fail "$label — entered stage '$got'"; return; }
    [ -s "$CALL_LOG" ] && { fail "$label — a stubbed tool ran ($(head -n1 "$CALL_LOG"))"; return; }
    if grep -qF -- "$want" "$FX/err" && grep -qF 'usage: ./layout/reports/generate.sh' "$FX/err"; then
        pass "$label"
    else
        fail "$label — stderr lacks '$want' + usage:"
        sed 's/^/    /' "$FX/err" >&2
    fi
}

BEFORE="$(git -C "$REPO_ROOT" status --porcelain -- layout/reports)"

echo "=== 1. accepted forms: exactly their own stage entered (fail-fast stubs, rc 1) ==="
ff_row "no args enter the full run's first stage (0r.)" "0r."
ff_row "--row-path enters only the row decoder strip" "0r." --row-path
ff_row "--control enters only the control block" "0c." --control
ff_row "--column-path enters only the column path" "0." --column-path
ff_row "--column-path --native enters the column path (0n. sub-branch covered in section 4)" "0." --column-path --native
ff_row "--erc enters only step 5, the array supply ERC" "5." --erc
ff_row "--macro enters only the assembled-macro block" "0m." --macro
ff_row "--macro --native enters the assembled-macro block (0mn. sub-branch covered in section 9)" "0m." --macro --native
ff_row "--macro-erc enters only the macro supply ERC" "0me." --macro-erc
ff_row "--array64 enters only the 64 x 128 array block" "0a." --array64

echo "=== 2. rejected forms: rc 2, usage on stderr, no tool invoked ==="
rej_row "single EMPTY argument is rejected (the PR #502 regression)" "unknown flag:" ''
rej_row "unknown flag --bogus" "unknown flag: --bogus" --bogus
rej_row "--native alone is rejected" "unknown flag: --native" --native
rej_row "-h is rejected like any unknown flag" "unknown flag: -h" -h
rej_row "--column-path '' (empty second arg) is bad arguments" "bad arguments:" --column-path ''
rej_row "--array64 --native is bad arguments" "bad arguments:" --array64 --native
rej_row "--macro --foo is bad arguments" "bad arguments:" --macro --foo
rej_row "--macro-erc --native is bad arguments" "bad arguments:" --macro-erc --native
rej_row "--column-path --foo is bad arguments" "bad arguments:" --column-path --foo
rej_row "three arguments are bad arguments" "bad arguments:" --row-path --control extra

echo "=== 3. no-arg full run: dispatch reached the full-run branch, full order (pass-through stubs) ==="
run_gen pt
[ "$RC" -eq 0 ] || { fail "no-arg pass-through run — rc $RC, want 0 (stubs succeed, nothing to write)"; }
GOT="$(keys_line "$FX/out")"
WANT="0r. 0c. 0. 1. 2. 3. 4. 5. 0a. 0m. 0me. done"
if [ "$RC" -eq 0 ] && [ "$GOT" = "$WANT" ]; then
    pass "full ordered stage list by banner order (0r,0c,0,1-5,0a,0m,0me,done — done is full-run-only)"
else
    fail "no-arg pass-through run — banners '$GOT', want '$WANT'"
fi

echo "=== 4. --column-path --native reaches the native sub-branch (pass-through stubs) ==="
: > "$CALL_LOG"
rc=0
STUB_LOG="$CALL_LOG" STUB_EXIT=0 PATH="$FX/bin:$PATH" GF180_PDK_PATH="$FX/no-such-pdk" \
    "$GEN" --column-path --native >"$FX/out" 2>"$FX/err" || rc=$?
GOT="$(keys_line "$FX/out")"
if [ "$rc" -eq 1 ] && [ "$GOT" = "0. 0n." ]; then
    pass "0. then 0n. entered; pdk_env.sh refuses the fake install right after the 0n. banner (rc 1, no PDK needed)"
else
    fail "--column-path --native pass-through — rc $rc, banners '$GOT', want rc 1 / '0. 0n.'"
fi

echo "=== 5. mutation self-check: '' routed to the full run (pre-0d20c24 defect) is caught ==="
MUT="$FX/mut"
mkdir -p "$MUT/layout/reports"
sed -e 's/^if \[ \$# -eq 0 \]; then$/if [ $# -eq 0 ] || [ -z "${1:-}" ]; then/' \
    "$GEN" > "$MUT/layout/reports/generate.sh"
if ! grep -q '^if \[ \$# -eq 0 \] || \[ -z "\${1:-}" \]; then$' "$MUT/layout/reports/generate.sh"; then
    fail "mutation template drifted — sed no longer matches generate.sh's dispatch; update it"
else
    cp "$REPO_ROOT/layout/lvs_request.sh" "$MUT/layout/lvs_request.sh"
    mkdir -p "$MUT/signoff" && cp "$REPO_ROOT/signoff/klt-version" "$MUT/signoff/klt-version"
    chmod +x "$MUT/layout/reports/generate.sh"
    : > "$CALL_LOG"
    mrc=0
    STUB_LOG="$CALL_LOG" STUB_EXIT=1 PATH="$FX/bin:$PATH" \
        "$MUT/layout/reports/generate.sh" '' >"$FX/out" 2>"$FX/err" || mrc=$?
    GOT="$(keys_line "$FX/out")"
    if [ "$mrc" -eq 1 ] && [ "$GOT" = "0r." ] && [ -s "$CALL_LOG" ]; then
        pass "mutated dispatch reroutes '' to the full run (rc 1, 0r. entered, tool called) — the section-2 row fails on it"
    else
        fail "mutated dispatch no longer exhibits the regression (rc $mrc, banners '$GOT') — mutation check is vacuous; update it"
    fi
fi

echo "=== 6. noexec stubs: gate refuses to run the generator, fallback tool never runs ==="
NX="$FX/noexec"
make_stubs "$NX"
chmod -x "$NX/bin/stub"
mkdir -p "$NX/fallback"
printf '#!/usr/bin/env bash\necho ran >> "%s/fallback.ran"\nexit 0\n' "$NX" > "$NX/fallback/klt"
printf '#!/usr/bin/env bash\nklt\n' > "$NX/fake-gen.sh"
chmod +x "$NX/fallback/klt" "$NX/fake-gen.sh"
sum_reports() { (cd "$REPO_ROOT" && find layout/reports -type f -print0 | sort -z | xargs -0 sha256sum); }
SUM_BEFORE="$(sum_reports)"
# The gate exactly as the top of this script applies it;
# the stand-in generator calls `klt` by PATH lookup, which would reach the
# fallback.
if stubs_exec "$NX"; then
    GATE_PASSED=1
    PATH="$NX/bin:$NX/fallback:$PATH" "$NX/fake-gen.sh" || true
else
    GATE_PASSED=0
fi
if [ "$GATE_PASSED" -eq 1 ]; then
    fail "non-executable stubs were reported executable — gate is vacuous"
elif [ -e "$NX/fallback.ran" ]; then
    fail "fallback tool ran despite non-executable stubs"
elif [ "$SUM_BEFORE" != "$(sum_reports)" ]; then
    fail "tracked layout/reports bytes changed"
else
    pass "non-executable stubs detected; generator not run, fallback never ran, report bytes unchanged"
fi

echo "=== 7. DRC summaries print from the write itself: no read-only status call (pass-through stubs) ==="
# Compare the complete sequence. A missing, additional or duplicate write
# changes a row, as does a summary attached to the wrong destination.
check_drc_writes() {
    local mode="$1" report label summary
    shift
    if [ "$RC" -ne 0 ]; then
        fail "$mode pass-through — rc $RC, want 0"
        return
    fi
    for report in "$@"; do
        label="$report"
        case "$report" in drc-bitcell|drc-array) label=status ;; esac
        summary="$label: {status} | violations: {violation_count}"
        if [[ $report == drc-native-macro ]]; then
            summary+=' | rule categories: {coverage_assertion[observed]}/{coverage_assertion[expected]}'
        fi
        printf 'layout/reports/%s.json\t%s\n' "$report" "$summary"
    done > "$FX/expected-drc"
    if ! diff -u "$FX/expected-drc" "$FX/drc-writes"; then
        fail "$mode — DRC destinations or write-time summaries differ"
    elif grep -qF 'commit_report.py status ' "$CALL_LOG"; then
        fail "$mode — unexpected read-only status call"
    else
        pass "$mode — every expected DRC report written once with its own summary"
    fi
}
row_reports=(drc-row-path)
control_reports=(drc-sram-ctrl drc-col-decode)
column_reports=(drc-column-precharge-slice drc-column-io-slice drc-column-band drc-column-abut)
run_gen pt --row-path
check_drc_writes --row-path "${row_reports[@]}"
run_gen pt --control
check_drc_writes --control "${control_reports[@]}"
run_gen pt --column-path
check_drc_writes --column-path "${column_reports[@]}"

echo "=== 8. tool selection: the macro LVS alone runs at its own klt pin; every other uvx keeps the T1 pin (pass-through stubs) ==="
# layout/macro/lvs.sh is the --macro block's LVS (issue #665): one `klt lvs`
# through uvx at the released package in layout/macro/klt-version (issue
# #835), no standalone extract of a scratch macro copy (the block's own flat
# `klt extract` of the committed GDS, for extract-macro.json, is not one). The
# array64 and ERC blocks keep selecting klt through
# `klayout-tools==$(cat signoff/klt-version)`, which this pin must leave alone.
T1_PIN="klayout-tools==$(cat "$REPO_ROOT/signoff/klt-version")"
MACRO_PIN="uvx --from klayout-tools==$(cat "$REPO_ROOT/layout/macro/klt-version") "
# Issue #946: the --macro block ends with the macro supply ERC (0me.), which
# mints erc-macro-supply.json for T1 item 11 -- at the T1 pin, like the array
# ERC, never at the macro LVS's own pin.
MACRO_ERC_CALL="uvx --from $T1_PIN klt erc layout/macro/sram_256x32.gds layout/macro/erc-supply-spec.json --findings-only --omit-antenna-tables --format json"
run_gen pt --macro
MACRO_COMPARES="$(grep -cE '^uvx .*klt lvs \S*/lvs-macro-request\.json' "$CALL_LOG" || true)"
MACRO_PINNED="$(grep -cF -- "$MACRO_PIN" "$CALL_LOG" || true)"
MACRO_EXTRACTS="$(grep -cE '^klt extract .*\S*/macro-(leafpins|abstract)' "$CALL_LOG" || true)"
MACRO_ERCS="$(grep -cF -- "$MACRO_ERC_CALL" "$CALL_LOG" || true)"
# The spec's derived periphery boxes are checked against the GDS first.
BOX_CHECK_LINE="$(grep -nE '^uvx .*erc_periphery_boxes\.py layout/macro/sram_256x32\.gds' "$CALL_LOG" | head -n1 | cut -d: -f1 || true)"
ERC_LINE="$(grep -nF -- "$MACRO_ERC_CALL" "$CALL_LOG" | head -n1 | cut -d: -f1 || true)"
if [ "$RC" -ne 0 ]; then
    fail "--macro pass-through — rc $RC, want 0 (stubs succeed, nothing to write)"
elif [ "$(keys_line "$FX/out")" != "0m. 0me." ]; then
    fail "--macro — stage banners '$(keys_line "$FX/out")', want '0m. 0me.'"
elif [ "$MACRO_COMPARES" != 1 ] || [ "$MACRO_PINNED" != 1 ] || [ "$MACRO_EXTRACTS" != 0 ]; then
    fail "--macro — $MACRO_COMPARES macro compare(s), $MACRO_PINNED at the macro pin, $MACRO_EXTRACTS standalone extract(s) of a scratch macro copy; want 1, 1, 0"
elif [ "$MACRO_ERCS" != 1 ]; then
    fail "--macro — $MACRO_ERCS macro supply ERC call(s) at the T1 pin over the committed spec; want 1"
elif [ -z "$BOX_CHECK_LINE" ] || [ "$BOX_CHECK_LINE" -ge "$ERC_LINE" ]; then
    fail "--macro — the periphery-box check did not run before the macro supply ERC"
else
    pass "--macro — one klt lvs through uvx at layout/macro/klt-version; no standalone macro extract; one klt erc at the T1 pin"
fi
run_gen pt
check_drc_writes "full run" "${row_reports[@]}" "${control_reports[@]}" "${column_reports[@]}" \
    drc-bitcell drc-array drc-array-64x128 drc-macro
ARRAY64_DRC="uvx --from $T1_PIN --with klayout==0.30.12 klt drc --deck gf180mcu --format json layout/sram_64x128/sram_64x128_array.gds"
if [[ $(grep -cxF -- "$ARRAY64_DRC" "$CALL_LOG" || true) == 1 ]]; then
    pass "full run — the 64 x 128 array DRC uses the pinned klt and KLayout"
else
    fail "full run — expected one pinned 64 x 128 array DRC call"
fi
OTHER_UVX="$(grep -E '^uvx ' "$CALL_LOG" | grep -cvF -- 'lvs-macro-request.json' || true)"
OTHER_PINNED="$(grep -E '^uvx ' "$CALL_LOG" | grep -vF -- 'lvs-macro-request.json' | grep -cF -- "$T1_PIN" || true)"
if [ "$RC" -ne 0 ]; then
    fail "no-arg pass-through — rc $RC, want 0 (stubs succeed, nothing to write)"
elif [ "$OTHER_UVX" -eq 0 ] || [ "$OTHER_UVX" != "$OTHER_PINNED" ]; then
    fail "full run — $OTHER_PINNED of $OTHER_UVX uvx call(s) outside the macro LVS select $T1_PIN; want all"
else
    pass "full run — all $OTHER_UVX uvx call(s) outside the macro LVS still select $T1_PIN"
fi

echo "=== 9. native DRC writes and macro deck selection (pass-through stubs) ==="
# Issue #849: the 0mn. block runs the pinned PDK tree's own deck through
# `uvx --from klayout-tools==<signoff/klt-version> --with klayout==0.30.12
# klt drc --engine klayout --deck-file <pdk>/libs.tech/klayout/tech/drc/
# gf180mcu.drc`, asserts NATIVE_MACRO_RULE_CATEGORIES and commits
# drc-native-macro.json through commit_report with a --print. A fake install
# lets the run play through the deck check: pdk_env.sh accepts any
# GF180_PDK_PATH holding the two model files and a SOURCES naming the pinned
# revision, no real PDK involved. The asserted count is read back from the
# committed report, so the constant and the minted evidence cannot drift
# apart silently. A nonexistent install is refused right after the 0mn.
# banner, as in section 4.
FAKE_PDK="$FX/fake-pdk"
PIN="$(tr -d '[:space:]' < "$REPO_ROOT/sim/lib/pdk_pin.txt")"
mkdir -p "$FAKE_PDK/libs.tech/ngspice" "$FAKE_PDK/libs.tech/klayout/tech/drc"
: > "$FAKE_PDK/libs.tech/ngspice/sm141064.ngspice"
: > "$FAKE_PDK/libs.tech/ngspice/design.ngspice"
: > "$FAKE_PDK/libs.tech/klayout/tech/drc/gf180mcu.drc"
: > "$FAKE_PDK/libs.tech/klayout/tech/drc/run_drc.py"
printf 'open_pdks %s\n' "$PIN" > "$FAKE_PDK/SOURCES"
GF180_PDK_PATH="$FAKE_PDK" run_gen pt --column-path --native
check_drc_writes "--column-path --native" "${column_reports[@]}" \
    drc-native-column-precharge-slice drc-native-column-io-slice drc-native-column-abut
NATIVE_PIN="uvx --from klayout-tools==$(cat "$REPO_ROOT/signoff/klt-version") --with klayout==0.30.12 klt drc --engine klayout --deck-file $FAKE_PDK/libs.tech/klayout/tech/drc/gf180mcu.drc "
GF180_PDK_PATH="$FAKE_PDK" run_gen pt --macro --native
check_drc_writes "--macro --native" drc-macro drc-native-macro
GOT="$(keys_line "$FX/out")"
NATIVE_CALLS="$(grep -cF -- "$NATIVE_PIN" "$CALL_LOG" || true)"
WANT_N="$(sed -n '/^  "coverage_assertion": {/,/^  }/ s/^ *"expected": \([0-9][0-9]*\),$/\1/p' "$REPO_ROOT/layout/reports/drc-native-macro.json" | head -n 1)"
NATIVE_N="$(grep -F -- "$NATIVE_PIN" "$CALL_LOG" | sed -n 's/.*--expect-rule-categories \([0-9][0-9]*\) .*/\1/p' | head -n 1)"
if [ "$RC" -ne 0 ]; then
    fail "--macro --native pass-through — rc $RC, want 0 (stubs succeed, nothing to write)"
elif [ "$GOT" != "0m. 0me. 0mn." ]; then
    fail "--macro --native — stage banners '$GOT', want '0m. 0me. 0mn.'"
elif [ "$NATIVE_CALLS" != 1 ]; then
    fail "--macro --native — $NATIVE_CALLS native klt drc call(s) at the T1 pin over the resolved PDK's deck; want 1"
elif [ -z "$WANT_N" ] || [ "$NATIVE_N" != "$WANT_N" ]; then
    fail "--macro --native — asserts '$NATIVE_N' rule categories; the committed drc-native-macro.json recorded '$WANT_N'"
else
    pass "--macro --native — one klt drc at the T1 pin over the resolved PDK's deck, asserting the committed report's $WANT_N categories"
fi
: > "$CALL_LOG"
rc=0
SCOPE_CHECK="uv run --with klayout==0.30.12 python3 layout/reports/check_sramcore_scope.py layout/macro/sram_256x32.gds sram_256x32"
STUB_FAIL_CALL="$SCOPE_CHECK" STUB_LOG="$CALL_LOG" STUB_EXIT=0 PATH="$FX/bin:$PATH" GF180_PDK_PATH="$FAKE_PDK" \
    "$GEN" --macro --native >"$FX/out" 2>"$FX/err" || rc=$?
if [ "$rc" -eq 1 ] && [ "$(tail -n 1 "$CALL_LOG")" = "$SCOPE_CHECK" ] && ! grep -qF 'layout/reports/drc-native-macro.json' "$CALL_LOG"; then
    pass "a failed SramCore check stops regeneration before the native report write"
else
    fail "a failed SramCore check must stop regeneration before the native report write"
fi
: > "$CALL_LOG"
rc=0
STUB_LOG="$CALL_LOG" STUB_EXIT=0 PATH="$FX/bin:$PATH" GF180_PDK_PATH="$FX/no-such-pdk" \
    "$GEN" --macro --native >"$FX/out" 2>"$FX/err" || rc=$?
GOT="$(keys_line "$FX/out")"
if [ "$rc" -eq 1 ] && [ "$GOT" = "0m. 0me. 0mn." ]; then
    pass "0m., 0me. then 0mn. entered; pdk_env.sh refuses the fake install right after the 0mn. banner (rc 1, no PDK needed)"
else
    fail "--macro --native without a PDK — rc $rc, banners '$GOT', want rc 1 / '0m. 0me. 0mn.'"
fi

echo "=== 10. the supply ERC steps --erc and --macro-erc share: one write, one validation, and where each failure stops (pass-through stubs) ==="
# Issue #972: step 5 (the array) and 0me (the macro) mint their supply ERC
# through one function, so both flags get the same table. klt erc exits 4
# when its overall status is not a clean antenna pass -- this run's antenna
# half reads not_checked by design -- so exits 0 and 4 both go on to ONE
# commit_report write of the committed report path, under the caller's own
# summary prefix, and ONE coverage_contract.py run over that same path. Any
# other exit (3 here) stops before the write; a failing validator stops
# after it. --macro-erc checks the N-well boxes first, and a failed check
# skips all three steps.
count_calls() { grep -cF -- "$1" "$CALL_LOG" || true; }
first_line() { grep -nF -- "$1" "$CALL_LOG" | head -n1 | cut -d: -f1 || true; }
# count_writes <report> <prefix> — the commit_report writes of <report> that
# print the <prefix> summary: both needles must sit on one logged call.
count_writes() { grep -F -- " $1 --root " "$CALL_LOG" | grep -cF -- " --print $2 {status} | erc_status:" || true; }
# tally <report> <prefix> <validate-call> — "N write(s), N validation(s)".
tally() { printf '%s write(s), %s validation(s)' "$(count_writes "$1" "$2")" "$(count_calls "$3")"; }
PIN="klayout-tools==$(cat "$REPO_ROOT/signoff/klt-version")"
BOX="uvx --from $PIN python3 $REPO_ROOT/layout/macro/erc_periphery_boxes.py layout/macro/sram_256x32.gds layout/macro/erc-supply-spec.json"
# Each row: flag, the calls a clean run logs in all, GDS, spec, report,
# summary prefix. The array's three are klt erc, the write and the
# validation -- it has no box check; the macro's add the box check first.
while read -r flag calls gds spec report prefix; do
    [ -f "$REPO_ROOT/$report" ] || { fail "$flag — $report is not a committed report; update this table"; continue; }
    erc="uvx --from $PIN klt erc $gds $spec --findings-only --omit-antenna-tables --format json"
    validate="uvx --from $PIN python3 $REPO_ROOT/scripts/ci/coverage_contract.py $report"
    write=" $report --root "
    for erc_exit in 0 4; do
        run_gen_except "$erc" "$erc_exit" "$flag"
        if [ "$RC" -eq 0 ] && [ "$(wc -l < "$CALL_LOG")" -eq "$calls" ] \
            && [ "$(count_calls "$erc")" = 1 ] && [ "$(count_writes "$report" "$prefix")" = 1 ] \
            && [ "$(count_calls "$validate")" = 1 ] \
            && [ "$(first_line "$erc")" -lt "$(first_line "$write")" ] \
            && [ "$(first_line "$write")" -lt "$(first_line "$validate")" ]; then
            pass "$flag — klt erc exit $erc_exit goes on to one write of $report ('$prefix {status}' summary), then one validation, and nothing else; rc 0"
        else
            fail "$flag — klt erc exit $erc_exit: rc $RC, $(tally "$report" "$prefix" "$validate"), $(wc -l < "$CALL_LOG") call(s) in all; want rc 0, $calls calls, 1 write then 1 validation"
        fi
    done
    run_gen_except "$erc" 3 "$flag"
    if [ "$RC" -ne 0 ] && [ "$(count_calls "$erc")" = 1 ] \
        && [ "$(count_writes "$report" "$prefix")" = 0 ] && [ "$(count_calls "$validate")" = 0 ]; then
        pass "$flag — klt erc exit 3 stops the run before the write and the validation (rc $RC)"
    else
        fail "$flag — klt erc exit 3: rc $RC, $(tally "$report" "$prefix" "$validate"); want a nonzero rc and neither"
    fi
    run_gen_except "$validate" 1 "$flag"
    if [ "$RC" -ne 0 ] && [ "$(count_writes "$report" "$prefix")" = 1 ] && [ "$(count_calls "$validate")" = 1 ] \
        && [ "$(first_line "$write")" -lt "$(first_line "$validate")" ]; then
        pass "$flag — a failing coverage validator stops the run after the write (rc $RC)"
    else
        fail "$flag — failing validator: rc $RC, $(tally "$report" "$prefix" "$validate"); want 1 write, then a nonzero rc"
    fi
    if [ "$flag" = "--macro-erc" ]; then
        # $CALL_LOG still holds the run above: box check, klt erc, write, then
        # the logged call of the failing validation.
        if [ "$(first_line "$BOX")" -lt "$(first_line "$erc")" ]; then
            pass "--macro-erc — the N-well box check runs before klt erc"
        else
            fail "--macro-erc — the N-well box check must run before klt erc"
        fi
        run_gen_except "$BOX" 1 "$flag"
        if [ "$RC" -ne 0 ] && [ "$(count_calls "$BOX")" = 1 ] && [ "$(count_calls "$erc")" = 0 ] \
            && [ "$(count_writes "$report" "$prefix")" = 0 ] && [ "$(count_calls "$validate")" = 0 ]; then
            pass "--macro-erc — a failed N-well box check stops the run before all three steps (rc $RC)"
        else
            fail "--macro-erc — failed box check: rc $RC, $(count_calls "$erc") klt erc call(s), $(tally "$report" "$prefix" "$validate"); want a nonzero rc and none"
        fi
    fi
done <<'EOF'
--erc 3 layout/sram_256x32/sram_256x32_array.gds layout/sram_256x32/erc-supply-spec.json layout/reports/erc-array-supply.json status:
--macro-erc 4 layout/macro/sram_256x32.gds layout/macro/erc-supply-spec.json layout/reports/erc-macro-supply.json erc-macro-supply:
EOF
# The steps have one call site each in the generator: the second inline copy
# is what #972 removed, so a third supply ERC report must join the function
# rather than paste the sequence again. Counted over code lines only; the
# comments name the flags too.
ERC_SITES="$(grep -v '^[[:space:]]*#' "$GEN" | grep -c -- '--omit-antenna-tables' || true)"
VALIDATOR_SITES="$(grep -v '^[[:space:]]*#' "$GEN" | grep -c -- 'coverage_contract\.py' || true)"
if [ "$ERC_SITES" = 1 ] && [ "$VALIDATOR_SITES" = 1 ]; then
    pass "generate.sh runs klt erc and the coverage validator from one call site each"
else
    fail "generate.sh — $ERC_SITES klt erc and $VALIDATOR_SITES coverage-validator call site(s); want 1 each, in the shared function"
fi

echo "=== 11. committed reports untouched ==="
AFTER="$(git -C "$REPO_ROOT" status --porcelain -- layout/reports)"
if [ "$BEFORE" = "$AFTER" ]; then
    pass "git status --porcelain -- layout/reports unchanged (stubs never write committed reports)"
else
    fail "layout/reports changed during the test:"
    echo "$AFTER" | sed 's/^/    /' >&2
fi

echo
if [ "$FAIL" -eq 0 ]; then
    echo "test-generate-dispatch: $PASS passed, 0 failed"
else
    echo "test-generate-dispatch: $PASS passed, $FAIL FAILED" >&2
    exit 1
fi
