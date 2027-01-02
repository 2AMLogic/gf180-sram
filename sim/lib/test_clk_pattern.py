#!/usr/bin/env python3
"""Offline contract tests for sim/clk-pattern/pattern.py (#1006).

The fixtures here are synthetic klt-sim reports built from SCENARIOS; no
fixture result is a measurement. Pinned:

- the stated per-corner minimum pair is the one the committed min-clock-pulse
  record's Result table states (parsed from that record, all 27 rows), and
  the four pair variants partition the matrix the way the bench claims;
- the per-cycle clock and stimulus are pulse.py's rule at a uniform shape:
  a 10/10 ns schedule reproduces the committed macro-smoke `V1CLK` card and
  stimulus cards, and a pair variant's times are `pulse.derived()`;
- the `phase` and `idle` schedules are the ones the decision record
  describes, every sampled op has a probe inside its own high phase, and no
  input transition leaves the low phase before its edge;
- gen-klt regenerates the committed bodies and requests byte for byte;
- every body's banner names the file its `.include` card includes, by the
  card's whole operand, at either load (#1098, #2355);
- the grader: PASS / FAIL / OPEN, a repeated corner_id refused (#839) by
  the guard it shares with pulse.py (#1043), and `fold-pairs` reporting a
  corner whose stated pair was not run as MISSING;
- the expected `wl_en` widths: the variant's own request probes, derived
  once per pair report after that guard and applied to each corner's own
  measurements (#1055).

Run: python3 sim/lib/test_clk_pattern.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import Mock, patch

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))
sys.path.insert(0, str(LIB.parent / "min-clock-pulse"))
sys.path.insert(0, str(LIB.parent / "clk-pattern"))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

import pattern  # noqa: E402
import pulse  # noqa: E402
import smoke  # noqa: E402
import writepulse  # noqa: E402
import klt_bench  # noqa: E402
from klt_bench import matrix_keys, report_label  # noqa: E402
from record_markdown import read_sections, table_rows  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
MIN_PULSE_RECORD = REPO / "sim/min-clock-pulse/records/20261222-123251-f385d44c.md"
MACRO_SMOKE_BODY = REPO / "sim/macro-smoke/testbench/tb_macro_write_read.klt.spice"
ROW = re.compile(r"^\| `(?P<label>[^`]+)` \| (?P<high>[\d.]+) ns[^|]*\| `[^`]*` \| (?P<low>[\d.]+) ns[^|]*\| `[^`]*` \|$")
# Cells of a synthetic sweep row, as the committed records write them: the
# map of a 6 ns high minimum, and a low minimum at the grid floor with its map.
HIGH_MAP_6NS = "`4:F 6:P 8:P 10:P 12:P 14:P`"
LOW_AT_FLOOR = ("4 ns (grid floor)", "`4:P 6:P 8:P 10:P`")


def recorded_pairs(record=MIN_PULSE_RECORD) -> dict:
    """label -> (high, low) from a committed min-clock-pulse record's Result table."""
    pairs = {}
    for line in record.read_text().splitlines():
        m = ROW.match(line)
        if m:
            pairs[m["label"]] = (float(m["high"]), float(m["low"]))
    return pairs


@contextlib.contextmanager
def pulse_record_reads():
    """Track opens for reading either load's sweep record."""
    records = {REPO / rel for rel in pattern.PULSE_RECORDS.values()}
    reads = []
    open_path = Path.open

    def track(path, mode="r", *args, **kwargs):
        if path in records and "r" in mode:
            reads.append(path)
        return open_path(path, mode, *args, **kwargs)

    with patch.object(Path, "open", track):
        yield reads


def unit_labels(request: dict) -> list[str]:
    """Labels of a request's `corners.units`, in request order."""
    return [
        report_label(u["process"]["name"], u["supply_v"]["vvdd"], u["temperature_c"])
        for u in request["corners"]["units"]
    ]


def vclk(body: str) -> str:
    return next(l for l in body.splitlines() if l.startswith("V1CLK "))


def stimulus_cards(body: str) -> dict:
    """{source: card} of the body's 0..1 input sources: every `V1` card but the clock."""
    return {l.split()[0]: l for l in body.splitlines() if l.startswith("V1") and not l.startswith("V1CLK ")}


def content_lines(text: str) -> list[str]:
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("*")]


def without_tail(text: str) -> list[str]:
    """Content lines minus `pattern.TAIL`, which render_body writes before
    its final `.option` card."""
    lines = content_lines(text)
    return lines[: -len(pattern.TAIL) - 1] + [lines[-1]]


class StatedPairTest(unittest.TestCase):
    LOADS = ("20ff", "layout")

    def test_label_map_is_the_shared_correspondence_held_per_bench(self):
        shared = list(klt_bench.matrix_label_keys().items())
        self.assertEqual(list(pattern.CORNER_KEY_BY_LABEL.items()), shared)
        self.assertEqual(list(writepulse.CORNER_KEY_BY_LABEL.items()), shared)
        self.assertIsNot(pattern.CORNER_KEY_BY_LABEL, writepulse.CORNER_KEY_BY_LABEL)

    def test_matches_the_committed_record_row_by_row(self):
        for load in self.LOADS:
            record = REPO / pattern.PULSE_RECORDS[load]
            recorded = recorded_pairs(record)
            self.assertEqual(len(recorded), 27, load)
            self.assertEqual(pattern.recorded_pairs(load), recorded, load)
        self.assertEqual(pattern.PULSE_RECORDS["20ff"], "sim/min-clock-pulse/records/20261222-123251-f385d44c.md")

    def test_pair_variants_partition_the_matrix(self):
        for load in self.LOADS:
            pairs = pattern.recorded_pairs(load)
            labels = [report_label(p, v, t) for p, v, t in matrix_keys()]
            for label in labels:
                self.assertIn(pulse.variant_tag(*pairs[label]), pattern.PAIRS, (load, label))
            recorded = recorded_pairs(REPO / pattern.PULSE_RECORDS[load])
            seen = []
            for tag, (high, low) in pattern.PAIRS.items():
                self.assertEqual(tag, pulse.variant_tag(high, low))
                stated = [label for label in labels if recorded[label] == (high, low)]
                got = unit_labels(pattern.request(tag, load))
                if tag == pattern.ENVELOPE:
                    self.assertEqual(stated, ["ss/2.970V/125C"])  # its one tight corner; its request runs all 27
                    self.assertEqual(got, labels, load)
                else:
                    self.assertEqual(got, stated, (load, tag))
                    seen += got
            self.assertEqual(sorted(seen), sorted(set(seen)))
            self.assertEqual(len(seen), 26, load)

    def test_requests_carry_the_stated_corners(self):
        for load in self.LOADS:
            counts = {tag: len(pattern.request(tag, load)["corners"].get("units", [])) for tag in pattern.PAIRS}
            self.assertEqual(counts, {"h06_l04": 20, "h04_l04": 2, "h08_l04": 4, "h08_l06": 27}, load)
        with patch.object(pattern, "recorded_pairs") as read_pairs:
            for tag in ("phase", "idle"):
                block = pattern.request(tag)["corners"]
                n = len(block["process"]) * len(block["supply_v"]["vvdd"]) * len(block["temperature_c"])
                self.assertEqual(n, 27, tag)
            read_pairs.assert_not_called()

    def test_a_sentinel_width_is_no_pair(self):
        """A record row whose width is a sentinel (`>= 14 ns`, `OPEN`) states
        no pair: the corner is in no pair variant, never a number's."""
        rows = [(report_label(p, v, t), "6 ns", HIGH_MAP_6NS, *LOW_AT_FLOOR) for p, v, t in matrix_keys()]
        rows[0] = (rows[0][0], ">= 14 ns", "`4:F 6:F 8:F 10:F 12:F 14:P`", *LOW_AT_FLOOR)
        with patch.object(pattern, "pulse_result_rows", return_value=rows):
            pairs = pattern.recorded_pairs("20ff")
            self.assertIsNone(pairs[rows[0][0]])
            self.assertEqual(pairs[rows[1][0]], (6.0, 4.0))
            got = unit_labels(pattern.request("h06_l04"))
            self.assertNotIn(rows[0][0], got)
            self.assertEqual(got, [row[0] for row in rows[1:]])  # the other 26 corners all state (6, 4) here
        # A sentinel's own map is not read; the minimum beside it is still
        # held to its map (#2701).
        rows[0] = (rows[0][0], "OPEN", "`4:F 6:O 8:P 10:P 12:P 14:P`", *LOW_AT_FLOOR)
        with patch.object(pattern, "pulse_result_rows", return_value=rows):
            self.assertIsNone(pattern.recorded_pairs("20ff")[rows[0][0]])
        rows[0] = (rows[0][0], "OPEN", "", "4 ns (grid floor)", "`4:F 6:P 8:P 10:P`")
        with (
            patch.object(pattern, "pulse_result_rows", return_value=rows),
            self.assertRaisesRegex(pattern.RecordError, "low width '4 ns .grid floor.' does not follow from its map"),
        ):
            pattern.recorded_pairs("20ff")

    def test_a_pass_below_the_minimum_is_read_as_the_sweep_reads_it(self):
        """`grade-set` states the first pass above the last failure and
        notes a passing width below it, so that row keeps its stated pair."""
        rows = [(report_label(p, v, t), "6 ns", HIGH_MAP_6NS, *LOW_AT_FLOOR) for p, v, t in matrix_keys()]
        rows[0] = (rows[0][0], "8 ns", "`4:P 6:F 8:P 10:P 12:P 14:P`", *LOW_AT_FLOOR)
        with patch.object(pattern, "pulse_result_rows", return_value=rows):
            self.assertEqual(pattern.recorded_pairs("20ff")[rows[0][0]], (8.0, 4.0))

    def test_no_failed_point_of_a_committed_sweep_is_read_as_a_minimum(self):
        """Each width a committed record marks as failing, stated as its
        corner's minimum on that axis in a copy that changes nothing else
        (#2701). At each load 30 high points and one low point fail; 28 of
        the 30 used to name a pair this bench generates and folds."""
        for load in self.LOADS:
            rel = pattern.PULSE_RECORDS[load]
            text = (REPO / rel).read_text()
            refused = []
            for cells in pattern.pulse_result_rows(text, rel):
                row = f"| {' | '.join(cells)} |"
                self.assertEqual(text.count(row + "\n"), 1)
                for axis, at in (("high", 1), ("low", 3)):
                    map_text = cells[at + 1].strip("`")
                    for width in re.findall(r"(\d+):F", map_text):
                        stated = [*cells[:at], f"{width} ns", *cells[at + 1 :]]
                        error = f"{cells[0]}: {axis} width '{width} ns' does not follow from its map {map_text!r}"
                        with (
                            self.subTest(load=load, corner=cells[0], axis=axis, width=width),
                            tempfile.TemporaryDirectory() as tmp,
                        ):
                            record = Path(tmp) / "widths.md"
                            record.write_text(text.replace(row, f"| {' | '.join(stated)} |"))
                            with (
                                patch.dict(pattern.PULSE_RECORDS, {load: str(record)}),
                                self.assertRaisesRegex(pattern.RecordError, re.escape(f"{record}: {error}")),
                            ):
                                pattern.recorded_pairs(load)
                        refused.append((axis, int(width)))
            self.assertEqual(sorted(refused), [("high", 4)] * 25 + [("high", 6)] * 5 + [("low", 4)], load)


class ScheduleTest(unittest.TestCase):
    def test_uniform_10_10_is_the_macro_smoke_clock_and_stimulus(self):
        with patch.object(pattern, "schedule", return_value=[(10.0, 10.0)] * len(smoke.OPS)):
            body = pattern.body("phase")
        baseline = MACRO_SMOKE_BODY.read_text()
        self.assertEqual(vclk(body), vclk(baseline))
        inputs = stimulus_cards(baseline)
        self.assertEqual(len(inputs), 2 + 8 + 32 + 32)  # CEN, GWEN, A0..7, D0..31, WEN0..31
        self.assertEqual(stimulus_cards(body), inputs)

    def test_pair_timing_is_pulse_derived(self):
        for tag, (high, low) in pattern.PAIRS.items():
            tm = pattern.timing(tag)
            d = pulse.derived(high, low)
            self.assertEqual(tm["rises"], [pulse.edge(i, d["PERIOD"]) for i in range(len(smoke.OPS))])
            self.assertEqual(tm["samples"][1:], [d["SAMPLE"]] * (len(smoke.OPS) - 1))
            self.assertEqual(tm["setups"][1:], [d["SETUP"]] * (len(smoke.OPS) - 1))
            self.assertEqual(tm["end"], pulse.edge(len(smoke.OPS) - 1, d["PERIOD"]) + d["PERIOD"])
            body = pattern.body(tag)
            self.assertEqual(without_tail(body), content_lines(pulse.gen_klt(high, low)))

    def test_one_body_one_v1clk_and_the_probes(self):
        for tag in pattern.tags():
            body = pattern.body(tag)
            self.assertEqual(sum(l.startswith("V1CLK ") for l in body.splitlines()), 1, tag)
            self.assertEqual(content_lines(body)[-len(pattern.TAIL) - 1:-1], pattern.TAIL, tag)
            self.assertEqual(content_lines(body)[-1], ".option method=gear reltol=2e-3 abstol=1e-12 itl4=100", tag)

    def test_phase_alters_exactly_four_phases(self):
        sched = pattern.schedule("phase")
        altered = [i for i, s in enumerate(sched) if s != (pattern.NORMAL, pattern.NORMAL)]
        self.assertEqual(altered, [2, 3, 4, 6])
        self.assertEqual([sched[i] for i in altered], [(8.0, 10.0), (10.0, 6.0), (10.0, 100.0), (100.0, 10.0)])
        self.assertEqual(pattern.ops_of("phase"), list(smoke.OPS))
        card = vclk(pattern.body("phase"))
        for want in ("45n 0 45.1n 1 53n 1 53.1n 0 63n 0", "73n 1 73.1n 0 79n 0", "89n 1 89.1n 0 189n 0", "209.1n 1 309n 1 309.1n 0 319n 0"):
            self.assertIn(want, card)

    def test_idle_cycles_are_cen_high_and_unsampled(self):
        ops = pattern.ops_of("idle")
        self.assertEqual(ops[:8], list(smoke.OPS[:8]))
        self.assertEqual(ops[13:], [smoke.OPS[9], ("read 3C after idle", 0, 1, 0x3C, 0x00000000, smoke.M32, 0x12345678)])
        for label, op in zip([c[0] for c in pattern.IDLE_CYCLES], ops[8:13]):
            self.assertEqual(op, (label, 1, 0, 0xA7, 0x00000000, 0x00000000, None))
        sched = pattern.schedule("idle")
        self.assertEqual([sched[i][0] for i in range(8, 13)], [0.5, 1.0, 10.0, None, 3.0])
        self.assertEqual([sched[i][1] for i in range(8, 13)], [10.0, 1.0, 10.0, 10.0, 10.0])
        card = vclk(pattern.body("idle"))
        self.assertNotIn("195.1n", card)  # the no-edge cycle leaves CLK low from 187.6n to 207.5n
        self.assertIn("187.5n 1 187.6n 0 207.5n 0 207.6n 1 210.5n 1", card)

    def test_idle_cycles_change_no_input(self):
        bits = smoke.op_bits(pattern.ops_of("idle"))
        for i in range(9, 13):
            self.assertFalse(any(v[i] != v[i - 1] for v in bits.values()), i)  # the 1 ns low before op 10 carries no transition

    def test_probe_inside_high_and_inputs_inside_low(self):
        for tag in pattern.tags():
            tm, sched = pattern.timing(tag), pattern.schedule(tag)
            for i, (high, _) in enumerate(sched):
                if pattern.ops_of(tag)[i][6] is not None:
                    self.assertIsNotNone(high, (tag, i))
                    self.assertLess(tm["samples"][i], high, (tag, i))
                    self.assertGreater(tm["samples"][i], 0.0, (tag, i))
                setup = tm["setups"][i]
                low_before = sched[i - 1][1] if i else smoke.FIRST_EDGE
                self.assertGreaterEqual(setup, 0.0, (tag, i))
                self.assertLess(setup, low_before, (tag, i))
                changes = any(v[i] != v[i - 1] for v in smoke.op_bits(pattern.ops_of(tag)).values())
                if changes:
                    self.assertGreater(setup, 0.0, (tag, i))
                if high is None:
                    self.assertIsNone(tm["rises"][i], (tag, i))
                    self.assertIsNone(pattern.ops_of(tag)[i][6], (tag, i))

    def test_wlen_probes_count_active_cycles(self):
        def cards(tag):
            return pattern.wlen_measures(pattern.ops_of(tag), pattern.schedule(tag))

        names = [m["name"] for m in cards("h06_l04")]
        self.assertEqual([n for n in names if n.startswith("wlen_")], [f"wlen_op{i}" for i in (1, 2, 3, 4, 5, 6, 7, 9)])
        self.assertEqual([m["spice"] for m in cards("h06_l04") if m["name"] == "clk_to_wlen_op9"],
                         [".meas tran clk_to_wlen_op9 trig v(d_clk) val=0.5 rise=10 targ v(d_wlen) val=0.5 rise=8"])
        idle = cards("idle")
        self.assertEqual([m["name"] for m in idle if m["name"].startswith("wlen_")][-1], "wlen_op14")
        self.assertEqual(idle[-1]["spice"],
                         ".meas tran clk_to_wlen_op14 trig v(d_clk) val=0.5 rise=14 targ v(d_wlen) val=0.5 rise=9")


class GenKltTest(unittest.TestCase):
    def test_gen_all_writes_the_deck_named_in_each_request(self):
        def renamed_request(tag, load, **kwargs):
            return {"netlist": f"../testbench/tb_renamed_{tag}.klt.spice"}

        with tempfile.TemporaryDirectory() as tmp, patch.object(pattern, "request", renamed_request):
            out = Path(tmp).resolve()
            written = pattern.gen_all(out / "testbench", out / "requests")
            for tag, deck, req in zip(pattern.tags(), written[::2], written[1::2], strict=True):
                netlist = json.loads(req.read_text())["netlist"]
                self.assertEqual(Path(netlist).name, f"tb_renamed_{tag}.klt.spice")
                self.assertEqual(deck, (req.parent / netlist).resolve())
                self.assertEqual(deck.read_text(), pattern.body(tag))

    def test_gen_all_reproduces_the_committed_files_from_one_read_per_run(self):
        for load, count in (("20ff", 12), ("layout", 8)):
            with self.subTest(load=load), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp).resolve()
                record = pattern.PULSE_RECORDS[load]
                for _ in range(2):  # regeneration in place must also be byte-identical
                    with (
                        pulse_record_reads() as reads,
                        patch.object(pulse.bl_load, "LOAD_JSON", wraps=pulse.bl_load.LOAD_JSON) as source,
                        patch.object(pattern, "schedule", wraps=pattern.schedule) as sched,
                        patch.object(pattern, "ops_of", wraps=pattern.ops_of) as ops,
                    ):
                        written = pattern.gen_all(out / "testbench", out / "requests", load)
                    self.assertEqual(reads, [REPO / record])
                    self.assertEqual(source.read_bytes.call_count, 1 if load == "layout" else 0)
                    for built in (sched, ops):
                        self.assertEqual([c.args[0] for c in built.call_args_list], pattern.tags(load))
                    outputs = list(out.glob("*/*"))
                    self.assertEqual(len(outputs), count)
                    self.assertCountEqual(written, outputs)
                    for path in written:
                        rel = path.relative_to(out)
                        self.assertEqual(path.read_bytes(), (pattern.HERE / rel).read_bytes(), str(rel))
                for tag in pattern.tags(load):
                    path = out / "requests" / f"clkpat_{tag}{pattern.LOADS[load]}.json"
                    request = json.loads(path.read_text())
                    self.assertEqual(request, pattern.request(tag, load))
                    deck = (path.parent / request["netlist"]).resolve()
                    self.assertIn(deck, written)
                    report = {"netlist": {"path": str(deck)}}
                    self.assertEqual(pattern.parse_report(report), (tag, load, report))

    def test_bad_width_table_fails_before_writing_outputs(self):
        text = (REPO / pattern.PULSE_RECORDS["20ff"]).read_text()
        lines = text.splitlines(keepends=True)
        head = next(i for i, l in enumerate(lines) if l.startswith("| Corner | min CLK high"))
        first = lines[head + 2]

        def with_first(row):
            return "".join(lines[: head + 2] + [row] + lines[head + 3 :])

        cases = {
            "no table": ("### Result\n", "no markdown table"),
            "truncated at the separator": ("".join(lines[: head + 2]), "no row for"),
            "truncated mid-table": ("".join(lines[: head + 12]), "no row for"),
            "missing row": (with_first(""), "no row for"),
            "repeated row": (with_first(first + first), "listed twice"),
            "unknown corner": (with_first(first.replace("ff/", "fs/")), "not a ratified corner"),
            "invalid high width": (with_first(first.replace("| 6 ns |", "| corrupt |")), "cannot read the high width"),
            "invalid low width": (with_first(first.replace("| 4 ns (grid floor) |", "| |")), "cannot read the low width"),
            "wrong sentinel": (with_first(first.replace("| 6 ns |", "| >= 10 ns |")), "cannot read the high width"),
            "width then other text": (with_first(first.replace("| 6 ns |", "| 6 ns (OPEN) |")), "cannot read the high width"),
            # A minimum its own map does not bear out (#2701).
            "high the map fails": (with_first(first.replace("| 6 ns |", "| 4 ns |")), "high width '4 ns' does not follow from its map"),
            "low the map fails": (with_first(first.replace("| `4:P 6:P", "| `4:F 6:P")), "low width .* does not follow from its map"),
            "both verdicts at one width": (with_first(first.replace("`4:F 6:P", "`4:F 6:F 6:P")), "high width '6 ns' does not follow from its map"),
            "floor marker dropped": (with_first(first.replace("| 4 ns (grid floor) |", "| 4 ns |")), "low width '4 ns' misstates the grid floor"),
            "unmeasured width in the map": (with_first(first.replace("8:P 10:P 12:P", "8:O 10:P 12:P")), "cannot read the high width: '6 ns' / "),
            "low the map fails, beside a sentinel": (
                with_first(first.replace("| 6 ns |", "| >= 14 ns |").replace("| `4:P 6:P", "| `4:F 6:P")),
                "low width .* does not follow from its map",
            ),
        }
        for name, (bad, error) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                self.assertNotEqual(bad, text)
                out = Path(tmp)
                record = out / "widths.md"
                record.write_text(bad)
                tb, req = out / "testbench", out / "requests"
                tb.mkdir()
                req.mkdir()
                with patch.dict(pattern.PULSE_RECORDS, {"20ff": str(record)}):
                    with self.assertRaisesRegex(ValueError, error):
                        pattern.gen_all(tb, req)
                self.assertEqual(list(tb.iterdir()) + list(req.iterdir()), [])


class LayoutLoadTest(unittest.TestCase):
    """`gen-klt --load layout` (issue #1010): the pair variants at the
    layout-derived bit-line load, which are `pulse.py`'s `_blload` sweep decks
    under a pattern bench's clock and probes, and nothing else generated."""

    def test_only_the_pair_variants_are_generated_at_the_layout_load(self):
        self.assertEqual(pattern.tags("layout"), list(pattern.PAIRS))
        self.assertEqual(pattern.tags(), list(pattern.PAIRS) + ["phase", "idle"])
        self.assertEqual(pattern.LOADS, {"20ff": "", "layout": "_blload"})
        with tempfile.TemporaryDirectory() as tmp:
            written = [p.name for p in pattern.gen_all(Path(tmp) / "testbench", Path(tmp) / "requests", "layout")]
        self.assertEqual(sorted(written), sorted(
            [f"tb_clkpat_{t}_blload.klt.spice" for t in pattern.PAIRS] + [f"clkpat_{t}_blload.json" for t in pattern.PAIRS]
        ))

    def test_layout_pair_decks_are_the_sweep_decks_under_a_pattern_clock(self):
        for tag, (high, low) in pattern.PAIRS.items():
            body = pattern.body(tag, "layout")
            self.assertEqual(without_tail(body), content_lines(pulse.gen_klt(high, low, "layout")), tag)
            # and against the 20 fF deck of the same variant: only the banner and the stand-in differ
            a, b = pattern.body(tag), body
            self.assertEqual(
                [l for l in a.splitlines() if not l.startswith(("*", "Cbl", "XJbl"))],
                [l for l in b.splitlines() if not l.startswith(("*", "Cbl", "XJbl"))],
                tag,
            )
            self.assertIn("Cbl0 BL0 VSS 20f\n", a)
            self.assertIn("Cbl0 BL0 VSS 51.576794f\n", b)
            self.assertNotIn(" VSS 20f\n", b)  # no bit-line stand-in left; the Q loads' 20 fF are not the bit lines

    def test_layout_deck_names_the_load_file_its_hash_and_the_unmodelled_part(self):
        data = pulse.bl_load.LOAD_JSON.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        wire = json.loads(data)["wire"]["deck_ff"]
        for tag in pattern.PAIRS:
            banner = pattern.body(tag, "layout").split("\n.include", 1)[0].splitlines()
            self.assertIn(f"* bit-line load (issue #1010) from {pulse.bl_load.LOAD_REL},", banner)
            self.assertIn(f"* sha256 {sha}:", banner)
            self.assertTrue(any(l.endswith("Bit-line series resistance is NOT modelled.") for l in banner), tag)
            self.assertTrue(any(l.startswith(f"* wire {wire} fF per bit line to VSS") for l in banner), tag)
            self.assertNotIn("20 fF", "\n".join(banner))
            self.assertTrue(pattern.body(tag).startswith("\n".join(pattern.BANNER) + "\n"), tag)

    def check_banner(self, tag: str, load: str) -> None:
        """The banner's DUT sentence (the comment lines after "The DUT
        include is", up to "Functional only;") names the deck's own
        `.include` operand, the whole of it, and what the file is of
        `design/netlist/sram_256x32.spice`."""
        banner, cards = pattern.body(tag, load).split("\n.include ", 1)
        operand = cards.splitlines()[0].strip("'")
        lines = banner.splitlines()
        at = next(i for i, l in enumerate(lines) if l.endswith(" The DUT include is"))
        sentence = " ".join(l[2:] for l in lines[at + 1 :]).split(" Functional only;")[0]
        self.assertEqual(
            sentence,
            f"{operand}, the array-stripped copy of design/netlist/sram_256x32.spice.",
            (tag, load),
        )

    def test_every_banner_names_the_file_its_include_card_includes(self):
        """At both loads, the banner's DUT sentence is `BANNER_DUT`: it names
        the file of the deck's own `.include` card by the card's whole operand
        and what it is of `design/netlist/sram_256x32.spice` (#1098, #2355:
        the layout-load banner named the design netlist itself as the include,
        and every load's banner then named only a basename, which also
        identifies the pre-#1058 bench-local copy and no longer sits beside
        the deck). The six 20 fF decks carried that basename until #2355."""
        self.assertEqual(pattern.BANNER_DUT[0], f"* {pattern.DUT_PATH},")
        for load in pattern.LOADS:
            for tag in pattern.tags(load):
                with self.subTest(load=load, tag=tag):
                    self.check_banner(tag, load)
                    lines = pattern.body(tag, load).split("\n.include ", 1)[0].splitlines()
                    at = lines.index(pattern.BANNER_DUT[0])
                    self.assertEqual(lines[at : at + len(pattern.BANNER_DUT)], pattern.BANNER_DUT)

    def test_a_basename_only_banner_fails_at_either_load(self):
        """The wording before #2355, the basename alone, is refused by the
        check at either load."""
        basename_only = [
            f"* {Path(pattern.DUT_PATH).name}, the array-stripped copy of",
            "* design/netlist/sram_256x32.spice. Functional only; see the records' Limits.",
        ]
        self.assertEqual(basename_only[0], "* sram_256x32.noarray.spice, the array-stripped copy of")
        with (
            patch.object(pattern, "BANNER", pattern.BANNER[:5] + basename_only),
            patch.object(pattern, "BANNER_DUT", basename_only),
        ):
            for load in pattern.LOADS:
                for tag in pattern.tags(load):
                    with self.subTest(load=load, tag=tag), self.assertRaises(AssertionError):
                        self.check_banner(tag, load)

    def test_every_banner_names_the_include_directory_not_just_the_basename(self):
        """The defect #1098's review found: the layout-load banner named
        `sram_256x32.noarray.spice`, which also identifies the bench-local
        copy the deck included before #1058 and no longer resolves beside the
        deck. Every banner, at either load, must carry the card's directory."""
        directory = str(Path(pattern.DUT_PATH).parent)
        self.assertNotEqual(directory, ".", pattern.DUT_PATH)
        self.assertEqual(directory, "../../macro-smoke/testbench")
        self.assertIn(pattern.DUT_PATH, pattern.DUT_INCLUDE)
        for load in pattern.LOADS:
            for tag in pattern.tags(load):
                banner = pattern.body(tag, load).split("\n.include", 1)[0]
                self.assertIn(pattern.DUT_PATH, banner, (tag, load))
                self.assertIn(directory, banner, (tag, load))

    def test_fixed_load_does_not_open_the_layout_file(self):
        with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
            pulse.gen_klt(6, 4, "20ff")
            pattern.body("h06_l04", "20ff")
        self.assertNotIn(pulse.bl_load.LOAD_JSON, [call.args[0] for call in opened.call_args_list])

    def test_renderers_use_one_read_for_layout_banner_and_cards(self):
        original = pulse.bl_load.LOAD_JSON.read_bytes()
        replacement = json.loads(original)
        wire = replacement["wire"]["deck_ff"]
        replacement["wire"]["deck_ff"] = 77
        open_path = Path.open
        for render in (
            partial(pulse.gen_klt, 6, 4, "layout"),
            partial(pattern.body, "h06_l04", "layout"),
            partial(writepulse.body, "h06_l04", (6, 4)),
        ):
            with self.subTest(bench=render.func.__module__), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "load.json"
                updated = Path(tmp) / "updated.json"
                source.write_bytes(original)
                updated.write_text(json.dumps(replacement))
                opens = 0

                def replace_after_open(path, *args, **kwargs):
                    nonlocal opens
                    stream = open_path(path, *args, **kwargs)
                    if path == source:
                        opens += 1
                        if opens == 1:
                            updated.replace(source)
                    return stream

                with patch.object(pulse.bl_load, "LOAD_JSON", source), patch.object(Path, "open", replace_after_open):
                    deck = render()
                self.assertIn(f"* sha256 {hashlib.sha256(original).hexdigest()}:\n", deck)
                self.assertIn(f"* wire {wire} fF per bit line", deck)
                self.assertIn(f"Cbl0 BL0 VSS {wire}f\n", deck)
                self.assertIn(f"Cblb0 BLB0 VSS {wire}f\n", deck)
                self.assertEqual(opens, 1)

    def test_layout_requests_differ_from_the_stand_in_only_in_the_netlist_path(self):
        for tag in pattern.PAIRS:
            a, b = pattern.request(tag), pattern.request(tag, "layout")
            self.assertEqual(b["netlist"], a["netlist"].replace(".klt.spice", "_blload.klt.spice"))
            self.assertEqual({k: v for k, v in a.items() if k != "netlist"}, {k: v for k, v in b.items() if k != "netlist"})


def stub_corner(label: str, vdd: float, case: str, tag: str) -> dict:
    process, temp = label.split("/")[0], int(label.split("/")[2][:-1])
    measurements = []
    if case != "E":
        for i, op in enumerate(pattern.ops_of(tag)):
            if op[6] is None:
                continue
            for bit in range(32):
                value = vdd if (op[6] >> bit) & 1 else 0.0
                if (i, bit) == (3, 0) and case == "F":
                    value = 0.0 if (op[6] >> bit) & 1 else vdd
                if (i, bit) == (3, 0) and case == "U":
                    value = vdd / 2
                measurements.append({"name": f"q{bit}_op{i}", "value": value, "unit": "V", "status": "pass"})
        if tag in pattern.PAIRS:
            for i in (1, 2, 3, 4, 5, 6, 7, 9):
                measurements.append({"name": f"wlen_op{i}", "value": 2.5e-9, "unit": "s", "status": "pass"})
                measurements.append({"name": f"clk_to_wlen_op{i}", "value": 1.5e-9, "unit": "s", "status": "pass"})
    return {
        "corner_id": label,
        "process": process,
        "supply_v": {"vvdd": vdd},
        "temperature_c": temp,
        "status": "error" if case == "E" else "pass",
        "measurements": measurements,
        "diagnostics": [],
    }


def fixture(tag: str, cases: dict, load: str = "") -> dict:
    return {
        "schema_version": 3,
        "netlist": {"path": f"sim/clk-pattern/testbench/tb_clkpat_{tag}{load}.klt.spice", "scope": "repo"},
        "status": "pass",
        "corners": [stub_corner(lbl, 3.3, case, tag) for lbl, case in cases.items()],
    }


class GraderTest(unittest.TestCase):
    def run_cmd(self, cmd, reports):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out):
            paths = []
            for k, rep in enumerate(reports):
                p = Path(d) / f"{k}.json"
                p.write_text(json.dumps(rep))
                paths.append(p)
            code = pattern.main([cmd] + [str(p) for p in paths])
        return code, out.getvalue()

    def test_check_klt_pass_fail_open(self):
        status = {"P": "PASS", "F": "FAIL", "U": "FAIL", "E": "OPEN"}
        for case, code in (("P", 0), ("F", 1), ("U", 1), ("E", 2)):
            with self.subTest(case=case):
                code_got, out = self.run_cmd("check-klt", [fixture("phase", {"tt/3.300V/25C": case})])
                self.assertEqual(code_got, code)
                self.assertIn(f"RESULT: tt/3.300V/25C phase {status[case]} (", out)
                self.assertIn(f"RESULT: phase = {status[case]} over 1 corners", out)

    def test_check_klt_reads_each_report_once(self):
        """Verdicts and label come from one read of each file (#1116)."""
        reps = [
            fixture("phase", {"tt/3.300V/25C": "P"}),
            fixture("idle", {"tt/3.300V/25C": "F"}),
            fixture("h04_l04", {"ff/3.300V/-40C": "E"}, load="_blload"),
        ]
        with patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as read, \
                patch.object(pulse.json, "loads", wraps=json.loads) as decode:
            code, out = self.run_cmd("check-klt", reps)
        self.assertEqual(code, 1)
        self.assertIn("RESULT: h04_l04_blload = OPEN over 1 corners", out)
        self.assertEqual([c.args[0].name for c in read.call_args_list], ["0.json", "1.json", "2.json"])
        self.assertEqual(decode.call_count, 3)

    def test_pair_wlen_is_graded_against_2ns(self):
        for width, status, code in ((2.0e-9, "PASS", 0), (1.9e-9, "FAIL", 1), (None, "OPEN", 2)):
            with self.subTest(width=width):
                rep = fixture("h04_l04", {"ff/3.630V/-40C": "P"})
                m = next(m for m in rep["corners"][0]["measurements"] if m["name"] == "wlen_op3")
                m["value"] = width
                got, out = self.run_cmd("check-klt", [rep])
                self.assertEqual(got, code)
                self.assertIn(f"RESULT: ff/3.630V/-40C h04_l04 {status} (", out)
                _, out = self.run_cmd("fold-pairs", [rep])
                self.assertIn(f"variant=h04_l04 {status}", out)

    def test_check_klt_fail_outranks_a_later_open(self):
        reps = [fixture("phase", {"tt/3.300V/25C": "F"}), fixture("idle", {"tt/3.300V/25C": "E"})]
        self.assertEqual(self.run_cmd("check-klt", reps)[0], 1)

    def test_check_klt_refuses_repeated_corner(self):
        rep = fixture("idle", {"tt/3.300V/25C": "P"})
        rep["corners"] *= 2
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code, out = self.run_cmd("check-klt", [rep])
        self.assertEqual(code, 1)
        self.assertNotIn("RESULT:", out)
        self.assertIn("appears 2 times", err.getvalue())

    def test_each_clock_grader_refuses_through_the_shared_guard(self):
        """Neither clock grader counts ids of its own: each refusal is
        `klt_bench.refuse_repeated_corners` (#1043), called before any row is
        graded, so these bare repeated rows never reach an OPS walker."""
        repeated = [{"corner_id": "ff_-40c_2.97v"}] * 2
        for module, path, tag in (
            (pulse, "sim/min-clock-pulse/testbench/tb_min_clk_h06_l10.klt.spice", "h06_l10"),
            (pattern, "sim/clk-pattern/testbench/tb_clkpat_idle.klt.spice", "idle"),
        ):
            with self.subTest(grader=module.__name__):
                self.assertIs(module.refuse_repeated_corners, klt_bench.refuse_repeated_corners)
                self.assertIs(module.DuplicateCornerError, klt_bench.DuplicateCornerError)
                sentinel = klt_bench.DuplicateCornerError(tag, {})
                with patch.object(module, "refuse_repeated_corners", side_effect=sentinel) as guard:
                    with self.assertRaises(klt_bench.DuplicateCornerError) as ctx:
                        module.grade_report({"netlist": {"path": path}, "corners": repeated})
                guard.assert_called_once_with(tag, repeated)
                self.assertIs(ctx.exception, sentinel)

    def test_empty_and_refused_pair_reports_skip_probe_setup(self):
        rep = fixture("h04_l04", {})
        with (
            patch.object(pattern, "ops_of", wraps=pattern.ops_of) as ops,
            patch.object(pattern, "wlen_probes", wraps=pattern.wlen_probes) as probes,
            patch.object(pattern, "wlen_measures", wraps=pattern.wlen_measures) as cards,
            patch.object(pattern, "schedule", wraps=pattern.schedule) as sched,
        ):
            self.assertEqual(pattern.grade_report(rep), ("h04_l04", {}))
            rep["corners"] = [{"corner_id": "ff/3.300V/-40C"}] * 2
            with self.assertRaises(klt_bench.DuplicateCornerError):
                pattern.grade_report(rep)
        ops.assert_not_called()
        probes.assert_not_called()
        cards.assert_not_called()
        sched.assert_not_called()

    def test_expected_width_names_are_the_requests_probes(self):
        """The names a report expects are the `wl_en` widths its variant's
        committed request measures, in cycle order: the grader cannot ask
        for a width the deck does not measure."""
        for tag in pattern.PAIRS:
            req = json.loads((pattern.REQ_DIR / f"clkpat_{tag}.json").read_text())
            with self.subTest(tag=tag):
                names = [name for _, name in pattern.wlen_probes(pattern.ops_of(tag))]
                self.assertEqual(names, [m["name"] for m in req["measurements"] if m["name"].startswith("wlen_")])

    def test_report_derives_its_width_names_once(self):
        """All 27 corners share one operation table and, for a pair, one set
        of width names. Words and widths share each corner's probe index."""
        labels = [report_label(p, v, t) for p, v, t in matrix_keys()]
        self.assertEqual(len(labels), 27)
        for tag in pattern.tags():
            cases = dict.fromkeys(labels, "P")
            cases[labels[0]], cases[labels[1]] = "F", "E"
            want = dict.fromkeys(labels, "PASS")
            want[labels[0]], want[labels[1]] = "FAIL", "OPEN"
            rep = fixture(tag, cases)
            if tag in pattern.PAIRS:
                next(m for m in rep["corners"][2]["measurements"] if m["name"] == "wlen_op3")["value"] = 1.9e-9
                rep["corners"][3]["measurements"] = [m for m in rep["corners"][3]["measurements"] if m["name"] != "wlen_op3"]
                want[labels[2]], want[labels[3]] = "FAIL", "OPEN"
            index = Mock(wraps=klt_bench.measurement_values)
            with (
                self.subTest(tag=tag),
                patch.object(pattern, "ops_of", wraps=pattern.ops_of) as ops,
                patch.object(pattern, "wlen_probes", wraps=pattern.wlen_probes) as probes,
                patch.object(pattern, "wlen_measures", wraps=pattern.wlen_measures) as cards,
                patch.object(pattern, "schedule", wraps=pattern.schedule) as sched,
                patch.object(pattern, "measurement_values", index),
                patch.object(klt_bench, "measurement_values", index),
            ):
                got, verdicts = pattern.grade_report(rep)
                ops.assert_called_once_with(tag)
                self.assertEqual(probes.call_count, 1 if tag in pattern.PAIRS else 0)
                cards.assert_not_called()
                sched.assert_not_called()
                self.assertEqual(index.call_count, len(labels))
                self.assertEqual(got, tag)
                self.assertEqual({cid: v["status"] for cid, v in verdicts.items()}, want)

    def test_grade_widths_reads_the_named_widths(self):
        """`grade_widths` takes the expected names and one corner's own
        widths: the 2 ns floor, a missing width opening only a PASS, and a
        short width failing any verdict."""
        names = ["wlen_op1", "wlen_op3"]
        full = {"wlen_op1": 2.5, "wlen_op3": 2.0, "clk_to_wlen_op1": 0.0}
        for wl, status, want in (
            (full, "PASS", "PASS"),
            (full, "FAIL", "FAIL"),
            ({**full, "wlen_op3": pattern.WLEN_MIN}, "PASS", "PASS"),
            ({**full, "wlen_op3": 1.999}, "PASS", "FAIL"),
            ({**full, "wlen_op1": -1.0}, "OPEN", "FAIL"),
            ({**full, "wlen_op3": None}, "PASS", "OPEN"),
            ({"wlen_op3": 1.999}, "PASS", "FAIL"),
            ({"wlen_op1": 2.5}, "PASS", "OPEN"),
            ({"wlen_op1": None}, "FAIL", "FAIL"),
            ({}, "OPEN", "OPEN"),
        ):
            with self.subTest(wl=wl, status=status):
                self.assertEqual(pattern.grade_widths(names, status, wl), want)

    def test_check_klt_uses_each_variants_ops(self):
        rep = fixture("idle", {"tt/3.300V/25C": "P"})
        for c in rep["corners"]:
            c["measurements"] = [m for m in c["measurements"] if not m["name"].endswith("_op13")]
        code, out = self.run_cmd("check-klt", [rep])
        self.assertEqual(code, 2)  # the idle bench's own read (op13) is unmeasured -> OPEN

    def test_fold_pairs_missing_not_inferred(self):
        reps = [
            fixture("h06_l04", {"ff/2.970V/-40C": "P"}),
            fixture("h04_l04", {"ff/3.300V/-40C": "P"}),
            fixture("h08_l04", {"ss/2.970V/25C": "P"}),
            fixture("h08_l06", {"ss/2.970V/125C": "P"}),
        ]
        with pulse_record_reads() as reads:
            code, out = self.run_cmd("fold-pairs", reps)
        record = pattern.PULSE_RECORDS["20ff"]
        self.assertEqual(reads, [REPO / record])
        self.assertEqual(code, 2)
        self.assertIn("PAIR: ff/2.970V/-40C stated=(6,4) variant=h06_l04 PASS wlen_min=2.500ns", out)
        self.assertIn("PAIR: ff/3.300V/-40C stated=(4,4) variant=h04_l04 PASS wlen_min=2.500ns", out)
        self.assertIn("PAIR: ss/2.970V/125C stated=(8,6) variant=h08_l06 PASS wlen_min=2.500ns", out)
        self.assertIn("PAIR: tt/3.300V/25C stated=(6,4) variant=h06_l04 MISSING (not run at this corner)", out)
        self.assertIn("at the 20ff load (0 FAIL, 23 OPEN, MISSING or UNSTATED)", out)
        self.assertNotIn("h08_l06 PASS", "".join(l for l in out.splitlines() if "tt/3.300V/25C" in l))

    def test_fold_pairs_fail_and_refuse_pattern_report(self):
        reps = [fixture("h08_l04", {"ss/2.970V/25C": "F"}), fixture("h08_l06", {"ss/2.970V/125C": "E"})]
        code, out = self.run_cmd("fold-pairs", reps)
        self.assertEqual(code, 1)
        self.assertIn("variant=h08_l04 FAIL", out)
        self.assertIn("variant=h08_l06 OPEN", out)
        code, out = self.run_cmd("fold-pairs", [fixture("phase", {"tt/3.300V/25C": "P"})])
        self.assertEqual(code, 1)

    def test_fold_pairs_displays_only_the_shortest_available_width(self):
        rep = fixture("h04_l04", {"ff/3.300V/-40C": "P", "ff/3.630V/-40C": "E"})
        measured, unmeasured = rep["corners"]
        measured["measurements"].append({"name": "wlen_extra", "value": 2.25e-9})
        unmeasured["measurements"].extend([
            {"name": "wlen_op1", "value": None},
            {"name": "clk_to_wlen_op1", "value": 1.5e-9},
        ])
        code, out = self.run_cmd("fold-pairs", [rep])
        self.assertEqual(code, 2)
        lines = out.splitlines()
        self.assertIn("PAIR: ff/3.300V/-40C stated=(4,4) variant=h04_l04 PASS wlen_min=2.250ns", lines)
        self.assertIn("PAIR: ff/3.630V/-40C stated=(4,4) variant=h04_l04 OPEN", lines)

    def test_unrun_stated_pair_is_missing_when_folded_and_refused_before_generation(self):
        corner = "ff/2.970V/-40C"
        text = MIN_PULSE_RECORD.read_text()
        row = next(line for line in text.splitlines() if line.startswith(f"| `{corner}` |"))
        updated = row.replace(
            "| 4 ns (grid floor) | `4:P 6:P 8:P 10:P` |",
            "| 6 ns | `4:F 6:P 8:P 10:P` |",
        )
        self.assertNotEqual(updated, row)
        report = fixture("h04_l04", {"ff/3.300V/-40C": "P"})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            record = out / "widths.md"
            record.write_text(text.replace(row, updated, 1))
            tb, req = out / "testbench", out / "requests"
            tb.mkdir()
            req.mkdir()
            existing = {tb / "tb_clkpat_h06_l04.klt.spice": b"previous deck\n", req / "clkpat_h06_l04.json": b"{}\n"}
            for path, content in existing.items():
                path.write_bytes(content)
            with patch.dict(pattern.PULSE_RECORDS, {"20ff": str(record)}):
                with self.assertRaisesRegex(pattern.RecordError, rf"{re.escape(corner)}.*no pair variant runs"):
                    pattern.gen_all(tb, req)
                code, output = self.run_cmd("fold-pairs", [report])
            self.assertEqual({path: path.read_bytes() for path in [*tb.iterdir(), *req.iterdir()]}, existing)

        self.assertEqual(code, 2)
        self.assertEqual(sum(line.startswith("PAIR:") for line in output.splitlines()), 27)
        self.assertIn(f"PAIR: {corner} stated=(6,6) variant=h06_l06 MISSING", output)
        self.assertIn("PAIR: ff/3.300V/-40C stated=(4,4) variant=h04_l04 PASS", output)

    def test_layout_reports_are_graded_and_named_with_their_load(self):
        """A `_blload` report is the same variant at the layout-derived load
        (#1010): graded as such, named with its suffix, its pairs read from
        the layout-load sweep record, and never folded with a 20 fF report."""
        rep = fixture("h04_l04", {"ff/3.300V/-40C": "P"}, load="_blload")
        code, out = self.run_cmd("check-klt", [rep])
        self.assertEqual(code, 0)
        self.assertIn("RESULT: ff/3.300V/-40C h04_l04_blload PASS (", out)
        self.assertIn("RESULT: h04_l04_blload = PASS over 1 corners", out)
        self.assertIn('"variant": "h04_l04_blload"', out)
        self.assertEqual(pattern.parse_report(rep), ("h04_l04", "layout", rep))
        self.assertEqual(pattern.parse_report(fixture("idle", {}))[:2], ("idle", "20ff"))
        with pulse_record_reads() as reads:
            with contextlib.redirect_stderr(io.StringIO()) as err:
                code, out = self.run_cmd("fold-pairs", [rep, fixture("h06_l04", {"ff/2.970V/-40C": "P"})])
            self.assertEqual(reads, [])
            self.assertEqual(code, 1)
            self.assertIn("h06_l04 is at the 20ff load, the others at layout", err.getvalue())
            self.assertNotIn("PAIR:", out)
            code, out = self.run_cmd("fold-pairs", [rep])
        record = pattern.PULSE_RECORDS["layout"]
        self.assertEqual(reads, [REPO / record])
        self.assertEqual(code, 2)
        self.assertIn("PAIR: ff/3.300V/-40C stated=(4,4) variant=h04_l04_blload PASS wlen_min=2.500ns", out)
        self.assertIn("at the layout load (0 FAIL, 26 OPEN, MISSING or UNSTATED)", out)

    def test_a_report_of_the_pulse_sweep_is_refused(self):
        """The shared reader (#1633) matches only this bench's netlist names
        and names this bench when it refuses a report."""
        rep = {"netlist": {"path": "x/tb_min_clk_h10_l10.klt.spice"}, "corners": []}
        with self.assertRaisesRegex(ValueError, "^report is not a clk-pattern variant: "):
            pattern.parse_report(rep)

    def test_fold_pairs_reports_an_unstated_corner(self):
        rows = [
            (report_label(p, v, t), ">= 14 ns", "`4:F 6:F 8:F 10:F 12:F 14:P`", *LOW_AT_FLOOR)
            for p, v, t in matrix_keys()
        ]
        with patch.object(pattern, "pulse_result_rows", return_value=rows):
            code, out = self.run_cmd("fold-pairs", [fixture("h08_l06", {"ss/2.970V/125C": "P"})])
        self.assertEqual(code, 2)
        self.assertEqual(out.count("stated=none UNSTATED"), 27)
        self.assertNotIn("stated=(14", out)
        self.assertIn("(0 FAIL, 27 OPEN, MISSING or UNSTATED)", out)


class TestDecisionRecordSetupHold(unittest.TestCase):
    """The Answer table's one-bound-for-all-corners setup/hold numbers are the
    most demanding (largest) Liberty value over all 27 views, not one corner's."""

    def test_answer_row_is_worst_case_over_the_views(self):
        worst: dict = {}
        views = sorted((REPO / "views" / "liberty").glob("*.lib"))
        self.assertEqual(len(views), 27)
        for view in views:
            pin, kind = None, None
            for line in view.read_text().splitlines():
                if m := re.match(r"\s*(?:pin|bus)\s*\((\w+)", line):
                    pin = m[1]
                elif m := re.search(r"timing_type\s*:\s*(\w+)", line):
                    kind = m[1].split("_")[0]
                elif kind in ("setup", "hold") and (m := re.search(r'values\s*\("([^"]+)"', line)):
                    key = (pin, kind)
                    worst[key] = max(float(m[1]), worst.get(key, float("-inf")))
        record = (REPO / "spec" / "clock-pulse-bound-decision.md").read_text()
        row = next(l for l in record.splitlines() if l.startswith("| `CEN`, `GWEN`, `WEN`, `A`, `D`"))
        clauses = re.findall(
            r"setup at least (-?[\d.]+) ns and hold at least (-?[\d.]+) ns for ((?:`\w+`(?:, )?)+)", row)
        stated = {}
        for setup, hold, pins in clauses:
            for pin in re.findall(r"`(\w+)`", pins):
                stated[pin, "setup"], stated[pin, "hold"] = float(setup), float(hold)
        self.assertEqual(stated, worst)

    def test_answer_rows_name_their_gaps(self):
        """The Answer table is read on its own, so each row carries its gap."""
        record = (REPO / "spec" / "clock-pulse-bound-decision.md").read_text()
        rows = {l.split("|")[1].strip(): l for l in record.splitlines() if l.startswith("| ")}
        for phase in ("high", "low"):
            row = rows[f"`CLK` {phase} width, per corner"]
            self.assertIn("layout-derived", row)
            self.assertIn("alone", row)  # the shape the sweep shows: this phase short, the other at 10 ns
            self.assertIn("10 ns", row)
            self.assertIn("110 ohm of bit-line series resistance", row)
            self.assertIn("nominal devices only", row)
            self.assertIn(pattern.PULSE_RECORDS["layout"], row)  # the layout-load sweep record this bench reads its pairs from
        row = rows["The two together, per corner"]
        self.assertIn("not a bound at 9 corners", row)
        self.assertIn("18 of 27 corners pass their own pair", row)
        self.assertIn("sim/clk-pattern/records/", row)
        row = next(r for k, r in rows.items() if k.startswith("`CEN`, `GWEN`, `WEN`"))
        for gap in ("`CEN` rise in setup", "`CEN` fall in hold",
                    "`WEN` rise in setup", "`WEN` fall in hold"):
            self.assertIn(gap, row)

    def test_wordline_range_matches_the_per_corner_stated_pairs(self):
        evidence = REPO / "sim/clk-pattern/records/20261226-022308-4771ff4c.md"
        result = read_sections(evidence.read_text(), evidence.name)["Result"]
        header, *rows = table_rows(result, evidence.name)
        self.assertEqual(len(rows), 27)
        wlen = header.index("shortest `wl_en` (ns)")
        minima = [float(row[wlen]) for row in rows]
        span = f"{min(minima):.2f} to {max(minima):.2f} ns"
        self.assertGreaterEqual(min(minima), pattern.WLEN_MIN)

        decision = (REPO / "spec/clock-pulse-bound-decision.md").read_text()
        answer = next(line for line in decision.splitlines() if line.startswith("| The write at"))
        section = decision.split("## 3. The wordline pulse", 1)[1].split("## 4.", 1)[0]
        self.assertIn(span, answer)
        self.assertIn(span, section)

    def test_far_cell_margin_matches_its_record(self):
        """Section 3 anchors the 2 ns at the far cell with the numbers the
        `sim/wordline-rc` record states."""
        name = "sim/wordline-rc/records/20261222-102543-e0cb0aa8.md"
        evidence = (REPO / name).read_text()
        worst = re.search(r"Minimum floor-pulse WTV: ([\d.]+) V at `ss_125c_2\.97v`", evidence)
        self.assertIn("27/27 corners PASS", evidence)

        decision = (REPO / "spec/clock-pulse-bound-decision.md").read_text()
        section = decision.split("## 3. The wordline pulse", 1)[1].split("## 4.", 1)[0]
        section = " ".join(section.split())
        self.assertIn(name, section)
        self.assertIn("27 of 27 corners", section)
        self.assertIn(f"{worst.group(1)} V at `ss/125C/2.97V`", section)

    def test_cited_records_exist(self):
        """Every `sim/**/records/<id>.md` the decision record cites is committed."""
        record = (REPO / "spec" / "clock-pulse-bound-decision.md").read_text()
        cited = set(re.findall(r"(sim/[\w-]+/records/[\w.-]+\.md)", record))
        self.assertGreaterEqual(len(cited), 6)
        for rel in sorted(cited):
            self.assertTrue((REPO / rel).is_file(), rel)
        self.assertIn(pattern.PULSE_RECORDS["layout"], cited)
        self.assertIn(pattern.PULSE_RECORDS["20ff"], cited)
        self.assertIsNone(re.search(r"__[A-Z_0-9]+__", record))  # no mint-time placeholder left behind

    def test_section_1_table_is_the_layout_load_record(self):
        """The per-corner (high, low) grouping of section 1 is the layout-load
        sweep record's Result table, corner for corner."""
        record = (REPO / "spec" / "clock-pulse-bound-decision.md").read_text()
        section = record.split("## 1. Minimum `CLK` high and low width")[1].split("## 2.")[0]
        row = re.compile(r"^\| (?P<high>\d+) ns \| (?P<low>\d+) ns \| (?P<corners>[^|]+) \|$")
        label = re.compile(r"`(\w{2}/\d\.\d{3}V/-?\d+C)`")
        stated = {}
        for line in section.splitlines():
            if m := row.match(line):
                n = re.search(r"\((\d+) corners?\)", m["corners"])
                stated[float(m["high"]), float(m["low"])] = int(n.group(1)) if n else len(label.findall(m["corners"]))
        pairs = pattern.recorded_pairs("layout")
        counted = {}
        for pair in pairs.values():
            counted[pair] = counted.get(pair, 0) + 1
        self.assertEqual(stated, counted)
        self.assertEqual(sum(counted.values()), 27)


if __name__ == "__main__":
    unittest.main(verbosity=2)
