#!/usr/bin/env python3
"""Checks what the two PEX evidence generators run and what they leave behind,
without running any tool (issues #262, #645).

    test_pex_generate.py            compare with pex_generate.expected
    test_pex_generate.py --update   rewrite it, then review the diff

Each generator runs from a scratch copy. Its tools are bash functions, loaded
through BASH_ENV, that log their arguments and write stand-in files, so the real
tools are never reached. The expected file holds every call of a good run, then
the result of failing each call in turn. Nothing in it is a measurement.
"""
import difflib
import os
import shutil
import subprocess
import sys
from functools import reduce
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture_dir import REPO, exec_capable_dir  # noqa: E402

EXPECTED = Path(__file__).with_name("pex_generate.expected")
WRITE_MARGIN, ACCESS_TIME = "sim/pex/write-margin", "sim/pex/access-time"
RUN_DIR = ".artifact-scratch/pex-access-time-20261224-120000-abc1234"

STUBS = r"""
# Log one call with its directory. Call number $FAIL_CALL exits $FAIL_EXIT.
stub() {
    local line="  $PWD>" arg
    for arg; do
        [[ -n $arg && $arg != *[[:space:]]* ]] || arg="'$arg'"
        line+=" $arg"
    done
    echo "$line" >> "$FX/log"
    [[ $(grep -c '^  [^ ]' "$FX/log") != "${FAIL_CALL-}" ]] || return "$FAIL_EXIT"
}
put() { mkdir -p "$(dirname "$1")" && echo stub > "$1"; }
# The argument after option $1.
opt() { local name=$1; while [[ $2 != "$name" ]]; do shift; done; echo "$3"; }
git() { echo abc1234; }
date() { echo 20261224-120000; }
cp() { [[ -z ${CP_EXIT-} ]] || return "$CP_EXIT"; command cp "$@"; }
mktemp() { mkdir "$FX/scratch" && echo "$FX/scratch"; }
klt() {
    stub klt "$@" || { set -- $?; echo '{"status": "error"}'; return "$1"; }
    case $1 in
        sim) put "$(opt --report-out "$@")"
            [[ -n ${NO_OUTDIR-} ]] || put "$(opt -o "$@")/tt/stdout.bin" ;;
        pex) put "$(opt -o "$@")"; put "$(opt --outdir "$@")/leg/batch-receipt.json"
            echo "{\"status\": \"pass\", \"request\": \"$3\"}" ;;
    esac
}
python3() {
    [[ $1 != -c ]] || { "$PYTHON" "$@"; return; }
    stub python3 "$@" || return
    case "${1##*/} $2" in
        'deck_adapter.py build') put "$(opt --request-out "$@")" ;;
        'deck_adapter.py reduce') put "$(opt --json-out "$@")" ;;
        mint_corner_records.py*) put "$(opt --corner-logs-to "$@")/corners/tt.log"; echo "${MINTED-record-id: id-$2}" ;;
        'store_artifacts.py --preflight') ;;
        store_artifacts.py*) (cd "$4" && find -- * -type f | sort | sed 's/^/    stores /') >> "$FX/log"
            put "$FX/tree/manifests/artifacts/$2-$3.manifest.json" ;;
        compare_corner_records.py*) echo 'stub delta table' ;;
    esac
}
"""


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def run(bench: str, **scenario: str) -> tuple[str, str]:
    """One run in a new tree: first its calls and banners, then its exit
    status, stderr and every file it added, changed or removed."""
    fx = exec_capable_dir("test_pex_generate", "pex-generate.", f"{bench}/generate.sh").resolve()
    try:
        tree = fx / "tree"
        for rel, text in {
            f"{bench}/generate.sh": (REPO / bench / "generate.sh").read_text(),
            f"{WRITE_MARGIN}/dut/generate.sh": "#!/usr/bin/env bash\nstub dut/generate.sh\n",
            "sim/lib/pdk_env.sh": 'GF180_VARIANT_DIR=/pdk/gf180mcuD; [[ -z ${NO_PDK-} ]] || return 1\n',
            **{f"{ACCESS_TIME}/{rel}": "committed\n" for name in ("write", "read") for rel in (
                f"requests/{name}-access-time.request.json", f"reports/{name}-access-time.pex.json",
                f"reports/klt-pex-artifacts/{name}-access-time/extracted-netlist.spice")},
            f"{ACCESS_TIME}/testbench/tb.spice": "",
        }.items():
            path = tree / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        if "OLD_RUN" in scenario:
            (tree / RUN_DIR).mkdir(parents=True)
        (fx / "stubs").write_text(STUBS)
        before = files(fx)
        # No klt on this PATH: if the functions failed to load, nothing real would run.
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "PYTHON": sys.executable,
               "BASH_ENV": str(fx / "stubs"), "FX": str(fx), **scenario}
        with open(fx / "log", "a") as log:
            proc = subprocess.run(["bash", str(tree / bench / "generate.sh")], cwd=fx, env=env,
                                  stdout=log, stderr=subprocess.PIPE, text=True, timeout=60)
        calls, after = (fx / "log").read_text(), files(fx)
        left = [f"  left {rel}: {data.decode().strip()}" for rel, data in sorted(after.items())
                if rel != "log" and before.get(rel) != data]
        left += [f"  gone {rel}" for rel in sorted(before.keys() - after.keys())]
        end = "\n".join([f"  exit {proc.returncode}", *("  ! " + x for x in proc.stderr.splitlines()), *left])
        names = ((f"{tree}", "$ROOT"), (f"{fx}/scratch", "$SCRATCH"), (f"{fx}", "$TMP"), (RUN_DIR, "$RUN"))
        return tuple(reduce(lambda text, name: text.replace(*name), names, text) for text in (calls, end))
    finally:
        shutil.rmtree(fx, ignore_errors=True)


def actual() -> str:
    out = []
    for bench, extra in (
        (WRITE_MARGIN, ({"CP_EXIT": "17"}, {"NO_OUTDIR": "1"}, {"MINTED": "no id"}, {"MINTED": "record-id:"})),
        (ACCESS_TIME, ({"FAIL_CALL": "2", "FAIL_EXIT": "1"}, {"FAIL_CALL": "2", "FAIL_EXIT": "3"},
                       {"NO_PDK": "1"}, {"OLD_RUN": "1"})),
    ):
        good, end = run(bench)
        out += [f"##### {bench}/generate.sh", good, end]
        n_calls = sum(line.startswith("  $") for line in good.splitlines())
        for scenario in [{"FAIL_CALL": str(n + 1), "FAIL_EXIT": "4"} for n in range(n_calls)] + list(extra):
            calls, end = run(bench, **scenario)
            last = [line for line in calls.splitlines() if line.startswith("  $")][-1]
            out += ["", " ".join(f"{k}={v}" for k, v in scenario.items()) + f", last call{last[:90]}", end]
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    text = actual()
    if sys.argv[1:] == ["--update"]:
        EXPECTED.write_text(text)
    elif text != EXPECTED.read_text():
        sys.stdout.writelines(difflib.unified_diff(
            EXPECTED.read_text().splitlines(True), text.splitlines(True), "expected", "actual"))
        sys.exit("FAIL: a PEX generator changed what it does. If that is intended, run this with --update")
    print("test_pex_generate: OK")
