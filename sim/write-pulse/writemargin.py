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
bit-line timing:

    headroom = (highest floor that still writes) x VDD - (lowest level the
               actual low bit line reaches in the write cycle)

It is a lower bound, quantised by the ladder. PASS needs matching readback and
positive headroom for each sampled old-to-new data combination. A test cell that does
not flip on the unclipped trial is FAIL, with or without a measured wordline
crossing. Anything incomplete, a non-monotonic ladder or a failed preset is OPEN.

A report is graded only if its `request_identity` is that of the committed
request. A corner whose transient completed, with only far-cell wordline
crossings unreached, is still graded, so a measured FAIL is not lost.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import writepulse as wp
from klt_bench import base_request, corner_units, grade_ops_corner, measurement_values, q_probes
from smoke import OPS

HERE, TB_DIR, REQ_DIR = wp.HERE, wp.TB_DIR, wp.REQ_DIR
ROW_DUT = "wl_row_64.r15.ported.spice"
ROW_SRC = HERE.parent / "wordline-rc" / "dut" / ROW_DUT
PASS, FAIL, OPEN = wp.PASS, wp.FAIL, wp.OPEN

# floor on the low bit line, as a fraction of VDD (0 = the actual waveform,
# unclipped: it can undershoot ground)
FLOORS = (0.0, 0.1) + tuple(round(0.2 + 0.025 * i, 3) for i in range(19))
RBL = 111.1  # ohm: largest extracted per-line resistance (bitline-load.json)
FLIP = 0.9   # |Q - QB| / VDD that counts as a settled state
# The extracted row's far cell (column 63) gates BL from WL0__t120 and BLB from
# WL0__t19, the far-end node the row exposes as `mfar`.
TAP_BL = "wl0__t120"
SPLIT = "bitcell_6t_wl2"
# gf180mcuD/libs.tech/ngspice/sm141064.ngspice, keyed by open_pdks revision.
MODEL_SHA256 = {
    "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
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


def fixture(high: float, low: float) -> list[str]:
    windows = {i: (start, end) for i, _, start, end in wp.write_windows(high, low)}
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


def margin_measures(high: float, low: float) -> list[dict]:
    windows = {i: (start, end) for i, _, start, end in wp.write_windows(high, low)}
    out = [{"name": "vdd_v", "unit": "V", "spice": ".meas tran vdd_v FIND v(VDD) AT=1n"}]

    def add(name: str, unit: str, text: str) -> None:
        out.append({"name": name, "unit": unit, "spice": f".meas tran {name} {text}"})

    for case in cases():
        start, end = windows[case.op]
        key, row = case.key, case.row
        lo, _ = low_high(case.data, case.bit, case.col)
        span = f"FROM={start:g}n TO={end:g}n"
        add(f"vmin{key}", "V", f"MIN v({lo}) {span}")
        add(f"farpk{key}", "V", f"MAX v(mfar{row}) {span}")
        for edge in ("rise", "fall"):
            add(f"far{edge}{key}", "s", f"WHEN v(d50_far{row})=0 {edge.upper()}=1 {span}")
        for j in range(len(FLOORS)):
            add(f"pre{key}f{j}", "V", f"FIND v(s{key}f{j}) AT={start:g}n")
            add(f"end{key}f{j}", "V", f"FIND v(s{key}f{j}) AT={end:g}n")
    return out


def deck_name(tag: str) -> str:
    return f"tb_wrmargin_{tag}.klt.spice"


def body(tag: str, pair: tuple[float, float]) -> str:
    base = wp.body(tag, pair).replace(
        "* GENERATED by sim/write-pulse/writepulse.py gen-klt -- do not hand-edit.",
        "* GENERATED by sim/write-pulse/writemargin.py gen-klt -- do not hand-edit.\n"
        "* Plus the far-cell write-margin observers (end of file); in the DUT itself,\n"
        "* bit-line series resistance stays unmodelled.",
    )
    return base.rstrip("\n") + "\n" + "\n".join(split_cell() + fixture(*pair)) + "\n"


def request(tag: str, pair: tuple[float, float], labels: list[str]) -> dict:
    tm = wp.timing(*pair)
    meas = q_probes((f"op{i}", tm["rises"][i] + tm["sample"]) for i, o in enumerate(OPS) if o[6] is not None)
    req = base_request(f"../testbench/{deck_name(tag)}", f"0.02n {tm['end']:g}n", meas)
    req["measurements"] += margin_measures(*pair)
    req["corners"] = corner_units(k for k in wp.matrix_keys() if wp.report_label(*k) in labels)
    return req


def gen_all(out_tb: Path = TB_DIR, out_req: Path = REQ_DIR) -> list[Path]:
    (out_tb / ROW_DUT).write_bytes(ROW_SRC.read_bytes())
    written = [out_tb / ROW_DUT]
    for tag, (pair, labels) in wp.variants(wp.offered()).items():
        tb, rq = out_tb / deck_name(tag), out_req / f"wrmargin_{tag}.json"
        tb.write_text(body(tag, pair))
        rq.write_text(json.dumps(request(tag, pair, labels), indent=2) + "\n")
        written += [tb, rq]
    return written


def grade_case(v: dict, key: str, d: int, start: float, end: float) -> dict:
    """Verdict and headroom (V) for one observed bit slice in one write."""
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
    if rise is None or fall is None or not (start / 1e9 <= rise < fall < end / 1e9):
        return out | {"why": "no complete far-cell wordline pulse in the cycle"}
    out["width"] = (fall - rise) * 1e9
    if vmin >= 0.5 * vdd:
        return out | {"why": "chosen bit line never went low"}
    if None in ladder:
        return out | {"why": "test cell preset or final state not settled"}
    passed = ladder.index(False) if False in ladder else len(ladder)
    if any(ladder[passed:]):
        return out | {"why": "floor ladder is not monotonic"}
    floor = FLOORS[passed - 1]
    # only the unclipped trial writing resolves no headroom, even if it undershoots
    headroom = floor * vdd - vmin if passed > 1 else 0.0
    out |= {"floor": floor, "headroom": headroom}
    if headroom <= 0:
        return out | {"why": "positive headroom not resolved by the ladder"}
    return out | {"status": PASS}


def only_crossings_unreached(corner: dict) -> bool:
    """True for an `error` corner whose transient completed and whose only errors
    are far-cell wordline crossings that ngspice reported as never reached."""
    if corner.get("status") != "error" or corner.get("engine_exit_code") != 0:
        return False
    if corner.get("engine_killed_by_signal") is not None:
        return False
    crossings = {f"far{edge}{case.key}" for case in cases() for edge in ("rise", "fall")}
    bad = [m for m in corner.get("measurements") or [] if m.get("status") == "error"]
    if not bad or any(m.get("name") not in crossings or m.get("value") is not None for m in bad):
        return False
    heads = tuple(f"measurement '{m['name']}' produced no value -- ngspice reported: out of interval " for m in bad)
    return all(
        d.get("code") == "measurement" and str(d.get("message")).startswith(heads)
        for d in corner.get("diagnostics") or [] if d.get("severity") == "error"
    )


def grade(corner: dict, high: float, low: float) -> dict:
    """Grade a corner/clock row on its readback and every sampled transition."""
    klt_status = corner.get("status", "?")
    if klt_status != "pass" and not only_crossings_unreached(corner):
        return {"status": OPEN, "why": f"klt status {klt_status}", "cases": {}, "klt_status": klt_status}
    values = measurement_values(corner)
    windows = {i: (s, e) for i, _, s, e in wp.write_windows(high, low)}
    res = {case.key: grade_case(values, case.key, case.data, *windows[case.op]) for case in cases()}
    readback = grade_ops_corner(corner, OPS)["status"]
    states = [readback] + [c["status"] for c in res.values()]
    status = FAIL if FAIL in states else OPEN if any(s != PASS for s in states) else PASS
    why = "; ".join(f"op {k}: {c['why']}" for k, c in res.items() if c["why"])
    if readback != PASS:
        why = f"readback {readback}" + (f"; {why}" if why else "")
    return {"status": status, "why": why, "cases": res, "klt_status": klt_status}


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


def verify(report: dict, deck: str) -> None:
    wp.verify_netlist(report, deck, extra_includes=(ROW_DUT,))
    # the netlist digests do not cover the `.meas` cards, which the request holds
    if report["environment"].get("request_identity") != request_identity(committed_request(deck)):
        raise ValueError(f"{deck}: missing or mismatched environment.request_identity for the committed request")
    revision = (HERE.parent / "lib" / "pdk_pin.txt").read_text().strip()
    if revision not in MODEL_SHA256:
        raise ValueError(f"{deck}: no model digest for pinned open_pdks {revision}")
    if report["environment"].get("models_lib_sha256") != MODEL_SHA256[revision]:
        raise ValueError(f"{deck}: missing or mismatched environment.models_lib_sha256 for open_pdks {revision}")
    verify_sections(report, deck, MODEL_SHA256[revision])


def verify_sections(report: dict, deck: str, model_sha: str) -> None:
    """Bind each corner to the model sections its committed request selects.

    One model file holds every process section, so its digest does not say
    which corner ran. A corner whose report does not record its sections and
    their library digests cannot be attributed, and the report is refused."""
    units = committed_request(deck)["corners"]["units"]
    sections = {u["process"]["name"]: u["process"]["sections"] for u in units}
    for corner in report["corners"]:
        label = f"{deck}: {corner.get('corner_id')}"
        want = sections.get(corner.get("process"))
        if want is None or corner.get("process_sections") != want:
            raise ValueError(f"{label}: missing or mismatched process_sections, request selects {want}")
        if corner.get("process_section_lib_sha256") != [model_sha] * len(want):
            raise ValueError(f"{label}: missing or mismatched process_section_lib_sha256")


def fold(reports) -> dict:
    """{(label, source): row or None} over every offered clock."""
    bounds = wp.offered()
    by_variant = wp.variants(bounds)
    decks = {deck_name(t): t for t in by_variant}
    by_tag: dict[str, dict] = {}
    for path in reports:
        rep = json.loads(Path(path).read_text())
        deck = Path(str((rep.get("netlist") or {}).get("path"))).name
        tag = decks.get(deck)
        if tag is None or tag in by_tag:
            raise ValueError(f"{path}: not a write-margin variant, or repeated")
        verify(rep, deck)
        by_tag[tag] = wp.index_report(tag, rep["corners"], by_variant[tag][1])
    out = {}
    for label, clocks in bounds.items():
        for src, pair in clocks:
            corner = by_tag.get(wp.variant_tag(*pair), {}).get(label)
            row = {"status": OPEN, "why": "not collected", "cases": {}} if corner is None else grade(corner, *pair)
            out[label, src] = {"pair": pair, **row}
    return out


def table(result: dict) -> list[str]:
    out = [
        "| Corner | Source | CLK high / low (ns) | Verdict | Headroom >= (V) | Limiting write | "
        "Floor passed (xVDD) | Low-line minimum (V) | Far-cell WL above VDD/2, shortest (ns) | Far-cell peak, lowest (V) | Reason |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (label, src), r in result.items():
        cs = r["cases"]
        graded = {k: c for k, c in cs.items() if c["headroom"] is not None}
        worst = min(graded, key=lambda k: graded[k]["headroom"]) if graded else None
        w = graded.get(worst, {})
        widths = [c["width"] for c in cs.values() if c["width"] is not None]
        peaks = [c["peak"] for c in cs.values() if c["peak"] is not None]
        f = lambda x, n=3: "-" if x is None else f"{x:.{n}f}"  # noqa: E731
        # a published lower bound is rounded down (epsilon: binary float noise)
        head = f(math.floor(w["headroom"] * 1000 + 1e-6) / 1000) if r["status"] == PASS else "-"
        out.append(
            f"| `{label}` | {src} | {r['pair'][0]:g} / {r['pair'][1]:g} | **{r['status']}** | {head} | "
            f"{'op ' + worst if worst else '-'} | {f(w.get('floor'))} | {f(w.get('vmin'))} | "
            f"{f(min(widths) if widths else None)} | {f(min(peaks) if peaks else None)} | {r['why'] or '-'} |"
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
