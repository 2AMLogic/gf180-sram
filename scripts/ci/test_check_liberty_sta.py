#!/usr/bin/env python3
"""PDK-free tests for views/check_liberty_sta.py's Q load selection (issue #620),
report boundaries (issue #689) and shared setup/hold declaration (issue #712).

OpenROAD is not needed: ``check_corner`` is fed a synthetic OpenSTA transcript
built from the committed coverage report, one block per check, so the tests
pin which of a Q table's values each check is compared with.

* every committed corner's synthetic transcript is accepted;
* renaming the Q diagnostics changes nothing -- the load comes from the
  check's declaration, not its label;
* a 20 fF value in a 100 fF block (and the reverse) is rejected;
* the Tcl keeps one ``set_load`` before each rise/fall pair, rise/max first;
* a report whose END marker is missing is the only one diagnosed, though an
  END marker sharing its prefix is still there and every later report is
  intact;
* re-declaring a write-mode setup check on the other of A and D moves its
  Tcl command and its coverage key together.
"""

from __future__ import annotations

import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from layout.common import load_module  # noqa: E402

sta = load_module("_check_liberty_sta_test", "views/check_liberty_sta.py")

COVERAGE = json.loads((sta.HERE / sta.COVERAGE_REPORT).read_text())
RISE_REPORT = "report_checks -path_delay max -rise_to [get_ports {Q[0]}]"
FALL_REPORT = "report_checks -path_delay min -fall_to [get_ports {Q[0]}]"


def read_q_commands():
    tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"), Path("/l"))
    read_index = None
    for line in tcl.splitlines():
        if line.startswith('puts "LIBSTA: BEGIN '):
            marker = line.removeprefix('puts "LIBSTA: BEGIN ').removesuffix('"')
            scene, index = marker.split("|")
            read_index = int(index) if scene == "read" else None
        elif read_index is not None and (
            (line.startswith("set_load ") and line.endswith("[get_ports Q]"))
            or "[get_ports {Q[0]}]" in line
        ):
            yield read_index, line.partition(" -digits ")[0]


def read_q_reports():
    """Map each read report's marker to its coverage table and active load (pF)."""
    tables = {RISE_REPORT: "cell_rise", FALL_REPORT: "cell_fall"}
    load = None
    for index, command in read_q_commands():
        if command.startswith("set_load "):
            load = command.split()[1]
        else:
            yield index, (tables[command], load)


def q_delays(entry):
    return {
        (table["table"], load): Decimal(value)
        for table in entry["tables"]
        if table["pin"] == "Q"
        for load, value in zip(table["index_2"], table["values"], strict=True)
    }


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


def first_values(entry: dict) -> dict:
    """Each coverage table's first value, keyed the way ``check_corner`` keys
    its lookups."""
    return {
        (t["pin"], t["timing_type"], t["when"], t["table"]): Decimal(t["values"][0])
        for t in entry["tables"]
    }


def transcript(entry: dict, override: dict | None = None) -> str:
    """Use the applied Q load and edge in the Tcl to synthesize arrival times."""
    delays = q_delays(entry)
    delays.update(override or {})
    arrivals = {i: delays[key] for i, key in read_q_reports()}
    first_value = first_values(entry)
    out = ["LIBSTA: LINK-OK"]
    for scene, _analysis, checks in sta.SCENES:
        for i, check in enumerate(checks):
            value = (
                arrivals[i]
                if scene == "read" and i in arrivals
                else first_value.get(check.key)
            )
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
        output = transcript(entry)
        saved = sta.SCENES
        try:
            sta.SCENES = [
                (s, a, [c._replace(label=f"renamed {n}") for n, c in enumerate(cs)])
                for s, a, cs in saved
            ]
            self.assertEqual(sta.check_corner("c", output, entry), [])
        finally:
            sta.SCENES = saved

    def test_wrong_load_value_is_rejected(self):
        entry = COVERAGE["shipped"][0]
        checks = next(checks for scene, _, checks in sta.SCENES if scene == "read")
        delays = q_delays(entry)
        for index, (table, load) in read_q_reports():
            with self.subTest(table=table, load=load):
                other_load = "0.100" if load == "0.020" else "0.020"
                wrong = delays[table, other_load]
                self.assertNotEqual(wrong, delays[table, load])
                output = transcript(entry, {(table, load): wrong})
                errors = sta.check_corner("c", output, entry)
                self.assertEqual(len(errors), 1)
                self.assertIn(checks[index].label, errors[0])

    def test_tcl_order_one_set_load_per_pair(self):
        self.assertEqual(
            [command for _, command in read_q_commands()],
            [
                "set_load 0.020 [get_ports Q]",
                RISE_REPORT,
                FALL_REPORT,
                "set_load 0.100 [get_ports Q]",
                RISE_REPORT,
                FALL_REPORT,
            ],
        )


class ReportBoundaries(unittest.TestCase):
    def test_a_missing_end_diagnoses_only_its_own_report(self):
        entry = COVERAGE["shipped"][0]
        output = transcript(entry).replace("LIBSTA: END read|1\n", "")
        self.assertNotIn("LIBSTA: END read|1\n", output)
        self.assertIn("LIBSTA: END read|10\n", output)
        self.assertEqual(
            sta.check_corner("c", output, entry),
            ["c: read: A setup fall: no report"],
        )


class SharedDeclaration(unittest.TestCase):
    def test_a_setup_pin_edit_moves_the_command_and_key_together(self):
        entry = COVERAGE["shipped"][0]
        output, values = transcript(entry), first_values(entry)
        saved = sta.SCENES
        position = next(n for n, (scene, _, _) in enumerate(saved) if scene == "write")
        checks = saved[position][2]

        def setup_rise(pin: str) -> Decimal:
            return values[pin, "setup_rising", sta.WRITE, "rise_constraint"]

        try:
            for label, before, after in (
                ("A setup rise", "A", "D"),
                ("D setup rise", "D", "A"),
            ):
                with self.subTest(label=label):
                    index = next(i for i, c in enumerate(checks) if c.label == label)
                    sta.SCENES = [
                        (
                            s,
                            a,
                            [
                                (
                                    sta.timing_check(
                                        label, f"{after}[0]", "rise", "setup", sta.WRITE
                                    )
                                    if (s, c.label) == ("write", label)
                                    else c
                                )
                                for c in cs
                            ],
                        )
                        for s, a, cs in saved
                    ]
                    tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"), Path("/l"))
                    self.assertIn(
                        f'puts "LIBSTA: BEGIN write|{index}"\n'
                        f"report_checks -path_delay max -rise_to "
                        f"[get_pins {{u0/{after}[0]}}] -digits 4 "
                        f"-format full_clock_expanded\n"
                        f'puts "LIBSTA: END write|{index}"\n',
                        tcl,
                    )
                    used = setup_rise(before).quantize(Decimal("0.0001"))
                    self.assertEqual(
                        sta.check_corner("c", output, entry),
                        [
                            f"c: write: {label}: OpenSTA used {used}, "
                            f"the view states {setup_rise(after)}"
                        ],
                    )
        finally:
            sta.SCENES = saved


if __name__ == "__main__":
    unittest.main()
