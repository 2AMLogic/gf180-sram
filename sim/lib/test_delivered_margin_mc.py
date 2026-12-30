"""Contracts for the delivered-drive Monte Carlo fixture. Synthetic grades are not evidence."""
from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "write-pulse"))

import check_margin_mc as check
import margin_mc as mc
from test_write_margin_delivered import (
    init_record,
    local_report,
    model_group,
    passing_samples,
)

wm, wp = mc.wm, mc.wp
LABEL, CLOCK, SEED = "ss/2.970V/125C", "liberty", 20261230


def response(tag, request, seeds):
    """A measured two-draw batch response with one missing, plus real fixture digests."""
    nominal = local_report(tag)
    env = nominal["environment"]
    env["backend"] = {"resolved": "batch"}
    deck = mc.deck_name(tag)
    closure = [deck, mc.OVERLAY, wm.deck_name(tag), wp.DUT_COPY, wm.ROW_DUT]
    env["netlist_closure"] = [{"path": n, "sha256": sha256((wm.TB_DIR / n).read_bytes()).hexdigest()} for n in closure]
    env["netlist_sha256"] = env["netlist_closure"][0]["sha256"]
    env["request_identity"] = wm.request_identity(request)
    env["monte_carlo"] = {k: request["monte_carlo"][k] for k in ("seed", "n", "injected_scale", "vary")}
    corner = nominal["corners"][0]
    corner.update(corner_id=f"{LABEL}/params:wmwrite=1/mc0", params={"wmwrite": 1}, monte_carlo=seeds[0],
                  job_id="producer", engine_exit_code=0, status="pass")
    values = passing_samples(10, 6, vdd=2.97)
    values["write_enabled"] = 1
    values.update({mc.coefficient_probe(d): d["relative_delta"] for d in seeds[0]["injected"]})
    corner["measurements"] = [{"name": n, "value": v} for n, v in values.items()]
    env["remote"] = {"job_id": "producer", "corner_ids": [corner["corner_id"]],
                     "runner_models_lib_sha256": env["models_lib_sha256"],
                     "runner_model_library_closure": [model_group("ss")], "worker_environment": init_record()}
    return nominal | {"netlist": {"path": deck}}


class Campaign(unittest.TestCase):
    def test_all_floor_replicas_share_the_physical_draw_and_keep_independent_resistors(self):
        overlay = (wm.TB_DIR / mc.OVERLAY).read_text()
        instances = [l.split() for l in overlay.splitlines() if l.startswith("Xmcc")]
        self.assertEqual(len(instances), len(list(wm.cases())) * len(wm.FLOORS))
        expected = []
        for case in wm.cases():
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
                stems = mc.stage(out, [(LABEL, CLOCK), (LABEL, "high")], (3, 2, 1), SEED)
                self.assertEqual(len(stems), 6)
                for name in stems:
                    req = json.loads((out / "requests" / f"{name}.json").read_text())
                    deck = (out / "requests" / req["netlist"]).resolve()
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
                tag, req = mc.make_request(LABEL, clock, kind, 3, SEED, "../testbench")
                self.assertEqual(tag, wp.variant_tag(*pair))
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

    def test_selects_both_clocks_at_every_tied_or_failed_limiting_corner(self):
        from fractions import Fraction
        points = {(c, s): {"status": wm.PASS, "cases": {"a": {"headroom": Fraction(3, 2)}}}
                  for c, clocks in wp.offered().items() for s, _ in clocks}
        c1, c2, c3 = "ff/2.970V/25C", "tt/3.630V/125C", "ss/3.300V/125C"
        points[c1, "high"]["cases"]["a"]["headroom"] = Fraction(9019, 10000)
        points[c2, CLOCK]["cases"]["a"]["headroom"] = Fraction(901, 1000)
        points[c3, CLOCK]["status"] = wm.FAIL
        with patch.object(wm, "fold", return_value=points) as fold:
            selection = mc.sampling_points(["fleet.json"])
            fold.assert_called_once_with(["fleet.json"], batch_only=True)
            self.assertEqual(set(selection), {(c, s) for c in (c1, c2, c3, LABEL, "tt/3.300V/25C")
                                              for s in (CLOCK, "high")})
            points[c1, "high"]["status"] = wm.OPEN
            with self.assertRaisesRegex(ValueError, "1 nominal rows OPEN"):
                mc.sampling_points(["fleet.json"])


class Evidence(unittest.TestCase):
    def setUp(self):
        self.tag, self.request = mc.make_request(LABEL, CLOCK, "mm", 2, SEED, "../testbench")
        self.seeds = [{"sample_index": i, "seed": 432 + i, "process_seed": 1, "mismatch_seed": 32 + i,
                       "injected": [{"instance": "xdrawpl", "parameter": "k", "draw": i, "relative_delta": 0.0}]} for i in range(2)]
        self.report = response(self.tag, self.request, self.seeds)

    def read(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(check, "expected_samples", return_value=self.seeds):
            path = Path(tmp) / "report.json"
            path.write_text(json.dumps(self.report))
            return check.read_population(path, LABEL, (10, 6), self.tag, self.request)["draws"]

    def test_positive_or_missing_draw_and_missing_job(self):
        good, missing = self.read()
        self.assertEqual((good["status"], good["job_id"], len(good["cases"])), (wm.PASS, "producer", 6))
        self.assertGreater(good["headroom_mv"], 0)
        self.assertEqual(missing["status"], wm.OPEN)
        self.report["environment"]["remote"].pop("job_id")
        self.report["corners"][0].pop("job_id")
        with self.assertRaisesRegex(ValueError, "producing batch job"):
            self.read()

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

    def test_wrong_enable_is_open_and_measured_write_failure_is_preserved(self):
        corner = self.report["corners"][0]
        ms = {m["name"]: m for m in corner["measurements"]}
        ms["write_enabled"]["value"] = 0
        self.assertEqual(self.read()[0]["status"], wm.OPEN)
        ms["write_enabled"]["value"] = 1
        ms["mc_inj_xdrawpl_k_delta"]["value"] = 1e-8
        self.assertEqual(self.read()[0]["status"], wm.OPEN)
        ms["mc_inj_xdrawpl_k_delta"]["value"] = 0.0
        ms["end1d0f0"]["value"] = ms["pre1d0f0"]["value"]
        draws = self.read()
        self.assertEqual(draws[0]["status"], wm.FAIL)
        self.assertEqual(check.yield_population(draws), {"samples": [], "failed_unmeasurable": 1, "errored": 1})

    def test_anchor_checks_all_slices_including_floor_and_resolution(self):
        good = self.read()[0]
        ref = deepcopy(good)
        first = next(iter(ref["cases"].values()))
        first["headroom_mv"] += 1
        self.assertTrue(check.matches_nominal(good, ref))
        first["headroom_mv"] += 1
        self.assertFalse(check.matches_nominal(good, ref))
        first["headroom_mv"] -= 2
        first["floor"] = 0.625
        self.assertFalse(check.matches_nominal(good, ref))


class YieldPipeline(unittest.TestCase):
    def test_measured_failures_and_missing_draws_reach_the_exact_yield_interval(self):
        try:
            import klt_yield_native  # noqa: F401
            from klayout_tools.sim_monte_carlo import derive_mc_seed  # noqa: F401
        except ImportError:
            self.skipTest("integration needs the collection klt with its yield extra")
        klt = Path(sys.executable).parent / "klt"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage, reports, out = root / "stage", root / "reports", root / "out"
            mc.stage(stage, [(LABEL, CLOCK)], (20, 2, 10), SEED)
            for kind in mc.KINDS:
                stem = mc.request_stem(LABEL, CLOCK, kind)
                req = json.loads((stage / "requests" / f"{stem}.json").read_text())
                seeds = list(check.expected_samples(req))
                self.assertEqual(len({s["mismatch_seed"] for s in seeds}), len(seeds))
                self.assertEqual(len(seeds[0]["injected"]), 12)
                self.assertEqual(all(x["relative_delta"] == 0 for x in seeds[0]["injected"]), kind == "ctrl")
                if kind == "mm":
                    self.assertEqual(seeds[0]["seed"], 385655195)
                report = response("h10_l06", req, seeds)
                template = report["corners"][0]
                agent = report["environment"]["remote"]
                agent["corner_ids"] = []
                report["corners"] = []
                enabled = int(kind != "nc")
                for i, seed in enumerate(seeds):
                    if kind == "mm" and i == 1:
                        continue  # never returned
                    row = deepcopy(template)
                    cid = f"{LABEL}/params:wmwrite={enabled}/mc{i}"
                    row.update(corner_id=cid, params={"wmwrite": enabled}, monte_carlo=seed)
                    agent["corner_ids"].append(cid)
                    ms = {m["name"]: m for m in row["measurements"]}
                    ms["write_enabled"]["value"] = enabled
                    for injection in seed["injected"]:
                        ms[mc.coefficient_probe(injection)]["value"] = float(f"{injection['relative_delta']:.6g}")
                    if kind == "nc" or (kind == "mm" and i == 2):
                        ms["end1d0f0"]["value"] = ms["pre1d0f0"]["value"]
                    report["corners"].append(row)
                (reports / stem).mkdir(parents=True)
                (reports / stem / "report.json").write_text(json.dumps(report))
            nominal = local_report("h10_l06")
            corner, = nominal["corners"]
            vals = passing_samples(10, 6, 2.97)
            corner.update(status="pass", job_id="nominal", engine_exit_code=0,
                          measurements=[{"name": k, "value": v} for k, v in vals.items()])
            env = nominal["environment"]
            env["backend"] = {"resolved": "batch"}
            env["remote"] = {"job_id": "nominal", "corner_ids": [LABEL], "worker_environment": init_record(),
                             "runner_models_lib_sha256": env["models_lib_sha256"],
                             "runner_model_library_closure": [model_group("ss")]}
            path = root / "nominal.json"
            path.write_text(json.dumps(nominal))
            argv = ["check_margin_mc", str(stage), str(reports), "--nominal", str(path), "--out", str(out),
                    "--klt", str(klt)]
            with patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                self.assertEqual(check.main(), 2)  # one requested draw is OPEN
            point, = json.loads((out / "draws.json").read_text())["points"]
            self.assertTrue(point["controls_match_nominal"])
            stat, = json.loads((out / "yield-reports/yield.json").read_text())["measurements"]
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
        overlay = mc.overlay(model)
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
