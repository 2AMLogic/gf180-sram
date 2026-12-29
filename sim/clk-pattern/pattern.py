#!/usr/bin/env python3
"""Clock-pattern bench behind spec/clock-pulse-bound-decision.md (issue #1006).

    pattern.py gen-klt [--load 20ff|layout]       # bodies + requests + DUT copy
    pattern.py check-klt <klt-sim-report.json> [...]  # grade each report per corner
    pattern.py fold-pairs <report.json> [...]         # per-corner stated pair -> verdict

`sim/min-clock-pulse` swept the `CLK` high and low width separately, the other
phase held at 10 ns. A decision record that states a high AND a low minimum
needs the two applied together, and it has to say what a single altered phase
between normal cycles and a `CEN`-high edge do. Neither was swept (#328's grid
is 1-D), so this bench runs the same reduced-array macro bench as
`sim/macro-smoke` (its `OPS` and `reduced_array()`, imported via
`sim/min-clock-pulse/pulse.py`) under three clock shapes:

    pair   uniform (high, low) off that 1-D grid, at the corners whose stated
           minimum pair it is: `h06_l04`, `h04_l04`, `h08_l04`, `h08_l06`
    phase  10/10 ns cycles with ONE altered phase each on four cycles: a short
           high (8 ns), a short low (6 ns), a stretched low (100 ns, the clock
           stopped low) and a stretched high (100 ns)
    idle   10/10 ns cycles with a runt `CLK` pulse or no pulse at all on five
           `CEN`-high cycles between an active read and two active reads

A pair variant's request carries only the corners whose stated minimum pair
it is (`corners.units`), except `h08_l06` (the largest stated high with the
largest stated low), which is run at all 27 corners as a tested pair, not a
bound (at the layout-derived load it fails at `ss/2.970V/125C`); the two
pattern variants carry all 27.

The pair variants also measure the `wl_en` pulse the macro produces in every
active cycle (`wlen_op<op>`, the width at VDD/2) and the `CLK` rise to its rise
(`clk_to_wlen_<op>`): a stated minimum `CLK` high must leave a wordline pulse
at least as long as the 2 ns the ratified write margin is measured against
(`spec/write-pulse-width-decision.md`). Both graders enforce that on a pair
variant: a shortest `wl_en` under 2 ns is FAIL, and a width that was not
measured leaves the corner OPEN.

`klt sim`'s corner axes are PVT only, so each variant is one generated body +
one request, the `sim/wordline-rc/` shape.

**Bit-line load** (`--load`, issue #1010). `20ff` is the committed deck set:
each bit line carries the 20 fF stand-in. `layout` writes the four pair
variants with the layout-derived load of `sim/pex/bitline-load/bitline-load.json`
(`bl_load.standin_layout()`, as `pulse.py gen-klt --load layout`) as
`tb_clkpat_<tag>_blload.klt.spice` and `requests/clkpat_<tag>_blload.json`;
the `phase` and `idle` shapes are not generated at that load. Each load's
stated pairs are read from that load's own min-clock-pulse record
(`PULSE_RECORDS`), so a pair variant runs the pairs the sweep at the same load
states; `fold-pairs` refuses a mix of the two loads.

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
corner `klt sim` did not measure is OPEN, never FAIL. On a pair variant the
wordline pulse is graded too. A report repeating a corner_id is refused, as in
`pulse.py` (#839). `fold-pairs` prints, per corner, the pair the load's
min-clock-pulse record states and the verdict and `wl_en` widths of the
variant that pair names.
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
    pwl,
    q_probes,
    refuse_repeated_corners,
    report_label,
)
from record_markdown import PULSE_RECORD, PULSE_RECORD_LAYOUT, pulse_result_rows  # noqa: E402
from pulse import LOADS as _PULSE_LOADS  # noqa: E402
from pulse import load_banner as pulse_load_banner  # noqa: E402
from pulse import variant_tag  # noqa: E402
from smoke import DUT_INCLUDE, FIRST_EDGE, M32, OPS, TRISE, op_bits, render_body, standin_20ff  # noqa: E402
import bl_load  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TB_DIR = HERE / "testbench"
REQ_DIR = HERE / "requests"
DUT_COPY = "sram_256x32.noarray.spice"  # copied from sim/macro-smoke/testbench/

NORMAL = 10.0  # ns: the ratified operating point's high and low width
STRETCH = 100.0  # ns: a stretched phase, ten normal phases
WLEN_MIN = 2.0  # ns: the wordline pulse the ratified write margin is measured at

# The distinct (high, low) pairs a min-clock-pulse record states, as the four
# pair variants. The offline test re-derives the membership from each load's
# record.
PAIRS = {
    "h06_l04": (6.0, 4.0),
    "h04_l04": (4.0, 4.0),
    "h08_l04": (8.0, 4.0),
    "h08_l06": (8.0, 6.0),
}
# `h08_l06` (the largest of each stated minimum) is tested at all 27 corners,
# so its request carries all of them; each other pair variant's request
# carries only the corners whose stated minimum pair it is. It is a tested
# pair, not a bound: at the layout-derived load it fails at `ss/2.970V/125C`.
ENVELOPE = "h08_l06"

# Bit-line load -> file-name suffix (pulse.LOADS) and the min-clock-pulse
# record whose Result table states each corner's minimum pair at that load.
LOADS = dict(_PULSE_LOADS)
PULSE_RECORDS = {
    "20ff": PULSE_RECORD,
    "layout": PULSE_RECORD_LAYOUT,
}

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

# A record cell stating a minimum: the width, and the sweep's own floor marker.
_MIN_CELL = re.compile(r"^(\d+) ns( \(grid floor\))?$")


def recorded_pairs(load: str) -> dict[str, tuple[float, float] | None]:
    """label -> (high, low) the load's min-clock-pulse record states, read
    from its Result table (`record_markdown.pulse_result_rows`, the one
    lookup the Liberty generator and the timing renderer share); None where
    the record states no width on an axis (its `OPEN` / `>= <max grid>`
    sentinels), which is never presented as a minimum."""
    rel = PULSE_RECORDS[load]
    pairs: dict[str, tuple[float, float] | None] = {}
    for label, high, _hmap, low, _lmap in pulse_result_rows(ROOT / rel, rel):
        mh, ml = _MIN_CELL.match(high), _MIN_CELL.match(low)
        pairs[label.strip("`")] = (float(mh.group(1)), float(ml.group(1))) if mh and ml else None
    return pairs


def stated_pair(label: str, load: str = "20ff") -> tuple[float, float] | None:
    """The (high, low) minimum the load's min-clock-pulse record states for a
    corner label (`ff/2.970V/-40C`), or None where it states none."""
    return recorded_pairs(load)[label]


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


def bench_banner(load: str) -> list[str]:
    """The bench's banner, naming its bit-line load. `20ff` is the committed
    banner; the layout-derived load is named by `pulse.py`'s own load lines
    (the load file, its sha256, and that series resistance is not modelled),
    so the two benches state one load the same way."""
    if load == "20ff":
        return BANNER
    return BANNER[:3] + [
        "* The sim/macro-smoke bench under the clock shape named below, its bit lines",
        "* at the load named after it. The DUT include is",
        *BANNER[6:],
        *pulse_load_banner(load),
    ]


def standin(load: str):
    """`reduced_array()`'s bit-line stand-in of one load."""
    return standin_20ff if load == "20ff" else bl_load.standin_layout(bl_load.load_doc())


def body(tag: str, load: str = "20ff") -> str:
    """The klt sim circuit BODY of one variant: smoke.py's `render_body()`
    with the V1CLK card replaced by this variant's per-cycle clock.

    Each input changes at `rises[i] - setups[i]`, the time `timing()` gives
    cycle i. A cycle without an edge has no such time, and no input changes
    in one (pinned by the offline test), so its breakpoint carries 0."""
    ops = ops_of(tag)
    tm = timing(tag)
    highs = [h for h, _ in schedule(tag)]
    if tag in PAIRS:
        shape = f"uniform CLK high {highs[0]:g} ns / low {schedule(tag)[0][1]:g} ns"
    else:
        shape = "per-cycle CLK (high, low after the fall) in ns: " + ", ".join(
            f"op{i}={h if h is not None else 'none'}/{low:g}" for i, (h, low) in enumerate(schedule(tag))
        )
    banner = bench_banner(load) + [
        "*",
        f"* Variant {tag}: {shape}.",
        "* Derived stimulus constants per cycle (pulse.py's rule):",
        "* SETUP = min(6, low - 1), SAMPLE = min(high, 10) - 1 (ns).",
    ]
    changes = [0.0] + [r - s if r is not None else 0.0 for r, s in zip(tm["rises"][1:], tm["setups"][1:])]
    stimulus = {s: pwl(list(zip(changes, vals)), TRISE) for s, vals in op_bits(ops).items()}
    text = render_body(banner, stimulus, [r for r in tm["rises"] if r is not None], NORMAL, dut_include=DUT_INCLUDE, ops=ops, tail=TAIL, standin=standin(load))
    lines = text.split("\n")
    idx = [k for k, line in enumerate(lines) if line.startswith("V1CLK ")]
    if len(idx) != 1:
        raise ValueError(f"{tag}: render_body wrote {len(idx)} V1CLK cards")
    lines[idx[0]] = clk_card(tm["rises"], highs)
    return "\n".join(lines)


def stated_corners(tag: str, load: str = "20ff") -> list[str]:
    """Labels of the ratified corners whose stated minimum pair (at this
    load) is `tag`, in matrix order; a corner the record states no pair for
    is in none."""
    pairs = recorded_pairs(load)
    return [report_label(p, v, t) for p, v, t in matrix_keys() if pairs.get(report_label(p, v, t)) == PAIRS[tag]]


def corners_of(tag: str, load: str = "20ff") -> dict:
    """The request's `corners` block: the ratified 27 for a pattern variant
    and for `h08_l06` (which names every corner through `corners.units`), or
    only the corners whose stated minimum pair this pair variant is."""
    block = corners_block()
    if tag not in PAIRS:
        return block
    procs = {p["name"]: p for p in block["process"]}
    stated = set(stated_corners(tag, load))
    units = []
    for p, v, t in matrix_keys():
        if tag == ENVELOPE or report_label(p, v, t) in stated:
            units.append({"process": procs[p], "supply_v": {"vvdd": v}, "temperature_c": t})
    return {"units": units}


def request(tag: str, load: str = "20ff") -> dict:
    """The klt sim request of one variant: the shared skeleton, the OPS
    sample times of this variant's clock, and for a pair variant the `wl_en`
    probes."""
    ops = ops_of(tag)
    tm = timing(tag)
    meas = q_probes(
        (f"op{i}", tm["rises"][i] + tm["samples"][i]) for i, o in enumerate(ops) if o[6] is not None
    )
    req = base_request(
        f"../testbench/tb_clkpat_{tag}{LOADS[load]}.klt.spice",
        f"0.02n {tm['end']:g}n",
        meas,
    )
    if tag in PAIRS:
        req["measurements"] += wlen_measures(tag)
    req["corners"] = corners_of(tag, load)
    return req


def tags(load: str = "20ff") -> list[str]:
    """The variants generated at one load: at 20 fF every shape; at the
    layout-derived load the pair variants, the ones that apply the stated
    pairs together (issue #1010; `phase` and `idle` are not generated at
    that load)."""
    return list(PAIRS) if load == "layout" else list(PAIRS) + ["phase", "idle"]


def gen_all(out_tb: Path = TB_DIR, out_req: Path = REQ_DIR, load: str = "20ff") -> list[Path]:
    """Write every variant's body + request at one load, plus the DUT copy. A
    pure function of this module, the committed DUT copy source and (at the
    layout-derived load) the committed load file."""
    out_tb.mkdir(parents=True, exist_ok=True)
    out_req.mkdir(parents=True, exist_ok=True)
    src = HERE.parent / "macro-smoke" / "testbench" / DUT_COPY
    (out_tb / DUT_COPY).write_bytes(src.read_bytes())
    written = [out_tb / DUT_COPY]
    for tag in tags(load):
        stem = f"clkpat_{tag}{LOADS[load]}"
        (out_tb / f"tb_{stem}.klt.spice").write_text(body(tag, load))
        (out_req / f"{stem}.json").write_text(json.dumps(request(tag, load), indent=2) + "\n")
        written += [out_tb / f"tb_{stem}.klt.spice", out_req / f"{stem}.json"]
    return written


# --- grading -----------------------------------------------------------------

REPORT_TAG = re.compile(r"tb_clkpat_(\w+?)(_blload)?\.klt\.spice")


def load_report(report) -> dict:
    if isinstance(report, dict):
        return report
    return json.loads(Path(report).read_text())


def report_variant(rep: dict) -> tuple[str, str]:
    """(variant_tag, load) of one report, from its netlist path: the load is
    the deck's `_blload` suffix (`LOADS`)."""
    m = REPORT_TAG.search(rep.get("netlist", {}).get("path", ""))
    if not m:
        raise ValueError(f"report is not a clk-pattern variant: {rep.get('netlist')}")
    load = next(k for k, s in LOADS.items() if s == (m.group(2) or ""))
    return m.group(1), load


def report_tag(rep: dict) -> str:
    """The variant as its deck's name carries it, load suffix included
    (`h06_l04_blload`): how RESULT lines name a report."""
    tag, load = report_variant(rep)
    return tag + LOADS[load]


def grade_report(report) -> tuple[str, dict]:
    """(variant_tag, {corner_id: verdict}) of one report; a repeated corner_id
    is refused by the shared guard before the map is built (#839). A pair
    report then derives the width names it expects once (#1055) and grades
    each corner's own measurements against them."""
    rep = load_report(report)
    tag, _ = report_variant(rep)
    refuse_repeated_corners(report_tag(rep), rep["corners"])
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
        name = report_tag(load_report(path))
        fail = open_ = 0
        for cid, v in verdicts.items():
            fail += v["status"] == FAIL
            open_ += v["status"] == OPEN
            extra = f"words_bad={v['words_bad']} unmeasured_bits={v['unmeasured_bits']}"
            if v["status"] == PASS:
                extra += f" undefined_bits={v['undefined_bits']}"
            elif v["status"] == OPEN:
                extra += f" klt_status={v['klt_status']}"
            print(f"RESULT: {cid} {name} {v['status']} ({extra})")
            if v["wl"]:
                print("WL: " + json.dumps({"corner": cid, "variant": name, **v["wl"]}))
        print(f"RESULT: {name} = {'FAIL' if fail else 'OPEN' if open_ else 'PASS'} over {len(verdicts)} corners")
        any_fail |= bool(fail)
        any_open |= bool(open_)
    return 1 if any_fail else 2 if any_open else 0


def fold_pairs(reports) -> int:
    """Per corner: the pair the min-clock-pulse record of the reports' load
    states, and the verdict and `wl_en` widths of the pair variant that names
    it. A corner is COVERED only when that exact variant's report carries it;
    a corner whose stated pair was not run is MISSING, never inferred from a
    wider pair, and a corner the record states no pair for (a sentinel width)
    is UNSTATED, never given one. Reports of both loads are refused: the
    pairs stated at one load are not the other's. Exit 0 if all 27 are PASS,
    2 if any is OPEN, MISSING or UNSTATED, 1 if any FAILs."""
    by_tag: dict[str, dict] = {}
    load = None
    for path in reports:
        try:
            rep = load_report(path)
            if load is None:
                load = report_variant(rep)[1]
            elif report_variant(rep)[1] != load:
                print(f"ERROR: {report_tag(rep)} is at the {report_variant(rep)[1]} load, the others at {load}", file=sys.stderr)
                return 1
            tag, verdicts = grade_report(rep)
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
        pair = stated_pair(label, load)
        if pair is None:
            print(f"PAIR: {label} stated=none UNSTATED (the record states no width for this corner)")
            open_ += 1
            continue
        high, low = pair
        tag = variant_tag(high, low)
        v = by_tag.get(tag, {}).get(label)
        if v is None:
            print(f"PAIR: {label} stated=({high:g},{low:g}) variant={tag} MISSING (not run at this corner)")
            open_ += 1
            continue
        wl = {k: x for k, x in v["wl"].items() if k.startswith("wlen_")}
        mine = min((x for x in wl.values() if x is not None), default=None)
        note = "" if mine is None else f" wlen_min={mine:.3f}ns"
        print(f"PAIR: {label} stated=({high:g},{low:g}) variant={tag}{LOADS[load]} {v['status']}{note}")
        bad += v["status"] == FAIL
        open_ += v["status"] == OPEN
    print(
        f"RESULT: fold-pairs over {len(by_tag)} pair variants at the {load} load"
        f" ({bad} FAIL, {open_} OPEN, MISSING or UNSTATED)"
    )
    return 1 if bad else 2 if open_ else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("gen-klt", help="write the bodies + requests of one bit-line load")
    gen.add_argument("--load", choices=sorted(LOADS), default="20ff", help="bit-line load (default: %(default)s)")
    for name in ("check-klt", "fold-pairs"):
        sub.add_parser(name).add_argument("reports", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "gen-klt":
        for p in gen_all(load=a.load):
            print(p)
        return 0
    return check_klt(a.reports) if a.cmd == "check-klt" else fold_pairs(a.reports)


if __name__ == "__main__":
    sys.exit(main())
