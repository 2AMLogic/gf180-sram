#!/usr/bin/env python3
"""Offline contract tests for sim/wordline-rc/farcell.py (issue #848).

No ngspice, no PDK, no fleet. The reports and unit directories below are
hand-built STUBS that exercise the generator and the reducer's contract (the
15 ohm/sq scaling, the ported row, the per-corner pulse, fail-closed coverage,
open results); nothing here is physical evidence and no stub result may be
quoted as a measurement. The one read of committed evidence is a drift test:
`gen --check` must accept the committed row and testbench.

Run: python3 sim/lib/test_farcell.py   (or via `npm run test`)
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "wordline-rc"))

import deck_adapter as da  # noqa: E402
import farcell as fc  # noqa: E402
from corner_matrix import corner_ids  # noqa: E402
from checks import check, run  # noqa: E402

REPO = fc.REPO_ROOT


def _cli(*argv):
    p = subprocess.run(
        [sys.executable, "-X", "utf8", str(REPO / "sim/wordline-rc/farcell.py"), *map(str, argv)],
        capture_output=True, text=True,
    )
    return p.returncode, p.stdout, p.stderr


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


def test_operating_widths():
    widths = fc.operating_widths()
    check("widths cover the 27 corners", set(widths) == set(corner_ids()), sorted(widths))
    check("floor pulse is 2n", fc.FLOOR_PULSE == "2n", fc.FLOOR_PULSE)
    check("fastest corner", widths["ff_-40c_3.63v"] == "2.46n", widths["ff_-40c_3.63v"])
    check("slowest corner", widths["ss_125c_2.97v"] == "5.84n", widths["ss_125c_2.97v"])
    for cid, text in widths.items():
        check(f"width parses as ns {cid}", re.fullmatch(r"[0-9.]+n", text), text)
    text = (REPO / fc.MACRO_SMOKE_RECORD).read_text(encoding="utf-8")
    rows = fc.SMOKE_ROW.findall(text)
    check("the record has 27 result rows", len(rows) == 27, len(rows))
    # A record missing a corner, or with an unparseable width, is refused.
    dropped = re.sub(r"^\s*- \*\*ss/2\.970V/125C\*\*:.*\n", "", text, flags=re.M)
    try:
        fc.parse_operating_widths(dropped)
        check("missing corner refused", False, "parsed")
    except ValueError as exc:
        check("missing corner refused", "missing ['ss_125c_2.97v']" in str(exc), str(exc))
    broken = text.replace("wr_wl_en_width = 5.84e-09", "wr_wl_en_width = ?")
    try:
        fc.parse_operating_widths(broken)
        check("unparseable width refused", False, "parsed")
    except ValueError as exc:
        check("unparseable width refused", "wr_wl_en_width" in str(exc), str(exc))


def test_compose_dut():
    extracted = (REPO / fc.EXTRACTED_DUT).read_text(encoding="utf-8")
    dut = fc.compose_dut(extracted)
    r0 = [float(x) for x in re.findall(r"^RWL0_seg\d+ \S+ \S+ (\S+)$", extracted, re.M)]
    r1 = [float(x) for x in re.findall(r"^RWL0_seg\d+ \S+ \S+ (\S+)$", dut, re.M)]
    check("segment count kept", len(r0) == len(r1) == 127, (len(r0), len(r1)))
    check("every segment x 15000/7300", all(abs(b / a - fc.RSCALE) < 1e-8 for a, b in zip(r0, r1, strict=True)))
    check("scale is the PDK ratio", abs(fc.RSCALE - 15000 / 7300) < 1e-12, fc.RSCALE)
    check("total resistance", abs(sum(r1) - 22581.051351) < 1e-5, sum(r1))
    check("far end exposed as a port", any(l.endswith("VDD VSS WL0 WL0__t0 WL0__t19") for l in dut.splitlines()))
    check("header names the scaling", "15000/7300" in dut and "15 ohm/sq" in dut)
    body = dut.split("* extracted by klt extract", 1)[1]
    base = extracted.split("* extracted by klt extract", 1)[1]
    diff = [(a, b) for a, b in zip(base.splitlines(), body.splitlines(), strict=True) if a != b]
    check("only the scaled segments and the port line differ",
          all(a.startswith("RWL0_seg") and b.startswith("RWL0_seg") or a.startswith("+") for a, b in diff),
          diff[:3])
    check("the port line is the one non-segment edit",
          sum(1 for a, b in diff if a.startswith("+")) == 1)
    for bad in ("* nothing here\n", extracted.replace("RWL0_seg0 WL0__t0 WL0__t1", "RWL0_seg0 X WL0__t1"),
                extracted.replace("+ BLB7 BLB8 BLB9 VDD VSS WL0", "+ BLB7 BLB8 BLB9 VDD VSS WL9")):
        try:
            fc.compose_dut(bad)
            check("malformed row refused", False, bad[:30])
        except ValueError:
            check("malformed row refused", True)


def test_ladder_instances():
    dut = fc.compose_dut((REPO / fc.EXTRACTED_DUT).read_text(encoding="utf-8"))
    xa, xb = fc.ladder_instances(dut)
    pins, pad, far = fc.dut_pins_and_far(dut)
    for line, label, far_net in ((xa, "A", "WL"), (xb, "B", "wl_far_b")):
        toks = line.split()
        check(f"X{label} name", toks[0] == f"X{label}" and toks[-1] == "wl_row_64")
        conn = toks[1:-1]
        check(f"X{label} pin count", len(conn) == len(pins), (len(conn), len(pins)))
        by_pin = dict(zip(pins, conn, strict=True))
        check(f"X{label} bit lines at VDD", all(v == "VDD" for p, v in by_pin.items() if p.startswith("BL")))
        check(f"X{label} VSS on ground", by_pin["VSS"] == "0")
        check(f"X{label} mid-chain pin undriven", by_pin["WL0"] == f"mid_{label}")
        check(f"X{label} pad end on the driver", by_pin[pad] == "wl_pad")
        check(f"X{label} far end", by_pin[far] == far_net, by_pin[far])
        check(f"X{label} VDD", by_pin["VDD"] == "VDD")


def test_compose_testbench():
    dut = fc.compose_dut((REPO / fc.EXTRACTED_DUT).read_text(encoding="utf-8"))
    tb = fc.compose_testbench(dut)
    first_include = next(l for l in tb.splitlines() if l.startswith(".include"))
    check("corner.inc first", first_include == ".include './corner.inc'", first_include)
    for rel in ("design/netlist/rowdrv.spice", fc.R15_DUT, "design/netlist/bitcell_6t.spice"):
        check(f"includes {rel} through the token", f".include '@@REPO_ROOT@@/{rel}'" in tb)
    check("no absolute include", not re.search(r"^\.include '/", tb, re.M))
    check("no .. include", "'../" not in tb)
    check("WPULSE drives both pulses", tb.count("{1n+WPULSE}") == 1 and tb.count("{10n+WPULSE}") == 1
          and tb.count("{1.1n+WPULSE}") == 1 and tb.count("{10.1n+WPULSE}") == 1)
    check("VWRITE param", ".param VWRITE=0" in tb)
    check("bisection intact", tb.count("alterparam VWRITE") == 3 and "dowhile iter < wtv_bits" in tb
          and "if q_mid <= (vddc_ctl/2)" in tb)
    check("vectors pre-created before the first tran",
          tb.index("let wtv_fail") < tb.index("tran 0.02n 22n"))
    check("the 14-bit search", "let wtv_bits = 14" in tb and "vddc_ctl/16384" in tb)
    check("preset probe at the trial start", "meas tran q_preset find v(Q) at=10n" in tb)
    check("RESULT keys", all(f"echo RESULT: {key} = " in tb for key in fc.RESULT_KEYS))
    check("RESULT-ERROR path", "echo RESULT-ERROR: write_trip_voltage" in tb)
    # the bisection block is tb_write_margin.spice's, byte for byte
    ratified = (REPO / "sim/write-margin/testbench/tb_write_margin.spice").read_text(encoding="utf-8")
    def block(text):
        start = text.index("alterparam VWRITE = 0\nreset")
        end = text.index(".endc")
        body = re.sub(r"tran 0\.02n \d+n", "tran", text[start:end])
        return [l for l in body.splitlines() if l.strip() and not l.strip().startswith("*")]
    check("bisection and endpoint checks are the ratified bench's, line for line",
          block(tb) == block(ratified), (block(tb), block(ratified)))
    composed = da.compose_deck(tb)
    check("composed deck has no token", "@@REPO_ROOT@@" not in composed)
    check("composed includes are unit-relative", ".include './design/netlist/rowdrv.spice'" in composed)


def test_gen_check_is_a_drift_test():
    files = fc.generated_files()
    check("gen owns the row and the testbench", set(files) == {fc.R15_DUT, fc.TESTBENCH}, sorted(files))
    rc, out, err = _cli("gen", "--check")
    check("committed inputs match gen", rc == 0, err or out)
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for rel in (fc.EXTRACTED_DUT,):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text((REPO / rel).read_text(encoding="utf-8"))
        rc, out, _ = _cli("gen", "--repo-root", root)
        check("gen writes into a fresh tree", rc == 0 and (root / fc.TESTBENCH).is_file(), out)
        rc, out, _ = _cli("gen", "--check", "--repo-root", root)
        check("gen --check accepts what gen wrote", rc == 0, out)
        (root / fc.R15_DUT).write_text((root / fc.R15_DUT).read_text() + "* drift\n")
        rc, out, err = _cli("gen", "--check", "--repo-root", root)
        check("gen --check refuses a drifted row", rc == 1 and "STALE" in err, err)


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------


def test_build_stages_pulse_per_corner():
    expected_widths = fc.operating_widths()
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for variant in ("floor", "oper"):
            req = fc.build_request(variant, td, repo_root=REPO)
            meta = req["x_gf180_sram_adapter"]
            check(f"{variant}: 27 decks", len(req["decks"]) == 27 and meta["full_grid"] is True)
            check(f"{variant}: ids are variant_corner", [d["id"] for d in req["decks"]] ==
                  [f"{variant}_{c}" for c in corner_ids()])
            check(f"{variant}: one composed deck", meta["composed_deck_sha256"] ==
                  _sha(da.compose_deck((REPO / fc.TESTBENCH).read_text()).encode()))
            check(f"{variant}: timeout carried", all(d["timeout_s"] == 900 for d in req["decks"])
                  and req["options"]["timeout_s"] == 900)
            check(f"{variant}: the staged DUTs are pinned",
                  {s["path"] for s in meta["staged_inputs"]} == set(fc.STAGED))
            for unit in meta["units"]:
                inc = (Path(td) / "units" / unit["id"] / "corner.inc").read_text()
                want = fc.FLOOR_PULSE if variant == "floor" else expected_widths[unit["corner_id"]]
                check(f"{variant}: WPULSE line {unit['corner_id']}",
                      inc.endswith(f".param WPULSE={want}\n"), inc[-40:])
                check(f"{variant}: corner.inc pinned {unit['corner_id']}",
                      _sha(inc.encode()) == unit["corner_inc_sha256"])
                check(f"{variant}: corner.inc is the launcher's plus one line",
                      inc.startswith("* Generated by sim/lib/run_corner_sweep.sh") and ".param VDDC=" in inc)
            check(f"{variant}: deck resolves from the stage dir",
                  (Path(td) / req["decks"][0]["deck"]).is_file())
        bounded = fc.build_request("floor", td / "b", repo_root=REPO, corner_specs=["ss:125:2.97"])
        check("bounded build", len(bounded["decks"]) == 1
              and bounded["x_gf180_sram_adapter"]["full_grid"] is False
              and bounded["decks"][0]["id"] == "floor_ss_125c_2.97v")
        ideal = fc.build_request("ideal", td / "i", repo_root=REPO)
        check("ideal is the ratified adapter request",
              ideal["x_gf180_sram_adapter"]["family"] == "write-margin"
              and [d["id"] for d in ideal["decks"]] == corner_ids()
              and "campaign" not in ideal["x_gf180_sram_adapter"])
        for unit in ideal["decks"]:
            inc = (td / "i" / unit["deck"]).with_name("corner.inc")
            check(f"ideal: reducer matches staged corner.inc for {unit['id']}",
                  fc.expected_corner_inc(unit["id"]).encode() == inc.read_bytes())
        committed = json.loads((REPO / fc.EXP_DIR / "requests" / "ideal_control.json").read_text())
        check("ideal control builds the deck of record, not the live testbench (#950)",
              ideal["x_gf180_sram_adapter"]["composed_deck_sha256"]
              == committed["x_gf180_sram_adapter"]["composed_deck_sha256"],
              (ideal["x_gf180_sram_adapter"]["composed_deck_sha256"],
               committed["x_gf180_sram_adapter"]["composed_deck_sha256"]))
        check("ideal control names and pins the frozen deck",
              ideal["x_gf180_sram_adapter"]["testbench"] == fc.IDEAL_SNAPSHOT
              and ideal["x_gf180_sram_adapter"]["testbench_sha256"] == _sha((REPO / fc.IDEAL_SNAPSHOT).read_bytes()))
        deck = (Path(td) / "i" / ideal["decks"][0]["deck"]).read_bytes()
        check("ideal control stages the frozen deck bytes",
              _sha(deck) == committed["x_gf180_sram_adapter"]["composed_deck_sha256"]
              and (Path(td) / "i" / ideal["decks"][0]["deck"]).parent.joinpath("design/netlist/bitcell_6t.spice").is_file())
        live = da.compose_deck((REPO / "sim/write-margin/testbench/tb_write_margin.spice").read_text(encoding="utf-8"))
        check("the live testbench has moved on (#950 ties VSS), which is why the control is frozen",
              _sha(live.encode("utf-8")) != committed["x_gf180_sram_adapter"]["composed_deck_sha256"])


# --------------------------------------------------------------------------
# Reduce
# --------------------------------------------------------------------------


def _unit_dir(root: Path, uid: str, inc_text: str, log: str):
    d = root / uid
    d.mkdir(parents=True)
    (d / "corner.inc").write_text(inc_text)
    (d / ".spiceinit").write_text(da.SPICEINIT_TEXT)
    for rel in fc.STAGED:
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((REPO / rel).read_bytes())
    (d / "stdout.bin").write_text(log)
    (d / "stderr.bin").write_text("")


GOOD_LOG = (
    "RESULT: q_preset_v = 2.97\nRESULT: qb_preset_v = -0.068\nRESULT: drv_rise50_s = 2.2e-10\n"
    "RESULT: far_rise50_s = 9.2e-10\nRESULT: far_fall50_s = 2.7e-09\nRESULT: far_rise90_s = \n"
    "RESULT: far_fall90_s = \nRESULT: far_peak_v = 2.64\nRESULT: write_trip_voltage_v = 1.53\n"
    "RESULT: write_vdd_v = 2.97\n"
)


def _stub_pair(td: Path, variant: str, cids, logs=None):
    """(request, outdir) with one recorded unit per corner, all inputs as staged."""
    req = fc.build_request(variant, td / f"{variant}-stage", repo_root=REPO,
                           corner_specs=[f"{c.split('_')[0]}:{c.split('_')[1][:-1]}:{c.split('_')[2][:-1]}" for c in cids])
    out = td / f"{variant}-out"
    meta = req["x_gf180_sram_adapter"]
    if variant == "ideal":
        units = req["decks"]
    else:
        units = meta["units"]
    for u in units:
        uid = u["id"]
        if variant == "ideal":
            cid = uid
            inc = fc.expected_corner_inc(cid)
        else:
            cid = u["corner_id"]
            inc = da.compose_corner_inc(u["process"], u["temp"], u["vdd"], f"$PDK_ROOT/{da.DESIGN_INC_REL}",
                                        f"$PDK_ROOT/{da.MODEL_REL}") + f".param WPULSE={u['pulse']}\n"
        _unit_dir(out, uid, inc, (logs or {}).get(uid, GOOD_LOG))
    return req, out


def _report(req):
    units = []
    for d in req["decks"]:
        uid = d["id"]
        unit = {"id": uid, "status": "pass", "exit_code": 0, "timed_out": False, "duration_s": 1.0,
                "deck_sha256": req["x_gf180_sram_adapter"]["composed_deck_sha256"],
                "stdout": f"{uid}/stdout.bin", "stderr": f"{uid}/stderr.bin", "outputs": [], "missing_outputs": []}
        units.append(unit)
    return {"mode": "decks", "status": "pass", "unit_count": len(units),
            "passed": len(units), "errored": 0, "timed_out": 0, "units": units,
            "outdir": {"path": None, "scope": "external"}, "environment": {"engine": "ngspice", "engine_version": "47",
            "klt_version": "x", "max_workers": 2, "remote": {"job_id": "klt-sim-stub", "instance_type": "stub",
            "runner_klt_version": "0"}}}


def test_expected_corner_inc_refuses_unratified_ids():
    for cid in ("tt_30c_3.30v", "tt_25c_3.3v", "tt_25c_3.30v\n"):
        try:
            fc.expected_corner_inc(cid)
        except ValueError as exc:
            check("unratified corner named in error", str(exc) == f"not a corner id: {cid!r}", str(exc))
        else:
            check("unratified corner refused", False, repr(cid))


def test_reduce_recorded_and_graded():
    cids = ["ss_125c_2.97v", "ff_-40c_3.63v"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        req, out = _stub_pair(td, "floor", cids)
        report = _report(req)
        unit = report["units"][0]
        (out / unit["id"]).rename(out / "worker")
        unit.update(stdout="worker/stdout.bin", stderr="worker/stderr.bin")
        with patch.object(da, "unit_stream_relpath", wraps=da.unit_stream_relpath) as resolve:
            r = fc.reduce_variant("floor", req, report, out)
        check("resolve each unit's streams once", resolve.call_args_list == [
            call(u, u["id"], stream, base=out) for u in report["units"] for stream in ("stdout", "stderr")
        ])
        check("coverage clean", r["coverage_errors"] == [] and r["infra_failures"] == [], r["coverage_errors"])
        check("every unit recorded", all(u["status"] == "recorded" for u in r["units"].values()))
        u = r["units"]["floor_ss_125c_2.97v"]
        check("values parsed", u["values"]["write_trip_voltage_v"] == 1.53 and u["values"]["far_peak_v"] == 2.64)
        check("unreached levels are absent, never borrowed",
              "far_rise90_s" not in u["values"] and "far_fall90_s" not in u["values"])
        check("pulse carried", u["pulse"] == "2n")
        check("grade PASS", fc.grade_floor(u) == "PASS")
        u["values"]["write_trip_voltage_v"] = -0.0001
        check("grade FAIL on a non-positive WTV", fc.grade_floor(u) == "FAIL")
        u["status"] = "open"
        check("grade OPEN", fc.grade_floor(u) == "OPEN")


def test_reduce_fails_closed():
    cid = "ss_125c_2.97v"
    uid = f"floor_{cid}"
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        req, out = _stub_pair(td, "floor", [cid])
        rep = _report(req)
        good = fc.reduce_variant("floor", req, copy.deepcopy(rep), out)
        check("stub baseline recorded", good["units"][uid]["status"] == "recorded", good["units"][uid])

        r = copy.deepcopy(rep)
        r["units"][0]["stderr"] = "../stderr.bin"
        with patch.object(Path, "read_bytes", side_effect=AssertionError("read before stream validation")):
            try:
                fc.reduce_variant("floor", req, r, out)
            except ValueError as exc:
                check("escaping stderr identified", uid in str(exc) and "../stderr.bin" in str(exc), str(exc))
            else:
                check("escaping stderr refused", False)

        r = copy.deepcopy(rep); r["units"] = []
        g = fc.reduce_variant("floor", req, r, out)
        check("missing unit is a coverage error", any("missing units" in e for e in g["coverage_errors"])
              and g["units"][uid]["status"] == "open")
        r = copy.deepcopy(rep); r["units"][0]["deck_sha256"] = "0" * 64
        g = fc.reduce_variant("floor", req, r, out)
        check("deck drift is a coverage error", any("deck bytes differ" in e for e in g["coverage_errors"]))
        r = copy.deepcopy(rep); r["units"][0]["deck_sha256"] = None
        g = fc.reduce_variant("floor", req, r, out)
        check("unreported deck hash is a coverage error", any("deck_sha256 not reported" in e for e in g["coverage_errors"]))
        r = copy.deepcopy(rep); r["status"] = "error"
        g = fc.reduce_variant("floor", req, r, out)
        check("report status error", any("status 'error'" in e for e in g["coverage_errors"]))
        r = copy.deepcopy(rep); r["mode"] = "corners"
        g = fc.reduce_variant("floor", req, r, out)
        check("not a deck report", any("not a deck-list report" in e for e in g["coverage_errors"]))
        r = copy.deepcopy(rep); r["units"][0]["status"] = "timeout"; r["units"][0]["timed_out"] = True
        g = fc.reduce_variant("floor", req, r, out)
        check("timeout is open, never a result", g["units"][uid]["status"] == "open"
              and g["units"][uid]["values"] == {} and g["infra_failures"])
        check("an engine-level reason stands alone, with no klt unit status beside it",
              g["units"][uid]["errors"] == ["engine timed out"], g["units"][uid]["errors"])
        r = copy.deepcopy(rep); r["units"][0]["exit_code"] = 1
        g = fc.reduce_variant("floor", req, r, out)
        check("engine exit is open", g["units"][uid]["status"] == "open")
        wrong_req = fc.build_request("oper", td / "oper-stage", repo_root=REPO,
                                     corner_specs=["ss:125:2.97"])
        g = fc.reduce_variant("floor", wrong_req, rep, out)
        check("request of another variant refused", any("not a farcell-write-margin request" in e for e in g["coverage_errors"]))
        no_pin = copy.deepcopy(req); del no_pin["x_gf180_sram_adapter"]["composed_deck_sha256"]
        g = fc.reduce_variant("floor", no_pin, rep, out)
        check("request without a deck pin refused", any("no x_gf180_sram_adapter.composed_deck_sha256" in e for e in g["coverage_errors"]))

        counter = [0]

        def relaunch(log=None, inc=None, spiceinit=None, mutate=None):
            counter[0] += 1
            sub = td / f"re-{counter[0]}"
            sub.mkdir()
            req2, out2 = _stub_pair(sub, "floor", [cid], logs={uid: log} if log else None)
            if inc is not None:
                (out2 / uid / "corner.inc").write_text(inc)
            if spiceinit is not None:
                (out2 / uid / ".spiceinit").write_text(spiceinit)
            if mutate:
                mutate(out2 / uid)
            return fc.reduce_variant("floor", req2, _report(req2), out2)

        relush = relaunch(log=GOOD_LOG.replace("write_trip_voltage_v = 1.53", "write_trip_voltage_v = -0.000181"))
        check("negative resolution sentinel recorded and graded FAIL",
              relush["units"][uid]["status"] == "recorded" and fc.grade_floor(relush["units"][uid]) == "FAIL")
        errors = ["RESULT-ERROR: write_trip_voltage -- write succeeded even with no bit-line differential",
                  "RESULT-ERROR: second diagnostic"]
        g = relaunch(log=GOOD_LOG + f"{errors[0]}  \n{errors[1]}\t\n")
        check("RESULT-ERROR is open even with numeric results", g["units"][uid]["status"] == "open")
        check("far-cell strips diagnostics in both unit and infrastructure errors",
              g["units"][uid]["errors"] == errors
              and g["infra_failures"] == [{"id": uid, "reason": e} for e in errors], repr(g["units"][uid]))
        g = relaunch(log=GOOD_LOG.replace("RESULT: write_trip_voltage_v = 1.53\n", ""))
        check("missing RESULT is open", g["units"][uid]["status"] == "open"
              and any("missing RESULT" in e for e in g["units"][uid]["errors"]))
        g = relaunch(log=GOOD_LOG.replace("q_preset_v = 2.97", "q_preset_v = 0.2"))
        check("a preset that did not take is open", g["units"][uid]["status"] == "open"
              and any("preset did not leave" in e for e in g["units"][uid]["errors"]))
        g = relaunch(log=GOOD_LOG.replace("q_preset_v = 2.97", "q_preset_v = 0.2").replace(
            "write_trip_voltage_v = 1.53", "write_trip_voltage_v = 1.9"))
        check("a trivially-flipped cell is not a bigger margin", g["units"][uid]["status"] == "open")
        with patch.object(da, "_read_log", side_effect=AssertionError("log read with mismatched inputs")):
            g = relaunch(inc=(out / uid / "corner.inc").read_text().replace("WPULSE=2n", "WPULSE=5n"))
        check("corner.inc not the request's is a coverage error", g["units"][uid]["status"] == "open"
              and any("executed inputs do not match" in e for e in g["coverage_errors"]))
        g = relaunch(spiceinit="set ngbehavior=hsa\n")
        check("a different .spiceinit is refused", any("differs from the request" in e for e in g["units"][uid]["errors"]))
        g = relaunch(mutate=lambda d: (d / fc.R15_DUT).write_text("* swapped\n"))
        check("a swapped DUT is refused", any(fc.R15_DUT in e for e in g["units"][uid]["errors"]))

        # the executing host expands $PDK_ROOT in corner.inc; that one rewrite is undone
        sub = td / "re-expanded"; sub.mkdir()
        req2, out2 = _stub_pair(sub, "floor", [cid])
        p = out2 / uid / "corner.inc"
        p.write_text(re.sub(r"'\$PDK_ROOT/", "'/opt/pdk/", p.read_text()))
        g = fc.reduce_variant("floor", req2, _report(req2), out2)
        check("expanded $PDK_ROOT accepted", g["units"][uid]["status"] == "recorded", g["units"][uid]["errors"])

        # a worker that prepends the thread pin: accepted when the launch record says so, refused otherwise
        sub = td / "re-threadpin"; sub.mkdir()
        req2, out2 = _stub_pair(sub, "floor", [cid])
        p = out2 / uid / ".spiceinit"
        p.write_text("set num_threads=1\n" + da.SPICEINIT_TEXT)
        rep2 = _report(req2)
        g = fc.reduce_variant("floor", req2, rep2, out2)
        check("thread pin without a launch record refused", g["units"][uid]["status"] == "open"
              and any(".spiceinit differs from" in e for e in g["units"][uid]["errors"]), g["units"][uid]["errors"])
        rep2["environment"]["ngspice_init"] = {"source": "thread_pin", "lines": ["set num_threads=1"],
                                              "sha256": "sha256:" + _sha(b"set num_threads=1\n")}
        rep2["environment"]["threads_per_worker"] = 1
        g = fc.reduce_variant("floor", req2, rep2, out2)
        check("thread pin with a matching launch record accepted", g["units"][uid]["status"] == "recorded",
              g["units"][uid]["errors"])


def test_reduce_split_batch():
    """A split batch reports the worker init per shard, so each unit is graded
    against the shard that lists it; a unit id two shards both list has no one
    worker to be graded against and is open."""
    cids = ["ss_125c_2.97v", "ff_-40c_3.63v"]
    lone, pinned = (f"floor_{c}" for c in cids)
    prefix = "set num_threads=1\n"
    worker = {"threads_per_worker": 1,
              "ngspice_init": {"source": "thread_pin", "lines": ["set num_threads=1"],
                               "sha256": "sha256:" + _sha(prefix.encode())}}
    serial = {"ngspice_init": None}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        req, out = _stub_pair(td, "floor", cids)
        (out / pinned / ".spiceinit").write_text(prefix + da.SPICEINIT_TEXT)
        rep = _report(req)

        def reduce(*shards):
            rep["environment"]["remote"].update(split=True, shards=list(shards))
            return fc.reduce_variant("floor", req, rep, out)

        def status(g):
            return {uid: g["units"][uid]["status"] for uid in (lone, pinned)}

        g = reduce({"unit_ids": [lone], **serial}, {"unit_ids": [pinned], **worker})
        check("split batch: each unit graded against its own shard's init",
              status(g) == {lone: "recorded", pinned: "recorded"} and g["coverage_errors"] == [],
              (status(g), g["coverage_errors"]))
        g = reduce({"unit_ids": [pinned], **serial}, {"unit_ids": [lone], **worker})
        check("split batch: another shard's init does not bind a unit",
              status(g) == {lone: "open", pinned: "open"}, status(g))
        g = reduce({"unit_ids": [pinned], **worker})
        check("split batch: a unit no shard lists is open",
              status(g) == {lone: "open", pinned: "recorded"}, status(g))
        # `lone` ran on a serial worker and its staged init says so; a second
        # shard claiming the same id makes the assignment ambiguous, whichever
        # shard is listed first.
        for order, shards in (("first", ({"unit_ids": [lone], **serial}, {"unit_ids": [lone, pinned], **worker})),
                              ("second", ({"unit_ids": [lone, pinned], **worker}, {"unit_ids": [lone], **serial}))):
            g = reduce(*shards)
            errors = g["units"][lone]["errors"]
            check(f"split batch: a unit two shards list is open (its own shard listed {order})",
                  status(g) == {lone: "open", pinned: "recorded"} and g["units"][lone]["values"] == {}
                  and errors == [".spiceinit differs from the worker launch configuration"], (status(g), errors))
            check(f"split batch: the doubly-listed unit is a coverage error (its own shard listed {order})",
                  any("executed inputs do not match" in e and lone in e for e in g["coverage_errors"]),
                  g["coverage_errors"])


def test_ideal_control_and_rollup():
    cids = ["ss_125c_2.97v", "ff_-40c_3.63v"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        parts = {}
        for v in fc.VARIANTS:
            req, out = _stub_pair(td, v, cids)
            parts[v] = {"request": req, "report": _report(req), "outdir": out}
        # a stub has every corner at 1.53 V; bound the collection to the two stub corners
        reduced = fc.reduce_collection(parts, repo_root=REPO, cids=cids)
        v = reduced["verdict"]
        check("rollup over the stub corners", v["pass_count"] == 2 and v["overall"] == "PASS" and v["coverage_ok"], v)
        check("minimum and its corner", v["min_wtv_v"] == 1.53 and v["min_corner"] == cids[0], v)
        check("all variants complete", v["all_variants_complete"] is True)
        check("ideal control compared against the committed record", reduced["ideal_control"]["compared"] == 2
              and reduced["ideal_control"]["max_abs_delta_v"] is not None, reduced["ideal_control"])
        check("per-corner rows carry the pulse and the ideal record value",
              reduced["corners"][0]["operating_pulse"] == "5.84n"
              and reduced["corners"][0]["ideal_committed_wtv"] == 1.70634)

        partial = td / "partial.md"
        partial.write_text(
            f"  - **{cids[0]}**: OPEN\n"
            f"  - **{cids[1]}**: RESULT: write_vdd_v = 3.63;\n"
            "  - **tt_25c_5.00v**: RESULT: write_trip_voltage_v = 2.1;\n",
            encoding="utf-8",
        )
        with patch.object(fc, "IDEAL_RECORD", str(partial)):
            parsed = fc.parse_ideal_record()
            check("only ratified corners are included, with None for OPEN or missing WTV",
                  parsed == {cids[0]: None, cids[1]: None}, parsed)
            control = fc.reduce_collection(parts, cids=cids)["ideal_control"]
            check("unmeasured ideal corners contribute no delta",
                  control == {"compared": 0, "max_abs_delta_v": None}, control)

        floor_out = parts["floor"]["outdir"]
        second_log = floor_out / f"floor_{cids[1]}" / "stdout.bin"
        second_log.write_text(GOOD_LOG.replace("write_trip_voltage_v = 1.53", "write_trip_voltage_v = 1.25"))
        verdict = fc.reduce_collection(parts, cids=cids)["verdict"]
        check("the later passing minimum supplies both voltage and corner",
              (verdict["min_wtv_v"], verdict["min_corner"]) == (1.25, cids[1]), verdict)

        failed_log = GOOD_LOG.replace("write_trip_voltage_v = 1.53", "write_trip_voltage_v = 0")
        second_log.write_text(failed_log)
        verdict = fc.reduce_collection(parts, cids=cids)["verdict"]
        check("a lower FAIL voltage is ineligible for the minimum",
              (verdict["min_wtv_v"], verdict["min_corner"]) == (1.53, cids[0]), verdict)

        timed = next(u for u in parts["floor"]["report"]["units"] if u["id"] == f"floor_{cids[1]}")
        timed["status"] = "timeout"
        timed["timed_out"] = True
        reduced = fc.reduce_collection(parts, repo_root=REPO, cids=cids)
        check("an open corner makes the overall OPEN with the corner named",
              reduced["verdict"]["overall"] == "OPEN" and reduced["verdict"]["open"] == [cids[1]], reduced["verdict"])
        check("an infra failure is not coverage_ok", reduced["verdict"]["coverage_ok"] is False)
        # Rendering a stub record must work without a local PDK installation.
        stub_pdk = {
            "variant": "gf180mcuD",
            "version": "0" * 40,
            "design_inc_rel": "libs.tech/ngspice/design.ngspice",
            "model_file_rel": "libs.tech/ngspice/sm141064.ngspice",
        }
        with patch.object(fc.mcr, "pdk_identity", return_value=stub_pdk):
            record = fc.render_record(reduced, "20990101-000000-stub", timestamp="2099-01-01T00:00:00Z", author="stub")
        check("record names the open corner", f"OPEN ({cids[1]})" in record, record[record.index("Overall (graded"):][:200])
        check("record says OPEN for an open unit", "| OPEN |" in record)

        (floor_out / f"floor_{cids[0]}" / "stdout.bin").write_text(failed_log)
        verdict = fc.reduce_collection(parts, cids=cids)["verdict"]
        check("FAIL and OPEN corners yield no minimum",
              verdict["min_wtv_v"] is None and verdict["min_corner"] is None, verdict)


def test_ideal_record_parser():
    parsed = fc.parse_ideal_record()
    check("committed ideal record parsed for 27 corners", set(parsed) == set(corner_ids()) and all(v is not None for v in parsed.values()))
    check("ss_125c_2.97v", abs(parsed["ss_125c_2.97v"] - 1.70634) < 1e-9, parsed["ss_125c_2.97v"])


def test_mint_refuses_coverage_errors_and_overwrite():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        bad = {"verdict": {"coverage_ok": False}, "corners": [], "variants": {}}
        (td / "bad.json").write_text(json.dumps(bad))
        p = subprocess.run([sys.executable, str(REPO / "sim/wordline-rc/farcell.py"), "mint", str(td / "bad.json")],
                           capture_output=True, text=True)
        check("mint refuses a reduction with coverage errors", p.returncode != 0 and "refusing to mint" in p.stderr, p.stderr)
    # a record id needs the git sha: no repository, no mint (#985)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        try:
            with patch.dict(os.environ, GIT_DIR=str(td / "no-git")):
                fc.mint(td / "unread.json", repo_root=td)
            check("mint refuses without a git sha", False, "minted")
        except SystemExit as e:
            check("mint refusal names the git failure", "not a git repository" in str(e), str(e))
        check("mint without a git sha writes nothing", not list(td.iterdir()))
    # the committed record is never overwritten
    committed = sorted((REPO / fc.EXP_DIR / "records").glob("20261222-102543-*.md"))
    if committed:
        rid = committed[0].stem
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            p = subprocess.run([sys.executable, str(REPO / "sim/wordline-rc/farcell.py"), "mint",
                                str(td / "not-even-a-reduction.json"), "--record-id", rid],
                               capture_output=True, text=True)
            check("mint refuses an existing record id before reading the reduction",
                  p.returncode != 0 and "already exists" in p.stderr and "Traceback" not in p.stderr, p.stderr)


def test_committed_collection_shape():
    """The committed record, requests and reports agree with each other."""
    records = sorted((REPO / fc.EXP_DIR / "records").glob("*.md"))
    farcell = [r for r in records if "issue #848" in r.read_text(encoding="utf-8")]
    check("one far-cell record committed", len(farcell) == 1, [r.name for r in farcell])
    rec = farcell[0]
    text = rec.read_text(encoding="utf-8")
    check("record graded PASS on the floor case", "Overall (graded case, floor pulse): PASS" in text)
    check("record states the minimum and its corner", "Minimum floor-pulse WTV: 1.53032 V at `ss_125c_2.97v`" in text)
    check("27 floor verdict rows", text.count("| PASS |") == 27, text.count("| PASS |"))
    check("record has limits, links, timestamp and supersedes",
          all(k in text for k in ("- **Limits (what this does NOT show)**:", "- **Links**:", "- **Timestamp / author**:",
                                  "- **Supersedes**:")))
    check("no host path in the record", "/home/" not in text and "/tmp/" not in text)
    rid = rec.stem
    for v, d in (("floor", "floor"), ("oper", "oper"), ("ideal", "ideal")):
        rep = json.loads((REPO / fc.EXP_DIR / "corners" / rid / d / "klt-sim-report.json").read_text())
        check(f"{v}: report pass 27/27", rep["status"] == "pass" and rep["unit_count"] == 27 and rep["passed"] == 27
              and rep["errored"] == 0 and rep["timed_out"] == 0)
        req = json.loads((REPO / fc.EXP_DIR / "requests" / ("ideal_control.json" if v == "ideal" else f"farcell_{v}.json")).read_text())
        composed = req["x_gf180_sram_adapter"]["composed_deck_sha256"]
        check(f"{v}: every executed deck equals the composed deck", all(u["deck_sha256"] == composed for u in rep["units"]))
        check(f"{v}: job id in the record", rep["environment"]["remote"]["job_id"] in text)
        check(f"{v}: report carries no host path", "/home/" not in json.dumps(rep) and "/tmp/" not in json.dumps(rep))
    snap = REPO / fc.EXP_DIR / "netlist-snapshots" / f"{rid}.farcell.spice"
    req = json.loads((REPO / fc.EXP_DIR / "requests" / "farcell_floor.json").read_text())
    check("snapshot equals the composed deck that ran",
          _sha(snap.read_bytes()) == req["x_gf180_sram_adapter"]["composed_deck_sha256"])
    snap_i = REPO / fc.EXP_DIR / "netlist-snapshots" / f"{rid}.ideal.spice"
    req_i = json.loads((REPO / fc.EXP_DIR / "requests" / "ideal_control.json").read_text())
    check("ideal snapshot equals the ratified composed deck",
          _sha(snap_i.read_bytes()) == req_i["x_gf180_sram_adapter"]["composed_deck_sha256"])
    def circuit(path):
        return [l for l in path.read_text(encoding="utf-8").splitlines() if not l.startswith("*")]
    check("ideal snapshot's circuit is the committed write-margin record's deck (that snapshot's header predates #588)",
          circuit(snap_i) == circuit(REPO / "sim/write-margin/netlist-snapshots/20261117-122609-3aa0490.spice"))


if __name__ == "__main__":
    raise SystemExit(run(globals()))
