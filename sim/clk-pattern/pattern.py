#!/usr/bin/env python3
"""Clock-pattern bench behind spec/clock-pulse-bound-decision.md (issue #1006).

    pattern.py gen-klt                                # bodies + requests + DUT copy
    pattern.py check-klt <klt-sim-report.json> [...]  # grade each report per corner
    pattern.py fold-pairs <report.json> [...]         # per-corner stated pair -> verdict

`sim/min-clock-pulse` swept the `CLK` high and low width separately, the other
phase held at 10 ns. A decision record that states a high AND a low minimum
needs the two applied together, and it has to say what a single altered phase
between normal cycles and a `CEN`-high edge do. Neither was swept (#328's grid
is 1-D), so this bench runs the same reduced-array macro bench as
`sim/macro-smoke` (its `OPS`, `reduced_array()` and 20 fF stand-in, imported
via `sim/min-clock-pulse/pulse.py`) under three clock shapes:

    pair   uniform (high, low) off that 1-D grid, at the corners whose stated
           minimum pair it is: `h06_l04`, `h04_l04`, `h08_l04`, `h08_l06`
    phase  10/10 ns cycles with ONE altered phase each on four cycles: a short
           high (8 ns), a short low (6 ns), a stretched low (100 ns, the clock
           stopped low) and a stretched high (100 ns)
    idle   10/10 ns cycles with a runt `CLK` pulse or no pulse at all on five
           `CEN`-high cycles between an active read and two active reads

A pair variant's request carries only the corners whose stated minimum pair
it is (`corners.units`), except `h08_l06`, which is also the one bound for
every corner and runs at all 27; the two pattern variants carry all 27.

The pair variants also measure the `wl_en` pulse the macro produces in every
active cycle (`wlen_<op>`, the width at VDD/2) and the `CLK` rise to its rise
(`clk_to_wlen_<op>`): a stated minimum `CLK` high must leave a wordline pulse
at least as long as the 2 ns the ratified write margin is measured against
(`spec/write-pulse-width-decision.md`). Both graders enforce that on a pair
variant: a shortest `wl_en` under 2 ns is FAIL, and a width that was not
measured leaves the corner OPEN. The bit lines carry the 20 fF stand-in, so no
result here speaks to the layout-derived load.

`klt sim`'s corner axes are PVT only, so each variant is one generated body +
one request, the `sim/wordline-rc/` shape.

The stimulus constants are `pulse.py`'s `derived()` rule applied per cycle:
`SAMPLE = min(high, 10) - 1.0` (Q is probed before `CLK` falls; a stretched
high keeps the 9 ns probe of a 10 ns cycle) and `SETUP = min(6.0, low - 1.0)`
(input transitions sit inside the low phase that precedes the edge). At a
uniform (10, 10) the body is `pulse.py`'s `h10_l10`, which is line-for-line
the macro-smoke baseline (pinned by `sim/lib/test_clk_pattern.py`).

`render_body()` stays the one writer of the harness cards (#837): a body is
`smoke.render_body()` and then its single `V1CLK` card is replaced by the
per-cycle clock, since `render_body` takes one `clk_high` for every cycle.

`check-klt` grades with the shared OPS walker (`klt_bench.grade_ops_corner`):
a corner passes only if every sampled word matches and no bit is undefined; a
corner `klt sim` did not measure is OPEN, never FAIL. A report repeating a
corner_id is refused, as in `pulse.py` (#839). `fold-pairs` prints, per
corner, the pair the min-clock-pulse record states and the verdict and
`wl_en` widths of the variant that pair names.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "macro-smoke"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "min-clock-pulse"))
from klt_bench import (  # noqa: E402
    DuplicateCornerError,
    base_request,
    corners_block,
    grade_ops_corner,
    matrix_keys,
    measurement_values,
    q_probes,
    refuse_repeated_corners,
    report_label,
)
from pulse import variant_tag  # noqa: E402
from smoke import DUT_INCLUDE, FIRST_EDGE, M32, OPS, TRISE, op_bits, render_body  # noqa: E402

HERE = Path(__file__).resolve().parent
TB_DIR = HERE / "testbench"
REQ_DIR = HERE / "requests"
DUT_COPY = "sram_256x32.noarray.spice"  # copied from sim/macro-smoke/testbench/

NORMAL = 10.0  # ns: the ratified operating point's high and low width
STRETCH = 100.0  # ns: a stretched phase, ten normal phases
WLEN_MIN = 2.0  # ns: the wordline pulse the ratified write margin is measured at

# The minimum (high, low) pair sim/min-clock-pulse/records/20261222-123251-f385d44c.md
# states per corner, as the four distinct pairs of its Result table. The
# offline test re-derives the membership from that table's rows.
PAIRS = {
    "h06_l04": (6.0, 4.0),
    "h04_l04": (4.0, 4.0),
    "h08_l04": (8.0, 4.0),
    "h08_l06": (8.0, 6.0),
}
MIN_HIGH_4 = ("ff/3.300V/-40C", "ff/3.630V/-40C")  # the grid floor, unbracketed from below
MIN_HIGH_8 = (
    "tt/2.970V/125C",
    "ss/2.970V/25C",
    "ss/2.970V/125C",
    "ss/3.300V/125C",
    "ss/3.630V/125C",
)
MIN_LOW_6 = ("ss/2.970V/125C",)
# `h08_l06` is also the one bound for every corner (the largest of each
# stated minimum), so its request carries all 27; each other pair variant's
# request carries only the corners whose stated minimum pair it is.
ENVELOPE = "h08_l06"

# `phase`: (high, low after the fall) per OPS cycle; NORMAL elsewhere.
PHASE = {
    2: (8.0, NORMAL),  # write 3C: one short high phase
    3: (NORMAL, 6.0),  # after read A7: one short low phase, before read 3C's edge
    4: (NORMAL, STRETCH),  # after read 3C: one stretched low (the clock stopped low)
    6: (STRETCH, NORMAL),  # read A7 after mask: one stretched high
}

# `idle`: OPS through "read 3C neighbour", five CEN-high cycles, then two reads.
IDLE_CYCLES = [
    ("idle runt 0.5ns", 0.5),
    ("idle runt 1ns", 1.0),
    ("idle high 10ns after 1ns low", 10.0),  # low before it is 1 ns, see IDLE
    ("idle no edge", None),  # CLK stays low through the cycle
    ("idle short 3ns", 3.0),
]
IDLE_OPS = list(OPS[:8]) + [
    (label, 1, 0, 0xA7, 0x00000000, 0x00000000, None) for label, _ in IDLE_CYCLES
] + [OPS[9], ("read 3C after idle", 0, 1, 0x3C, 0x00000000, M32, 0x12345678)]
IDLE = {8: (0.5, NORMAL), 9: (1.0, 1.0), 10: (10.0, NORMAL), 11: (None, NORMAL), 12: (3.0, NORMAL)}

BANNER = [
    "* Clock-pattern bench -- klt sim circuit BODY (issue #1006).",
    "* GENERATED by sim/clk-pattern/pattern.py gen-klt -- do not hand-edit.",
    "*",
    "* The sim/macro-smoke bench (same reduced two-row array and 20 fF bit-line",
    "* stand-in) under the clock shape named below. The DUT include is",
    "* sram_256x32.noarray.spice, the array-stripped copy of",
    "* design/netlist/sram_256x32.spice. Functional only; see the records' Limits.",
]

TAIL = [
    "Bd_clk d_clk 0 V='v(CLK) > v(VDD)/2 ? 1 : 0'",
    "Bd_wlen d_wlen 0 V='v(xdut.wl_en) > v(VDD)/2 ? 1 : 0'",
]

PASS, FAIL, OPEN = "PASS", "FAIL", "OPEN"


def stated_pair(label: str) -> tuple[float, float]:
    """The (high, low) minimum the min-clock-pulse record states for a corner
    label (`ff/2.970V/-40C`)."""
    high = 4.0 if label in MIN_HIGH_4 else 8.0 if label in MIN_HIGH_8 else 6.0
    return (high, 6.0 if label in MIN_LOW_6 else 4.0)


def ops_of(tag: str) -> list[tuple]:
    return IDLE_OPS if tag == "idle" else list(OPS)


def schedule(tag: str) -> list[tuple]:
    """(high, low after the fall) per cycle of a variant, a cycle being a
    rising edge, its high phase and the low phase up to the next edge (None
    high: no edge at all). A pair variant is uniform; `phase` and `idle`
    alter the cycles their tables name."""
    if tag in PAIRS:
        return [PAIRS[tag]] * len(OPS)
    if tag == "phase":
        return [PHASE.get(i, (NORMAL, NORMAL)) for i in range(len(OPS))]
    if tag == "idle":
        return [IDLE.get(i, (NORMAL, NORMAL)) for i in range(len(IDLE_OPS))]
    raise ValueError(f"not a clk-pattern variant: {tag!r}")


def timing(tag: str) -> dict:
    """Per-cycle schedule resolved to absolute times (ns): the rise of each
    cycle that has a pulse, the input-change time before it, the Q sample
    after it and the tran end (the last cycle's fall plus its low phase, as
    pulse.py's last edge plus one period). Constants follow pulse.py's
    `derived()` per cycle: a cycle's inputs change inside the low phase that
    precedes its edge (the previous cycle's `low`), and its Q is probed
    before its own fall."""
    sched = schedule(tag)
    rises, setups, samples = [], [], []
    t = FIRST_EDGE
    for i, (high, low) in enumerate(sched):
        setups.append(min(6.0, FIRST_EDGE - 1.0) if i == 0 else min(6.0, max(sched[i - 1][1] - 1.0, 0.0)))
        samples.append(min(high, NORMAL) - 1.0 if high is not None else None)
        rises.append(t if high is not None else None)
        if high is not None:
            t += high
        t += low
    for i, op in enumerate(ops_of(tag)):
        if op[6] is not None:
            if rises[i] is None or samples[i] <= 0:
                raise ValueError(f"{tag}: op {i} is sampled but its cycle has no valid high phase")
    return {"rises": rises, "setups": setups, "samples": samples, "end": t}


def pwl(values, rises, setups, vdd="1") -> str:
    """`pulse.pwl` with per-cycle edge and setup times: values is a list of
    0/1 per op -> PWL string, changing at rise(i) - setup(i)."""
    pts = [f"0 {vdd if values[0] else 0}"]
    prev = values[0]
    for i, v in enumerate(values[1:], 1):
        if v != prev:
            t = rises[i] - setups[i]
            pts.append(f"{t:g}n {vdd if prev else 0}")
            pts.append(f"{t + TRISE:g}n {vdd if v else 0}")
            prev = v
    return "PWL(" + " ".join(pts) + ")"


def clk_card(rises, highs) -> str:
    """The `V1CLK` card: render_body's format per cycle, no points for a cycle
    without a pulse."""
    clk = ["0 0"]
    for r, h in zip(rises, highs):
        if h is None:
            continue
        clk += [f"{r:g}n 0", f"{r + TRISE:g}n 1", f"{r + h:g}n 1", f"{r + h + TRISE:g}n 0"]
    return "V1CLK CLK_s 0 PWL(" + " ".join(clk) + ")"


def wlen_measures(tag: str) -> list[dict]:
    """`wl_en` width and `CLK`-rise-to-`wl_en` for every active (CEN=0)
    cycle: the n-th `wl_en` pulse is the n-th active cycle, the n-th `CLK`
    rise the n-th cycle with a pulse."""
    out = []
    sched = schedule(tag)
    rise_n = pulse_n = 0
    for i, op in enumerate(ops_of(tag)):
        if sched[i][0] is not None:
            rise_n += 1
        if op[1]:
            continue
        pulse_n += 1
        out.append(
            {
                "name": f"wlen_op{i}",
                "spice": f".meas tran wlen_op{i} trig v(d_wlen) val=0.5 rise={pulse_n} targ v(d_wlen) val=0.5 fall={pulse_n}",
                "unit": "s",
            }
        )
        out.append(
            {
                "name": f"clk_to_wlen_op{i}",
                "spice": f".meas tran clk_to_wlen_op{i} trig v(d_clk) val=0.5 rise={rise_n} targ v(d_wlen) val=0.5 rise={pulse_n}",
                "unit": "s",
            }
        )
    return out


def body(tag: str) -> str:
    """The klt sim circuit BODY of one variant: smoke.py's `render_body()`
    with the V1CLK card replaced by this variant's per-cycle clock."""
    ops = ops_of(tag)
    tm = timing(tag)
    highs = [h for h, _ in schedule(tag)]
    if tag in PAIRS:
        shape = f"uniform CLK high {highs[0]:g} ns / low {schedule(tag)[0][1]:g} ns"
    else:
        shape = "per-cycle CLK (high, low after the fall) in ns: " + ", ".join(
            f"op{i}={h if h is not None else 'none'}/{low:g}" for i, (h, low) in enumerate(schedule(tag))
        )
    banner = BANNER + [
        "*",
        f"* Variant {tag}: {shape}.",
        "* Derived stimulus constants per cycle (pulse.py's rule):",
        "* SETUP = min(6, low - 1), SAMPLE = min(high, 10) - 1 (ns).",
    ]
    stimulus = {s: pwl(v, tm["rises"], tm["setups"]) for s, v in op_bits(ops).items()}
    text = render_body(banner, stimulus, [r for r in tm["rises"] if r is not None], NORMAL, dut_include=DUT_INCLUDE, ops=ops, tail=TAIL)
    lines = text.split("\n")
    idx = [k for k, line in enumerate(lines) if line.startswith("V1CLK ")]
    if len(idx) != 1:
        raise ValueError(f"{tag}: render_body wrote {len(idx)} V1CLK cards")
    lines[idx[0]] = clk_card(tm["rises"], highs)
    return "\n".join(lines)


def stated_corners(tag: str) -> list[str]:
    """Labels of the ratified corners whose stated minimum pair is `tag`."""
    high, low = PAIRS[tag]
    return [report_label(p, v, t) for p, v, t in matrix_keys() if stated_pair(report_label(p, v, t)) == (high, low)]


def corners_of(tag: str) -> dict:
    """The request's `corners` block: the ratified 27 for a pattern variant
    and for `h08_l06` (which names every corner through `corners.units`), or
    only the corners whose stated minimum pair this pair variant is."""
    block = corners_block()
    if tag not in PAIRS:
        return block
    procs = {p["name"]: p for p in block["process"]}
    units = []
    for p, v, t in matrix_keys():
        if tag == ENVELOPE or report_label(p, v, t) in stated_corners(tag):
            units.append({"process": procs[p], "supply_v": {"vvdd": v}, "temperature_c": t})
    return {"units": units}


def request(tag: str) -> dict:
    """The klt sim request of one variant: the shared skeleton, the OPS
    sample times of this variant's clock, and for a pair variant the `wl_en`
    probes."""
    ops = ops_of(tag)
    tm = timing(tag)
    meas = q_probes(
        (f"op{i}", tm["rises"][i] + tm["samples"][i]) for i, o in enumerate(ops) if o[6] is not None
    )
    req = base_request(
        f"../testbench/tb_clkpat_{tag}.klt.spice",
        f"0.02n {tm['end']:g}n",
        meas,
    )
    if tag in PAIRS:
        req["measurements"] += wlen_measures(tag)
    req["corners"] = corners_of(tag)
    return req


def tags() -> list[str]:
    return list(PAIRS) + ["phase", "idle"]


def gen_all(out_tb: Path = TB_DIR, out_req: Path = REQ_DIR) -> list[Path]:
    """Write every variant's body + request, plus the DUT copy. A pure
    function of this module and the committed DUT copy source."""
    out_tb.mkdir(parents=True, exist_ok=True)
    out_req.mkdir(parents=True, exist_ok=True)
    src = HERE.parent / "macro-smoke" / "testbench" / DUT_COPY
    (out_tb / DUT_COPY).write_bytes(src.read_bytes())
    written = [out_tb / DUT_COPY]
    for tag in tags():
        (out_tb / f"tb_clkpat_{tag}.klt.spice").write_text(body(tag))
        (out_req / f"clkpat_{tag}.json").write_text(json.dumps(request(tag), indent=2) + "\n")
        written += [out_tb / f"tb_clkpat_{tag}.klt.spice", out_req / f"clkpat_{tag}.json"]
    return written


# --- grading -----------------------------------------------------------------

REPORT_TAG = re.compile(r"tb_clkpat_(\w+)\.klt\.spice")


def load_report(report) -> dict:
    if isinstance(report, dict):
        return report
    return json.loads(Path(report).read_text())


def report_tag(rep: dict) -> str:
    m = REPORT_TAG.search(rep.get("netlist", {}).get("path", ""))
    if not m:
        raise ValueError(f"report is not a clk-pattern variant: {rep.get('netlist')}")
    return m.group(1)


def grade_report(report) -> tuple[str, dict]:
    """(variant_tag, {corner_id: verdict}) of one report; a repeated corner_id
    is refused by the shared guard before the map is built (#839). A pair
    report then derives the width names it expects once (#1055) and grades
    each corner's own measurements against them."""
    rep = load_report(report)
    tag = report_tag(rep)
    refuse_repeated_corners(tag, rep["corners"])
    names = wlen_names(tag) if tag in PAIRS and rep["corners"] else []
    verdicts = {}
    for c in rep["corners"]:
        v = grade_ops_corner(c, ops_of(tag))
        v["klt_status"] = c.get("status", "?")
        v["wl"] = widths(c)
        if tag in PAIRS:
            v["status"] = grade_widths(names, v["status"], v["wl"])
        verdicts[c["corner_id"]] = v
    return tag, verdicts


def widths(corner) -> dict:
    """This corner's `wl_en` widths and `CLK`-to-`wl_en` delays in ns (None
    where a measurement is absent or not finite)."""
    vals = measurement_values(corner)
    return {k: (None if vals.get(k) is None else vals[k] * 1e9) for k in vals if k.startswith(("wlen_", "clk_to_wlen_"))}


def wlen_names(tag: str) -> list[str]:
    """The `wl_en` width probes of a pair variant, in cycle order: what its
    request measures and `grade_widths` expects of every corner."""
    return [m["name"] for m in wlen_measures(tag) if m["name"].startswith("wlen_")]


def grade_widths(names, status: str, wl: dict) -> str:
    """A pair variant's verdict with its `wl_en` widths applied to the word
    verdict: any width under WLEN_MIN is FAIL; else a PASS with a width
    missing is OPEN. `names` are the variant's width probes (`wlen_names`),
    each read from the corner's own `wl`."""
    got = [wl.get(n) for n in names]
    if any(x is not None and x < WLEN_MIN for x in got):
        return FAIL
    if status == PASS and any(x is None for x in got):
        return OPEN
    return status


def check_klt(reports) -> int:
    """Grade each report; print RESULT lines per corner and per report. Exit
    1 on any FAIL, 2 if only OPEN rows remain, 0 if every corner passed."""
    any_fail = any_open = False
    for path in reports:
        try:
            tag, verdicts = grade_report(path)
        except DuplicateCornerError as e:
            return e.print_errors()
        fail = open_ = 0
        for cid, v in verdicts.items():
            fail += v["status"] == FAIL
            open_ += v["status"] == OPEN
            extra = f"words_bad={v['words_bad']} unmeasured_bits={v['unmeasured_bits']}"
            if v["status"] == PASS:
                extra += f" undefined_bits={v['undefined_bits']}"
            elif v["status"] == OPEN:
                extra += f" klt_status={v['klt_status']}"
            print(f"RESULT: {cid} {tag} {v['status']} ({extra})")
            if v["wl"]:
                print("WL: " + json.dumps({"corner": cid, "variant": tag, **v["wl"]}))
        print(f"RESULT: {tag} = {'FAIL' if fail else 'OPEN' if open_ else 'PASS'} over {len(verdicts)} corners")
        any_fail |= bool(fail)
        any_open |= bool(open_)
    return 1 if any_fail else 2 if any_open else 0


def fold_pairs(reports) -> int:
    """Per corner: the pair the min-clock-pulse record states, and the
    verdict and `wl_en` widths of the pair variant that names it. A corner is
    COVERED only when that exact variant's report carries it; a corner whose
    stated pair was not run is MISSING, never inferred from a wider pair.
    Exit 0 if all 27 are PASS, 2 if any is OPEN or MISSING, 1 if any FAILs."""
    by_tag: dict[str, dict] = {}
    for path in reports:
        try:
            tag, verdicts = grade_report(path)
        except DuplicateCornerError as e:
            return e.print_errors()
        if tag not in PAIRS:
            print(f"ERROR: {tag} is not a pair variant", file=sys.stderr)
            return 1
        if tag in by_tag:
            print(f"ERROR: {tag} appears in more than one report", file=sys.stderr)
            return 1
        by_tag[tag] = verdicts
    bad = open_ = 0
    for p, vdd, t in matrix_keys():
        label = report_label(p, vdd, t)
        high, low = stated_pair(label)
        tag = variant_tag(high, low)
        v = by_tag.get(tag, {}).get(label)
        if v is None:
            print(f"PAIR: {label} stated=({high:g},{low:g}) variant={tag} MISSING (not run at this corner)")
            open_ += 1
            continue
        wl = {k: x for k, x in v["wl"].items() if k.startswith("wlen_")}
        mine = min((x for x in wl.values() if x is not None), default=None)
        note = "" if mine is None else f" wlen_min={mine:.3f}ns"
        print(f"PAIR: {label} stated=({high:g},{low:g}) variant={tag} {v['status']}{note}")
        bad += v["status"] == FAIL
        open_ += v["status"] == OPEN
    print(f"RESULT: fold-pairs over {len(by_tag)} pair variants ({bad} FAIL, {open_} OPEN or MISSING)")
    return 1 if bad else 2 if open_ else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gen-klt")
    for name in ("check-klt", "fold-pairs"):
        sub.add_parser(name).add_argument("reports", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "gen-klt":
        for p in gen_all():
            print(p)
        return 0
    return check_klt(a.reports) if a.cmd == "check-klt" else fold_pairs(a.reports)


if __name__ == "__main__":
    sys.exit(main())
