#!/usr/bin/env python3
"""Offline contract tests for sim/lib/klt_bench.py (#388).

No ngspice, no PDK, no fleet. klt_bench owns the `klt sim` request skeleton
and the Q-word defined-bit rule that the three macro-netlist benches
(macro-smoke, access-power, min-clock-pulse) previously copied, so these tests
pin the rule itself: the strictly-outside-20% definedness band against the
corner's own VDD (a probe exactly on 0.2*VDD or 0.8*VDD is undefined), the
VDD/2 bit decision (a tie reads 0), the unmeasured-bit fail-closed counting,
the `q{b}_{suffix}` FIND emitter's exact card text and ordering, and the
request skeleton's literal values and key order -- the order is what keeps
every bench's committed request JSON byte-identical across the switch.

Since #521 klt_bench also owns the OPS-walking corner loop around that rule
(`grade_ops_corner`, previously copied between smoke.py and pulse.py), so
`GradeOpsCornerTest` pins its OPEN > FAIL > PASS roll, the unsampled-row
skip, the fail-closed verdict for a corner carrying no measurements, and the
emit/parse round trip with `q_probes`.

Since #582 it owns the report side of the corner matrix too (`corner_key`,
`matrix_keys`, `index_corners`): the identity a report corner is joined to
the ratified matrix by, shared by the access-power and macro-timing graders.
`CornerIndexTest` pins that the identity is the three numeric axes at
millivolt precision (never the label, never a two-decimal supply string, so
3.301 V is not the 3.300 V row), that the temperature is the number the report
carries (#841: 25 and 25.0 are one key, 25.75 C is not the 25 C row and
-40.5 C is not the -40 C row), that the expected keys are the ratified
matrix in its own order, and that the index keeps every copy of a repeated
corner instead of letting the last one win.

Since #611 it owns the label a report corner carries too (`report_label`):
`ReportLabelTest` pins the spelling of all 27 labels -- what access-power and
macro-timing each hand-built before -- that a `corner_key`'s numbers and
the matrix's text axes spell the same label, and that a fractional
temperature is spelled in full rather than as the grid point beside it.

Since #843 it also hands out the per-word rows that verdict is the rollup of
(`ops_words`): `OpsWordsTest` pins one row per sampled OPS row, the word
actually read beside the expected one, and that `grade_ops_corner` is exactly
their sum -- so a grader that prints the words behind a verdict (smoke.py
`check-klt --words`) can never print a row that disagrees with it.

Since #890 that sum is a function of the rows on their own (`grade_ops_words`),
so the grader that prints them rolls them up where it stands instead of walking
the corner's probes a second time through `grade_ops_corner`: `GradeOpsWordsTest`
pins the OPEN > FAIL > PASS roll on literal rows and that it reads no probe of
its own, and `GradeOpsCornerTest` that the corner entry point the pulse and
timing graders call is one reconstruction rolled up by it.

Since #895 a row carries `unknown_bits` too, the mask of its unmeasured bits
-- the mask `bad` is judged under, handed out with the row -- so a grader that
counts wrong bits by direction off the rows (bl_load.py) leaves exactly the
bits out of its counts that the verdict leaves out of `bad`, without rebuilding
a word to find them; `OpsWordsTest` pins the mask beside `unmeasured_bits`.

Since #1043 it owns the guard behind a repeated-corner refusal too
(`refuse_repeated_corners`, `DuplicateCornerError`), which the min-clock-pulse
and clock-pattern graders each counted for themselves:
`DuplicateCornerGuardTest` pins that it counts the raw `corner_id` string --
never the numeric axes `index_corners` joins on, so two labels at one corner
pass and one label on two corners is a repeat -- that a short report passes,
and that every repeated id is raised with its row count and printed on stderr.

Since #1042 it owns the 0..1 stimulus edge too (`pwl`), the loop four benches
each copied to write a `PWL(...)` source: `PwlTest` pins the exact card text
-- the first breakpoint's level held from time zero, a point pair at each
change and nothing at a breakpoint that repeats the level -- and that the ramp
is the argument, so no bench's `TRISE` is baked into the shared module.

Run: python3 sim/lib/test_klt_bench.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))

import corner_matrix as cm  # noqa: E402
import klt_bench  # noqa: E402

VDD = 3.3


def ideal_word(word):
    """32 probe voltages that read `word` unambiguously at any VDD: the rail
    itself for 1 bits, 0.0 V for 0 bits."""
    return [VDD if (word >> b) & 1 else 0.0 for b in range(32)]


class MeasurementValuesTest(unittest.TestCase):
    def test_nonfinite_values_require_an_exact_name_opt_in(self):
        corner = {"measurements": [
            {"name": "q_read", "value": "-inf"},
            {"name": "q_read_extra", "value": "inf"},
            {"name": "sample", "value": "3.3"},
        ]}
        expected = {"q_read": None, "q_read_extra": None, "sample": 3.3}
        self.assertEqual(klt_bench.measurement_values(corner), expected)
        self.assertEqual(
            klt_bench.measurement_values(corner, allow_nonfinite=("q_read",)),
            {**expected, "q_read": float("-inf")},
        )

    def test_opt_in_still_requires_one_numeric_value(self):
        for values in ((None,), (True,), ("invalid",), ("inf", -1), (-1, "inf")):
            with self.subTest(values=values):
                corner = {"measurements": [{"name": "q_read", "value": v} for v in values]}
                self.assertEqual(
                    klt_bench.measurement_values(corner, allow_nonfinite=("q_read",)),
                    {"q_read": None},
                )


    def test_not_reached_names_are_collected_only_when_unique(self):
        def row(name, status, value=None):
            return {"name": name, "value": value, "status": status}

        corner = {"measurements": [
            row("once", "not_reached"),
            row("timed", "not_reached", 1e-9),
            row("bool", "not_reached", True),
            {"name": "absent_value", "status": "not_reached"},
            row("errored", "error"),
            row("status_first", "not_reached"), row("status_first", "error"),
            row("status_last", "error"), row("status_last", "not_reached"),
            *[row("identical", "not_reached")] * 2,
            *[row("thrice", "not_reached")] * 3,
            row(None, "not_reached"),
            "malformed",
        ]}
        never = {}
        vals = klt_bench.measurement_values(corner, not_reached=never)
        self.assertEqual(never, {"once": True, "timed": False, "bool": False, "absent_value": False})
        self.assertEqual(vals, klt_bench.measurement_values(corner))
        self.assertEqual(vals["timed"], 1e-9)

    def test_decimal_index_reuses_a_decoded_sample(self):
        # As a binary float this literal becomes 0.9065.
        literal = "0.9065000000000000000000000000001"
        text = '{"measurements": [{"name": "vmin", "value": %s}, {"name": "count", "value": 3}]}' % literal
        corner = json.loads(text, parse_float=Decimal)
        decoded = corner["measurements"][0]["value"]
        vals = klt_bench.measurement_values(corner, as_decimal=True)
        self.assertIs(vals["vmin"], decoded)
        self.assertEqual(str(vals["vmin"]), literal)
        # The decoder leaves a JSON integer as an int, which converts through its text.
        self.assertEqual((type(vals["count"]), vals["count"]), (Decimal, 3))
        # The float index is built from the same rows and stays a float.
        self.assertEqual(klt_bench.measurement_values(corner), {"vmin": 0.9065, "count": 3.0})

    def test_decimal_index_converts_a_float_through_its_text(self):
        corner = {"measurements": [{"name": "sample", "value": 0.1}, {"name": "text", "value": "0.9065"}]}
        vals = klt_bench.measurement_values(corner, as_decimal=True)
        self.assertEqual(vals, {"sample": Decimal("0.1"), "text": Decimal("0.9065")})
        self.assertEqual([type(v) for v in vals.values()], [Decimal, Decimal])
        # Not the binary expansion 0.1000000000000000055511151231257827...
        self.assertNotEqual(vals["sample"], Decimal(0.1))

    def test_decimal_index_filters_reused_and_converted_values_alike(self):
        for text in ("Infinity", "-Infinity", "NaN"):
            for raw in (Decimal(text), float(text)):
                with self.subTest(raw=raw):
                    corner = {"measurements": [{"name": "q_read", "value": raw}]}
                    self.assertEqual(klt_bench.measurement_values(corner, as_decimal=True), {"q_read": None})
                    kept = klt_bench.measurement_values(
                        corner, as_decimal=True, allow_nonfinite=("q_read",))["q_read"]
                    self.assertIs(type(kept), Decimal)
                    self.assertEqual(str(kept), text)
        corner = {"measurements": [
            {"name": "twice", "value": Decimal("1.5")}, {"name": "twice", "value": Decimal("1.5")},
            {"name": "flag", "value": True},
            {"name": "invalid", "value": "invalid"},
            {"name": "late", "value": None, "status": "not_reached"},
            {"name": "timed", "value": Decimal("1e-9"), "status": "not_reached"},
        ]}
        never = {}
        vals = klt_bench.measurement_values(corner, as_decimal=True, not_reached=never)
        self.assertEqual(vals, {"twice": None, "flag": None, "invalid": None, "late": None,
                                "timed": Decimal("1e-9")})
        self.assertEqual(never, {"late": True, "timed": False})


class ReadWordTest(unittest.TestCase):
    """The defined-bit rule, at and around both boundaries."""

    def test_ideal_rails_rebuild_the_word(self):
        word, undefined, unmeasured = klt_bench.read_word(ideal_word(0xDEADBEEF), VDD)
        self.assertEqual((word, undefined, unmeasured), (0xDEADBEEF, 0, 0))

    def test_levels_and_word_bits_at_both_strict_limits(self):
        for supply in cm.VDDS:
            vdd = float(supply)
            low, high = 0.2 * vdd, 0.8 * vdd
            for sample, level, bit in (
                (math.nextafter(low, -math.inf), "low", 0),
                (low, "mid", 0),
                (math.nextafter(low, math.inf), "mid", 0),
                (math.nextafter(high, -math.inf), "mid", 1),
                (high, "mid", 1),
                (math.nextafter(high, math.inf), "high", 1),
            ):
                with self.subTest(vdd=vdd, sample=sample):
                    self.assertEqual(klt_bench.level(sample, vdd), level)
                    word = klt_bench.read_word([sample] + [0.0] * 31, vdd)
                    self.assertEqual(word, (bit, int(level == "mid"), 0))

    def test_exactly_half_vdd_reads_zero(self):
        bits = ideal_word(0x0)
        bits[11] = VDD / 2  # the tie is not > VDD/2, so the bit reads 0
        word, undefined, _ = klt_bench.read_word(bits, VDD)
        self.assertEqual((word >> 11) & 1, 0)
        self.assertEqual(undefined, 1)  # mid-rail is inside the undefined band

    def test_just_above_half_vdd_reads_one(self):
        bits = ideal_word(0x0)
        bits[11] = VDD / 2 + 1e-9
        word, _, _ = klt_bench.read_word(bits, VDD)
        self.assertEqual((word >> 11) & 1, 1)

    def test_band_scales_with_that_corners_own_vdd(self):
        # The same absolute voltage is defined-low at 3.3 V and undefined at
        # 2.97 V: grading is against the corner's own supply, never a global.
        v = 0.62  # strictly below 20% of 3.3 V (0.66), at/above 20% of 2.97 V (0.594)
        self.assertLess(v, 0.2 * VDD)
        self.assertGreaterEqual(v, 0.2 * 2.97)
        bits = ideal_word(0x0)
        bits[0] = v
        _, undefined_low_vdd, _ = klt_bench.read_word(bits, VDD)
        _, undefined_at_297, _ = klt_bench.read_word(bits, 2.97)
        self.assertEqual(undefined_low_vdd, 0)
        self.assertEqual(undefined_at_297, 1)

    def test_unmeasured_bit_is_counted_and_contributes_zero(self):
        expected = 0xDEADBEEF & ~(1 << 5)
        bits = ideal_word(0xDEADBEEF)
        bits[5] = None
        word, undefined, unmeasured = klt_bench.read_word(bits, VDD)
        self.assertEqual((word, undefined, unmeasured), (expected, 0, 1))

    def test_all_unmeasured_is_an_empty_word(self):
        self.assertEqual(klt_bench.read_word([None] * 32, VDD), (0, 0, 32))


class QProbesTest(unittest.TestCase):
    """The FIND v(Q[b]) emitter: exact card text, 32 per sample, ordered."""

    def test_exact_card_text(self):
        probe = klt_bench.q_probes([("op3", 45.0)])[0]
        self.assertEqual(
            probe,
            {
                "name": "q0_op3",
                "spice": ".meas tran q0_op3 FIND v(Q[0]) AT=45n",
                "unit": "V",
            },
        )

    def test_at_time_uses_g_formatting(self):
        probes = klt_bench.q_probes([("rd", 14.1)])
        self.assertEqual(probes[9]["spice"], ".meas tran q9_rd FIND v(Q[9]) AT=14.1n")

    def test_32_bits_per_sample_in_sample_then_bit_order(self):
        probes = klt_bench.q_probes([("op1", 25.0), ("rd", 45.0)])
        self.assertEqual(len(probes), 64)
        self.assertEqual([p["name"] for p in probes[:2]], ["q0_op1", "q1_op1"])
        self.assertEqual(probes[31]["name"], "q31_op1")
        self.assertEqual(probes[32]["name"], "q0_rd")
        self.assertEqual(probes[63]["name"], "q31_rd")

    def test_suffix_prefixes_the_bit_index_not_the_other_way(self):
        probes = klt_bench.q_probes([("x", 1.0)])
        self.assertEqual(probes[12]["name"], "q12_x")


class PwlTest(unittest.TestCase):
    """The 0..1 stimulus emitter (#1042): the level held from zero, a point
    pair per change, the ramp from the argument."""

    def test_exact_card_text(self):
        self.assertEqual(klt_bench.pwl([(0.0, 1), (19.0, 0), (59.0, 1)], 0.1), "PWL(0 1 19n 1 19.1n 0 59n 0 59.1n 1)")

    def test_first_breakpoint_gives_the_level_held_from_zero_not_its_time(self):
        self.assertEqual(klt_bench.pwl([(-1.0, 0), (19.0, 1)], 0.1), "PWL(0 0 19n 0 19.1n 1)")

    def test_a_breakpoint_repeating_the_level_emits_nothing(self):
        self.assertEqual(klt_bench.pwl([(0.0, 1), (19.0, 1), (39.0, 1)], 0.1), "PWL(0 1)")

    def test_a_change_back_chains_from_the_level_last_reached(self):
        self.assertEqual(
            klt_bench.pwl([(0.0, 0), (19.0, 1), (39.0, 1), (59.0, 0), (79.0, 1)], 0.1),
            "PWL(0 0 19n 0 19.1n 1 59n 1 59.1n 0 79n 0 79.1n 1)",
        )

    def test_ramp_time_is_the_argument(self):
        self.assertEqual(klt_bench.pwl([(0.0, 0), (19.0, 1)], 0.25), "PWL(0 0 19n 0 19.25n 1)")

    def test_times_use_g_formatting(self):
        self.assertEqual(klt_bench.pwl([(0.0, 0), (6.5, 1), (1e2, 0)], 0.1), "PWL(0 0 6.5n 0 6.6n 1 100n 1 100.1n 0)")


class BaseRequestTest(unittest.TestCase):
    """The skeleton: literal values, and the key order the JSONs serialise."""

    def test_literal_skeleton(self):
        req = klt_bench.base_request("../testbench/tb.klt.spice", "0.02n 205n", [])
        self.assertEqual(
            req,
            {
                "netlist": "../testbench/tb.klt.spice",
                "engine": "ngspice",
                "models": {"lib": klt_bench.MODELS_LIB},
                "corners": klt_bench.corners_block(),
                "analysis": {"kind": "tran", "args": "0.02n 205n"},
                "measurements": [],
                "netlist_source": "schematic",
                "options": {"timeout_s": klt_bench.TIMEOUT_S},
            },
        )

    def test_supplied_corners_skip_default_axes(self):
        corners = {"units": []}
        with patch.object(klt_bench, "corners_block") as default_axes:
            req = klt_bench.base_request("n", "a", [], corners=corners)
        default_axes.assert_not_called()
        self.assertIs(req["corners"], corners)

    def test_supplied_timeout(self):
        req = klt_bench.base_request("n", "a", [], timeout_s=900)
        self.assertEqual(req["options"], {"timeout_s": 900})

    def test_key_order_is_the_committed_json_order(self):
        """json.dumps preserves dict insertion order, so this order IS the
        committed requests' byte format."""
        req = klt_bench.base_request("n", "a", [])
        self.assertEqual(
            list(req),
            [
                "netlist",
                "engine",
                "models",
                "corners",
                "analysis",
                "measurements",
                "netlist_source",
                "options",
            ],
        )

    def test_shared_constants_are_the_ones_the_copies_carried(self):
        self.assertEqual(
            klt_bench.MODELS_LIB,
            "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice",
        )
        self.assertEqual(klt_bench.TIMEOUT_S, 1500)

    def test_corners_block_is_the_ratified_matrix(self):
        block = klt_bench.corners_block()
        self.assertEqual(
            block["process"],
            [{"name": p, "sections": [cm.LIB_SECTION[p]]} for p in cm.PROCESSES],
        )
        self.assertEqual(block["supply_v"]["vvdd"], [float(v) for v in cm.VDDS])
        self.assertEqual(block["temperature_c"], [int(t) for t in cm.TEMPS])
        self.assertEqual(
            len(block["process"]) * len(block["temperature_c"]) * len(block["supply_v"]["vvdd"]),
            len(cm.corner_ids()),
        )


class CornerUnitsTest(unittest.TestCase):
    def test_explicit_units_skip_default_axes_and_keep_caller_order(self):
        keys = [("tt", 3.3, 25.5), ("ff", 2.97, -40)]
        with patch.object(klt_bench, "corners_block", side_effect=AssertionError):
            self.assertEqual(klt_bench.corner_units([]), {"units": []})
            units = klt_bench.corner_units(iter(keys))["units"]
        self.assertEqual(
            [(u["process"]["name"], u["supply_v"]["vvdd"], u["temperature_c"]) for u in units],
            keys,
        )

    def test_process_descriptors_are_shared_only_within_a_request(self):
        keys = [("tt", 3.3, 25), ("tt", 3.63, 125)]
        first, second = klt_bench.corner_units(keys)["units"]
        self.assertIs(first["process"], second["process"])
        other = klt_bench.corner_units(keys)["units"][0]
        self.assertIsNot(first["process"], other["process"])
        self.assertIsNot(first["process"]["sections"], other["process"]["sections"])

    def test_unknown_process_raises_key_error(self):
        with self.assertRaises(KeyError) as error:
            klt_bench.corner_units([("unknown", 3.3, 25)])
        self.assertEqual(error.exception.args, ("unknown",))


# The OPS shape grade_ops_corner walks, in smoke.py's row shape: only column 6
# (the word Q must read after that cycle, or None when Q is not sampled in it)
# is graded; row 0 is an unsampled write.
OPS = [
    ("write A7", 0, 0, 0xA7, 0xDEADBEEF, 0x00000000, None),
    ("read A7", 0, 1, 0xA7, 0x00000000, 0xFFFFFFFF, 0xDEADBEEF),
    ("read 3C", 0, 1, 0x3C, 0x00000000, 0xFFFFFFFF, 0x12345678),
]
WORDS = (0xDEADBEEF, 0x12345678)


def corner(measurements, vdd=VDD, **extra) -> dict:
    """A report corner in the klt-sim-report shape."""
    c = {"corner_id": "tt_25c_3.30v", "supply_v": {"vvdd": vdd}, "measurements": measurements}
    c.update(extra)
    return c


def rail_probes(i: int, word: int, vdd=VDD) -> list:
    """The 32 `q{b}_op{i}` probes of OPS row i, reading `word` rail-clean."""
    return [
        {"name": f"q{b}_op{i}", "value": vdd if (word >> b) & 1 else 0.0, "unit": "V"}
        for b in range(32)
    ]


def both_words(vdd=VDD) -> list:
    """OPS rows 1 and 2, both rail-clean: the all-passing corner."""
    return rail_probes(1, WORDS[0], vdd) + rail_probes(2, WORDS[1], vdd)


class OpsQProbesTest(unittest.TestCase):
    def test_sparse_schedule_round_trip(self):
        write, read_a7, read_3c = OPS
        ops = [write, read_a7, write, read_3c[:6] + (0,)]
        self.assertEqual(list(klt_bench.sampled_ops(ops)), [(1, WORDS[0]), (3, 0)])

        # Only sampled cycles have a time. A lookup for either write cycle fails.
        times = {1: 14.5, 3: 57.0}
        probes = klt_bench.ops_q_probes(ops, times.__getitem__)
        self.assertEqual(probes, klt_bench.q_probes([("op1", 14.5), ("op3", 57.0)]))

        values = ideal_word(WORDS[0]) + ideal_word(0)
        measurements = [{**probe, "value": v} for probe, v in zip(probes, values)]
        rows = klt_bench.ops_words(corner(measurements), ops)
        self.assertEqual([(r["op"], r["got"]) for r in rows], [(1, WORDS[0]), (3, 0)])
        self.assertEqual(klt_bench.grade_ops_words(rows)["status"], "PASS")

    def test_no_sampled_cycles(self):
        for ops in ([], [OPS[0]]):
            with self.subTest(ops=ops):
                self.assertEqual(klt_bench.ops_q_probes(ops, self.fail), [])
                self.assertEqual(klt_bench.ops_words(corner([]), ops), [])


class GradeOpsCornerTest(unittest.TestCase):
    """The OPS-walking corner loop over sampled words (#521): the OPEN > FAIL >
    PASS roll, the unsampled-row skip, and the q_probes naming it parses."""

    def verdict(self, measurements, vdd=VDD) -> dict:
        return klt_bench.grade_ops_corner(corner(measurements, vdd), OPS)

    def test_every_sampled_word_matching_is_pass(self):
        stray = {"name": "q_write", "value": -1.2e-15, "unit": "C"}  # not a Q probe
        v = self.verdict(both_words() + [stray])
        self.assertEqual(v, {"status": "PASS", "words_bad": 0, "unmeasured_bits": 0, "undefined_bits": 0})

    def test_expected_word_mismatch_is_fail(self):
        probes = rail_probes(1, WORDS[0]) + rail_probes(2, WORDS[1] ^ 1)  # bit 0 flipped
        v = self.verdict(probes)
        self.assertEqual(v["status"], "FAIL")
        self.assertEqual(v["words_bad"], 1)
        self.assertEqual((v["unmeasured_bits"], v["undefined_bits"]), (0, 0))

    def test_one_unmeasured_bit_is_open(self):
        probes = both_words()
        probes[32 + 5]["value"] = None  # q5_op2 carries no value
        v = self.verdict(probes)
        self.assertEqual(v["status"], "OPEN")
        self.assertEqual(v["unmeasured_bits"], 1)
        self.assertEqual(v["words_bad"], 0)

    def test_missing_probe_is_unmeasured_too(self):
        v = self.verdict(both_words()[:-1])  # q31_op2 absent from the report
        self.assertEqual((v["status"], v["unmeasured_bits"]), ("OPEN", 1))

    def test_unsampled_row_is_skipped(self):
        """Row 0 has no expected word, so its probes -- here a word that
        would mismatch -- are neither required nor graded."""
        v = self.verdict(rail_probes(0, 0x00000000) + both_words())
        self.assertEqual(v, self.verdict(both_words()))
        self.assertEqual(v["status"], "PASS")

    def test_one_undefined_bit_is_counted_bad(self):
        probes = both_words()
        probes[32 + 9]["value"] = VDD / 2  # mid-rail: undefined
        v = self.verdict(probes)
        self.assertEqual(v["status"], "FAIL")
        self.assertEqual((v["words_bad"], v["undefined_bits"]), (1, 1))

    def test_open_corner_counts_mismatches_in_measured_bits(self):
        probes = both_words()
        probes[3]["value"] = None  # q3_op1 unmeasured
        probes[32 + 4]["value"] = None  # q4_op2 unmeasured
        probes[32]["value"] = VDD  # q0_op2 reads 1 where 0x12345678 has 0
        v = self.verdict(probes)
        self.assertEqual(v, {"status": "OPEN", "words_bad": 1, "unmeasured_bits": 2, "undefined_bits": 0})

    def test_undefined_bit_is_bad_even_in_an_open_corner(self):
        probes = both_words()
        probes[9]["value"] = VDD / 2  # undefined: bad regardless of missing
        probes[32 + 5]["value"] = None  # unmeasured: makes the corner OPEN
        v = self.verdict(probes)
        self.assertEqual(v, {"status": "OPEN", "words_bad": 1, "unmeasured_bits": 1, "undefined_bits": 1})

    def test_corner_without_measurements_is_open_not_a_crash(self):
        """smoke.py's copy indexed c["measurements"] and raised KeyError; the
        shared grader takes pulse.py's defensive form, so such a corner fails
        closed as OPEN (the one deliberate behaviour change of #521)."""
        absent = {k: v for k, v in corner([]).items() if k != "measurements"}
        for c in (corner(None), corner([]), absent):
            with self.subTest(corner=c):
                v = klt_bench.grade_ops_corner(c, OPS)
                self.assertEqual((v["status"], v["unmeasured_bits"], v["words_bad"]), ("OPEN", 64, 0))

    def test_grades_against_the_corner_s_own_vdd(self):
        probes = both_words(vdd=2.97)
        for m in probes:
            if m["value"]:
                m["value"] = 2.40  # a weak 1: above 0.8*2.97 V, inside the band at 3.63 V
        v = self.verdict(probes, vdd=2.97)
        self.assertEqual((v["status"], v["undefined_bits"]), ("PASS", 0))
        v = self.verdict(probes, vdd=3.63)
        ones = sum(bin(w).count("1") for w in WORDS)
        self.assertEqual((v["status"], v["words_bad"], v["undefined_bits"]), ("FAIL", 2, ones))

    def test_grades_the_names_q_probes_emits(self):
        """Emit/parse round trip: measurements named by q_probes, valued by
        the emitter's documented sample-then-bit ordering rather than by
        re-parsing the names, grade PASS -- so the two halves of the
        `q{b}_op{i}` convention cannot drift apart."""
        probes = []
        for k, m in enumerate(klt_bench.q_probes([("op1", 14.0), ("op2", 34.0)])):
            word, b = WORDS[k // 32], k % 32
            probes.append({**m, "value": VDD if (word >> b) & 1 else 0.0})
        self.assertEqual(self.verdict(probes), {"status": "PASS", "words_bad": 0, "unmeasured_bits": 0, "undefined_bits": 0})

    def test_is_one_reconstruction_rolled_up_by_grade_ops_words(self):
        """The streaming verdict decodes each sampled word once and agrees
        with a rollup of the diagnostic rows."""
        cases = [
            ("pass", both_words()),
            ("fail", rail_probes(1, WORDS[0]) + rail_probes(2, WORDS[1] ^ 1)),
            ("open", both_words()[:-1]),
            ("unmeasured", None),
        ]
        for name, probes in cases:
            with self.subTest(case=name):
                with patch.object(klt_bench, "_decode_word", wraps=klt_bench._decode_word) as decode:
                    v = klt_bench.grade_ops_corner(corner(probes), OPS)
                self.assertEqual(decode.call_count, len(WORDS))
                self.assertEqual(v, klt_bench.grade_ops_words(klt_bench.ops_words(corner(probes), OPS)))

    def test_rollup_decodes_rows_on_demand_from_supplied_index(self):
        rollup = klt_bench.grade_ops_words
        with patch.object(klt_bench, "_decode_word", wraps=klt_bench._decode_word) as decode:
            def consume(rows):
                decode.assert_not_called()
                return rollup(rows)

            with patch.object(klt_bench, "grade_ops_words", side_effect=consume):
                verdict = klt_bench.grade_ops_corner(corner(both_words()), OPS, vals={})
        self.assertEqual(verdict, {"status": "OPEN", "words_bad": 0, "unmeasured_bits": 64, "undefined_bits": 0})


class OpsWordsTest(unittest.TestCase):
    """The per-word rows `grade_ops_corner` rolls up (#843): what a grader
    prints when it shows the words behind a verdict, so a printed row can
    never disagree with the verdict printed beside it."""

    def rows(self, measurements, vdd=VDD) -> list:
        return klt_bench.ops_words(corner(measurements, vdd), OPS)

    def test_one_row_per_sampled_op_with_the_word_it_read(self):
        self.assertEqual(
            self.rows(both_words()),
            [
                {"op": 1, "expected": WORDS[0], "got": WORDS[0], "undefined_bits": 0, "unmeasured_bits": 0, "unknown_bits": 0, "bad": False},
                {"op": 2, "expected": WORDS[1], "got": WORDS[1], "undefined_bits": 0, "unmeasured_bits": 0, "unknown_bits": 0, "bad": False},
            ],
        )

    def test_unknown_bits_is_the_mask_of_the_unmeasured_bits(self):
        """The mask `bad` is judged under, on the row (#895): one bit per probe
        without a value, absent or carried as None -- a probe with a value is
        not unknown, defined or not -- and as many bits set as
        `unmeasured_bits` counts."""
        probes = both_words()
        probes.pop(32 + 4)  # q4_op2 absent from the report
        probes[9]["value"] = None  # q9_op1 carried without a value
        probes[31]["value"] = VDD / 2  # q31_op1 measured but undefined
        rows = self.rows(probes)
        self.assertEqual([r["unknown_bits"] for r in rows], [1 << 9, 1 << 4])
        self.assertEqual((rows[0]["undefined_bits"], rows[0]["unmeasured_bits"]), (1, 1))
        for r in rows:
            self.assertEqual(r["unknown_bits"].bit_count(), r["unmeasured_bits"])
        for r in klt_bench.ops_words(corner(None), OPS):
            self.assertEqual((r["unknown_bits"], r["unmeasured_bits"]), (0xFFFFFFFF, 32))

    def test_unsampled_row_yields_no_row(self):
        self.assertEqual(self.rows(rail_probes(0, 0xFFFFFFFF) + both_words()), self.rows(both_words()))

    def test_mismatching_word_is_bad_and_shows_what_was_read(self):
        rows = self.rows(rail_probes(1, WORDS[0]) + rail_probes(2, WORDS[1] ^ (1 << 8)))
        self.assertEqual(
            (rows[1]["got"], rows[1]["expected"], rows[1]["undefined_bits"], rows[1]["bad"]),
            (WORDS[1] ^ (1 << 8), WORDS[1], 0, True),
        )
        self.assertEqual((rows[0]["got"], rows[0]["bad"]), (WORDS[0], False))

    def test_undefined_bit_makes_its_word_bad(self):
        probes = both_words()
        probes[9]["value"] = VDD / 2  # mid-rail: reads 0, which WORDS[0] happens to have there
        rows = self.rows(probes)
        self.assertEqual((rows[0]["undefined_bits"], rows[0]["unmeasured_bits"], rows[0]["bad"]), (1, 0, True))
        self.assertEqual((rows[1]["undefined_bits"], rows[1]["bad"]), (0, False))

    def test_unmeasured_bit_reads_zero_and_alone_leaves_the_word_good(self):
        probes = both_words()
        probes[32 + 5]["value"] = None  # WORDS[1] has a 1 in bit 5: unmeasured, it reads 0
        rows = self.rows(probes)
        self.assertEqual(
            (rows[1]["got"], rows[1]["expected"], rows[1]["unmeasured_bits"], rows[1]["bad"]),
            (WORDS[1] & ~(1 << 5), WORDS[1], 1, False),
        )

    def test_unmeasured_bit_hides_a_mismatch_only_under_that_bit(self):
        """A missing probe is not held against the word (it makes the corner
        OPEN instead); every measured bit still is."""
        probes = both_words()
        probes[32 + 5]["value"] = None
        probes[32]["value"] = VDD  # WORDS[1] has a 0 in bit 0
        rows = self.rows(probes)
        self.assertEqual((rows[1]["got"], rows[1]["unmeasured_bits"], rows[1]["bad"]), (WORDS[1] ^ (1 << 5) | 1, 1, True))

    def test_corner_without_measurements_yields_every_word_unmeasured(self):
        rows = klt_bench.ops_words(corner(None), OPS)
        self.assertEqual([(r["op"], r["got"], r["unmeasured_bits"], r["bad"]) for r in rows], [(1, 0, 32, False), (2, 0, 32, False)])

    def test_verdict_is_the_rollup_of_the_rows(self):
        probes = both_words()
        probes[3]["value"] = None
        probes[9]["value"] = VDD / 2
        probes[32 + 4]["value"] = None
        probes[32]["value"] = VDD
        rows = self.rows(probes)
        v = klt_bench.grade_ops_corner(corner(probes), OPS)
        self.assertEqual(
            v,
            {
                "status": "OPEN",
                "words_bad": sum(r["bad"] for r in rows),
                "unmeasured_bits": sum(r["unmeasured_bits"] for r in rows),
                "undefined_bits": sum(r["undefined_bits"] for r in rows),
            },
        )
        self.assertEqual((v["words_bad"], v["unmeasured_bits"], v["undefined_bits"]), (2, 2, 1))


def word_row(op: int, expected: int, **fields) -> dict:
    """One `ops_words` row for `GradeOpsWordsTest`: the word read back as
    expected and fully measured, except where a field says otherwise."""
    row = {"op": op, "expected": expected, "got": expected, "undefined_bits": 0, "unmeasured_bits": 0, "unknown_bits": 0, "bad": False}
    return {**row, **fields}


class GradeOpsWordsTest(unittest.TestCase):
    """The rollup on its own (#890): `grade_ops_words` is the four-field
    verdict as a function of `ops_words`' rows, so a grader that already
    holds them (smoke.py `check-klt --words`) rolls them up where they stand
    instead of reconstructing the corner a second time."""

    CLEAN = {"status": "PASS", "words_bad": 0, "unmeasured_bits": 0, "undefined_bits": 0}

    def test_good_rows_pass_with_nothing_counted(self):
        rows = [word_row(1, WORDS[0]), word_row(2, WORDS[1])]
        self.assertEqual(klt_bench.grade_ops_words(rows), self.CLEAN)

    def test_no_rows_pass_with_nothing_counted(self):
        """An OPS table with no sampled row sums to no evidence against it."""
        self.assertEqual(klt_bench.grade_ops_words([]), self.CLEAN)

    def test_bad_rows_are_counted_and_fail(self):
        rows = [
            word_row(1, WORDS[0]),
            word_row(2, WORDS[1], got=WORDS[1] ^ 1, bad=True),
            word_row(3, WORDS[0], undefined_bits=2, bad=True),
        ]
        self.assertEqual(
            klt_bench.grade_ops_words(rows),
            {"status": "FAIL", "words_bad": 2, "unmeasured_bits": 0, "undefined_bits": 2},
        )

    def test_an_unmeasured_bit_opens_the_corner_over_a_fail(self):
        rows = [word_row(1, WORDS[0], unmeasured_bits=3), word_row(2, WORDS[1], got=WORDS[1] ^ 1, bad=True)]
        self.assertEqual(
            klt_bench.grade_ops_words(rows),
            {"status": "OPEN", "words_bad": 1, "unmeasured_bits": 3, "undefined_bits": 0},
        )

    def test_every_count_is_a_sum_over_the_rows(self):
        rows = [
            word_row(1, WORDS[0], undefined_bits=1, bad=True),
            word_row(2, WORDS[1], undefined_bits=2, unmeasured_bits=5, bad=True),
            word_row(3, WORDS[0], unmeasured_bits=1),
        ]
        self.assertEqual(
            klt_bench.grade_ops_words(rows),
            {"status": "OPEN", "words_bad": 2, "unmeasured_bits": 6, "undefined_bits": 3},
        )

    def test_report_rows_roll_to_the_verdicts_the_corner_grader_gives(self):
        """Through `ops_words`' real rows, to explicit verdicts: the counts
        `GradeOpsCornerTest` pins for the same probes."""
        flipped = rail_probes(1, WORDS[0]) + rail_probes(2, WORDS[1] ^ 1)
        cases = [
            ("pass", both_words(), self.CLEAN),
            ("fail", flipped, {"status": "FAIL", "words_bad": 1, "unmeasured_bits": 0, "undefined_bits": 0}),
            ("open", both_words()[:-1], {"status": "OPEN", "words_bad": 0, "unmeasured_bits": 1, "undefined_bits": 0}),
        ]
        for name, probes, expected in cases:
            with self.subTest(case=name):
                self.assertEqual(klt_bench.grade_ops_words(klt_bench.ops_words(corner(probes), OPS)), expected)

    def test_reads_no_probe_of_its_own(self):
        """The rows are the whole input: a grader that calls this on the rows
        it already holds rebuilds no word a second time."""
        rows = klt_bench.ops_words(corner(both_words()[:-1]), OPS)
        with patch.object(klt_bench, "_decode_word", side_effect=AssertionError("grade_ops_words rebuilt a word")):
            self.assertEqual(klt_bench.grade_ops_words(rows), {"status": "OPEN", "words_bad": 0, "unmeasured_bits": 1, "undefined_bits": 0})


def axis_corner(process, vdd, temp, **extra) -> dict:
    """A report corner carrying only what the corner index reads: the three
    axis fields `klt sim` reports (`process`, `supply_v.vvdd`, `temperature_c`)."""
    return dict(extra, process=process, supply_v={"vvdd": vdd}, temperature_c=temp)


class CornerIndexTest(unittest.TestCase):
    """The report side of the corner matrix (#582): one identity for a report
    corner, the ratified matrix as those identities, and an index that keeps
    every copy of a repeated corner instead of merging them."""

    def test_key_is_process_supply_and_temperature(self):
        self.assertEqual(klt_bench.corner_key(axis_corner("tt", 3.3, 25)), ("tt", 3.3, 25))
        self.assertEqual(klt_bench.corner_key(axis_corner("ff", 2.97, -40)), ("ff", 2.97, -40))

    def test_key_reads_the_axes_not_the_label_or_the_measurements(self):
        a = axis_corner("tt", 3.3, 25, corner_id="tt/3.300V/25C", measurements=[{"name": "q", "value": 1.0}])
        b = axis_corner("tt", 3.3, 25, corner_id="tt_25c_3.30v", measurements=[])
        self.assertEqual(klt_bench.corner_key(a), klt_bench.corner_key(b))

    def test_supply_is_indexed_at_millivolt_precision(self):
        self.assertEqual(klt_bench.corner_key(axis_corner("tt", 3.3 + 1e-12, 25.0)), ("tt", 3.3, 25))

    def test_off_grid_supply_is_its_own_key(self):
        """3.301 V is not the 3.300 V row: a two-decimal key merged the two."""
        self.assertEqual(klt_bench.corner_key(axis_corner("tt", 3.301, 25)), ("tt", 3.301, 25))
        self.assertIn(("tt", 3.3, 25), klt_bench.matrix_keys())
        self.assertNotIn(("tt", 3.301, 25), klt_bench.matrix_keys())

    def test_integer_valued_temperatures_are_one_key(self):
        """25 and 25.0 are the 25 C grid point however the report types it."""
        for temp in (25, 25.0):
            with self.subTest(temp=repr(temp)):
                key = klt_bench.corner_key(axis_corner("tt", 3.3, temp))
                self.assertEqual(key, ("tt", 3.3, 25))
                self.assertIn(key, klt_bench.matrix_keys())
        self.assertIn(klt_bench.corner_key(axis_corner("ff", 2.97, -40.0)), klt_bench.matrix_keys())

    def test_fractional_temperature_is_its_own_key(self):
        """25.75 C is not the 25 C row and -40.5 C is not the -40 C one (#841):
        truncating toward zero keyed each as the grid point beside it."""
        for process, vdd, temp, grid in (("tt", 3.3, 25.75, 25), ("ff", 2.97, -40.5, -40)):
            with self.subTest(temp=temp):
                key = klt_bench.corner_key(axis_corner(process, vdd, temp))
                self.assertEqual(key, (process, vdd, temp))
                self.assertIn((process, vdd, grid), klt_bench.matrix_keys())
                self.assertNotIn(key, klt_bench.matrix_keys())

    def test_index_keeps_a_fractional_temperature_apart_from_its_grid_row(self):
        """The grid row is one row under its own key, not a duplicate of the
        fractional row beside it, in either order."""
        for process, vdd, temp, grid in (("tt", 3.3, 25.75, 25), ("ff", 2.97, -40.5, -40)):
            on, off = axis_corner(process, vdd, grid), axis_corner(process, vdd, temp)
            for rows in ([on, off], [off, on]):
                with self.subTest(temp=temp, first=rows[0]["temperature_c"]):
                    index = klt_bench.index_corners(rows)
                    self.assertEqual(index[(process, vdd, grid)], [on])
                    self.assertEqual(index[(process, vdd, temp)], [off])

    def test_matrix_keys_are_the_ratified_matrix_in_its_order(self):
        keys = klt_bench.matrix_keys()
        self.assertEqual(keys, [(p, float(v), int(t)) for p, t, v in cm.corners()])
        self.assertEqual(len(keys), len(cm.corner_ids()))
        key_ids = klt_bench.matrix_key_ids()
        self.assertEqual(
            list(key_ids.items()),
            [((p, float(v), int(t)), cm.corner_id(p, t, v)) for p, t, v in cm.corners()],
        )
        self.assertEqual(list(key_ids.values()), cm.corner_ids())

    def test_index_groups_every_copy_under_one_key(self):
        a, b = axis_corner("tt", 3.3, 25), axis_corner("tt", 3.3, 25)
        c = axis_corner("ss", 3.63, 125)
        index = klt_bench.index_corners([a, c, b])
        self.assertEqual(list(index), [("tt", 3.3, 25), ("ss", 3.63, 125)])
        self.assertEqual(index[("tt", 3.3, 25)], [a, b])
        self.assertEqual(index[("ss", 3.63, 125)], [c])

    def test_index_of_no_corners_is_empty(self):
        self.assertEqual(klt_bench.index_corners([]), {})
        self.assertEqual(klt_bench.index_corners(None), {})


# What `klt sim` spells a report corner's `corner_id`, in the matrix owner's
# order: the labels both hand-built copies produced before #611 and a
# committed report carries.
REPORT_LABELS = [
    "ff/2.970V/-40C", "ff/3.300V/-40C", "ff/3.630V/-40C",
    "ff/2.970V/25C", "ff/3.300V/25C", "ff/3.630V/25C",
    "ff/2.970V/125C", "ff/3.300V/125C", "ff/3.630V/125C",
    "tt/2.970V/-40C", "tt/3.300V/-40C", "tt/3.630V/-40C",
    "tt/2.970V/25C", "tt/3.300V/25C", "tt/3.630V/25C",
    "tt/2.970V/125C", "tt/3.300V/125C", "tt/3.630V/125C",
    "ss/2.970V/-40C", "ss/3.300V/-40C", "ss/3.630V/-40C",
    "ss/2.970V/25C", "ss/3.300V/25C", "ss/3.630V/25C",
    "ss/2.970V/125C", "ss/3.300V/125C", "ss/3.630V/125C",
]


class ReportLabelTest(unittest.TestCase):
    """The label of a report corner (#611): one spelling for the graders
    that print or match a report row by it, whatever type the axes arrive as."""

    def test_every_ratified_corner_keeps_its_label(self):
        self.assertEqual([klt_bench.report_label(p, v, t) for p, t, v in cm.corners()], REPORT_LABELS)
        self.assertEqual(len(REPORT_LABELS), len(cm.corner_ids()))

    def test_text_axes_and_numeric_keys_spell_the_same_labels(self):
        """Macro timing holds the axes as the matrix's text (`'-40'`, `'3.30'`),
        access power as a `corner_key` (`-40`, `3.3`). The two copies agreed
        only because the text temperatures are integer strings."""
        self.assertEqual([klt_bench.report_label(*key) for key in klt_bench.matrix_keys()], REPORT_LABELS)
        self.assertEqual(klt_bench.report_label("tt", 3.3, 25), klt_bench.report_label("tt", "3.30", "25"))

    def test_label_keys_pair_each_label_with_its_key_in_matrix_order(self):
        """The correspondence a label-selecting bench builds once (#2424)."""
        pairs = klt_bench.matrix_label_keys()
        self.assertEqual(list(pairs.items()), list(zip(REPORT_LABELS, klt_bench.matrix_keys(), strict=True)))
        # Each bench keeps its own map, so one cannot alter another's.
        self.assertIsNot(klt_bench.matrix_label_keys(), pairs)

    def test_supply_is_spelled_to_the_millivolt_even_off_grid(self):
        self.assertEqual(klt_bench.report_label("tt", 3.301, 25), "tt/3.301V/25C")
        self.assertEqual(klt_bench.report_label("tt", 3.3, 25.0), "tt/3.300V/25C")

    def test_fractional_temperature_is_spelled_in_full(self):
        """An off-grid temperature keeps its own label, as `klt sim` spells
        one, rather than the label of the grid point it truncates to (#841)."""
        self.assertEqual(klt_bench.report_label("tt", 3.3, 25.75), "tt/3.300V/25.75C")
        self.assertEqual(klt_bench.report_label("ff", 2.97, -40.5), "ff/2.970V/-40.5C")
        self.assertEqual(klt_bench.report_label("ff", 2.97, -40.0), "ff/2.970V/-40C")
        self.assertEqual(klt_bench.report_label(*klt_bench.corner_key(axis_corner("tt", 3.3, 25.75))), "tt/3.300V/25.75C")


class DuplicateCornerGuardTest(unittest.TestCase):
    """The one-row-per-corner_id guard the clock graders share (#1043, the
    rule of #839): counted on the raw label a verdict map is keyed by, never
    on the numeric axes `index_corners` groups by."""

    def refusal(self, tag: str, corners: list) -> klt_bench.DuplicateCornerError:
        with self.assertRaises(klt_bench.DuplicateCornerError) as ctx:
            klt_bench.refuse_repeated_corners(tag, corners)
        return ctx.exception

    def test_counts_the_raw_corner_id_not_the_numeric_axes(self):
        """One label on two rows is a repeat whatever axes the rows carry, and
        two labels at one corner are not a repeat: the guard reads the key a
        verdict map collapses on, which is not `corner_key`."""
        same_label = [
            axis_corner("tt", 3.3, 25, corner_id="tt/3.300V/25C"),
            axis_corner("ss", 3.63, 125, corner_id="tt/3.300V/25C"),
        ]
        self.assertEqual(len(klt_bench.index_corners(same_label)), 2)
        self.assertEqual(self.refusal("h06_l10", same_label).repeated, {"tt/3.300V/25C": 2})
        two_labels = [axis_corner("tt", 3.3, 25, corner_id=c) for c in ("tt/3.300V/25C", "tt_25c_3.30v")]
        self.assertEqual(klt_bench.index_corners(two_labels), {("tt", 3.3, 25): two_labels})
        self.assertIsNone(klt_bench.refuse_repeated_corners("h06_l10", two_labels))

    def test_each_id_on_one_row_passes_however_short_the_report(self):
        rows = [axis_corner("tt", 3.3, 25, corner_id=c) for c in ("ff/2.970V/-40C", "tt/3.300V/25C", "ss/3.630V/125C")]
        for corners in (rows, rows[:1], []):
            with self.subTest(rows=len(corners)):
                self.assertIsNone(klt_bench.refuse_repeated_corners("h10_l10", corners))

    def test_every_repeated_id_is_raised_with_its_row_count(self):
        ff, tt, ss = (axis_corner("tt", 3.3, 25, corner_id=c) for c in ("ff_-40c_2.97v", "tt_25c_3.30v", "ss_125c_3.63v"))
        e = self.refusal("h06_l10", [ff, tt, ss, tt, ff, ff])
        self.assertIsInstance(e, ValueError)
        self.assertEqual((e.tag, e.repeated), ("h06_l10", {"ff_-40c_2.97v": 3, "tt_25c_3.30v": 2}))

    def test_print_errors_names_each_repeated_id_in_order_and_returns_1(self):
        ff, tt = axis_corner("tt", 3.3, 25, corner_id="ff_-40c_2.97v"), axis_corner("tt", 3.3, 25, corner_id="tt_25c_3.30v")
        e = self.refusal("h06_l10", [tt, ff, tt, ff, ff])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(e.print_errors(), 1)
        self.assertEqual(
            err.getvalue().splitlines(),
            [
                "ERROR: h06_l10: corner ff_-40c_2.97v appears 3 times in one report (one row per corner)",
                "ERROR: h06_l10: corner tt_25c_3.30v appears 2 times in one report (one row per corner)",
            ],
        )


class PrintVariantVerdictsTest(unittest.TestCase):
    """The one report printer of the clock graders (#1110): the full line text,
    which the graders' own tests check only by prefix."""

    def test_lines_and_counts(self):
        base = {"words_bad": 1, "unmeasured_bits": 2, "undefined_bits": 3, "klt_status": "error"}
        verdicts = {
            "a": {**base, "status": "PASS", "wl": {"wlen_1": 1.5}},
            "b": {**base, "status": "FAIL", "wl": {}},
            "c": {**base, "status": "OPEN"},
        }
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            counts = klt_bench.print_variant_verdicts("v", verdicts)
        self.assertEqual(counts, (1, 1))
        self.assertEqual(
            out.getvalue().splitlines(),
            [
                "RESULT: a v PASS (words_bad=1 unmeasured_bits=2 undefined_bits=3)",
                'WL: {"corner": "a", "variant": "v", "wlen_1": 1.5}',
                "RESULT: b v FAIL (words_bad=1 unmeasured_bits=2)",
                "RESULT: c v OPEN (words_bad=1 unmeasured_bits=2 klt_status=error)",
                "RESULT: v = FAIL over 3 corners",
            ],
        )


if __name__ == "__main__":
    unittest.main()
