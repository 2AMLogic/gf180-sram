#!/usr/bin/env python3
"""Offline tests for the layout-derived bit-line load bench (issues #851, #869):
`sim/macro-smoke/bl_load.py` and `sim/pex/bitline-load/derive.py`.

No PDK, no ngspice, no klt, no batch fleet. The expected values are committed
evidence wherever there is some: the decks and requests, the load file and the
extraction report it came from, and the tables in the records. The grader's
fail-closed rules are checked by editing one archived corner that passes.

Run: python3 sim/lib/test_bitline_load.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SMOKE_DIR = REPO / "sim" / "macro-smoke"
PEX_DIR = REPO / "sim" / "pex" / "bitline-load"
sys.path[:0] = [str(SMOKE_DIR), str(REPO / "sim" / "lib"), str(PEX_DIR)]

import bl_load as bl  # noqa: E402  (path-injected imports)
import derive  # noqa: E402
import klt_bench  # noqa: E402
import smoke  # noqa: E402

CORNERS = SMOKE_DIR / "corners"
FAILING = CORNERS / "20261221-175221-518770e"  # before the read-path probes
DIAGNOSED = CORNERS / "20261221-234509-c85f461"  # the same failure, with them
FIXED = CORNERS / "20261222-033529-7051582"
TT = "tt/3.300V/25C"
LATE_READS = (  # one corner of DIAGNOSED
    "RESULT: ss/3.630V/-40C readpath wlen_sen=0.907..0.908ns sen_qclk=0.681..0.681ns sen_rise_wlen_fall=2.358..2.359ns; "
    "low side at q_clk above half: read0 37 of 52, read1 0 of 108; "
    "half-VDD after s_en (bits 0, 4): read0 0.677..0.695ns never=0, read1 0.608..0.645ns never=0; "
    "class (bits 0, 4): read0: on_time=1 late=4 never=0 wrong=0, read1: on_time=5 late=0 never=0 wrong=0; "
    "settled at the sample instant toward: read0 data=5 other=0 neither=0 both=0, read1 data=5 other=0 neither=0 both=0; "
    "recorded, not graded"
)
LABELS = [klt_bench.report_label(*key) for key in klt_bench.matrix_keys()]


def read_json(path) -> dict:
    return json.loads(Path(path).read_text())


def sha256(path) -> str:
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cards(body: str) -> list:
    return [ln for ln in body.splitlines() if not ln.startswith("*")]


class DeckTest(unittest.TestCase):
    def test_both_loads_regenerate_their_committed_deck_and_request_only(self):
        pairs = {"layout": (bl.BODY, bl.REQUEST), "20ff": (bl.CONTROL_BODY, bl.CONTROL_REQUEST)}
        for standin in pairs:
            with self.subTest(standin), tempfile.TemporaryDirectory() as d, mock.patch.object(bl, "HERE", Path(d)):
                for name in ("testbench", "requests"):
                    (Path(d) / name).mkdir()
                self.assertEqual(bl.main(["gen-klt", "--standin", standin]), 0)
                written = {str(p.relative_to(d)): p.read_text() for p in Path(d).rglob("*.*")}
                self.assertEqual(written, {rel: (SMOKE_DIR / rel).read_text() for rel in pairs[standin]})
        with self.assertRaises(ValueError):
            bl.gen_klt("56ff")

    def test_a_staged_request_names_its_own_deck(self):
        with tempfile.TemporaryDirectory() as d:
            deck, request = Path(d) / "x.spice", Path(d) / "requests" / "x.json"
            request.parent.mkdir()
            bl.main(["gen-klt", "--standin", "20ff", "--out", str(deck), "--request-out", str(request)])
            self.assertEqual(read_json(request)["netlist"], "../x.spice")
            self.assertEqual(deck.read_text(), bl.gen_klt("20ff"))

    def test_the_decks_are_the_smoke_deck_with_another_load_and_probes_that_only_read(self):
        theirs, control, ours = (cards(body) for body in (smoke.gen_klt(), bl.gen_klt("20ff"), bl.gen_klt()))
        n = len(theirs)
        probes = control[n:]
        self.assertEqual(control[:n], theirs)
        self.assertEqual(ours[-len(probes) :], probes)
        load = re.compile(r"(Cblb?|XJblb?)\d+ ")
        self.assertEqual(
            [ln for ln in ours[: -len(probes)] if not load.match(ln)], [ln for ln in theirs if not load.match(ln)]
        )
        nodes = {re.match(r"Bp_\w+ (p_\w+) 0 V='", ln)[1] for ln in probes}
        self.assertEqual(len(nodes), len(probes))
        self.assertFalse(nodes & set(re.findall(r"\w+", "\n".join(ours[: -len(probes)]))))
        # every probe is measured, and nothing else is
        read = {n for m in bl.klt_request()["measurements"] for n in re.findall(r"v\((p_\w+)\)", m["spice"])}
        self.assertEqual(read, nodes)

    def test_the_junction_multiplier_is_the_number_of_rows_replaced(self):
        for ops, rows in ((None, 61), ([(0, 1, 1, 0x08, 0, 0)], 63)):
            out = []
            smoke.reduced_array(out.append, ops, standin=bl.standin_layout(bl.load_doc()))
            self.assertEqual([ln.split()[-1] for ln in out if ln.startswith("XJ")], [f"m={rows}"] * 256)

    def test_swapped_junction_cards_are_refused(self):
        load = bl.load_doc()
        j = load["junction"]
        j["source_on_bit_line"], j["drain_on_bit_line"] = j["drain_on_bit_line"], j["source_on_bit_line"]
        with self.assertRaises(ValueError):
            bl.standin_layout(load)


# -- derive.py: the committed parasitics, with devices rebuilt around them -----


def device(s, g, d, cell=derive.BITCELL, w=0.24, source_side=True):
    wide, narrow = (0.1684, 1.72), (0.1022, 0.96)
    (as_, ps), (ad, pd) = (wide, narrow) if source_side else (narrow, wide)
    return {
        "class": "nfet",
        "nets": {"s": s, "g": g, "d": d, "b": "VSS"},
        "params": {"l_um": 0.28, "w_um": w, "as_um2": as_, "ad_um2": ad, "ps_um": ps, "pd_um": pd},
        "instance_path": [{"cell": "half"}, {"cell": cell}],
    }


def raw_report() -> tuple:
    """(report, bit lines): the committed extraction with the bulk it omits put
    back. The committed file has no devices[], so which line is whose complement
    or shares its column select is this fixture's choice: lines 2p and 2p + 1
    are column p, on select p % 4."""
    rep = read_json(PEX_DIR / "extract-report.json")
    del rep["_note"], rep["_slim"]
    par = rep["parasitics"]
    lines = [n["net"] for n in par["nets"] if n["net"] not in derive.SUPPLIES]
    devices = []
    for k, bit_line in enumerate(lines):
        for r in range(derive.ROWS):
            node, other = f"q{k}_{r}", f"q{k ^ 1}_{r}"
            ends = (node, bit_line) if k % 2 else (bit_line, node)
            devices.append(device(ends[0], f"wl{r}", ends[1], source_side=not k % 2))
            devices.append(device("VSS", node, other, w=0.36))  # the cell's pull-down
        devices.append(device(bit_line, f"csel{k // 2 % 4}", f"mbl{k}", cell="io_slice", w=2.0))
    rep.update(devices=devices, nets=[{"name": n} for n in lines])
    par["nets"][0]["terminals"] = [{"device": "$1"}, {"device": "$2"}]
    par["leg_resistance_spread"] = [{"net": lines[0]}]
    rep["warnings"] = [derive.LEG_SPREAD_WARNING + lines[0], "another warning"]
    return rep, lines


class DeriveTest(unittest.TestCase):
    def run_cli(self, rep, *cmds):
        """Each command's output files, by name; they all read the same report."""
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            raw = Path(d) / "raw.json"
            raw.write_text(json.dumps(rep))
            for cmd, *args in cmds:
                args = [str(Path(d) / a[1:]) if a.startswith("@") else a for a in args]
                self.assertEqual(derive.main([cmd, str(raw), *args]), 0)
            raw.unlink()
            return {p.name: read_json(p) for p in Path(d).iterdir()}

    def test_the_committed_files_come_from_the_committed_layout_and_from_each_other(self):
        rep, lines = raw_report()
        committed, load = read_json(PEX_DIR / "extract-report.json"), bl.load_doc()
        self.assertEqual(committed["file"]["path"], "layout/macro/sram_256x32.gds")
        self.assertEqual(committed["provenance"]["input"]["content_hash"], sha256(REPO / committed["file"]["path"]))
        report = ["--report", "sim/pex/bitline-load/extract-report.json"]
        out = self.run_cli(
            rep,
            ("request", "--gds", "a.gds", "--netlist-out", "a.spice", "-o", "@request"),
            ("load", *report, "-o", "@load", "--compact-out", "@compact"),
            ("load", *report, "-o", "@load2", "--slim-out", "@slim2"),
            ("slim", "-o", "@slim"),
        )
        # The deck lumps line-to-line coupling to ground, which holds only
        # while no line couples to its complement or to a column read with it.
        for key in ("to_own_complement_ff_max", "to_same_column_select_ff_max"):
            self.assertEqual(load["wire"]["neighbours"][key], 0)
            out["load"]["wire"]["neighbours"][key] = 0  # the fixture's pairing, not the layout's
        self.assertEqual(out["load"], load)
        slim = out["compact"].pop("_slim")
        self.assertIn("(2 legs), parasitics.leg_resistance_spread and 1 per-net leg-spread warnings", slim)
        self.assertEqual(out["compact"].pop("warnings"), ["another warning"])
        del committed["_note"], committed["_slim"], committed["warnings"]
        self.assertEqual(out["compact"], committed)
        self.assertEqual(out["slim"], out["slim2"])
        self.assertEqual(out["slim"].pop("devices"), rep["devices"])
        self.assertEqual(out["slim"].pop("nets"), rep["nets"])
        self.assertEqual(out["slim"].pop("_slim"), slim)
        self.assertEqual(out["slim"].pop("warnings"), ["another warning"])
        self.assertEqual(out["slim"], committed)
        request = out["request"]
        self.assertEqual((request["file"], request["output"], request["deck"]), ("a.gds", "a.spice", "gf180mcu"))
        self.assertEqual(request["critical_nets"], sorted(lines))
        self.assertEqual(request["parasitics_nets"], sorted(lines) + ["VDD", "VSS"])
        self.assertIs(request["parasitics"], True)

    def test_junction_geometry_is_the_committed_bitcell_extraction(self):
        cell = read_json(REPO / "sim" / "pex" / "extract-report.json")
        gds = REPO / "layout" / "bitcell" / "sram_bitcell_6t.gds"
        self.assertEqual(cell["provenance"]["input"]["content_hash"], sha256(gds))
        junction = bl.load_doc()["junction"]
        for card, terminal, net in (("source_on_bit_line", "s", "BL"), ("drain_on_bit_line", "d", "BLB")):
            params = next(d["params"] for d in cell["devices"] if d["nets"][terminal] == net)
            for key in ("l_um", "w_um", "as_um2", "ad_um2", "ps_um", "pd_um"):
                self.assertEqual(junction[card][key], params[key], (card, key))

    def test_coupling_is_classified_by_complement_and_column_select(self):
        rep, lines = raw_report()
        for n in rep["parasitics"]["nets"]:
            n["coupled"] = []
        rep["parasitics"]["nets"][4]["coupled"] = [
            {"net": lines[5], "capacitance_ff": 0.7},  # its own complement
            {"net": lines[12], "capacitance_ff": 0.4},  # column 6, on the same select
            {"net": lines[6], "capacitance_ff": 0.9},  # column 3, on another
            {"net": "VSS", "capacitance_ff": 0.25},
        ]
        doc = derive.load_table(rep, "r.json")
        nb, row = doc["wire"]["neighbours"], doc["nets"][4]
        self.assertEqual((nb["to_own_complement_ff_max"], nb["to_same_column_select_ff_max"]), (0.7, 1.1))
        self.assertEqual((row["bit_line_coupling_ff"], row["supply_coupling_ff"]), (2.0, 0.25))

    def test_a_report_that_does_not_describe_the_bit_lines_is_refused(self):
        def rename(rep, old, new):
            for d in rep["devices"]:
                d["nets"] = {t: new if net == old else net for t, net in d["nets"].items()}

        count = "expected 256 nets with 64 access devices each"
        measured = "the parasitic pass measured"
        cases = {
            "no devices": (lambda r, n: r.update(devices=[]), "carries no devices"),
            "a device short": (lambda r, n: r["devices"].pop(0), count),
            "a line short": (lambda r, n: r["devices"].__delitem__(slice(0, 129)), count),
            "a supply on a line": (lambda r, n: rename(r, n[3], "VDD"), "supply names on bit lines: VDD"),
            "a line not measured": (lambda r, n: r["parasitics"]["nets"].pop(3), measured),
            "a supply not measured": (lambda r, n: r["parasitics"]["nets"].pop(), measured),
            "another net measured": (lambda r, n: r["parasitics"]["nets"].append({"net": "wl0"}), measured),
            "no lateral coupling": (lambda r, n: r["parasitics"].update(lateral_coupling="skipped"), "'skipped'"),
            "a cross-coupled pair of cells": (
                lambda r, n: r["devices"].append(device("VSS", "q4_0", "q9_0", w=0.36)),
                "do not pair up",
            ),
            "a line on two selects": (
                lambda r, n: r["devices"].append(device(n[6], "csel0", "VDD", cell="pre", w=1.0)),
                "expected 4 column selects",
            ),
            "a line on no select": (lambda r, n: r["devices"].pop(128), "expected 4 column selects"),
            "an unscoped neighbour": (
                lambda r, n: r["parasitics"]["nets"][5]["coupled"].append({"net": "wl0", "capacitance_ff": 1}),
                "couples to a net outside the scoped set: wl0",
            ),
            "two bit-line diffusions": (
                lambda r, n: r["devices"][0]["params"].update(as_um2=0.2),
                "bit-line-side diffusion",
            ),
            "two storage diffusions": (
                lambda r, n: r["devices"][0]["params"].update(ad_um2=0.2),
                "storage-side diffusion",
            ),
            "a layout elsewhere": (lambda r, n: r["file"].update(path="/elsewhere/a.gds"), "outside this repository"),
        }
        for why, (edit, message) in cases.items():
            with self.subTest(why):
                rep, lines = raw_report()
                edit(rep, lines)
                with self.assertRaisesRegex(SystemExit, re.escape(message)):
                    derive.load_table(rep, "r.json")
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw.json"
            raw.write_text(json.dumps(rep))
            with self.assertRaises(SystemExit):
                derive.main(["load", str(raw), "--report", "r.json", "-o", f"{d}/load", "--compact-out", f"{d}/compact"])
            self.assertEqual(list(Path(d).iterdir()), [raw], "a refused report writes nothing")


# -- the grader ----------------------------------------------------------------


def check(report, subset=False):
    """check-klt's (exit status, output lines), for a report dict or a path."""
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
        if isinstance(report, dict):
            path = Path(d) / "report.json"
            path.write_text(json.dumps(report))
            report = path
        code = bl.main(["check-klt", str(report), *(["--subset"] if subset else [])])
    return code, out.getvalue().splitlines()


def rows_of(command, report) -> dict:
    """`table` or `path-table` of a report dict or a path, as {corner label: its
    row}, after the two heading rows."""
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
        if isinstance(report, dict):
            path = Path(d) / "report.json"
            path.write_text(json.dumps(report))
            report = path
        bl.main([command, str(report)])
    head, rule, *rows = out.getvalue().splitlines()
    return {"head": head, "rule": rule} | {ln.split("`")[1]: ln for ln in rows}


def set_meas(corner, name, value, **fields):
    next(m for m in corner["measurements"] if m["name"] == name).update(value=value, **fields)


class RecordTest(unittest.TestCase):
    """The archived reports still grade as their records say."""

    def test_the_tables_are_the_ones_in_the_records(self):
        for command, run, reports in (
            ("table", FAILING, ["."]),
            ("path-table", DIAGNOSED, [".", "control-20ff"]),
        ):
            record = (SMOKE_DIR / "records" / f"{run.name}.md").read_text()
            record = {ln.strip() for ln in record.splitlines()}
            for report in reports:
                with self.subTest(command, report=report):
                    rows = rows_of(command, run / report / "klt-sim-report.json")
                    self.assertEqual(list(rows), ["head", "rule", *LABELS])
                    self.assertLessEqual(set(rows.values()), record)

    def test_verdicts(self):
        tally = "RESULT: sampled bits = 6048: a 1 read as 0 in 0, a 0 read as 1 in "
        for run, code, wrong, verdict, paths in (
            (FAILING, 1, 2400, "FAIL", 0),
            (DIAGNOSED, 1, None, "FAIL", 27),
            (FIXED, 0, 0, "PASS", 27),
        ):
            with self.subTest(run.name):
                got, lines = check(run / "klt-sim-report.json")
                self.assertEqual((got, lines[-1]), (code, f"RESULT: smoke = {verdict} over 27 corners"))
                self.assertEqual(len(lines), 27 + paths + 3)
                if wrong is not None:
                    self.assertEqual(lines[-3], f"{tally}{wrong}")
                if run is DIAGNOSED:
                    self.assertIn(LATE_READS, lines)
        code, lines = check(FAILING / "control-20ff" / "klt-sim-report.json", subset=True)
        self.assertEqual(
            (code, lines),
            (
                0,
                [
                    f"RESULT: {TT} PASS (words_bad=0 unmeasured_bits=0 undefined_bits=0) diff_read1_min=519.7mV (op9 bit 0) diff_read0_min=563.8mV (op9 bit 4)",
                    "RESULT: sampled bits = 224: a 1 read as 0 in 0, a 0 read as 1 in 0",
                    f"RESULT: differential minimum = 519.7 mV at {TT} (read of a 1, op9 [read A7 after idle] bit 0); recorded, not graded",
                    "RESULT: smoke = PASS over 1 corners",
                ],
            ),
        )
        rows = rows_of("path-table", FAILING / "klt-sim-report.json")
        self.assertEqual([row.count(" not probed |") for row in rows.values()], [0, 0] + [10] * 27)

    def test_each_sampled_word_is_rebuilt_once(self):
        with mock.patch.object(klt_bench, "_decode_word", wraps=klt_bench._decode_word) as decode:
            check(FAILING / "klt-sim-report.json")
        self.assertEqual(decode.call_count, 27 * 7)


class EditedCornerTest(unittest.TestCase):
    """One passing corner with a single edit. Op 3 reads 0xDEADBEEF: bits 0 and
    5 are stored ones, bit 4 a stored zero."""

    @classmethod
    def setUpClass(cls):
        cls.report = read_json(FIXED / "klt-sim-report.json")
        cls.corner = next(c for c in cls.report["corners"] if c["corner_id"] == TT)

    def setUp(self):
        self.c = copy.deepcopy(self.corner)
        self.at = bl.measurement_values(self.c)

    def graded(self):
        code, lines = check({"corners": [self.c]}, subset=True)
        return code, "\n".join(lines)

    def expect(self, code, *fragments):
        got, text = self.graded()
        self.assertEqual(got, code, text)
        for fragment in fragments:
            self.assertIn(fragment, text)

    def edited(self, name, value):
        self.setUp()
        set_meas(self.c, name, value)

    def test_words_decide_the_verdict(self):
        bits = "FAIL (words_bad=1 unmeasured_bits=0 undefined_bits={}) "
        tally = "sampled bits = 224: a 1 read as 0 in {}, a 0 read as 1 in {}\n"
        self.assertRegex(rows_of("table", {"corners": [self.c]})[TT], r"^\| `\S+` \| PASS \| .* \| as expected \|$")
        for name, value, undefined, lost, gained, cell in (
            ("q0_op3", 0.0, 0, 1, 0, "DEADBEEE 12345678 x2 FFFFBEEF 12345678 x2 FFFFBEEF"),
            ("q4_op3", 3.3, 0, 0, 1, "DEADBEFF 12345678 x2"),
            ("q0_op3", 1.6, 1, 1, 0, "op3 (0 unmeasured, 1 undefined) 12345678 x2"),
        ):
            with self.subTest(name=name, value=value):
                self.edited(name, value)
                self.expect(1, bits.format(undefined), tally.format(lost, gained), "= FAIL over 1 corners")
                self.assertIn(f"| {cell}", rows_of("table", {"corners": [self.c]})[TT])
        set_meas(self.c, "dbl0_op3", None)
        self.expect(1, "differential uncollected", "= FAIL over 1 corners")  # a wrong word outranks a missing probe

    def test_a_q_bit_without_one_usable_value_is_open(self):
        for value in (None, "NaN", "1e400", True):
            with self.subTest(value=value):
                self.edited("q0_op3", value)
                self.expect(
                    2, "OPEN (words_bad=0 unmeasured_bits=1 undefined_bits=0)", "sampled bits = 223: a 1 read as 0 in 0"
                )
        self.assertIn("| op3 (1 unmeasured, 0 undefined) ", rows_of("table", {"corners": [self.c]})[TT])
        self.setUp()
        self.c["measurements"].append({"name": "q0_op3", "value": 3.3})
        self.expect(2, "unmeasured_bits=1")
        self.setUp()
        next(m for m in self.c["measurements"] if m["name"] == "q0_op3")["name"] = "q00_op3"
        self.expect(2, "unmeasured_bits=1")

    def test_the_differential_is_signed_towards_the_data_and_never_fails_a_corner(self):
        for bit, value in ((0, -0.04), (4, 0.04)):
            self.edited(f"dbl{bit}_op3", value)
            self.expect(0, f"minimum = -40.0 mV at {TT} (read of a {int(bit == 0)}, op3 [read A7] bit {bit}); recorded")

    def test_a_probe_without_a_value_leaves_the_corner_open(self):
        path = "readpath uncollected ({} probes without a value)"
        diff = "PASS (words_bad=0 unmeasured_bits=0 undefined_bits=0) differential uncollected ({} probes without a value)"
        next_cycle = smoke.PERIOD * 1e-9
        for name, value, *fragments in (
            ("dbl0_op3", None, diff.format(1)),
            ("t_sen_op3", None, diff.format(33), path.format(49)),
            ("t_sen_op3", self.at["t_sen_op3"] + next_cycle, diff.format(33), path.format(49)),
            ("t_sen_op3", self.at["t_sen_op3"] - next_cycle, diff.format(33), path.format(49)),
            ("t_qclk_op3", self.at["t_qclk_op3"] + next_cycle, path.format(49)),
            ("t_qclk_op3", self.at["t_sen_op3"] - 1e-12, path.format(49)),
            ("t_wlen_op3", self.at["t_sen_op3"] + 1e-12, path.format(49)),
            ("t_wlenf_op3", self.at["t_qclk_op3"] - 1e-12, path.format(49)),
            ("low5_qclk_op3", None, path.format(1)),
            ("high4_qclk_op3", None, path.format(1)),
            ("mbl0_sen_op3", None, path.format(1)),
            ("mblb4_end_op3", None, path.format(1)),
            ("thalfmbl4_op3", None, path.format(1)),  # no value, and not reported as never reached
            ("thalfmbl4_op3", self.at["t_sen_op3"] - 1e-12, path.format(1)),
            ("thalfmbl4_op3", self.at["thalfmbl4_op3"] + next_cycle, path.format(1)),
        ):
            with self.subTest(name=name, value=value):
                self.edited(name, value)
                self.expect(2, *fragments, "RESULT: smoke = OPEN over 1 corners")
                report = {"corners": [self.c]}
                if name.startswith(("dbl", "t_sen")):
                    self.assertEqual(rows_of("table", report)[TT].count(fragments[0].split(") differential ")[1]), 2)
                if not name.startswith("dbl"):
                    cell = f" {fragments[-1].removeprefix('readpath ')} |"
                    self.assertEqual(rows_of("path-table", report)[TT].count(cell), 10)
        # a probe that is gone altogether does not read as one never asked for
        self.setUp()
        self.c["measurements"] = [m for m in self.c["measurements"] if m["name"] != "low5_qclk_op3"]
        self.expect(2, path.format(1))

    def test_the_half_vdd_crossings_class_a_read(self):
        sen, qclk = self.at["t_sen_op3"], self.at["t_qclk_op3"]
        never = {"value": None, "status": "not_reached"}
        for mbl, mblb, expected in (
            (qclk, None, "on_time=5 late=0 never=0 wrong=0"),
            (qclk, qclk + 1e-9, "on_time=5 late=0 never=0 wrong=0"),
            (qclk + 1e-12, None, "on_time=4 late=1 never=0 wrong=0"),
            (None, None, "on_time=4 late=0 never=1 wrong=0"),
            (None, sen, "on_time=4 late=0 never=0 wrong=1"),
            (qclk, sen, "on_time=4 late=0 never=0 wrong=1"),
        ):
            with self.subTest(mbl=mbl, mblb=mblb):
                self.setUp()
                for side, t in (("mbl", mbl), ("mblb", mblb)):
                    set_meas(self.c, f"thalf{side}4_op3", **(never if t is None else {"value": t, "status": "pass"}))
                self.expect(0, f"read0: {expected}, read1: on_time=5 ", f"never={int(mbl is None)}, read1")

    def test_what_the_latch_settled_to_and_the_level_at_q_clk(self):
        for mbl, mblb, expected in (
            (0.0, 3.3, "data=1 other=0 neither=0 both=0"),
            (3.3, 0.0, "data=0 other=1 neither=0 both=0"),
            (1.6, 3.3, "data=1 other=0 neither=0 both=0"),
            (1.65, 1.65, "data=0 other=0 neither=1 both=0"),
            (0.0, 0.0, "data=0 other=0 neither=0 both=1"),
        ):
            for op in (3, 4, 6, 7, 9):  # the stored zero is bit 4 or bit 0
                bit = 0 if smoke.OPS[op][6] >> 4 & 1 else 4
                set_meas(self.c, f"mbl{bit}_end_op{op}", mbl if op == 3 else 3.3)
                set_meas(self.c, f"mblb{bit}_end_op{op}", mblb if op == 3 else 3.3)
            self.expect(0, f"toward: read0 {expected.replace('neither=0', 'neither=4').replace('neither=1', 'neither=5')}")
        self.edited("low5_qclk_op3", 1.65)
        self.expect(0, "above half: read0 0 of 52, read1 1 of 108")

    def test_every_ratified_corner_has_one_row_whatever_the_report_carries(self):
        first, second, *rest = self.report["corners"]
        off_grid = {**second, "supply_v": {"vvdd": 3.0}}
        report = {"corners": [off_grid, *rest, second, second]}
        code, lines = check(report)
        rows = [ln for ln in lines if "readpath" not in ln][:28]
        extra = klt_bench.report_label(*klt_bench.corner_key(off_grid))
        self.assertEqual([ln.split()[1] for ln in rows], LABELS + [extra])
        self.assertEqual((code, lines[-1]), (2, "RESULT: smoke = OPEN over 28 corners"))
        why = {ln.split()[1]: ln for ln in rows}
        absent = "OPEN (uncollected: corner absent from the report)"
        self.assertTrue(why[first["corner_id"]].endswith(f" {absent} differential uncollected"))
        self.assertIn(" OPEN (uncollected: corner carried 2 times) ", why[second["corner_id"]])
        self.assertIn(" OPEN (corner outside the ratified matrix) ", why[extra])
        for command, cells in (("table", 4), ("path-table", 10)):
            row = rows_of(command, report)[first["corner_id"]]
            self.assertEqual(row, f"| `{first['corner_id']}` | {absent} |" + " uncollected |" * cells)
        _, lines = check(report, subset=True)
        self.assertNotIn(absent, "\n".join(lines))
        for empty in ({}, {"corners": []}):
            self.assertEqual(check(empty, subset=True), (2, ["RESULT: smoke = OPEN over 0 corners"]))
            self.assertEqual(check(empty)[0], 2)


if __name__ == "__main__":
    unittest.main()
