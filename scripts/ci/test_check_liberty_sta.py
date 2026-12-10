#!/usr/bin/env python3
"""PDK-free tests for views/check_liberty_sta.py's Q load selection (issue #620).

OpenROAD is not needed: ``check_corner`` is fed a synthetic OpenSTA transcript
built from the committed coverage report, one block per check, so the tests
pin which of a Q table's values each check is compared with.

* every committed corner's synthetic transcript is accepted;
* renaming the Q diagnostics changes nothing -- the load comes from the
  check's declaration, not its label;
* a 20 fF value in a 100 fF block (and the reverse) is rejected;
* the Tcl keeps one ``set_load`` before each rise/fall pair, rise/max first.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "sta", ROOT / "views" / "check_liberty_sta.py"
)
sta = importlib.util.module_from_spec(spec)
sys.modules["sta"] = sta
spec.loader.exec_module(sta)

COVERAGE = json.loads((sta.HERE / sta.COVERAGE_REPORT).read_text())


def block(check, value: Decimal) -> str:
    kind = check.kind[0]
    if kind == "absent":
        return "No paths found"
    if kind == "arrival":
        return f"Startpoint\n   {value}   data arrival time"
    if kind == "pulse":
        return f"Pin\n   {value}   required pulse width ({check.kind[1]})"
    clk = Decimal("20.0000")
    required = clk - value if check.kind[1] == "setup" else clk + value
    return (
        f"Point  Time\n   0.00  {clk}  ^ u0/CLK (x)\n"
        f"   {required}  {required}   library {check.kind[1]} time"
    )


def transcript(entry: dict, override: dict | None = None) -> str:
    """override maps (scene, index) to the value to print for that check."""
    want = {
        (t["pin"], t["timing_type"], t["when"], t["table"]): [
            Decimal(v) for v in t["values"]
        ]
        for t in entry["tables"]
    }
    out = ["LIBSTA: LINK-OK"]
    for scene, _analysis, checks in sta.SCENES:
        for i, check in enumerate(checks):
            value = (override or {}).get((scene, i))
            if value is None and check.key is not None:
                value = want[check.key][check.value_index]
            out += [
                f"LIBSTA: BEGIN {scene}|{i}",
                block(check, value),
                f"LIBSTA: END {scene}|{i}",
            ]
    return "\n".join(out + ["LIBSTA: DONE"]) + "\n"


class QLoadSelection(unittest.TestCase):
    def test_every_corner_passes(self):
        self.assertEqual(len(COVERAGE["shipped"]), 27)
        for entry in COVERAGE["shipped"]:
            self.assertEqual(
                sta.check_corner(entry["liberty_corner"], transcript(entry), entry), []
            )

    def test_35_checks_per_corner(self):
        self.assertEqual(sum(len(c[2]) for c in sta.SCENES), 35)

    def test_label_rename_does_not_change_the_load(self):
        entry = COVERAGE["shipped"][0]
        saved = sta.SCENES
        try:
            sta.SCENES = [
                (s, a, [c._replace(label=f"renamed {n}") for n, c in enumerate(cs)])
                for s, a, cs in saved
            ]
            self.assertEqual(sta.check_corner("c", transcript(entry), entry), [])
        finally:
            sta.SCENES = saved

    def test_wrong_load_value_is_rejected(self):
        entry = COVERAGE["shipped"][0]
        checks = dict(enumerate(sta.SCENES[0][2]))
        q100 = [i for i, c in checks.items() if c.label == "Q rise at 100 fF"][0]
        q20 = [i for i, c in checks.items() if c.label == "Q rise at 20 fF"][0]
        v20 = Decimal(entry["tables"][0]["values"][0])
        v100 = Decimal(entry["tables"][0]["values"][1])
        self.assertNotEqual(v20, v100)
        errors = sta.check_corner("c", transcript(entry, {("read", q100): v20}), entry)
        self.assertEqual(len(errors), 1)
        self.assertIn("Q rise at 100 fF", errors[0])
        errors = sta.check_corner("c", transcript(entry, {("read", q20): v100}), entry)
        self.assertEqual(len(errors), 1)
        self.assertIn("Q rise at 20 fF", errors[0])

    def test_tcl_order_one_set_load_per_pair(self):
        tcl = sta.tcl_script(
            Path("/w"), Path("/t"), Path("/m"), Path("/l")
        ).splitlines()
        i = tcl.index(
            'puts "LIBSTA: BEGIN read|%d"'
            % next(
                n
                for n, c in enumerate(sta.SCENES[0][2])
                if c.label == "Q rise at 20 fF"
            )
        )
        body = [l.split(" -digits")[0] for l in tcl[i + 1 : i + 14]]
        loads = [l for l in body if l.startswith("set_load")]
        self.assertEqual(
            loads[:2], ["set_load 0.020 [get_ports Q]", "set_load 0.100 [get_ports Q]"]
        )
        self.assertLess(
            body.index("report_checks -path_delay max -rise_to [get_ports {Q[0]}]"),
            body.index("report_checks -path_delay min -fall_to [get_ports {Q[0]}]"),
        )


if __name__ == "__main__":
    unittest.main()
