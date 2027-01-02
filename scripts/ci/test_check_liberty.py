#!/usr/bin/env python3
"""Tests for views/check_liberty.py on the committed views and records.

The check must reject every single change to what a view states, to the report
fields it reads and to the record cells it uses. Each test makes all of those
changes at one corner.

`npm run test` runs it.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "views"))

import check_liberty as cl  # noqa: E402

CID, LIB, LABEL = "ss_125c_2.97v", "ss_125C_2v97", "ss/2.970V/125C"
REPORT = json.loads((cl.HERE / cl.COVERAGE).read_text())
RECORDS = {role: ROOT / REPORT["sources"][role] for role in cl.RECORD_ROLES}
ENTRY = next(e for e in REPORT["shipped"] if e["corner_id"] == CID)
VIEW = (cl.HERE / ENTRY["file"]).read_text()
# What the report adds for readers, which only `--fresh` compares.
UNCHECKED = {"process", "nom_temperature_c", "nom_voltage_v", "logic_library_partner", "template",
             "multi_crossing_arcs", "grid_floor", "pair", "device_rise_ff", "device_fall_ff", "wire_ff"}


def bump(text: str) -> str:
    """`text` with its last digit changed, or a letter added if it has none."""
    return re.sub(r"\d(?=\D*$)", lambda m: str((int(m[0]) + 1) % 10), text) if re.search(r"\d", text) else text + "X"


def leaves(node, path=()):
    for key, value in node.items() if isinstance(node, dict) else enumerate(node):
        if isinstance(value, (dict, list)) and value:
            yield from leaves(value, (*path, key))
        else:
            yield (*path, key), value


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def record(self, role: str, text: str) -> dict[str, Path]:
        path = self.tmp / "record.md"
        path.write_text(text)
        return {**RECORDS, role: path}

    def refused(self, records: dict[str, Path], cid: str = CID) -> bool:
        """Whether the committed view of one corner fails against `records`."""
        entry = next(e for e in REPORT["shipped"] if e["corner_id"] == cid)
        try:
            expected = cl.Expected(records)
            return not expected.ships(cid) or bool(cl.check_corner(
                expected, cid, entry["liberty_corner"], (cl.HERE / entry["file"]).read_text(), entry))
        except (ArithmeticError, LookupError, TypeError, ValueError):
            return True


class CornerTest(Base):
    def setUp(self):
        super().setUp()
        self.expected = cl.Expected(RECORDS)

    def errors(self, view: str = VIEW, entry: dict = ENTRY) -> list[str]:
        return cl.check_corner(self.expected, CID, LIB, view, entry)

    def test_every_change_to_a_view_is_refused(self):
        self.assertEqual(self.errors(), [])
        start = VIEW.index("\nlibrary") + 1
        lines = VIEW[start:].splitlines(keepends=True)
        for i, line in enumerate(lines):
            for changed in ("", line * 2, bump(line.rstrip("\n")) + "\n", line.replace(":", ": X")):
                if changed != line:
                    with self.subTest(line=line, changed=changed):
                        self.assertTrue(self.errors(VIEW[:start] + "".join([*lines[:i], changed, *lines[i + 1:]])))
        self.assertTrue(self.errors(VIEW + "}"))
        self.assertTrue(self.errors(VIEW.replace("/*", "/* \u2212", 1)))

    def test_every_change_to_the_report_is_refused(self):
        for path, value in leaves(ENTRY):
            if UNCHECKED & set(path):
                continue
            entry = copy.deepcopy(ENTRY)
            node = entry
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = ["X"] if value == [] else f"X{value}"
            with self.subTest(path=path):
                self.assertTrue(self.errors(entry=entry))
        for i in range(len(ENTRY["tables"])):
            entry = {**ENTRY, "tables": ENTRY["tables"][:i] + ENTRY["tables"][i + 1:]}
            self.assertTrue(self.errors(entry=entry), i)

    def test_only_a_clock_pair_recorded_passing_is_accepted(self):
        pairs = self.expected.pairs
        failed = {cid: row["pair"] for cid, row in pairs.items() if row["verdict"] == "**FAIL**"}
        self.assertEqual(len(failed), 9)
        for cid, pair in failed.items():
            self.assertNotIn(pair, self.expected.clock_pairs(cid))
        self.assertEqual(self.expected.clock_pairs("tt_125c_2.97v"), {(8, 6), (8, 10), (10, 4), (10, 6), (10, 8),
                                                                     (10, 10), (12, 10), (14, 10)})
        high, low = (ENTRY["tables"][i]["values"][0] for i in (-2, -1))
        bad = VIEW.replace(f'("{high}")', '("9.00")').replace(f'("{low}")', '("5.00")')
        self.assertIn("not recorded passing together", self.errors(bad)[0])


class RecordTest(Base):
    def test_only_clean_rows_ship(self):
        for kind, deck, column, cell in (
            ("q", "clkq_c20", "words", "FAIL (bad=1)"),
            ("q", "clkq_c20", "CLK-to-Q rise (ns)", "9.0..1.0"),
            ("q", "clkq_c100", "CLK-to-Q fall (ns)", "9.0..1.0 / 1.0..9.0"),
            ("q", "clkq_slew_c20", "Q rise transition (ns)", "1.0..2.0 / 3.0..4.0"),
            ("arcs", "arc_d", "D (write): T_su", "-0.30 < T_su <= -0.40 ns"),
            ("arcs", "arc_d", "D (write): T_su", "+0.30 < T_h <= +0.40 ns"),
            ("arcs", "arc_wen", "sweep", "lost_shard"),
        ):
            expected = cl.Expected(RECORDS)
            self.assertTrue(expected.ships(CID))
            getattr(expected, kind)[deck][CID][column] = cell
            with self.subTest(deck=deck, cell=cell):
                self.assertFalse(expected.ships(CID))

    def test_a_table_or_sweep_that_contradicts_itself_is_refused(self):
        section = "## A\n\n| x | y |\n|---|---|\n| 1 | 2 |\n"
        self.assertEqual(cl.table(section, "A"), {"1": {"x": "1", "y": "2"}})
        for text in (section * 2, section + "| 1 | 3 |\n", section + "| 2 |\n"):
            with self.subTest(text=text), self.assertRaises(cl.CheckError):
                cl.table(text, "A")
        for cell, points in (("6 ns", "4:F 6:P 8:F"), ("4 ns", "4:P 6:P"), ("6 ns (grid floor)", "4:F 6:P")):
            row = {"min CLK high (ns)": cell, "high-axis map": f"`{points}`"}
            with self.subTest(points=points), self.assertRaises(cl.CheckError):
                cl.swept(row, "high")

    def test_no_pair_is_under_a_minimum_or_from_a_run_with_hidden_failures(self):
        expected = cl.Expected(RECORDS)
        expected.pulse[CID].update({"min CLK high (ns)": "12 ns", "high-axis map": "`8:F 10:F 12:P 14:P`"})
        self.assertEqual(expected.clock_pairs(CID), {(12, 10), (14, 10)})
        text = RECORDS["pair_record"].read_text()
        hidden = text.replace("| 8 / 6 ns | 27 | 26 | 1 | 0 |", "| 8 / 6 ns | 27 | 25 | 2 | 0 |")
        self.assertNotEqual(hidden, text)
        self.assertFalse(cl.Expected(self.record("pair_record", hidden)).common)

    def test_every_change_to_a_record_cell_a_view_uses_is_refused(self):
        """A used cell is one of this corner's, in a column the check names."""
        unused = {"Corner", "multi-crossing arcs", "50 % delay rise (ns)", "50 % delay fall (ns)",
                  "shortest `wl_en` (ns)", "`CLK` rise to `wl_en` rise (ns)", "bits", "smallest"}
        sections = {"timing_record": [f"`{d}`" for d in (*cl.ARC_DECKS, *cl.DELAY[1])],
                    "slew_record": [f"`{d}`" for d in cl.SLEW[1]], "d_zero_record": ["`arc_d_zero`"],
                    "pulse_record": ["Result"], "pair_record": ["Result"],
                    "cap_record": ["Device load, CLK low", "Device load of `CLK`", "Wire capacitance"]}
        changed = 0
        for role, names in sections.items():
            text = RECORDS[role].read_text()
            for name in names:
                start = re.search(rf"(?m)^#+ {re.escape(name)}", text).end()
                table = re.search(r"(?m)(?:^\|.*\n)+", text[start:])
                head, _, *rows = table[0].splitlines()
                titles = [t.strip() for t in head.split("|")]
                for row in rows:
                    label = row.split("|")[1].strip(" `")
                    if label not in (CID, LABEL, "A", "CEN", "GWEN", "CLK", "D", "WEN"):
                        continue
                    cells = row.split("|")
                    at = start + table.start() + table[0].index(row)
                    variants = [row + "\n" + row, "| x |"]  # a repeated row and a lost one
                    for i in range(2, len(cells) - 1):
                        if titles[i] not in unused:
                            variants.append("|".join([*cells[:i], bump(cells[i].replace("PASS", "FAIL")), *cells[i + 1:]]))
                    for variant in variants:
                        with self.subTest(role=role, section=name, variant=variant):
                            self.assertTrue(self.refused(self.record(role, text[:at] + variant + text[at + len(row):])))
                            changed += 1
        self.assertGreater(changed, 100)

    def test_a_pass_from_another_run_hides_no_failed_pair(self):
        text = RECORDS["pair_record"].read_text()
        row = next(line for line in text.splitlines() if line.startswith("| `tt/2.970V/125C` |"))
        self.assertIn("| 8 / 4 ns | `h08_l04_blload` | **FAIL** |", row)
        swapped = row.replace("`h08_l04_blload` | **FAIL**", "`h08_l06_blload` | **PASS**")
        self.assertTrue(self.refused(self.record("pair_record", text.replace(row, swapped)), "tt_125c_2.97v"))


class CommandTest(Base):
    def run_check(self, *args) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            status = cl.main([str(a) for a in args])
        return status, said.getvalue()

    def test_the_committed_views_pass(self):
        status, said = self.run_check("--fresh")
        self.assertEqual((status, said.startswith("PASS: 27 Liberty views")), (0, True), said)

    def test_the_report_header_and_the_pin_list_are_checked(self):
        records = {role: RECORDS[role] for role in cl.RECORD_ROLES}
        self.assertEqual(cl.check_views(cl.HERE, REPORT, records), [])
        for key in ("schema", "macro", "generator", "ratified_corners", "shipped_count", "omitted_count", "cell"):
            value = {"area_um2": "1"} if key == "cell" else "X"
            self.assertIn(key, cl.check_views(cl.HERE, {**REPORT, key: value}, records)[0])
        with mock.patch.object(cl.check_macro_pins, "expected", return_value=["CLK"]):
            self.assertIn("pins or directions", cl.check_views(cl.HERE, REPORT, records)[0])

    def test_a_second_run_that_differs_is_reported(self):
        runs = iter((b"", b"x"))

        def run(cmd, **_):
            (Path(cmd[3]) / "view.lib").write_bytes(next(runs))
            return mock.Mock(returncode=0)

        with mock.patch.object(cl.subprocess, "run", run):
            self.assertIn("not deterministic", cl.check_fresh(self.tmp, RECORDS)[0])

    def test_files_counts_and_bytes_are_checked(self):
        shutil.copytree(cl.HERE / "liberty", self.tmp / "liberty")
        (self.tmp / "reports").mkdir()
        report, view = self.tmp / cl.COVERAGE, self.tmp / ENTRY["file"]
        for change, flags, want in (
            (lambda: None, [], "PASS"),
            (lambda: view.write_text(VIEW.replace("10-90 %", "20-80 %", 1)), ["--fresh"], "differs from a fresh"),
            (view.unlink, [], "missing or extra files"),
            (lambda: view.with_name("x.txt").write_text(""), ["--fresh"], "x.txt differs from a fresh"),
            (lambda: shutil.copy(view.with_name("sram_256x32__tt_025C_3v30.lib"), view.with_name("x.lib")), [], "x.lib"),
            (lambda: report.write_text(json.dumps({**REPORT, "shipped_count": 26})), [], "shipped_count"),
            (lambda: report.write_text(json.dumps({**REPORT, "shipped": REPORT["shipped"][1:]})), [], "the clean corners"),
            (lambda: report.write_text("{"), [], "cannot read"),
            (report.unlink, [], "cannot read"),
        ):
            view.write_text(VIEW)
            report.write_text(json.dumps(REPORT))
            for name in ("x.lib", "x.txt"):
                view.with_name(name).unlink(missing_ok=True)
            change()
            status, said = self.run_check("--out-dir", self.tmp, *flags)
            with self.subTest(want=want):
                self.assertEqual((status, want in said), (int(want != "PASS"), True), said[:500])


if __name__ == "__main__":
    unittest.main()
