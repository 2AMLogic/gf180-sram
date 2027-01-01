#!/usr/bin/env python3
"""Tests for views/route/check_route.py and views/route/gen_wrapper.py (issue #855).

``views/route/`` holds one routed ``sram_256x32`` instance: the wrapper
netlist, the ``klt place-and-route`` requests, the routed DEF, the reports and
the run record. ``check_route.py`` is what says the DEF routes the macro's
pins and the reports carry the verdict the record states. These tests pin
that, with no PDK, no klt, no klayout and no OpenROAD:

* the committed evidence passes, through the same command CI runs;
* **a signal pin's net removed from a copy of the committed DEF fails**, and
  the failure names the pin (issue #855, "How to verify"); so does a net left
  without wiring, and wiring that no longer reaches the pin once the macro is
  moved one track;
* a missing, misclassified or unlanded supply strap fails and is named;
* the LEF reader is a projection of the one grammar ``views/check_lef.py``
  reads too (issue #875): a statement wrapped across lines reads the same,
  a coordinate is the written text as ``Decimal`` (six committed pin edges
  leave the DEF grid once rounded through ``float``), the ``OBS`` is not
  read, and a duplicate ``PIN``, a missing ``SIZE``, malformed nesting, a
  ``PORT`` that is not ``RECT``s and an off-grid coordinate each fail;
* the DEF reader on a block small enough to read: ``*`` coordinates, a taper
  rule, a patch rectangle, a ``VIRTUAL`` jump, a via array, special wiring,
  and a net whose wiring is split over more than one clause;
* the measurement of signal routing inside the macro outline: a wire is
  clipped to the outline, a wire ending on the boundary is outside, a via
  strictly inside is counted;
* the report, the DRC report and the run record are each held to the
  record: a routing violation, an unrouted net, **any** DRC violation --
  an N-well marker at the macro's left or right edge, where the flow's row
  end caps stand, like one anywhere else (issue #867) -- a ``clean`` status
  that disagrees with its violation list or count, an ``unconstrained``
  report or one whose macro linked no Liberty view (issue #896: the run of
  record links the measured view at the request's corner), a changed
  input, missing record hashes -- the Liberty view's among them -- and
  alternate artifacts whose hashes disagree with the record each fail; a
  Liberty view changed after the run makes the route stale; the record's
  measured lateral clearance is the generator's side margin;
* `write_run_record.py` hashes the checker's own `RECORD_FILES`
  (issue #918): run as `run.sh` runs it, on the committed report with a
  stand-in for the uncommitted merged GDS and into a scratch directory, it
  writes the committed record byte for byte but for that digest;
* the request leaves the flow's row end caps on, no end-cap-less control is
  left under views/route/, and the wrapper is what its generator writes: one
  cell on every signal pin.

Run: python3 scripts/ci/test_check_route.py   (or via `npm run test`)
"""
from __future__ import annotations

import builtins
import collections
import copy
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from design import check_macro_pins  # noqa: E402
from views.route import check_route, gen_wrapper  # noqa: E402

ROUTE = ROOT / "views" / "route"
CHECK = ROUTE / "check_route.py"
DEF = ROUTE / "sram_256x32_wrap.def"
LEF = ROOT / "views" / "sram_256x32.lef"
REPORTS = ROUTE / "reports"
SIGNALS = check_macro_pins.expected_signals()

# One N-well marker from the run of record before issue #867 (die frame,
# 1/2000 um, as klt drc writes it): an end cap's N-well landing on the
# diffusion of the macro's leftmost bitcells, 0.16 um inside the left edge
# and within the macro's y-range. The check accepted exactly such markers
# then; it accepts none now.
EDGE_NWELL_VIOLATION = {
    "rule": "nwell.enclosing.comp.1",
    "description": "minimum Nwell enclosure of an Nwell tap (COMP), 3.3V",
    "check": "enclosing",
    "layer": "Nwell",
    "cell": "sram_256x32_wrap",
    "source_cell": "sram_bitcell_6t",
    "source_path": ["sram_256x32", "sram_64x64_half", "sram_bitcell_6t"],
    "bbox": {"left": 131360, "bottom": 730110, "right": 139640, "top": 730870},
    "polygon": [[131360, 730110], [131360, 730290], [132420, 730290], [132420, 730590], [133080, 730590],
                [133080, 730870], [133840, 730870], [133840, 730830], [134800, 730830], [134800, 730870],
                [136200, 730870], [136200, 730830], [137160, 730830], [137160, 730870], [137920, 730870],
                [137920, 730590], [138880, 730590], [138880, 730870], [139640, 730870], [139640, 730110]],
}


def generator_side_margin() -> float:
    """``layout/macro/generate.py``'s ``SIDE_MARGIN``, read as text: the
    generator itself imports ``klayout`` at module level, and this file
    stays PDK- and klayout-free."""
    text = (ROOT / "layout" / "macro" / "generate.py").read_text()
    match = re.search(r"^SIDE_MARGIN = ([\d.]+)\s*$", text, re.M)
    assert match, "layout/macro/generate.py no longer defines SIDE_MARGIN"
    return float(match.group(1))


def run_check(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CHECK), *args], cwd=ROOT, text=True,
                          capture_output=True, check=False)


def net_entry(text: str, terminal: str) -> re.Match:
    """The ``- name ... ;`` NETS entry that lists ``terminal``."""
    match = re.search(r"^    - \S+(?: \( [^)]* \))*? " + re.escape(terminal) + r".*?;\n", text, re.S | re.M)
    assert match, terminal
    return match


def rewritten(text: str, *pairs: tuple[str, str]) -> str:
    """``text`` with each ``(old, new)`` applied; an ``old`` that is not there
    cannot pass as a passing control."""
    for old, new in pairs:
        assert old in text, old
        text = text.replace(old, new)
    return text


# ---------------------------------------------------------------------------
# A block small enough to read: a 10 x 10 um macro at (10, 20) um, dbu 1000
# ---------------------------------------------------------------------------
TINY_LEF = """\
VERSION 5.7 ;
MACRO tiny
  CLASS BLOCK ;
  SIZE 10.000 BY 10.000 ;
  PIN A
    DIRECTION INPUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal2 ;
        RECT 2.000 0.000 2.400 3.000 ;
    END
  END A
  PIN Q
    DIRECTION OUTPUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal2 ;
        RECT 6.000 0.000 6.400 3.000 ;
    END
  END Q
  PIN VDD
    DIRECTION INOUT ;
    USE POWER ;
    PORT
      LAYER Metal3 ;
        RECT 0.000 9.000 10.000 10.000 ;
    END
  END VDD
  PIN VSS
    DIRECTION INOUT ;
    USE GROUND ;
    PORT
      LAYER Metal3 ;
        RECT 0.000 8.000 10.000 9.000 ;
    END
  END VSS
  OBS
      LAYER Metal1 ;
        RECT 1.000 4.000 9.000 8.000 ;
  END
END tiny
END LIBRARY
"""

# A reaches its pin with a wire that ends on the bottom edge; Q is reached by
# a via dropped onto the pin from a Metal3 wire that runs 4 um inside the
# outline (x 12 -> 16 at y 21), 1 um above the bottom edge.
TINY_DEF = """\
VERSION 5.8 ;
DESIGN top ;
UNITS DISTANCE MICRONS 1000 ;
DIEAREA ( 0 0 ) ( 40000 40000 ) ;
VIAS 1 ;
    - pdn_via + VIARULE gen + CUTSIZE 200 200  + LAYERS Metal3 Via3 Metal4  + ROWCOL 1 2  ;
END VIAS
COMPONENTS 3 ;
    - u_macro tiny + FIXED ( 10000 20000 ) N ;
    - u_a buf + PLACED ( 12000 10000 ) N ;
    - u_q buf + SOURCE TIMING + PLACED ( 16000 10000 ) FS ;
END COMPONENTS
SPECIALNETS 2 ;
    - VDD ( PIN VDD ) ( * VDD ) + USE POWER
      + ROUTED Metal4 2000 + SHAPE STRIPE ( 15000 0 ) ( 15000 40000 )
      NEW Metal3 0 + SHAPE STRIPE ( 15000 29500 ) pdn_via
      NEW Metal3 0 + SHAPE STRIPE ( 12000 5000 ) pdn_via DO 2 BY 1 STEP 3000 0 ;
    - VSS ( PIN VSS ) ( * VSS ) + USE GROUND
      + ROUTED Metal4 2000 + SHAPE STRIPE ( 17000 0 ) ( 17000 40000 )
      NEW Metal3 0 + SHAPE STRIPE ( 17000 28500 ) pdn_via ;
END SPECIALNETS
NETS 2 ;
    - a_m ( u_macro A ) ( u_a Z ) + USE SIGNAL
      + ROUTED Metal2 ( 12200 11000 ) ( * 20000 0 )
      NEW Metal1 ( 12200 11000 ) Via1_VV ;
    - q_m ( u_macro Q ) ( u_q I ) + USE CLOCK + NONDEFAULTRULE ndr
      + ROUTED Metal3 TAPERRULE ndr ( 12000 21000 ) ( 16200 * )
      NEW Metal2 ( 16200 21000 ) Via2_VH
      NEW Metal2 ( 12000 11000 ) RECT ( -70 -300 70 300 ) ( * 21000 )
      NEW Metal2 ( 12000 21000 ) Via2_VH
      NEW Metal1 ( 12000 11000 ) Via1_VV ;
END NETS
END DESIGN
"""


def tiny(def_text: str = TINY_DEF, lef_text: str = TINY_LEF):
    design = check_route.parse_def(def_text)
    macro = check_route.read_lef_pins(lef_text)
    return check_route.check(design, macro, instance="u_macro", signal_pins=["A", "Q"])


class TinyBlock(unittest.TestCase):
    def assert_one_error(self, errors: list, message: str) -> None:
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(message, errors[0])

    def test_the_block_passes(self):
        errors, summary = tiny()
        self.assertEqual(errors, [])
        self.assertEqual(summary["signal_pins_on_a_routed_net"], 2)
        self.assertEqual(summary["signal_pin_access"], {"via": 1, "wire": 1})
        self.assertEqual(summary["supply_strap_landings"], {"VDD": 1, "VSS": 1})
        self.assertEqual(summary["placement_um"], [10.0, 20.0])
        self.assertEqual(summary["outline_um"], [10.0, 20.0, 20.0, 30.0])

    def test_lef_reader_skips_the_obstructions(self):
        macro = check_route.read_lef_pins(TINY_LEF)
        self.assertEqual(macro["name"], "tiny")
        self.assertEqual([str(v) for v in macro["size"]], ["10.000", "10.000"])
        self.assertEqual(sorted(macro["pins"]), ["A", "Q", "VDD", "VSS"])
        self.assertEqual(macro["pins"]["VDD"]["use"], "POWER")
        self.assertEqual(len(macro["pins"]["A"]["rects"]), 1)

    def test_def_reader(self):
        design = check_route.parse_def(TINY_DEF)
        self.assertEqual((design["design"], design["dbu"], design["die"]), ("top", 1000, (0, 0, 40000, 40000)))
        self.assertEqual(design["components"]["u_q"],
                         {"master": "buf", "status": "PLACED", "x": 16000, "y": 10000, "orient": "FS"})
        self.assertEqual(design["vias"], {"pdn_via": ["Metal3", "Via3", "Metal4"]})
        a_m, q_m = design["nets"]["a_m"], design["nets"]["q_m"]
        self.assertEqual(a_m["terms"], [("u_macro", "A"), ("u_a", "Z")])
        self.assertEqual(q_m["use"], "CLOCK")
        # '*' repeats the previous coordinate; an extension value is not a point
        self.assertEqual(a_m["paths"][0]["points"], [(12200, 11000), (12200, 20000)])
        # a taper rule is skipped, a RECT patch is not a routing point
        self.assertEqual(q_m["paths"][0]["points"], [(12000, 21000), (16200, 21000)])
        self.assertEqual(q_m["paths"][2]["points"], [(12000, 11000), (12000, 21000)])
        self.assertEqual(q_m["paths"][1]["vias"], [(16200, 21000, "Via2_VH")])
        # special wiring: the width is not a point, and DO .. BY .. STEP repeats a via
        vdd = design["specialnets"]["VDD"]
        self.assertEqual(vdd["paths"][0]["points"], [(15000, 0), (15000, 40000)])
        self.assertEqual(vdd["paths"][2]["vias"], [(12000, 5000, "pdn_via"), (15000, 5000, "pdn_via")])

    def test_a_virtual_jump_is_not_a_wire(self):
        text = TINY_DEF.replace("( 12000 21000 ) ( 16200 * )", "( 12000 21000 ) VIRTUAL ( 16200 21000 )")
        path = check_route.parse_def(text)["nets"]["q_m"]["paths"][0]
        self.assertEqual((path["points"], path["breaks"]), ([(12000, 21000), (16200, 21000)], {1}))
        _, summary = tiny(text)
        self.assertEqual(summary["signal_routing_inside_macro_outline"]["wire_um_by_layer"], {"Metal2": 1.0})

    def test_a_second_wiring_clause_appends_after_the_first(self):
        # the last path of a net and of a special net, each moved into a clause of its own
        text = rewritten(TINY_DEF,
                         ("NEW Metal1 ( 12200 11000 ) Via1_VV ;", "+ WEIGHT 2 + FIXED Metal1 ( 12200 11000 ) Via1_VV ;"),
                         ("NEW Metal3 0 + SHAPE STRIPE ( 12000 5000 )", "+ COVER Metal3 0 + SHAPE STRIPE ( 12000 5000 )"))
        split, whole = check_route.parse_def(text), check_route.parse_def(TINY_DEF)
        self.assertEqual([path["layer"] for path in split["nets"]["a_m"]["paths"]], ["Metal2", "Metal1"])
        self.assertEqual([path["layer"] for path in split["specialnets"]["VDD"]["paths"]], ["Metal4", "Metal3", "Metal3"])
        for section in ("nets", "specialnets"):
            self.assertEqual(split[section], whole[section])
        self.assertEqual(tiny(text), tiny())

    def test_wiring_that_fails_in_a_later_clause_is_a_named_error(self):
        # a_m's first clause and the first path of its second are read before the via with no point
        text = rewritten(TINY_DEF, ("NEW Metal1 ( 12200 11000 ) Via1_VV ;",
                                    "+ FIXED Metal1 ( 12200 11000 ) NEW Metal2 Via1_VV ;"))
        with self.assertRaises(check_route.RouteCheckError) as caught:
            check_route.parse_def(text)
        self.assertEqual(str(caught.exception), "NETS: a_m: via 'Via1_VV' with no routing point before it")

    def test_routing_inside_the_outline_is_measured(self):
        _, summary = tiny()
        self.assertEqual(summary["signal_routing_inside_macro_outline"], {
            # Metal3 x 12 -> 16.2 at y 21 (4.2 um), Metal2 x 12, y 20 -> 21 (1 um)
            "wire_um_by_layer": {"Metal2": 1.0, "Metal3": 4.2},
            "vias_by_name": {"Via2_VH": 2},
            "nets": 1,
            "extent_in_macro_frame_um": [2.0, 0.0, 6.2, 1.0],
        })

    def test_a_wire_ending_on_the_boundary_is_outside(self):
        # a_m stops on the bottom edge (y 20): nothing of it is inside
        _, summary = tiny(TINY_DEF[:TINY_DEF.index("    - q_m")].replace("NETS 2 ;", "NETS 1 ;")
                          + "END NETS\nEND DESIGN\n")
        self.assertEqual(summary["signal_routing_inside_macro_outline"],
                         {"wire_um_by_layer": {}, "vias_by_name": {}, "nets": 0, "extent_in_macro_frame_um": None})

    def test_a_pin_on_no_net_fails(self):
        text = TINY_DEF.replace("( u_macro A ) ", "")
        errors, summary = tiny(text)
        self.assert_one_error(errors, "A: on 0 nets of the DEF (none), expected exactly one")
        self.assertEqual(summary["signal_pins_on_a_routed_net"], 1)

    def test_a_pin_listed_twice_reports_every_occurrence_in_order(self):
        once = "A: on {} nets of the DEF ({}), expected exactly one"
        for pairs, count, names in (
            # twice on one net
            ([("( u_macro A )", "( u_macro A ) ( u_macro A )")], 2, "a_m, a_m"),
            # on two different nets
            ([("( u_macro Q )", "( u_macro Q ) ( u_macro A )")], 2, "a_m, q_m"),
        ):
            with self.subTest(names=names):
                errors, _ = tiny(rewritten(TINY_DEF, *pairs))
                self.assert_one_error(errors, once.format(count, names))

    def test_a_pin_alone_on_its_net_fails(self):
        errors, _ = tiny(TINY_DEF.replace(" ( u_a Z )", ""))
        self.assert_one_error(errors, "A: net a_m has no other terminal")

    def test_an_unrouted_net_fails(self):
        text = re.sub(r"(- a_m \( u_macro A \) \( u_a Z \) \+ USE SIGNAL)\n.*?;", r"\1 ;", TINY_DEF, flags=re.S)
        errors, _ = tiny(text)
        self.assert_one_error(errors, "A: net a_m has no routed wiring")

    def test_a_wire_that_stops_short_of_the_pin_fails(self):
        errors, _ = tiny(TINY_DEF.replace("( * 20000 0 )", "( * 19000 0 )"))
        self.assert_one_error(errors, "A: net a_m is routed, but no routed point or via on Metal2 lies on the pin's PORT rectangle")

    def test_a_via_on_another_layer_does_not_reach_the_pin(self):
        # Q is reached by a Via2 (Metal2-Metal3); a Via3 at the same point lands on Metal3 and Metal4 only
        text = TINY_DEF.replace("NEW Metal2 ( 16200 21000 ) Via2_VH", "NEW Metal3 ( 16200 21000 ) Via3_HV")
        errors, _ = tiny(text)
        self.assert_one_error(errors, "Q: net q_m is routed, but no routed point or via on Metal2")

    def test_wire_access_takes_precedence_in_either_path_order(self):
        via = "NEW Metal2 ( 16200 21000 ) Via2_VH"
        wire = "NEW Metal2 ( 16200 19000 ) ( * 21000 )"
        for paths in ((via, wire), (wire, via)):
            with self.subTest(paths=paths):
                errors, summary = tiny(rewritten(TINY_DEF, (via, "\n      ".join(paths))))
                self.assertEqual(errors, [])
                self.assertEqual(summary["signal_pin_access"], {"wire": 2})

    def test_a_supply_strap_without_a_landing_fails(self):
        errors, summary = tiny(TINY_DEF.replace("( 15000 29500 ) pdn_via", "( 15000 28500 ) pdn_via"))
        self.assert_one_error(errors, "VDD: no via of special net VDD lands on the strap's PORT rectangle")
        self.assertEqual(summary["supply_strap_landings"], {"VDD": 0, "VSS": 1})

    def test_a_landing_needs_a_via_on_the_straps_layer(self):
        text = TINY_DEF.replace("+ LAYERS Metal3 Via3 Metal4", "+ LAYERS Metal4 Via4 Metal5")
        errors, _ = tiny(text)
        self.assertEqual(errors, [
            "VDD: no via of special net VDD lands on the strap's PORT rectangle",
            "VSS: no via of special net VSS lands on the strap's PORT rectangle",
        ])

    def test_a_missing_instance(self):
        errors, _ = tiny(TINY_DEF.replace("- u_macro tiny", "- u_other tiny"))
        self.assertEqual(errors, ["the DEF has no component u_macro"])

    def test_a_rotated_macro_is_refused_not_misread(self):
        errors, _ = tiny(TINY_DEF.replace("FIXED ( 10000 20000 ) N", "FIXED ( 10000 20000 ) S"))
        self.assert_one_error(errors, "u_macro is placed S; this check reads a north (R0) placement only")

    def test_a_macro_outside_the_die_fails(self):
        errors, _ = tiny(TINY_DEF.replace("DIEAREA ( 0 0 ) ( 40000 40000 )", "DIEAREA ( 0 0 ) ( 15000 40000 )"))
        self.assertIn("u_macro's outline (10000, 20000, 20000, 30000) leaves the die (0, 0, 15000, 40000)", errors)

    def test_an_unclosed_entry_is_malformed(self):
        # the next entry is then read as wiring: a named error, not a traceback
        with self.assertRaisesRegex(check_route.RouteCheckError, "NETS: cannot read the entry of a_m"):
            check_route.parse_def(TINY_DEF.replace("NEW Metal1 ( 12200 11000 ) Via1_VV ;", "NEW Metal1 ( 12200 11000 ) Via1_VV"))
        with self.assertRaisesRegex(check_route.RouteCheckError, "NETS: the last entry is not closed by ';'"):
            check_route.parse_def(TINY_DEF.replace("NEW Metal1 ( 12000 11000 ) Via1_VV ;", "NEW Metal1 ( 12000 11000 ) Via1_VV"))

    def test_a_framing_error_comes_before_an_earlier_entrys_content_error(self):
        for section, broken in (("COMPONENTS", "- short ;"), ("NETS", "- n ( u ) ;"), ("SPECIALNETS", "- n ( u ) ;")):
            text = f"DESIGN d ;\nUNITS DISTANCE MICRONS 1000 ;\nDIEAREA ( 0 0 ) ( 1 1 ) ;\n{section} 2 ;\n{broken}\n"
            for tail, message in (("stray ;", "expected '-' to open an entry, found 'stray'"),
                                  ("- open", "the last entry is not closed by ';'")):
                with self.subTest(section=section, tail=tail):
                    with self.assertRaises(check_route.RouteCheckError) as caught:
                        check_route.parse_def(f"{text}{tail}\nEND {section}\n")
                    self.assertEqual(str(caught.exception), f"{section}: {message}")

    def test_a_malformed_def_is_a_named_error_from_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.def"
            path.write_text(DEF.read_text().replace("END NETS", "- dangling ( u_sram D[5] )\nEND NETS", 1))
            result = run_check("--def", str(path), "--report", "", "--record", "", "--drc", "")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "FAIL: NETS: the last entry is not closed by ';'\n")
        self.assertEqual(result.stderr, "")

    def test_a_non_manhattan_segment_is_refused(self):
        with self.assertRaises(check_route.RouteCheckError):
            tiny(TINY_DEF.replace("( 12000 21000 ) ( 16200 * )", "( 12000 21000 ) ( 16200 22000 )"))


class LefReader(unittest.TestCase):
    """``read_lef_pins``: the route check's projection of the one LEF reader
    ``views/check_lef.py`` reads with too (issue #875)."""

    PIN_A = ("  PIN A\n    DIRECTION INPUT ;\n    USE SIGNAL ;\n    PORT\n      LAYER Metal2 ;\n"
             "        RECT 2.000 0.000 2.400 3.000 ;\n    END\n  END A\n")

    def test_a_statement_wrapped_across_lines_reads_the_same(self):
        # the geometry check always read this; the route check's own line reader did not
        wrapped = rewritten(TINY_LEF, ("SIZE 10.000 BY 10.000 ;", "SIZE 10.000\n    BY 10.000 ;"),
                            ("RECT 2.000 0.000 2.400 3.000 ;", "RECT 2.000 0.000\n          2.400 3.000 ;"))
        self.assertEqual(check_route.read_lef_pins(wrapped), check_route.read_lef_pins(TINY_LEF))
        errors, summary = tiny(TINY_DEF, wrapped)
        self.assertEqual((errors, summary["signal_pins_on_a_routed_net"]), ([], 2))

    def test_coordinates_are_the_written_text_as_decimals(self):
        macro = check_route.read_lef_pins(TINY_LEF)
        self.assertEqual([str(v) for v in macro["size"]], ["10.000", "10.000"])
        self.assertEqual([str(v) for v in macro["pins"]["A"]["rects"][0]],
                         ["Metal2", "2.000", "0.000", "2.400", "3.000"])
        self.assertEqual({type(v) for pin in macro["pins"].values() for rect in pin["rects"] for v in rect[1:]},
                         {Decimal})

    def test_an_off_grid_coordinate_fails_the_grid_check(self):
        lef = rewritten(TINY_LEF, ("RECT 2.000 0.000 2.400 3.000 ;", "RECT 2.000 0.000 2.4005 3.000 ;"))
        with self.assertRaisesRegex(check_route.RouteCheckError,
                                    "A = 2.4005 um is not on the DEF's 1/1000 um grid"):
            tiny(TINY_DEF, lef)

    def test_a_pin_declared_twice_fails(self):
        with self.assertRaisesRegex(check_route.RouteCheckError, "PIN A is declared twice"):
            check_route.read_lef_pins(rewritten(TINY_LEF, ("  PIN Q\n", self.PIN_A + "  PIN Q\n")))

    def test_a_macro_without_a_size_fails(self):
        with self.assertRaisesRegex(check_route.RouteCheckError, "MACRO tiny has no SIZE"):
            check_route.read_lef_pins(rewritten(TINY_LEF, ("  SIZE 10.000 BY 10.000 ;\n", "")))

    def test_no_macro_fails(self):
        with self.assertRaisesRegex(check_route.RouteCheckError, "expected one MACRO in the LEF, found 0"):
            check_route.read_lef_pins("VERSION 5.7 ;\nEND LIBRARY\n")

    def test_malformed_nesting_is_a_named_error(self):
        # the reader's own words, in this check's error class
        rect_before_layer = ("      LAYER Metal2 ;\n        RECT 2.000 0.000 2.400 3.000 ;\n    END\n  END A",
                             "      RECT 2.000 0.000 2.400 3.000 ;\n      LAYER Metal2 ;\n    END\n  END A")
        for lef, message in (
            (rewritten(TINY_LEF, ("END tiny\n", "")), "unclosed block at the end of the file"),
            (rewritten(TINY_LEF, ("  END A\n", "  END A\n  END A\n")), "END A closes nothing that is open"),
            (rewritten(TINY_LEF, rect_before_layer), "RECT outside a LAYER of a PORT or OBS"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(check_route.RouteCheckError, message):
                check_route.read_lef_pins(lef)

    def test_a_malformed_lef_is_a_named_error_from_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.lef"
            path.write_text(rewritten(LEF.read_text(), ("END sram_256x32\n", "")))
            result = run_check("--lef", str(path), "--record", "")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "FAIL: LEF: unclosed block at the end of the file\n")
        self.assertEqual(result.stderr, "")

    def test_a_port_polygon_is_not_read(self):
        lef = rewritten(TINY_LEF, ("RECT 2.000 0.000 2.400 3.000 ;",
                                   "POLYGON 2.000 0.000 2.400 0.000 2.400 3.000 ;"))
        with self.assertRaisesRegex(check_route.RouteCheckError, "LEF: a PORT POLYGON is not read by this check"):
            check_route.read_lef_pins(lef)

    def test_a_port_path_or_via_is_not_read(self):
        for shape in ("PATH 2.000 0.000 2.400 3.000 ;", "VIA via1 ;"):
            with self.subTest(shape=shape), self.assertRaisesRegex(
                    check_route.RouteCheckError,
                    "LEF: " + shape.split()[0] + ": not read, only RECT and POLYGON geometry is"):
                check_route.read_lef_pins(rewritten(TINY_LEF, ("RECT 2.000 0.000 2.400 3.000 ;", shape)))

    def test_the_obstructions_are_not_read_whatever_they_hold(self):
        # a POLYGON a PORT refuses is fine in an OBS: this check never reads one
        obs_polygon = rewritten(TINY_LEF, ("RECT 1.000 4.000 9.000 8.000 ;",
                                           "POLYGON 1.000 4.000 9.000 4.000 9.000 8.000 ;"))
        self.assertEqual(check_route.read_lef_pins(obs_polygon), check_route.read_lef_pins(TINY_LEF))


class CommittedRoute(unittest.TestCase):
    """The evidence under views/route/, and copies of it with one thing wrong."""

    @classmethod
    def setUpClass(cls):
        cls.def_text = DEF.read_text()
        cls.macro = check_route.read_lef_pins(LEF.read_text())
        cls.design = check_route.parse_def(cls.def_text)
        cls.report = json.loads((REPORTS / "sram_256x32_wrap.place-and-route.json").read_text())
        cls.drc = json.loads((REPORTS / "sram_256x32_wrap.drc.json").read_text())
        cls.record = json.loads((REPORTS / "sram_256x32_wrap.run.json").read_text())

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def check_copy(self, text: str) -> subprocess.CompletedProcess:
        """The CLI on a changed copy of the DEF alone (the reports and the
        record describe the committed DEF, so they are left out)."""
        path = self.dir / "copy.def"
        path.write_text(text)
        return run_check("--def", str(path), "--report", "", "--record", "", "--drc", "")

    def summary(self) -> dict:
        errors, summary = check_route.check(self.design, self.macro, instance="u_sram", signal_pins=SIGNALS)
        self.assertEqual(errors, [])
        return summary

    # -- the committed evidence ----------------------------------------------

    def test_the_committed_route_passes(self):
        result = run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("107 of 107 signal pins on a routed net that reaches the pin", result.stdout)
        self.assertIn("PASS: views/route/sram_256x32_wrap.def routes all 107 signal pins of sram_256x32 "
                      "and lands the grid on 2 supply straps", result.stdout)
        self.assertNotIn("FAIL", result.stdout)

    def test_every_signal_pin_and_both_straps(self):
        summary = self.summary()
        self.assertEqual(len(SIGNALS), 107)
        self.assertEqual(summary["signal_pins_on_a_routed_net"], 107)
        self.assertEqual(sum(summary["signal_pin_access"].values()), 107)
        self.assertEqual(sorted(summary["supply_strap_landings"]), ["VDD", "VSS"])
        self.assertTrue(all(count >= 1 for count in summary["supply_strap_landings"].values()))

    def test_the_json_summary_is_the_text_summary(self):
        result = run_check("--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["errors"], [])
        self.assertEqual(summary["signal_pins_on_a_routed_net"], 107)
        self.assertEqual(summary["report"]["timing_status"], "constrained")
        self.assertEqual(summary["report"]["route_drc_violation_count"], 0)
        self.assertEqual(summary["report"]["unrouted_net_count"], 0)
        self.assertEqual(summary["drc"], {"status": "clean", "violation_count": 0, "rule_counts": {}})

    def test_the_committed_route_is_drc_clean_with_the_end_caps_on(self):
        result = run_check()
        self.assertIn("klt drc of the merged GDS: {'status': 'clean', 'violation_count': 0, 'rule_counts': {}}",
                      result.stdout)

    def test_a_lef_whose_statements_are_wrapped_passes(self):
        # the committed abstract with SIZE and one PORT RECT broken across two lines:
        # the record is left out only because its hash binds the original bytes
        path = self.dir / "wrapped.lef"
        path.write_text(rewritten(
            LEF.read_text(),
            ("  SIZE 676.5300 BY 611.6250 ;", "  SIZE 676.5300\n    BY 611.6250 ;"),
            ("        RECT 307.3400 0.0000 307.6900 16.3000 ;\n",
             "        RECT 307.3400 0.0000\n          307.6900 16.3000 ;\n")))
        self.assertEqual(check_route.read_lef_pins(path.read_text()), self.macro)
        for lef in (LEF, path):
            result = run_check("--lef", str(lef), "--record", "")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS: views/route/sram_256x32_wrap.def routes all 107 signal pins", result.stdout)
        self.assertEqual(run_check("--lef", str(path), "--record", "", "--json").stdout,
                         run_check("--lef", str(LEF), "--record", "", "--json").stdout)

    def test_pin_coordinates_are_decimals_of_the_written_text(self):
        # Q[14]'s left edge is one of five committed pin coordinates that leave the
        # DEF's 1/1000 um grid once rounded through float: 256.58 um * 1000 is
        # 256579.99999999997 there, and 256580 as the text's own Decimal
        rect = self.macro["pins"]["Q[14]"]["rects"][0]
        self.assertEqual([str(v) for v in rect], ['Metal2', '256.5800', '0.0000', '256.9300', '195.0250'])
        self.assertNotEqual(float("256.5800") * 1000, int(float("256.5800") * 1000))
        self.assertEqual(check_route._dbu(rect[1], 1000, "Q[14]"), 256580)
        self.assertEqual([str(v) for v in self.macro["size"]], ["676.5300", "611.6250"])

    # -- one thing wrong in a copy of the DEF --------------------------------

    def test_a_pin_whose_net_is_removed_fails(self):
        entry = net_entry(self.def_text, "( u_sram D[5] )")
        text = self.def_text[:entry.start()] + self.def_text[entry.end():]
        result = self.check_copy(text)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL: D[5]: on 0 nets of the DEF (none), expected exactly one", result.stdout)
        self.assertIn("106 of 107 signal pins on a routed net that reaches the pin", result.stdout)
        self.assertNotIn("PASS", result.stdout)
        self.assertEqual(result.stdout.count("FAIL"), 1, result.stdout)

    def test_a_pin_whose_net_lost_its_wiring_fails(self):
        entry = net_entry(self.def_text, "( u_sram Q[3] )")
        unrouted = entry.group(0)[:entry.group(0).index("\n")] + " ;\n"
        result = self.check_copy(self.def_text[:entry.start()] + unrouted + self.def_text[entry.end():])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL: Q[3]: net q_m[3] has no routed wiring", result.stdout)
        self.assertEqual(result.stdout.count("FAIL"), 1, result.stdout)

    def test_the_clock_pin_is_found_on_whatever_net_cts_left_it(self):
        # CTS renames the net: the check goes by the terminal, not by a name
        entry = net_entry(self.def_text, "( u_sram CLK )")
        self.assertNotIn("- clk_i ", entry.group(0))
        result = self.check_copy(self.def_text[:entry.start()] + self.def_text[entry.end():])
        self.assertIn("FAIL: CLK: on 0 nets of the DEF (none), expected exactly one", result.stdout)

    def test_routing_does_not_reach_a_macro_moved_one_row(self):
        # every route ends within 1.68 um of the macro's bottom edge (the
        # measured extent), so a macro one 5.04 um row higher is reached by none
        self.assertLess(self.summary()["signal_routing_inside_macro_outline"]["extent_in_macro_frame_um"][3], 5.04)
        placed = "- u_sram sram_256x32 + FIXED ( 131040 221760 ) N ;"
        self.assertIn(placed, self.def_text)
        result = self.check_copy(self.def_text.replace(placed, placed.replace("221760", "231840")))
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL: D[5]: net d_m[5] is routed, but no routed point or via on Metal2 lies on the pin's "
                      "PORT rectangle", result.stdout)
        self.assertIn("0 of 107 signal pins on a routed net that reaches the pin", result.stdout)
        # ... and the grid vias no longer sit on its two straps either
        self.assertIn("supply-strap landings: {'VDD': 0, 'VSS': 0}", result.stdout)
        self.assertEqual(result.stdout.count("FAIL"), 109, result.stdout[-400:])

    def test_a_strap_whose_grid_vias_are_gone_fails(self):
        design = copy.deepcopy(self.design)
        strap = self.macro["pins"]["VDD"]["rects"][0]
        low = design["components"]["u_sram"]["y"] + int(strap[2] * design["dbu"])
        high = design["components"]["u_sram"]["y"] + int(strap[4] * design["dbu"])
        removed = 0
        for path in design["specialnets"]["VDD"]["paths"]:
            kept = [via for via in path["vias"] if not low <= via[1] <= high]
            removed += len(path["vias"]) - len(kept)
            path["vias"] = kept
        self.assertGreater(removed, 0)
        errors, summary = check_route.check(design, self.macro, instance="u_sram", signal_pins=SIGNALS)
        self.assertEqual(errors, ["VDD: no via of special net VDD lands on the strap's PORT rectangle"])
        self.assertEqual(summary["supply_strap_landings"]["VDD"], 0)
        self.assertGreaterEqual(summary["supply_strap_landings"]["VSS"], 1)

    def test_a_missing_supply_pin_fails_without_the_record(self):
        lef = LEF.read_text()
        path = self.dir / "copy.lef"
        for pin in ("VDD", "VSS"):
            with self.subTest(pin=pin):
                changed, count = re.subn(rf"^  PIN {pin}\n.*?^  END {pin}\n", "", lef, flags=re.S | re.M)
                self.assertEqual(count, 1)
                path.write_text(changed)
                result = run_check("--lef", str(path), "--record", "")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"FAIL: {pin}: the LEF has no such PIN", result.stdout)

    def test_a_misclassified_supply_pin_fails(self):
        for pin, expected, wrong in (("VDD", "POWER", "GROUND"), ("VSS", "GROUND", "SIGNAL")):
            with self.subTest(pin=pin):
                macro = copy.deepcopy(self.macro)
                macro["pins"][pin]["use"] = wrong
                errors, summary = check_route.check(self.design, macro, instance="u_sram", signal_pins=SIGNALS)
                self.assertEqual(errors, [f"{pin}: the LEF PIN has USE {wrong}, expected {expected}"])
                self.assertEqual(summary["supply_strap_landings"][pin], 0)

    # -- the klt place-and-route report --------------------------------------

    def report_errors(self, report: dict) -> list:
        netlist = self.record["inputs"]["views/route/sram_256x32_wrap.v"]
        return check_route.check_report(report, self.summary(), netlist_sha256=netlist)

    def test_the_committed_report_carries_the_verdict(self):
        self.assertEqual(self.report_errors(self.report), [])
        self.assertEqual((self.report["status"], self.report["stage_reached"], self.report["timing_status"]),
                         ("ok", "route", "constrained"))

    def test_an_unconstrained_report_fails(self):
        # the run of record links the measured Liberty view: a report of a
        # run without it carries no timing verdict (issue #896)
        report = copy.deepcopy(self.report)
        report["timing_status"] = "unconstrained"
        self.assertEqual(self.report_errors(report), ["report: timing_status is 'unconstrained', expected 'constrained'"])

    def test_a_report_whose_macro_linked_no_liberty_fails(self):
        for lib in (None, {}, {"tt_025C_3v30": {"path": "views/liberty/sram_256x32__tt_025C_2v97.lib", "scope": "repo"}},
                    {"default": {"path": check_route.LIBERTY, "scope": "repo"}}):
            with self.subTest(lib=lib):
                report = copy.deepcopy(self.report)
                report["macros"][0]["lib"] = lib
                path = (lib or {}).get("tt_025C_3v30", {}).get("path") if isinstance(lib, dict) else None
                self.assertEqual(self.report_errors(report),
                                 [f"report: macros[u_sram].lib[tt_025C_3v30] is {path!r}, expected {check_route.LIBERTY!r}"])

    def test_a_routing_violation_in_the_report_fails(self):
        report = copy.deepcopy(self.report)
        report["route_drc_violation_count"] = 3
        self.assertEqual(self.report_errors(report), ["report: route_drc_violation_count is 3, expected 0"])

    def test_an_unrouted_net_in_the_report_fails(self):
        report = copy.deepcopy(self.report)
        report["congestion"]["completeness"]["unrouted_net_count"] = 1
        self.assertEqual(self.report_errors(report),
                         ["report: congestion.completeness.unrouted_net_count is 1, expected 0"])

    def test_a_run_that_stopped_before_route_fails(self):
        report = copy.deepcopy(self.report)
        report["stage_reached"] = "cts"
        report["route_drc_violation_count"] = None
        self.assertEqual(self.report_errors(report), [
            "report: stage_reached is 'cts', expected 'route'",
            "report: route_drc_violation_count is None, expected 0",
        ])

    def test_a_report_of_another_netlist_or_placement_fails(self):
        report = copy.deepcopy(self.report)
        report["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
        report["macros"][0]["x_um"] = 70.0
        errors = self.report_errors(report)
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("macros[u_sram] placement is [70.0, 110.88], expected [65.52, 110.88]", errors[0])
        self.assertIn("provenance.input.content_hash", errors[1])

    # -- the klt drc report of the merged GDS -------------------------------

    def drc_errors(self, drc: dict) -> list:
        return check_route.check_drc(drc, self.summary())

    def test_the_committed_drc_report_is_clean(self):
        # the N-well markers the end caps put at the macro's edges (issue #867) are gone
        self.assertEqual(self.drc_errors(self.drc), [])
        self.assertEqual((self.drc["status"], self.drc["violation_count"], self.drc["violations"]), ("clean", 0, []))

    def test_an_edge_localized_nwell_violation_fails(self):
        for name, box in (
            ("left edge", EDGE_NWELL_VIOLATION["bbox"]),
            ("right edge", dict(EDGE_NWELL_VIOLATION["bbox"], left=1475500, right=1483780)),
        ):
            with self.subTest(at=name):
                drc = dict(self.drc, status="violations", violation_count=1,
                           violations=[dict(EDGE_NWELL_VIOLATION, bbox=box)])
                errors = self.drc_errors(drc)
                self.assertEqual(errors[:2], ["drc: status 'violations', expected 'clean'", "drc: violation_count 1, expected 0"])
                self.assertEqual(len(errors), 3, errors)
                self.assertRegex(errors[2], r"^drc: 1 violation\(s\) listed, e\.g\. nwell\.enclosing\.comp\.1 at ")

    def test_a_violation_away_from_the_macro_edges_fails(self):
        drc = dict(self.drc, status="violations", violation_count=1, violations=[copy.deepcopy(EDGE_NWELL_VIOLATION)])
        box = drc["violations"][0]["bbox"]
        shift = round(300 / drc["dbu_um"]) - box["left"]  # to x = 300 um: mid-macro
        box["left"] += shift
        box["right"] += shift
        errors = self.drc_errors(drc)
        self.assertEqual(len(errors), 3, errors)
        self.assertIn("e.g. nwell.enclosing.comp.1 at (300.000, 365.055) .. (304.140, 365.435) um", errors[2])

    def test_a_violation_in_another_rule_fails(self):
        for rule in ("nwell.space.1", "metal3.space.1", "comp.space.1"):
            with self.subTest(rule=rule):
                drc = dict(self.drc, status="violations", violation_count=1,
                           violations=[dict(EDGE_NWELL_VIOLATION, rule=rule)])
                self.assertIn(f"e.g. {rule} at (65.680, 365.055) .. (69.820, 365.435) um", self.drc_errors(drc)[2])

    def test_the_diagnostic_counts_every_marker_and_shows_the_first_three(self):
        markers = [dict(EDGE_NWELL_VIOLATION, rule=f"rule{n}") for n in range(4)]
        detail = self.drc_errors(dict(self.drc, violations=markers))[-1]
        self.assertTrue(detail.startswith("drc: 4 violation(s) listed, e.g. rule0 at "), detail)
        self.assertEqual(re.findall(r"rule\d", detail), ["rule0", "rule1", "rule2"])

    def test_a_clean_status_that_disagrees_with_its_violations_fails(self):
        listed = self.drc_errors(dict(self.drc, violations=[EDGE_NWELL_VIOLATION]))
        self.assertEqual(listed, ["drc: 1 violation(s) listed, e.g. nwell.enclosing.comp.1 at (65.680, 365.055) "
                                  ".. (69.820, 365.435) um"])
        counted = self.drc_errors(dict(self.drc, violation_count=2))
        self.assertEqual(counted, ["drc: violation_count 2, expected 0"])
        no_list = self.drc_errors(dict(self.drc, violations=None))
        self.assertEqual(no_list, ["drc: violations is None, expected an empty list"])
        unreadable = dict(EDGE_NWELL_VIOLATION)
        del unreadable["bbox"]
        self.assertEqual(self.drc_errors(dict(self.drc, violations=[unreadable])),
                         ["drc: 1 violation(s) listed, e.g. nwell.enclosing.comp.1 with no readable bbox"])
        drc = dict(self.drc)
        del drc["violations"]
        self.assertEqual(self.drc_errors(drc), ["drc: violations is None, expected an empty list"])

    def test_a_report_that_is_not_a_verdict_fails(self):
        for status in ("violations", None, "error"):
            with self.subTest(status=status):
                self.assertEqual(self.drc_errors(dict(self.drc, status=status)), [f"drc: status {status!r}, expected 'clean'"])

    # -- the run record ------------------------------------------------------

    def test_the_record_hashes_the_committed_files(self):
        self.assertEqual(check_route.check_record(self.record, str(ROOT), self.drc), [])
        # named here, not read from RECORD_FILES, so dropping an input there fails (#918);
        # check_record above already compared each recorded hash with its file
        self.assertCountEqual(self.record["inputs"], [
            "views/sram_256x32.lef", "layout/macro/sram_256x32.gds", check_route.LIBERTY,
            "views/route/sram_256x32_wrap.v", "views/route/par_sram_256x32_wrap.json"])
        self.assertIn("views/route/sram_256x32_wrap.def", self.record["outputs"])
        self.assertEqual(sorted(self.record["inputs"]), sorted(check_route.RECORD_FILES["inputs"]))
        self.assertEqual(sorted(self.record["outputs"]), sorted(check_route.RECORD_FILES["outputs"]))
        # the measured view the run linked, at the request's corner (issue #896)
        self.assertEqual(check_route.LIBERTY, f"views/liberty/sram_256x32__{check_route.CORNER}.lib")
        self.assertEqual(self.report["macros"][0]["lib"][check_route.CORNER]["path"], check_route.LIBERTY)
        # the no-end-cap control run went with its allowance (issue #867)
        self.assertNotIn("control", self.record["merged_gds_sha256"])
        self.assertNotIn("control_place_and_route", self.record["wall_time_s"])

    def test_a_regenerated_input_makes_the_route_stale(self):
        record = copy.deepcopy(self.record)
        record["inputs"]["views/sram_256x32.lef"] = "0" * 64
        errors = check_route.check_record(record, str(ROOT))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("record: views/sram_256x32.lef is sha256", errors[0])
        self.assertIn("the route is stale, re-run views/route/run.sh", errors[0])

    def test_a_regenerated_liberty_view_makes_the_route_stale(self):
        # the timing verdict is about the Liberty view the run read: one
        # re-characterized since is not the view the report timed (issue #896)
        liberty = self.dir / check_route.LIBERTY
        liberty.parent.mkdir(parents=True)
        recorded = self.record["inputs"][check_route.LIBERTY]

        def liberty_errors() -> list:
            return [error for error in check_route.check_record(self.record, str(self.dir))
                    if error.startswith(f"record: {check_route.LIBERTY} ")]

        committed = (ROOT / check_route.LIBERTY).read_bytes()
        liberty.write_bytes(committed)
        self.assertEqual(liberty_errors(), [])
        # one cell of the CLK-to-Q rise table, read from the committed view so
        # that a re-characterization cannot leave this mutating nothing (#939)
        cell = re.search(rb'cell_rise \(clk_to_q\) \{[^}]*?values \("(\d+\.\d+)', committed)
        self.assertIsNotNone(cell, f"{check_route.LIBERTY} has no cell_rise (clk_to_q) table to mutate")
        moved = str(Decimal(cell.group(1).decode()) + Decimal("0.001")).encode()
        regenerated = committed[:cell.start(1)] + moved + committed[cell.end(1):]
        self.assertNotEqual(regenerated, committed)
        liberty.write_bytes(regenerated)
        digest = hashlib.sha256(liberty.read_bytes()).hexdigest()
        self.assertNotEqual(digest, recorded)
        self.assertEqual(liberty_errors(), [
            (f"record: {check_route.LIBERTY} is sha256 {digest}, the run recorded {recorded} -- "
             "the route is stale, re-run views/route/run.sh"),
        ])

    def test_a_missing_liberty_record_entry_fails(self):
        record = copy.deepcopy(self.record)
        del record["inputs"][check_route.LIBERTY]
        self.assertEqual(check_route.check_record(record, str(ROOT)),
                         [f"record: missing required inputs entry for {check_route.LIBERTY}"])
        path = self.dir / "copy.json"
        path.write_text(json.dumps(record))
        result = run_check("--record", str(path))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"FAIL: record: missing required inputs entry for {check_route.LIBERTY}", result.stdout)
        self.assertNotIn("PASS", result.stdout)

    def test_a_disconnected_def_copy_fails_provenance(self):
        entry = net_entry(self.def_text, "( u_sram D[5] )")
        # a Metal3 wire of the D[5] route (two points, not a via), read from the
        # committed DEF so that a re-route cannot strand a pinned coordinate (#939)
        wire = re.search(r"NEW Metal3 \( \d+ \d+ \) \( (?:\d+|\*) (?:\d+|\*) \)", entry.group(0))
        self.assertIsNotNone(wire, f"no Metal3 wire in the committed D[5] route:\n{entry.group(0)}")
        segment = wire.group(0)
        disconnected = entry.group(0).replace(segment, "")
        self.assertNotIn(segment, disconnected)
        self.assertNotEqual(disconnected, entry.group(0))
        path = self.dir / "copy.def"
        path.write_text(self.def_text[:entry.start()] + disconnected + self.def_text[entry.end():])
        result = run_check("--def", str(path))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"record: {check_route.DEF} being graded from {path} is sha256", result.stdout)
        self.assertNotIn("PASS", result.stdout)

    def test_overridden_artifact_paths_must_match_the_record(self):
        for option, rel in (
            ("--def", check_route.DEF), ("--lef", check_route.LEF), ("--report", check_route.REPORT),
            ("--drc", check_route.DRC),
        ):
            with self.subTest(option=option):
                path = self.dir / Path(rel).name
                path.write_bytes((ROOT / rel).read_bytes())
                result = run_check(option, str(path))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                # Trailing whitespace leaves the parsed artifact intact but changes its hash.
                with path.open("ab") as handle:
                    handle.write(b"\n")
                result = run_check(option, str(path))
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"record: {rel} being graded from {path} is sha256", result.stdout)

    def test_each_recorded_artifact_is_required(self):
        for section in ("inputs", "outputs"):
            for rel in self.record[section]:
                with self.subTest(section=section, rel=rel):
                    record = copy.deepcopy(self.record)
                    del record[section][rel]
                    errors = check_route.check_record(record, str(ROOT))
                    self.assertEqual(errors, [f"record: missing required {section} entry for {rel}"])

    def test_missing_lef_and_gds_record_entries_fail_from_cli(self):
        record = copy.deepcopy(self.record)
        del record["inputs"][check_route.LEF]
        del record["inputs"]["layout/macro/sram_256x32.gds"]
        path = self.dir / "copy.json"
        path.write_text(json.dumps(record))
        result = run_check("--record", str(path))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        for rel in (check_route.LEF, "layout/macro/sram_256x32.gds"):
            self.assertIn(f"record: missing required inputs entry for {rel}", result.stdout)
        self.assertNotIn("PASS", result.stdout)

    def test_a_drc_report_of_another_gds_fails(self):
        record = copy.deepcopy(self.record)
        record["merged_gds_sha256"]["place_and_route"] = "0" * 64
        errors = check_route.check_record(record, str(ROOT), self.drc)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("record: the place_and_route DRC report graded sha256:", errors[0])

    def test_an_empty_record_fails_and_keeps_the_other_findings(self):
        errors = check_route.check_record({}, str(ROOT), self.drc)
        self.assertTrue(any("record: the place_and_route DRC report graded sha256:" in error for error in errors), errors)
        self.assertIn("record: missing or invalid merged GDS sha256 for place_and_route", errors)
        self.assertIn(f"record: missing required inputs entry for {check_route.LEF}", errors)
        self.assertIn(f"record: missing required outputs entry for {check_route.DEF}", errors)

    def test_a_recorded_file_missing_from_the_checkout(self):
        record = copy.deepcopy(self.record)
        record["inputs"]["views/route/absent.def"] = "0" * 64
        self.assertEqual(check_route.check_record(record, str(ROOT)),
                         ["record: views/route/absent.def is recorded but not in the checkout"])

    def test_disabled_record_skips_snapshot_hashes(self):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", [str(CHECK), "--record", "", "--json"]), \
                mock.patch.object(check_route.hashlib, "sha256") as digest, redirect_stdout(out):
            rc = check_route.main()
        self.assertEqual(rc, 0, out.getvalue())
        summary = json.loads(out.getvalue())
        self.assertEqual(summary["errors"], [])
        self.assertEqual(summary["signal_pins_on_a_routed_net"], 107)
        self.assertEqual(summary["report"]["status"], "ok")
        self.assertEqual(summary["drc"]["status"], "clean")
        self.assertEqual(digest.call_count, 0)

    def test_the_default_run_reads_each_graded_artifact_once(self):
        opened = collections.Counter()
        real_open = builtins.open

        def counting_open(file, *args, **kwargs):
            opened[os.fspath(file)] += 1
            return real_open(file, *args, **kwargs)

        out = io.StringIO()
        with mock.patch.object(builtins, "open", counting_open), mock.patch.object(sys, "argv", [str(CHECK)]), \
                redirect_stdout(out):
            rc = check_route.main()
        self.assertEqual(rc, 0, out.getvalue())
        for rel in (check_route.LEF, check_route.DEF, check_route.REPORT, check_route.DRC):
            self.assertEqual(opened[os.path.join(check_route.ROOT, rel)], 1, rel)

    def test_the_checkout_comparison_uses_the_graded_snapshot(self):
        rel = check_route.DEF
        path = os.path.join(str(ROOT), rel)
        errors = check_route.check_record(self.record, str(ROOT), None, {rel: (path, "0" * 64)})
        expected = f"record: {rel} is sha256 {'0' * 64}, the run recorded {self.record['outputs'][rel]} -- the route is stale, re-run views/route/run.sh"
        self.assertEqual(errors, [expected])

    def test_an_override_with_matching_bytes_still_needs_the_checkout_copy(self):
        rel = check_route.DEF
        recorded = self.record["outputs"][rel]
        override = self.dir / "copy.def"
        override.write_bytes(DEF.read_bytes())
        artifacts = {rel: (str(override), recorded)}

        def stale_error(digest: str) -> str:
            return f"record: {rel} is sha256 {digest}, the run recorded {recorded} -- the route is stale, re-run views/route/run.sh"

        def def_errors() -> list[str]:
            return [error for error in check_route.check_record(self.record, str(self.dir), None, artifacts)
                    if error.startswith(f"record: {rel} ")]

        self.assertEqual(def_errors(), [f"record: {rel} is recorded but not in the checkout"])
        stale = self.dir / rel
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b"stale\n")
        self.assertEqual(def_errors(), [stale_error(hashlib.sha256(stale.read_bytes()).hexdigest())])
        stale.write_bytes(DEF.read_bytes())
        self.assertEqual(def_errors(), [])

    # -- the run record writer -----------------------------------------------

    def test_the_writer_hashes_the_checkers_list_and_reproduces_the_committed_record(self):
        # run.sh writes the record before the checker grades it, so it hashes
        # the checker's own RECORD_FILES (issue #918) and cannot leave out an
        # entry the checker requires. Run as run.sh runs it -- the committed
        # report, a stand-in for the merged GDS, which is not committed, and a
        # scratch views/route so the run of record is never rewritten -- it
        # writes the committed record byte for byte but for that one digest.
        gds = self.dir / "graded.gds"
        # longer than two of the 1 MiB blocks sha256_of() reads in, with a partial last one
        gds.write_bytes(bytes(range(256)) * 8193)
        lateral = self.dir / "lateral.json"
        lateral.write_text(json.dumps(self.record["lateral_clearance"]))
        d = self.dir / "route"
        (d / "reports").mkdir(parents=True)
        report_path = d / "reports" / Path(check_route.REPORT).name
        report_path.write_bytes((ROOT / check_route.REPORT).read_bytes())
        wall = self.record["wall_time_s"]
        written = d / "reports" / Path(check_route.RECORD).name

        def write_record():
            result = subprocess.run(
                [sys.executable, "-m", "views.route.write_run_record", str(d), str(gds),
                 self.record["klt_release"], str(lateral), str(wall["place_and_route"]), str(wall["drc"])],
                cwd=ROOT, text=True, capture_output=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stdout, f"wrote {written}\n")

        write_record()
        committed = (ROOT / check_route.RECORD).read_bytes()
        merged = self.record["merged_gds_sha256"]["place_and_route"].encode("ascii")
        self.assertEqual(committed.count(merged), 1)
        gds_digest = hashlib.sha256(gds.read_bytes()).hexdigest().encode("ascii")
        self.assertEqual(written.read_bytes(), committed.replace(merged, gds_digest))
        record = json.loads(written.read_bytes())
        for section in ("inputs", "outputs"):
            self.assertEqual(list(record[section]), list(check_route.RECORD_FILES[section]))

        report = json.loads(report_path.read_bytes())
        report["environment"]["threads"] += 1
        changed_bytes = json.dumps(report).encode("utf-8")
        report_path.write_bytes(changed_bytes)
        write_record()
        record = json.loads(written.read_bytes())
        self.assertEqual(record["threads"], report["environment"]["threads"])
        self.assertEqual(record["outputs"][check_route.REPORT], hashlib.sha256(changed_bytes).hexdigest())

    # -- the lateral clearance run.sh measured on the merged GDS ------------

    def test_the_recorded_lateral_clearance_is_the_macro_side_margin(self):
        # the merged GDS is not committed; the record carries what
        # views/route/lateral_clearance.py measured on it (issue #867)
        margin = generator_side_margin()
        self.assertGreaterEqual(margin, 2.93 + 0.6)
        for side in ("left", "right"):
            with self.subTest(side=side):
                measured = self.record["lateral_clearance"][side]
                self.assertEqual(measured["macro_nwell_margin_um"], margin)
                # the end caps' N-well still comes past the outline ...
                self.assertGreater(measured["neighbour_nwell_reach_past_outline_um"], 0)
                # ... and stops clear of the macro's wells and diffusion by NW.2a's 0.6 um
                self.assertGreaterEqual(measured["nwell_to_nwell_um"], 0.6)
                self.assertGreaterEqual(measured["macro_comp_to_neighbour_nwell_um"], 0.6)
                self.assertGreaterEqual(measured["macro_comp_margin_um"], measured["neighbour_nwell_reach_past_outline_um"])
        result = run_check()
        self.assertIn("lateral clearance on the merged GDS (measured by lateral_clearance.py, recorded by run.sh; not graded)",
                      result.stdout)


class Requests(unittest.TestCase):
    def test_the_run_of_record_keeps_the_flows_row_end_caps(self):
        # the DRC verdict is worth having only with the end caps on: they
        # are what put an N-well past the macro's outline (issue #867)
        request = json.loads((ROUTE / "par_sram_256x32_wrap.json").read_text())
        self.assertNotIn("endcap", request.get("library", {}).get("tapcell", {}))
        self.assertNotIn("outputs", request)

    def test_no_end_cap_less_control_is_left(self):
        self.assertEqual([p.name for p in ROUTE.glob("par_*.json")], ["par_sram_256x32_wrap.json"])
        self.assertEqual([p.name for p in REPORTS.glob("*no-endcap*")], [])

    def test_the_request_links_the_measured_view_at_its_corner(self):
        # klt reads macros[].lib as a corner -> path map: the key is the
        # request's own logic-library corner, and the view is the one
        # measured there (issue #896)
        request = json.loads((ROUTE / "par_sram_256x32_wrap.json").read_text())
        macro, = request["macros"]
        corner = request["pdk"]["corner"]
        self.assertEqual(request["pdk"]["sweep_corners"], [corner])
        self.assertEqual(macro["lib"], {corner: f"../liberty/sram_256x32__{corner}.lib"})
        self.assertEqual((ROUTE / macro["lib"][corner]).resolve(), ROOT / check_route.LIBERTY)


# ---------------------------------------------------------------------------
# views/route/lateral_clearance.py on a block small enough to read: the macro
# at (10, 20) um, 100 x 50 um, its N-well 3.6 um inside the left and right
# edges and its diffusion 3.76; one end cap on each side, its N-well drawn
# past its boundary toward the macro
# ---------------------------------------------------------------------------
HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

if HAS_KLAYOUT:
    from views.route import lateral_clearance as lateral


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (views/route/lateral_clearance.py imports it)")
class LateralClearance(unittest.TestCase):
    def build(self, left_reach=0.69, right_reach=0.74):
        kdb = lateral.kdb
        um = lambda v: round(v / 0.0005)
        layout = kdb.Layout()
        layout.dbu = 0.0005
        top = layout.create_cell("wrap")
        macro = layout.create_cell("sram_256x32")
        nwell, comp = layout.layer(21, 0), layout.layer(22, 0)
        macro.shapes(nwell).insert(kdb.Box(um(3.6), um(5), um(96.4), um(45)))
        macro.shapes(comp).insert(kdb.Box(um(3.76), um(10), um(96.24), um(40)))
        macro.shapes(layout.layer(42, 0)).insert(kdb.Box(0, um(46), um(100), um(50)))   # straps: the outline
        macro.shapes(layout.layer(42, 0)).insert(kdb.Box(0, 0, um(100), um(2)))
        instance = top.insert(kdb.CellInstArray(macro.cell_index(), kdb.Trans(um(10), um(20))))
        for side, reach, well in (("left", left_reach, kdb.Box(0, um(1), um(1.12 + 2.93), um(4))),
                                  ("right", right_reach, kdb.Box(um(-2.93), um(1), um(1.12), um(4)))):
            cell = layout.create_cell(f"endcap_{side}")
            cell.shapes(nwell).insert(well)
            cell.shapes(comp).insert(kdb.Box(um(0.36), um(1), um(0.72), um(30)))
            # its boundary ends 2.93 - reach short of the outline, so its well reaches ``reach`` past it
            x = 10 - (2.93 - reach) - 1.12 if side == "left" else 110 + (2.93 - reach)
            top.insert(kdb.CellInstArray(cell.cell_index(), kdb.Trans(um(x), um(30))))
        return lateral.measure(layout, top, instance)

    def test_the_committed_geometry_as_drawn(self):
        measured = self.build()
        self.assertEqual(measured["outline_um"], [10.0, 20.0, 110.0, 70.0])
        self.assertEqual(measured["left"], {
            "neighbour_nwell_reach_past_outline_um": 0.69, "macro_nwell_margin_um": 3.6, "macro_comp_margin_um": 3.76,
            "nwell_to_nwell_um": 2.91, "macro_comp_to_neighbour_nwell_um": 3.07, "macro_nwell_to_neighbour_comp_um": 6.24})
        self.assertEqual(measured["right"], {
            "neighbour_nwell_reach_past_outline_um": 0.74, "macro_nwell_margin_um": 3.6, "macro_comp_margin_um": 3.76,
            "nwell_to_nwell_um": 2.86, "macro_comp_to_neighbour_nwell_um": 3.02, "macro_nwell_to_neighbour_comp_um": 6.15})

    def test_a_neighbour_that_stops_at_the_outline_reaches_nothing(self):
        for side in ("left", "right"):
            with self.subTest(side=side):
                measured = self.build(**{f"{side}_reach": 0.0})
                self.assertIsNone(measured[side]["neighbour_nwell_reach_past_outline_um"])
                self.assertEqual(measured[side]["nwell_to_nwell_um"], 3.6)

    def test_a_neighbour_well_on_the_macro_well_has_no_clearance(self):
        # the macro's own polygons are taken out of the neighbours', so the
        # intruding well reads as far as the macro's well and no farther
        measured = self.build(left_reach=4.0)
        self.assertEqual(measured["left"]["neighbour_nwell_reach_past_outline_um"], 3.6)
        self.assertEqual(measured["left"]["nwell_to_nwell_um"], 0.0)

    def test_the_request_names_the_committed_views(self):
        request = json.loads((ROUTE / "par_sram_256x32_wrap.json").read_text())
        macro, = request["macros"]
        self.assertEqual((ROUTE / macro["lef"]).resolve(), LEF)
        self.assertEqual((ROUTE / macro["gds"]).resolve(), ROOT / "layout" / "macro" / "sram_256x32.gds")
        self.assertEqual((ROUTE / request["netlist"]).resolve(), ROUTE / "sram_256x32_wrap.v")
        self.assertEqual(request["target_stage"], "route")
        self.assertIn("power", request)


class Wrapper(unittest.TestCase):
    def test_the_committed_wrapper_is_what_the_generator_writes(self):
        self.assertEqual((ROUTE / "sram_256x32_wrap.v").read_text(), gen_wrapper.render())

    def test_rejects_invalid_model_directions(self):
        directions = check_macro_pins.verilog_port_directions(gen_wrapper.MODEL)
        cases = (
            ("D[13]", None, KeyError, r"D\[13\]"),
            ("D[13]", "INOUT", SystemExit, r"macro pin D\[13\] is INOUT"),
            ("D[13]", "OUTPUT", SystemExit, "macro port D mixes directions"),
            ("CLK", "OUTPUT", SystemExit, "no scalar input CLK"),
        )
        for pin, direction, error, message in cases:
            with self.subTest(pin=pin, direction=direction):
                changed = directions.copy()
                if direction is None:
                    del changed[pin]
                else:
                    changed[pin] = direction
                with mock.patch.object(check_macro_pins, "verilog_port_directions", return_value=changed):
                    with self.assertRaisesRegex(error, message):
                        gen_wrapper.render()

    def test_check_mode_fails_on_a_changed_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrap.v"
            path.write_text(gen_wrapper.render().replace("u_out_q_0", "u_out_q_zero"))
            changed = subprocess.run([sys.executable, str(ROUTE / "gen_wrapper.py"), "--check", "--out", str(path)],
                                     cwd=ROOT, text=True, capture_output=True, check=False)
            self.assertEqual(changed.returncode, 1, changed.stdout)
            path.write_text(gen_wrapper.render())
            same = subprocess.run([sys.executable, str(ROUTE / "gen_wrapper.py"), "--check", "--out", str(path)],
                                  cwd=ROOT, text=True, capture_output=True, check=False)
            self.assertEqual(same.returncode, 0, same.stdout)

    def test_one_standard_cell_on_every_signal_pin(self):
        text = gen_wrapper.render()
        flops = re.findall(r"__dffq_1 (\w+) \(\.D\(([^)]+)\), \.CLK\(clk_i\), \.Q\(([^)]+)\)\);", text)
        self.assertEqual(len(flops), 106)
        self.assertEqual(text.count("__clkbuf_8 u_clk_root (.I(clk), .Z(clk_i));"), 1)
        # every macro-side net bit is driven by, or drives, exactly one flop
        macro_side = [q for _, d, q in flops if "_m" in q] + [d for _, d, q in flops if "_m" in d]
        expected = sorted(re.sub(r"^(\w+?)(\[\d+\])?$", lambda m: m.group(1).lower() + "_m" + (m.group(2) or ""), pin)
                          for pin in SIGNALS if pin != "CLK")
        self.assertEqual(sorted(macro_side), expected)
        # and the macro is instantiated once, each port on its own net
        self.assertEqual(len(re.findall(r"\bsram_256x32 u_sram \(", text)), 1)
        for port, net in (("A", "a_m"), ("CEN", "cen_m"), ("GWEN", "gwen_m"), ("CLK", "clk_i"),
                          ("D", "d_m"), ("WEN", "wen_m"), ("Q", "q_m")):
            self.assertIn(f".{port}({net})", text)
        self.assertNotIn("VDD", text.split("module", 1)[1])

    def test_the_def_instantiates_what_the_wrapper_declares(self):
        design = check_route.parse_def(DEF.read_text())
        self.assertEqual(design["design"], gen_wrapper.TOP)
        for name in re.findall(r"__dffq_1 (\w+) \(", gen_wrapper.render()) + ["u_clk_root", gen_wrapper.INSTANCE]:
            self.assertIn(name, design["components"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
