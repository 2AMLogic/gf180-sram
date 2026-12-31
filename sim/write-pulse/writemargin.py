#!/usr/bin/env python3
"""Far-cell write margin under the delivered pulse at the offered clocks (#1006).

    writemargin.py gen-klt                       # bodies + requests + row copy
    writemargin.py check-klt <report.json>...    # per-clock, per-corner verdicts

Each deck is the matching `writepulse.py` body (the reduced-array macro at the
layout-derived bit-line load) plus observers that do not load the DUT:

* ideal copies of the selected row driver's two inputs drive a second `rowdrv`
  (rows 41 and 15), which drives two 64-cell halves of the extracted
  centre-fed wordline at 15 ohm/sq;
* grounded `bitcell_6t` test cells take their two access gates from ideal
  copies of the two gate taps of the extracted row's own far cell (BL side
  `WL0__t120`, BLB side `WL0__t19`), gated to one write cycle, and their bit
  lines from ideal copies of the DUT's own bit lines through the extracted
  series resistance. No load is added to the row. Each test cell has its own
  series resistors, so the floor trials are electrically independent.

On each test cell the low bit line is the actual bit line, unclipped, on the
first trial (floor 0) and max(actual bit line, floor x VDD) on the others. The
floor ladder brackets the write-trip level under the delivered row drive and
bit-line timing. The floor is applied before the observer's series resistor
and the low-line minimum is measured at the DUT:

    source-side low-line headroom = (highest floor that still writes) x VDD
                                    - (DUT low-line minimum in the write cycle)

It is a lower bound, quantised by the ladder. PASS needs matching readback, a
measured VDD within 1 mV of the corner's supply and at least 1 mV of headroom
for each sampled old-to-new data combination. A test cell that does
not flip on the unclipped trial is FAIL, with or without a measured wordline
crossing. Anything incomplete, a non-monotonic ladder or a failed preset is OPEN.

The requests pin the ngspice environment to the `set` lines of
`deck_adapter.SPICEINIT_TEXT` (spec/environment-pin-decision.md). The verifier
checks the committed request, the model files and the init lines recorded by
each worker that supplies evidence. A row KLT marks as unmeasured is OPEN.
KLT records an unreached far-cell crossing as a structured null when the
transient completes. Independent readback and cell results can still show FAIL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import writepulse as wp
from deck_adapter import SPICEINIT_TEXT
from klt_bench import (base_request, corner_units, grade_ops_words, measurement_values, ops_q_probes,
                       ops_words)
from smoke import OPS

HERE, TB_DIR, REQ_DIR = wp.HERE, wp.TB_DIR, wp.REQ_DIR
ROW_DUT = "wl_row_64.r15.ported.spice"
ROW_SRC = HERE.parent / "wordline-rc" / "dut" / ROW_DUT
PASS, FAIL, OPEN = wp.PASS, wp.FAIL, wp.OPEN

# floor on the low bit line, as a fraction of VDD (0 = the actual waveform,
# unclipped: it can undershoot ground)
FLOORS = (0.0, 0.1) + tuple(round(0.2 + 0.025 * i, 3) for i in range(19))
RBL = 111.1  # ohm: largest extracted per-line resistance (bitline-load.json)
FLIP = Decimal("0.9")  # |Q - QB| / VDD that counts as a settled state
MILLIVOLT = Fraction(1, 1000)
INIT_LINES = [line for line in SPICEINIT_TEXT.splitlines() if line.startswith("set ")]
# KLT f3c51ea0: batch resume/worker skip diagnostics and the two PDK stamp
# diagnoses for which sim_batch replaces the worker results with empty rows.
UNRUN_CODES = frozenset({
    "lost_shard", "batch_launch_credentials", "batch_job_failed", "batch_job_timeout",
    "batch_poll_timeout", "batch_job_interrupted",
    "budget_exceeded", "orphaned", "timeout_budget_unreachable",
    "pdk_stamp_mismatch", "pdk_stamp_not_comparable",
})
# The extracted row's far cell (column 63) gates BL from WL0__t120 and BLB from
# WL0__t19, the far-end node the row exposes as `mfar`.
TAP_BL = "wl0__t120"
SPLIT = "bitcell_6t_wl2"
# In this open_pdks revision sm141064.ngspice and its transistor model child
# sm141064.spice have identical bytes. Each must be checked at its own path.
MODEL_SHA256 = {
    "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7": {
        "sm141064.ngspice": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
        "sm141064.spice": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
    },
}


@dataclass(frozen=True)
class WriteCase:
    op: int
    row: int
    col: int
    data: int
    bit: int
    previous: int | None

    @property
    def key(self) -> str:
        key = f"{self.op}d{self.data}"
        return key if self.previous is None else f"{key}from{self.previous}"


def cases():
    """One enabled DUT bit slice per (previous value, new value) in each write."""
    history = {}
    for i, row in wp.WRITES:
        _, _, _, addr, data, wen, _ = OPS[i]
        selected = {}
        for bit in range(32):
            if (wen >> bit) & 1:  # WEN is active low
                continue
            previous = history.get((addr, bit))  # unknown until written
            value = (data >> bit) & 1
            history[addr, bit] = value
            transition = (previous, value)
            if transition not in selected:
                selected[transition] = WriteCase(i, row, addr & 3, value, bit, previous)
        yield from sorted(selected.values(), key=lambda case: (case.data, case.bit))


def low_high(d: int, bit: int, col: int) -> tuple[str, str]:
    """The DUT bit line that goes low for data `d`, and its complement."""
    bl, blb = f"xdut.bl{4 * bit + col}", f"xdut.blb{4 * bit + col}"
    return (bl, blb) if d == 0 else (blb, bl)


def timing(high: float, low: float) -> dict:
    """Extend the DUT clock schedule with the observer window for each write."""
    tm = wp.timing(high, low)
    tm["windows"] = {
        i: (start, end) for i, _, start, end in wp.write_windows(high, low, tm["rises"])
    }
    return tm


def fixture(windows: dict[int, tuple[float, float]]) -> list[str]:
    # Bias the replica's 64 BL/BLB pairs and its supply at VDD.
    vdd_ports = " ".join(["VDD"] * 129)
    out = [
        "",
        "* ---- write-margin observers (writemargin.py); nothing here loads XDUT ----",
        f".include './{ROW_DUT}'",
        "* preset: wordline 1..3 ns, write-low line high / write-high line low until 4 ns",
        "Vpw pw 0 PWL(0 0 1n 0 1.1n 1 3n 1 3.1n 0)",
        "Vpb pb 0 PWL(0 1 4n 1 4.1n 0)",
    ]
    for row in wp.ROWS:
        ph, pl, _ = wp.nodes(row)
        out += [
            f"* row {row}: copied driver inputs -> rowdrv -> centre-fed extracted row",
            f"Eph{row} mph{row} 0 {ph} 0 1",
            f"Epl{row} mpl{row} 0 {pl} 0 1",
            f"Xmd{row} mph{row} mpl{row} mdrv{row} VDD 0 rowdrv",
            f"Rmpad{row} mdrv{row} mpad{row} 1m",
            f"Xma{row} {vdd_ports} 0 mmida{row} mpad{row} mfar{row} wl_row_64",
            f"Xmb{row} {vdd_ports} 0 mmidb{row} mpad{row} mfarb{row} wl_row_64",
            f"Bd50_far{row} d50_far{row} 0 V='v(mfar{row}) - 0.5*v(VDD)'",
        ]
    for case in cases():
        start, end = windows[case.op]
        key, row = case.key, case.row
        lo, hi = low_high(case.data, case.bit, case.col)
        out += [
            f"* op {case.op} (row {row}) writing {case.data}: bit slice {case.bit}, low line {lo}",
            f"Vwin{key} win{key} 0 PWL(0 0 {start:g}n 0 {start + 0.1:g}n 1 {end - 0.1:g}n 1 {end:g}n 0)",
            f"Bwl{key} wlc{key} 0 V='v(xma{row}.{TAP_BL})*v(win{key}) + v(VDD)*v(pw)'",
            f"Bwlb{key} wlcb{key} 0 V='v(mfar{row})*v(win{key}) + v(VDD)*v(pw)'",
            f"Bh{key} bh{key} 0 V='(1-v(pb))*v({hi})'",
        ]
        for j, floor in enumerate(FLOORS):
            c = f"{key}f{j}"
            low_node, high_node = f"lr{c}", f"hr{c}"
            bl, blb = (low_node, high_node) if case.data == 0 else (high_node, low_node)
            drive = f"max(v({lo}), {floor}*v(VDD))" if floor else f"v({lo})"
            out += [
                f"Bl{c} l{c} 0 V='v(VDD)*v(pb) + (1-v(pb))*{drive}'",
                f"Rl{c} l{c} {low_node} {RBL}",
                f"Rh{c} bh{key} {high_node} {RBL}",
                f"Xc{c} {bl} {blb} wlc{key} wlcb{key} VDD 0 {SPLIT}",
                f"Bs{c} s{c} 0 V='(v(xc{c}.q) - v(xc{c}.qb))/v(VDD)'",
            ]
    return out


def split_cell() -> list[str]:
    """The DUT's `bitcell_6t` with the BLB access gate on its own port."""
    text = (TB_DIR / wp.DUT_COPY).read_text()
    start = text.index(".subckt bitcell_6t ")
    cell = text[start:text.index(".ends", start)]
    for old, new in (
        (".subckt bitcell_6t BL BLB WL ", f".subckt {SPLIT} BL BLB WL WLB "),
        ("XMAR BLB WL QB ", "XMAR BLB WLB QB "),
    ):
        if cell.count(old) != 1:
            raise ValueError(f"bitcell_6t changed: expected one {old!r}")
        cell = cell.replace(old, new)
    return ["", "* bitcell_6t with one wordline port per access gate (writemargin.py)",
            *cell.rstrip("\n").split("\n"), ".ends"]


def margin_measures(windows: dict[int, tuple[float, float]]) -> list[dict]:
    out = [{"name": "vdd_v", "unit": "V", "spice": ".meas tran vdd_v FIND v(VDD) AT=1n"}]

    def add(name: str, unit: str, text: str, **policy: str) -> None:
        out.append({"name": name, "unit": unit, "spice": f".meas tran {name} {text}", **policy})

    for case in cases():
        start, end = windows[case.op]
        key, row = case.key, case.row
        lo, _ = low_high(case.data, case.bit, case.col)
        span = f"FROM={start:g}n TO={end:g}n"
        add(f"vmin{key}", "V", f"MIN v({lo}) {span}")
        add(f"farpk{key}", "V", f"MAX v(mfar{row}) {span}")
        for edge in ("rise", "fall"):
            add(f"far{edge}{key}", "s", f"WHEN v(d50_far{row})=0 {edge.upper()}=1 {span}", on_unreached="null")
        for j in range(len(FLOORS)):
            add(f"pre{key}f{j}", "V", f"FIND v(s{key}f{j}) AT={start:g}n")
            add(f"end{key}f{j}", "V", f"FIND v(s{key}f{j}) AT={end:g}n")
    return out


def deck_name(tag: str) -> str:
    return f"tb_wrmargin_{tag}.klt.spice"


def body(tag: str, pair: tuple[float, float], *, tm: dict | None = None) -> str:
    if tm is None:
        tm = timing(*pair)
    base = wp.body(tag, pair, tm=tm, generator_lines=(
        "* GENERATED by sim/write-pulse/writemargin.py gen-klt -- do not hand-edit.",
        "* Plus the far-cell write-margin observers (end of file); in the DUT itself,",
        "* bit-line series resistance stays unmodelled.",
    ))
    return base.rstrip("\n") + "\n" + "\n".join(split_cell() + fixture(tm["windows"])) + "\n"


def request(tag: str, pair: tuple[float, float], labels: list[str], *, tm: dict | None = None) -> dict:
    if tm is None:
        tm = timing(*pair)
    meas = ops_q_probes(OPS, lambda i: tm["rises"][i] + tm["sample"])
    meas.extend(margin_measures(tm["windows"]))
    req = base_request(
        f"../testbench/{deck_name(tag)}",
        f"0.02n {tm['end']:g}n",
        meas,
        corners=corner_units(wp.variant_keys(labels)),
    )
    req["options"]["ngspice_init"] = list(INIT_LINES)
    return req


def gen_all(out_tb: Path = TB_DIR, out_req: Path = REQ_DIR) -> list[Path]:
    (out_tb / ROW_DUT).write_bytes(ROW_SRC.read_bytes())
    written = [out_tb / ROW_DUT]
    for tag, (pair, labels) in wp.variants(wp.offered()).items():
        tb, rq = out_tb / deck_name(tag), out_req / f"wrmargin_{tag}.json"
        tm = timing(*pair)
        tb.write_text(body(tag, pair, tm=tm))
        rq.write_text(json.dumps(request(tag, pair, labels, tm=tm), indent=2) + "\n")
        written += [tb, rq]
    return written


def published(headroom: Fraction) -> str:
    """Format a passing lower bound in volts, rounded down to whole millivolts."""
    volts, millivolts = divmod(int(headroom // MILLIVOLT), 1000)
    return f"{volts}.{millivolts:03d}"


def grade_case(v: dict, key: str, d: int, start: float, end: float) -> dict:
    """Verdict and source-side low-line headroom (V) for one write slice."""
    vdd, vmin = v.get("vdd_v"), v.get(f"vmin{key}")
    rise, fall = v.get(f"farrise{key}"), v.get(f"farfall{key}")
    # Q starts at the complement of the target data. Orient the signed
    # differential so the opposite state is positive for both polarities.
    preset_sign = 1 - 2 * d
    ladder = []
    for j in range(len(FLOORS)):
        pre, fin = v.get(f"pre{key}f{j}"), v.get(f"end{key}f{j}")
        if pre is None or fin is None or preset_sign * pre < FLIP or abs(fin) < FLIP:
            ladder.append(None)
        else:
            ladder.append(preset_sign * fin < 0)
    out = {"status": OPEN, "why": "", "headroom": None, "floor": None, "vmin": vmin,
           "width": None, "peak": v.get(f"farpk{key}")}
    if vdd is None or vmin is None:
        return out | {"why": "missing measurement"}
    # the unclipped trial is a demonstrated write failure whatever else is missing
    if ladder[0] is False:
        return out | {"status": FAIL, "why": "test cell not written by the actual waveforms"}
    if rise is None or fall is None or not (start <= rise * 10**9 < fall * 10**9 < end):
        return out | {"why": "no complete far-cell wordline pulse in the cycle"}
    out["width"] = (fall - rise) * 10**9
    if vmin * 2 >= vdd:
        return out | {"why": "chosen bit line never went low"}
    if None in ladder:
        return out | {"why": "test cell preset or final state not settled"}
    passed = ladder.index(False) if False in ladder else len(ladder)
    if any(ladder[passed:]):
        return out | {"why": "floor ladder is not monotonic"}
    floor = FLOORS[passed - 1]
    # only the unclipped trial writing resolves no headroom, even if it undershoots
    # Exact ratios preserve a difference on either side of a millivolt boundary.
    headroom = Fraction(str(floor)) * Fraction(str(vdd)) - Fraction(str(vmin)) if passed > 1 else 0
    out |= {"floor": floor, "headroom": headroom}
    if headroom <= 0:
        return out | {"why": "positive headroom not resolved by the ladder"}
    if headroom < MILLIVOLT:
        return out | {"why": "headroom below the 1 mV publication resolution"}
    return out | {"status": PASS}


def unrun_reason(corner: dict) -> str | None:
    """KLT's diagnostic for a synthetic error row with no engine result or measurements."""
    if (corner.get("status") != "error" or corner.get("engine_exit_code") is not None
            or corner.get("engine_killed_by_signal") is not None):
        return None
    if any(not isinstance(m, dict) or m.get("value") is not None for m in corner.get("measurements") or []):
        return None
    for d in corner.get("diagnostics") or []:
        if isinstance(d, dict) and d.get("code") in UNRUN_CODES:
            return f"{d['code']}: {d.get('message') or 'no message'}"
    return None


def grade(
    corner: dict, high: float, low: float, *, float_values: dict | None = None,
    windows: dict[int, tuple[float, float]] | None = None,
) -> dict:
    """Grade a corner/clock row on its readback and every sampled transition.

    The readback reuses `float_values`, this corner's `measurement_values`
    index, when the caller already holds it. Rows sharing a clock pair can
    reuse the write windows from `timing(high, low)`.
    """
    klt_status = corner.get("status", "?")
    reason = unrun_reason(corner)
    if reason is not None:
        return {"status": OPEN, "why": f"no measurements: {reason}", "cases": {}, "klt_status": klt_status}
    # An unreached crossing is a structured null in a completed run. Any KLT
    # error still leaves the solve or its measurements inconclusive.
    if klt_status != "pass":
        return {"status": OPEN, "why": f"klt status {klt_status}", "cases": {}, "klt_status": klt_status}
    values = measurement_values(corner, as_decimal=True)
    # the corner label and readback use supply_v; the margin uses the measured rail
    vdd, supply = values.get("vdd_v"), Decimal(str(corner["supply_v"]["vvdd"]))
    if vdd is not None and abs(Fraction(vdd) - Fraction(supply)) > MILLIVOLT:
        why = f"measured VDD {vdd} V does not match the corner supply {supply} V"
        return {"status": OPEN, "why": why, "cases": {}, "klt_status": klt_status}
    write_cases = list(cases())
    crossings = (f"far{edge}{case.key}" for case in write_cases for edge in ("rise", "fall"))
    missing = {name for name in crossings if values.get(name) is None}
    if missing:
        if corner.get("engine_exit_code") != 0 or corner.get("engine_killed_by_signal") is not None:
            return {"status": OPEN, "why": "transient did not complete successfully", "cases": {}, "klt_status": klt_status}
        probes = [
            m for m in corner.get("measurements") or []
            if isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"] in missing
        ]
        unreached = {
            m["name"] for m in probes
            if m.get("status") == "not_reached" and "value" in m and m["value"] is None
        }
        if unreached != missing or len(probes) != len(missing):
            return {"status": OPEN, "why": "unexplained missing wordline crossing",
                    "cases": {}, "klt_status": klt_status}
    if windows is None:
        windows = timing(high, low)["windows"]
    res = {case.key: grade_case(values, case.key, case.data, *windows[case.op]) for case in write_cases}
    readback = grade_ops_words(ops_words(corner, OPS, float_values))["status"]
    states = [readback] + [c["status"] for c in res.values()]
    status = FAIL if FAIL in states else OPEN if any(s != PASS for s in states) else PASS
    why = "; ".join(f"op {k}: {c['why']}" for k, c in res.items() if c["why"])
    if readback != PASS:
        why = f"readback {readback}" + (f"; {why}" if why else "")
    return {"status": status, "readback_status": readback, "why": why, "cases": res, "klt_status": klt_status}


def request_identity(req: dict) -> str:
    """`environment.request_identity` as `klt sim` computes it: the request
    without its corner grid and dispatch keys. Kept here so that grading does
    not need klt installed; the committed requests use no templates."""
    normal = {k: v for k, v in req.items() if k not in ("corners", "exclude", "backend", "remote", "batch")}
    options = dict(normal.pop("options", None) or {})
    options.pop("require_pdk_match", None)
    if options:
        normal["options"] = options
    if "measurements" in normal:
        normal["measurements"] = [{k: v for k, v in m.items() if k != "on_unreached"} for m in normal["measurements"]]
    text = json.dumps(normal, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def committed_request(deck: str) -> dict:
    tag = deck.removeprefix("tb_wrmargin_").removesuffix(".klt.spice")
    return json.loads((REQ_DIR / f"wrmargin_{tag}.json").read_text())


def verify(
    report: dict, deck: str, include_shas: dict[str, str] | None = None, *, batch_only=False,
) -> None:
    wp.verify_netlist(report, deck, include_shas, extra_includes=(ROW_DUT,))
    # the netlist digests do not cover the `.meas` cards, which the request holds
    verify_request(report, deck, committed_request(deck), batch_only=batch_only)


def verify_request(report: dict, deck: str, req: dict, *, batch_only=False) -> dict:
    """Bind the measurements and model selections to their executing jobs."""
    env = report["environment"]
    if batch_only and env.get("backend", {}).get("resolved") != "batch":
        raise ValueError(f"{deck}: campaign evidence must come from the batch fleet")
    if env.get("request_identity") != request_identity(req):
        raise ValueError(f"{deck}: missing or mismatched environment.request_identity for the committed request")
    revision = (HERE.parent / "lib" / "pdk_pin.txt").read_text().strip()
    if revision not in MODEL_SHA256:
        raise ValueError(f"{deck}: no model digest for pinned open_pdks {revision}")
    model_files = MODEL_SHA256[revision]
    model_sha = model_files["sm141064.ngspice"]
    if env.get("models_lib_sha256") != model_sha:
        raise ValueError(f"{deck}: missing or mismatched environment.models_lib_sha256 for open_pdks {revision}")
    # KLT excludes the grid from request_identity. Compare its units at the
    # report's JSON decimal precision, before any row can supply evidence.
    units = json.loads(json.dumps(req["corners"]["units"]), parse_float=Decimal)
    requested_axes = [
        (unit["process"]["name"], unit["supply_v"], unit["temperature_c"], unit.get("params", {}))
        for unit in units
    ]
    sections = {u["process"]["name"]: u["process"]["sections"] for u in units}
    # These benches vary only those axes and, for the MC campaign, the device draw.
    overrides = ("analysis_args", "nodeset", "initial_conditions", "options", "supply_waveforms", "variant")
    if "monte_carlo" not in req:
        overrides += ("monte_carlo",)
    selections, producers = {}, {}
    for corner in report["corners"]:
        corner_id = corner.get("corner_id")
        if not isinstance(corner_id, str):
            raise ValueError(f"{deck}: missing or invalid corner_id")
        producers[corner_id] = corner.get("job_id")
        label = f"{deck}: {corner_id}"
        if unrun_reason(corner) is not None:  # supplies no evidence: nothing to bind
            continue
        reported_axes = (corner.get("process"), corner.get("supply_v"),
                         corner.get("temperature_c"), corner.get("params", {}))
        if reported_axes not in requested_axes:
            raise ValueError(f"{label}: reported axes or parameters differ from the requested units")
        for field in overrides:
            if corner.get(field):
                raise ValueError(f"{label}: unexpected corner override {field}")
        want = sections[corner["process"]]
        if corner.get("process_sections") != want:
            raise ValueError(f"{label}: missing or mismatched process_sections, request selects {want}")
        if corner.get("process_section_lib_sha256") != [model_sha] * len(want):
            raise ValueError(f"{label}: missing or mismatched process_section_lib_sha256")
        selections[corner_id] = tuple(want)
    if not selections:
        return {}
    jobs = verify_workers(env, selections, producers, sections, model_files, deck)
    if batch_only:
        for cid in selections:
            job = jobs.get(cid)
            if not isinstance(job, str) or not job.strip():
                raise ValueError(f"{deck}: missing producing batch job for {cid}")
    return jobs


def verify_init(record: dict, where: str) -> None:
    """Require the pinned init lines in an executing host's `ngspice_init`
    record, with or without the thread pin klt prepends for that host."""
    block, threads = record.get("ngspice_init"), record.get("threads_per_worker")
    accepted = [INIT_LINES]
    if type(threads) is int and threads > 0:
        accepted.append([f"set num_threads={threads}", *INIT_LINES])
    if (
        not isinstance(block, dict)
        or block.get("source") != "request"
        or block.get("lines") not in accepted
        or block.get("sha256") != "sha256:" + hashlib.sha256(
            "".join(line + "\n" for line in block["lines"]).encode()
        ).hexdigest()
    ):
        raise ValueError(f"{where}: missing or mismatched ngspice_init, the pinned lines were not applied")


def batch_job_corners(remote, producers, selections, deck):
    """Yield each executing batch job with the corner IDs it produced."""
    run = remote.get("run", {})
    history = isinstance(run, dict) and "jobs" in run
    if history:
        jobs, path = run["jobs"], "environment.remote.run.jobs"
    elif "fleet" in remote:
        jobs, path = remote["fleet"], "environment.remote.fleet"
    else:
        jobs, path = [remote], "environment.remote"
    if not isinstance(jobs, list) or not jobs:
        raise ValueError(f"{deck}: missing executing worker records in {path}")

    claimed, seen_jobs = set(), set()
    for index, job in enumerate(jobs):
        where = path if job is remote else f"{path}[{index}]"
        if job is None and not history and "fleet" in remote:  # a lost shard
            continue
        if not isinstance(job, dict):
            raise ValueError(f"{deck}: invalid worker record in {where}")
        job_id = job.get("job_id")
        if history or job_id is not None:
            if not isinstance(job_id, str) or not job_id or job_id in seen_jobs:
                raise ValueError(f"{deck}: missing or repeated {where}.job_id")
            seen_jobs.add(job_id)
        if history and job.get("record_status") != "observed":
            continue

        ids = job.get("corner_ids", [])  # a failed job may have no worker output
        if not isinstance(ids, list) or any(not isinstance(cid, str) or cid not in producers for cid in ids):
            raise ValueError(f"{deck}: invalid {where}.corner_ids")
        owned = set(ids)
        if len(owned) != len(ids):
            raise ValueError(f"{deck}: repeated {where}.corner_ids entry")
        if history:
            # A retry can run a corner that an earlier job listed as skipped.
            owned = {cid for cid in owned if producers[cid] == job_id}
        elif any(producers[cid] is not None and producers[cid] != job_id for cid in owned & selections.keys()):
            raise ValueError(f"{deck}: corner job_id does not match its executing worker in {where}")
        if claimed & owned:
            raise ValueError(f"{deck}: repeated worker claim in {where}.corner_ids")
        claimed.update(owned)
        selected = owned & selections.keys()
        if selected:
            yield where, job, selected

    missing = selections.keys() - claimed
    if missing:
        raise ValueError(f"{deck}: no executing worker for {', '.join(sorted(missing))}")


def verify_workers(
    env: dict, selections: dict, producers: dict, sections: dict, model_files: dict, deck: str
) -> dict:
    """Join each corner that ran to the model files and ngspice init observed on
    its executing host."""
    # KLT groups the .lib cards in deck order, once per distinct selection.
    expected = {
        tuple(selection): [
            {"library": "models.lib", "name": "sm141064.ngspice", "section": section,
             "files": {"sm141064.spice": model_files["sm141064.spice"]}} for section in selection
        ]
        for selection in sections.values()
    }

    def check_closure(groups, selected, field):
        # A pre-dispatch observation may include a requested section for which
        # no corner row came back. Check its files too.
        if (
            not isinstance(groups, list)
            or any(group not in expected.values() for group in groups)
            or any(groups.count(expected[s]) != 1 for s in selected)
        ):
            raise ValueError(f"{deck}: missing or mismatched {field} for the selected sm141064.spice models")

    backend = env.get("backend")
    resolved = backend.get("resolved") if isinstance(backend, dict) else None
    if resolved in ("local", "local-parallel") and "remote" not in env:
        check_closure(env.get("model_library_closure"), selections.values(), "environment.model_library_closure")
        verify_init(env, f"{deck}: environment")
        return {}

    remote = env.get("remote")
    if resolved != "batch" or not isinstance(remote, dict):
        raise ValueError(f"{deck}: no executing worker model evidence for backend {resolved!r}")
    jobs = {}
    for where, job, ids in batch_job_corners(remote, producers, selections, deck):
        # KLT compares the staged bytes (including rewritten .include cards)
        # on this job. An attach can hash client files after the job ran.
        if (job.get("netlist_closure_verified_by") not in ("worker", "receipt")
                or job.get("netlist_closure_unverified", []) != []):
            raise ValueError(f"{deck}: {where} job {job.get('job_id')!r} lacks a verified staged netlist closure")
        selected = {selections[cid] for cid in ids}
        jobs.update(dict.fromkeys(ids, job.get("job_id")))
        worker = job.get("worker_environment")
        verify_init(worker if isinstance(worker, dict) else {}, f"{deck}: {where}.worker_environment")
        if job.get("runner_models_lib_sha256") != model_files["sm141064.ngspice"]:
            raise ValueError(f"{deck}: missing or mismatched {where}.runner_models_lib_sha256")
        check_closure(job.get("runner_model_library_closure"), selected, f"{where}.runner_model_library_closure")
    return jobs


def fold(reports, *, batch_only=False) -> dict:
    """Grade every offered clock, including OPEN rows for missing corners."""
    rows, _ = fold_with_hashes(reports, batch_only=batch_only)
    return rows


def fold_with_hashes(reports, *, batch_only=False) -> tuple[dict, dict]:
    """Return grades and the SHA-256 of the exact report bytes used for each deck."""
    bounds = wp.offered()
    by_variant = wp.variants(bounds)
    decks = {deck_name(t): t for t in by_variant}
    by_tag: dict[str, dict] = {}
    include_shas: dict[str, str] = {}
    hashes = {}
    for path in reports:
        raw = Path(path).read_bytes()
        rep = json.loads(raw, parse_float=Decimal)
        deck = Path(str((rep.get("netlist") or {}).get("path"))).name
        tag = decks.get(deck)
        if tag is None or tag in by_tag:
            raise ValueError(f"{path}: not a write-margin variant, or repeated")
        verify(rep, deck, include_shas, batch_only=batch_only)
        hashes[deck] = hashlib.sha256(raw).hexdigest()
        by_tag[tag] = wp.index_report(tag, rep["corners"], by_variant[tag][1])
    windows_by_pair = {}
    out = {}
    for label, clocks in bounds.items():
        for src, pair in clocks:
            corner = by_tag.get(wp.variant_tag(*pair), {}).get(label)
            if corner is None:
                row = {"status": OPEN, "why": "not collected", "cases": {}}
            else:
                if pair not in windows_by_pair:
                    windows_by_pair[pair] = timing(*pair)["windows"]
                row = grade(corner, *pair, windows=windows_by_pair[pair])
            out[label, src] = {"pair": pair, **row}
    return out, hashes


def table(result: dict) -> list[str]:
    out = [
        "| Corner | Source | CLK high / low (ns) | Verdict | Source-side low-line headroom >= (V) | Limiting write | "
        "Floor passed (xVDD) | DUT low-line minimum (V) | Far-cell WL above VDD/2, shortest (ns) | "
        "Far-cell peak, lowest (V) | Reason |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (label, src), r in result.items():
        cs = r["cases"]
        # a failed or unresolved case limits the row; a PASS row, its least headroom
        bad = [k for k, c in cs.items() if c["status"] != PASS]
        if bad:
            worst = min(bad, key=lambda k: cs[k]["status"] != FAIL)
        elif r["status"] == PASS:
            worst = min(cs, key=lambda k: cs[k]["headroom"])
        else:  # readback alone failed the row: no write case to name
            worst = None
        w = cs.get(worst, {})
        widths = [c["width"] for c in cs.values() if c["width"] is not None]
        peaks = [c["peak"] for c in cs.values() if c["peak"] is not None]
        f = lambda x, n=3: "-" if x is None else f"{x:.{n}f}"  # noqa: E731
        head = published(w["headroom"]) if r["status"] == PASS else "-"
        why = " ".join(r["why"].replace("|", "/").split())  # KLT reasons are free text
        out.append(
            f"| `{label}` | {src} | {r['pair'][0]:g} / {r['pair'][1]:g} | **{r['status']}** | {head} | "
            f"{'op ' + worst if worst else '-'} | {f(w.get('floor'))} | {f(w.get('vmin'))} | "
            f"{f(min(widths) if widths else None)} | {f(min(peaks) if peaks else None)} | {why or '-'} |"
        )
    return out


def counts(result: dict) -> dict:
    return {s: sum(r["status"] == s for r in result.values()) for s in (PASS, FAIL, OPEN)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gen-klt")
    sub.add_parser("check-klt").add_argument("reports", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "gen-klt":
        for p in gen_all():
            print(p)
        return 0
    try:
        result = fold(a.reports)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print("\n".join(table(result)))
    n = counts(result)
    print("RESULT: " + " ".join(f"{k}={v}" for k, v in n.items()))
    return 1 if n[FAIL] else 2 if n[OPEN] else 0


if __name__ == "__main__":
    sys.exit(main())
