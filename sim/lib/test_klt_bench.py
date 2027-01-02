#!/usr/bin/env python3
"""Offline tests for sim/lib/klt_bench.py, the code the `klt sim` benches share.

Expected values are written out here, not computed with the module: committed
requests, records and verdicts depend on them.

Run: python3 sim/lib/test_klt_bench.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import klt_bench as kb  # noqa: E402

# The ratified matrix: process, then temperature, then supply.
MATRIX = [(p, v, t) for p in ("ff", "tt", "ss") for t in (-40, 25, 125) for v in ("2.97", "3.30", "3.63")]
KEYS = [(p, float(v), t) for p, v, t in MATRIX]
LABELS = [f"{p}/{v}0V/{t}C" for p, v, t in MATRIX]

# One row per cycle. Column 6 is the word Q must read, or None if it is not sampled.
OPS = [("write", 0, 0, 0, 0, 0, None), ("read", 0, 1, 0, 0, 0, 0xDEADBEEF), ("read", 0, 1, 0, 0, 0, 0x12345678)]


def probes(vdd=3.3, **changed) -> list:
    """Every Q bit of OPS at the rail it should read, except the `changed` ones.
    The unsampled write cycle reads all ones, which no verdict may use."""
    words = [0xFFFFFFFF, 0xDEADBEEF, 0x12345678]
    volts = {f"q{b}_op{i}": vdd * (w >> b & 1) for i, w in enumerate(words) for b in range(32)}
    return [{"name": name, "value": v} for name, v in {**volts, **changed}.items() if v != "absent"]


def axes(process, vdd, temp, **extra) -> dict:
    return {"process": process, "supply_v": {"vvdd": vdd}, "temperature_c": temp, **extra}


class Measurements(unittest.TestCase):
    ROWS = [
        {"name": None, "value": 1}, {"value": 1}, "not a row",
        {"name": "text", "value": "0.9065"}, {"name": "float", "value": 0.1}, {"name": "int", "value": 3},
        {"name": "inf", "value": "-inf"}, {"name": "inf_2", "value": math.inf},
        {"name": "nan", "value": Decimal("NaN")},
        {"name": "flag", "value": True}, {"name": "word", "value": "x"},
        {"name": "null", "value": None}, {"name": "none"},
        *[{"name": "twice", "value": v} for v in ("inf", 1)], *[{"name": "thrice", "value": 1}] * 3,
    ]
    MISSING = dict.fromkeys(("inf", "inf_2", "nan", "flag", "word", "null", "none", "twice", "thrice"))

    def test_only_a_unique_finite_number_is_a_value(self):
        corner = {"measurements": self.ROWS}
        self.assertEqual(kb.measurement_values(corner), {"text": 0.9065, "float": 0.1, "int": 3.0, **self.MISSING})
        # A float goes through its text: Decimal(0.1) would be 0.1000000000000000055...
        exact = {"text": Decimal("0.9065"), "float": Decimal("0.1"), "int": Decimal(3), **self.MISSING}
        vals = kb.measurement_values(corner, as_decimal=True)
        self.assertEqual(vals, exact)
        self.assertEqual({type(v) for v in vals.values()}, {Decimal, type(None)})
        for empty in ({}, {"measurements": None}):
            self.assertEqual(kb.measurement_values(empty), {})

    def test_infinity_and_nan_are_kept_only_for_the_names_allowed(self):
        allowed = ("inf", "nan", "flag", "word", "null", "twice")
        for as_decimal, kind in ((False, float), (True, Decimal)):
            vals = kb.measurement_values({"measurements": self.ROWS}, allow_nonfinite=allowed, as_decimal=as_decimal)
            self.assertEqual((vals.pop("inf"), type(vals["nan"])), (kind("-inf"), kind))
            self.assertTrue(math.isnan(vals.pop("nan")))
            self.assertEqual({k for k, v in vals.items() if v is None}, set(self.MISSING) - {"inf", "nan"})

    def test_decimal_keeps_every_digit_the_report_has(self):
        digits = "0.9065000000000000000000000000001"
        corner = json.loads('{"measurements": [{"name": "v", "value": %s}]}' % digits, parse_float=Decimal)
        value = kb.measurement_values(corner, as_decimal=True)["v"]
        self.assertEqual(str(value), digits)
        self.assertIs(value, corner["measurements"][0]["value"])  # not converted again (#2368)

    def test_not_reached_lists_unique_names_and_whether_the_value_is_null(self):
        late = {"status": "not_reached"}
        rows = [
            {"name": "null", "value": None, **late}, {"name": "timed", "value": 1e-9, **late},
            {"name": "flag", "value": True, **late}, {"name": "none", **late}, {"name": "error", "status": "error"},
            {"name": "first", "value": None, **late}, {"name": "first"}, {"name": "last"}, {"name": "last", **late},
            *[{"name": "thrice", "value": None, **late}] * 3,
        ]
        for as_decimal in (False, True):
            seen = {}
            vals = kb.measurement_values({"measurements": rows}, not_reached=seen, as_decimal=as_decimal)
            self.assertEqual(seen, {"null": True, "timed": False, "flag": False, "none": False})
            self.assertEqual({k: float(v) for k, v in vals.items() if v is not None}, {"timed": 1e-9})
            self.assertEqual(kb.measurement_values({"measurements": rows}, as_decimal=as_decimal), vals)


class Words(unittest.TestCase):
    def test_a_bit_is_defined_strictly_outside_20_to_80_percent_of_its_own_supply(self):
        for vdd in (2.97, 3.3, 3.63):
            low, half, high = 0.2 * vdd, vdd / 2, 0.8 * vdd
            for volts, level, bit in (
                (0.0, "low", 0), (math.nextafter(low, 0), "low", 0), (low, "mid", 0), (half, "mid", 0),
                (math.nextafter(half, 9), "mid", 1), (high, "mid", 1), (math.nextafter(high, 9), "high", 1),
            ):
                with self.subTest(vdd=vdd, volts=volts):
                    self.assertEqual(kb.level(volts, vdd), level)
                    self.assertEqual(kb.read_word([0.0] * 31 + [volts], vdd), (bit << 31, int(level == "mid"), 0))
        self.assertEqual(kb.read_word([None, 3.3, None, 3.3], 3.3), (0b1010, 0, 2))

    def test_rows_and_verdict(self):
        a, b = 0xDEADBEEF, 0x12345678
        good_a, good_b = (a, 0, 0, False), (b, 0, 0, False)  # got, undefined bits, unmeasured mask, bad
        weak = {f"q{n}_op{i}": 2.4 for i, w in ((1, a), (2, b)) for n in range(32) if w >> n & 1}
        for name, vdd, measurements, rows, verdict in (
            ("good", 3.3, probes(), [good_a, good_b], ("PASS", 0, 0, 0)),
            ("wrong bit", 3.3, probes(q0_op2=3.3), [good_a, (b | 1, 0, 0, True)], ("FAIL", 1, 0, 0)),
            ("undefined bit", 3.3, probes(q8_op2=1.65), [good_a, (b, 1, 0, True)], ("FAIL", 1, 0, 1)),
            ("null and absent", 3.3, probes(q5_op2=None, q3_op1="absent"),
             [(a ^ 8, 0, 8, False), (b ^ 32, 0, 32, False)], ("OPEN", 0, 2, 0)),
            ("open, but still counted", 3.3, probes(q5_op2=None, q4_op2=None, q0_op2=3.3, q8_op1=1.65),
             [(a, 1, 0, True), (b & ~48 | 1, 0, 48, True)], ("OPEN", 2, 2, 1)),
            ("no measurements", 3.3, None, [(0, 0, 0xFFFFFFFF, False)] * 2, ("OPEN", 0, 64, 0)),
            ("2.4 V at 2.97 V", Decimal("2.97"), probes(**weak), [good_a, good_b], ("PASS", 0, 0, 0)),
            ("2.4 V at 3.63 V", 3.63, probes(**weak), [(a, 24, 0, True), (b, 13, 0, True)], ("FAIL", 2, 0, 37)),
        ):
            with self.subTest(name):
                corner = {"supply_v": {"vvdd": vdd}, "measurements": measurements}
                words = kb.ops_words(corner, OPS)
                self.assertEqual(words, [
                    {"op": i, "expected": want, "got": got, "undefined_bits": undefined,
                     "unmeasured_bits": bin(mask).count("1"), "unknown_bits": mask, "bad": bad}
                    for (i, want), (got, undefined, mask, bad) in zip(((1, a), (2, b)), rows)])
                graded = dict(zip(("status", "words_bad", "unmeasured_bits", "undefined_bits"), verdict))
                self.assertEqual(kb.grade_ops_words(words), graded)
                with patch.object(kb, "_decode_word", wraps=kb._decode_word) as decode:
                    self.assertEqual(kb.grade_ops_corner(corner, OPS), graded)
                self.assertEqual(decode.call_count, 2)  # each word is decoded once (#890)

    def test_a_supplied_index_is_used_even_if_empty(self):
        corner = {"supply_v": {"vvdd": 3.3}, "measurements": probes()}
        self.assertEqual(kb.grade_ops_corner(corner, OPS, vals={})["unmeasured_bits"], 64)
        self.assertEqual([w["unmeasured_bits"] for w in kb.ops_words(corner, OPS, {})], [32, 32])

    def test_nothing_sampled_is_a_pass(self):
        self.assertEqual(kb.ops_q_probes(OPS[:1], self.fail), [])
        self.assertEqual(kb.grade_ops_corner({"supply_v": {"vvdd": 3.3}}, OPS[:1])["status"], "PASS")
        # Only None is unsampled: a word of zero is read, and a write may sit between two reads.
        sparse = [OPS[0], OPS[1], OPS[0], (*OPS[1][:6], 0)]
        self.assertEqual(list(kb.sampled_ops(sparse)), [(1, 0xDEADBEEF), (3, 0)])


class Decks(unittest.TestCase):
    def test_probes_go_by_sample_then_bit_under_the_names_the_grader_reads(self):
        cards = kb.ops_q_probes(OPS, {1: 14.1, 2: 45.0}.__getitem__)  # no time is asked for the write
        self.assertEqual([c["name"] for c in cards], [f"q{b}_op{i}" for i in (1, 2) for b in range(32)])
        self.assertEqual(cards[9], {"name": "q9_op1", "spice": ".meas tran q9_op1 FIND v(Q[9]) AT=14.1n", "unit": "V"})
        self.assertEqual(cards[32]["spice"], ".meas tran q0_op2 FIND v(Q[0]) AT=45n")

    def test_pwl_writes_a_point_pair_at_each_change_only(self):
        for points, ramp, text in (
            ([(-1.0, 1), (19.0, 1), (39.0, 1)], 0.1, "PWL(0 1)"),
            ([(0.0, 0), (6.5, 1), (39.0, 1), (59.0, 0), (1e2, 1)], 0.25,
             "PWL(0 0 6.5n 0 6.75n 1 59n 1 59.25n 0 100n 0 100.25n 1)"),
        ):
            self.assertEqual(kb.pwl(points, ramp), text)

    def test_request_text(self):
        """Compared as JSON text: the key order is the committed requests' byte format."""
        head = ('{"netlist": "../testbench/tb_x.klt.spice", "engine": "ngspice", "models": {"lib": '
                '"$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice"}, "corners": ')
        tail = ('"analysis": {"kind": "tran", "args": "0.02n 205n"}, "measurements": [], '
                '"netlist_source": "schematic", "options": {"timeout_s": %d}}')
        sections = {p: '{"name": "%s", "sections": ["%s"]}' % (p, s)
                    for p, s in (("ff", "ff"), ("tt", "typical"), ("ss", "ss"))}
        matrix = ('{"process": [%s], "supply_v": {"vvdd": [2.97, 3.3, 3.63]}, "temperature_c": [-40, 25, 125]}, '
                  % ", ".join(sections.values()))
        args = ("../testbench/tb_x.klt.spice", "0.02n 205n", [])
        self.assertEqual(json.dumps(kb.base_request(*args)), head + matrix + tail % 1500)
        units = kb.corner_units(iter([("tt", 3.3, 25.5), ("ff", 2.97, -40)]))
        request = kb.base_request(*args, corners=units, timeout_s=900)
        self.assertEqual(json.dumps(request), head + (
            '{"units": [{"process": %(tt)s, "supply_v": {"vvdd": 3.3}, "temperature_c": 25.5}, '
            '{"process": %(ff)s, "supply_v": {"vvdd": 2.97}, "temperature_c": -40}]}, ' % sections) + tail % 900)
        self.assertEqual(kb.base_request(*args, corners={})["corners"], {})
        with self.assertRaisesRegex(KeyError, "^'unknown'$"):
            kb.corner_units([("unknown", 3.3, 25)])
        with tempfile.TemporaryDirectory() as tmp:
            paths = kb.write_deck_and_request(Path(tmp), Path(tmp), request, "* deck\n")
            self.assertEqual([p.name for p in paths], ["tb_x.klt.spice", "x.json"])
            self.assertEqual([p.read_text() for p in paths], ["* deck\n", json.dumps(request, indent=2) + "\n"])


class Corners(unittest.TestCase):
    def test_ratified_matrix(self):
        self.assertEqual(list(kb.matrix_key_ids().items()),
                         [(key, f"{p}_{t}c_{v}v") for key, (p, v, t) in zip(KEYS, MATRIX)])
        self.assertEqual(kb.matrix_keys(), KEYS)
        self.assertEqual(list(kb.matrix_label_keys().items()), list(zip(LABELS, KEYS)))
        self.assertEqual([kb.report_label(p, v, str(t)) for p, v, t in MATRIX], LABELS)

    def test_a_row_near_a_ratified_corner_is_not_that_corner(self):
        for vdd, temp, key, label in (
            (3.3 + 1e-12, 25.0, ("tt", 3.3, 25), "tt/3.300V/25C"),
            ("3.3004", "25", ("tt", 3.3, 25), "tt/3.300V/25C"),
            (3.301, 25, ("tt", 3.301, 25), "tt/3.301V/25C"),
            (3.3, 25.75, ("tt", 3.3, 25.75), "tt/3.300V/25.75C"),
            (3.3, -40.5, ("tt", 3.3, -40.5), "tt/3.300V/-40.5C"),
        ):
            with self.subTest(label):
                self.assertEqual(kb.corner_key(axes("tt", vdd, temp, corner_id="ignored")), key)
                self.assertEqual(kb.report_label(*key), label)
                self.assertEqual(key in kb.matrix_keys(), label in LABELS)

    def test_index_keeps_every_row_of_a_repeated_corner(self):
        a, b, off = axes("tt", 3.3, 25, corner_id="a"), axes("tt", 3.3, 25, corner_id="b"), axes("tt", 3.3, 25.75)
        self.assertEqual(list(kb.index_corners([off, a, b]).items()),
                         [(("tt", 3.3, 25.75), [off]), (("tt", 3.3, 25), [a, b])])
        self.assertEqual(kb.index_corners(None), {})

    def test_repeated_corner_id_is_refused_by_its_text(self):
        # Two names for one corner are not a repeat. One name on two corners is.
        kb.refuse_repeated_corners("h06", [axes("tt", 3.3, 25, corner_id=c) for c in "ab"])
        rows = [axes("tt", 3.3, t, corner_id=c) for t, c in enumerate("bacabb")]
        with self.assertRaises(kb.DuplicateCornerError) as raised:
            kb.refuse_repeated_corners("h06", rows)
        error = raised.exception
        self.assertIsInstance(error, ValueError)
        self.assertEqual((error.tag, error.repeated), ("h06", {"a": 2, "b": 3}))
        self.assertEqual(str(error), "h06: corner_id on more than one row: ['a', 'b']")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(error.print_errors(), 1)
        self.assertEqual(err.getvalue().splitlines(), [
            "ERROR: h06: corner a appears 2 times in one report (one row per corner)",
            "ERROR: h06: corner b appears 3 times in one report (one row per corner)"])

    def test_printed_verdicts(self):
        base = {"words_bad": 1, "unmeasured_bits": 2, "undefined_bits": 3, "klt_status": "error"}
        passed = {**base, "status": "PASS", "wl": {"wlen_1": 1.5}}
        failed, opened = {**base, "status": "FAIL", "wl": {}}, {**base, "status": "OPEN"}
        for verdicts, counts, lines in (
            ({"a": passed, "b": failed, "c": opened}, (1, 1), [
                "RESULT: a v PASS (words_bad=1 unmeasured_bits=2 undefined_bits=3)",
                'WL: {"corner": "a", "variant": "v", "wlen_1": 1.5}',
                "RESULT: b v FAIL (words_bad=1 unmeasured_bits=2)",
                "RESULT: c v OPEN (words_bad=1 unmeasured_bits=2 klt_status=error)",
                "RESULT: v = FAIL over 3 corners"]),
            ({"c": opened}, (0, 1), ["RESULT: c v OPEN (words_bad=1 unmeasured_bits=2 klt_status=error)",
                                     "RESULT: v = OPEN over 1 corners"]),
            ({}, (0, 0), ["RESULT: v = PASS over 0 corners"]),
        ):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(kb.print_variant_verdicts("v", verdicts), counts)
            self.assertEqual(out.getvalue().splitlines(), lines)


if __name__ == "__main__":
    unittest.main()
