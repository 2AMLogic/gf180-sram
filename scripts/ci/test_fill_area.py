#!/usr/bin/env python3
"""Tests for the fill-area measurement ``layout/reports/fill_area.py`` (issue #861).

The measurement subtracts from the macro's bounding box the regions the pinned
PDK's fill scripts keep clear. Pinned here on a fixture small enough to compute
by hand -- 100 x 100 um, four full-height 10 um stripes -- with no PDK and no
klt (skipped when klayout is absent):

* drawn coverage counts a layer's dummy shapes beside its drawn ones; the
  keep-outs read drawn shapes only;
* ``same_layer`` clears only the layer's own shapes grown by the fill script's
  same-layer spacing, clipped to the frame;
* ``pdk_fill_script`` also clears what the script's other terms clear: for a
  metal the metals below and above it, for COMP and Poly2 the layers and
  markers the script names, a well as a ring of the script's width and not as
  the whole well;
* a layer the layout does not draw leaves the whole frame eligible, less its
  neighbours' keep-outs;
* the layers drawn and those of the fill scripts' marker layers that are drawn
  are listed;
* ``--output`` then ``--check`` passes on an unchanged GDS and fails, naming
  both hashes, once a shape is added; nothing written names the host;
* the committed ``layout/reports/fill-area-macro.json`` matches a fresh
  measurement of the committed macro GDS and binds that file's sha256;
* with the pinned PDK installed, every spacing the measurement assumes is the
  value the pinned fill script itself sets (skipped without the PDK).

Run: python3 scripts/ci/test_fill_area.py   (or via `npm test`)
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None
DOCUMENTED_LAUNCHER = [
    "uv", "run", "--with", "klayout==0.30.12", "python3", "layout/reports/fill_area.py",
]

if HAS_KLAYOUT:  # layout/reports/fill_area.py imports klayout.db at module level
    import klayout.db as kdb  # noqa: E402

    from layout.common import load_module  # noqa: E402

    fill_area = load_module("_fill_area_test", "layout/reports/fill_area.py")

    TOP = "fixture"
    COMMITTED = os.path.join(ROOT, "layout", "reports", "fill-area-macro.json")
    COMMITTED_GDS = os.path.join(ROOT, "layout", "macro", "sram_256x32.gds")
    COMP, COMP_DUMMY, POLY2, METAL1, METAL2 = (22, 0), (22, 4), (30, 0), (34, 0), (36, 0)
    NWELL, BORDER, PMNDMY = (21, 0), (63, 0), (152, 5)
    # dbu 1 nm. A border box fixes the 100 x 100 um frame; every stripe spans
    # its full height, so every keep-out is a vertical band and no two bands
    # meet.
    FRAME = kdb.Box(0, 0, 100000, 100000)
    FRAME_UM2 = 10000.0

    def stripe(x: int) -> kdb.Box:
        """A 10 um wide stripe spanning the frame's full height, at x dbu."""
        return kdb.Box(x, 0, x + 10000, 100000)

    def fixture_gds(path: str, extra: dict | None = None) -> str:
        """Write the fixture to ``path``; ``extra`` maps a layer to boxes
        added beside the four stripes. Returns ``path``."""
        ly = kdb.Layout()
        ly.dbu = 0.001
        top = ly.create_cell(TOP)
        top.shapes(ly.layer(*BORDER)).insert(FRAME)
        for layer, box in ((COMP, stripe(10000)), (POLY2, stripe(30000)),
                           (METAL1, stripe(60000)), (NWELL, stripe(90000))):
            top.shapes(ly.layer(*layer)).insert(box)
        for layer, boxes in (extra or {}).items():
            for box in boxes:
                top.shapes(ly.layer(*layer)).insert(box)
        ly.write(path)
        return path

    def layer_of(doc: dict, name: str) -> dict:
        return next(entry for entry in doc["layers"] if entry["name"] == name)

    def run_main(*argv: str) -> tuple[int, str, str]:
        """``fill_area.main(argv)``'s exit status, stdout and stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = fill_area.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def sha256(path: str) -> str:
        return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()

    # Hand-computed, um^2 (``fixture``): area, then eligible area under the
    # same-layer spacing alone and under the fill script's every keep-out.
    NWELL_RINGS = {1.3: 11.3 * 100 - 7.4 * 97.4, 1.0: 11.0 * 100 - 8.0 * 98.0}
    EXPECTED = {
        # name: drawn area, same-layer eligible, fill-script eligible
        "COMP": (1000.0, 10000.0 - 17.0 * 100,
                 10000.0 - 17.0 * 100 - 13.0 * 100 - NWELL_RINGS[1.3]),
        "Poly2": (1000.0, 10000.0 - 20.0 * 100,
                  10000.0 - 16.4 * 100 - 20.0 * 100 - NWELL_RINGS[1.0] - 14.0 * 100),
        "Metal1": (1000.0, 10000.0 - 14.0 * 100, 10000.0 - 14.0 * 100 - 14.0 * 100),
        "Metal2": (0.0, 10000.0, 10000.0 - 14.0 * 100),
        "Metal3": (0.0, 10000.0, 10000.0),
        "Metal4": (0.0, 10000.0, 10000.0),
        "Metal5": (0.0, 10000.0, 10000.0),
    }


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (layout/reports/fill_area.py imports it)")
class FillArea(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.gds = str(self.tmp / "fixture.gds")
        self.report = str(self.tmp / "fill-area.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_drawn_coverage_and_both_eligible_areas_on_the_fixture(self):
        doc = fill_area.measure(fixture_gds(self.gds), TOP)
        self.assertEqual(doc["area_um2"], FRAME_UM2)
        self.assertEqual(doc["bbox_um"], {"left": 0.0, "bottom": 0.0, "right": 100.0, "top": 100.0})
        self.assertEqual([entry["name"] for entry in doc["layers"]], list(EXPECTED))
        for name, (drawn, same, pdk) in EXPECTED.items():
            with self.subTest(layer=name):
                entry = layer_of(doc, name)
                self.assertEqual(entry["drawn_area_um2"], round(drawn, 2))
                self.assertEqual(entry["dummy_area_um2"], 0.0)
                self.assertEqual(entry["density_percent"], round(drawn / FRAME_UM2 * 100, 4))
                self.assertEqual(entry["eligible"]["same_layer"]["area_um2"], round(same, 2))
                self.assertEqual(entry["eligible"]["pdk_fill_script"]["area_um2"], round(pdk, 2))
                self.assertEqual(entry["eligible"]["same_layer"]["percent"], round(same / FRAME_UM2 * 100, 4))

    def test_dummy_shapes_count_toward_coverage_but_no_keep_out(self):
        corner = kdb.Box(0, 0, 10000, 10000)                     # 100 um^2, apart from the COMP stripe
        doc = fill_area.measure(fixture_gds(self.gds, {COMP_DUMMY: [corner]}), TOP)
        entry = layer_of(doc, "COMP")
        self.assertEqual(entry["drawn_area_um2"], 1100.0)
        self.assertEqual(entry["dummy_area_um2"], 100.0)
        self.assertEqual(entry["eligible"]["same_layer"]["area_um2"],
                         layer_of(fill_area.measure(fixture_gds(self.gds), TOP), "COMP")
                         ["eligible"]["same_layer"]["area_um2"])

    def test_density_uses_the_unrounded_union_of_overlapping_shapes(self):
        ly = kdb.Layout()
        ly.dbu = 0.001
        top = ly.create_cell(TOP)
        top.shapes(ly.layer(*BORDER)).insert(kdb.Box(0, 0, 1234, 1000))
        for spec in fill_area.LAYERS:
            top.shapes(ly.layer(*spec.drawn)).insert(kdb.Box(0, 0, 400, 1000))
            top.shapes(ly.layer(*spec.dummy)).insert(kdb.Box(300, 0, 501, 1000))
        ly.write(self.gds)

        doc = fill_area.measure(self.gds, TOP)
        self.assertEqual(doc["area_um2"], 1.23)
        for entry in doc["layers"]:
            with self.subTest(layer=entry["name"]):
                self.assertEqual(entry["drawn_area_um2"], 0.50)
                self.assertEqual(entry["dummy_area_um2"], 0.20)
                self.assertEqual(entry["density_percent"], round(501 / 1234 * 100, 4))

    def test_a_marker_layer_is_listed_among_the_layers_drawn(self):
        doc = fill_area.measure(fixture_gds(self.gds), TOP)
        self.assertEqual(doc["marker_layers_drawn"], [])     # the Nwell stripe is a circuit layer
        self.assertEqual(doc["layers_drawn"], ["21/0", "22/0", "30/0", "34/0", "63/0"])
        doc = fill_area.measure(fixture_gds(self.gds, {PMNDMY: [kdb.Box(0, 0, 1000, 1000)]}), TOP)
        self.assertEqual(doc["marker_layers_drawn"], ["152/5"])
        self.assertIn("152/5", doc["layers_drawn"])

    def test_layers_drawn_only_lists_the_selected_hierarchy(self):
        ly = kdb.Layout()
        ly.read(fixture_gds(self.gds))
        child = ly.create_cell("child")
        child.shapes(ly.layer(*METAL2)).insert(FRAME)
        ly.cell(TOP).insert(kdb.CellInstArray(child.cell_index(), kdb.Trans()))
        other = ly.create_cell("other_top")
        other.shapes(ly.layer(*PMNDMY)).insert(FRAME)
        ly.write(self.gds)

        doc = fill_area.measure(self.gds, TOP)
        self.assertIn("36/0", doc["layers_drawn"])
        self.assertNotIn("152/5", doc["layers_drawn"])
        self.assertEqual(doc["marker_layers_drawn"], [])

    def test_the_top_cell_is_named_and_must_exist(self):
        with self.assertRaises(SystemExit) as caught:
            fill_area.measure(fixture_gds(self.gds), "absent")
        self.assertIn("absent", str(caught.exception))

    def test_check_passes_on_an_unchanged_gds_and_fails_naming_both_hashes(self):
        fixture_gds(self.gds)
        self.assertEqual(run_main("--output", self.report, "--top", TOP, self.gds)[0], 0)
        committed = Path(self.report).read_text()
        doc = json.loads(committed)
        self.assertEqual(doc["file"]["path"], "<scratch>/fixture.gds")
        self.assertEqual(doc["provenance"]["input"]["content_hash"], sha256(self.gds))
        self.assertNotIn(str(self.tmp), committed)                # no host path is written
        self.assertEqual(run_main("--check", self.report, "--top", TOP, self.gds)[0], 0)

        Path(self.gds).unlink()
        fixture_gds(self.gds, {METAL2: [kdb.Box(0, 0, 10000, 10000)]})
        code, _, err = run_main("--check", self.report, "--top", TOP, self.gds)
        self.assertEqual(code, 1)
        self.assertIn("stale", err)
        self.assertIn(json.loads(committed)["provenance"]["input"]["content_hash"], err)
        self.assertIn(sha256(self.gds), err)
        command = shlex.split(err.splitlines()[-1])
        self.assertEqual(command[:len(DOCUMENTED_LAUNCHER)], DOCUMENTED_LAUNCHER)
        self.assertIn(f"--output={self.report}", command)

    @unittest.skipUnless(shutil.which("uv"), "uv is required to replay the documented command")
    def test_printed_repair_command_regenerates_the_checked_report(self):
        # Keep the caller's Python free of KLayout even if the test runner has it.
        parent = self.tmp / "parent-python"
        venv.create(parent, with_pip=False)
        env = os.environ | {
            "VIRTUAL_ENV": str(parent),
            "PATH": f"{parent / 'bin'}{os.pathsep}{os.environ['PATH']}",
        }
        env.pop("PYTHONPATH", None)
        gds = fixture_gds(str(self.tmp / "fixture layout.gds"))
        report = self.tmp / "cell's report.json"
        other = self.tmp / "other.json"
        checkout_tmp = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT))
        macro_report = Path(checkout_tmp) / report.name
        fixture_args = ["--top", TOP, gds]
        fixture_repair = [f"--top={TOP}", f"--output={report}", "--", gds]
        macro_repair = [
            f"--top={fill_area.TOP}", f"--output={macro_report.relative_to(ROOT)}",
            "--", fill_area.GDS,
        ]
        cases = [
            (report, ["--check", str(report), *fixture_args], fixture_repair),
            (report, [f"--check={report}", *fixture_args], fixture_repair),
            (report, ["--chec", str(report), *fixture_args], fixture_repair),
            (macro_report, ["--check", str(macro_report)], macro_repair),
        ]
        for target, check_args, repair_args in cases:
            with self.subTest(check_args=check_args):
                target.unlink(missing_ok=True)
                args = [*DOCUMENTED_LAUNCHER, *check_args, "--output", str(other)]
                checked = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True)
                self.assertEqual(checked.returncode, 1, checked.stderr)
                self.assertIn("Measure it again", checked.stderr)
                command = checked.stderr.splitlines()[-1]
                self.assertEqual(shlex.split(command), [*DOCUMENTED_LAUNCHER, *repair_args])
                replay = subprocess.run(["/bin/sh", "-c", command], cwd=ROOT, env=env,
                                        capture_output=True, text=True)
                self.assertEqual(replay.returncode, 0, replay.stderr)
                rechecked = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True)
                self.assertEqual(rechecked.returncode, 0, rechecked.stderr)
                self.assertFalse(other.exists())

    def test_stdout_and_output_file_carry_the_same_document(self):
        fixture_gds(self.gds)
        code, out, _ = run_main("--top", TOP, self.gds)
        self.assertEqual(code, 0)
        run_main("--output", self.report, "--top", TOP, self.gds)
        self.assertEqual(out, Path(self.report).read_text())
        self.assertTrue(out.endswith("}\n"))

    def test_the_committed_report_is_fresh_and_binds_the_committed_gds(self):
        code, out, err = run_main("--check", COMMITTED)
        self.assertEqual(code, 0, err)
        self.assertIn("matches", out)
        doc = json.loads(Path(COMMITTED).read_text())
        self.assertEqual(doc["file"]["path"], "layout/macro/sram_256x32.gds")
        self.assertEqual(doc["provenance"]["input"]["content_hash"], sha256(COMMITTED_GDS))
        self.assertEqual(doc["marker_layers_drawn"], [])
        for entry in doc["layers"]:
            with self.subTest(layer=entry["name"]):
                frame = doc["area_um2"]
                drawn = entry["drawn_area_um2"]
                for mode in ("same_layer", "pdk_fill_script"):
                    self.assertLessEqual(entry["eligible"][mode]["area_um2"], frame + 0.01)
                self.assertLessEqual(drawn + entry["eligible"]["same_layer"]["area_um2"], frame + 0.01)
                self.assertLessEqual(entry["eligible"]["pdk_fill_script"]["area_um2"],
                                     entry["eligible"]["same_layer"]["area_um2"] + 0.01)

    def test_every_assumed_spacing_is_the_pinned_pdk_fill_scripts_own(self):
        scripts = pinned_pdk_scripts()
        if scripts is None:
            self.skipTest("pinned gf180mcuD not installed (sim/lib/pdk_env.sh)")
        values = {name: fill_script_values(scripts / name) for name in fill_area.KEEP_OUTS}
        for script, terms in fill_area.KEEP_OUTS.items():
            for term in terms:
                with self.subTest(script=script, var=term.var):
                    self.assertIn(term.var, values[script])
                    self.assertEqual(term.um, values[script][term.var])
        self.assertEqual(fill_area.COMP20_UM, values["fill_comp.rb"]["um10"])
        self.assertEqual(fill_area.COMP20_UM, values["fill_poly2.rb"]["um10"])
        self.assertEqual(fill_area.SCRIBE_UM, values["fill_comp.rb"]["space_to_scribe_line"])


def pinned_pdk_scripts() -> Path | None:
    """The pinned install's ``libs.tech/klayout/tech/scripts`` directory, or
    ``None`` when ``sim/lib/pdk_env.sh`` resolves no install at the pin."""
    proc = subprocess.run(
        ["bash", "-c", 'source sim/lib/pdk_env.sh && printf "%s\\n" "$GF180_VARIANT_DIR"'],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return Path(proc.stdout.strip()) / "libs.tech" / "klayout" / "tech" / "scripts"


def fill_script_values(path: Path) -> dict[str, float]:
    """``{variable: um}`` from a fill script's ``tp.var("name", N / $ly.dbu)`` lines."""
    text = path.read_text(encoding="utf-8")
    return {name: float(value) for name, value in re.findall(
        r'tp\.var\("(\w+)",\s*([0-9.]+)\s*/\s*\$ly\.dbu\)', text)}


if __name__ == "__main__":
    unittest.main(verbosity=2)
