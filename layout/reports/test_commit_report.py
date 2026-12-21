#!/usr/bin/env python3
"""Tests for layout/reports/commit_report.py (issue #340).

Run: python3 layout/reports/test_commit_report.py (CI runs it in the
`provenance-hygiene` job of .github/workflows/ci.yml -- not under
`npm run test`, whose `test` script does not list this file, because three
cases need klt and a skipped case must not look like a passing one)

What these assert is the property the ten hand-written scrub blocks did not
have: that the rewrite reaches fields nobody listed. `test_rewrites_fields_no_
one_listed` is the regression test for the actual bug -- a path in a field the
old per-block code never mentioned (nested, in a list, in a dict key's value,
in prose) is still rewritten -- and `test_lint_refuses_to_commit_a_leak` is
the regression test for the guard: a report that still carries an absolute
path is NOT written, and the run fails.

The lint tests need `klt` on PATH (klayout-tools >= 0.8.0 for
`env-provenance lint-envelope`); they skip without it rather than passing
vacuously.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "commit_report.py"
HAVE_KLT = shutil.which("klt") is not None

# One test watches what the rewrite visits, so it loads the writer in-process
# through the repo's single by-path loader (scripts/ci/test_layout_common.py
# forbids a direct spec_from_file_location call under layout/).
sys.path.insert(0, str(HERE.parent.parent))

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

exec_capable_dir = common.load_module(
    "_fixture_dir_test", "scripts/ci/fixture_dir.py"
).exec_capable_dir

# The two bulk arrays every extraction call in generate.sh drops.
DROPPED = ("devices", "nets")

# The committed extract-array.json's `provenance.input.content_hash`.
INPUT_HASH = "sha256:c566b0152f77299960486de393785470ab81e1a8d0fa5df9ec87fd5ad8d6d925"

# The three compact extraction reports share ONE note template (issue #744):
# commit_compact_extract() hands `--set-format '_note=<template>'` to
# commit_report a single time, after the two bulk drops, appending the call
# site's regeneration flag through `"${regen:+ $regen}"`. Matched after
# joining shell line continuations; the flag idiom is part of the match so
# a different way of appending the flag cannot slip past the oracle's own.
COMPACT_NOTE_TEMPLATE = re.compile(
    r"""^\s*commit_report "\$raw" "\$out"\s+--drop devices\s+--drop nets\s+"""
    r"""--set-format '_note=([^']*)'"\$\{regen:\+ \$regen\}"\s+--print """,
    re.MULTILINE,
)
# A compact-extract call site after joining shell line continuations:
#   commit_compact_extract <raw> "$OUT/<report>" '<print-prefix>' [<regen-flag>]
COMPACT_WRITE = re.compile(
    r"""^commit_compact_extract \S+ "\$OUT/([^"]+)"\s+'([^']*)'(?:\s+(\S+))?$""",
    re.MULTILINE,
)
COMPACT_NOTE_COUNT_FIELDS = "device_count/net_count/pin_count"
# Only the macro snapshot minted before #744 may mention `device_counts` in
# its note. Hash its UTF-8 text with normalized line endings so subsequent
# snapshots must match the shared note even if they retain the same counts.
LEGACY_MACRO_SNAPSHOT_SHA256 = (
    "c6d09dc49be4ceb0d325057afccbd1e75d9e6350e3ced4588aa4f52c589966bb"
)
# One DRC write in generate.sh after joining shell line continuations.
DRC_WRITE_TEMPLATE = re.compile(
    r'^\s*commit_report \S+ "\$OUT/(drc-[^"]+\.json)"(.*)$', re.MULTILINE
)
# The native-deck macro report's `_note` (issue #849): one single-quoted
# shell literal, handed to commit_report through --set-format so its
# placeholders fill from the report's own counts.
MACRO_NATIVE_NOTE_TEMPLATE = re.compile(r"^MACRO_NATIVE_NOTE='([^']*)'$", re.MULTILINE)
# A read-only `status` invocation, wrapped in a shell function or not.
STATUS_CALL = re.compile(
    r"^\s*(?:\w+\(\)\s*\{\s*)?python3 \S+ status\b", re.MULTILINE
)


def run(args, check=True, env=None):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=check,
        env=env,
    )


def _strings_in(node):
    """Every string under `node`, at any depth -- what a rewrite visits."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings_in(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings_in(value)


class CommitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = exec_capable_dir(
            "test_commit_report", "commit-report.", "commit_report.py")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "checkout"
        self.work = self.tmp / "scratch"
        self.root.mkdir()
        self.work.mkdir()
        self.raw = self.tmp / "raw.json"
        self.out = self.tmp / "out.json"

    def commit(self, payload, *extra, check=True, env=None):
        self.raw.write_text(json.dumps(payload))
        return run(
            [
                "commit",
                str(self.raw),
                str(self.out),
                "--root",
                str(self.root),
                "--work",
                str(self.work),
                *extra,
            ],
            check=check,
            env=env,
        )

    def extraction(self, arrays=True):
        """An extraction report in `extract-array.json`'s shape: nested host
        paths in the retained fields, and the two bulk arrays generate.sh
        drops (absent when `arrays` is false, as in the committed report)."""
        provenance = {
            "klt_version": "0.10.5",
            "deck": {
                "name": "gf180mcu",
                "path": f"{self.root}/decks/gf180mcu_extract.json",
            },
            "input": {
                "path": f"{self.work}/array.spice",
                "content_hash": INPUT_HASH,
            },
        }
        payload = {
            "status": "extracted",
            "file": f"{self.root}/layout/sram_256x32/sram_256x32_array.gds",
            "netlist_path": f"{self.work}/array.spice",
            "device_count": 2,
            "net_count": 2,
            "pin_count": 3,
            "provenance": provenance,
        }
        if arrays:
            payload["devices"] = [
                {"name": f"m{i}", "model": "nfet", "cell": f"{self.root}/cells/x.gds"}
                for i in range(40)
            ]
            payload["nets"] = [
                {"name": f"n{i}", "label": f"bl[{i}]"} for i in range(40)
            ]
        return payload

    def test_rewrites_fields_no_one_listed(self):
        """The whole document is rewritten, not an allow-list of fields."""
        payload = {
            # the fields the old blocks did hand-list
            "netlist_path": f"{self.work}/array.spice",
            "layout": f"{self.root}/layout/sram_256x32/sram_256x32_array.gds",
            "reference": f"{self.root}/design/netlist/sram_256x32_array.spice",
            # ... and the ones they did not
            "file": {"path": f"{self.root}/layout/bitcell/sram_bitcell_6t.gds"},
            "deck_file": f"{self.work}/native/main.drc",
            "inputs": [f"{self.root}/a.gds", {"spef": f"{self.work}/x.spef"}],
            "description": f"reference netlist {self.work}/ref.spice not found",
            "exactly_root": str(self.root),
            "untouched": "design/netlist/row_path.spice",
            "status": "extracted",
        }
        self.commit(payload, "--skip-lint")
        got = json.loads(self.out.read_text())
        self.assertEqual(got["netlist_path"], "array.spice")
        self.assertEqual(
            got["layout"], "layout/sram_256x32/sram_256x32_array.gds"
        )
        self.assertEqual(got["reference"], "design/netlist/sram_256x32_array.spice")
        self.assertEqual(got["file"]["path"], "layout/bitcell/sram_bitcell_6t.gds")
        self.assertEqual(got["deck_file"], "native/main.drc")
        self.assertEqual(got["inputs"][0], "a.gds")
        self.assertEqual(got["inputs"][1]["spef"], "x.spef")
        self.assertEqual(got["description"], "reference netlist ref.spice not found")
        self.assertEqual(got["exactly_root"], ".")
        self.assertEqual(got["untouched"], "design/netlist/row_path.spice")
        # and nothing anywhere still names the generating host's directories
        self.assertNotIn(str(self.root), self.out.read_text())
        self.assertNotIn(str(self.work), self.out.read_text())

    def test_set_drop_print_and_trailing_newline(self):
        payload = {
            "status": "clean",
            "violation_count": 0,
            "file": f"{self.work}/column_abut.gds",
            "devices": [1, 2, 3],
            "nets": [4],
        }
        proc = self.commit(
            payload,
            "--skip-lint",
            "--drop",
            "devices",
            "--drop",
            "nets",
            "--set",
            "file=(scratch composite) see generate.py --abut",
            "--set",
            "_note=devices[]/nets[] omitted",
            "--print",
            "drc-column-abut: {status} | violations: {violation_count}",
        )
        self.assertEqual(
            proc.stdout.strip(), "drc-column-abut: clean | violations: 0"
        )
        raw = self.out.read_bytes()
        self.assertTrue(raw.endswith(b"\n"), "committed report must end in a newline")
        got = json.loads(raw)
        self.assertNotIn("devices", got)
        self.assertNotIn("nets", got)
        self.assertEqual(got["file"], "(scratch composite) see generate.py --abut")
        # --set on a new field appends it last, as the committed reports carry `_note`
        self.assertEqual(list(got)[-1], "_note")
        self.assertIn('"status": "clean"', raw.decode(), "indent=2 re-dump")

    def test_dropped_arrays_match_a_report_that_never_held_them(self):
        """Issue #651's no-op oracle: with the arrays dropped, the committed
        bytes, the `--print` status line and the exit status are those of a
        report that never held the arrays -- nested paths in the retained
        fields included."""
        extract_call = (
            "--skip-lint",
            "--drop",
            "devices",
            "--drop",
            "nets",
            "--set-format",
            "_note={device_count} devices / {net_count} nets omitted",
            "--print",
            "status: {status} | devices: {device_count} | nets: {net_count}",
        )
        with_arrays = self.commit(self.extraction(), *extract_call)
        with_bytes = self.out.read_bytes()
        self.out.unlink()
        without_arrays = self.commit(self.extraction(arrays=False), *extract_call)
        self.assertEqual(
            without_arrays.stdout.strip(),
            "status: extracted | devices: 2 | nets: 2",
        )
        self.assertEqual(with_arrays.stdout, without_arrays.stdout)
        self.assertEqual(with_arrays.stderr, without_arrays.stderr)
        self.assertEqual(with_bytes, self.out.read_bytes())
        text = with_bytes.decode()
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(str(self.work), text)
        got = json.loads(with_bytes)
        self.assertNotIn("devices", got)
        self.assertNotIn("nets", got)
        self.assertEqual(got["file"], "layout/sram_256x32/sram_256x32_array.gds")
        self.assertEqual(got["netlist_path"], "array.spice")
        self.assertEqual(
            got["provenance"]["deck"]["path"], "decks/gf180mcu_extract.json"
        )
        self.assertEqual(got["provenance"]["input"]["path"], "array.spice")
        self.assertEqual(got["_note"], "2 devices / 2 nets omitted")

    def test_dropped_fields_are_never_visited_by_the_rewrite(self):
        """Issue #651: `--drop` runs BEFORE the rewrite, so the bulk arrays are
        removed rather than walked, copied and then thrown away. The committed
        bytes cannot tell the two orders apart, so this watches what the
        rewrite is handed: exactly the retained document's strings."""
        script = common.load_module(
            "_commit_report_under_test", "layout/reports/commit_report.py"
        )
        visited = []
        rewrite_string = script._rewrite_string

        def recording(value, prefixes):
            visited.append(value)
            return rewrite_string(value, prefixes)

        script._rewrite_string = recording
        self.addCleanup(setattr, script, "_rewrite_string", rewrite_string)
        payload = self.extraction()
        self.raw.write_text(json.dumps(payload))
        drop = [arg for field in DROPPED for arg in ("--drop", field)]
        rc = script.main(
            [
                "commit",
                str(self.raw),
                str(self.out),
                "--root",
                str(self.root),
                "--work",
                str(self.work),
                "--skip-lint",
                *drop,
            ]
        )
        self.assertEqual(rc, 0)
        retained = {k: v for k, v in payload.items() if k not in DROPPED}
        self.assertEqual(set(visited), set(_strings_in(retained)))

    def test_set_format_templates_top_level_fields(self):
        """`--set-format` renders against the post-drop, post-rewrite document."""
        payload = {
            "status": "clean",
            "device_count": 49152,
            "net_count": 16706,
        }
        self.commit(
            payload,
            "--skip-lint",
            "--set-format",
            "_note=({device_count} devices / {net_count} nets) {status}",
        )
        got = json.loads(self.out.read_text())
        self.assertEqual(got["_note"], "(49152 devices / 16706 nets) clean")

    def test_set_format_literal_braces(self):
        """`{{`/`}}` are str.format escapes, not placeholders."""
        self.commit(
            {"status": "clean"},
            "--skip-lint",
            "--set-format",
            "_note=literal {{braces}} stay {status}",
        )
        got = json.loads(self.out.read_text())
        self.assertEqual(got["_note"], "literal {braces} stay clean")

    def test_set_format_runs_after_set_and_drop(self):
        """Ordering: --drop, then the rewrite, then --set, then --set-format.

        A template may cite a field `--set` introduced, and on the same
        field `--set-format` wins because it is applied last.
        """
        payload = {"status": "clean", "counts": {"devices": 3, "nets": 4}}
        self.commit(
            payload,
            "--skip-lint",
            "--drop",
            "counts",
            "--set",
            "_note=hand-typed",
            "--set",
            "who=--set then --set-format",
            "--set-format",
            "_note={who} (counts dropped)",
        )
        got = json.loads(self.out.read_text())
        self.assertNotIn("counts", got)
        self.assertEqual(got["_note"], "--set then --set-format (counts dropped)")

    def test_set_format_referencing_a_dropped_field_fails(self):
        proc = self.commit(
            {"status": "clean", "devices": [1, 2, 3]},
            "--skip-lint",
            "--drop",
            "devices",
            "--set-format",
            "_note={devices[0]} devices",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stdout + proc.stderr)
        self.assertFalse(self.out.exists())

    def test_set_format_rejects_a_dotted_field(self):
        """Same top-level-field rule as `--set`: no `.` in FIELD."""
        proc = self.commit(
            {"status": "clean"},
            "--skip-lint",
            "--set-format",
            "nested.field=x",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("top-level FIELD=TEMPLATE", proc.stdout + proc.stderr)

    def test_set_format_unknown_placeholder_exits_naming_the_field(self):
        """An unknown placeholder exits non-zero naming the field, not a
        traceback, and leaves no staged file behind (issue #371)."""
        proc = self.commit(
            {"status": "clean", "device_count": 3},
            "--skip-lint",
            "--set-format",
            "_note={device_count} devices / {net_count} nets",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = proc.stdout + proc.stderr
        self.assertNotIn("Traceback", out)
        self.assertIn("_note", out)
        self.assertIn("net_count", out)
        self.assertFalse(self.out.exists(), "nothing committed on a bad template")
        self.assertEqual(
            list(self.tmp.glob(".out.json.*")), [], "nothing staged either"
        )

    def test_set_format_type_error_over_a_list_exits_naming_the_field(self):
        """`{list[key]}` formats to TypeError, which is outside the old
        (KeyError, IndexError, ValueError) tuple (issue #385)."""
        proc = self.commit(
            {"status": "clean", "devices": [1, 2]},
            "--skip-lint",
            "--set-format",
            "_note={devices[key]} x",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = proc.stdout + proc.stderr
        self.assertNotIn("Traceback", out)
        self.assertIn("_note", out)
        self.assertFalse(self.out.exists(), "nothing committed on a bad template")
        self.assertEqual(
            list(self.tmp.glob(".out.json.*")), [], "nothing staged either"
        )

    def test_set_format_attribute_error_over_a_string_field_exits_naming_the_field(
        self,
    ):
        """`{str.attr}` formats to AttributeError, likewise outside the old
        tuple (issue #385)."""
        proc = self.commit(
            {"status": "clean"},
            "--skip-lint",
            "--set-format",
            "_note={status.y}",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = proc.stdout + proc.stderr
        self.assertNotIn("Traceback", out)
        self.assertIn("_note", out)
        self.assertFalse(self.out.exists(), "nothing committed on a bad template")
        self.assertEqual(
            list(self.tmp.glob(".out.json.*")), [], "nothing staged either"
        )

    def test_print_unknown_placeholder_on_commit_fails_after_committing(self):
        """A malformed `--print` template on `commit` exits non-zero with a
        FATAL message -- no traceback -- but the report IS committed: the
        template runs after os.replace, so exit status alone must not be
        read as "nothing was written" (issue #393)."""
        proc = self.commit(
            {"status": "clean", "devices": [1, 2]},
            "--skip-lint",
            "--print",
            "{nope}",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = proc.stdout + proc.stderr
        self.assertNotIn("Traceback", out)
        self.assertIn("FATAL: --print", out)
        self.assertIn("nope", out)
        self.assertIn(str(self.out), out, "message must say the report was committed")
        self.assertTrue(self.out.exists(), "the commit itself succeeded")
        self.assertEqual(
            list(self.tmp.glob(".out.json.*")), [], "nothing staged either"
        )

    def test_print_type_error_over_a_list_on_commit_fails_after_committing(self):
        """The shape measured in issue #393: `{devices[key]}` formats to
        TypeError at the post-commit `--print` site."""
        proc = self.commit(
            {"status": "clean", "devices": [1, 2]},
            "--skip-lint",
            "--print",
            "{devices[key]}",
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = proc.stdout + proc.stderr
        self.assertNotIn("Traceback", out)
        self.assertIn("FATAL: --print", out)
        self.assertTrue(self.out.exists(), "the commit itself succeeded")

    def test_status_subcommand_is_retired(self):
        """Issue #813: `commit` is the only subcommand. The read-only `status`
        form is gone -- a commit prints its own summary through `--print`, and
        an ad hoc query reads the committed JSON directly -- so the retired
        invocation is a usage error that names the rejected choice."""
        self.out.write_text(json.dumps({"status": "clean", "violation_count": 7}))
        proc = run(["status", str(self.out), "--print", "{status}"], check=False)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("invalid choice: 'status'", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_generate_sh_note_templates_render_committed_notes_byte_for_byte(self):
        """Issue #371 item 1's no-op oracle: each `--set-format` template in
        generate.sh, rendered against the committed report's own field
        values, reproduces the committed `_note` byte-for-byte -- templating
        the notes changed nothing in the artifacts, so re-minting them is
        not needed to prove the swap safe. Issue #744 keeps that true for
        the one shared template, with each call site's regeneration flag
        appended and its status-line label intact. The pre-#744 macro
        snapshot has one known difference in its count-field list."""
        text = (HERE / "generate.sh").read_text().replace("\\\n", "")
        templates = COMPACT_NOTE_TEMPLATE.findall(text)
        self.assertEqual(
            len(templates), 1, "generate.sh shares exactly one note template"
        )
        template = templates[0]
        self.assertIn(f" -- see {COMPACT_NOTE_COUNT_FIELDS} above);", template)
        writes = COMPACT_WRITE.findall(text)
        self.assertCountEqual(
            writes,
            [
                ("extract-array.json", "status: ", ""),
                ("extract-array-64x128.json", "extract-array-64x128: ", "--array64"),
                ("extract-macro.json", "extract-macro: ", "--macro"),
            ],
        )
        for report, _prefix, regen in writes:
            with self.subTest(report=report):
                snapshot = (HERE / report).read_text(encoding="utf-8")
                committed = json.loads(snapshot)
                note = template + (f" {regen}" if regen else "")
                expected = committed["_note"]
                if (
                    report == "extract-macro.json"
                    and hashlib.sha256(snapshot.encode("utf-8")).hexdigest()
                    == LEGACY_MACRO_SNAPSHOT_SHA256
                ):
                    expected = expected.replace(
                        "device_count/device_counts/net_count/pin_count",
                        COMPACT_NOTE_COUNT_FIELDS,
                        1,
                    )
                self.assertEqual(note.format(**committed), expected)

    def test_generate_sh_drc_writes_print_their_own_summary(self):
        """Issue #661: every DRC write in generate.sh prints its summary from
        the commit itself, so no DRC report needs a second process to read it
        back."""
        text = (HERE / "generate.sh").read_text().replace("\\\n", "")
        writes = DRC_WRITE_TEMPLATE.findall(text)
        self.assertCountEqual(
            [report for report, _ in writes],
            [
                "drc-$prefix.json",
                "drc-macro.json",
                "drc-array-64x128.json",
                "drc-bitcell.json",
                "drc-array.json",
                "drc-column-band.json",
                "drc-column-abut.json",
                "drc-native-column-$name.json",
                "drc-native-macro.json",
            ],
        )
        for report, rest in writes:
            with self.subTest(report=report):
                self.assertIn("--print", rest)

    def test_generate_sh_macro_native_note_renders_the_committed_note(self):
        """Issue #849: the native-deck macro report's `_note` is one template
        in generate.sh (MACRO_NATIVE_NOTE), written through `--set-format`
        so it cites the report's own counts. Rendered against the committed
        report, the template must reproduce the committed `_note` byte for
        byte: the note in the artifact is what the generator writes today,
        not a hand edit."""
        text = (HERE / "generate.sh").read_text().replace("\\\n", "")
        templates = MACRO_NATIVE_NOTE_TEMPLATE.findall(text)
        self.assertEqual(len(templates), 1, "generate.sh defines one macro-native note")
        self.assertIn(
            '--set-format "_note=$MACRO_NATIVE_NOTE"', text,
            "the native macro write hands commit_report the template, not a literal",
        )
        committed = json.loads(
            (HERE / "drc-native-macro.json").read_text(encoding="utf-8")
        )
        self.assertEqual(templates[0].format(**committed), committed["_note"])

    @unittest.skipUnless(importlib.util.find_spec("klayout"), "needs KLayout to read GDS")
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
        fixture = self.tmp / "macro.gds"
        layout.write(str(fixture))
        outside = check(fixture)
        self.assertEqual(outside.returncode, 0, outside.stderr)

        layout.cell("sram_64x64_half").insert(kdb.CellInstArray(marker.cell_index(), kdb.Trans()))
        layout.write(str(fixture))
        inside = check(fixture)
        self.assertNotEqual(inside.returncode, 0)
        self.assertIn("SramCore geometry on 108/5", inside.stderr)

    def test_generate_sh_never_calls_the_read_only_status_form(self):
        """Issue #661: generate.sh only ever runs `commit`; each summary is
        printed from its own write, never read back. The standalone `status`
        form that once served the read-back was retired in #813, so a call
        like this would now fail outright."""
        text = (HERE / "generate.sh").read_text()
        self.assertIsNone(STATUS_CALL.search(text), text)

    @unittest.skipUnless(HAVE_KLT, "needs klt (klayout-tools) on PATH")
    def test_lint_refuses_to_commit_a_leak(self):
        """A path outside $ROOT/$WORK survives the rewrite -> nothing committed."""
        proc = self.commit(
            {"status": "clean", "file": "/home/someone-else/elsewhere/top.gds"},
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("absolute host path", proc.stdout + proc.stderr)
        self.assertFalse(
            self.out.exists(), "a leaking report must never land on the committed one"
        )
        # ... and the leaking text itself is not echoed into the log
        self.assertNotIn("someone-else", proc.stdout + proc.stderr)
        # the staged temp file is cleaned up too
        self.assertEqual(list(self.out.parent.glob(".out.json.*")), [])

    @unittest.skipUnless(HAVE_KLT, "needs klt (klayout-tools) on PATH")
    def test_lint_findings_message_names_the_raw_input(self):
        """Issue #371 item 2: the FATAL message must point at a file that
        still exists after the process exits -- the raw input -- never at
        the `.staged` temp file the caller's `finally` just unlinked."""
        proc = self.commit(
            {"status": "clean", "file": "/home/someone-else/elsewhere/top.gds"},
            check=False,
        )
        out = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, out)
        self.assertIn(str(self.raw), out, "message must name the surviving raw input")
        self.assertNotIn(".staged", out, "message must not name the deleted temp file")
        # the suggested inspect command targets that same surviving file
        self.assertIn(f"klt env-provenance lint-envelope {self.raw}", out)
        # and the diagnostic keeps its good properties: field named, text not echoed
        self.assertIn("field(s):", out)
        self.assertNotIn("someone-else", out)

    def test_lint_klt_missing_message_names_the_raw_input(self):
        """Same rule on the `klt`-not-on-PATH exit path (no real klt needed)."""
        env = {k: v for k, v in os.environ.items() if k != "PATH"}
        env["PATH"] = "/nonexistent-klt-guard"
        proc = self.commit(
            {"status": "clean", "file": f"{self.work}/a.gds"}, check=False, env=env
        )
        out = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, out)
        self.assertIn("is required on PATH", out)
        self.assertIn(str(self.raw), out)
        self.assertNotIn(".staged", out)
        self.assertTrue(self.raw.exists(), "the named file must still exist")
        self.assertFalse(self.out.exists())

    def test_lint_unexpected_exit_message_names_the_raw_input(self):
        """Same rule on the unexpected-exit-code path, via a stub `klt`
        exiting 2 (expected: only 0 = clean or 3 = findings)."""
        stub = self.tmp / "bin"
        stub.mkdir()
        (stub / "klt").write_text("#!/bin/sh\nexit 2\n")
        (stub / "klt").chmod(0o755)
        env = {**os.environ, "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}"}
        proc = self.commit(
            {"status": "clean", "file": f"{self.work}/a.gds"}, check=False, env=env
        )
        out = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, out)
        self.assertIn("exited 2", out)
        self.assertIn(str(self.raw), out)
        self.assertNotIn(".staged", out)
        self.assertTrue(self.raw.exists(), "the named file must still exist")
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.out.parent.glob(".out.json.*")), [])

    @unittest.skipUnless(HAVE_KLT, "needs klt (klayout-tools) on PATH")
    def test_lint_passes_a_scrubbed_report(self):
        self.commit(
            {
                "status": "extracted",
                "netlist_path": f"{self.work}/bitcell.spice",
                "file": {"path": f"{self.root}/layout/bitcell/sram_bitcell_6t.gds"},
            }
        )
        got = json.loads(self.out.read_text())
        self.assertEqual(got["netlist_path"], "bitcell.spice")

    @unittest.skipUnless(HAVE_KLT, "needs klt (klayout-tools) on PATH")
    def test_allow_prefix_admits_a_machine_wide_install(self):
        self.commit(
            {"status": "clean", "pdk_root": "/opt/pdk/gf180mcuD/libs.tech"},
            "--allow-prefix",
            "/opt/pdk",
        )
        self.assertTrue(self.out.exists())


if __name__ == "__main__":
    unittest.main()
