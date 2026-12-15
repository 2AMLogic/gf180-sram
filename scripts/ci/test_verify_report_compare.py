#!/usr/bin/env python3
"""PDK-free tests for the step 5 report comparison in views/verify.sh (issue #701).

Step 5 decides whether the two committed ``sram_256x32`` reports under
``views/reports/`` are stale: every field of the socket-check report, and
every field of the lef-abstract report but ``provenance``, ``tech_lef`` and
``output``, must equal this run's. The Python block is run here the way
``verify.sh`` runs it -- taken from the script's own bytes and handed to a
fresh interpreter on stdin -- against the committed JSON and scratch copies
of it, so neither klt nor the PDK is needed:

* identical reports pass, and so does a change confined to an excluded field,
  on either side;
* a changed included field fails the step and is named, several of them in
  sorted order;
* a key missing from one report differs from the other report's null -- the
  committed lef-abstract report's ``site`` -- and is named too, where a
  lookup that reads an absent key as ``None`` named nothing;
* one stale report fails the step while the other still prints its verdict,
  and two stale reports each print their own.

Every case asserts the whole stdout and the exit code, so the verdict and
the diagnostic are read from the same output a reader of ``verify.sh`` sees.

Run: python3 scripts/ci/test_verify_report_compare.py   (or via `npm run test`)
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERIFY = ROOT / "views" / "verify.sh"
REPORTS = ROOT / "views" / "reports"
MACRO = "sram_256x32"
EXCLUDED = ("provenance", "tech_lef", "output")

SOCKET_PASS = "PASS: committed socket-check report equals this run's\n"
LEF_PASS = (
    "PASS: committed lef-abstract report equals this run's, "
    "apart from provenance, tech_lef, output\n"
)
STALE = (
    "FAIL: committed {} report is stale -- field(s) {} differ from this run's;"
    " re-mint it with the commands in views/README.md\n"
)


def step5_block() -> str:
    """The Python step 5 of views/verify.sh, as the script hands it to python3."""
    lines = VERIFY.read_text().split("\n")
    heading = next(i for i, line in enumerate(lines) if line.startswith('hr "5.'))
    opener = next(i for i in range(heading, len(lines)) if lines[i].endswith("<<'EOF'"))
    return "\n".join(lines[opener + 1 : lines.index("EOF", opener + 1)]) + "\n"


def changed(report: dict, **fields) -> dict:
    scratch = copy.deepcopy(report)
    scratch.update(fields)
    return scratch


def without(report: dict, field: str) -> dict:
    scratch = copy.deepcopy(report)
    del scratch[field]
    return scratch


class ReportComparison(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.socket = json.loads((REPORTS / f"{MACRO}.socket-check.json").read_text())
        self.lef = json.loads((REPORTS / f"{MACRO}.lef-abstract.json").read_text())

    def run_step(self, fresh_socket, committed_socket, fresh_lef, committed_lef):
        """Run step 5 on four scratch reports; return its exit code and stdout."""
        paths = []
        for name, report in (
            ("fresh.socket-check", fresh_socket),
            ("committed.socket-check", committed_socket),
            ("fresh.lef-abstract", fresh_lef),
            ("committed.lef-abstract", committed_lef),
        ):
            path = self.tmp / f"{name}.json"
            path.write_text(json.dumps(report))
            paths.append(str(path))
        proc = subprocess.run(
            [sys.executable, "-", *paths],
            input=step5_block(),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.stderr, "")
        return proc.returncode, proc.stdout

    def test_identical_reports_pass(self):
        self.assertEqual(
            self.run_step(self.socket, self.socket, self.lef, self.lef),
            (0, SOCKET_PASS + LEF_PASS),
        )

    def test_excluded_lef_fields_are_not_compared(self):
        for field in EXCLUDED:
            other = changed(self.lef, **{field: "differs"})
            for side in ("fresh", "committed"):
                fresh, committed = (
                    (other, self.lef) if side == "fresh" else (self.lef, other)
                )
                with self.subTest(field=field, side=side):
                    self.assertEqual(
                        self.run_step(self.socket, self.socket, fresh, committed),
                        (0, SOCKET_PASS + LEF_PASS),
                    )

    def test_changed_included_field_fails_and_is_named(self):
        stale_socket = changed(self.socket, status="fail")
        self.assertEqual(
            self.run_step(stale_socket, self.socket, self.lef, self.lef),
            (1, STALE.format("socket-check", "['status']") + LEF_PASS),
        )
        stale_lef = changed(self.lef, pins=self.lef["pins"][:-1])
        self.assertEqual(
            self.run_step(self.socket, self.socket, stale_lef, self.lef),
            (1, SOCKET_PASS + STALE.format("lef-abstract", "['pins']")),
        )

    def test_several_changed_fields_are_named_in_sorted_order(self):
        stale_socket = changed(self.socket, status="fail", check_count=5)
        self.assertEqual(
            self.run_step(stale_socket, self.socket, self.lef, self.lef),
            (1, STALE.format("socket-check", "['check_count', 'status']") + LEF_PASS),
        )

    def test_missing_key_differs_from_the_other_reports_null(self):
        null_site = changed(self.lef, site=None)
        for side in ("fresh", "committed"):
            fresh, committed = (
                (without(null_site, "site"), null_site)
                if side == "fresh"
                else (null_site, without(null_site, "site"))
            )
            with self.subTest(side=side):
                self.assertEqual(
                    self.run_step(self.socket, self.socket, fresh, committed),
                    (1, SOCKET_PASS + STALE.format("lef-abstract", "['site']")),
                )

    def test_two_stale_reports_each_print_their_verdict(self):
        stale_socket = changed(self.socket, status="fail")
        stale_lef = changed(self.lef, pins=self.lef["pins"][:-1])
        self.assertEqual(
            self.run_step(stale_socket, self.socket, stale_lef, self.lef),
            (
                1,
                STALE.format("socket-check", "['status']")
                + STALE.format("lef-abstract", "['pins']"),
            ),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
