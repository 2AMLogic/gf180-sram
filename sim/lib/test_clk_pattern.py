#!/usr/bin/env python3
"""Offline tests for sim/clk-pattern/pattern.py (#1006) and the decision record
it supports, spec/clock-pulse-bound-decision.md.

No ngspice and no klt. The generator is held to its committed decks and
requests, and its clock to the two benches it extends. The reports graded here
are made up; no verdict or width in them is a measurement.

Run: python3 sim/lib/test_clk_pattern.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import Mock, patch

LIB = Path(__file__).resolve().parent
REPO = LIB.parents[1]
for folder in (LIB, *(LIB.parent / name for name in ("macro-smoke", "min-clock-pulse", "clk-pattern", "write-pulse"))):
    sys.path.insert(0, str(folder))

import pattern  # noqa: E402
import pulse  # noqa: E402
import smoke  # noqa: E402
import writepulse  # noqa: E402
from record_markdown import read_sections, table_rows  # noqa: E402

# The ratified matrix in order, as `klt sim` names its corners.
LABELS = [f"{p}/{v}0V/{t}C" for p in ("ff", "tt", "ss") for t in (-40, 25, 125) for v in ("2.97", "3.30", "3.63")]
FIRST = LABELS[0]
ROW = re.compile(r"^\| `([^`]+)` \| (\d+) ns[^|]*\| `[^`]*` \| (\d+) ns[^|]*\| `[^`]*` \|$", re.M)
ACTIVE = (1, 2, 3, 4, 5, 6, 7, 9)  # the cycles of smoke.OPS with CEN low


def record(load: str) -> str:
    return (REPO / pattern.PULSE_RECORDS[load]).read_text()


def stated(load: str) -> dict:
    """{label: variant tag} of the pair each corner's row in the sweep record states."""
    return {label: f"h{int(high):02d}_l{int(low):02d}" for label, high, low in ROW.findall(record(load))}


def first_row(load: str = "20ff") -> str:
    return next(line for line in record(load).splitlines(True) if line.startswith(f"| `{FIRST}` | 6 ns"))


@contextlib.contextmanager
def edited_record(text: str, load: str = "20ff"):
    """One load's sweep record replaced by `text`. Yields the path of the replacement."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "widths.md")
        path.write_text(text)
        with patch.dict(pattern.PULSE_RECORDS, {load: str(path)}):
            yield path


@contextlib.contextmanager
def reads():
    """The name of every file opened through `read_text` or `read_bytes`."""
    names = []
    real = Path.open

    def opened(path, *args, **kwargs):
        names.append(path.name)
        return real(path, *args, **kwargs)

    with patch.object(Path, "open", opened):
        yield names


def circuit(body: str) -> list[str]:
    """A deck's cards, without comments and the bench's own two probe sources."""
    return [line for line in body.splitlines() if line[:1] not in ("", "*") and line not in pattern.TAIL]


class Generator(unittest.TestCase):
    def test_reproduces_every_committed_file_from_one_read_of_each_input(self):
        names = set()
        for load, sources in (("20ff", []), ("layout", [pulse.bl_load.LOAD_JSON.name])):
            with self.subTest(load=load), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp, "new")
                for _ in range(2):  # the second run replaces the files of the first
                    with reads() as opened:
                        written = pattern.gen_all(out / "testbench", out / "requests", load)
                    inputs = [name for name in opened if name not in {path.name for path in written}]
                    self.assertEqual(inputs, [Path(pattern.PULSE_RECORDS[load]).name, *sources])
                files = [path.relative_to(out) for path in written]
                self.assertCountEqual(files, [path.relative_to(out) for path in out.glob("*/*")])
                self.assertEqual([f for f in files if (out / f).read_bytes() != (pattern.HERE / f).read_bytes()], [])
                names.update(files)
                for tag, deck in zip(pattern.tags(load), written[::2], strict=True):
                    report = {"netlist": {"path": str(deck)}}
                    self.assertEqual(pattern.parse_report(report), (tag, load, report))
        committed = [path.relative_to(pattern.HERE) for d in ("testbench", "requests") for path in (pattern.HERE / d).iterdir()]
        self.assertCountEqual(names, committed)
        self.assertEqual(pattern.gen_all.__defaults__[:2], (pattern.HERE / "testbench", pattern.HERE / "requests"))

    def test_each_request_runs_the_corners_its_sweep_record_states(self):
        for load, suffix in (("20ff", ""), ("layout", "_blload")):
            want = stated(load)
            self.assertEqual(list(want), LABELS)
            self.assertEqual(pattern.recorded_pairs(load), {label: pulse.parse_variant(tag) for label, tag in want.items()})
            for tag in pattern.PAIRS:
                request = json.loads((pattern.REQ_DIR / f"clkpat_{tag}{suffix}.json").read_text())
                got = [f"{u['process']['name']}/{u['supply_v']['vvdd']:.3f}V/{u['temperature_c']}C" for u in request["corners"]["units"]]
                self.assertEqual(got, [label for label in LABELS if tag in (want[label], pattern.ENVELOPE)], (load, tag))

    def test_a_uniform_clock_is_the_smoke_and_pulse_benches(self):
        for load in pattern.LOADS:
            for tag, widths in pattern.PAIRS.items():
                self.assertEqual(circuit(pattern.body(tag, load)), circuit(pulse.gen_klt(*widths, load)), (load, tag))
        smoke_deck = REPO / "sim/macro-smoke/testbench/tb_macro_write_read.klt.spice"
        with patch.object(pattern, "schedule", return_value=[(10.0, 10.0)] * len(smoke.OPS)):
            self.assertEqual(circuit(pattern.body("phase"))[1:], circuit(smoke_deck.read_text())[1:])  # [0] is the include

    def test_q_is_read_before_clk_falls_and_inputs_change_while_it_is_low(self):
        for tag in pattern.tags():
            tm = pattern.timing(tag)
            bits = smoke.op_bits(tm["ops"]).values()
            low = pulse.edge(0, 0)  # CLK is low until the first edge
            for i, (high, next_low) in enumerate(tm["sched"]):
                with self.subTest(tag=tag, op=i):
                    if tm["ops"][i][6] is not None:
                        self.assertTrue(0 < tm["samples"][i] < high)
                    self.assertLess(tm["setups"][i], low)
                    if any(v[i] != v[i - 1] for v in bits):
                        self.assertTrue(tm["setups"][i] > 0 and high is not None)
                low = next_low

    def test_the_reads_after_the_idle_cycles_expect_the_stored_words(self):
        self.assertEqual([op[6] for op in pattern.ops_of("idle")[8:]], [None] * 5 + [0xFFFFBEEF, 0x12345678])

    def test_a_read_cycle_without_a_usable_high_phase_is_refused(self):
        for high in (None, 1.0):
            sched = [(10.0, 10.0)] * 3 + [(high, 10.0)] + [(10.0, 10.0)] * 6
            with patch.object(pattern, "schedule", return_value=sched):
                with self.assertRaisesRegex(ValueError, "^phase: op 3 is sampled but its cycle has no valid high phase$"):
                    pattern.timing("phase")
        with self.assertRaisesRegex(ValueError, "^not a clk-pattern variant: 'h10_l10'$"):
            pattern.schedule("h10_l10")

    def test_a_bad_sweep_record_is_refused_before_anything_is_written(self):
        text, first = record("20ff"), first_row()
        end = text.index(first)
        cases = {
            "no markdown table": "### Result\n",
            r"no row for ff/2\.970V/-40C, ": text[:end],
            r"no row for ff/2\.970V/-40C$": text.replace(first, ""),
            r"`ff/2\.970V/-40C`: listed twice": text.replace(first, first * 2),
            r"`fs/2\.970V/-40C`: not a ratified corner": text.replace(first, first.replace("ff/", "fs/")),
            r"ff/2\.970V/-40C: no pair variant runs the stated pair \(6\.0, 6\.0\)$": text.replace(
                first, first.replace("| 4 ns (grid floor) | `4:P ", "| 6 ns | `4:F ")),
        }
        for cell in ("corrupt", ">= 10 ns", "6 ns (OPEN)", ""):
            cases[f"`ff/2.970V/-40C`: cannot read the high width: {re.escape(repr(cell))}$"] = text.replace(
                first, first.replace("| 6 ns |", f"| {cell} |"))
        for cell in ("corrupt", ">= 14 ns"):
            cases[f"`ff/2.970V/-40C`: cannot read the low width: {re.escape(repr(cell))}$"] = text.replace(
                first, first.replace("| 4 ns (grid floor) |", f"| {cell} |"))
        for error, old, new in (  # a minimum that its own pass/fail map does not bear out (#2701)
            ("high width '4 ns' does not follow from its map '4:F 6:P 8:P 10:P 12:P 14:P'", "| 6 ns |", "| 4 ns |"),
            (r"low width '4 ns \(grid floor\)' does not follow from its map '4:F 6:P 8:P 10:P'", "| `4:P 6:P", "| `4:F 6:P"),
            ("high width '6 ns' does not follow from its map '4:F 6:F 6:P 8:P 10:P 12:P 14:P'", "`4:F 6:P", "`4:F 6:F 6:P"),
            ("low width '4 ns' misstates the grid floor", "| 4 ns (grid floor) |", "| 4 ns |"),
            ("cannot read the high width: '6 ns' / '4:F 6:P 8:O 10:P 12:P 14:P'", "8:P 10:P 12:P", "8:O 10:P 12:P"),
        ):
            cases[f"`ff/2.970V/-40C`: {error}$"] = text.replace(first, first.replace(old, new))
        for error, bad in cases.items():
            with self.subTest(error), tempfile.TemporaryDirectory() as tmp, edited_record(bad):
                self.assertNotEqual(bad, text)
                with self.assertRaisesRegex(pattern.RecordError, error):
                    pattern.gen_all(Path(tmp, "testbench"), Path(tmp, "requests"))
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_a_width_the_sweep_did_not_bracket_is_no_pair(self):
        text, first = record("20ff"), first_row()
        _, corner, _, high_map, low, low_map, _ = first.split("|")
        for row in (
            f"|{corner}| >= 14 ns | `4:F 6:F 8:F 10:F 12:F 14:F` |{low}|{low_map}|\n",
            f"|{corner}| OPEN | `4:F 6:? 8:P 10:P 12:P 14:P` |{low}|{low_map}|\n",
            f"|{corner}| 6 ns |{high_map}| >= 10 ns | `4:F 6:F 8:F 10:F` |\n",
        ):
            with self.subTest(row=row), tempfile.TemporaryDirectory() as tmp, edited_record(text.replace(first, row)):
                self.assertIsNone(pattern.recorded_pairs("20ff")[FIRST])
                self.assertEqual(len(pattern.request("h06_l04")["corners"]["units"]), 19)
                pattern.gen_all(Path(tmp, "testbench"), Path(tmp, "requests"))  # written without the corner, not refused
                units = [len(json.loads(Path(tmp, f"requests/clkpat_{tag}.json").read_text())["corners"]["units"]) for tag in pattern.PAIRS]
                self.assertEqual(units, [19, 2, 4, 27])  # the 8 ns / 6 ns request still runs every corner
                code, lines, last = fold()
                self.assertEqual((code, lines[FIRST]), (2, "none UNSTATED (the record states no width for this corner)"))
                self.assertIn("(0 FAIL, 1 OPEN, MISSING or UNSTATED)", last)

    def test_a_minimum_is_the_first_pass_above_the_last_failure(self):
        text, first = record("20ff"), first_row()
        with edited_record(text.replace(first, first.replace("| 6 ns | `4:F 6:P 8:P", "| 8 ns | `4:P 6:F 8:P"))):
            self.assertEqual(pattern.recorded_pairs("20ff")[FIRST], (8.0, 4.0))  # the pass at 4 ns is below a failure
        beside_a_sentinel = first.replace("| 6 ns |", "| >= 14 ns |").replace("| `4:P 6:P", "| `4:F 6:P")
        with edited_record(text.replace(first, beside_a_sentinel)):
            with self.assertRaisesRegex(pattern.RecordError, r"low width '4 ns \(grid floor\)' does not follow from its map"):
                pattern.recorded_pairs("20ff")

    def test_no_width_a_committed_sweep_failed_is_read_as_a_minimum(self):
        """Each failing point of each committed map, stated as its corner's minimum in a copy of the record (#2701)."""
        for load, rel in pattern.PULSE_RECORDS.items():
            text, refused = record(load), []
            for cells in pattern.pulse_result_rows(text, rel):
                row = f"| {' | '.join(cells)} |\n"
                self.assertEqual(text.count(row), 1)
                for axis, at in (("high", 1), ("low", 3)):
                    points = cells[at + 1].strip("`")
                    for width in re.findall(r"(\d+):F", points):
                        bad = text.replace(row, f"| {' | '.join([*cells[:at], f'{width} ns', *cells[at + 1:]])} |\n")
                        error = f"{cells[0]}: {axis} width '{width} ns' does not follow from its map {points!r}"
                        with self.subTest(load=load, corner=cells[0], axis=axis, width=width), edited_record(bad, load) as path:
                            with self.assertRaisesRegex(pattern.RecordError, f"^{re.escape(f'{path}: {error}')}$"):
                                pattern.recorded_pairs(load)
                        refused.append((axis, int(width)))
            self.assertEqual(sorted(refused), [("high", 4)] * 25 + [("high", 6)] * 5 + [("low", 4)], load)

    def test_every_banner_names_the_file_the_deck_includes(self):
        for load in pattern.LOADS:
            for tag in pattern.tags(load):
                banner, cards = pattern.body(tag, load).split("\n.include '", 1)
                sentence = f" The DUT include is\n* {cards.partition(chr(39))[0]},\n* the array-stripped copy of design/netlist/sram_256x32.spice.\n"
                self.assertIn(sentence, banner, (load, tag))

    def test_a_layout_deck_takes_its_hash_and_its_load_from_one_read(self):
        data = pulse.bl_load.LOAD_JSON.read_bytes()
        changed = json.loads(data)
        wire, changed["wire"]["deck_ff"] = changed["wire"]["deck_ff"], 77
        for render in (
            lambda: pulse.gen_klt(6, 4, "layout"),
            lambda: pattern.body("h06_l04", "layout"),
            lambda: writepulse.body("h06_l04", (6, 4)),
        ):
            source = Mock(**{"read_bytes.side_effect": [data, json.dumps(changed).encode()]})
            with patch.object(pulse.bl_load, "LOAD_JSON", source):
                deck = render()
            self.assertIn(f"* sha256 {hashlib.sha256(data).hexdigest()}:\n* wire {wire} fF per bit line", deck)
            self.assertIn(f"\nCbl0 BL0 VSS {wire}f\nCblb0 BLB0 VSS {wire}f\n", deck)

    def test_gen_klt_writes_the_requested_load_and_lists_the_files(self):
        for argv, load in ((["gen-klt"], "20ff"), (["gen-klt", "--load", "layout"], "layout")):
            out = io.StringIO()
            with patch.object(pattern, "gen_all", return_value=[Path("a"), Path("b")]) as gen, contextlib.redirect_stdout(out):
                self.assertEqual(pattern.main(argv), 0)
            gen.assert_called_once_with(load=load)
            self.assertEqual(out.getvalue(), "a\nb\n")


def report(tag: str, corners: dict, suffix: str = "") -> dict:
    """A report of one variant. Every corner reads each word correctly with 2.5 ns
    `wl_en` pulses, except for the samples `corners` gives it (None: no value)."""
    rows = []
    for label, changed in corners.items():
        process, supply, temp = label.split("/")
        vdd = float(supply[:-1])
        values = {f"q{b}_op{i}": vdd * (op[6] >> b & 1) for i, op in enumerate(pattern.ops_of(tag)) if op[6] is not None for b in range(32)}
        if tag in pattern.PAIRS:
            values |= {f"{name}_op{i}": ns * 1e-9 for i in ACTIVE for name, ns in (("wlen", 2.5), ("clk_to_wlen", 1.5))}
        rows.append({
            "corner_id": label, "process": process, "supply_v": {"vvdd": vdd}, "temperature_c": int(temp[:-1]), "status": "ran",
            "measurements": [{"name": n, "value": v} for n, v in {**values, **changed}.items()],
        })
    return {"netlist": {"path": f"tb_clkpat_{tag}{suffix}.klt.spice"}, "corners": rows}


def run(command: str, *reports) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of one grading command on report files, each read once."""
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        paths = [Path(tmp, f"report-{i}.json") for i in range(len(reports))]
        for path, rep in zip(paths, reports):
            path.write_text(json.dumps(rep))
        with reads() as opened, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pattern.main([command, *map(str, paths)])
    repeated = [name for name, n in Counter(opened).items() if n > 1]
    assert not repeated, f"read more than once: {repeated}"
    return code, out.getvalue(), err.getvalue()


def fold(load="20ff", drop=(), **changed) -> tuple[int, dict, str]:
    """Fold the pair reports as their requests run them: every corner at its stated pair,
    except those in `drop`, and every other corner at the 8 ns / 6 ns pair as well. A variant
    left with no corner has no report.
    Returns the exit code, what each corner's line says after `stated=`, and the last line."""
    suffix, want = pattern.LOADS[load], stated(load)

    def runs(tag: str, label: str) -> bool:
        return label not in drop if want.get(label) == tag else tag == pattern.ENVELOPE

    corners = {tag: [label for label in LABELS if runs(tag, label)] for tag in pattern.PAIRS}
    reports = [report(tag, dict.fromkeys(labels, changed.get(tag, {})), suffix) for tag, labels in corners.items() if labels]
    code, out, _ = run("fold-pairs", *reports)
    *lines, last = out.splitlines()
    assert [line.split(" ")[:2] for line in lines] == [["PAIR:", label] for label in LABELS], out
    return code, {line.split(" ")[1]: line.split("stated=")[1] for line in lines}, last


LOW, MID, SHORT = {"q0_op3": 0.0}, {"q0_op3": 1.65}, {"wlen_op3": 1.999e-9}  # bit 0 of the word read in cycle 3 is a 1
NO_Q, NO_WIDTH = {"q0_op3": None}, {"wlen_op3": None}


class Grading(unittest.TestCase):
    def test_one_corner(self):
        good = "words_bad=0 unmeasured_bits=0"
        for tag, changed, code, verdict in (
            ("phase", {}, 0, f"PASS ({good} undefined_bits=0)"),
            ("phase", LOW, 1, "FAIL (words_bad=1 unmeasured_bits=0)"),
            ("phase", MID, 1, "FAIL (words_bad=1 unmeasured_bits=0)"),
            ("phase", NO_Q, 2, "OPEN (words_bad=0 unmeasured_bits=1 klt_status=ran)"),
            ("idle", {"q0_op13": None}, 2, "OPEN (words_bad=0 unmeasured_bits=1 klt_status=ran)"),
            ("h04_l04", {"wlen_op3": 2e-9}, 0, f"PASS ({good} undefined_bits=0)"),
            ("h04_l04", SHORT, 1, f"FAIL ({good})"),
            ("h04_l04", NO_WIDTH, 2, f"OPEN ({good} klt_status=ran)"),
            ("h04_l04", {**NO_WIDTH, "wlen_op9": 1.999e-9}, 1, f"FAIL ({good})"),
            ("h04_l04", {**NO_WIDTH, **LOW}, 1, "FAIL (words_bad=1 unmeasured_bits=0)"),
            ("h04_l04", {**SHORT, **NO_Q}, 1, "FAIL (words_bad=0 unmeasured_bits=1)"),
            ("h04_l04", {"clk_to_wlen_op3": None}, 0, f"PASS ({good} undefined_bits=0)"),
        ):
            for suffix in ("", "_blload") if tag in pattern.PAIRS else ("",):
                with self.subTest(tag=tag + suffix, changed=changed):
                    got, out, _ = run("check-klt", report(tag, {"tt/3.300V/25C": changed}, suffix))
                    lines = out.splitlines()
                    self.assertEqual((got, lines[0]), (code, f"RESULT: tt/3.300V/25C {tag}{suffix} {verdict}"))
                    self.assertEqual(lines[-1], f"RESULT: {tag}{suffix} = {verdict[:4]} over 1 corners")
                    self.assertEqual(len(lines), 3 if tag in pattern.PAIRS else 2)

    def test_the_printed_widths_are_in_ns(self):
        _, out, _ = run("check-klt", report("h04_l04", {"tt/3.300V/25C": NO_WIDTH}))
        widths = json.loads(out.splitlines()[1].removeprefix("WL: "))
        want = {f"wlen_op{i}": 2.5 for i in ACTIVE} | {f"clk_to_wlen_op{i}": 1.5 for i in ACTIVE} | NO_WIDTH
        self.assertEqual({k: v and round(v, 9) for k, v in widths.items() if "wlen" in k}, want)

    def test_the_worst_report_sets_the_exit_code(self):
        good, bad, open_ = (report("phase", {"tt/3.300V/25C": changed}) for changed in ({}, LOW, NO_Q))
        for reports, code in (((bad, open_, good), 1), ((open_, bad), 1), ((open_, good), 2), ((good, good), 0)):
            self.assertEqual(run("check-klt", *reports)[0], code)

    def test_the_script_exits_with_the_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "report.json")
            path.write_text(json.dumps(report("phase", {"tt/3.300V/25C": LOW})))
            got = subprocess.run([sys.executable, pattern.HERE / "pattern.py", "check-klt", path], capture_output=True, text=True)
        self.assertEqual((got.returncode, got.stdout.splitlines()[-1]), (1, "RESULT: phase = FAIL over 1 corners"), got.stderr)

    def test_each_width_the_grader_expects_is_measured_by_the_request(self):
        for tag in pattern.PAIRS:
            request = json.loads((pattern.REQ_DIR / f"clkpat_{tag}_blload.json").read_text())
            measured = [m["name"] for m in request["measurements"] if m["name"].startswith("wlen_")]
            self.assertEqual([name for _, name in pattern.wlen_probes(pattern.ops_of(tag))], measured)
            self.assertEqual(measured, [f"wlen_op{i}" for i in ACTIVE])

    def test_reports_that_cannot_be_graded_are_refused(self):
        twice = report("h04_l04", {"tt/3.300V/25C": {}})
        twice["corners"] *= 2
        repeated = "ERROR: h04_l04: corner tt/3.300V/25C appears 2 times in one report (one row per corner)\n"
        pair, layout = report("h04_l04", {}), report("h08_l04", {}, "_blload")
        for command, reports, error in (
            ("check-klt", [twice], repeated),
            ("fold-pairs", [twice], repeated),
            ("fold-pairs", [pair, layout], "ERROR: h08_l04_blload is at the layout load, the others at 20ff\n"),
            ("fold-pairs", [layout, pair], "ERROR: h04_l04 is at the 20ff load, the others at layout\n"),
            ("fold-pairs", [pair, report("phase", {})], "ERROR: phase is not a pair variant\n"),
            ("fold-pairs", [pair, pair], "ERROR: h04_l04 appears in more than one report\n"),
        ):
            with self.subTest(error=error, command=command):
                self.assertEqual(run(command, *reports), (1, "", error))
        with self.assertRaisesRegex(ValueError, "^report is not a clk-pattern variant: "):
            pattern.parse_report({"netlist": {"path": "x/tb_min_clk_h10_l10.klt.spice"}, "corners": []})


class FoldPairs(unittest.TestCase):
    def test_every_corner_is_read_from_the_variant_its_record_states(self):
        for load, suffix in pattern.LOADS.items():
            code, lines, last = fold(load)
            self.assertEqual(code, 0)
            for label, tag in stated(load).items():
                high, low = pattern.PAIRS[tag]
                self.assertEqual(lines[label], f"({high:g},{low:g}) variant={tag}{suffix} PASS wlen_min=2.500ns")
            self.assertEqual(last, f"RESULT: fold-pairs over 4 pair variants at the {load} load (0 FAIL, 0 OPEN, MISSING or UNSTATED)")
        with edited_record(""):  # the two records state the same pairs, so spoil the one that must not be read
            self.assertEqual(fold("layout")[0], 0)

    def test_a_corner_that_was_not_run_is_missing(self):
        code, lines, last = fold(drop=("tt/3.300V/25C",))
        self.assertEqual(code, 2)
        self.assertEqual(lines["tt/3.300V/25C"], "(6,4) variant=h06_l04 MISSING (not run at this corner)")
        self.assertIn("(0 FAIL, 1 OPEN, MISSING or UNSTATED)", last)
        unrun = [label for label, tag in stated("20ff").items() if tag == "h04_l04"]
        code, lines, last = fold(drop=unrun)  # no report of the 4 ns / 4 ns variant at all
        self.assertEqual((code, {lines[label] for label in unrun}), (2, {"(4,4) variant=h04_l04 MISSING (not run at this corner)"}))
        self.assertEqual(last, "RESULT: fold-pairs over 3 pair variants at the 20ff load (0 FAIL, 2 OPEN, MISSING or UNSTATED)")

    def test_fail_outranks_open_and_the_shortest_width_is_printed(self):
        unmeasured = {f"wlen_op{i}": None for i in ACTIVE}
        code, lines, last = fold(h04_l04={"wlen_op5": 1.5e-9}, h08_l06=unmeasured)
        self.assertEqual(code, 1)
        self.assertEqual(lines["ff/3.300V/-40C"], "(4,4) variant=h04_l04 FAIL wlen_min=1.500ns")
        self.assertEqual(lines["ss/2.970V/125C"], "(8,6) variant=h08_l06 OPEN")
        self.assertIn("(2 FAIL, 1 OPEN, MISSING or UNSTATED)", last)
        self.assertEqual(fold(h08_l06=unmeasured)[0], 2)


class DecisionRecord(unittest.TestCase):
    """The numbers in spec/clock-pulse-bound-decision.md match the views and records they come from."""

    def setUp(self):
        self.text = (REPO / "spec/clock-pulse-bound-decision.md").read_text()
        self.rows = {line.split("|")[1].strip(): line for line in self.text.splitlines() if line.startswith("| ")}

    def row(self, start: str) -> str:
        return next(line for name, line in self.rows.items() if name.startswith(start))

    def section(self, start: str, end: str) -> str:
        return " ".join(self.text.split(start, 1)[1].split(end, 1)[0].split())

    def test_setup_and_hold_are_the_largest_over_all_views(self):
        worst = {}
        views = list((REPO / "views/liberty").glob("*.lib"))
        self.assertEqual(len(views), 27)
        for view in views:
            pin = kind = None
            for name, timing, value in re.findall(
                r'^\s*(?:pin|bus)\s*\((\w+)|timing_type\s*:\s*(\w+)|values\s*\("([^"]+)"', view.read_text(), re.M
            ):
                pin = name or pin
                kind = None if name else timing.split("_")[0] or kind
                if value and kind in ("setup", "hold"):
                    worst[pin, kind] = max(float(value), worst.get((pin, kind), float("-inf")))
        stated_bounds = {}
        for setup, hold, pins in re.findall(
            r"setup at least (-?[\d.]+) ns and hold at least (-?[\d.]+) ns for ((?:`\w+`(?:, )?)+)", self.row("`CEN`, `GWEN`, `WEN`, `A`, `D`")
        ):
            for pin in re.findall(r"`(\w+)`", pins):
                stated_bounds[pin, "setup"], stated_bounds[pin, "hold"] = float(setup), float(hold)
        self.assertEqual(stated_bounds, worst)

    def test_each_answer_states_its_gaps(self):
        widths = ("layout-derived", "alone", "10 ns", "110 ohm of bit-line series resistance", "nominal devices only", pattern.PULSE_RECORDS["layout"])
        for start, gaps in {
            "`CLK` high width, per corner": widths,
            "`CLK` low width, per corner": widths,
            "The two together, per corner": ("not a bound at 9 corners", "18 of 27 corners pass their own pair", "sim/clk-pattern/records/"),
            "`CEN`, `GWEN`, `WEN`": ("`CEN` rise in setup", "`CEN` fall in hold", "`WEN` rise in setup", "`WEN` fall in hold"),
        }.items():
            for gap in gaps:
                self.assertIn(gap, self.row(start))

    def test_the_wordline_pulse_range_and_far_cell_margin(self):
        section = self.section("## 3. The wordline pulse", "## 4.")
        evidence = REPO / "sim/clk-pattern/records/20261226-022308-4771ff4c.md"
        header, *rows = table_rows(read_sections(evidence.read_text(), evidence.name)["Result"], evidence.name)
        self.assertEqual(len(rows), 27)
        widths = [float(row[header.index("shortest `wl_en` (ns)")]) for row in rows]
        self.assertGreaterEqual(min(widths), pattern.WLEN_MIN)
        for text in (self.row("The write at"), section):
            self.assertIn(f"{min(widths):.2f} to {max(widths):.2f} ns", text)
        name = "sim/wordline-rc/records/20261222-102543-e0cb0aa8.md"
        far_cell = (REPO / name).read_text()
        self.assertIn("27/27 corners PASS", far_cell)
        margin = re.search(r"Minimum floor-pulse WTV: ([\d.]+) V at `ss_125c_2\.97v`", far_cell)[1]
        for text in (name, "27 of 27 corners", f"{margin} V at `ss/125C/2.97V`"):
            self.assertIn(text, section)

    def test_every_cited_record_is_committed(self):
        cited = set(re.findall(r"sim/[\w-]+/records/[\w.-]+\.md", self.text))
        self.assertLessEqual(set(pattern.PULSE_RECORDS.values()), cited)
        self.assertEqual([path for path in cited if not (REPO / path).is_file()], [])
        self.assertNotRegex(self.text, r"__[A-Z_0-9]+__")  # a placeholder left unfilled

    def test_section_1_groups_the_corners_as_the_layout_sweep_does(self):
        section = self.text.split("## 1. Minimum `CLK` high and low width")[1].split("## 2.")[0]
        grouped = {}
        for high, low, corners in re.findall(r"^\| (\d+) ns \| (\d+) ns \| ([^|]+) \|$", section, re.M):
            count = re.search(r"\((\d+) corners?\)", corners)
            grouped[f"h{int(high):02d}_l{int(low):02d}"] = int(count[1]) if count else len(re.findall(r"`\w\w/[^`]+C`", corners))
        self.assertEqual(grouped, Counter(stated("layout").values()))


if __name__ == "__main__":
    unittest.main()
