#!/usr/bin/env python3
"""Tests for commit_report.py and for the notes and checks generate.sh gives it.

Run: python3 layout/reports/test_commit_report.py

CI runs this in the `provenance-hygiene` job, where klt is installed. The tests
that reach the lint need it and fail without it.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = "the committed report\n"


class CommitReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        (self.tmp / "checkout" / "scratch").mkdir(parents=True)
        # ROOT is a symlink, so the report can hold its given and resolved forms.
        self.root, self.work = self.tmp / "link", self.tmp / "checkout" / "scratch"
        self.root.symlink_to(self.tmp / "checkout")
        self.raw, self.out = self.tmp / "raw.json", self.tmp / "out.json"
        self.out.write_text(OLD)

    def commit(self, report, *options, command="commit", **env):
        self.raw.write_text(json.dumps(report))
        script = [sys.executable, HERE / "commit_report.py", command, self.raw, self.out]
        return subprocess.run(
            [*script, "--root", self.root, "--work", self.work, *options],
            capture_output=True, text=True, env={**os.environ, **env})

    def assert_refused(self, proc, *names):
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", proc.stderr)
        for name in names:
            self.assertIn(name, proc.stderr)
        self.assertEqual(self.out.read_text(), OLD)

    def test_writes_the_scrubbed_report(self):
        proc = self.commit(
            {
                "status": "clean",
                "file": f"{self.root}/cells/a.gds",
                "nested": [{"deck": f"{self.root.resolve()}/b.drc"}, f"{self.work}/c.spice", 3, None],
                "prose": f"{self.work}/d.spice differs from {self.root}/e.spice",
                "root": str(self.root),
                "devices": [f"{self.root}/f", "/home/someone/g"],
                "count": 2,
                "deck": "/home/someone/h.drc",
            },
            "--drop", "devices", "--drop", "absent",
            "--set", "deck=the PDK's deck, a=b", "--set", "_note=replaced",
            "--set-format", "_note={count} {{devices}} in {file}, {nested[2]} {deck}",
            "--print", "a: {status} | {_note}")
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        note = "2 {devices} in cells/a.gds, 3 the PDK's deck, a=b"
        expected = {
            "status": "clean",
            "file": "cells/a.gds",
            "nested": [{"deck": "b.drc"}, "c.spice", 3, None],
            "prose": "d.spice differs from e.spice",
            "root": ".",
            "count": 2,
            "deck": "the PDK's deck, a=b",
            "_note": note,
        }
        self.assertEqual(self.out.read_text(), json.dumps(expected, indent=2) + "\n")
        self.assertEqual(proc.stdout, f"a: clean | {note}\n")

    def test_an_empty_root_or_work_cuts_nothing(self):
        # As a prefix, "" would cut "/" out of every string and leave klt no path to refuse.
        report = {"file": "cells/a.gds", "empty": ""}
        for option in ("--root=", "--work=", "--root=/"):
            with self.subTest(option):
                self.assertEqual(self.commit(report, option).returncode, 0)
                self.assertEqual(json.loads(self.out.read_text()), report)

    def test_refuses_an_absolute_path_unless_its_prefix_is_allowed(self):
        report = {"nested": {"pdk": "/opt/someone/pdk/a.lib"}}
        proc = self.commit(report)
        self.assert_refused(proc, "nested.pdk", f"klt env-provenance lint-envelope {self.raw}")
        self.assertNotIn("someone", proc.stderr.replace(str(self.tmp), ""))
        self.assertEqual(self.commit(report, "--allow-prefix", "/opt/someone/pdk").returncode, 0)
        self.assertEqual(json.loads(self.out.read_text()), report)

    def test_refuses_when_klt_cannot_check(self):
        (self.tmp / "klt").symlink_to(shutil.which("false"))
        self.assert_refused(self.commit({}, PATH=str(self.tmp)), "klt exited 1", str(self.raw))
        self.assert_refused(self.commit({}, PATH="/nonexistent"), "klt is required on PATH", str(self.raw))

    def test_refuses_a_bad_option(self):
        bad = {
            "--set-format=_note={gone}": "--set-format _note",
            "--print={gone}": "--print",
            "--print={devices[gone]}": "--print",
            "--print={devices.gone}": "--print",
            "--set-format=a.gone=x": "FIELD=VALUE",
            "--set=gone": "FIELD=VALUE",
        }
        for option, name in bad.items():
            with self.subTest(option):
                self.assert_refused(self.commit({"devices": [1]}, option), name, "gone")
        # `commit` is the only command (#813).
        self.assert_refused(self.commit({}, command="status"), "invalid choice: 'status'")


class GenerateSh(unittest.TestCase):
    def test_committed_notes_match_their_templates(self):
        text = (HERE / "generate.sh").read_text().replace("\\\n", "")
        (compact,) = re.findall(r"""--set-format '_note=([^']*)'"\$\{regen:\+ \$regen\}" """, text)
        (native,) = re.findall(r"^MACRO_NATIVE_NOTE='([^']*)'$", text, re.M)
        self.assertIn('--set-format "_note=$MACRO_NATIVE_NOTE"', text)
        # A compact extraction's call in generate.sh gives its summary label and
        # the flag that regenerates it. Its note ends in that flag.
        calls = re.findall(r"""^commit_compact_extract \S+ "\$OUT/(\S+)"\s+'([^']*)'(?:\s+(\S+))?$""", text, re.M)
        self.assertCountEqual(calls, [
            ("extract-array.json", "status: ", ""),
            ("extract-array-64x128.json", "extract-array-64x128: ", "--array64"),
            ("extract-macro.json", "extract-macro: ", "--macro"),
        ])
        notes = {name: f"{compact} {flag}".rstrip() for name, _label, flag in calls}
        notes["drc-native-macro.json"] = native
        for name, template in notes.items():
            with self.subTest(name):
                report = json.loads((HERE / name).read_text())
                self.assertEqual(report["_note"], template.format(**report))

    @unittest.skipUnless(find_spec("klayout"), "needs KLayout to read GDS")
    def test_macro_native_sramcore_scope(self):
        import klayout.db as kdb

        top = "sram_256x32"
        macro = HERE.parent / "macro" / f"{top}.gds"
        checker = [sys.executable, str(HERE / "check_sramcore_scope.py")]

        def check(gds):
            return subprocess.run([*checker, gds, top], capture_output=True, text=True)

        unmarked = check(macro)
        self.assertEqual(unmarked.returncode, 0, unmarked.stderr)

        layout = kdb.Layout()
        layout.read(str(macro))
        marker = layout.create_cell("marker")
        marker.shapes(layout.layer(108, 5)).insert(kdb.Box(0, 0, 1000, 1000))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fixture = Path(tmp.name) / "macro.gds"
        layout.write(str(fixture))
        outside = check(fixture)
        self.assertEqual(outside.returncode, 0, outside.stderr)

        layout.cell("sram_64x64_half").insert(kdb.CellInstArray(marker.cell_index(), kdb.Trans()))
        layout.write(str(fixture))
        inside = check(fixture)
        self.assertNotEqual(inside.returncode, 0)
        self.assertIn("SramCore geometry on 108/5", inside.stderr)


if __name__ == "__main__":
    unittest.main()
