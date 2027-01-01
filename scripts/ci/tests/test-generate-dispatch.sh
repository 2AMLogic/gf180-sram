#!/usr/bin/env bash
# Checks which stages and tool calls each form of layout/reports/generate.sh
# runs, without running any tool (issue #504). A wrong dispatch would overwrite
# committed signoff reports.
#
#   test-generate-dispatch.sh            compare with generate-dispatch.expected
#   test-generate-dispatch.sh --update   rewrite it, then review the diff
#
# Exported shell functions log calls to klt, uv, uvx and python3. A wrapper
# like `timeout 60 klt ...` would bypass them. Both generate.sh and lvs.sh
# call the tools directly.
# Needs no PDK, klt or network.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
EXPECTED=$PWD/generate-dispatch.expected
cd ../../..
FX="$(mktemp -d)"
FX="$(cd "$FX" && pwd)"
trap 'rm -rf "$FX"' EXIT
export FX FAIL_CALL=

# Bash opens redirects before calling a stub. Run in a copy so a misplaced
# redirect can only truncate a scratch report, then check the copy for changes.
REPORTS=$PWD/layout/reports
mkdir "$FX/repo"
cp -RL --parents layout/reports layout/lvs_request.sh layout/macro/{lvs.sh,klt-version} \
    design/netlist/sram_256x32.spice signoff/klt-version sim/lib/{pdk_env.sh,pdk_pin.txt} "$FX/repo"
cd "$FX/repo"

# On the committed layout, `klt erc` exits 4 (antenna half not graded) and
# the macro's native DRC exits 3 (density violations). For $FAIL_CALL, use
# 1 for Python failures, 3 for klt violations or mismatches, and 4
# (inconclusive) where the macro's native DRC accepts 3.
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
        *' python3 '*) bad=1 ;;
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
    bash layout/reports/generate.sh "$@" >> "$FX/log" 2> "$FX/err" || RC=$?
}
calls() { grep '^  ' "$FX/log" || true; }

accepted=('' --row-path --control --column-path '--column-path --native' --erc
    --macro '--macro --native' --macro-erc --array64)
{
    echo '# Stages entered by each form. Rejected forms exit 2 and call no tool.'
    for form in "${accepted[@]}" \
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

if [[ ${1:-} != --update ]] && ! diff -u "$EXPECTED" "$FX/actual"; then
    echo "FAIL: generate.sh changed what it runs. If that is intended, run $0 --update" >&2
    exit 1
fi

# Whichever call fails, the run must stop there with a nonzero exit.
# Test each flag independently. A handler like `run_erc || exit 1` disables
# errexit inside run_erc even though the full run still stops on failure.
for form in "${accepted[@]}"; do
    run $form
    mapfile -t all < <(calls)
    for FAIL_CALL in "${all[@]}"; do
        run $form
        [[ $RC -ne 0 && $(tail -n 1 "$FX/log") == "$FAIL_CALL" ]] ||
            { echo "FAIL: [$form] did not stop at a failed call (exit $RC):$FAIL_CALL" >&2; exit 1; }
    done
    FAIL_CALL=
done
if ! diff -qr "$REPORTS" layout/reports; then
    echo "FAIL: the stubbed generator changed layout/reports" >&2
    exit 1
fi
if [[ ${1:-} == --update ]]; then
    cp "$FX/actual" "$EXPECTED"
fi
echo "test-generate-dispatch: OK"
