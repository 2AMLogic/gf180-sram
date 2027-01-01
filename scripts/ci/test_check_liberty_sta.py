#!/usr/bin/env python3
"""PDK-free tests for views/check_liberty_sta.py's Q load selection (issue #620),
report boundaries (issue #689), one pulse-width report (issue #1229), shared setup/hold declaration (issue #712), one
Tcl script for every corner (issue #726), the propagated Q slew (issue #838),
the session exit status (issue #836) and the two write-data checks a corner
carries only where they were measured (issue #840).

OpenROAD is not needed: ``check_corner`` is fed a synthetic OpenSTA transcript
built from the committed coverage report, one block per report, so the tests
pin which of a Q table's values each check is compared with. For the script
and ``main`` a Python stand-in plays OpenROAD: it records what each
session was handed and prints the transcript of the corner it was pointed at.

* every committed corner's synthetic transcript is accepted;
* renaming the Q diagnostics changes nothing -- the load comes from the
  check's declaration, not its label;
* a 20 fF value in a 100 fF block (and the reverse) is rejected;
* the Tcl keeps one ``set_load`` before each rise/fall pair, rise/max first,
  and each report supplies the arrival and slew for its edge (#1267);
* the slew a check reads is the one OpenSTA propagated to the output port,
  per polarity and per load: a 20 fF slew in a 100 fF block (and the reverse)
  or a fall slew read where a rise was due is rejected, and the
  ``STA-1210`` warning a view without transitions raised is an error;
* a missing Q value line fails its own check, and an unclosed Q report fails
  both checks for its edge and load;
* a report whose END marker is missing is the only one diagnosed, though an
  END marker sharing its prefix is still there and every later report is
  intact;
* the Tcl runs the pulse-width report once and both ``CLK`` width checks read
  its block: a missing or wrong row fails only its own polarity, and a missing
  END marker fails both;
* re-declaring a write-mode setup check on the other of A and D moves its
  Tcl command and its coverage key together;
* each CEN scene sets GWEN in Tcl to match both its setup and hold coverage
  keys (#2404);
* the Tcl names no Liberty file: it reads ``$env(OPENROAD_LIBSTA_LIBERTY)``,
  the script is written once for all 27 corners, and scratch contains only
  the bench and script. Each session is handed its view's absolute path.
  A relative ``--lib-dir`` with spaces, brackets and an unmatched brace stays
  relative to the caller and the view arrives byte for byte;
* a missing Liberty view fails its corner, and with it the verification;
* a session that prints its whole passing transcript and then exits 7 fails
  its corner on that status alone, the other 26 corners are still collected,
  and the verification fails;
* the falling-``D`` setup and rising-``D`` hold checks are value checks where
  the corner's coverage carries the table and must-be-absent checks where it
  lists the table as unmeasured; a table in neither place or in both fails,
  and neither check may be reported in read mode.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from layout.common import load_module  # noqa: E402

sta = load_module("_check_liberty_sta_test", "views/check_liberty_sta.py")

COVERAGE = json.loads((sta.HERE / sta.COVERAGE_REPORT).read_text())
RISE_REPORT = "report_checks -path_delay max -rise_to [get_ports {Q[0]}] -fields {slew}"
FALL_REPORT = "report_checks -path_delay min -fall_to [get_ports {Q[0]}] -fields {slew}"
LOAD_LABELS = {"0.020": "20 fF", "0.100": "100 fF"}
LIBERTY_VAR = "OPENROAD_LIBSTA_LIBERTY"


def read_q_commands():
    tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"))
    marker = None
    for line in tcl.splitlines():
        if line.startswith('puts "LIBSTA: BEGIN read|'):
            marker = line.removeprefix('puts "LIBSTA: BEGIN ').removesuffix('"')
        elif line.startswith('puts "LIBSTA: END '):
            marker = None
        elif marker and (
            (line.startswith("set_load ") and line.endswith("[get_ports Q]"))
            or "[get_ports {Q[0]}]" in line
        ):
            yield marker, line.partition(" -digits ")[0]


def read_q_reports():
    """Read each Q report's edge and active load (pF) from the emitted Tcl."""
    edges = {RISE_REPORT: "rise", FALL_REPORT: "fall"}
    load = None
    for marker, command in read_q_commands():
        if command.startswith("set_load "):
            load = command.split()[1]
        else:
            yield marker, (edges[command], load)


def q_values(entry):
    return {
        (table["table"], load): Decimal(value)
        for table in entry["tables"]
        if table["pin"] == "Q"
        for load, value in zip(table["index_2"], table["values"], strict=True)
    }


def block(check, value: Decimal | None) -> str:
    """One report of the synthetic transcript; a check with no value in the
    coverage entry (an absent one, or an optional one the corner does not
    carry) is OpenSTA finding no path."""
    kind = check.kind[0]
    if kind == "absent" or value is None:
        return "No paths found"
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
    """Synthesize each Q path from its Tcl selector and the load in force."""
    first_value = first_values(entry)
    reports: dict[str, list[str]] = {}
    for scene, _analysis, checks in sta.SCENES:
        for i, check in enumerate(checks):
            rows = reports.setdefault(sta.report_id(scene, i, check), [])
            if check.kind[0] not in ("arrival", "slew"):
                rows.append(block(check, first_value.get(check.key)))

    values = q_values(entry)
    values.update(override or {})
    for marker, (edge, load) in read_q_reports():
        arrival = values[f"cell_{edge}", load]
        slew = values[f"{edge}_transition", load]
        arrow = "^" if edge == "rise" else "v"
        reports[marker] = [
            "Point",
            f"   {slew}   0.0000   {arrival}   {arrow} Q[0] (out)",
            f"   {arrival}   data arrival time",
        ]
    out = ["LIBSTA: LINK-OK"]
    for report_id, rows in reports.items():
        out += [f"LIBSTA: BEGIN {report_id}", *rows, f"LIBSTA: END {report_id}"]
    return "\n".join(out + ["LIBSTA: DONE"]) + "\n"


class QLoadSelection(unittest.TestCase):
    def test_every_corner_passes(self):
        self.assertEqual(len(COVERAGE["shipped"]), 27)
        for entry in COVERAGE["shipped"]:
            self.assertEqual(
                sta.check_corner(entry["liberty_corner"], transcript(entry), entry), []
            )

    def test_41_checks_per_corner(self):
        self.assertEqual(sum(len(c[2]) for c in sta.SCENES), 41)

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
        values = q_values(entry)
        for _, (edge, load) in read_q_reports():
            other_load = "0.100" if load == "0.020" else "0.020"
            for table, label in (
                (f"cell_{edge}", f"Q {edge}"),
                (f"{edge}_transition", f"Q {edge} slew"),
            ):
                with self.subTest(table=table, load=load):
                    wrong = values[table, other_load]
                    self.assertNotEqual(wrong, values[table, load])
                    output = transcript(entry, {(table, load): wrong})
                    expected = (
                        f"c: read: {label} at {LOAD_LABELS[load]}: OpenSTA used {wrong}, "
                        f"the view states {values[table, load]}"
                    )
                    self.assertEqual(sta.check_corner("c", output, entry), [expected])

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

    def test_a_slew_from_the_other_edge_is_rejected(self):
        entry = COVERAGE["shipped"][0]
        values = q_values(entry)
        self.assertEqual(len([k for k in values if k[0].endswith("_transition")]), 4)
        read = next(checks for scene, _, checks in sta.SCENES if scene == "read")
        self.assertEqual(
            [c.kind for c in read if c.key and c.key[0] == "Q"],
            [sta.ARRIVAL, sta.ARRIVAL, sta.SLEW_RISE, sta.SLEW_FALL] * 2,
        )
        for _, (edge, load) in read_q_reports():
            with self.subTest(edge=edge, load=load):
                table = f"{edge}_transition"
                other = "fall_transition" if edge == "rise" else "rise_transition"
                wrong = values[other, load]
                self.assertNotEqual(wrong, values[table, load])
                output = transcript(entry, {(table, load): wrong})
                expected = (
                    f"c: read: Q {edge} slew at {LOAD_LABELS[load]}: OpenSTA used {wrong}, "
                    f"the view states {values[table, load]}"
                )
                self.assertEqual(sta.check_corner("c", output, entry), [expected])

    def test_a_missing_transition_warning_is_an_error(self):
        entry = COVERAGE["shipped"][0]
        warned = transcript(entry) + (
            "[WARNING STA-1210] x.lib line 260, missing rise_transition.\n"
        )
        errors = sta.check_corner("c", warned, entry)
        self.assertEqual(len(errors), 1)
        self.assertIn("STA-1210", errors[0])

    def test_a_missing_q_line_fails_only_its_own_check(self):
        entry = COVERAGE["shipped"][0]
        output = transcript(entry)
        for marker, (edge, load) in read_q_reports():
            start = output.index(f"LIBSTA: BEGIN {marker}\n")
            end = output.index(f"LIBSTA: END {marker}\n")
            for line, replacement, label, kind in (
                ("data arrival time", "data required time", f"Q {edge}", "arrival"),
                ("Q[0] (out)", "Q[1] (out)", f"Q {edge} slew", f"slew {edge}"),
            ):
                with self.subTest(marker=marker, missing=line):
                    changed = output[start:end].replace(line, replacement)
                    errors = sta.check_corner("c", output[:start] + changed + output[end:], entry)
                    self.assertEqual(len(errors), 1, errors)
                    self.assertIn(f"{label} at {LOAD_LABELS[load]}: no {kind} line", errors[0])

    def test_a_missing_q_end_fails_both_checks(self):
        entry = COVERAGE["shipped"][0]
        output = transcript(entry)
        for marker, (edge, load) in read_q_reports():
            with self.subTest(marker=marker):
                unclosed = output.replace(f"LIBSTA: END {marker}\n", "")
                self.assertEqual(
                    sta.check_corner("c", unclosed, entry),
                    [
                        f"c: read: Q {edge} at {LOAD_LABELS[load]}: no report",
                        f"c: read: Q {edge} slew at {LOAD_LABELS[load]}: no report",
                    ],
                )


class ReportBoundaries(unittest.TestCase):
    def test_a_missing_end_diagnoses_only_its_own_report(self):
        entry = COVERAGE["shipped"][0]
        output = transcript(entry).replace("LIBSTA: END read|1\n", "")
        self.assertNotIn("LIBSTA: END read|1\n", output)
        self.assertIn("LIBSTA: END read|12\n", output)
        self.assertEqual(
            sta.check_corner("c", output, entry),
            ["c: read: A setup fall: no report"],
        )


    def test_diagnostics_survive_an_abandoned_block_and_no_done(self):
        entry = COVERAGE["shipped"][0]
        warning = "[WARNING STA-0001] inside an abandoned report."
        output = (
            transcript(entry)
            .replace("LIBSTA: END read|1\n", f"  {warning}  \n")
            .replace("LIBSTA: DONE\n", "[ERROR STA-0002] after the reports.\n")
        )
        self.assertEqual(
            sta.check_corner("c", output, entry),
            [
                f"c: {warning}",
                "c: [ERROR STA-0002] after the reports.",
                "c: OpenSTA did not finish the script",
            ],
        )


class ReportEmitters(unittest.TestCase):
    """Each report is declared on the one check that emits it (issue #1770)."""

    def test_each_report_has_one_command_bearing_check_ahead_of_its_readers(self):
        for scene, _analysis, checks in sta.SCENES:
            emitters: set[str] = set()
            for i, check in enumerate(checks):
                block_id = sta.report_id(scene, i, check)
                with self.subTest(scene=scene, label=check.label):
                    if check.commands:
                        self.assertNotIn(block_id, emitters)
                        emitters.add(block_id)
                    else:
                        self.assertIsNotNone(check.report)
                        self.assertIn(block_id, emitters)


class SharedPulseReport(unittest.TestCase):
    """Both CLK width checks read the one pulse-width report (issue #1229)."""

    LABELS = {"high": "CLK high width", "low": "CLK low width"}
    BEGIN, END = "LIBSTA: BEGIN read|pulse_width\n", "LIBSTA: END read|pulse_width\n"

    def setUp(self):
        self.entry = COVERAGE["shipped"][0]
        self.output = transcript(self.entry)
        values = first_values(self.entry)
        self.values = {
            "high": values["CLK", "min_pulse_width", None, "rise_constraint"],
            "low": values["CLK", "min_pulse_width", None, "fall_constraint"],
        }

    def row(self, polarity: str, value: Decimal) -> str:
        return f"Pin\n   {value}   required pulse width ({polarity})\n"

    def test_the_tcl_runs_the_report_once(self):
        tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"))
        self.assertEqual(tcl.count("report_min_pulse_width_checks"), 1)
        self.assertIn(
            f'puts "{self.BEGIN.strip()}"\n{sta.PULSE}\nputs "{self.END.strip()}"\n',
            tcl,
        )

    def test_both_rows_are_in_one_block(self):
        rows = "".join(self.row(p, v) for p, v in self.values.items())
        self.assertIn(self.BEGIN + rows + self.END, self.output)

    def test_first_low_width_row_supplies_the_value(self):
        value = self.values["low"]
        moved = value + Decimal("0.1")
        correct, wrong = self.row("low", value), self.row("low", moved)
        self.assertEqual(
            sta.check_corner("c", self.output.replace(correct, correct + wrong), self.entry),
            [],
        )
        self.assertEqual(
            sta.check_corner("c", self.output.replace(correct, wrong + correct), self.entry),
            [f"c: read: CLK low width: OpenSTA used {moved}, the view states {value}"],
        )

    def test_a_missing_or_wrong_row_fails_only_its_own_check(self):
        for polarity, value in self.values.items():
            row = self.row(polarity, value)
            with self.subTest(polarity=polarity, row="missing"):
                errors = sta.check_corner(
                    "c", self.output.replace(row, ""), self.entry
                )
                self.assertEqual(len(errors), 1, errors)
                self.assertIn(
                    f"c: read: {self.LABELS[polarity]}: no pulse {polarity} line",
                    errors[0],
                )
            with self.subTest(polarity=polarity, row="wrong"):
                moved = value + Decimal("0.1")
                errors = sta.check_corner(
                    "c",
                    self.output.replace(row, self.row(polarity, moved)),
                    self.entry,
                )
                self.assertEqual(
                    errors,
                    [
                        f"c: read: {self.LABELS[polarity]}: OpenSTA used {moved}, "
                        f"the view states {value}"
                    ],
                )

    def test_a_missing_end_fails_both_checks(self):
        self.assertIn(self.END, self.output)
        self.assertEqual(
            sta.check_corner("c", self.output.replace(self.END, ""), self.entry),
            [f"c: read: {label}: no report" for label in self.LABELS.values()],
        )


class WhereMeasured(unittest.TestCase):
    """The two `arc_d_zero` checks follow each corner's own coverage entry."""

    KEYS = {
        "D setup fall, where measured": (
            "D",
            "setup_rising",
            sta.WRITE,
            "fall_constraint",
        ),
        "D hold rise, where measured": ("D", "hold_rising", sta.WRITE, "rise_constraint"),
    }

    def setUp(self):
        self.entry = next(
            e
            for e in COVERAGE["shipped"]
            if all(key in first_values(e) for key in self.KEYS.values())
        )
        self.write = next(checks for scene, _, checks in sta.SCENES if scene == "write")

    def without(self, listed: bool) -> dict:
        """The entry with the two tables taken out and, when `listed`, named
        in `unmeasured` instead."""
        keys = set(self.KEYS.values())
        return {
            **self.entry,
            "tables": [
                t
                for t in self.entry["tables"]
                if (t["pin"], t["timing_type"], t["when"], t["table"]) not in keys
            ],
            "unmeasured": [
                dict(zip(("pin", "timing_type", "when", "table"), key))
                for key in self.KEYS.values()
            ]
            if listed
            else [],
        }

    def test_the_declared_checks_are_the_two_optional_ones(self):
        self.assertEqual(
            {c.label: c.key for c in self.write if c.optional}, self.KEYS
        )
        self.assertEqual(
            [c.label for s, _, cs in sta.SCENES if s != "write" for c in cs if c.optional],
            [],
        )

    def test_a_carried_table_is_a_value_check(self):
        values = first_values(self.entry)
        for label, key in self.KEYS.items():
            with self.subTest(label):
                index = next(i for i, c in enumerate(self.write) if c.label == label)
                moved = values[key] + Decimal("0.1")
                output = transcript(self.entry).replace(
                    f"LIBSTA: BEGIN write|{index}\n"
                    + block(self.write[index], values[key]),
                    f"LIBSTA: BEGIN write|{index}\n" + block(self.write[index], moved),
                )
                self.assertEqual(
                    sta.check_corner("c", output, self.entry),
                    [
                        f"c: write: {label}: OpenSTA used {moved.quantize(Decimal('0.0001'))}, "
                        f"the view states {values[key]}"
                    ],
                )
                absent = transcript(self.entry).replace(
                    f"LIBSTA: BEGIN write|{index}\n"
                    + block(self.write[index], values[key]),
                    f"LIBSTA: BEGIN write|{index}\nNo paths found",
                )
                self.assertEqual(
                    sta.check_corner("c", absent, self.entry),
                    [
                        f"c: write: {label}: no library {key[1].partition('_')[0]} line in the report: "
                        "No paths found"
                    ],
                )

    def test_a_table_listed_as_unmeasured_must_be_absent(self):
        entry = self.without(listed=True)
        self.assertEqual(sta.check_corner("c", transcript(entry), entry), [])
        # OpenSTA still reporting the check -- a view that kept the table the
        # coverage calls unmeasured -- is caught for each of the two.
        self.assertEqual(
            sta.check_corner("c", transcript(self.entry), entry),
            [
                f"c: write: {label}: a check was reported: "
                + block(
                    next(c for c in self.write if c.label == label),
                    first_values(self.entry)[key],
                )[:160]
                for label, key in self.KEYS.items()
            ],
        )

    def test_a_table_neither_carried_nor_listed_fails(self):
        entry = self.without(listed=False)
        self.assertEqual(
            sta.check_corner("c", transcript(entry), entry),
            [
                f"c: write: {label}: the coverage entry neither carries {key[3]} of D {key[1]} "
                "nor lists it as unmeasured"
                for label, key in self.KEYS.items()
            ],
        )
        del entry["unmeasured"]
        self.assertEqual(len(sta.check_corner("c", transcript(entry), entry)), 2)

    def test_a_table_both_carried_and_listed_fails(self):
        entry = {**self.entry, "unmeasured": self.without(listed=True)["unmeasured"]}
        self.assertEqual(
            sta.check_corner("c", transcript(entry), entry),
            [
                f"c: write: {label}: {key[3]} of D {key[1]} is both written and listed as unmeasured"
                for label, key in self.KEYS.items()
            ],
        )

    def test_neither_check_is_reported_in_read_mode(self):
        read = next(checks for scene, _, checks in sta.SCENES if scene == "read")
        for label, command in (
            (
                "a falling D has no setup check in read mode",
                "report_checks -path_delay max -fall_to [get_pins {u0/D[0]}]",
            ),
            (
                "a rising D has no hold check in read mode",
                "report_checks -path_delay min -rise_to [get_pins {u0/D[5]}]",
            ),
        ):
            with self.subTest(label):
                index = next(i for i, c in enumerate(read) if c.label == label)
                self.assertEqual(
                    (read[index].commands, read[index].kind, read[index].key),
                    ([command], sta.ABSENT, None),
                )
                tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"))
                self.assertIn(
                    f'puts "LIBSTA: BEGIN read|{index}"\n{command} -digits 4 -format full_clock_expanded\n'
                    f'puts "LIBSTA: END read|{index}"\n',
                    tcl,
                )
                reported = block(
                    next(c for c in self.write if c.optional), Decimal("0.5")
                )
                output = transcript(self.entry).replace(
                    f"LIBSTA: BEGIN read|{index}\nNo paths found",
                    f"LIBSTA: BEGIN read|{index}\n{reported}",
                )
                self.assertEqual(
                    sta.check_corner("c", output, self.entry),
                    [f"c: read: {label}: a check was reported: {reported[:160]}"],
                )


class SharedDeclaration(unittest.TestCase):
    def test_cen_gwen_setting_matches_setup_and_hold_keys(self):
        lines = sta.tcl_script(Path("/w"), Path("/t"), Path("/m")).splitlines()
        checks_by_scene = {scene: checks for scene, _, checks in sta.SCENES}
        for scene, analysis, when in (
            ("cen-read", "unset_case_analysis CEN; set_case_analysis 1 GWEN", "GWEN"),
            ("cen-write", "set_case_analysis 0 GWEN", "!GWEN"),
        ):
            with self.subTest(scene=scene):
                begin = lines.index(f'puts "LIBSTA: BEGIN {scene}|0"')
                self.assertEqual(lines[begin - 1], analysis)
                self.assertEqual(
                    [c.key for c in checks_by_scene[scene] if c.key],
                    [
                        ("CEN", "setup_rising", when, "fall_constraint"),
                        ("CEN", "hold_rising", when, "rise_constraint"),
                    ],
                )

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
                    tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"))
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


class LibertyByVariable(unittest.TestCase):
    def test_the_script_reads_the_view_from_the_environment(self):
        tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"))
        self.assertEqual(
            [line for line in tcl.splitlines() if line.startswith("read_liberty")],
            [f"read_liberty $env({LIBERTY_VAR})"],
        )
        self.assertNotIn(".lib", tcl)
        self.assertNotIn("env(", tcl.replace(f"$env({LIBERTY_VAR})", ""))


def stand_in(log: Path, transcripts: Path, exit_after: str | None = None) -> str:
    """A program standing in for ``openroad -exit -no_init SCRIPT``: it reads
    the Liberty path the session was handed, logs it with the bytes it names,
    the script's digest and the scratch listing, then prints the transcript of
    that corner. A view it cannot read ends the session the way OpenROAD
    does, with no transcript; a view named ``exit_after`` prints its whole
    transcript and then exits 7, as a session failing after its last report."""
    exit_tail = (
        f"\nif Path(lib).name == {exit_after!r}:\n    sys.exit(7)" if exit_after else ""
    )
    return f"""import hashlib, json, os, sys
from pathlib import Path

script = Path(sys.argv[-1])
lib = os.environ.get({LIBERTY_VAR!r})
try:
    with open(lib, "rb") as view:
        digest = hashlib.sha256(view.read()).hexdigest()
except (TypeError, OSError):
    print(f"Error: {{script.name}}, 3 cannot read file {{lib}}.")
    sys.exit(1)
record = {{
    "lib": lib,
    "view": digest,
    "script": hashlib.sha256(script.read_bytes()).hexdigest(),
    "scratch": sorted(p.name for p in script.parent.iterdir()),
}}
with open({str(log)!r}, "a") as sessions:
    sessions.write(json.dumps(record) + "\\n")
print(Path({str(transcripts)!r}, Path(lib).name).read_text(), end=""){exit_tail}
"""


class BenchFollowsTheRatifiedPorts(unittest.TestCase):
    """The scratch bench is rendered from ``SIGNAL_PORTS`` (issue #2134)."""

    def test_an_edit_to_the_list_reaches_declarations_and_connections(self):
        with patch.object(
            sta.check_macro_pins, "SIGNAL_PORTS", (("Z", 3), ("EN", None), ("Q", 1))
        ):
            bench = sta.bench_verilog()
        self.assertEqual(
            bench,
            "module tb_liberty_sta (\n"
            "  input [3:0] Z,\n"
            "  input EN,\n"
            "  output [1:0] Q);\n"
            f"  {sta.MACRO} u0 (.Z(Z), .EN(EN), .Q(Q));\n"
            "endmodule\n",
        )


class ConstraintsFollowTheRatifiedPorts(unittest.TestCase):
    """Both input constraints are rendered from ``SIGNAL_PORTS`` (issue #2197)."""

    def test_an_edit_to_the_list_reaches_both_input_constraints(self):
        ports = (("Z", 3), ("CLK", None), ("EN", None), ("Q", 1))
        with patch.object(sta.check_macro_pins, "SIGNAL_PORTS", ports):
            tcl = sta.tcl_script(Path("/w"), Path("/t"), Path("/m"))
        self.assertEqual(
            [line for line in tcl.splitlines() if line.startswith("foreach ")],
            [
                "foreach p {Z EN} { set_input_transition 0.08 [get_ports $p] }",
                "foreach p {Z EN} { set_input_delay 0 -clock clk [get_ports $p] }",
            ],
        )


class OneScriptForEveryCorner(unittest.TestCase):
    """``main`` writes one Tcl script, copies no Liberty view and hands each
    session its view's absolute path in the environment (issue #726)."""

    LIB_DIR = "lib dirs [one {two"

    def setUp(self):
        home = Path(tempfile.mkdtemp(prefix="libsta-test-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        self.addCleanup(os.chdir, os.getcwd())
        self.libs, self.transcripts = home / self.LIB_DIR, home / "transcripts"
        self.libs.mkdir()
        self.transcripts.mkdir()
        for entry in COVERAGE["shipped"]:
            name = Path(entry["file"]).name
            shutil.copyfile(sta.HERE / sta.LIB_SUBDIR / name, self.libs / name)
            (self.transcripts / name).write_text(transcript(entry))
        self.log = home / "sessions.jsonl"
        self.openroad = home / "openroad.py"
        self.openroad.write_text(stand_in(self.log, self.transcripts))
        os.chdir(home)

    def run_main(self) -> tuple[int, str]:
        run = sta.subprocess.run

        def run_stand_in(command, **kwargs):
            # Keep the real process and arguments, with Python reading the
            # fixture as data so it also works on a noexec temporary mount.
            return run([command[0], str(self.openroad), *command[1:]], **kwargs)

        said = io.StringIO()
        with redirect_stdout(said), patch.object(sta.subprocess, "run", run_stand_in):
            rc = sta.main(
                [
                    "--lib-dir",
                    self.LIB_DIR,
                    "--tech-lef",
                    str(ROOT / sta.LEF),
                    "--openroad",
                    sys.executable,
                ]
            )
        return rc, said.getvalue()

    def sessions(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def views(self) -> list[tuple[str, str]]:
        """Each shipped view's absolute path in the fixture beside the digest
        of its committed bytes."""
        return [
            (
                str((self.libs / Path(entry["file"]).name).resolve()),
                hashlib.sha256(
                    (sta.HERE / sta.LIB_SUBDIR / Path(entry["file"]).name).read_bytes()
                ).hexdigest(),
            )
            for entry in COVERAGE["shipped"]
        ]

    def test_one_successful_run_serves_every_corner_with_one_script(self):
        with patch.object(
            Path, "write_text", autospec=True, side_effect=Path.write_text
        ) as write_text:
            rc, said = self.run_main()
        self.assertEqual(rc, 0, said)
        sessions = self.sessions()
        with self.subTest("each session is handed its view's absolute path"):
            self.assertIn(
                "used the views' numbers in 1107 timing checks, "
                "the propagated Q slew included",
                said,
            )
            self.assertEqual(
                [(s["lib"], s["view"]) for s in sessions], self.views()
            )
        with self.subTest("one script serves every corner and no view is copied"):
            script_writes = sum(
                call.args[0].name == "sta.tcl" for call in write_text.call_args_list
            )
            self.assertEqual(script_writes, 1, "sta.tcl should be written once per run")
            self.assertEqual(len(sessions), 27)
            self.assertEqual(len({s["script"] for s in sessions}), 1)
            self.assertEqual(
                {tuple(s["scratch"]) for s in sessions}, {("sta.tcl", "tb.v")}
            )

    def test_a_missing_view_fails_its_corner_and_the_verification(self):
        gone = COVERAGE["shipped"][7]
        (self.libs / Path(gone["file"]).name).unlink()
        rc, said = self.run_main()
        self.assertEqual(rc, 1)
        self.assertEqual(said.count("PASS: "), 26)
        self.assertIn(
            f"FAIL: {gone['liberty_corner']}: OpenROAD exited with status 1\n"
            f"FAIL: {gone['liberty_corner']}: OpenSTA did not finish the script\n"
            "FAIL: 2 OpenSTA check(s) failed over 27 corner(s)",
            said,
        )

    def test_a_session_exiting_unsuccessfully_fails_its_corner(self):
        broken = next(
            e for e in COVERAGE["shipped"] if e["liberty_corner"] == "ff_n40C_2v97"
        )
        self.openroad.write_text(
            stand_in(self.log, self.transcripts, exit_after=Path(broken["file"]).name)
        )
        rc, said = self.run_main()
        self.assertEqual(rc, 1)
        self.assertEqual(said.count("PASS: "), 26)
        self.assertEqual(len(self.sessions()), 27)
        self.assertIn(
            f"FAIL: {broken['liberty_corner']}: OpenROAD exited with status 7\n"
            "FAIL: 1 OpenSTA check(s) failed over 27 corner(s)",
            said,
        )
        self.assertNotIn("1107 timing checks", said)


if __name__ == "__main__":
    unittest.main()
