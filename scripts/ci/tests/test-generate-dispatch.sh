#!/usr/bin/env bash
# Checks which stages and tool calls each form of layout/reports/generate.sh
# runs, without running any tool (issue #504). A wrong dispatch would overwrite
# committed signoff reports.
#
#   test-generate-dispatch.sh            compare with generate-dispatch.expected
#   test-generate-dispatch.sh --update   rewrite it, then review the diff
#
# klt, uv, uvx and python3 are exported shell functions that only log their
# arguments, so no report can be written. A call wrapped in another program
# (`timeout 60 klt ...`) would bypass them; generate.sh and lvs.sh have none.
# Needs no PDK, klt or network.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
EXPECTED=$PWD/generate-dispatch.expected
cd ../../..
FX="$(mktemp -d)"
trap 'rm -rf "$FX"' EXIT
export FX FAIL_CALL=

# Log one call, then exit as the real tool does on the committed layout: 4 for
# `klt erc` (antenna half not graded), 3 for the macro's native DRC (density
# violations). The call that equals $FAIL_CALL exits with a code the script must
# refuse: 3 (violations or mismatch), or 4 (inconclusive) where 3 is accepted.
stub() {
    local arg line=" " ok=0 bad=3
    for arg; do
        case $arg in
            _note=*) arg='_note=...' ;;
            *[[:space:]]*) arg="'$arg'" ;;
        esac
        line+=" $arg"
    done
    echo "$line" >> "$FX/log"
    case $line in
        *' klt erc '*) ok=4 ;;
        *' klt drc --engine klayout '*' topcell=sram_256x32 '*) ok=3 bad=4 ;;
    esac
    [[ $line != "$FAIL_CALL" ]] || return "$bad"
    return "$ok"
}
klt() { stub klt "$@"; }
uv() { stub uv "$@"; }
uvx() { stub uvx "$@"; }
python3() { stub python3 "$@"; }
mktemp() { mkdir -p "$FX/work" && echo "$FX/work"; }
export -f stub klt uv uvx python3 mktemp
[[ $(bash -c 'type -t klt uv uvx python3' | xargs) == 'function function function function' ]] ||
    { echo "ABORT: the stubs are not in effect; generate.sh was not run" >&2; exit 1; }

# A PDK install that sim/lib/pdk_env.sh accepts, for the --native forms.
export GF180_PDK_PATH="$FX/pdk"
mkdir -p "$FX/pdk/libs.tech/ngspice" "$FX/pdk/libs.tech/klayout/tech/drc"
touch "$FX"/pdk/libs.tech/ngspice/{sm141064,design}.ngspice \
    "$FX"/pdk/libs.tech/klayout/tech/drc/{gf180mcu.drc,run_drc.py}
echo "open_pdks $(cat sim/lib/pdk_pin.txt)" > "$FX/pdk/SOURCES"

# Run one form. Its stage banners and tool calls land in $FX/log, in order.
run() {
    RC=0
    : > "$FX/log"
    ./layout/reports/generate.sh "$@" >> "$FX/log" 2> "$FX/err" || RC=$?
}
calls() { grep '^  ' "$FX/log" || true; }

{
    echo '# Stages entered by each form. Rejected forms exit 2 and call no tool.'
    for form in '' --row-path --control --column-path '--column-path --native' --erc \
        --macro '--macro --native' --macro-erc --array64 \
        "''" --bogus --native -h "--column-path ''" '--array64 --native' '--macro --foo' \
        '--macro-erc --native' '--column-path --foo' '--row-path --control extra'; do
        eval "run $form"
        # shellcheck disable=SC2046  # split on purpose: one line per form
        echo "[$form] exit $RC, $(calls | wc -l) calls:" \
            $(sed -n 's/^=== \([^ ]*\).*/\1/p' "$FX/log") \
            $(grep -o 'unknown flag\|bad arguments\|^usage' "$FX/err")
    done
    for form in '' '--column-path --native' '--macro --native'; do
        printf '\n# Every call of [%s]\n' "$form"
        run $form
        grep '^===\|^  ' "$FX/log"
    done
} | sed -e "s|$FX/work|\$WORK|g; s|$FX/pdk|\$PDK|g; s|$PWD|\$ROOT|g" \
    -e "s|klayout-tools==$(cat signoff/klt-version) |klayout-tools==\$SIGNOFF_KLT |" \
    -e "s|klayout-tools==$(cat layout/macro/klt-version) |klayout-tools==\$MACRO_KLT |" \
    -e "s|$(cat sim/lib/pdk_pin.txt)|\$PDK_PIN|" \
    -e "s|-categories $(jq .coverage_assertion.expected layout/reports/drc-native-macro.json) |-categories \$COMMITTED |" \
    > "$FX/actual"

if [[ ${1:-} == --update ]]; then
    cp "$FX/actual" "$EXPECTED"
elif ! diff -u "$EXPECTED" "$FX/actual"; then
    echo "FAIL: generate.sh changed what it runs. If that is intended, run $0 --update" >&2
    exit 1
fi

# Whichever call fails, the run must stop there with a nonzero exit.
for form in '' '--column-path --native' '--macro --native'; do
    run $form
    mapfile -t all < <(calls)
    for FAIL_CALL in "${all[@]}"; do
        run $form
        [[ $RC -ne 0 && $(tail -n 1 "$FX/log") == "$FAIL_CALL" ]] ||
            { echo "FAIL: [$form] did not stop at a failed call (exit $RC):$FAIL_CALL" >&2; exit 1; }
    done
    FAIL_CALL=
done
echo "test-generate-dispatch: OK"
