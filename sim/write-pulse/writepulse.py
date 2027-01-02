#!/usr/bin/env python3
"""Write pulse the selected write path receives at the stated CLK bounds (#1006).

    writepulse.py gen-klt                     # bodies + requests + DUT copy
    writepulse.py check-klt <report.json>...  # per-clock, per-corner verdicts + widths

`sim/clk-pattern` measures `wl_en`, upstream of the row decoder. This bench runs
the same reduced-array macro bench (`sim/macro-smoke`, layout-derived bit-line
load) and measures, in each WRITE cycle, how long both inputs of the selected
row driver are above threshold and how long the selected wordline is above
threshold, at 10 %, 50 % and 90 % of VDD. Two clocks per corner are run:

    liberty   the (high, low) pair in the corner's Liberty `min_pulse_width`
    high      the corner's per-corner CLK high minimum, CLK low at 10 ns

A clock is one uniform (high, low) variant; its request carries only the
corners that offer it. The stimulus rule is `sim/clk-pattern`'s:
SETUP = min(6, low - 1), SAMPLE = min(high, 10) - 1 (ns).

A PASS requires a passing KLT solve, matching Q samples, a rise followed by a
fall inside the write cycle at each probe level, and at least 2 ns with both
driver inputs above 50 % of VDD on every write. Reports that declare a netlist
or stimulus replacement, or a corner label that disagrees with the row's
process, supply and temperature, are refused. A completed solve with a word
mismatch is FAIL. Incomplete evidence or a shorter pulse is OPEN. Exit 0 for
all PASS, 1 for any FAIL or refused report, and 2 for OPEN or missing coverage.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _d in ("lib", "macro-smoke", "min-clock-pulse"):
    sys.path.insert(0, str(HERE.parent / _d))
sys.path.insert(0, str(ROOT / "views"))
from corner_matrix import corner_id, corners  # noqa: E402
from klt_bench import (  # noqa: E402
    DuplicateCornerError,
    base_request,
    corner_key,
    corner_units,
    grade_ops_corner,
    matrix_keys,
    matrix_label_keys,
    measurement_values,
    ops_q_probes,
    refuse_repeated_corners,
    report_label,
    write_deck_and_request,
)
from liberty_corner import liberty_corner  # noqa: E402
from record_markdown import (  # noqa: E402
    PULSE_RECORD_LAYOUT,
    RecordError,
    pulse_corner_rows,
    pulse_minimum,
    pulse_result_rows,
)
from pulse import PreparedLoad, load_banner_and_standin, variant_tag  # noqa: E402
from smoke import DUT_INCLUDE, FIRST_EDGE, OPS, op_stimulus, render_body  # noqa: E402

TB_DIR = HERE / "testbench"
REQ_DIR = HERE / "requests"
LIB_DIR = ROOT / "views" / "liberty"
DUT_COPY = "sram_256x32.noarray.spice"

PW_MIN = 2.0  # ns: the far-cell bench's graded driver-input pulse
LEVELS = (10, 50, 90)  # % of VDD
# (op index, selected row) of every write cycle of OPS
WRITES = [(i, o[3] >> 2) for i, o in enumerate(OPS) if o[1] == 0 and o[2] == 0]
ROWS = sorted({r for _, r in WRITES})
PASS, FAIL, OPEN = "PASS", "FAIL", "OPEN"
# report `environment` keys under which KLT simulates other than the hashed files
REPLACEMENTS = ("netlist_overrides", "stimulus")
# Report label -> matrix key, in ratified matrix order. Built once, so
# selecting a variant's corners formats no label.
CORNER_KEY_BY_LABEL = matrix_label_keys()


def nodes(row: int) -> tuple[str, str, str]:
    """The selected row driver's ph input, pl input and wordline output."""
    return f"xdut.xxrow.ph{row // 8}", f"xdut.xxrow.pl{row % 8}", f"xdut.wl{row}"


def probe(kind: str, row: int, level: int) -> str:
    return f"d{level}_{kind}{row}"


def tail() -> list[str]:
    """Analog zero crossings time both inputs above threshold and the wordline."""
    sources = []
    for row in ROWS:
        ph, pl, wl = nodes(row)
        # The lower input voltage is above threshold only while both are high.
        for kind, signal in (("drv", f"min(v({ph}), v({pl}))"), ("wl", f"v({wl})")):
            for level in LEVELS:
                name = probe(kind, row, level)
                sources.append(f"B{name} {name} 0 V='{signal} - {level / 100:g}*v(VDD)'")
    return sources


def liberty_pair(cid: str) -> tuple[float, float]:
    """(high, low) of the corner view's `min_pulse_width` group."""
    text = (LIB_DIR / f"sram_256x32__{liberty_corner(cid)}.lib").read_text()
    found = re.findall(
        r"timing_type : min_pulse_width;\s*rise_constraint \(scalar\) \{\s*values \(\"([\d.]+)\"\);\s*\}"
        r"\s*fall_constraint \(scalar\) \{\s*values \(\"([\d.]+)\"\);",
        text,
    )
    if len(found) != 1:
        raise ValueError(f"{cid}: expected one min_pulse_width group, found {len(found)}")
    return float(found[0][0]), float(found[0][1])


def high_minimums() -> dict[str, float]:
    """label -> the per-corner CLK high minimum (CLK low at 10 ns) of the
    layout-load sweep record. The whole high cell must state a minimum
    (`record_markdown.PULSE_MIN`, the rule the clock-pattern and Liberty
    generators read it by); any other cell raises `RecordError`, so a width
    the sweep did not state is never offered as a clock. Nor is a width the
    row's own high-axis map records as failing: the minimum must follow from
    that map (`record_markdown.pulse_minimum`, the check those two generators
    share, #2701). The low cell and its map are not read.

    Each ratified corner must appear once (`record_markdown.pulse_corner_rows`,
    the check the clock-pattern bench reads the same table by, #2590): a
    second row for a corner raises `RecordError` instead of replacing the
    first, as does a row for any other corner or a corner without a row."""
    out = {}
    record = PULSE_RECORD_LAYOUT
    rows = pulse_result_rows((ROOT / record).read_text(), record)
    for label, (corner_cell, high, high_map, *_) in pulse_corner_rows(rows, record, CORNER_KEY_BY_LABEL):
        where = f"{record}: {corner_cell}"
        stated = pulse_minimum(high, high_map, where, "high")
        if stated is None:
            raise RecordError(f"{where}: cannot read the high width: {high!r}")
        out[label] = float(stated[0])
    return out


def labels() -> list[str]:
    return [report_label(p, v, t) for p, v, t in matrix_keys()]


def offered() -> dict[str, list[tuple[str, tuple[float, float]]]]:
    """label -> [(source, (high, low)), ...], the clocks offered as a bound."""
    highs = high_minimums()
    clocks = {}
    for process, temp, vdd in corners():
        label = report_label(process, vdd, temp)
        cid = corner_id(process, temp, vdd)
        clocks[label] = [("liberty", liberty_pair(cid)), ("high", (highs[label], 10.0))]
    return clocks


def variants(
    clocks_by_label: dict[str, list[tuple[str, tuple[float, float]]]],
) -> dict[str, tuple[tuple[float, float], list[str]]]:
    """tag -> ((high, low), corner labels that offer that clock)."""
    out: dict[str, tuple[tuple[float, float], list[str]]] = {}
    for label, clocks in clocks_by_label.items():
        for _src, pair in clocks:
            out.setdefault(variant_tag(*pair), (pair, []))[1].append(label)
    return dict(sorted(out.items()))


def timing(high: float, low: float) -> dict:
    rises = [FIRST_EDGE + (high + low) * i for i in range(len(OPS))]
    return {
        "rises": rises,
        "setup": min(6.0, low - 1.0),
        "sample": min(high, 10.0) - 1.0,
        "end": rises[-1] + high + low,
    }


def layout_load() -> PreparedLoad:
    return load_banner_and_standin(
        "layout", layout_caption="* Rows 0, 15 and 41 are populated, with the layout-derived",
    )


GENERATOR_LINES = ("* GENERATED by sim/write-pulse/writepulse.py gen-klt -- do not hand-edit.",)


def body(
    tag: str,
    pair: tuple[float, float],
    *,
    prepared_load: PreparedLoad | None = None,
    tm: dict | None = None,
    generator_lines: Sequence[str] = GENERATOR_LINES,
) -> str:
    high, low = pair
    if tm is None:
        tm = timing(high, low)
    if prepared_load is None:
        prepared_load = layout_load()
    load_lines, standin = prepared_load
    banner = [
        "* Write-pulse bench -- klt sim circuit BODY (issue #1006).",
        *generator_lines,
        "*",
        "* The sim/macro-smoke bench probing the selected row driver's input overlap",
        "* and the wordline pulse in every write cycle. The DUT include is",
        "* sram_256x32.noarray.spice, the array-stripped copy of",
        "* design/netlist/sram_256x32.spice.",
        *load_lines,
        "*",
        f"* Variant {tag}: uniform CLK high {high:g} ns / low {low:g} ns.",
    ]
    changes = [0.0] + [r - tm["setup"] for r in tm["rises"][1:]]
    stimulus = op_stimulus(OPS, changes)
    pulses = ((rise, high) for rise in tm["rises"])
    return render_body(
        banner, stimulus, pulses, dut_include=DUT_INCLUDE, ops=OPS, tail=tail(),
        standin=standin,
    )


def write_windows(high: float, low: float, rises: list[float] | None = None):
    """Yield each write's op, row and CLK-rise to next CLK-rise interval (ns)."""
    if rises is None:
        rises = timing(high, low)["rises"]
    for i, row in WRITES:
        yield i, row, rises[i], rises[i] + high + low


def pulse_measures(windows) -> list[dict]:
    """Measure absolute crossing times at each level within the write cycle."""
    out = []
    for i, row, start, end in windows:
        window = f"FROM={start:g}n TO={end:g}n"
        for kind in ("drv", "wl"):
            for level in LEVELS:
                node = probe(kind, row, level)
                for edge in ("rise", "fall"):
                    name = f"{edge}_{kind}{level}_op{i}"
                    out.append({
                        "name": name,
                        "unit": "s",
                        "spice": f".meas tran {name} WHEN v({node})=0 {edge.upper()}=1 {window}",
                    })
    return out


def deck_name(tag: str) -> str:
    return f"tb_wrpulse_{tag}.klt.spice"


def variant_keys(labels: list[str]) -> list:
    """The matrix keys whose report label is in `labels`, in matrix order."""
    return [key for label, key in CORNER_KEY_BY_LABEL.items() if label in labels]


def readback_request(deck: str, tm: dict, corner_labels: list[str]) -> dict:
    """The request both write benches start from: Q readback on the clock
    schedule `tm`, over the corners in `corner_labels`."""
    return base_request(
        f"../testbench/{deck}",
        f"0.02n {tm['end']:g}n",
        ops_q_probes(OPS, lambda i: tm["rises"][i] + tm["sample"]),
        corners=corner_units(variant_keys(corner_labels)),
    )


def request(tag: str, pair: tuple[float, float], corner_labels: list[str], *, tm: dict | None = None) -> dict:
    high, low = pair
    if tm is None:
        tm = timing(high, low)
    req = readback_request(deck_name(tag), tm, corner_labels)
    req["measurements"].extend(pulse_measures(write_windows(high, low, tm["rises"])))
    return req


def gen_all(out_tb: Path = TB_DIR, out_req: Path = REQ_DIR) -> list[Path]:
    prepared_load = layout_load()
    out_tb.mkdir(parents=True, exist_ok=True)
    out_req.mkdir(parents=True, exist_ok=True)
    (out_tb / DUT_COPY).write_bytes((HERE.parent / "macro-smoke" / "testbench" / DUT_COPY).read_bytes())
    written = [out_tb / DUT_COPY]
    for tag, (pair, corner_labels) in variants(offered()).items():
        tm = timing(*pair)
        deck = body(tag, pair, prepared_load=prepared_load, tm=tm)
        req = request(tag, pair, corner_labels, tm=tm)
        written.extend(write_deck_and_request(out_tb, out_req, req, deck))
    return written


def crossings(values: dict, suffix: str, start_ns: float, end_ns: float) -> tuple[float, float] | None:
    """(rise, fall) in seconds, or None unless ordered inside the window."""
    rise = values.get(f"rise_{suffix}")
    fall = values.get(f"fall_{suffix}")
    if rise is None or fall is None or not (start_ns / 1e9 <= rise < fall < end_ns / 1e9):
        return None
    return rise, fall


def pulse_widths_ns(values: dict, suffix: str, start_ns: float, end_ns: float) -> list[float | None]:
    """One write's widths on one node, in LEVELS order. Each higher level's
    interval must lie inside every lower one's; otherwise the levels describe
    different pulses and none of them is usable."""
    found = [crossings(values, f"{suffix.format(level=lv)}", start_ns, end_ns) for lv in LEVELS]
    present = [c for c in found if c is not None]
    if any(not (lo[0] <= hi[0] and hi[1] <= lo[1]) for lo, hi in zip(present, present[1:])):
        return [None] * len(LEVELS)
    # Subtract the reported decimal times so an exact 2 ns pulse meets the floor.
    return [None if c is None else float((Decimal(str(c[1])) - Decimal(str(c[0]))) * 10**9) for c in found]


def grade(corner: dict, high: float, low: float, *, windows: tuple | None = None) -> dict:
    """One corner's verdict and the shortest complete width per probe (ns).
    `windows`, when given, is `write_windows(high, low)` already built."""
    klt_status = corner.get("status", "?")
    if klt_status == "pass":
        values = measurement_values(corner)
        status = grade_ops_corner(corner, OPS, vals=values)["status"]
    else:
        status = OPEN
        values = {}

    if windows is None:
        windows = tuple(write_windows(high, low))
    mins = {}
    for kind in ("drv", "wl"):
        per_write = [
            pulse_widths_ns(values, f"{kind}{{level}}_op{i}", start, end)
            for i, _, start, end in windows
        ]
        for level, widths in zip(LEVELS, zip(*per_write)):
            mins[f"{kind}{level}"] = None if None in widths else min(widths)
    if status == PASS and (None in mins.values() or mins["drv50"] < PW_MIN):
        status = OPEN
    return {"status": status, "klt_status": klt_status, **mins}


def verify_netlist(
    report: dict, deck: str, include_shas: dict[str, str] | None = None, *, extra_includes: tuple[str, ...] = (),
) -> None:
    """Bind the measurements to the variant body, its DUT and any extra includes.

    Pass one `include_shas` dict to every report of a grading invocation: each
    include is read once, when first required, and every report is compared
    against that digest. The body is read per report. The source hashes describe
    the files before any run-time replacement, so a report that declares one is
    refused: the committed requests declare none."""
    env = report.get("environment")
    if not isinstance(env, dict):
        raise ValueError(f"{deck}: missing report environment")
    for key in REPLACEMENTS:
        if key in env:
            raise ValueError(f"{deck}: environment.{key} replaces part of the committed circuit")
    body_sha = sha256((TB_DIR / deck).read_bytes()).hexdigest()
    if env.get("netlist_sha256") != body_sha:
        raise ValueError(f"{deck}: missing or mismatched environment.netlist_sha256")

    closure = env.get("netlist_closure")
    if not isinstance(closure, list):
        raise ValueError(f"{deck}: missing or invalid environment.netlist_closure")
    if include_shas is None:
        include_shas = {}
    expected = {deck: body_sha}
    for name in (DUT_COPY, *extra_includes):
        if name not in include_shas:
            include_shas[name] = sha256((TB_DIR / name).read_bytes()).hexdigest()
        expected[name] = include_shas[name]
    hashes_by_name = {}
    for entry in closure:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            name = Path(entry["path"]).name
            hashes_by_name.setdefault(name, []).append(entry.get("sha256"))
    for name, digest in expected.items():
        if hashes_by_name.get(name) != [digest]:
            raise ValueError(f"{deck}: missing, ambiguous or mismatched netlist closure entry for {name}")
    if len(closure) != len(expected):
        raise ValueError(f"{deck}: unexpected netlist closure entries beyond the committed circuit")


def index_report(tag: str, corners, expected: list[str]) -> dict:
    """{label: row}, matched on the reported process, supply and temperature.
    Refuses a row whose `corner_id` disagrees with those axes, a corner the
    variant does not offer, and a corner carried twice."""
    refuse_repeated_corners(tag, corners)
    wanted = set(variant_keys(expected))
    out = {}
    for c in corners:
        key = corner_key(c)
        label = report_label(*key)
        if c.get("corner_id") != label:
            raise ValueError(f"{tag}: corner_id {c.get('corner_id')} labels a row measured at {label}")
        if key not in wanted:
            raise ValueError(f"{tag}: {label} is not a corner of this variant")
        out[label] = c
    return out


def fold(reports) -> dict:
    """{(label, source): result or None} over every offered clock."""
    bounds = offered()
    by_variant = variants(bounds)
    decks = {deck_name(tag): tag for tag in by_variant}
    by_tag: dict[str, dict] = {}
    include_shas: dict[str, str] = {}
    for rep in reports:
        rep = rep if isinstance(rep, dict) else json.loads(Path(rep).read_text())
        netlist = rep.get("netlist")
        path = netlist.get("path") if isinstance(netlist, dict) else None
        deck = Path(path).name if isinstance(path, str) else ""
        tag = decks.get(deck)
        if tag is None:
            raise ValueError(f"report is not a write-pulse variant: {netlist}")
        if tag in by_tag:
            raise ValueError(f"{tag} appears in more than one report")
        verify_netlist(rep, deck, include_shas)
        by_tag[tag] = index_report(tag, rep["corners"], by_variant[tag][1])
    out = {}
    # Keyed by the numeric pair: variant tags truncate the times to integers.
    windows: dict[tuple[float, float], tuple] = {}
    for label, clocks in bounds.items():
        for src, pair in clocks:
            corner = by_tag.get(variant_tag(*pair), {}).get(label)
            if corner is None:
                out[label, src] = None
                continue
            if pair not in windows:
                windows[pair] = tuple(write_windows(*pair))
            out[label, src] = {"pair": pair, **grade(corner, *pair, windows=windows[pair])}
    return out


def check_klt(reports) -> int:
    try:
        result = fold(reports)
    except DuplicateCornerError as e:
        return e.print_errors()
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    fmt = lambda x: "-" if x is None else f"{x:.3f}"  # noqa: E731
    counts = {PASS: 0, FAIL: 0, OPEN: 0, "MISSING": 0}
    for (label, src), r in result.items():
        if r is None:
            counts["MISSING"] += 1
            print(f"PULSE: {label} {src} MISSING")
            continue
        counts[r["status"]] += 1
        print(
            f"PULSE: {label} {src} clk={r['pair'][0]:g}/{r['pair'][1]:g} {r['status']}"
            f" drv10/50/90={fmt(r['drv10'])}/{fmt(r['drv50'])}/{fmt(r['drv90'])}"
            f" wl10/50/90={fmt(r['wl10'])}/{fmt(r['wl50'])}/{fmt(r['wl90'])} ns"
            f" klt_status={r['klt_status']}"
        )
    print("RESULT: " + " ".join(f"{k}={v}" for k, v in counts.items()))
    return 1 if counts[FAIL] else 2 if counts[OPEN] or counts["MISSING"] else 0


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
    return check_klt(a.reports)


if __name__ == "__main__":
    sys.exit(main())
