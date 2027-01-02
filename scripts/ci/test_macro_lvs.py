#!/usr/bin/env python3
"""Check the macro LVS inputs against layout/reports/lvs-macro.json and
exercise refusals by changing one input or report field at a time.
The dispatch tests in scripts/ci/tests cover how lvs.sh calls the helpers.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from design.check_macro_pins import expected  # noqa: E402
from layout.macro import lvs_inputs, lvs_verdict  # noqa: E402

kdb = lvs_inputs.kdb
GDS = ROOT / "layout/macro/sram_256x32.gds"
MATCH = json.loads((ROOT / "layout/reports/lvs-macro.json").read_text())
CUT_SHA256 = "7993773a71fc44a0d6649364c90b72dbd46c01259f2e246effaa4a2f399b4c1a"  # after a macro change, rerun lvs.sh --cut
BITCELL = "sram_bitcell_6t"
PINS = {"BL": [[34, 10, 350, 2700]], "BLB": [[34, 10, 4110, 2700]], "WL": [[30, 10, 180, 1010]],
        "VDD": [[36, 10, 960, 2700]], "VSS": [[36, 10, 2230, 1350]]}
IN_CUT = (327000, -248000, 327010, -247990)  # inside the gap in the CLK stub


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class StubTest(unittest.TestCase):
    def test_committed_calls_and_named_end(self):
        source = lvs_inputs.NETLIST.read_text()
        stub = lvs_inputs.stub_reference(source)
        self.assertEqual(sum(s.startswith("X") and s.endswith(" sram_bitcell_6t") for s in stub.splitlines()), 8192)
        self.assertEqual(hashlib.sha256(stub.encode()).hexdigest(), MATCH["environment"]["reference_sha256"])
        head, directive, leaf = source.partition(".subckt bitcell_6t ")
        self.assertEqual(lvs_inputs.stub_reference(head + directive + leaf.replace(".ends\n", ".ends bitcell_6t\n", 1)), stub)

    def test_bad_block_or_wrapped_call(self):
        head = ".subckt bitcell_6t BL BLB WL VDD VSS\n"
        source = head + ".ends\n.subckt other A\n.ends\n"
        for bad in (source.replace(head, ""), source * 2, source.replace("BL BLB", "BLB BL"),
                    source.replace(head, head + "+ EXTRA\n"), source.replace(".ends\n", "", 1),
                    source.replace(head, head + "\n*.PININFO BL:B\n+ EXTRA\n"),
                    source + "Xcell a b c d e\n+ bitcell_6t\n",
                    # Here bitcell_6t is a node. Renaming it would move the wire to another net.
                    source + "Xrow bitcell_6t\n+ b row_path\n",
                    source + "Xrow a b c d e bitcell_6t\n+ g row_path\n",
                    source + "Xrow a b c d e bitcell_6t\n\n * note\n+ g row_path\n",
                    source + "Xrow a b c d bitcell_6t\n"):
            with self.subTest(bad), self.assertRaisesRegex(SystemExit, "cannot stub bitcell_6t"):
                lvs_inputs.stub_reference(bad)

    def test_missing_klayout(self):
        with mock.patch.object(lvs_inputs, "kdb", None), self.assertRaisesRegex(SystemExit, "klayout module"):
            lvs_inputs.main()


def draw(cell: str, layer: int, datatype: int, shape):
    """A change that adds one shape to a cell."""
    return lambda ly: ly.cell(cell).shapes(ly.layer(layer, datatype)).insert(shape)


def draw_below(cell: str, layer: int, box: tuple):
    """A change that adds one box in a new cell, rotated, under ``cell``."""
    def change(ly):
        turn = kdb.Trans(kdb.Trans.R90, 0, 0)
        child = ly.create_cell("stray")
        child.shapes(ly.layer(layer, 0)).insert(kdb.Box(*box).transformed(turn.inverted()))
        wrap = ly.create_cell("wrapper")
        wrap.insert(kdb.CellInstArray(child.cell_index(), turn))
        ly.cell(cell).insert(kdb.CellInstArray(wrap.cell_index(), kdb.Trans()))
    return change


def drop_text(name: str):
    def change(ly):
        for li in ly.layer_indexes():
            shapes = ly.top_cell().shapes(li)
            for shape in [s for s in shapes.each() if s.is_text() and s.text.string == name]:
                shapes.erase(shape)
    return change


@unittest.skipUnless(kdb, "klayout not installed")
class InputsTest(unittest.TestCase):
    def build(self, *argv: str, macro=None, bitcell=None, netlist=None) -> Path:
        """Run the script with one change to what it reads."""
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        out, read = Path(tmp).resolve() / "inputs", lvs_inputs.read

        def changed(path):
            ly = read(path)
            change = macro if path == lvs_inputs.MACRO_GDS else bitcell
            if change:
                change(ly)
            return ly

        source = out.parent / "netlist.spice"
        source.write_text((netlist or str)(lvs_inputs.NETLIST.read_text()))
        with mock.patch.object(lvs_inputs, "read", changed), mock.patch.object(lvs_inputs, "NETLIST", source), \
                mock.patch.object(sys, "argv", ["lvs_inputs.py", str(out), *argv]), redirect_stdout(io.StringIO()):
            self.assertEqual(lvs_inputs.main(), 0)
        return out

    def test_outputs(self):
        out = self.build("--cut-net", "CLK")
        ran_on = MATCH["environment"]
        self.assertEqual(sha256(out / "macro-with-stub.spice"), ran_on["reference_sha256"])
        self.assertEqual(sha256(GDS), ran_on["layout_sha256"])
        self.assertEqual(sha256(out / "macro-cut.gds"), CUT_SHA256)
        request = {
            "layout": {"file": str(GDS), "deck": "gf180mcu", "top": "sram_256x32", "top_cell_pins": True,
                       "declared_pins": sorted(expected()), "abstract_cells": [BITCELL],
                       "abstract_cell_pins": {BITCELL: PINS}},
            "reference": {"netlist": str(out / "macro-with-stub.spice"), "top": "sram_256x32", "form": "subckt-call"},
            "options": {"flatten_reference": [BITCELL], "derive_net_anchors": True,
                        "anchor_top_level_pins": True, "compare_timeout_s": 600},
        }
        self.assertEqual(json.loads((out / "lvs-macro-request.json").read_text()), request)
        request["layout"]["file"] = str(out / "macro-cut.gds")
        self.assertEqual(json.loads((out / "lvs-macro-cut-request.json").read_text()), request)
        plain = self.build(bitcell=draw(BITCELL, 34, 10, kdb.Text("other", kdb.Trans())))
        self.assertFalse((plain / "macro-cut.gds").exists())
        self.assertFalse((plain / "lvs-macro-cut-request.json").exists())

    def test_cut_boundary(self):
        def touching(ly):
            for layer in (35, 36, 38):
                draw_below("sram_256x32", layer, (327190, -248000, 327200, -247990))(ly)
        self.build("--cut-net", "CLK", macro=touching)
        with mock.patch.object(lvs_inputs, "CUT_OFFSET_UM", 20), self.assertRaisesRegex(SystemExit, "too short"):
            self.build("--cut-net", "CLK")

    def test_refusals(self):
        text, box = kdb.Text("CLK", kdb.Trans()), kdb.Box(*IN_CUT)
        area = (0, 0, 4460, 5400)
        for message, changes in (
            ("has no sram_bitcell_6t cell", {"macro": lambda ly: ly.rename_cell(ly.cell(BITCELL).cell_index(), "missing")}),
            ("database unit is 0.001 um, sram_bitcell_6t.gds has 0.002 um", {"bitcell": lambda ly: setattr(ly, "dbu", 0.002)}),
            ("differs from sram_bitcell_6t.gds on 34/0", {"macro": draw(BITCELL, 34, 0, box)}),
            ("differs from sram_bitcell_6t.gds on 34/10", {"macro": draw(BITCELL, 34, 10, box)}),
            # The black box hides transistor changes from the macro compare.
            ("differs from sram_bitcell_6t.gds on 5/0", {"macro": draw(BITCELL, 5, 0, kdb.Box(*area))}),
            ("differs from sram_bitcell_6t.gds on 55/0", {"macro": draw(BITCELL, 55, 0, kdb.Box(*area))}),
            ("differs from sram_bitcell_6t.gds on 55/0", {"macro": draw_below(BITCELL, 55, area)}),
            ("differs from sram_bitcell_6t.gds on 22/0", {"bitcell": draw(BITCELL, 22, 0, box)}),
            ("differs from sram_bitcell_6t.gds on 5/0", {"bitcell": draw(BITCELL, 5, 0, box)}),
            ("pin texts are ['BL', 'BLB', 'VDD', 'VSS']", {"bitcell": drop_text("WL")}),
            ("pin texts are ['BL', 'BL', 'BLB',", {"bitcell": draw(BITCELL, 34, 10, kdb.Text("BL", kdb.Trans()))}),
            ("109 ports differ from the macro's 110 labels", {"macro": draw("sram_256x32", 36, 10, text)}),
            ("109 ports differ from the macro's 109 labels: ['CEN']", {"netlist": lambda s: s.replace(" CEN ", " CLK ", 1)}),
            ("cannot stub bitcell_6t: 0", {"netlist": lambda s: s.replace(" BL BLB WL ", " BLB BL WL ")}),
            ("cannot stub bitcell_6t: 1", {"netlist": lambda s: s.replace(" bitcell_6t\n", "\n+ bitcell_6t\n", 1)}),
            ("layer 35/0 is drawn inside the cut", {"macro": draw("sram_256x32", 35, 0, box)}),
            ("layer 38/0 is drawn inside the cut", {"macro": draw_below("sram_256x32", 38, IN_CUT)}),
            ("layer 36/0 is drawn inside the cut", {"macro": draw_below("sram_256x32", 36, IN_CUT)}),
        ):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, re.escape(message)):
                self.build("--cut-net", "CLK", **changes)
        with self.assertRaisesRegex(SystemExit, "0 nope labels"):
            self.build("--cut-net", "nope")


ONCE = "klt extract: extract_layout started (0s total)\nklt extract: extract_layout finished in 12.5s\n"
REFUSED_CLK = {"category": "hints.rejected", "severity": "error", "details": {"anchored_top_level_pin": "CLK"}}


def cut_report() -> dict:
    """The fields of the cut compare's report that differ from the committed match."""
    report = copy.deepcopy(MATCH)
    report.update(status="mismatch", error_count=4, mismatches=[{**REFUSED_CLK, "details": None}, REFUSED_CLK],
                  category_error_counts={"net.unmatched": 1, "device.unmatched": 2, "hints.rejected": 1})
    report["counts"]["nets"]["layout"] = 1864
    return report


class VerdictTest(unittest.TestCase):
    def check(self, report: dict, wanted: str, progress: str = ONCE, gds=GDS, refused="CLK") -> str:
        target = {"gds": str(gds), "refused": None} if wanted == "match" else {"gds": None, "refused": refused}
        return lvs_verdict.check(report, progress, wanted, "label", devices=4476, pins=109, **target)

    def test_passes(self):
        self.assertEqual(self.check(MATCH, "match"), (
            "PASS: label: `status: match` -- devices 4476/4476, nets 1863/1863, pins 109/109, errors 0, 1754 net "
            f"pairs derived in 37 rounds (+109 pinned by name), layout sha256 {sha256(GDS)[:12]}"))
        self.assertEqual(self.check(cut_report(), "mismatch"), (
            "PASS: label: `status: mismatch` -- devices 4476/4476, nets 1864/1863, pins 109/109, errors 4, "
            "device.unmatched 2, hints.rejected 1, net.unmatched 1"))

    def test_refusals(self):
        for message, wanted, change in (
            ("want `match`", "match", lambda r: r.update(status="inconclusive")),
            ("want `mismatch`", "mismatch", lambda r: r.update(status="match")),
            ("devices 4000/4476 per side, want 4476", "match", lambda r: r["counts"]["devices"].update(layout=4000)),
            ("devices 9/9 per side", "mismatch", lambda r: r["counts"].update(devices={"layout": 9, "reference": 9})),
            ("pins 109/108 per side, want 109", "match", lambda r: r["counts"]["pins"].update(reference=108)),
            ("nets 1864/1863 per side, want equal", "match", lambda r: r["counts"]["nets"].update(layout=1864)),
            ("klt derived no net pairs", "match", lambda r: r.pop("derived_net_anchors")),
            ("klt derived no net pairs", "mismatch", lambda r: r["derived_net_anchors"].update(enabled=False)),
            ("klt derived no net pairs", "mismatch", lambda r: r["derived_net_anchors"].update(pair_count=0)),
            ("`status: match` with 4 error", "match", lambda r: r.update(error_count=4)),
            ("binds layout sha256 0000", "match", lambda r: r["environment"].update(layout_sha256="0000")),
            ("with no error entry", "mismatch", lambda r: r.update(error_count=0)),
            ("refused pin anchors [], want", "mismatch", lambda r: r.update(mismatches=[])),
            ("refused pin anchors ['CLK', 'CLK'], want", "mismatch", lambda r: r["mismatches"].append(REFUSED_CLK)),
            ("refused pin anchors [], want", "mismatch", lambda r: r.update(mismatches=[
                {**REFUSED_CLK, "details": {"anchored_derived_net": "n1"}}])),
            ("refused pin anchors ['CLK', 'VDD'], want", "mismatch", lambda r: r["mismatches"].append(
                {**REFUSED_CLK, "details": {"anchored_top_level_pin": "VDD"}})),
        ):
            report = copy.deepcopy(MATCH) if wanted == "match" else cut_report()
            change(report)
            with self.subTest(message, wanted=wanted), self.assertRaisesRegex(lvs_verdict.Fail, re.escape(message)):
                self.check(report, wanted)
        for wanted, report in (("match", MATCH), ("mismatch", cut_report())):
            for count, progress in ((0, "klt lvs: compare started\n"), (2, ONCE * 2)):
                with self.subTest(wanted, count=count), self.assertRaisesRegex(lvs_verdict.Fail, f"{count} layout extr"):
                    self.check(report, wanted, progress)
        with self.assertRaisesRegex(lvs_verdict.Fail, r"refused pin anchors \['CLK'\], want exactly \['CEN'\]"):
            self.check(cut_report(), "mismatch", refused="CEN")
        with self.assertRaisesRegex(lvs_verdict.Fail, "binds layout sha256"):
            self.check(MATCH, "match", gds=ROOT / "README.md")

    def test_command(self):
        """lvs.sh runs under `set -e`, so the exit code is the verdict."""
        with tempfile.TemporaryDirectory() as tmp:
            raw, log = Path(tmp, "raw.json"), Path(tmp, "progress.log")
            log.write_text(ONCE)
            for report, wanted, option in ((MATCH, "match", ("--gds", GDS)), (cut_report(), "mismatch", ("--refused", "CLK"))):
                raw.write_text(json.dumps(report))
                for devices, code, line in ((4476, 0, "PASS: label: "), (4475, 1, "FAIL: label: devices ")):
                    with self.subTest(wanted, devices=devices):
                        run = subprocess.run(
                            [sys.executable, lvs_verdict.__file__, raw, log, wanted, "label", *option,
                             "--devices", str(devices), "--pins", "109"], capture_output=True, text=True)
                        self.assertEqual(run.returncode, code, run.stderr)
                        self.assertTrue((run.stderr if code else run.stdout).startswith(line))


if __name__ == "__main__":
    unittest.main()
