#!/usr/bin/env python3
"""Checks which tools views/verify.sh runs, in order, and that it stops at the
first problem (issues #701, #725). Needs no PDK, klt, uv or OpenROAD.

Bash reads STUBS before the script's first line, so its functions replace every
tool. Each logs its call, and the klt and uv ones hand back the committed files,
writing only inside the test's own directory. Only views/compare_reports.py and
the script's inline Python really run. PATH holds only TOOLS, so a tool that
STUBS misses is not found.

Run it by path, or through `npm run test`.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "views" / "reports"
ARRAY, MACRO = "sram_256x32_array", "sram_256x32"
TOOLS = "bash cat cmp cp diff dirname head mkdir python3 rm seq".split()

STUBS = r"""
# The apostrophe breaks any code the script builds by pasting in a path (#725).
mktemp() { mkdir "$FX/it's work" && echo "$FX/it's work"; }
call() { echo "$*" >> "$FX/calls"; [[ "$*" != "$FAIL_CALL" ]]; }
put() { # file to hand back, output file
  [[ $2 == "$FX"/* ]] || { echo "asked to write $2, which is outside the scratch directory"; return 1; }
  if [[ ${2##*/} == "$DRIFT" ]]; then seq 20000 > "$2"; else cp "$1" "$2"; fi
}
uv() {
  call uv "$@" || return
  if [[ $5 == views/gen_socket.py ]]; then
    put "views/${7##*/}" "$7"
    put "views/${9##*/}" "$9"
  elif [[ $5 == views/check_lef.py ]] && ! cmp -s "$9" "$FX/bare.lef"; then
    echo "check_lef.py was not handed the macro LEF as klt wrote it"
    return 1
  fi
}
uvx() {
  call uvx "$@" || return
  local name=${5##*/}
  name=${name%.gds}
  if [[ $4 == lef-abstract && $name == *_array ]]; then
    put "views/$name.lef" "${!#}"
  elif [[ $4 == lef-abstract ]]; then # not the committed LEF, which also has the antenna areas
    put "$FX/bare.lef" "${!#}"
  fi
  cat "$FX/$name.$4.json"
}
python3() {
  if [[ $1 == views/* ]]; then call python3 "$@" || return; fi
  if [[ $1 != views/* || $1 == views/compare_reports.py ]]; then command python3 "$@"; fi
}
./views/check_model.sh() { call ./views/check_model.sh "$@"; }
"""


def view_calls(name: str, gds: str) -> list[str]:
    klt, lef_klt = ((ROOT / pin).read_text().strip() for pin in ("signoff/klt-version", "views/klt-lef-version"))
    socket = f"views/{name}.socket.json"
    return [
        f"uvx --from klayout-tools=={klt} klt socket-check {gds} --socket {socket} --format json",
        f"uvx --from klayout-tools=={lef_klt} klt lef-abstract {gds} --socket {socket} --macro-name {name}"
        " --cell-library gf180mcu_fd_sc_mcu9t5v0 --class BLOCK --pdk gf180mcuD --format json"
        f" -o $WORK/{name}.regen.lef",
    ]


CALLS = [
    "uv run --with klayout python3 views/gen_socket.py"
    f" --out $WORK/{ARRAY}.socket.json --macro-out $WORK/{MACRO}.socket.json",
    *view_calls(ARRAY, f"layout/sram_256x32/{ARRAY}.gds"),
    *view_calls(MACRO, f"layout/macro/{MACRO}.gds"),
    "uv run --with klayout python3 views/check_lef.py"
    f" --gds layout/macro/{MACRO}.gds --abstract $WORK/{MACRO}.regen.lef --controls",
    "python3 views/compare_reports.py"
    f" $WORK/{MACRO}.socket-check.json views/reports/{MACRO}.socket-check.json"
    f" $WORK/{MACRO}.lef-abstract.json views/reports/{MACRO}.lef-abstract.json",
    "./views/check_model.sh",
    "python3 views/check_liberty.py --fresh",
    "python3 views/check_liberty_klt.py",
    "python3 views/check_liberty_sta.py",
    "python3 views/route/gen_wrapper.py --check",
    "python3 views/route/check_route.py",
]
COMPARE = 7  # how many calls a run makes when the report comparison stops it
SOCKET_OK = "PASS: committed socket-check report equals this run's"
LEF_OK = "PASS: committed lef-abstract report equals this run's, apart from provenance, tech_lef, output"
STALE = ("FAIL: committed {} report is stale -- field(s) {} differ from this run's;"
         " re-mint it with the commands in views/README.md")


class ViewsVerify(unittest.TestCase):
    def verify(self, edits=(), fail_call="", drift="", **env):
        """Run the script. ``edits`` are (report, change) pairs: ``change`` edits
        the report klt hands back, or replaces its text. Returns the exit status,
        the calls made, stdout and stderr."""
        with tempfile.TemporaryDirectory() as tmp:
            fx = Path(tmp)
            (fx / "stubs").write_text(STUBS)
            (fx / "bare.lef").write_text("klt's macro LEF\n")
            for name in (ARRAY, MACRO):
                for kind in ("socket-check", "lef-abstract"):
                    shutil.copy(REPORTS / f"{name}.{kind}.json", fx)
            for report, change in edits:
                path = fx / f"{report}.json"
                if callable(change):
                    data = json.loads(path.read_text())
                    change(data)
                    change = json.dumps(data)
                path.write_text(change)
            (fx / "bin").mkdir()
            for tool in TOOLS:
                (fx / "bin" / tool).symlink_to(os.path.abspath(shutil.which(tool)))
            work = f"{fx}/it's work"
            inherited = {k: v for k, v in os.environ.items() if k != "SKIP_LIBERTY_STA"}
            env = {**inherited, "PATH": str(fx / "bin"), "BASH_ENV": str(fx / "stubs"), "FX": tmp, "DRIFT": drift,
                   "FAIL_CALL": fail_call.replace("$WORK", work), **env}
            run = subprocess.run(["bash", "views/verify.sh"], cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertFalse(Path(work).exists(), "the script left its scratch directory behind")
            return run.returncode, (fx / "calls").read_text().replace(work, "$WORK").splitlines(), run.stdout, run.stderr

    def assert_stops(self, calls: int, *lines: str, **scenario) -> str:
        code, made, out, err = self.verify(**scenario)
        self.assertEqual((code, made, err), (1, CALLS[:calls], ""), out)
        for line in lines:
            self.assertIn("\n" + line, out)
        return out

    def test_full_run_makes_every_call_in_order(self):
        code, made, out, err = self.verify()
        self.assertEqual((code, made, err), (0, CALLS, ""), out)
        self.assertEqual([line for line in out.splitlines() if line.startswith("PASS")], [
            *(f"PASS: regenerated views/{name}.socket.json is byte-identical to the committed descriptor"
              for name in (ARRAY, MACRO)),
            "PASS: klt socket-check status=pass (outline + all 322 pins)",
            f"PASS: regenerated LEF is byte-identical to the committed views/{ARRAY}.lef",
            "PASS: klt socket-check status=pass (outline + all 109 pins)",
            SOCKET_OK, LEF_OK,
        ])

    def test_only_the_opensta_read_can_be_skipped(self):
        code, made, out, _ = self.verify(SKIP_LIBERTY_STA="1")
        self.assertEqual((code, made), (0, [c for c in CALLS if "check_liberty_sta" not in c]), out)
        self.assertIn("\nSKIP: SKIP_LIBERTY_STA=1", out)

    def test_any_failed_call_stops_the_run(self):
        for count, call in enumerate(CALLS, 1):
            with self.subTest(call=call):
                self.assert_stops(count, fail_call=call)

    def test_regenerated_file_that_differs_stops_the_run_with_60_lines_of_diff(self):
        for drift, calls, fail in (
            (f"{ARRAY}.socket.json", 1, f"views/{ARRAY}.socket.json differs from the committed descriptor"),
            (f"{MACRO}.socket.json", 1, f"views/{MACRO}.socket.json differs from the committed descriptor"),
            (f"{ARRAY}.regen.lef", 3, f"LEF differs from the committed views/{ARRAY}.lef"),
        ):
            with self.subTest(file=drift):
                out = self.assert_stops(calls, f"FAIL: regenerated {fail}\n", drift=drift)
                self.assertEqual(len(out.split("\nFAIL: ")[1].splitlines()), 61)

    def test_bad_klt_report_stops_the_run(self):
        for field, value in {
            "unroutable_pins": ["CLK"],
            "warnings": ["a warning"],
            "self_check": {"status": "fail"},
            "power_pins": {"status": "fail"},
        }.items():
            with self.subTest(field=field):
                self.assert_stops(3, f"FAIL: {field}", edits=[(f"{ARRAY}.lef-abstract", lambda r: r.update({field: value}))])
        self.assert_stops(5, "FAIL: 1 pin(s) not drawn", edits=[
            (f"{MACRO}.lef-abstract", lambda r: r["pins"][0].update(geometry_source="synthesized"))])
        self.assert_stops(2, "FAIL: klt socket-check status=fail (expected pass)", edits=[
            (f"{ARRAY}.socket-check", lambda r: r.update(status="fail"))])
        code, made, out, err = self.verify(edits=[(f"{ARRAY}.socket-check", '{"status": "pass"')])
        self.assertEqual((code, made), (1, CALLS[:2]), out)
        self.assertIn("JSONDecodeError", err)

    def test_stale_committed_report_stops_the_run(self):
        socket, lef = f"{MACRO}.socket-check", f"{MACRO}.lef-abstract"
        two_fields = (socket, lambda r: r.update(check_count=-1, added=None))
        fewer_pins = (lef, lambda r: r["pins"].pop())
        for edits, lines in (
            ([two_fields], (STALE.format("socket-check", "['added', 'check_count']"), LEF_OK)),
            ([fewer_pins], (SOCKET_OK, STALE.format("lef-abstract", "['pins']"))),
            # The committed value is null, which is not the same as absent.
            ([(lef, lambda r: r.pop("site"))], (SOCKET_OK, STALE.format("lef-abstract", "['site']"))),
            ([two_fields, fewer_pins], (STALE.format("socket-check", "['added', 'check_count']"),
                                        STALE.format("lef-abstract", "['pins']"))),
        ):
            with self.subTest(lines=lines):
                out = self.assert_stops(COMPARE, edits=edits)
                self.assertEqual(out.split("===\n")[-1].splitlines(), list(lines))  # all that step 5 prints

    def test_host_specific_report_fields_are_not_compared(self):
        code, _, out, _ = self.verify(edits=[
            (f"{MACRO}.lef-abstract", lambda r: r.update(provenance={}, tech_lef="elsewhere", output="elsewhere"))])
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
