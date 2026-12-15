#!/usr/bin/env python3
"""Tests for the macro LVS helpers (issues #247, #665).

``layout/macro/lvs_inputs.py`` prepares the inputs of the macro compare and
``layout/macro/lvs_verdict.py`` reads its report; both are pinned here with
no PDK, no klt and no klayout, on inputs small enough to read:

* the committed macro netlist's stub substitution (8,192 calls, every other
  byte kept);
* the pin declarations the request makes for the abstracted bitcell, from
  the ``(name, layer, datatype, x, y)`` texts of the standalone leaf;
* the request shape: the committed GDS compared as it is, the stub kept, the
  nets paired by klt itself under the pin anchors, no ``hints`` -- and two
  requests differing only in their layout path;
* the verdict: a ``match`` must bind the committed GDS by sha256, compare the
  whole periphery, rest on derived pairs and extract once; a ``mismatch``
  must refuse exactly the cut pin's anchor; each is refused on the report
  that lacks it.

Run: python3 scripts/ci/test_macro_lvs.py   (or via `npm run test`)
"""
from __future__ import annotations

import copy
import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

inputs = common.load_module("_lvs_inputs", "layout/macro/lvs_inputs.py")
verdict = common.load_module("_lvs_verdict", "layout/macro/lvs_verdict.py")

NETLIST = os.path.join(ROOT, "design", "netlist", "sram_256x32.spice")
GDS = os.path.join(ROOT, "layout", "macro", "sram_256x32.gds")
LEAF_PINS = [("BL", 34, 10, 350, 2700), ("BLB", 34, 10, 4110, 2700), ("WL", 30, 10, 180, 1010),
             ("VDD", 36, 10, 960, 2700), ("VSS", 36, 10, 2230, 1350)]
PROGRESS = "klt extract: extract_layout started (0s total)\nklt extract: extract_layout finished in 12.5s (13s total)\n"


# A report with the shape klt 0.10.1.dev779 writes for the two requests, at
# the counts the full-size compares gave; `mismatches` is the one difference.
def report(status: str) -> dict:
    errors = status == "mismatch"
    return {
        "status": status,
        "error_count": 4 if errors else 0,
        "category_error_counts": {"device.unmatched": 2, "hints.rejected": 1, "net.unmatched": 1}
        if errors else {},
        "counts": {"devices": {"layout": 4476, "reference": 4476, "matched": 4474 if errors else 4476},
                   "nets": {"layout": 1864 if errors else 1863, "reference": 1863},
                   "pins": {"layout": 109, "reference": 109}},
        "environment": {"layout_sha256": "0" * 64, "reference_sha256": "1" * 64},
        "derived_net_anchors": {"enabled": True, "method": "connectivity_refinement",
                                "pair_count": 1754, "skipped_occupied_count": 109 if not errors else 108,
                                "rounds": 37},
        "mismatches": [{"category": "hints.rejected", "severity": "error", "details": None},
                       {"category": "hints.rejected", "severity": "error",
                        "details": {"anchored_top_level_pin": "CLK"}}] if errors else [],
    }


class TestPinDeclarations(unittest.TestCase):
    def test_the_leaf_texts_become_the_abstract_cell_pins(self):
        self.assertEqual(inputs.pin_declarations(LEAF_PINS),
                         {"sram_bitcell_6t": {"BL": [[34, 10, 350, 2700]],
                                              "BLB": [[34, 10, 4110, 2700]],
                                              "WL": [[30, 10, 180, 1010]],
                                              "VDD": [[36, 10, 960, 2700]],
                                              "VSS": [[36, 10, 2230, 1350]]}})


class TestStubReference(unittest.TestCase):
    SMALL = ("* head\n"
             ".subckt top a b\n"
             "Xc1 a b leaf\n"
             "Xc2 a\n"
             "+ b leaf\n"
             "Xk a b keep W=1u\n"
             "M1 a b vdd vss nfet\n"
             ".ends\n"
             ".SUBCKT LEAF a b\n"
             "XM a b vdd vss nfet W='2 * 3u'\n"
             "*.PININFO a:I b:B\n"
             ".ends leaf\n"
             "* tail\n")

    def stub(self, text: str, ports=("a", "b")):
        old = inputs.LEAF_SUBCKT, inputs.LEAF_CELL, inputs.LEAF_PORTS
        inputs.LEAF_SUBCKT, inputs.LEAF_CELL, inputs.LEAF_PORTS = "leaf", "gdsleaf", ports
        try:
            return inputs.stub_reference(text)
        finally:
            inputs.LEAF_SUBCKT, inputs.LEAF_CELL, inputs.LEAF_PORTS = old

    def test_the_leaf_block_and_its_calls_are_rewritten_nothing_else(self):
        text, calls = self.stub(self.SMALL)
        self.assertEqual(calls, 2)
        self.assertEqual(text, "* head\n"
                                ".subckt top a b\n"
                                "Xc1 a b gdsleaf\n"
                                "Xc2 a\n"
                                "+ b gdsleaf\n"
                                "Xk a b keep W=1u\n"
                                "M1 a b vdd vss nfet\n"
                                ".ends\n"
                                ".subckt gdsleaf a b\n"
                                ".ends gdsleaf\n"
                                "* tail\n")

    def test_a_missing_leaf_fails(self):
        with self.assertRaisesRegex(SystemExit,
                                    "FAIL: replaced 0 .subckt leaf blocks, want exactly 1"):
            self.stub(".subckt top a\n.ends\n")

    def test_a_leaf_with_other_ports_fails(self):
        with self.assertRaisesRegex(SystemExit, r"FAIL: .subckt leaf has ports \['a', 'b', 'c'\], "
                                                r"want \['a', 'b'\]"):
            self.stub(".SUBCKT leaf a b c\n.ends\n")

    def test_the_committed_netlist_keeps_every_other_byte(self):
        original = Path(NETLIST).read_text()
        text, calls = inputs.stub_reference(original)
        self.assertEqual(calls, 8192)
        head, _, rest = original.partition(".subckt bitcell_6t BL BLB WL VDD VSS\n")
        block, _, after = rest.partition(".ends\n")
        self.assertTrue(head and block and after)
        self.assertEqual(text, head.replace(" bitcell_6t\n", " sram_bitcell_6t\n")
                         + ".subckt sram_bitcell_6t BL BLB WL VDD VSS\n"
                         + ".ends sram_bitcell_6t\n" + after)
        self.assertNotIn(" bitcell_6t\n", text)
        self.assertEqual(sum(line.startswith("X") and line.endswith(" sram_bitcell_6t")
                             for line in text.splitlines()), 8192)


class TestRequest(unittest.TestCase):
    def req(self, gds: str, **override) -> dict:
        args = {"gds": gds, "stub": "stub.spice", "ports": ["B[1]", "A[0]", "VDD"],
                "cell_pins": inputs.pin_declarations(LEAF_PINS)}
        return inputs.request(**{**args, **override})

    def test_request_shape(self):
        self.assertEqual(self.req("scratch.gds"), {
            "layout": {"file": os.path.abspath("scratch.gds"), "deck": "gf180mcu",
                       "top": "sram_256x32",
                       "top_cell_pins": True, "declared_pins": ["A[0]", "B[1]", "VDD"],
                       "abstract_cells": ["sram_bitcell_6t"],
                       "abstract_cell_pins": inputs.pin_declarations(LEAF_PINS)},
            "reference": {"netlist": os.path.abspath("stub.spice"), "top": "sram_256x32",
                          "form": "subckt-call"},
            "options": {"flatten_reference": ["sram_bitcell_6t"], "derive_net_anchors": True,
                        "anchor_top_level_pins": True, "compare_timeout_s": 600},
        })
        # no hints: the pairs are klt's to derive inside the compare
        self.assertNotIn("hints", self.req("scratch.gds"))

    def test_two_requests_differ_only_in_their_layout_path(self):
        intact, cut = self.req("macro.gds"), self.req("macro-cut.gds")
        self.assertEqual([k for k in intact if intact[k] != cut[k]], ["layout"])
        layout = intact["layout"]
        self.assertEqual({k for k in layout if layout[k] != cut["layout"][k]}, {"file"})



class TestVerdict(unittest.TestCase):
    def check(self, rep: dict, wanted: str, progress: str = PROGRESS, **kw) -> str:
        kw.setdefault("gds", GDS if wanted == "match" else None)
        kw.setdefault("refused", "CLK" if wanted == "mismatch" else None)
        kw.setdefault("devices", 4476)
        kw.setdefault("pins", 109)
        return verdict.check(rep, progress, wanted, "label", **kw)

    def bound(self, rep: dict) -> dict:
        rep["environment"]["layout_sha256"] = verdict.hashlib.sha256(
            Path(GDS).read_bytes()).hexdigest()
        return rep

    def test_each_verdict_passes_on_its_report(self):
        self.assertIn("`status: match` -- devices 4476/4476, nets 1863/1863, pins 109/109, errors 0, "
                      "1754 net pairs derived in 37 rounds (+109 pinned by name)",
                      self.check(self.bound(report("match")), "match"))
        self.assertIn("`status: mismatch` -- devices 4476/4476, nets 1864/1863, pins 109/109, "
                      "errors 4, device.unmatched 2, hints.rejected 1, net.unmatched 1",
                      self.check(report("mismatch"), "mismatch"))

    def test_the_other_status_is_refused(self):
        for rep, wanted in ((self.bound(report("match")), "mismatch"), (report("mismatch"), "match")):
            with self.subTest(wanted=wanted), self.assertRaisesRegex(verdict.Fail, "want `"):
                self.check(rep, wanted)

    def test_a_match_must_bind_the_committed_gds(self):
        with self.assertRaisesRegex(verdict.Fail, "the report binds layout sha256 0{64}"):
            self.check(report("match"), "match")
        with self.assertRaisesRegex(verdict.Fail, "binds layout sha256"):
            self.check(self.bound(report("match")), "match", gds=NETLIST)

    def test_a_match_must_compare_the_whole_periphery_and_derive_its_pairs(self):
        small = self.bound(report("match"))
        small["counts"]["devices"]["layout"] = 4000
        with self.assertRaisesRegex(verdict.Fail, "devices 4000/4476 per side, want 4476"):
            self.check(small, "match")
        thin = self.bound(report("match"))
        thin["counts"]["pins"]["reference"] = 108
        with self.assertRaisesRegex(verdict.Fail, r"pins 109/108 per side, want 109"):
            self.check(thin, "match")
        unhinted = self.bound(report("match"))
        del unhinted["derived_net_anchors"]
        with self.assertRaisesRegex(verdict.Fail, "klt derived no net pairs"):
            self.check(unhinted, "match")
        with self.assertRaisesRegex(verdict.Fail, "`status: match` with 4 error"):
            self.check({**self.bound(report("match")), "error_count": 4,
                        "category_error_counts": {"net.unmatched": 4}}, "match")

    def test_a_mismatch_must_refuse_exactly_the_cut_pin(self):
        self.check(report("mismatch"), "mismatch")           # a details-null hints.rejected is no pin anchor
        with self.assertRaisesRegex(verdict.Fail, r"refused pin anchors \['CLK'\], want exactly \['CEN'\]"):
            self.check(report("mismatch"), "mismatch", refused="CEN")
        twice = copy.deepcopy(report("mismatch"))
        twice["mismatches"][0]["details"] = {"anchored_top_level_pin": "CLK"}
        with self.assertRaisesRegex(verdict.Fail, r"refused pin anchors \['CLK', 'CLK'\], want"):
            self.check(twice, "mismatch")
        silent = copy.deepcopy(report("mismatch"))
        silent["mismatches"] = []
        with self.assertRaisesRegex(verdict.Fail, r"refused pin anchors \[\], want exactly \['CLK'\]"):
            self.check(silent, "mismatch")
        with self.assertRaisesRegex(verdict.Fail, "`status: mismatch` with no error entry"):
            self.check({**report("mismatch"), "error_count": 0, "mismatches": [
                {"category": "hints.rejected", "severity": "warning",
                 "details": {"anchored_top_level_pin": "CLK"}}]}, "mismatch")

    def test_a_cut_must_rest_on_derived_pairs_too(self):
        for mutate in (lambda r: r.pop("derived_net_anchors"),
                       lambda r: r["derived_net_anchors"].update(enabled=False),
                       lambda r: r["derived_net_anchors"].update(pair_count=0)):
            rep = copy.deepcopy(report("mismatch"))
            mutate(rep)
            with self.assertRaisesRegex(verdict.Fail, "klt derived no net pairs"):
                self.check(rep, "mismatch", refused="CLK")

    def test_a_mixed_rejection_is_counted_not_a_keyerror(self):
        mixed = copy.deepcopy(report("mismatch"))
        mixed["mismatches"] += [
            {"category": "hints.rejected", "severity": "error",
             "details": {"anchored_derived_net": "n1"}},
            {"category": "hints.rejected", "severity": "error",
             "details": {"anchored_top_level_pin": "VDD"}},
            {"category": "hints.rejected", "severity": "error",
             "details": {"anchored_top_level_pin": "VSS"}}]
        with self.assertRaisesRegex(verdict.Fail,
                                    r"refused pin anchors \['CLK', 'VDD', 'VSS'\], want exactly"):
            self.check(mixed, "mismatch", refused="CLK")

    def test_each_verdict_costs_exactly_one_extraction(self):
        for rep, wanted in ((self.bound(report("match")), "match"), (report("mismatch"), "mismatch")):
            with self.subTest(wanted=wanted), self.assertRaisesRegex(verdict.Fail, "layout extractions, want exactly 1"):
                self.check(rep, wanted, progress=PROGRESS * 2)
            with self.subTest(wanted=wanted), self.assertRaisesRegex(verdict.Fail, "0 layout extractions"):
                self.check(rep, wanted, progress="klt lvs: compare started\n")


class TestScript(unittest.TestCase):
    """lvs.sh runs the two consumers' compares at the pinned revision, once each."""

    def test_the_compare_runs_through_uvx_at_the_pinned_revision(self):
        script = "\n".join(line for line in (Path(ROOT) / "layout" / "macro" / "lvs.sh")
                          .read_text().splitlines() if not line.startswith("#"))
        revision = (Path(ROOT) / "layout" / "macro" / "klt-revision").read_text().strip()
        self.assertRegex(revision, r"^[0-9a-f]{40}$")
        self.assertIn('KLT=(uvx --from "git+https://github.com/2AMLogic/klayout-tools@$(cat '
                      '"$MACRO_DIR/klt-revision")"', script)
        self.assertEqual(script.count('"${KLT[@]}" lvs '), 2)       # intact and cut, once each
        self.assertNotIn("klt extract", script)                      # no standalone extraction
        self.assertNotIn("same_nets", script)                        # no caller-stated pairs
        # the shared T1 pin is not what the macro LVS selects
        self.assertNotIn("signoff/klt-version", script)

    @unittest.skipIf(inputs.kdb is not None, "klayout is importable here, so main() would run")
    def test_main_refuses_without_klayout_which_only_the_pure_parts_need(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as ctx:
            inputs.main()
        self.assertEqual(str(ctx.exception), "FAIL: the klayout module is needed "
                                              "(uv run --with klayout python3 ...)")


if __name__ == "__main__":
    unittest.main()
