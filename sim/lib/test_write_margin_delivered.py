#!/usr/bin/env python3
"""Offline contract tests for sim/write-pulse/writemargin.py (#1006).

Values here are synthetic; none is a measurement. Pinned: gen-klt regenerates
the committed decks, requests and row copy byte for byte; the observers only
read DUT nodes; and the PASS / FAIL / OPEN rules of one write case.

Run: python3 sim/lib/test_write_margin_delivered.py   (or via `npm run test`)
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

import writemargin as wm  # noqa: E402
import bl_load  # noqa: E402

VDD = 3.0
MODEL_SHA = "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24"


def values(passing: int, vmin: float = 0.0, d: int = 0, *, key=None, start=21.0, vdd=VDD) -> dict:
    """A case whose first `passing` floors write and the rest do not."""
    key = key or f"1d{d}"
    preset = 1.0 if d == 0 else -1.0
    v = {"vdd_v": vdd, f"vmin{key}": vmin, f"farpk{key}": vdd,
         f"farrise{key}": (start + 1) / 1e9, f"farfall{key}": (start + 4) / 1e9}
    for j in range(len(wm.FLOORS)):
        v[f"pre{key}f{j}"] = preset
        v[f"end{key}f{j}"] = -preset if j < passing else preset
    return v


def grade(v: dict, d: int = 0) -> dict:
    return wm.grade_case(v, f"1d{d}", d, 21.0, 33.0)


def passing_samples(high: int, low: int, vdd=VDD) -> dict:
    start = {i: s for i, _, s, _ in wm.wp.write_windows(high, low)}
    samples = {f"q{b}_op{i}": vdd * (op[6] >> b & 1)
               for i, op in enumerate(wm.OPS) if op[6] is not None for b in range(32)}
    for case in wm.CASES:
        samples.update(values(6, d=case.data, key=case.key, start=start[case.op], vdd=vdd))
    return samples


def model_group(section):
    return [{"library": "models.lib", "name": "sm141064.ngspice", "section": section,
             "files": {"sm141064.spice": MODEL_SHA}}]


def init_record(threads=None, lines=None) -> dict:
    lines = list(wm.INIT_LINES if lines is None else lines)
    if threads:
        lines.insert(0, f"set num_threads={threads}")
    digest = "sha256:" + sha256("".join(x + "\n" for x in lines).encode()).hexdigest()
    return {"ngspice_init": {"source": "request", "lines": lines, "sha256": digest},
            "threads_per_worker": threads}


def lose(corner: dict, code: str, message: str) -> None:
    """Replace a row with a KLT diagnostic and null measurements."""
    for field in ("process_sections", "process_section_lib_sha256"):
        corner.pop(field, None)
    corner.update(status="error", runtime_s=0.0, engine_exit_code=None, engine_killed_by_signal=None,
                  measurements=[{"name": "vdd_v", "value": None, "status": "error", "margin": None}],
                  diagnostics=[{"severity": "error", "code": code, "message": message}])


def local_report(tag: str) -> dict:
    deck = wm.deck_name(tag)
    req = wm.committed_request(deck)
    closure = [{"path": name, "sha256": sha256((wm.TB_DIR / name).read_bytes()).hexdigest()}
               for name in (deck, wm.wp.DUT_COPY, wm.ROW_DUT)]
    corners = []
    sections = set()
    for unit in req["corners"]["units"]:
        process = unit["process"]
        section, = process["sections"]
        sections.add(section)
        corner_id = wm.wp.report_label(process["name"], unit["supply_v"]["vvdd"], unit["temperature_c"])
        corners.append(unit | {"corner_id": corner_id, "process": process["name"], "status": "error",
                               "process_sections": [section], "process_section_lib_sha256": [MODEL_SHA]})
    env = {"netlist_sha256": closure[0]["sha256"], "netlist_closure": closure,
           "request_identity": wm.request_identity(req), "models_lib_sha256": MODEL_SHA,
           "backend": {"resolved": "local"}, "model_library_closure": [model_group(s) for s in sorted(sections)]}
    env |= init_record()
    return {"netlist": {"path": deck}, "environment": env, "corners": corners}


def batch_report(sharded: bool, *, tag="h06_l04"):
    report = local_report(tag)
    env = report["environment"]
    env["backend"] = {"resolved": "batch"}
    groups = env.pop("model_library_closure")
    del env["ngspice_init"], env["threads_per_worker"]
    jobs = []
    selections = [[group] for group in groups] if sharded else [groups]
    for selection in selections:
        sections = [group[0]["section"] for group in selection]
        jobs.append({
            "corner_ids": [c["corner_id"] for c in report["corners"] if c["process_sections"][0] in sections],
            "netlist_closure_verified_by": "receipt",
            "runner_models_lib_sha256": MODEL_SHA,
            "runner_model_library_closure": selection,
            "worker_environment": init_record(threads=1),
        })
    env["remote"] = {"fleet": jobs} if sharded else jobs[0]
    return report, jobs


def fold_report(*reports):
    with tempfile.TemporaryDirectory() as work:
        paths = [Path(work) / f"report{i}.json" for i in range(len(reports))]
        for path, report in zip(paths, reports):
            path.write_text(json.dumps(report))
        return wm.fold(paths)


def resumed_report(sharded):
    """Three measured corners across two dispatches at the same clock."""
    report, (original,) = batch_report(sharded=False)
    corners = report["corners"] = report["corners"][:3]
    for i, corner in enumerate(corners):
        vdd = corner["supply_v"]["vvdd"]
        samples = passing_samples(6, 4, vdd)
        if i == 0:
            samples["q0_op3"] = vdd - samples["q0_op3"]
        corner.update(status="pass", job_id="retry" if i == 2 else "first", engine_exit_code=0,
                      measurements=[{"name": k, "value": v} for k, v in samples.items()])
    ids = [c["corner_id"] for c in corners]
    # An unsharded first job reported its last corner as budget_exceeded.
    # In a fleet the lost shard returned no corner IDs.
    first = original | {"job_id": "first", "corner_ids": ids[:2] if sharded else ids}
    retry = original | {"job_id": "retry", "corner_ids": ids[2:]}
    history = [first, retry]
    if sharded:
        history.insert(1, {"job_id": "lost", "state": "failed"})
    remote = {"fleet": [retry]} if sharded else dict(retry)
    remote["run"] = {"jobs": [deepcopy(j) | {"record_status": "observed"} for j in history]}
    report["environment"]["remote"] = remote
    return report


class Generated(unittest.TestCase):
    def test_low_line_minimum_is_measured_at_the_dut(self):
        windows = wm.timing(8.0, 4.0)["windows"]
        probes = {m["name"]: m["spice"] for m in wm.margin_measures(windows)}
        for case in wm.CASES:
            low_line = "bl" if case.data == 0 else "blb"
            index = 4 * case.bit + case.col
            name = f"vmin{case.key}"
            with self.subTest(case=case.key):
                self.assertTrue(
                    probes[name].startswith(f".meas tran {name} MIN v(xdut.{low_line}{index}) FROM=")
                )

    def test_only_wordline_crossings_allow_unreached(self):
        probes = wm.committed_request(wm.deck_name("h10_l06"))["measurements"]
        policies = {m["name"]: m["on_unreached"] for m in probes if "on_unreached" in m}
        self.assertEqual(policies, {f"far{edge}{c.key}": "null" for c in wm.CASES for edge in ("rise", "fall")})

    def test_masked_write_samples_held_and_switching_dut_bits(self):
        masked = [c for c in wm.CASES if c.op == 5]
        self.assertEqual([(c.bit, c.previous, c.data) for c in masked], [(16, 1, 1), (17, 0, 1)])
        for c in masked:
            self.assertEqual(wm.OPS[5][5] >> c.bit & 1, 0)
            self.assertEqual(wm.OPS[1][4] >> c.bit & 1, c.previous)
            self.assertEqual(wm.OPS[5][4] >> c.bit & 1, c.data)

    def test_committed_inputs_are_current(self):
        with tempfile.TemporaryDirectory() as d:
            tb, req = Path(d) / "testbench", Path(d) / "requests"
            tb.mkdir()
            req.mkdir()
            pairs = [pair for pair, _ in wm.wp.variants(wm.wp.offered()).values()]
            with mock.patch.object(wm.wp, "timing", wraps=wm.wp.timing) as timing, \
                    mock.patch.object(wm.wp, "write_windows", wraps=wm.wp.write_windows) as windows, \
                    mock.patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
                written = wm.gen_all(tb, req)
            opened_paths = [call.args[0] for call in opened.call_args_list]
            for source in (bl_load.LOAD_JSON, wm.TB_DIR / wm.wp.DUT_COPY):
                with self.subTest(source=source):
                    self.assertEqual(opened_paths.count(source), 1)
            self.assertEqual([call.args for call in timing.call_args_list], pairs)
            self.assertEqual([call.args[:2] for call in windows.call_args_list], pairs)
            for path in written:
                committed = (wm.TB_DIR if path.parent == tb else wm.REQ_DIR) / path.name
                self.assertEqual(path.read_bytes(), committed.read_bytes(), path.name)

    def test_item_9_pins_the_margin_decks_and_both_includes(self):
        sim_dir = LIB.parent
        wrapper = json.loads((sim_dir / "testbenches.signoff.json").read_text())
        pinned = {member["path"] for member in wrapper["provenance"]["input"]["paths"]}
        tags = wm.wp.variants(wm.wp.offered())
        inputs = [wm.deck_name(tag) for tag in tags] + [wm.wp.DUT_COPY, wm.ROW_DUT]
        for name in inputs:
            path = (wm.TB_DIR / name).relative_to(sim_dir.parent).as_posix()
            with self.subTest(path=path):
                self.assertIn(path, pinned)

    def test_floor_trials_are_electrically_independent(self):
        """Trials may share only nodes an ideal source holds, or a supply."""
        fixture = wm.fixture(wm.timing(6.0, 4.0)["windows"])
        lines = [t for t in (x.split() for x in fixture) if t and t[0][0] in "BXR"]
        held = {t[1] for t in lines if t[0][0] == "B"} | {"0", "VDD"}
        owner: dict[str, str] = {}
        trials = set()
        for t in lines:
            m = re.fullmatch(r"(?:Rl|Rh|Xc)(\d+d[01](?:from[01])?f\d+)", t[0])
            if not m:
                continue
            trials.add(m[1])
            for node in (t[1:3] if t[0][0] == "R" else t[1:-1]):
                if node not in held:
                    self.assertEqual(owner.setdefault(node, m[1]), m[1], node)
        self.assertEqual(len(trials), len(wm.CASES) * len(wm.FLOORS))

    def test_row_carries_only_its_own_far_cell(self):
        lines = wm.fixture(wm.timing(6.0, 4.0)["windows"])
        for row in wm.wp.ROWS:
            on_far = [x.split()[0] for x in lines if f"mfar{row}" in x.split()]
            self.assertEqual(on_far, [f"Xma{row}"])

    def test_split_cell_differs_only_in_the_blb_gate(self):
        cell = "\n".join(wm.split_cell())
        self.assertIn("XMAL BL WL Q ", cell)
        self.assertIn("XMAR BLB WLB QB ", cell)

    def test_floor_and_preset_keep_physical_bit_line_and_gate_pairing(self):
        components = {}
        for line in wm.fixture(wm.timing(6.0, 4.0)["windows"]):
            fields = line.split(maxsplit=1)
            if fields and fields[0][0] in "BRX":
                components[fields[0]] = fields[1]
        for case in wm.CASES:
            key, row, d = case.key, case.row, case.data
            index = 4 * case.bit + case.col
            bl = f"xdut.bl{index}"
            blb = f"xdut.blb{index}"
            low, high = (bl, blb) if d == 0 else (blb, bl)
            self.assertIn(f"v(xma{row}.wl0__t120)*", components[f"Bwl{key}"])
            self.assertIn(f"v(mfar{row})*", components[f"Bwlb{key}"])
            self.assertIn(f"(1-v(pb))*v({high})", components[f"Bh{key}"])
            for j in range(len(wm.FLOORS)):
                trial = f"{key}f{j}"
                with self.subTest(trial=trial):
                    low_source, low_terminal, _ = components[f"Rl{trial}"].split()
                    high_source, high_terminal, _ = components[f"Rh{trial}"].split()
                    drive = f"max(v({low}), {wm.FLOORS[j]}*v(VDD))" if j else f"v({low})"
                    self.assertIn(
                        f"V='v(VDD)*v(pb) + (1-v(pb))*{drive}'",
                        components[f"Bl{trial}"],
                    )
                    self.assertEqual(components[f"Bl{trial}"].split()[0], low_source)
                    self.assertEqual(components[f"Bh{key}"].split()[0], high_source)
                    bl_terminal, blb_terminal = (
                        (low_terminal, high_terminal) if d == 0 else (high_terminal, low_terminal)
                    )
                    self.assertEqual(
                        components[f"Xc{trial}"].split(),
                        [bl_terminal, blb_terminal, f"wlc{key}", f"wlcb{key}", "VDD", "0", wm.SPLIT],
                    )
                    self.assertIn(f"v(xc{trial}.q) - v(xc{trial}.qb)", components[f"Bs{trial}"])

    def test_observers_drive_no_dut_node(self):
        for line in wm.fixture(wm.timing(6.0, 4.0)["windows"]):
            tokens = line.split()
            if not tokens or tokens[0].startswith(("*", ".")):
                continue
            # E and B sources may only read `xdut.` nodes; no element connects to one
            terminals = tokens[1:3] if tokens[0][0] in "EBVR" else tokens[1:-1]
            self.assertFalse([t for t in terminals if t.startswith("xdut.")], line)


class EnvironmentPin(unittest.TestCase):
    def test_every_generated_request_declares_the_pinned_init(self):
        want = [x for x in wm.SPICEINIT_TEXT.splitlines() if x.startswith("set ")]
        self.assertIn("set ngbehavior=hsa", want)
        for tag, (pair, labels) in wm.wp.variants(wm.wp.offered()).items():
            with self.subTest(tag=tag):
                self.assertEqual(wm.request(tag, pair, labels)["options"]["ngspice_init"], want)

    def test_local_report_requires_the_applied_init(self):
        report = local_report("h06_l04")
        fold_report(report)
        report["environment"] |= init_record(threads=4)
        fold_report(report)
        for block in (None, {"source": "none", "lines": None, "sha256": None},
                      init_record(lines=wm.INIT_LINES[1:])["ngspice_init"],
                      init_record()["ngspice_init"] | {"sha256": "sha256:" + "0" * 64}):
            report["environment"]["ngspice_init"] = block
            with self.subTest(block=block), self.assertRaisesRegex(ValueError, "ngspice_init"):
                fold_report(report)

    def test_each_batch_worker_must_record_the_applied_init(self):
        for sharded in (False, True):
            report, jobs = batch_report(sharded)
            # the client's own block must not stand in for a worker's
            report["environment"] |= init_record()
            for worker in (None, {}, init_record(lines=["set ngbehavior=ps"])):
                jobs[-1]["worker_environment"] = worker
                with self.subTest(sharded=sharded, worker=worker), \
                        self.assertRaisesRegex(ValueError, "worker_environment: missing or mismatched ngspice_init"):
                    fold_report(report)


class UnrunRows(unittest.TestCase):
    def mixed(self, code="lost_shard", message="shard lost: interrupted | SIGINT\nby operator", job=None):
        report, jobs = batch_report(sharded=True)
        lost = set(jobs[-1]["corner_ids"])
        for corner in report["corners"]:
            if corner["corner_id"] in lost:
                lose(corner, code, message)
        jobs[-1] = job
        return report, lost

    def test_lost_shard_is_open_with_its_reason_and_keeps_the_other_rows(self):
        report, lost = self.mixed()
        result = fold_report(report)
        for corner in report["corners"]:
            row = result[corner["corner_id"], "liberty"]
            self.assertEqual(row["status"], wm.OPEN)
            want = "lost_shard: shard lost" if corner["corner_id"] in lost else "klt status error"
            self.assertIn(want, row["why"])
        rows = [x for x in wm.table(result) if "lost_shard" in x]
        self.assertEqual(len(rows), len(lost))
        self.assertTrue(all("interrupted / SIGINT by operator |" in x for x in rows))

    def check_klt(self, report, expected_exit):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "report.json"
            path.write_text(json.dumps(report))
            run = subprocess.run([sys.executable, wm.__file__, "check-klt", str(path)],
                                 check=False, capture_output=True, text=True)
        self.assertEqual(run.stderr, "")
        self.assertEqual(run.returncode, expected_exit)
        return run.stdout

    def test_check_klt_prints_the_open_table(self):
        report, _ = self.mixed()
        output = self.check_klt(report, 2)
        self.assertIn("lost_shard: shard lost", output)
        self.assertIn("RESULT: PASS=0 FAIL=0 OPEN=54", output)

    def test_check_klt_grades_retained_and_retried_corners_at_their_own_workers(self):
        for sharded in (False, True):
            with self.subTest(sharded=sharded):
                report = resumed_report(sharded)
                output = self.check_klt(report, 1)
                # PASS, FAIL and OPEN rows: the CLI prints the grader's table, then the result line.
                self.assertEqual(output.splitlines()[:-1], wm.table(fold_report(report)))
                self.assertIn("| `ff/2.970V/-40C` | liberty | 6 / 4 | **FAIL**", output)
                self.assertIn("readback FAIL", output)
                self.assertIn("RESULT: PASS=2 FAIL=1 OPEN=51", output)
                # Replaying a complete checkpoint can leave only the run history.
                remote = report["environment"]["remote"]
                report["environment"]["remote"] = {"run": remote["run"]}
                self.assertEqual(self.check_klt(report, 1), output)

    def test_resume_requires_the_producing_jobs_observed_evidence(self):
        report = resumed_report(sharded=False)
        for field, value, error in (
            ("job_id", "different-job", "executing worker"),
            ("record_status", "unknown", "executing worker"),
            ("corner_ids", [], "executing worker"),
            ("worker_environment", {}, "ngspice_init"),
            ("runner_models_lib_sha256", "0" * 64, "runner_models_lib_sha256"),
            ("runner_model_library_closure", [], "runner_model_library_closure"),
        ):
            # Both jobs list the retry corner. Only its producer can vouch for it.
            for index in (0, 1):
                with self.subTest(field=field, job=index):
                    bad = deepcopy(report)
                    bad["environment"]["remote"]["run"]["jobs"][index][field] = value
                    with self.assertRaisesRegex(ValueError, error):
                        fold_report(bad)

    def test_resume_requires_unambiguous_job_ids(self):
        report = resumed_report(sharded=False)
        del report["corners"][-1]["job_id"]
        with self.assertRaisesRegex(ValueError, "executing worker"):
            fold_report(report)
        report["corners"][-1]["job_id"] = "retry"
        jobs = report["environment"]["remote"]["run"]["jobs"]
        jobs.append(deepcopy(jobs[0]))
        with self.assertRaisesRegex(ValueError, "repeated"):
            fold_report(report)

    def test_single_dispatch_checks_the_named_producer(self):
        report, (job,) = batch_report(sharded=False)
        job["job_id"] = "current"
        for corner in report["corners"]:
            corner["job_id"] = "current"
        fold_report(report)
        report["corners"][0]["job_id"] = "earlier"
        with self.assertRaisesRegex(ValueError, "job_id"):
            fold_report(report)

    def test_check_klt_keeps_a_verified_failure_beside_unmeasured_batch_rows(self):
        for code, state in (
            ("lost_shard", None),
            ("batch_launch_credentials", None),
            ("batch_job_failed", "failed"),
            ("batch_job_timeout", "timeout"),
            ("batch_poll_timeout", "running"),
            ("batch_job_interrupted", "interrupted"),
            ("pdk_stamp_mismatch", "succeeded"),
            ("pdk_stamp_not_comparable", "succeeded"),
        ):
            with self.subTest(code=code):
                job = {"job_id": "job-b", "state": state} if state else None
                report, lost = self.mixed(code, "no worker results", job)
                failed_id = "ff/2.970V/-40C"
                self.assertNotIn(failed_id, lost)
                failed = next(c for c in report["corners"] if c["corner_id"] == failed_id)
                vdd = failed["supply_v"]["vvdd"]
                samples = passing_samples(6, 4, vdd)
                samples["q0_op3"] = vdd - samples["q0_op3"]
                failed.update(status="pass", engine_exit_code=0, measurements=[
                    {"name": k, "value": v} for k, v in samples.items()
                ])
                output = self.check_klt(report, 1)
                rows = [line for line in output.splitlines() if line.startswith("| `")]
                self.assertEqual(len(rows), 54)
                self.assertTrue(any(f"`{failed_id}` | liberty | 6 / 4 | **FAIL**" in row
                                    and "readback FAIL" in row for row in rows))
                for corner_id in lost:
                    self.assertTrue(any(f"`{corner_id}` | liberty | 6 / 4 | **OPEN**" in row
                                        and f"{code}: no worker results" in row for row in rows))
                self.assertIn("RESULT: PASS=0 FAIL=1 OPEN=53", output)

    def test_a_row_with_evidence_cannot_pose_as_unrun(self):
        for evidence in ({"engine_exit_code": 0}, {"engine_killed_by_signal": 9},
                         {"measurements": [{"name": "vdd_v", "value": 3.0}]}):
            report, lost = self.mixed("batch_job_timeout", "job timed out", {"state": "timeout"})
            next(c for c in report["corners"] if c["corner_id"] in lost).update(evidence)
            with self.subTest(evidence=evidence), self.assertRaisesRegex(ValueError, "process_sections"):
                fold_report(report)

    def test_a_ran_row_without_a_worker_is_refused(self):
        report, _ = self.mixed()
        report["environment"]["remote"]["fleet"][0] = {"state": "interrupted"}
        with self.assertRaisesRegex(ValueError, "no executing worker"):
            fold_report(report)

    def test_timeout_does_not_exempt_a_job_that_returned_measurements(self):
        report, jobs = batch_report(sharded=True)
        job = jobs[0]
        job["state"] = "timeout"
        rows = [c for c in report["corners"] if c["corner_id"] in job["corner_ids"]]
        lose(rows[0], "batch_job_timeout", "no result for this corner")
        samples = passing_samples(6, 4, rows[1]["supply_v"]["vvdd"])
        rows[1].update(status="pass", engine_exit_code=0,
                       measurements=[{"name": k, "value": v} for k, v in samples.items()])
        result = fold_report(report)
        self.assertEqual(result[rows[0]["corner_id"], "liberty"]["status"], wm.OPEN)
        self.assertEqual(result[rows[1]["corner_id"], "liberty"]["status"], wm.PASS)
        del job["runner_model_library_closure"]
        with self.assertRaisesRegex(ValueError, "runner_model_library_closure"):
            fold_report(report)


class CaseRules(unittest.TestCase):
    def test_pass_headroom_is_last_floor_minus_low_line(self):
        for d in (0, 1):
            with self.subTest(data=d):
                got = grade(values(5, vmin=0.01, d=d), d)
                self.assertEqual(got["status"], wm.PASS)
                self.assertAlmostEqual(got["headroom"], wm.FLOORS[4] * VDD - 0.01)

    def test_actual_waveform_not_writing_is_fail(self):
        for d in (0, 1):
            for vmin in (0, 1.6):
                with self.subTest(data=d, vmin=vmin):
                    self.assertEqual(grade(values(0, vmin=vmin, d=d), d)["status"], wm.FAIL)

    def test_only_the_actual_waveform_writing_is_open(self):
        self.assertEqual(grade(values(1, vmin=0.001))["status"], wm.OPEN)

    def test_undershoot_alone_resolves_no_headroom(self):
        for d in (0, 1):
            with self.subTest(data=d):
                got = grade(values(1, vmin=-0.001, d=d), d)
                self.assertEqual((got["status"], got["headroom"]), (wm.OPEN, 0.0))

    def test_actual_waveform_fail_survives_an_absent_crossing(self):
        for d in (0, 1):
            with self.subTest(data=d):
                absent = {f"farrise1d{d}": None, f"farfall1d{d}": None}
                self.assertEqual(grade(values(0, d=d) | absent, d)["status"], wm.FAIL)
                self.assertEqual(grade(values(5, d=d) | absent, d)["status"], wm.OPEN)

    def test_non_monotonic_ladder_is_open(self):
        v = values(3)
        v["end1d0f6"] = -1.0
        self.assertEqual(grade(v)["status"], wm.OPEN)

    def test_unsettled_or_unpreset_cell_is_open(self):
        for name, value in (("end1d0f2", 0.1), ("pre1d0f2", -1.0), ("end1d0f2", None)):
            with self.subTest(name=name, value=value):
                self.assertEqual(grade(values(5) | {name: value})["status"], wm.OPEN)

    def test_write_one_preset_must_be_zero(self):
        self.assertEqual(grade(values(5, d=1) | {"pre1d1f0": 1.0}, 1)["status"], wm.OPEN)

    def test_pulse_outside_the_cycle_or_line_never_low_is_open(self):
        self.assertEqual(grade(values(5) | {"farfall1d0": 34e-9})["status"], wm.OPEN)
        self.assertEqual(grade(values(5, vmin=2.0))["status"], wm.OPEN)

    def test_uncollected_rows_are_open(self):
        result = wm.fold([])
        self.assertEqual(len(result), 54)
        self.assertEqual(wm.counts(result), {wm.PASS: 0, wm.FAIL: 0, wm.OPEN: 54})


def pass_report(*, corner_id=None, **changed):
    """A local report with passing samples and any changed probes at one corner."""
    report = local_report("h06_l04")
    corner = next(c for c in report["corners"] if corner_id is None or c["corner_id"] == corner_id)
    vdd = corner["supply_v"]["vvdd"]
    samples = passing_samples(6, 4, vdd) | changed
    corner.update(status="pass", engine_exit_code=0,
                  measurements=[{"name": k, "value": v} for k, v in samples.items()])
    return report, corner["corner_id"], vdd


class CreditedRows(unittest.TestCase):
    def table_row(self, report, corner_id):
        """One published row, folded from the report file as check-klt reads it."""
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            table = wm.table(fold_report(report))
        self.assertEqual(stderr.getvalue(), "")
        line, = (x for x in table if x.startswith(f"| `{corner_id}` | liberty | 6 / 4 |"))
        # verdict, headroom, limiting write, floor, DUT low-line minimum, reason
        cells = [x.strip() for x in line.split("|")[1:-1]]
        return [cells[i] for i in (3, 4, 5, 6, 7, 10)]

    def test_measured_rail_must_match_the_credited_corner(self):
        _, _, supply = pass_report()
        for vdd, verdict in ((supply + 0.0005, "**PASS**"), (supply + 0.66, "**OPEN**"),
                             (supply - 0.002, "**OPEN**")):
            with self.subTest(vdd=vdd):
                row = self.table_row(*pass_report(vdd_v=vdd)[:2])
                self.assertEqual(row[0], verdict)
                if verdict == "**OPEN**":
                    self.assertEqual(row[1], "-")
                    self.assertIn(f"{vdd} V does not match the corner supply {supply} V", row[5])

    def test_every_pass_publishes_a_positive_bound(self):
        _, _, supply = pass_report()
        top = wm.FLOORS[5] * supply  # passing_samples writes the first six floors
        for headroom, want in ((0.0004, ["**OPEN**", "-"]), (0.0012, ["**PASS**", "0.001"])):
            with self.subTest(headroom=headroom):
                row = self.table_row(*pass_report(vmin1d0=top - headroom)[:2])
                self.assertEqual(row[:3], [*want, "op 1d0"])

    def test_rail_tolerance_includes_exactly_one_millivolt_on_both_sides(self):
        corner = "ff/3.300V/25C"
        samples = passing_samples(6, 4, 3.3)
        wrong = 3.3 - samples["q0_op3"]
        for rail, verdict in ((3.299, "**FAIL**"), (3.301, "**FAIL**"),
                              (3.2989999999, "**OPEN**"), (3.3010000001, "**OPEN**")):
            with self.subTest(rail=rail):
                row = self.table_row(*pass_report(corner_id=corner, q0_op3=wrong, vdd_v=rail)[:2])
                self.assertEqual(row[0], verdict)
                if verdict == "**OPEN**":
                    self.assertIn(f"measured VDD {rail} V", row[5])

    def test_publication_never_rounds_up_to_any_millivolt_boundary(self):
        # The highest passing floor is 0.275 times 3.300 V, exactly 0.907500 V.
        for vmin, verdict, bound in ((0.9065000005, "**OPEN**", "-"),
                                     (0.9065000000, "**PASS**", "0.001"),
                                     (0.9055000005, "**PASS**", "0.001"),
                                     (0.9055000000, "**PASS**", "0.002")):
            with self.subTest(vmin=vmin):
                row = self.table_row(*pass_report(corner_id="ff/3.300V/25C", vmin1d0=vmin)[:2])
                self.assertEqual(row[:3], [verdict, bound, "op 1d0"])

    def test_fold_preserves_the_decimal_literal_in_the_report(self):
        report, corner_id, _ = pass_report(corner_id="ff/3.300V/25C", vmin1d0="minimum")
        # As a binary float this number becomes 0.9065, exactly at the cutoff.
        text = json.dumps(report).replace('"minimum"', "0.9065000000000000000000000000001")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "report.json"
            path.write_text(text)
            row = wm.fold([path])[corner_id, "liberty"]
        self.assertEqual(row["status"], wm.OPEN)
        self.assertIn("below the 1 mV publication resolution", row["why"])

    def test_grade_reuses_the_decoded_decimal_below_the_publication_resolution(self):
        report, _, _ = pass_report(corner_id="ff/3.300V/25C", vmin1d0="minimum")
        # The same literal: headroom is 1e-31 V short of 1 mV.
        text = json.dumps(report).replace('"minimum"', "0.9065000000000000000000000000001")
        corner, = (c for c in json.loads(text, parse_float=Decimal)["corners"] if c["status"] == "pass")
        decoded, = (m["value"] for m in corner["measurements"] if m["name"] == "vmin1d0")
        row = wm.grade(corner, 6, 4)
        self.assertIs(row["cases"]["1d0"]["vmin"], decoded)
        self.assertEqual(row["status"], wm.OPEN)
        self.assertIn("below the 1 mV publication resolution", row["why"])

    def test_failed_write_names_the_failing_case(self):
        report, corner_id, _ = pass_report()
        preset = {m["name"]: m["value"] for m in report["corners"][0]["measurements"]}
        finals = {f"end5d1from0f{j}": preset[f"pre5d1from0f{j}"] for j in range(len(wm.FLOORS))}
        row = self.table_row(*pass_report(**finals, vmin5d1from0=0.012)[:2])
        self.assertEqual(row[:5], ["**FAIL**", "-", "op 5d1from0", "-", "0.012"])

    def test_readback_failure_names_no_write_case(self):
        report, corner_id, supply = pass_report()
        good = {m["name"]: m["value"] for m in report["corners"][0]["measurements"]}
        row = self.table_row(*pass_report(q0_op3=supply - good["q0_op3"])[:2])
        self.assertEqual(row[:5], ["**FAIL**", "-", "-", "-", "-"])


class ReportRules(unittest.TestCase):
    def test_window_edges_in_standalone_and_folded_grades(self):
        start, end = wm.timing(6, 4)["windows"][1]
        for fall, expected in ((end - 1, wm.PASS), (end, wm.OPEN)):
            with self.subTest(fall=fall):
                report, label, _ = pass_report(farrise1d0=start / 1e9, farfall1d0=fall / 1e9)
                standalone = wm.grade(report["corners"][0], 6, 4)
                folded = fold_report(report)[label, "liberty"]
                self.assertEqual(standalone["cases"]["1d0"]["status"], expected)
                self.assertEqual(folded["cases"], standalone["cases"])

    def test_each_masked_write_slice_can_limit_or_fail_the_row(self):
        start = {i: s for i, _, s, _ in wm.wp.write_windows(8, 4)}
        samples = passing_samples(8, 4)
        for key in ("5d1from0", "5d1from1"):
            for passing, expected in ((3, wm.PASS), (0, wm.FAIL)):
                with self.subTest(case=key, passing=passing):
                    data = samples | values(passing, d=1, key=key, start=start[5])
                    row = wm.grade({"status": "pass", "supply_v": {"vvdd": VDD},
                                    "measurements": [{"name": k, "value": v} for k, v in data.items()]}, 8, 4)
                    self.assertEqual(row["status"], expected)
                    self.assertEqual(row["cases"][key]["status"], expected)
                    if expected == wm.PASS:
                        line = wm.table({("test", "liberty"): row | {"pair": (8, 4)}})[-1]
                        self.assertIn(f"| {wm.FLOORS[passing - 1] * VDD:.3f} | op {key} |", line)

    def test_fold_binds_each_corner_to_the_requested_model_sections(self):
        report = local_report("h10_l06")
        row = fold_report(report)["ss/2.970V/125C", "liberty"]
        self.assertEqual(row["why"], "klt status error")
        for field, value in (("process_sections", ["ff"]), ("process_sections", None),
                             ("process_section_lib_sha256", ["0" * 64]), ("process_section_lib_sha256", None)):
            bad = deepcopy(report)
            if value is None:
                del bad["corners"][0][field]
            else:
                bad["corners"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                fold_report(bad)

    def test_local_report_requires_child_hash_for_each_section(self):
        report = local_report("h06_l04")
        fold_report(report)
        env = report["environment"]
        groups = env.pop("model_library_closure")
        self.assertGreater(len(groups), 1)
        with self.assertRaisesRegex(ValueError, "model_library_closure"):
            fold_report(report)
        for files in ({}, {"sm141064.ngspice": MODEL_SHA}, {"sm141064.spice": "0" * 64}):
            bad = deepcopy(groups)
            bad[-1][0]["files"] = files
            env["model_library_closure"] = bad
            with self.subTest(files=files), self.assertRaisesRegex(ValueError, "model_library_closure"):
                fold_report(report)
        env["model_library_closure"] = groups[:-1]
        with self.assertRaisesRegex(ValueError, "model_library_closure"):
            fold_report(report)

    def test_passing_batch_needs_both_corner_sections_and_runner_closure(self):
        report, (job,) = batch_report(sharded=False, tag="h04_l04")
        for corner in report["corners"]:
            samples = passing_samples(4, 4, corner["supply_v"]["vvdd"])
            corner.update(status="pass", engine_exit_code=0,
                          measurements=[{"name": k, "value": v} for k, v in samples.items()])
        # The batch client's outer closure can be null even with a complete job.
        report["environment"]["model_library_closure"] = None
        report["diagnostics"] = [{"code": "batch_ngspice_init_unverified", "severity": "warning"}]
        result = fold_report(report)
        for corner in report["corners"]:
            self.assertEqual(result[corner["corner_id"], "liberty"]["status"], wm.PASS)

        job["runner_model_library_closure"] = None
        with self.assertRaisesRegex(ValueError, "runner_model_library_closure"):
            fold_report(report)
        for corner in report["corners"]:
            del corner["process_sections"], corner["process_section_lib_sha256"]
        with self.assertRaisesRegex(ValueError, "missing or mismatched process_sections"):
            fold_report(report)

    def test_batch_model_hashes_come_from_each_executing_worker(self):
        for sharded in (False, True):
            report, jobs = batch_report(sharded)
            fold_report(report)
            # A valid client capture must never cover for a worker.
            env = report["environment"]
            env["model_library_closure"] = deepcopy([g for job in jobs for g in job["runner_model_library_closure"]])
            last = jobs[-1]
            closure = last.pop("runner_model_library_closure")
            with self.subTest(sharded=sharded), self.assertRaisesRegex(ValueError, "runner_model_library_closure"):
                fold_report(report)
            last["runner_model_library_closure"] = closure
            root = closure[-1][0]
            for files in ({}, {"sm141064.spice": "0" * 64}):
                root["files"] = files
                with self.subTest(files=files), self.assertRaisesRegex(ValueError, "runner_model_library_closure"):
                    fold_report(report)
            root["files"] = {"sm141064.spice": MODEL_SHA}
            last["runner_models_lib_sha256"] = "0" * 64
            with self.subTest(sharded=sharded), self.assertRaisesRegex(ValueError, "runner_models_lib_sha256"):
                fold_report(report)

    def test_fleet_binds_each_corner_id_to_one_worker_with_its_sections(self):
        report, jobs = batch_report(sharded=True)
        first, second = jobs[:2]
        first["corner_ids"], second["corner_ids"] = second["corner_ids"], first["corner_ids"]
        with self.assertRaisesRegex(ValueError, "runner_model_library_closure"):
            fold_report(report)
        first["corner_ids"], second["corner_ids"] = second["corner_ids"], first["corner_ids"]
        first["corner_ids"].append(first["corner_ids"][0])
        with self.assertRaisesRegex(ValueError, "repeated"):
            fold_report(report)
        first["corner_ids"].pop()
        jobs.pop()
        with self.assertRaisesRegex(ValueError, "no executing worker"):
            fold_report(report)

    def test_partial_report_can_verify_its_returned_corners(self):
        report = local_report("h06_l04")
        report["corners"] = report["corners"][:1]
        result = fold_report(report)
        self.assertIn("klt status error", [row["why"] for row in result.values()])
        self.assertIn("not collected", [row["why"] for row in result.values()])

    def test_unreached_crossings_do_not_hide_a_wrong_word(self):
        data = passing_samples(8, 4)
        missing = {"farrise2d0", "farfall2d0", "farrise2d1", "farfall2d1"}
        self.assertTrue(missing <= data.keys())
        probes = {k: {"name": k, "value": v, "status": "pass"} for k, v in data.items()}
        for name in missing:
            probes[name].update(value=None, status="not_reached")
        corner = {"status": "pass", "engine_exit_code": 0, "engine_killed_by_signal": None,
                  "supply_v": {"vvdd": VDD}, "measurements": list(probes.values())}
        self.assertEqual(wm.grade(corner, 8, 4)["status"], wm.OPEN)
        probes["q0_op3"]["value"] = VDD - data["q0_op3"]
        self.assertEqual(wm.grade(corner, 8, 4)["status"], wm.FAIL)
        for evidence in ({"engine_exit_code": None}, {"engine_exit_code": 1}, {"engine_killed_by_signal": 9}):
            with self.subTest(evidence=evidence):
                self.assertEqual(wm.grade(corner | evidence, 8, 4)["status"], wm.OPEN)
        # Every missing crossing needs its own unique, explicit null before
        # the wrong word can count as a proven failure.
        name = "farrise2d0"
        others = [probe for k, probe in probes.items() if k != name]
        for rows in (
            [],
            [{"name": name, "value": None}],
            [{"name": name, "status": "not_reached"}],
            [probes[name] | {"value": "invalid"}],
            [probes[name], probes[name]],
        ):
            with self.subTest(rows=rows):
                result = wm.grade(corner | {"measurements": others + rows}, 8, 4)
                self.assertEqual((result["status"], result["why"]), (wm.OPEN, "unexplained missing wordline crossing"))

        for name in missing:
            probes[name]["status"] = "error"
        corner["status"] = "error"
        errors = [{"severity": "error", "code": "measurement",
                   "message": f"measurement '{name}' produced no value -- ngspice reported: out of interval --"}
                  for name in sorted(missing)]
        for diagnostics in ([], errors[:1], errors):
            with self.subTest(diagnostics=len(diagnostics)):
                self.assertEqual(wm.grade(corner | {"diagnostics": diagnostics}, 8, 4)["status"], wm.OPEN)

    def test_request_identity_matches_klt(self):
        """Request and digest from a `klt sim` report (0.10.17.dev469)."""
        req = {"netlist": "t.spice", "engine": "ngspice",
               "corners": {"supply_v": {"vvdd": [1.0]}, "temperature_c": [25]},
               "analysis": {"kind": "tran", "args": "0.1n 10n"},
               "measurements": [
                   {"name": "ok", "unit": "V", "spice": ".meas tran ok FIND v(a) AT=5n"},
                   {"name": "farrise", "unit": "s",
                    "spice": ".meas tran farrise WHEN v(a)=2 RISE=1 FROM=0n TO=10n"}]}
        self.assertEqual(wm.request_identity(req),
                         "sha256:c8953ee18c30565760e15592f6da961d17d08f05bf47c4fd12ee49c78988d244")

    def test_fold_refuses_a_measurement_moved_to_another_node(self):
        report = local_report("h10_l06")
        redirected = wm.committed_request(report["netlist"]["path"])
        meas = {m["name"]: m for m in redirected["measurements"]}
        key = wm.CASES[0].key
        moved = meas[f"end{key}f1"]["spice"].replace(f"v(s{key}f1)", f"v(s{key}f0)")
        self.assertNotEqual(moved, meas[f"end{key}f1"]["spice"])
        meas[f"end{key}f1"]["spice"] = moved
        for identity in (wm.request_identity(redirected), None):
            report["environment"]["request_identity"] = identity
            with self.subTest(identity=identity), self.assertRaisesRegex(ValueError, "request_identity"):
                fold_report(report)

    def test_published_headroom_is_rounded_down(self):
        case = {"status": wm.PASS, "headroom": 1.633772044, "floor": 0.55, "vmin": 0.0, "width": 1.0, "peak": 3.0}
        row = {"pair": (10, 6), "status": wm.PASS, "why": "", "cases": {"1d0": case}}
        lines = wm.table({("test", "liberty"): row})
        self.assertIn("| Source-side low-line headroom >= (V) |", lines[0])
        self.assertIn("| DUT low-line minimum (V) |", lines[0])
        self.assertIn("| 1.633 |", lines[-1])

    def test_fold_requires_pinned_model_and_extracted_row(self):
        report = local_report("h08_l04")
        report["corners"] = []
        self.assertEqual(wm.counts(fold_report(report))[wm.OPEN], 54)
        for field in ({}, {"models_lib_sha256": "0" * 64}):
            bad = deepcopy(report)
            del bad["environment"]["models_lib_sha256"]
            bad["environment"].update(field)
            with self.subTest(model=field), self.assertRaisesRegex(ValueError, "environment.models_lib_sha256"):
                fold_report(bad)
        report["environment"]["netlist_closure"].pop()
        with self.assertRaisesRegex(ValueError, wm.ROW_DUT):
            fold_report(report)

    def variant_reports(self):
        reports = [local_report(tag) for tag in wm.wp.variants(wm.wp.offered())]
        self.assertGreater(len(reports), 1)
        for report in reports:
            report["corners"] = []
        return reports

    def test_fold_refuses_a_repeated_or_foreign_report_by_its_path(self):
        first, second = self.variant_reports()[:2]
        with self.assertRaisesRegex(ValueError, r"report2\.json: not a write-margin variant, or repeated"):
            fold_report(first, second, first)
        second["netlist"]["path"] = second["netlist"]["path"].replace("wrmargin", "wrpulse")
        with self.assertRaisesRegex(ValueError, r"report1\.json: not a write-margin variant, or repeated"):
            fold_report(first, second)

    def test_fold_reads_each_shared_include_once_and_each_body_once(self):
        reports = self.variant_reports()
        with mock.patch.object(Path, "read_bytes", autospec=True, side_effect=Path.read_bytes) as reads:
            fold_report(*reports)
        read = [c.args[0] for c in reads.call_args_list if c.args[0].parent == wm.TB_DIR]
        bodies = [wm.TB_DIR / r["netlist"]["path"] for r in reports]
        self.assertCountEqual(read, [wm.TB_DIR / wm.wp.DUT_COPY, wm.TB_DIR / wm.ROW_DUT, *bodies])

    def test_fold_skips_full_report_digest_by_default(self):
        raw = json.dumps(local_report("h06_l04")).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_bytes(raw)
            with mock.patch.object(wm.hashlib, "sha256", wraps=sha256) as digest:
                wm.fold([path])
            self.assertEqual(digest.call_args_list.count(mock.call(raw)), 0)

    def test_fold_checks_each_include_entry_of_a_late_report(self):
        reports = self.variant_reports()
        for name in (wm.wp.DUT_COPY, wm.ROW_DUT):
            for fault in ("missing", "duplicate", "wrong"):
                bad = deepcopy(reports)
                closure = bad[-1]["environment"]["netlist_closure"]
                entry, = [e for e in closure if e["path"] == name]
                if fault == "missing":
                    closure.remove(entry)
                elif fault == "duplicate":
                    closure.append(dict(entry))
                else:
                    entry["sha256"] = "0" * 64
                error = f"{bad[-1]['netlist']['path']}: missing, ambiguous or mismatched " \
                        f"netlist closure entry for {name}"
                with self.subTest(include=name, fault=fault), self.assertRaisesRegex(ValueError, re.escape(error)):
                    fold_report(*bad)

    def test_fold_rejects_extra_closure_entries_after_caching_includes(self):
        reports = self.variant_reports()
        closure = reports[-1]["environment"]["netlist_closure"]
        closure.append({"path": "unrequested.spice", "sha256": closure[0]["sha256"]})
        with self.assertRaisesRegex(ValueError, "unexpected netlist closure entries"):
            fold_report(*reports)

    def test_include_digests_do_not_outlive_one_fold(self):
        reports = self.variant_reports()
        for name in (wm.wp.DUT_COPY, wm.ROW_DUT):
            with self.subTest(include=name), tempfile.TemporaryDirectory() as d:
                bench = shutil.copytree(wm.TB_DIR, Path(d) / "testbench")
                with mock.patch.object(wm, "TB_DIR", bench), mock.patch.object(wm.wp, "TB_DIR", bench):
                    fold_report(*reports)
                    (bench / name).write_bytes(b"* revised test include\n")
                    with self.assertRaisesRegex(ValueError, f"closure entry for {re.escape(name)}"):
                        fold_report(*reports)


if __name__ == "__main__":
    unittest.main()
