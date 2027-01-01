#!/usr/bin/env bash
# Checks which steps and tool calls each form of layout/verify.sh runs, without
# running any tool (issues #723, #742). A typo must not start the ~40 min run,
# and a regenerated GDS that differs from HEAD must stop it.
#
#   test-verify-dispatch.sh            compare with verify-dispatch.expected
#   test-verify-dispatch.sh --update   rewrite it, then review the diff
#
# klt, uv, uvx, python3 and git are exported shell functions that only log their
# arguments, so no layout can be written. Needs no PDK, klt or network.
# shellcheck disable=SC2119,SC2120  # run without arguments is the full run
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
EXPECTED=$PWD/verify-dispatch.expected
cd ../../..
FX="$(mktemp -d)"
trap 'rm -rf "$FX"' EXIT
export FX FAIL_CALL=

# Log one call, then succeed, except that the compare of the cut macro exits 3
# (mismatch), as lvs.sh requires. The call that equals $FAIL_CALL exits 1.
stub() {
    echo "  $*" >> "$FX/log"
    case "  $*" in
        "$FAIL_CALL") return 1 ;;
        *' klt lvs '*/lvs-macro-cut-request.json*) return 3 ;;
    esac
}
klt() { stub klt "$@"; }
uv() { stub uv "$@"; }
uvx() { stub uvx "$@"; }
python3() { stub python3 "$@"; }
git() { stub git "$@"; }
mktemp() { mkdir -p "$FX/work" && echo "$FX/work"; }
export -f stub klt uv uvx python3 git mktemp
[[ $(bash -c 'type -t klt uv uvx python3 git' | xargs) == 'function function function function function' ]] ||
    { echo "ABORT: the stubs are not in effect; verify.sh was not run" >&2; exit 1; }

# Run one form. Its step banners and tool calls land in $FX/log, in order.
run() {
    RC=0
    : > "$FX/log"
    ./layout/verify.sh "$@" >> "$FX/log" 2> "$FX/err" || RC=$?
}
calls() { grep '^  ' "$FX/log" || true; }

{
    echo '# Steps entered by each form. Rejected forms exit 2 and call no tool.'
    for form in '' --quick --quik "''" '--quick extra' -h; do
        eval "run $form"
        # shellcheck disable=SC2046  # split on purpose: one line per form
        echo "[$form] exit $RC, $(calls | wc -l) calls:" \
            $(sed -n 's/^=== \([^ ]*\).*/\1/p' "$FX/log") \
            $(grep -o 'unknown flag\|bad arguments\|^usage' "$FX/err")
    done
    printf '\n# Every call of the full run\n'
    run
    grep . "$FX/log"
    printf '\n# The run when a regenerated GDS differs from HEAD\n'
    FAIL_CALL=$(calls | grep '^  git diff --quiet ' || true)
    run
    grep . "$FX/log"
    echo "exit $RC"
} | sed -e "s|$FX/work|\$WORK|g; s|$PWD|\$ROOT|g" \
    -e "s|klayout-tools==$(cat layout/macro/klt-version) |klayout-tools==\$MACRO_KLT |" \
    > "$FX/actual"

if [[ ${1:-} == --update ]]; then
    cp "$FX/actual" "$EXPECTED"
elif ! diff -u "$EXPECTED" "$FX/actual"; then
    echo "FAIL: verify.sh changed what it runs. If that is intended, run $0 --update" >&2
    exit 1
fi

# A branch or URL would still reach uvx and look pinned (issue #780).
[[ $(cat layout/macro/klt-version) =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
    { echo "FAIL: layout/macro/klt-version is not a release version" >&2; exit 1; }

# --quick must make the first calls of the full run and no other.
run --quick
quick=$(calls)
run
[[ $(calls) == "$quick"$'\n'* ]] ||
    { echo "FAIL: --quick does not make the first calls of the full run" >&2; exit 1; }

# Whichever other call fails, the run must stop there with a nonzero exit.
mapfile -t all < <(calls)
for FAIL_CALL in "${all[@]}"; do
    [[ $FAIL_CALL != '  git diff --quiet '* ]] || continue
    run
    [[ $RC -ne 0 && $(calls | tail -n 1) == "$FAIL_CALL" ]] ||
        { echo "FAIL: did not stop at a failed call (exit $RC):$FAIL_CALL" >&2; exit 1; }
done
echo "test-verify-dispatch: OK"
