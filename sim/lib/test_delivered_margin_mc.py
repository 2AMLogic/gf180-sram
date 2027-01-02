"""Contracts for the delivered-drive Monte Carlo fixture. Synthetic grades are not evidence."""
from __future__ import annotations

import gc
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import weakref
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "write-pulse"))

import check_margin_mc as check
import klt_bench
import margin_mc as mc
from record_markdown import RecordError
from run_mc_campaign import derive_seed
from test_write_margin_delivered import (
    fold_report,
    init_record,
    local_report,
    lose,
    model_group,
    passing_samples,
    resumed_report,
)
from test_write_pulse import CORNER_ROW_FAULTS, MAP_FAULTS, SWEEP_LABEL, SWEEP_ROW_6NS, sweep_record

wm, wp = mc.wm, mc.wp
LABEL, CLOCK, SEED = "ss/2.970V/125C", "liberty", 20261230


def nominal_report(pair, labels=(LABEL,)):
    """Measured batch corners of the corrected nominal bench at the (high, low) ns clock.

    The samples are timed from the pair; the deck tag follows from it, never the reverse,
    because the tag truncates a fractional width.
    """
    report = local_report(wp.variant_tag(*pair))
    if labels is not None:
        report["corners"] = [c for c in report["corners"] if c["corner_id"] in labels]
    for corner in report["corners"]:
        values = passing_samples(*pair, vdd=corner["supply_v"]["vvdd"])
        corner.update(status="pass", job_id="producer", engine_exit_code=0,
                      measurements=[{"name": k, "value": v} for k, v in values.items()])
    env = report["environment"]
    env["backend"] = {"resolved": "batch"}
    sections = sorted({c["process_sections"][0] for c in report["corners"]})
    env["remote"] = {"job_id": "producer", "corner_ids": [c["corner_id"] for c in report["corners"]],
                     "netlist_closure_verified_by": "receipt",
                     "worker_environment": init_record(),
                     "runner_models_lib_sha256": env["models_lib_sha256"],
                     "runner_model_library_closure": [model_group(s) for s in sections]}
    return report


def unsplit_request(count, *, clock=CLOCK, pair=(10, 6), kind="mm"):
    """The one request of an unsplit population."""
    request, = mc.population_requests(LABEL, clock, pair, kind, count, SEED, "../testbench").values()
    return request


def response(pair, request, seeds, *, missing=(), failures=()):
    """Batch draws on the requested clock, with the given missing and failed indices."""
    report = nominal_report(pair)
    env = report["environment"]
    deck = mc.deck_name(wp.variant_tag(*pair))
    report["netlist"] = {"path": deck}
    # The nominal report has just hashed its deck, the macro netlist and the row; the two Monte Carlo files go first.
    env["netlist_closure"][:0] = [{"path": n, "sha256": sha256((wm.TB_DIR / n).read_bytes()).hexdigest()}
                                  for n in (deck, mc.OVERLAY)]
    env["netlist_sha256"] = env["netlist_closure"][0]["sha256"]
    env["request_identity"] = wm.request_identity(request)
    env["monte_carlo"] = {k: request["monte_carlo"][k] for k in ("seed", "n", "injected_scale", "vary")}
    enabled = request["corners"]["units"][0]["params"]["wmwrite"]
    template, = report["corners"]
    rows = []
    for index, seed in enumerate(seeds):
        if index in missing:
            continue
        values = {m["name"]: m["value"] for m in template["measurements"]}
        values["write_enabled"] = enabled
        for injection in seed["injected"]:
            probe = mc.coefficient_probe(injection["instance"], injection["parameter"])
            values[probe] = float(f"{injection['relative_delta']:.6g}")
        if index in failures:
            values["end1d0f0"] = values["pre1d0f0"]
        rows.append(template | {"corner_id": f"{LABEL}/params:wmwrite={enabled}/mc{index}",
                                "params": {"wmwrite": enabled}, "monte_carlo": seed,
                                "measurements": [{"name": n, "value": v} for n, v in values.items()]})
    report["corners"] = rows
    env["remote"]["corner_ids"] = [r["corner_id"] for r in rows]
    return report


def seed_replay(samples, replayed=None):
    """A `check.seed_replay` for these samples: new seed rows on each call and one row's complete record.

    `replayed` collects the mismatch seed of every row whose device draw is requested."""
    def replay(request, overlay_text=None, block=None):
        def sample(row):
            if replayed is not None:
                replayed.append(row["mismatch_seed"])
            return samples[row["sample_index"]]
        origin = {} if block is None else {"block": block}
        return [origin | {k: v for k, v in seeds.items() if k != "injected"} for seeds in samples], sample
    return replay


class Campaign(unittest.TestCase):
    def test_all_floor_replicas_share_the_physical_draw_and_keep_independent_resistors(self):
        overlay = (wm.TB_DIR / mc.OVERLAY).read_text()
        instances = [l.split() for l in overlay.splitlines() if l.startswith("Xmcc")]
        self.assertEqual(len(instances), len(wm.CASES) * len(wm.FLOORS))
        expected = []
        for case in wm.CASES:
            for j in range(len(wm.FLOORS)):
                key = case.key
                trial = f"{key}f{j}"
                lo, hi = f"l{trial}", f"bh{key}"
                expected.append([f"Xmcc{trial}", *((lo, hi) if case.data == 0 else (hi, lo)),
                                 f"mcwlc{key}", f"mcwlcb{key}", "VDD", "0", f"mcs{trial}", "wm_trial"])
        self.assertEqual(instances, expected)
        self.assertIn(f"Rbl bl_src bl {wm.RBL}\nRblb blb_src blb {wm.RBL}", overlay)
        self.assertIn(f"Xcell bl blb wl wlb vdd vss {mc.CELL}", overlay)
        self.assertNotIn("agauss", overlay)
        for name, _ in mc.devices():
            dev = "xdraw" + name.lower().removeprefix("xm")
            self.assertEqual(overlay.count(f"coeff_vth='mc_inj_{dev}_vth_delta'"), 1)
            self.assertEqual(overlay.count(f"coeff_k='mc_inj_{dev}_k_delta'"), 1)

    def test_terminal_named_like_the_model_keeps_every_connection_and_the_model_position(self):
        reference = mc.draw_cell(wm.split_cell()).splitlines()
        for name, model in mc.devices():
            device = "xdraw" + name.lower().removeprefix("xm")
            for terminal in range(4):
                with self.subTest(name=name, terminal=terminal):
                    lines = wm.split_cell()
                    index = next(i for i, line in enumerate(lines) if line.startswith(name + " "))
                    fields = lines[index].split(maxsplit=6)
                    fields[1 + terminal] = model
                    lines[index] = " ".join(fields)
                    cell = mc.draw_cell(lines).splitlines()
                    draw = cell[index].split(maxsplit=8)
                    self.assertEqual(draw[0], device)
                    self.assertEqual(draw[1:5], fields[1:5])
                    self.assertEqual(draw[5], f"wm_{model}")
                    self.assertEqual(draw[6:8], [f"coeff_vth='mc_inj_{device}_vth_delta'",
                                                 f"coeff_k='mc_inj_{device}_k_delta'"])
                    self.assertEqual(draw[8], fields[6])
                    self.assertEqual(cell[:index] + cell[index + 1:], reference[:index] + reference[index + 1:])

    def test_altered_observer_cards_keep_their_diagnostics(self):
        lines = wm.split_cell()
        index = next(i for i, line in enumerate(lines) if line.startswith("XMPL "))
        fields = lines[index].split()

        def with_card(*card):
            return lines[:index] + [" ".join(card)] + lines[index + 1:]

        last = mc.mosfets(lines)[-1][0]
        end = next(i for i in range(last + 1, len(lines)) if not lines[i].startswith("+"))
        for altered, reason in (
            (with_card("XMPL", *fields[1:5]), "XMPL: expected four terminals, a model and parameters"),
            (with_card("XMPL", *fields[1:6]), "XMPL: expected four terminals, a model and parameters"),
            (with_card(*fields[:5], "fet_03v3", *fields[5:]), "XMPL: unsupported observer device fet_03v3"),
            (with_card("XMPR", *fields[1:]), "expected six distinct observer MOSFETs"),
            (lines[:last] + lines[end:], "expected six distinct observer MOSFETs"),
        ):
            for read in (mc.draw_cell, mc.devices):
                with self.subTest(reader=read.__name__, reason=reason), self.assertRaisesRegex(ValueError, re.escape(reason)):
                    read(altered)

    def test_stage_replays_and_every_top_uses_the_corresponding_nominal_bench(self):
        pins = json.loads((wm.HERE.parent / "testbenches.signoff.json").read_text())["provenance"]["input"]["paths"]
        pinned = {p["path"]: p["content_hash"] for p in pins}
        for tag in wp.variants(wp.offered()):
            self.assertEqual((wm.TB_DIR / mc.deck_name(tag)).read_text(), mc.top(tag))
            for n in (mc.deck_name(tag), mc.OVERLAY):
                f = wm.TB_DIR / n
                self.assertEqual(pinned[str(f.relative_to(wp.ROOT))], "sha256:" + sha256(f.read_bytes()).hexdigest())
        with tempfile.TemporaryDirectory() as tmp:
            a, b = (Path(tmp) / n for n in ("a", "b"))
            for out in (a, b):
                with (
                    patch.object(wp, "offered", wraps=wp.offered) as offered,
                    patch.object(wm, "split_cell", wraps=wm.split_cell) as split_cell,
                ):
                    count = mc.stage(out, [(LABEL, CLOCK), (LABEL, "high")], (3, 2, 1), SEED)
                    offered.assert_called_once_with()
                    split_cell.assert_called_once_with()
                expected = [mc.request_stem(LABEL, clock, kind) for clock in (CLOCK, "high") for kind in mc.KINDS]
                self.assertEqual(count, len(expected))
                requests = out / "requests"
                self.assertCountEqual((path.stem for path in requests.glob("*.json")), expected)
                for name in expected:
                    req = json.loads((requests / f"{name}.json").read_text())
                    deck = (requests / req["netlist"]).resolve()
                    self.assertEqual(deck.parent, wm.TB_DIR)
                    self.assertIn("sha256:" + sha256(deck.read_bytes()).hexdigest(), pinned.values())
            for f in a.rglob("*"):
                if f.is_file():
                    self.assertEqual(f.read_bytes(), (b / f.relative_to(a)).read_bytes())
            with self.assertRaisesRegex(ValueError, "already exists"):
                mc.stage(a, [(LABEL, CLOCK)], (3, 2, 1), SEED)
        seeds = set()
        for clock, pair in ((CLOCK, (10, 6)), ("high", (8, 10))):
            for kind in mc.KINDS:
                req = unsplit_request(3, clock=clock, pair=pair, kind=kind)
                self.assertEqual(req["netlist"], f"../testbench/{mc.deck_name(wp.variant_tag(*pair))}")
                unit, = req["corners"]["units"]
                self.assertEqual(unit["params"], {"wmwrite": int(kind != "nc")})
                spec = req["monte_carlo"]
                self.assertEqual(spec["injected_scale"], int(kind != "ctrl"))
                self.assertEqual(len({(x["instance"], x["parameter"]) for x in spec["injected"]}), 12)
                for m in req["measurements"]:
                    if m["name"].startswith(("pre", "end")):
                        self.assertIn("FIND v(mcs", m["spice"])
                seeds.add(spec["seed"])
        self.assertEqual(len(seeds), 6)

    def test_extra_spice_whitespace_keeps_samples_on_the_mc_trials(self):
        emit = wm.margin_measures

        def spaced_measures(*args, **kwargs):
            measures = emit(*args, **kwargs)
            for measure in measures:
                measure["spice"] = measure["spice"].replace("FIND ", "FIND  ")
            return measures

        with patch.object(wm, "margin_measures", spaced_measures):
            req = unsplit_request(3)
        probes = {m["name"]: m["spice"].split() for m in req["measurements"]}
        for case in wm.CASES:
            for j in range(len(wm.FLOORS)):
                trial = f"{case.key}f{j}"
                self.assertIn(f"v(mcs{trial})", probes[f"pre{trial}"])
                self.assertIn(f"v(mcs{trial})", probes[f"end{trial}"])

    def test_explicit_stage_rejects_unknown_clocks_and_repeated_points(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "stage"
            for clock, reason in (("unknown", "no offered"), (CLOCK, "repeated sampling point")):
                with self.subTest(clock=clock), self.assertRaisesRegex(ValueError, reason):
                    mc.stage(out, [(LABEL, CLOCK), (LABEL, clock)], (3, 2, 1), SEED)
                self.assertFalse(out.exists())

    def test_refused_sweep_table_stages_nothing(self):
        """Both selections take each point's clock from `wp.offered()`. A
        second `ss/2.970V/25C` row stating 6 ns after the committed 8 ns one
        used to stage that corner's `high` requests on the 6 ns deck, a width
        the corner's own map records as failing, and the same rows in the
        other order staged the 8 ns deck (#2590). So did the one committed
        row with its stated 8 ns rewritten as 6 ns beside that map (#2701)."""
        def staged_decks(stage):
            return {Path(json.loads(p.read_text())["netlist"]).name for p in (stage / "requests").glob("*.json")}

        point = [(SWEEP_LABEL, "high")]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "stage"
            # One valid row decides the deck: the committed 8 ns, or 6 ns alone.
            self.assertEqual(mc.stage(out, point, (3, 2, 1), SEED, block=2), 4)
            self.assertEqual(staged_decks(out), {mc.deck_name("h08_l10")})
            with sweep_record(SWEEP_ROW_6NS):
                mc.stage(Path(tmp) / "six", point, (3, 2, 1), SEED, block=2)
            self.assertEqual(staged_decks(Path(tmp) / "six"), {mc.deck_name("h06_l10")})
        for name, (rows, reason) in (CORNER_ROW_FAULTS | MAP_FAULTS).items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp, sweep_record(*rows) as record:
                out = Path(tmp) / "stage"
                refusal = re.escape(f"{record}: {reason}")
                with self.assertRaisesRegex(RecordError, refusal):
                    mc.stage(out, point, (3, 2, 1), SEED, block=2)
                with self.assertRaisesRegex(RecordError, refusal):
                    mc.stage(out, None, (3, 2, 1), SEED, nominal_reports=[])
                with self.assertRaisesRegex(RecordError, refusal):
                    wm.fold([], batch_only=True)
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_selection_ties_and_reducer_follow_the_published_millivolt_floor(self):
        from fractions import Fraction
        low, tied, above = Fraction("1.0004"), Fraction("1.0009"), Fraction("1.001")
        rows = {(c, CLOCK): {"pair": (10, 6), "status": wm.PASS, "why": "",
                             "cases": {"a": {"status": wm.PASS, "why": "", "floor": 0.55, "headroom": h}}}
                for c, h in (("a", low), ("b", tied), ("c", above))}
        self.assertEqual([label for label, _ in mc.points_from_rows(rows)], ["a", "b"])
        for row, text in zip(rows.values(), ("1.000", "1.000", "1.001"), strict=True):
            headroom = row["cases"]["a"]["headroom"]
            self.assertEqual(wm.published(headroom), text)
            self.assertEqual(check.summarize(row, nominal=True)["headroom_mv"], int(text.replace(".", "")))

    def test_selects_both_clocks_at_every_tied_or_failed_limiting_corner(self):
        from fractions import Fraction
        rows = {(c, s): {"pair": pair, "status": wm.PASS, "cases": {"a": {"headroom": Fraction(3, 2)}}}
                for c, clocks in wp.offered().items() for s, pair in clocks}
        c1, c2, c3 = "ff/2.970V/25C", "tt/3.630V/125C", "ss/3.300V/125C"
        rows[c1, "high"]["cases"]["a"]["headroom"] = Fraction(9019, 10000)
        rows[c2, CLOCK]["cases"]["a"]["headroom"] = Fraction(901, 1000)
        rows[c3, CLOCK]["status"] = wm.FAIL
        with tempfile.TemporaryDirectory() as tmp, patch.object(wm, "fold", return_value=rows) as fold:
            out = Path(tmp) / "stage"
            with patch.object(wp, "offered", side_effect=AssertionError("fold already resolved the clocks")):
                mc.stage(out, None, (3, 2, 1), SEED, nominal_reports=["fleet.json"])
            fold.assert_called_once_with(["fleet.json"], batch_only=True)
            selection = json.loads((out / "campaign.json").read_text())["points"]
            corners = (c1, c2, c3, LABEL, "tt/3.300V/25C")
            self.assertEqual({tuple(point) for point in selection}, {(c, s) for c in corners for s in (CLOCK, "high")})
            rows[c1, "high"]["status"] = wm.OPEN
            with self.assertRaisesRegex(ValueError, "1 nominal rows OPEN"):
                mc.stage(Path(tmp) / "partial", None, (3, 2, 1), SEED, nominal_reports=["fleet.json"])


class Evidence(unittest.TestCase):
    def setUp(self):
        self.request_draws(2)
        self.report = response((10, 6), self.request, self.seeds, missing=(1,))

    def request_draws(self, count):
        self.tag, self.request = wp.variant_tag(10, 6), unsplit_request(count)
        self.seeds = [{"sample_index": i, "seed": 432 + i, "process_seed": 1, "mismatch_seed": 32 + i,
                       "injected": [{"instance": "xdrawpl", "parameter": "k", "draw": i, "relative_delta": 0.0}]}
                      for i in range(count)]
        self.replayed = []

    def read(self, *, returned=True):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(check, "seed_replay", seed_replay(self.seeds, self.replayed)):
            path = Path(tmp) / "report.json"
            if returned:
                path.write_text(json.dumps(self.report))
            include_shas = {}
            overlay_text = check.read_overlay(include_shas)
            return check.population_record(*check.read_block(
                path, LABEL, (10, 6), self.tag, self.request, include_shas=include_shas, overlay_text=overlay_text))

    def test_positive_or_missing_draw_and_missing_job(self):
        index = klt_bench.measurement_values
        builds = []

        def counted(corner, **kwargs):
            builds.append(kwargs.get("as_decimal", False))
            return index(corner, **kwargs)

        # Count both the margin grader's indices and any built for Q readback.
        with patch.object(wm, "measurement_values", counted), patch.object(klt_bench, "measurement_values", counted):
            good, missing = self.read()["draws"]
        # One float index and one decimal index for the single credited draw.
        self.assertEqual(sorted(builds), [False, True])
        self.assertEqual((good["status"], good["job_id"], len(good["cases"])), (wm.PASS, "producer", 6))
        self.assertGreater(good["headroom_mv"], 0)
        self.assertEqual(missing["status"], wm.OPEN)
        self.report["environment"]["remote"].pop("job_id")
        self.report["corners"][0].pop("job_id")
        with self.assertRaisesRegex(ValueError, "producing batch job"):
            self.read()

    def test_population_builds_windows_once_for_its_clock(self):
        self.report = response((10, 6), self.request, self.seeds, failures=(1,))
        with patch.object(wm, "timing", wraps=wm.timing) as timing:
            population = self.read()
        timing.assert_called_once_with(10, 6)
        self.assertEqual([draw["status"] for draw in population["draws"]], [wm.PASS, wm.FAIL])

    def test_refuses_stale_deck_seed_device_draw_and_duplicate_index(self):
        saved = deepcopy(self.report)
        self.report["environment"]["netlist_closure"][1]["sha256"] = "stale"
        with self.assertRaisesRegex(ValueError, "netlist closure"):
            self.read()
        for key in ("seed", "mismatch_seed", "injected"):
            self.report = deepcopy(saved)
            self.report["corners"][0]["monte_carlo"][key] = None
            with self.assertRaisesRegex(ValueError, "seed or injected"):
                self.read()
        self.report = deepcopy(saved)
        self.report["corners"] *= 2
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.read()

    def test_unrun_draw_consumes_its_corner_id(self):
        corner, = self.report["corners"]
        lose(corner, "batch_job_timeout", "no worker result")
        self.report["corners"].append(corner)
        with self.assertRaisesRegex(ValueError, f"unexpected or repeated corner {corner['corner_id']}"):
            self.read()

    def test_device_draws_are_replayed_only_for_rows_that_ran(self):
        self.request_draws(4)
        seeds = [{k: v for k, v in sample.items() if k != "injected"} for sample in self.seeds]
        population = self.read(returned=False)
        self.assertEqual(self.replayed, [])
        self.assertIsNone(population["report_sha256"])
        self.assertEqual(population["draws"], [seed | {"status": wm.OPEN, "why": "not collected"} for seed in seeds])

        self.report = response((10, 6), self.request, self.seeds, missing=(1,))
        ran, unrun, failed = self.report["corners"]
        lose(unrun, "batch_job_timeout", "no worker result")
        # The same diagnostic on a row that kept its measurements is a failed run, not an unrun one.
        failed.update(status="error", engine_exit_code=None, diagnostics=unrun["diagnostics"])
        draws = self.read()["draws"]
        self.assertEqual(self.replayed, [seeds[0]["mismatch_seed"], seeds[3]["mismatch_seed"]])
        self.assertEqual([{k: draw[k] for k in seeds[0]} for draw in draws], seeds)
        self.assertEqual([(draw["status"], draw["why"], draw.get("job_id")) for draw in draws],
                         [(wm.PASS, "", "producer"), (wm.OPEN, "not collected", None),
                          (wm.OPEN, "batch_job_timeout: no worker result", None),
                          (wm.OPEN, "klt status error", "producer")])

        # Rows are consumed in report order, and the first differing replay rejects the report.
        # The replay uses the requested draw's seed, never the one the report carries.
        self.report["corners"].reverse()
        self.replayed.clear()
        self.assertEqual(self.read()["draws"], draws)
        self.assertEqual(self.replayed, [seeds[3]["mismatch_seed"], seeds[0]["mismatch_seed"]])
        for corner in (ran, unrun, failed):
            corner["monte_carlo"] = corner["monte_carlo"] | {"mismatch_seed": 0}
        self.replayed.clear()
        with self.assertRaisesRegex(ValueError, f"device draw differs for {re.escape(failed['corner_id'])}$"):
            self.read()
        self.assertEqual(self.replayed, [seeds[3]["mismatch_seed"]])

    def test_wrong_enable_is_open_and_measured_write_failure_is_preserved(self):
        corner = self.report["corners"][0]
        ms = {m["name"]: m for m in corner["measurements"]}
        ms["write_enabled"]["value"] = 0
        self.assertEqual(self.read()["draws"][0]["status"], wm.OPEN)
        ms["write_enabled"]["value"] = 1
        ms["mc_inj_xdrawpl_k_delta"]["value"] = 1e-8
        self.assertEqual(self.read()["draws"][0]["status"], wm.OPEN)
        ms["mc_inj_xdrawpl_k_delta"]["value"] = 0.0
        ms["end1d0f0"]["value"] = ms["pre1d0f0"]["value"]
        population = self.read()
        self.assertEqual(population["draws"][0]["status"], wm.FAIL)
        self.assertEqual(check.yield_population(population), {"samples": [], "failed_unmeasurable": 1, "errored": 1})

    def test_worker_or_receipt_must_bind_the_draws_staged_inputs(self):
        env = self.report["environment"]
        env["netlist_closure_scope"] = "client-at-collection"
        worker = env["remote"]
        env["remote"] = {"fleet": [worker]}
        for basis in ("worker", "receipt"):
            worker["netlist_closure_verified_by"] = basis
            self.assertEqual(self.read()["counts"][wm.PASS], 1)
        del worker["netlist_closure_verified_by"]
        with self.assertRaisesRegex(ValueError, "netlist closure"):
            self.read()
        worker["netlist_closure_verified_by"] = "worker"
        worker["netlist_closure_unverified"] = [{"target": mc.OVERLAY, "unhashed_reason": "missing"}]
        with self.assertRaisesRegex(ValueError, "netlist closure"):
            self.read()
        # A fresh dispatch can list a worker-read include only in the client closure.
        del worker["netlist_closure_unverified"]
        env["netlist_closure"].append({"target": "$PDK_ROOT/extra.spice", "sha256": None})
        with self.assertRaisesRegex(ValueError, "unexpected netlist closure"):
            self.read()

    def test_macro_readback_qualifies_the_cell_draw(self):
        self.report = response((10, 6), self.request, self.seeds)
        for corner, readback in zip(self.report["corners"], (wm.OPEN, wm.FAIL), strict=True):
            bit = next(m for m in corner["measurements"] if m["name"] == "q0_op3")
            bit["value"] = None if readback == wm.OPEN else corner["supply_v"]["vvdd"] - bit["value"]
        population = self.read()
        self.assertEqual(population["counts"], {wm.PASS: 0, wm.FAIL: 0, wm.OPEN: 2})
        for draw, readback in zip(population["draws"], (wm.OPEN, wm.FAIL), strict=True):
            self.assertEqual(draw["readback_status"], readback)
            self.assertIn(f"readback {readback}", draw["why"])
            self.assertEqual([c["status"] for c in draw["cases"].values()], [wm.PASS] * 6)
            self.assertEqual(draw["headroom_mv"], 816)
        for binary in (True, False):
            samples = check.yield_population(population, binary=binary)
            self.assertEqual((samples["samples"], samples["errored"]), ([], 2))

    def test_controls_must_repeat_per_case_before_the_nominal_tolerance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            mc.stage(stage, [(LABEL, CLOCK)], (2, 2, 2), SEED)
            nominal = root / "nominal.json"
            nominal.write_text(json.dumps(nominal_report((10, 6))))
            for kind in mc.KINDS:
                stem = mc.request_stem(LABEL, CLOCK, kind)
                req = json.loads((stage / "requests" / f"{stem}.json").read_text())
                report = response((10, 6), req, self.seeds, failures=(0, 1) if kind == "nc" else ())
                path = root / "reports" / stem / "report.json"
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(report))
                if kind == "ctrl":
                    ctrl_path = path
                    ctrl = report
            # Only one slice changes. Both 815 and 817 mV lie within 1 mV of nominal.
            for minima, anchored in (((0.001, -0.001), False), ((0.001, 0.001), True)):
                for row, vmin in zip(ctrl["corners"], minima, strict=True):
                    next(m for m in row["measurements"] if m["name"] == "vmin1d0")["value"] = vmin
                ctrl_path.write_text(json.dumps(ctrl))
                with self.subTest(minima=minima), patch.object(check, "seed_replay", seed_replay(self.seeds)):
                    draws, samples = check.reduce_campaign(stage, root / "reports", [nominal])
                    point, = draws["points"]
                    self.assertEqual(point["controls_match_nominal"], anchored)
                    self.assertEqual(bool(samples["measurements"]), anchored)
            # Without --block a population is one request: one report digest, and no block on its draws.
            populations = point["populations"]
            self.assertEqual(populations["ctrl"]["report_sha256"], sha256(ctrl_path.read_bytes()).hexdigest())
            self.assertFalse(any("block" in d for population in populations.values() for d in population["draws"]))

    def test_one_reduction_reads_each_include_once_and_still_checks_every_population(self):
        def observer_entry(closure):
            entry, = (e for e in closure if Path(e["path"]).name == mc.OVERLAY)
            return entry

        points = [(LABEL, CLOCK), (LABEL, "high")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            mc.stage(stage, points, (2, 2, 2), SEED)
            overlay = wp.TB_DIR / mc.OVERLAY
            # CRLF endings tell the text view apart from the raw bytes the digest covers.
            initial = overlay.read_bytes().replace(b"\n", b"\r\n")
            initial_sha = hashlib.sha256(initial).hexdigest()
            initial_text = overlay.read_text()

            clocks = dict(wp.offered()[LABEL])
            decks = set()
            includes = {wp.DUT_COPY, mc.OVERLAY, wm.ROW_DUT}
            nominal = []
            for label, clock in points:
                pair = clocks[clock]
                tag = wp.variant_tag(*pair)
                decks.add(mc.deck_name(tag))
                includes.add(wm.deck_name(tag))
                nominal.append(root / f"{tag}.json")
                nominal[-1].write_text(json.dumps(nominal_report(pair)))
                for kind in mc.KINDS:
                    stem = mc.request_stem(label, clock, kind)
                    req = json.loads((stage / "requests" / f"{stem}.json").read_text())
                    report = response(pair, req, self.seeds)
                    closure = report["environment"]["netlist_closure"]
                    observer_entry(closure)["sha256"] = initial_sha
                    path = root / "reports" / stem / "report.json"
                    path.parent.mkdir(parents=True)
                    path.write_text(json.dumps(report))
            self.assertEqual(len(decks), 2)
            last_path, last_report, pristine_closure = path, report, closure

            reads, replayed = [], []
            read_bytes, read_text = Path.read_bytes, Path.read_text
            fold = wm.fold

            def observed(source):
                """Count a testbench read; the observer is replaced after its first one."""
                if source.parent != wp.TB_DIR:
                    return read_bytes(source)
                reads.append(source.name)
                if source != overlay:
                    return read_bytes(source)
                return initial if reads.count(mc.OVERLAY) == 1 else b"* replaced\n"

            def counted_text(source, *args, **kwargs):
                if source != overlay:
                    return read_text(source, *args, **kwargs)
                return io.TextIOWrapper(io.BytesIO(observed(source)), *args, **kwargs).read()

            def replay(request, overlay_text=None, block=None):
                replayed.append(overlay_text)
                return seed_replay(self.seeds)(request, overlay_text, block)

            def uncounted_fold(*args, **kwargs):
                # The nominal grading keeps its own digests; count the population reads alone.
                result = fold(*args, **kwargs)
                reads.clear()
                return result

            with patch.object(check, "seed_replay", replay), patch.object(wm, "fold", uncounted_fold), \
                    patch.object(Path, "read_bytes", observed), patch.object(Path, "read_text", counted_text):
                for _ in range(2):  # A fresh reduction rereads the includes.
                    replayed.clear()
                    check.reduce_campaign(stage, root / "reports", nominal)
                    self.assertEqual(replayed, [initial_text] * (len(points) * len(mc.KINDS)))
                    self.assertEqual(sorted(n for n in reads if n in includes), sorted(includes))
                    self.assertEqual(sum(n in decks for n in reads), len(points) * len(mc.KINDS))
                for fault in ("stale", "missing", "duplicate"):
                    closure = deepcopy(pristine_closure)
                    last_report["environment"]["netlist_closure"] = closure
                    entry = observer_entry(closure)
                    if fault == "stale":
                        entry["sha256"] = "stale"
                    elif fault == "missing":
                        closure.remove(entry)
                    else:
                        closure.append(dict(entry))
                    last_path.write_text(json.dumps(last_report))
                    with self.subTest(fault=fault), \
                            self.assertRaisesRegex(ValueError, f"netlist closure entry for {mc.OVERLAY}"):
                        check.reduce_campaign(stage, root / "reports", nominal)

    def test_anchor_checks_all_slices_including_floor_and_resolution(self):
        self.report = response((10, 6), self.request, self.seeds)
        controls = self.read()["draws"]
        ref = deepcopy(controls[0])
        first = next(iter(ref["cases"].values()))
        first["headroom_mv"] += 1
        self.assertFalse(check.controls_match_nominal(controls[:1], ref))
        self.assertTrue(check.controls_match_nominal(controls, ref))
        first["headroom_mv"] += 1
        self.assertFalse(check.controls_match_nominal(controls, ref))
        first["headroom_mv"] -= 2
        first["floor"] = 0.625
        self.assertFalse(check.controls_match_nominal(controls, ref))


class NominalEvidence(unittest.TestCase):
    def test_fold_builds_windows_once_per_clock_pair(self):
        variants = wp.variants(wp.offered())
        reports = [nominal_report(pair, labels=None) for pair, _ in variants.values()]
        with patch.object(wm, "timing", wraps=wm.timing) as timing:
            rows = fold_report(*reports)
        self.assertCountEqual([call.args for call in timing.call_args_list], [pair for pair, _ in variants.values()])
        self.assertEqual(wm.counts(rows), {wm.PASS: 54, wm.FAIL: 0, wm.OPEN: 0})

    def test_fold_releases_each_report_before_reading_the_next(self):
        class Measurements(list):
            """Weakly referenceable, unlike the list that json decodes."""

        refs, alive = [], []
        loads, read_bytes = json.loads, Path.read_bytes

        def tracked(text, **kwargs):
            report = loads(text, **kwargs)
            # A request's corners are a mapping, and its units decode to a list.
            if isinstance(report, dict) and isinstance(report.get("corners"), list):
                for corner in report["corners"]:
                    corner["measurements"] = Measurements(corner["measurements"])
                    refs.append(weakref.ref(corner["measurements"]))
            return report

        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for tag, (pair, _) in wp.variants(wp.offered()).items():
                paths.append(Path(tmp) / f"{tag}.json")
                paths[-1].write_text(json.dumps(nominal_report(pair, labels=None)))

            def counted(source):
                if source in paths:
                    gc.collect()  # Reachability, not the timing of reference counts.
                    alive.append(sum(ref() is not None for ref in refs))
                return read_bytes(source)

            with patch.object(json, "loads", tracked), patch.object(Path, "read_bytes", counted):
                rows = wm.fold(paths)
        self.assertEqual(len(refs), 54)
        self.assertEqual(alive, [0] * len(paths))
        self.assertEqual(wm.counts(rows), {wm.PASS: 54, wm.FAIL: 0, wm.OPEN: 0})

    def test_rows_keep_offered_order_for_any_report_order_or_subset(self):
        offered = wp.offered()
        reports = {tag: nominal_report(pair, labels=None) for tag, (pair, _) in wp.variants(offered).items()}
        rows = fold_report(*reports.values())
        self.assertEqual(list(rows), [(label, src) for label, clocks in offered.items() for src, _ in clocks])
        self.assertEqual(list(fold_report(*reversed(reports.values())).items()), list(rows.items()))
        kept = list(reports)[::2]
        expected = [
            (key, row if wp.variant_tag(*row["pair"]) in kept
             else {"pair": row["pair"], "status": wm.OPEN, "why": "not collected", "cases": {}})
            for key, row in rows.items()
        ]
        self.assertEqual(list(fold_report(*(reports[tag] for tag in reversed(kept))).items()), expected)
        self.assertEqual(wm.counts(dict(expected))[wm.OPEN], 31)

    def test_retained_nominal_uses_its_own_jobs_netlist_verification(self):
        report = resumed_report(sharded=True)
        env = report["environment"]
        env["netlist_closure_scope"] = "client-at-collection"
        first, lost, retry = env["remote"]["run"]["jobs"]
        retry["netlist_closure_verified_by"] = "worker"
        self.assertNotIn("netlist_closure_verified_by", lost)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nominal.json"
            path.write_text(json.dumps(report))
            rows = wm.fold([path], batch_only=True)
            bad_readback = rows[report["corners"][0]["corner_id"], CLOCK]
            self.assertEqual(check.summarize(bad_readback, nominal=True)["status"], wm.FAIL)
            self.assertEqual(check.summarize(bad_readback)["status"], wm.OPEN)
            self.assertEqual(rows[report["corners"][1]["corner_id"], CLOCK]["status"], wm.PASS)
            del first["netlist_closure_verified_by"]
            path.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "netlist closure"):
                wm.fold([path], batch_only=True)

    def test_nominal_anchor_uses_only_the_requested_corner_settings(self):
        report = nominal_report((10, 6))
        nominal, = report["corners"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nominal.json"
            path.write_text(json.dumps(report))
            self.assertEqual(wm.fold([path], batch_only=True)[LABEL, CLOCK]["status"], wm.PASS)
            for field, value in (
                ("analysis_args", "0.2n 165n"),
                ("nodeset", {"q": 0}),
                ("initial_conditions", {"q": 0}),
                ("options", {"reltol": 0.1}),
                ("params", {"wmwrite": 0}),
                ("supply_v", {"vvdd": 2.9701}),  # Same three-decimal corner ID.
                ("supply_waveforms", {"vvdd": {"scale": 0.5}}),
                ("variant", "other"),
                ("monte_carlo", {"sample_index": 0}),
            ):
                report["corners"] = [nominal | {field: value}]
                path.write_text(json.dumps(report))
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, LABEL):
                    wm.fold([path], batch_only=True)

    def test_nominal_selection_rechecked_against_the_reports_used_for_reduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = []
            for tag, (pair, _) in wp.variants(wp.offered()).items():
                path = root / f"{tag}.json"
                path.write_text(json.dumps(nominal_report(pair, labels=None)))
                paths.append(path)
            stage = root / "stage"
            cmd = [sys.executable, wm.HERE / "margin_mc.py", "stage", stage, "--nominal", *paths,
                   "--seed", str(SEED), "--samples", "2", "--controls", "2", "--negative", "2"]
            subprocess.run(cmd, check=True, capture_output=True)
            # Changing the serialized reports is fine while the same points are limiting.
            paths[0].write_bytes(paths[0].read_bytes() + b"\n")
            with patch.object(check, "seed_replay", seed_replay([{"sample_index": 0}, {"sample_index": 1}])):
                draws, _ = check.reduce_campaign(stage, root / "reports", paths)
                label = "ff/3.630V/-40C"
                self.assertNotIn(label, {p["corner"] for p in draws["points"]})
                pair = dict(wp.offered()[label])[CLOCK]
                changed = root / f"{wp.variant_tag(*pair)}.json"
                report = json.loads(changed.read_text())
                corner = next(c for c in report["corners"] if c["corner_id"] == label)
                next(m for m in corner["measurements"] if m["name"] == "vmin1d0")["value"] = 0.97
                changed.write_text(json.dumps(report))
                with self.assertRaisesRegex(ValueError, "nominal selection"):
                    check.reduce_campaign(stage, root / "reports", paths)
            self.assertEqual(draws["campaign"]["selection"], "nominal")

    def test_explicit_stage_checks_the_entire_request_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            labels = (LABEL, "ss/3.300V/125C")
            mc.stage(stage, [(label, "high") for label in labels], (2, 2, 2), SEED)
            manifest = stage / "campaign.json"
            plan = json.loads(manifest.read_text())
            path = root / "nominal.json"
            path.write_text(json.dumps(nominal_report((8, 10), labels)))
            with patch.object(check, "seed_replay", seed_replay([{"sample_index": 0}, {"sample_index": 1}])):
                manifest.write_text(json.dumps(plan | {"points": []}))
                with self.assertRaisesRegex(ValueError, "no points"):
                    check.reduce_campaign(stage, root / "reports", [path])
                manifest.write_text(json.dumps(plan))
                extra = stage / "requests/extra.json"
                extra.write_text("{}")
                with self.assertRaisesRegex(ValueError, "extra.json"):
                    check.reduce_campaign(stage, root / "reports", [path])
                extra.unlink()
                with (
                    patch.object(wp, "offered", wraps=wp.offered) as offered,
                    patch.object(wm, "split_cell", wraps=wm.split_cell) as split_cell,
                ):
                    draws, _ = check.reduce_campaign(stage, root / "reports", [path])
                    offered.assert_called_once_with()
                    split_cell.assert_called_once_with()
                self.assertEqual(draws["campaign"]["selection"], "explicit")
                request = next((stage / "requests").glob("*.json"))
                tampered = json.loads(request.read_text())
                spec = tampered["monte_carlo"]
                for fields, key in ((spec, "seed"), (spec["injected"][0], "relative_sigma")):
                    original = fields[key]
                    fields[key] = original + 1
                    request.write_text(json.dumps(tampered))
                    with self.subTest(field=key), self.assertRaisesRegex(ValueError, "staged request differs"):
                        check.reduce_campaign(stage, root / "reports", [path])
                    fields[key] = original
                request.unlink()
                with self.assertRaisesRegex(ValueError, "missing"):
                    check.reduce_campaign(stage, root / "reports", [path])

    def test_anchor_digest_identifies_the_bytes_graded_before_a_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            mc.stage(stage, [(LABEL, CLOCK)], (2, 2, 2), SEED)
            nominal = nominal_report((10, 6))
            path = root / "nominal.json"
            original = (json.dumps(nominal, indent=1) + "\n").encode()
            path.write_bytes(original)
            vals = {m["name"]: m for m in nominal["corners"][0]["measurements"]}
            vals["end1d0f0"]["value"] = vals["pre1d0f0"]["value"]
            replacement = root / "resumed.json"
            replacement.write_text(json.dumps(nominal))

            def pending_draws(request, *replay_args):
                if replacement.exists():
                    replacement.replace(path)
                seeds = [{"sample_index": i} for i in range(request["monte_carlo"]["n"])]
                return seed_replay(seeds)(request, *replay_args)

            with patch.object(check, "seed_replay", side_effect=pending_draws):
                draws, _ = check.reduce_campaign(stage, root / "reports", [path])
            self.assertEqual(draws["points"][0]["nominal"]["status"], wm.PASS)
            self.assertEqual(wm.fold([path], batch_only=True)[LABEL, CLOCK]["status"], wm.FAIL)
            self.assertEqual(draws["nominal_report_sha256"], {wm.deck_name("h10_l06"): sha256(original).hexdigest()})

    def test_measured_anchor_needs_a_producing_job_but_unrun_rows_remain_open(self):
        report = nominal_report((10, 6))
        corner, = report["corners"]
        worker = report["environment"]["remote"]
        del worker["job_id"], corner["job_id"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nominal.json"
            for job_id in (None, "   "):
                if job_id is not None:
                    worker["job_id"] = job_id
                path.write_text(json.dumps(report))
                with self.subTest(job_id=job_id), self.assertRaisesRegex(ValueError, "producing batch job"):
                    wm.fold([path], batch_only=True)
            lose(corner, "batch_job_timeout", "no worker result")
            path.write_text(json.dumps(report))
            self.assertEqual(wm.fold([path], batch_only=True)[LABEL, CLOCK]["status"], wm.OPEN)


def in_job(report):
    """The same rows as a `local-parallel` report: no batch job is named."""
    env = report["environment"]
    env["backend"] = {"resolved": "local-parallel"}
    del env["remote"]
    for corner in report["corners"]:
        corner.pop("job_id", None)
    return report


def collect(shard, job, reports, *, status="new", state="done"):
    """A `repo-script` job as `repo-script-submit.py` collects it, with `run.json`'s digest of the output.

    A report of None is the empty file an interrupted solve leaves behind."""
    for stem, report in reports.items():
        path = shard / "files/fleet-out" / stem / "report.json"
        path.parent.mkdir(parents=True)
        path.write_text("" if report is None else json.dumps(report))
    entry = {"status": status, "input_sha256": None, "sha256": wm.tree_digest(shard / "files/fleet-out")}
    (shard / "run.json").write_text(json.dumps({
        "kind": "repo-script", "commit": "0" * 40, "image_id": "ami-0", "shard": shard.name,
        "outputs": {"found": ["fleet-out"], "missing": [], "provenance": {"fleet-out": entry}}}))
    tool = "repo-script" if state == "done" else ""
    (shard / "status.json").write_text(json.dumps({"job_id": job, "tool": tool, "state": state}))
    return {stem: shard / "files/fleet-out" / stem / "report.json" for stem in reports}


def replayed(request):
    """The complete record of every draw of one block, as klt would publish it."""
    return [{"sample_index": i, "seed": request["monte_carlo"]["seed"] + i, "process_seed": 1, "mismatch_seed": i,
             "injected": [{"instance": "xdrawpl", "parameter": "k", "draw": i, "relative_delta": 0.0}]}
            for i in range(request["monte_carlo"]["n"])]


class FleetJobs(unittest.TestCase):
    def test_blocks_partition_a_population_and_every_block_has_its_own_seed(self):
        self.assertEqual(mc.blocks(4), [4])
        self.assertEqual(mc.blocks(200, 16), [16] * 12 + [8])
        self.assertEqual(mc.blocks(32, 16), [16, 16])
        with self.assertRaisesRegex(ValueError, "positive block"):
            mc.blocks(4, 0)
        staged = mc.population_requests(LABEL, CLOCK, (10, 6), "mm", 5, SEED, "../testbench", 2)
        self.assertEqual(list(staged), [f"ss_2.970V_125C_liberty_mm_b{i:02d}" for i in range(3)])
        self.assertEqual([r["monte_carlo"]["n"] for r in staged.values()], [2, 2, 1])
        seeds = [r["monte_carlo"]["seed"] for r in staged.values()]
        self.assertEqual(seeds, [derive_seed(SEED, LABEL, "mm", index, side=CLOCK) for index in range(3)])
        self.assertEqual(len(set(seeds)), 3)
        # An unsplit population keeps the request and seed it had before blocks existed.
        unsplit = mc.population_requests(LABEL, CLOCK, (10, 6), "mm", 2, SEED, "../testbench", None)
        self.assertEqual(unsplit, {"ss_2.970V_125C_liberty_mm": staged["ss_2.970V_125C_liberty_mm_b00"]})

    def test_blocks_share_one_bench_and_each_declares_its_own_injections(self):
        with patch.object(wm, "request", wraps=wm.request) as bench:
            staged = list(mc.population_requests(LABEL, CLOCK, (10, 6), "mm", 5, SEED, "../testbench", 2).values())
        bench.assert_called_once()
        self.assertEqual([r["monte_carlo"]["n"] for r in staged], [2, 2, 1])
        before = [wm.request_identity(r) for r in staged]
        staged[0]["monte_carlo"]["injected"][0]["relative_sigma"] *= 2
        after = [wm.request_identity(r) for r in staged]
        self.assertNotEqual(after[0], before[0])
        self.assertEqual(after[1:], before[1:])

    def test_a_population_without_draws_is_refused_whether_or_not_it_is_split(self):
        for block in (None, 16):
            for count in (0, -1):
                with self.subTest(block=block, count=count), tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaisesRegex(ValueError, "positive sample count"):
                        mc.population_requests(LABEL, CLOCK, (10, 6), "ctrl", count, SEED, "../testbench", block)
                    out = Path(tmp) / "stage"
                    with self.assertRaisesRegex(ValueError, "positive sample count"):
                        mc.stage(out, [(LABEL, CLOCK)], (3, count, 1), SEED, block=block)
                    self.assertFalse(out.exists())

    def test_every_block_is_in_exactly_one_job_within_the_job_limits(self):
        plan = {"points": [[LABEL, CLOCK], [LABEL, "high"]], "seed": SEED, "block": 16,
                "counts": {"mm": 200, "ctrl": 4, "nc": 100}}
        jobs = [job.split() for job in mc.shards(deepcopy(plan))]  # a copy, so `plan` stays the reference
        sizes = {kind: mc.blocks(count, 16) for kind, count in plan["counts"].items()}
        for job in jobs:
            self.assertEqual(job[:5], [str(SEED), "200", "4", "100", "16"])
            parts = [part.split(":") for part in job[7:]]
            self.assertLessEqual(len(parts), mc.JOB_BLOCKS)
            self.assertLessEqual(sum(sizes[kind][int(index)] for kind, index in parts), 16)
        # The printed list is exact. A later collection submits only the lines naming its missing blocks, and
        # the grader refuses a block collected twice, so a block must not move to another line.
        lines = [*(f"mm:{i}" for i in range(12)), *(f"nc:{i}" for i in range(6)), "mm:12 ctrl:0", "nc:6"]
        self.assertEqual([" ".join(job[5:]) for job in jobs],
                         [f"{label} {clock} {line}" for label, clock in plan["points"] for line in lines])
        with self.assertRaisesRegex(ValueError, "--block"):
            mc.shards(plan | {"block": None})

    def test_tree_digest_is_the_fleet_runners(self):
        # find . -mindepth 1 -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum -- | sha256sum
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in (("b/x", "1\n"), ("a.txt", "2\n"), ("A/z", "3\n")):
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_text(text)
            self.assertEqual(wm.tree_digest(root), "2f326b6db6bde98d5a97b70b2e1ec9801328ef190f49c817adf503a14a771f4d")
            (root / "b/large.bin").write_bytes(bytes(range(256)) * 4096 + b"end")
            with patch.object(Path, "read_bytes", side_effect=AssertionError("whole-file read")):
                self.assertEqual(wm.tree_digest(root),
                                 "1f390cc92f320e59f79d7dd02c1061a2ee31266cf76195059f6c732c2132631b")
            (root / "link").symlink_to("a.txt")
            with patch.object(Path, "open", side_effect=AssertionError("opened a file before rejecting links")):
                with self.assertRaisesRegex(ValueError, "symbolic link"):
                    wm.tree_digest(root)

    def test_a_local_parallel_report_is_fleet_evidence_only_inside_its_jobs_recorded_output(self):
        report = in_job(nominal_report((10, 6)))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            loose = root / "report.json"
            loose.write_text(json.dumps(report))
            self.assertIsNone(wm.repo_script_job(loose))
            with self.assertRaisesRegex(ValueError, "batch fleet"):
                wm.fold([loose], batch_only=True)
            self.assertEqual(wm.fold([loose])[LABEL, CLOCK]["status"], wm.PASS)

            path, = collect(root / "g/s00", "rs-g-s00", {"wrmargin_h10_l06": report}).values()
            self.assertEqual(wm.repo_script_job(path), "rs-g-s00")
            self.assertEqual(wm.fold([path], batch_only=True)[LABEL, CLOCK]["status"], wm.PASS)
            # A batch report keeps naming its own job, wherever it is stored.
            batch = json.loads(json.dumps(nominal_report((10, 6))), parse_float=Decimal)
            deck = wm.deck_name("h10_l06")
            self.assertEqual(wm.verify_request(batch, deck, wm.committed_request(deck), batch_only=True,
                                               producer="rs-g-s00"), {LABEL: "producer"})

            run = root / "g/s00/run.json"
            recorded = json.loads(run.read_text())
            for change, reason in (
                ({"kind": "fpga"}, "one repo-script job"),
                ({"shard": "s01"}, "one repo-script job"),
                ({"commit": None}, "commit or image"),
                ({"outputs": {"provenance": {"fleet-out": {"status": "unchanged", "sha256": "0" * 64}}}}, "written by the job"),
                ({"outputs": {"provenance": {"other": {"status": "new", "sha256": "0" * 64}}}}, "written by the job"),
            ):
                run.write_text(json.dumps(recorded | change))
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, reason):
                    wm.repo_script_job(path)
            run.write_text(json.dumps(recorded))
            # Another file in the output, or other report bytes, is not what the job wrote.
            extra = path.parent / "extra.txt"
            extra.write_text("")
            with self.assertRaisesRegex(ValueError, "differs from the output the job recorded"):
                wm.repo_script_job(path)
            extra.unlink()
            path.write_bytes(path.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "differs from the output the job recorded"):
                wm.fold([path], batch_only=True)

    def test_fold_digests_a_shared_job_output_once(self):
        reports = {f"wrmargin_{tag}": in_job(nominal_report(pair, labels=None))
                   for tag, (pair, _) in wp.variants(wp.offered()).items()}
        with tempfile.TemporaryDirectory() as tmp:
            paths = list(collect(Path(tmp) / "g/s00", "rs-g-s00", reports).values())
            with patch.object(wm, "tree_digest", wraps=wm.tree_digest) as digest:
                rows = wm.fold(paths, batch_only=True)
        self.assertEqual(len(paths), 8)
        digest.assert_called_once()
        self.assertEqual(wm.counts(rows), {wm.PASS: 54, wm.FAIL: 0, wm.OPEN: 0})

    def test_blocked_reduction_joins_the_blocks_of_collected_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            mc.stage(stage, [(LABEL, CLOCK)], (3, 2, 2), SEED, block=2)
            plan = json.loads((stage / "campaign.json").read_text())
            self.assertEqual(plan["block"], 2)
            stem = "ss_2.970V_125C_liberty"
            self.assertEqual(sorted(p.stem for p in (stage / "requests").glob("*.json")),
                             [f"{stem}_ctrl_b00", f"{stem}_mm_b00", f"{stem}_mm_b01", f"{stem}_nc_b00"])
            nominal, = collect(root / "nominal/s00", "rs-n-s00",
                               {"wrmargin_h10_l06": in_job(nominal_report((10, 6)))}).values()

            def answer(name, **kwargs):
                request = json.loads((stage / "requests" / f"{name}.json").read_text())
                return in_job(response((10, 6), request, replayed(request), **kwargs))

            reports = root / "out"
            collect(reports / "g1/s00", "rs-g1-s00", {f"{stem}_mm_b00": answer(f"{stem}_mm_b00", failures=(1,)),
                                                    f"{stem}_ctrl_b00": answer(f"{stem}_ctrl_b00")})
            collect(reports / "g1/s01", "rs-g1-s01", {f"{stem}_nc_b00": answer(f"{stem}_nc_b00", failures=(0, 1))})
            seeded = []

            def replay(request, overlay_text=None, block=None):
                rows, sample = seed_replay(replayed(request))(request, overlay_text, block)
                seeded.append(rows)
                return rows, sample

            with patch.object(check, "seed_replay", side_effect=replay), \
                    patch.object(check, "population_record", wraps=check.population_record) as tallied:
                draws, samples = check.reduce_campaign(stage, reports, [nominal])
                point, = draws["points"]
                # Four requests make three populations. Each is tallied once, and publishes
                # the rows its blocks were seeded with, in request order.
                self.assertEqual((len(seeded), tallied.call_count), (4, 3))
                published = [d for population in point["populations"].values() for d in population["draws"]]
                original = [row for rows in seeded for row in rows]
                self.assertEqual(len(published), 7)
                self.assertTrue(all(ours is theirs for ours, theirs in zip(published, original, strict=True)))
                # The block leads every draw, a population's only block included.
                self.assertEqual({next(iter(d)) for d in published}, {"block"})
                self.assertEqual([d["block"] for d in published], [0, 0, 1, 0, 0, 0, 0])
                mm = point["populations"]["mm"]
                self.assertEqual([(d["block"], d["sample_index"], d["status"], d.get("job_id")) for d in mm["draws"]],
                                 [(0, 0, wm.PASS, "rs-g1-s00"), (0, 1, wm.FAIL, "rs-g1-s00"), (1, 0, wm.OPEN, None)])
                self.assertEqual(mm["draws"][2]["why"], "not collected")
                self.assertEqual(mm["counts"], {wm.PASS: 1, wm.FAIL: 1, wm.OPEN: 1})
                self.assertEqual(list(mm["report_sha256"]), [f"{stem}_mm_b00", f"{stem}_mm_b01"])
                self.assertIsNone(mm["report_sha256"][f"{stem}_mm_b01"])
                self.assertEqual(len({d["seed"] for d in mm["draws"]}), 3)
                self.assertTrue(point["controls_match_nominal"] and point["disabled_write_failed"])
                self.assertEqual({d["job_id"] for d in point["populations"]["nc"]["draws"]}, {"rs-g1-s01"})
                self.assertEqual(len(samples["measurements"]), 1)

                # A Spot-interrupted job leaves an empty report. Its block stays uncollected.
                cut, = collect(reports / "g0/s00", "rs-g0-s00", {f"{stem}_mm_b01": None}, state="interrupted").values()
                self.assertFalse(wm.job_finished(cut))
                with self.assertRaisesRegex(ValueError, "ended 'interrupted'"):
                    wm.repo_script_job(cut)
                again, _ = check.reduce_campaign(stage, reports, [nominal])
                self.assertEqual(again, draws)

                point["negative_control_detected"] = True
                lines = check.summary(draws)
                headroom = mm["draws"][0]["headroom_mv"] / 1000
                self.assertIn(f"| `{LABEL}` | liberty | 10 / 6 | mismatch | 3 | 1 | 1 | 1 | "
                              f"{headroom:.3f} / {headroom:.4f} / {headroom:.3f} |", lines)
                self.assertIn(f"| `{LABEL}` | liberty | 10 / 6 | write disabled | 2 | 0 | 2 | 0 | - |", lines)
                self.assertIn(f"| `{LABEL}` | liberty | yes | yes | `far_cell_positive_headroom@{LABEL}/liberty` | yes |", lines)
                rows = [line.split(" | ") for line in lines if line.endswith("-s00` |") or line.endswith("-s01` |")]
                # One row per collected draw: the uncollected block has none.
                self.assertEqual([(row[2], row[3], row[4], row[7]) for row in rows],
                                 [("mismatch", "0", "0", wm.PASS), ("mismatch", "0", "1", wm.FAIL),
                                  ("mismatch off", "0", "0", wm.PASS), ("mismatch off", "0", "1", wm.PASS),
                                  ("write disabled", "0", "0", wm.FAIL), ("write disabled", "0", "1", wm.FAIL)])
                self.assertEqual(rows[1][8:10], ["-", "1d0"])
                self.assertEqual(rows[0][8], f"{headroom:.3f}")

                # The last block returns from a later group. A second copy of a block is refused.
                collect(reports / "g2/s00", "rs-g2-s00", {f"{stem}_mm_b01": answer(f"{stem}_mm_b01")})
                draws, _ = check.reduce_campaign(stage, reports, [nominal])
                mm = draws["points"][0]["populations"]["mm"]
                self.assertEqual((mm["draws"][2]["status"], mm["draws"][2]["job_id"]), (wm.PASS, "rs-g2-s00"))
                self.assertEqual(mm["counts"][wm.OPEN], 0)
                collect(reports / "g3/s00", "rs-g3-s00", {f"{stem}_mm_b01": answer(f"{stem}_mm_b01")})
                with self.assertRaisesRegex(ValueError, "collected more than once"):
                    check.reduce_campaign(stage, reports, [nominal])
                shutil.rmtree(reports / "g3")

                # A report moved out of its job's output is no longer fleet evidence.
                moved = reports / f"{stem}_mm_b01" / "report.json"
                moved.parent.mkdir()
                shutil.copy(reports / f"g2/s00/files/fleet-out/{stem}_mm_b01/report.json", moved)
                with self.assertRaisesRegex(ValueError, "batch fleet"):
                    check.reduce_campaign(stage, reports, [nominal])


class SeedReplay(unittest.TestCase):
    def test_klt_draws_devices_for_one_seed_row_at_a_time(self):
        try:
            from klayout_tools import sim_injected
            from klayout_tools.sim_monte_carlo import derive_mc_seed  # noqa: F401
        except ImportError:
            self.skipTest("seed replay needs the collection klt")
        request = unsplit_request(3)
        with patch.object(sim_injected, "draw", wraps=sim_injected.draw) as draw:
            rows, sample = check.seed_replay(request)
            draw.assert_not_called()
            self.assertEqual([tuple(row) for row in rows], [check.SEED_FIELDS] * 3)
            # The reducer's row already carries its verdict when the replay is compared.
            second = sample(rows[1] | {"status": wm.OPEN, "why": "not collected"})
            self.assertEqual([call.args[1] for call in draw.call_args_list], [rows[1]["mismatch_seed"]])
        self.assertEqual(second, rows[1] | {"injected": second["injected"]})
        self.assertEqual(len(second["injected"]), 12)
        self.assertEqual(list(check.expected_samples(request)), [sample(row) for row in rows])

    def test_a_blocks_rows_lead_with_the_block_which_klts_record_leaves_out(self):
        """The row layout is the grader's own: stand-ins for klt's seeds and device draws check it without klt."""
        devices = types.SimpleNamespace(
            validate=lambda spec: ([], spec["injected_scale"]), resolve=lambda declarations, overlays: None,
            draw=lambda resolved, seed, scale: [{"param": "p", "scale": scale, "instance": "x", "draw": seed}])
        seeds = types.SimpleNamespace(
            derive_mc_seed=lambda seed, stream, *key: len(stream) + sum(k for k in key if type(k) is int))
        request = unsplit_request(2)
        with patch.dict(sys.modules, {"klayout_tools": types.SimpleNamespace(sim_injected=devices),
                                      "klayout_tools.sim_monte_carlo": seeds}):
            unsplit, sample = check.seed_replay(request, "")
            first, in_first = check.seed_replay(request, "", 0)
            fourth, _ = check.seed_replay(request, "", 3)
        self.assertEqual([tuple(row) for row in unsplit], [check.SEED_FIELDS] * 2)
        self.assertEqual(len({row["seed"] for row in unsplit}), 2)
        # Block zero is still a block, and leads the row as it leads the published draw.
        self.assertEqual([tuple(row) for row in first], [("block", *check.SEED_FIELDS)] * 2)
        self.assertEqual(first, [{"block": 0} | row for row in unsplit])
        self.assertEqual(fourth, [{"block": 3} | row for row in unsplit])
        # klt publishes no block, so a block's graded row replays the record of the unsplit row.
        graded = first[1] | {"status": wm.OPEN, "why": "not collected"}
        self.assertEqual(in_first(graded), sample(unsplit[1]))
        self.assertEqual(tuple(in_first(graded)), (*check.SEED_FIELDS, "injected"))


class YieldPipeline(unittest.TestCase):
    def test_publishes_the_graded_sample_but_discards_klt_scratch_files(self):
        draws = {"campaign": {"selection": "explicit"}, "points": []}
        samples = {"measurements": [{"name": "margin"}]}
        graded = []

        def grade(cmd, *, cwd, **kwargs):
            self.assertEqual(cmd[1:4], ["yield", "../samples/samples.json", "--format"])
            path = cwd / cmd[2]
            self.assertEqual(json.loads(path.read_text()), samples)
            graded.append((cmd[4], path.stat()))
            (cwd / "scratch.log").touch()
            report = '{"measurements": []}' if cmd[4] == "json" else "text report"
            return subprocess.CompletedProcess(cmd, 0, stdout=report)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "results"
            argv = ["check_margin_mc.py", "stage", "reports", "--nominal", "nominal",
                    "--out", str(out), "--klt", sys.executable]
            with (
                patch.object(sys, "argv", argv),
                patch.object(check, "reduce_campaign", return_value=(draws, samples)),
                patch.object(subprocess, "run", side_effect=grade),
            ):
                self.assertEqual(check.main(), 0)
            published = (out / "samples/samples.json").stat()
            self.assertEqual([fmt for fmt, _ in graded], ["json", "text"])
            for fmt, stat in graded:
                self.assertTrue(os.path.samestat(stat, published), fmt)
            files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
            # summary.md is the reduction's own table of draws.json. klt's scratch.log is not published.
            self.assertEqual(files, {"draws.json", "summary.md", "samples/samples.json",
                                     "yield-reports/yield.json", "yield-reports/yield.txt"})

    def test_binary_yield_counts_measured_failures_and_excludes_unresolved_draws(self):
        def population(*statuses):
            return check.population_record([{"status": status} for status in statuses], None)

        one_numeric = population(wm.PASS, wm.FAIL, wm.OPEN)
        two_numeric = population(wm.PASS, wm.PASS, wm.OPEN)
        one_failure = population(wm.FAIL, wm.OPEN)
        two_failures = population(wm.FAIL, wm.FAIL)
        self.assertIn("measured mismatch", check.yield_unavailable_reason(True, True, one_failure, two_failures))
        self.assertIn("disabled-write", check.yield_unavailable_reason(True, True, two_numeric, one_failure))
        self.assertIsNone(check.yield_unavailable_reason(True, True, one_numeric, two_failures))
        measurement = check.yield_measurement(LABEL, CLOCK, one_numeric, two_failures)
        self.assertEqual(measurement["samples"], [1, 0])
        self.assertEqual(measurement["errored"], 1)
        self.assertEqual(measurement["limits"], {"min": 1})
        self.assertEqual(measurement["negative_control"]["samples"], [0, 0])

    def collection_klt(self):
        try:
            import klt_yield_native  # noqa: F401
            from klayout_tools.sim_monte_carlo import derive_mc_seed  # noqa: F401
        except ImportError:
            self.skipTest("integration needs the collection klt with its yield extra")
        return Path(sys.executable).parent / "klt"

    def collect(self, stage, reports, clock, pair, kind, *, missing=(), failures=()):
        stem = mc.request_stem(LABEL, clock, kind)
        req = json.loads((stage / "requests" / f"{stem}.json").read_text())
        seeds = list(check.expected_samples(req))
        report = response(pair, req, seeds, missing=missing, failures=failures)
        (reports / stem).mkdir(parents=True)
        (reports / stem / "report.json").write_text(json.dumps(report))
        return seeds

    def reduce(self, klt, stage, reports, nominal_paths, out, expected_exit):
        result = subprocess.run(
            [sys.executable, wm.HERE / "check_margin_mc.py", stage, reports,
             "--nominal", *nominal_paths, "--out", out, "--klt", klt],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, expected_exit, result.stderr or result.stdout)
        return json.loads((out / "draws.json").read_text())

    def test_single_control_cannot_qualify_an_explicit_run(self):
        klt = self.collection_klt()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nominal = root / "nominal.json"
            nominal.write_text(json.dumps(nominal_report((10, 6))))
            for count in (1, 2):
                stage, reports, out = (root / f"{name}-{count}" for name in ("stage", "reports", "out"))
                mc.stage(stage, [(LABEL, CLOCK)], (14, count, 12), SEED)
                self.collect(stage, reports, CLOCK, (10, 6), "mm")
                self.collect(stage, reports, CLOCK, (10, 6), "ctrl")
                self.collect(stage, reports, CLOCK, (10, 6), "nc", failures=range(12))
                draws = self.reduce(klt, stage, reports, [nominal], out, 2 if count == 1 else 0)
                self.assertEqual(draws["points"][0]["controls_match_nominal"], count == 2)
                self.assertEqual((out / "yield-reports/yield.json").exists(), count == 2)
            # The same complete population predating selection tracking is still usable.
            manifest = stage / "campaign.json"
            plan = json.loads(manifest.read_text())
            del plan["selection"]
            manifest.write_text(json.dumps(plan))
            legacy = self.reduce(klt, stage, reports, [nominal], root / "legacy", 2)
            self.assertEqual(legacy["campaign"]["selection"], "unrecorded")
            self.assertEqual(legacy["points"], draws["points"])

    def test_pdk_withheld_draws_preserve_the_other_shards_interval(self):
        klt = self.collection_klt()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage, reports, out = root / "stage", root / "reports", root / "results"
            nominal = root / "nominal.json"
            nominal.write_text(json.dumps(nominal_report((10, 6))))
            mc.stage(stage, [(LABEL, CLOCK)], (16, 2, 12), SEED)
            for kind in mc.KINDS:
                self.collect(stage, reports, CLOCK, (10, 6), kind, failures=range(12) if kind == "nc" else ())
            path = reports / mc.request_stem(LABEL, CLOCK, "mm") / "report.json"
            report = json.loads(path.read_bytes())
            verified = report["environment"]["remote"]
            codes = ("pdk_stamp_mismatch", "pdk_stamp_not_comparable")
            shards = [verified]
            for code, corner in zip(codes, report["corners"][-2:], strict=True):
                verified["corner_ids"].remove(corner["corner_id"])
                lose(corner, code, "PDK stamp check withheld this result")
                corner["job_id"] = code
                shards.append({"job_id": code, "corner_ids": [corner["corner_id"]]})
            report["environment"]["remote"] = {"fleet": shards}
            path.write_text(json.dumps(report))
            point, = self.reduce(klt, stage, reports, [nominal], out, 2)["points"]
            mm = point["populations"]["mm"]
            self.assertEqual(mm["counts"], {wm.PASS: 14, wm.FAIL: 0, wm.OPEN: 2})
            for draw, code in zip(mm["draws"][-2:], codes, strict=True):
                self.assertEqual(draw["why"], f"{code}: PDK stamp check withheld this result")
            stat, = json.loads((out / "yield-reports/yield.json").read_text())["measurements"]
            self.assertEqual((stat["errored"], stat["yield"]["empirical"]["n"]), (2, 14))

            # A diagnostic on a row with a measured value cannot bypass verification.
            corner["measurements"][0]["value"] = 2.97
            path.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "process_sections"):
                check.reduce_campaign(stage, reports, [nominal])

    def test_all_failures_at_one_clock_preserve_draws_and_the_other_clocks_interval(self):
        klt = self.collection_klt()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage, reports, out = root / "stage", root / "reports", root / "out"
            clocks = ((CLOCK, (10, 6)), ("high", (8, 10)))
            mc.stage(stage, [(LABEL, clock) for clock, _ in clocks], (20, 2, 10), SEED)
            nominal_paths = []
            for clock, pair in clocks:
                path = root / f"nominal-{clock}.json"
                path.write_text(json.dumps(nominal_report(pair)))
                nominal_paths.append(str(path))
                for kind in mc.KINDS:
                    missing, failures = (), ()
                    if kind == "nc":
                        failures = range(10)
                    elif kind == "mm" and clock == "high":
                        failures = range(20)
                    elif kind == "mm":
                        missing, failures = (1,), (2,)
                    seeds = self.collect(stage, reports, clock, pair, kind, missing=missing, failures=failures)
                    self.assertEqual(len({s["mismatch_seed"] for s in seeds}), len(seeds))
                    self.assertEqual(len(seeds[0]["injected"]), 12)
                    self.assertEqual(all(x["relative_delta"] == 0 for x in seeds[0]["injected"]), kind == "ctrl")
                    if kind == "mm" and clock == CLOCK:
                        self.assertEqual(seeds[0]["seed"], 385655195)
            point, failed = self.reduce(klt, stage, reports, nominal_paths, out, 2)["points"]
            self.assertTrue(failed["controls_match_nominal"])
            self.assertTrue(failed["disabled_write_failed"])
            self.assertIs(failed["negative_control_detected"], False)
            self.assertIsNone(failed["yield_unavailable_reason"])
            mm = failed["populations"]["mm"]
            self.assertEqual(mm["counts"], {wm.PASS: 0, wm.FAIL: 20, wm.OPEN: 0})
            self.assertEqual([d["sample_index"] for d in mm["draws"]], list(range(20)))
            self.assertTrue(all(d["status"] == wm.FAIL and d["cases"]["1d0"]["status"] == wm.FAIL
                                for d in mm["draws"]))
            self.assertTrue(point["controls_match_nominal"])
            stat, binary = json.loads((out / "yield-reports/yield.json").read_text())["measurements"]
            self.assertEqual(binary["name"], f"far_cell_positive_headroom@{LABEL}/high")
            self.assertEqual(binary["unit"], "1")
            empirical = binary["yield"]["empirical"]
            self.assertEqual((empirical["estimate"], empirical["n"], empirical["confidence"]), (0, 20, 0.95))
            self.assertEqual(empirical["confidence_interval"]["low"], 0)
            self.assertAlmostEqual(empirical["confidence_interval"]["high"], 0.16843347)
            self.assertEqual(stat["name"], f"far_cell_headroom@{LABEL}/{CLOCK}")
            self.assertEqual(stat["errored"], 1)
            self.assertEqual(stat["failed_unmeasurable"], 1)
            self.assertEqual(stat["yield"]["empirical"]["n"], 19)
            self.assertIsNotNone(stat["yield"]["empirical"]["confidence_interval"]["low"])
            self.assertTrue(point["negative_control_detected"])
            self.assertEqual(stat["negative_control"]["yield"]["empirical"]["estimate"], 0)


class PinnedModel(unittest.TestCase):
    def test_fixed_coefficients_at_two_different_floors_in_ngspice(self):
        root = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel"))
        model = root / "gf180mcuD/libs.tech/ngspice/sm141064.spice"
        if not (shutil.which("ngspice") and model.is_file()):
            self.skipTest("single-point model check needs ngspice and the pinned gf180mcuD PDK")
        with patch.object(wm, "split_cell", wraps=wm.split_cell) as split_cell:
            overlay = mc.overlay(model)
            split_cell.assert_called_once_with()
        self.assertEqual(overlay, (wm.TB_DIR / mc.OVERLAY).read_text())
        lines = ["* Fixed (nonrandom) instance parameter check", f".lib '{model.with_suffix('.ngspice')}' ss",
                 ".temp 125", ".param sw_stat_global=0 sw_stat_mismatch=0 mc_skew=3 res_mc_skew=3 cap_mc_skew=3 fnoicor=0"]
        devices = []
        for i, (name, _) in enumerate(mc.devices(), 1):
            dev = "xdraw" + name.lower().removeprefix("xm")
            devices.append(dev)
            lines.extend([f".param mc_inj_{dev}_k_delta={0.001*i}", f".param mc_inj_{dev}_vth_delta={-0.001*i}"])
        lines.extend([overlay.split("Bmc_enabled")[0], "Vdd vdd 0 2.97", "Vfloor floor 0 0.5",
                      "Xtrial0 0 vdd vdd vdd vdd 0 s0 wm_trial", "Xtrial1 floor vdd vdd vdd vdd 0 s1 wm_trial",
                      ".control", "set numdgt=15", "op"])
        wants = {}
        for i, dev in enumerate(devices, 1):
            width = float(re.search(rf"^{dev} .+ W=([\d.]+)u ", overlay, re.MULTILINE)[1])
            delta = 0.001 * i * 0.7071 / math.sqrt((0.28 - 0.15) * (width + 0.1))
            for trial in (0, 1):
                for name, value in (("delvto", -delta), ("mulu0", 1-delta)):
                    param = f"@m.xtrial{trial}.xcell.{dev}.m0[{name}]"
                    lines.append(f"print {param}")
                    wants[param] = value
        lines.extend(["quit", ".endc", ".end"])
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / ".spiceinit").write_text("\n".join(wm.INIT_LINES) + "\n")
            (work / "probe.spice").write_text("\n".join(lines) + "\n")
            proc = subprocess.run(["ngspice", "-b", "probe.spice"], cwd=work, capture_output=True, text=True, check=True)
        values = dict(re.findall(r"^(@\S+) = (\S+)$", proc.stdout, re.MULTILINE))
        self.assertEqual(values.keys(), wants.keys())
        for name, want in wants.items():
            self.assertAlmostEqual(float(values[name]), want, places=10, msg=name)


if __name__ == "__main__":
    unittest.main()
