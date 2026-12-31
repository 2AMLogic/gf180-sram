#!/usr/bin/env python3
"""Minimum clock pulse width sweep: klt sim body generator and grader (issue #328).

    pulse.py gen-klt [--load 20ff|layout]             # 9 bodies + 9 requests
    pulse.py check-klt <klt-sim-report.json>          # grade ONE variant's report
    pulse.py grade-set <report.json> [...]            # fold variants -> per-corner minimum

`spec/area-clock-pulse-power-decision.md` records "Minimum clock pulse" as
"shortest `CLK` high/low width at which the macro still completes a correct
read/write, per corner", status *not yet measured*. The only demonstrated
operating point is `CLK` 10 ns high / 10 ns low (`sim/macro-smoke/records/
20261018-082302-37ba562.md`), which is one passing point, not a minimum.

`klt sim`'s corner axes are PVT only, so the swept axis lives outside the
request: one generated body + request per grid point, the `sim/wordline-rc/`
shape. The grid is two 1-D sweeps sharing the 10/10 ns baseline (2 ns
resolution, deliberate):

    high: clk_high in {4, 6, 8, 10, 12, 14} ns at clk_low = 10 ns
    low:  clk_low  in {4, 6, 8, 10}         ns at clk_high = 10 ns

The grid brackets ABOVE 10 ns on purpose: the internal control chain at
`ss_125c_2.97v` already consumes 7.78 ns (write) / 8.68 ns (read) of the high
phase (`sim/macro-smoke/records/20261018-082301-37ba562.md`), so a grid
stopping at 10 ns would report "no passing width" at the slow corners without
having bracketed them.

The macro-smoke timing constants are NOT parameterised on pulse width, and
three of them couple the stimulus schedule to `CLK_HIGH` in ways that would
fabricate a false minimum if swept naively. This generator derives all of them
from the swept pair instead (see `derived()`), and the record states the
derived values per variant so a reader can tell a macro limit from a stimulus
artifact:

    PERIOD = clk_high + clk_low
    SAMPLE = clk_high - 1.0   (Q is probed before CLK falls, as in smoke.py,
                              where the fixed 9.0 ns is only valid while
                              CLK_HIGH > 9.0)
    SETUP  = min(6.0, clk_low - 1.0)  (input transitions happen in the low
                              phase; smoke.py's fixed 6.0 ns violates its own
                              setup discipline once clk_low < 6.0)

Everything else is `sim/macro-smoke/smoke.py`'s own unchanged stimulus,
imported rather than copied (the `sim/access-power/access_power.py` pattern,
#394): its `OPS` table, `FIRST_EDGE` constant and
the circuit body itself, `render_body()` (#837) -- same reduced two-row
array, same 20 fF bit-line stand-in, same 7 sampled words, so results stay
comparable with the 10/10 ns baseline. The inputs are built by smoke.py's
`op_stimulus()`; this bench times its change points from the derived
constants, and `gen_klt()` hands the body its banner, clock and stimulus.
At (10, 10) the derived constants reproduce smoke.py's exactly (PERIOD 20,
SAMPLE 9, SETUP 6), and the generated body is line-for-line its
`tb_macro_write_read.klt.spice` (pinned by `sim/lib/test_min_clock_pulse.py`).

`check-klt` grades one variant's report per corner against that corner's own
VDD (a bit is defined if within 20% of a rail); a variant passes a corner only
if every sampled word matches and no bit is undefined. A corner `klt sim` did
not measure (errored/failed run, missing values) is OPEN, never FAIL: an
unmeasured corner is bench evidence, not a macro failure. A report that
repeats a corner_id is not graded at all, by either command (#839): which row
would win is an accident of row order, so it is an ERROR and exit 1 rather
than a verdict. `grade-set` folds
the per-variant verdicts into the per-corner minimum on each axis: the
smallest grid width that passes AND has no failing or unmeasured point above
it. `>= <max grid>` / `OPEN` are reported as sentinels, never dropped, per
AC2 and the `sim/README.md` append-only rule; a passing width below the
reported minimum (a non-monotonic pass island) is recorded in the note, not
smoothed away.

`gen-klt --load layout` (issue #1010) writes the same nine grid points with the
layout-derived bit-line load of `sim/pex/bitline-load/bitline-load.json`
(`sim/macro-smoke/bl_load.py`'s `standin_layout()`, imported) in place of the
20 fF stand-in, as `tb_min_clk_<tag>_blload.klt.spice` and
`requests/min_clk_<tag>_blload.json`. Bit-line series resistance is not in
either deck. `grade-set` refuses a mix of the two loads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "macro-smoke"))
# The request skeleton, the Q-word grading rule (#388) and the one-row-per-
# corner_id guard (#839, #1043) have a single owner, sim/lib/klt_bench.py;
# its `corners` block is in turn derived from the ratified matrix's own
# owner, sim/lib/corner_matrix.py (#331), exactly as sim/macro-smoke/smoke.py
# does.
from klt_bench import (  # noqa: E402
    DuplicateCornerError,
    base_request,
    grade_ops_corner,
    ops_q_probes,
    print_variant_verdicts,
    refuse_repeated_corners,
)

# The stimulus data and helpers shared with the 10/10 ns baseline are
# imported, not copied (the sim/access-power/access_power.py pattern, #394):
# smoke.py owns the `OPS` table, the timing constants and the circuit body
# (`render_body()`, #837), so none of them can drift. Everything the sweep
# varies stays local: `derived()` below, and the banner, clock and stimulus
# `gen_klt()` hands to that body.
from smoke import (  # noqa: E402  (path-injected import, as access_power.py does)
    FIRST_EDGE,
    OPS,
    op_stimulus,
    render_body,
    standin_20ff,
)
import bl_load  # noqa: E402

HERE = Path(__file__).resolve().parent
TB_DIR = HERE / "testbench"
REQ_DIR = HERE / "requests"

# one checked-in DUT netlist, the macro-smoke bench's; this bench keeps no copy
DUT_INCLUDE = ".include '../../macro-smoke/testbench/sram_256x32.noarray.spice'"

# The swept grid: two 1-D sweeps sharing the 10/10 ns baseline (counted once,
# so 9 distinct variants, not 10). 2 ns resolution is deliberate and is stated
# in the record. Extending to 14 ns on the high axis is what brackets the
# slow corners (see the module docstring).
CLK_LOW_HELD = 10.0
CLK_HIGH_HELD = 10.0
CLK_HIGH_GRID = (4.0, 6.0, 8.0, 10.0, 12.0, 14.0)
CLK_LOW_GRID = (4.0, 6.0, 8.0, 10.0)
# Bit-line load -> file-name suffix. "20ff" is the committed stand-in; "layout"
# is the extracted load (issue #1010).
LOADS = {"20ff": "", "layout": "_blload"}
PreparedLoad = tuple[list[str], Callable[[int, int], list[str]]]
PulseSchedule = tuple[dict[str, float], tuple[float, ...]]


def variant_tag(clk_high: float, clk_low: float) -> str:
    """Grid-point file tag, e.g. (8.0, 10.0) -> `h08_l10`."""
    return f"h{int(clk_high):02d}_l{int(clk_low):02d}"


def parse_variant(tag: str) -> tuple[float, float]:
    m = re.fullmatch(r"h(\d+)_l(\d+)", tag)
    if not m:
        raise ValueError(f"not a variant tag: {tag!r}")
    return (float(m.group(1)), float(m.group(2)))


def _axis_points(axis: str) -> list[tuple[float, float]]:
    """One axis's (clk_high, clk_low) points; both include the 10/10 ns baseline."""
    if axis == "high":
        return [(h, CLK_LOW_HELD) for h in CLK_HIGH_GRID]
    return [(CLK_HIGH_HELD, l) for l in CLK_LOW_GRID]


def grid_points() -> list[tuple[float, float]]:
    """Every swept (clk_high, clk_low); the 10/10 ns baseline appears once."""
    return list(dict.fromkeys(_axis_points("high") + _axis_points("low")))


def derived(clk_high: float, clk_low: float) -> dict[str, float]:
    """The stimulus constants smoke.py holds fixed, derived from the swept pair.

    A sweep that left these fixed would measure the testbench schedule, not
    the macro: SAMPLE must sit inside the high phase (smoke.py's 9.0 ns probe
    is only valid while CLK_HIGH > 9.0), and SETUP must sit inside the low
    phase (its 6.0 ns transitions precede the edge). PERIOD is the edge
    spacing every `.meas ... AT=` time is derived from.
    """
    return {
        "PERIOD": clk_high + clk_low,
        "SAMPLE": clk_high - 1.0,
        "SETUP": min(6.0, clk_low - 1.0),
    }


def edge(i: int, period: float) -> float:
    return FIRST_EDGE + period * i


def prepare_schedule(clk_high: float, clk_low: float) -> PulseSchedule:
    """Return the stimulus constants and one rising edge per operation, in ns."""
    constants = derived(clk_high, clk_low)
    rises = tuple(edge(i, constants["PERIOD"]) for i in range(len(OPS)))
    return constants, rises


def load_banner_and_standin(
    load: str, *, layout_caption: str = "* Same reduced two-row array as sim/macro-smoke, with the layout-derived",
) -> PreparedLoad:
    """Return the load banner and card generator. Both use one snapshot of the layout load."""
    if load == "20ff":
        return [
            "* Same reduced two-row array and 20 fF bit-line stand-in as",
            "* sim/macro-smoke (records stay comparable with the 10/10 ns baseline).",
        ], standin_20ff
    data = bl_load.LOAD_JSON.read_bytes()
    doc = json.loads(data)
    sha = hashlib.sha256(data).hexdigest()
    return [
        layout_caption,
        f"* bit-line load (issue #1010) from {bl_load.LOAD_REL},",
        f"* sha256 {sha}:",
        f"* wire {doc['wire']['deck_ff']} fF per bit line to VSS, plus one off access device per replaced",
        "* row. Bit-line series resistance is NOT modelled.",
    ], bl_load.standin_layout(doc)


def gen_klt(
    clk_high: float, clk_low: float, load: str = "20ff", *,
    prepared_load: PreparedLoad | None = None, schedule: PulseSchedule | None = None,
) -> str:
    """klt sim circuit BODY for one grid point: smoke.py's `render_body()`
    under this variant's banner, clock and stimulus.

    At (10, 10) every non-comment line equals smoke.py's committed
    `tb_macro_write_read.klt.spice` (pinned by test_min_clock_pulse.py).
    """
    if schedule is None:
        schedule = prepare_schedule(clk_high, clk_low)
    constants, rises = schedule
    period, setup = constants["PERIOD"], constants["SETUP"]
    if prepared_load is None:
        prepared_load = load_banner_and_standin(load)
    load_lines, standin = prepared_load
    banner = [
        f"* Minimum clock pulse width, variant {variant_tag(clk_high, clk_low)}",
        f"* (CLK high {clk_high:g} ns / low {clk_low:g} ns) -- klt sim circuit BODY (issue #328).",
        "* GENERATED by sim/min-clock-pulse/pulse.py gen-klt -- do not hand-edit.",
        "*",
        f"* Derived stimulus constants for this variant: PERIOD={period:g},"
        f" SETUP={setup:g}, SAMPLE={constants['SAMPLE']:g} (ns).",
        *load_lines,
    ]
    changes = [0.0] + [rise - setup for rise in rises[1:]]
    stimulus = op_stimulus(OPS, changes)
    pulses = ((rise, clk_high) for rise in rises)
    return render_body(
        banner, stimulus, pulses,
        standin=standin, dut_include=DUT_INCLUDE,
    )


def klt_request(
    clk_high: float, clk_low: float, load: str = "20ff", *, schedule: PulseSchedule | None = None,
) -> dict:
    """The klt sim request for one grid point: the ratified 27-corner matrix
    (via the shared sim/lib/klt_bench.py skeleton), one FIND per sampled Q
    bit, every `.meas ... AT=` time derived from this variant's PERIOD."""
    if schedule is None:
        schedule = prepare_schedule(clk_high, clk_low)
    constants, rises = schedule
    meas = ops_q_probes(OPS, lambda i: rises[i] + constants["SAMPLE"])
    return base_request(
        f"../testbench/tb_min_clk_{variant_tag(clk_high, clk_low)}{LOADS[load]}.klt.spice",
        f"0.02n {rises[-1] + constants['PERIOD']:g}n",
        meas,
    )


# --- grading -----------------------------------------------------------------

PASS, FAIL, OPEN = "PASS", "FAIL", "OPEN"


def grade_corner(corner) -> dict:
    """Grade one corner of a report: the shared OPS-walking grader
    (`klt_bench.grade_ops_corner`, the inverse of its `ops_q_probes`) plus the
    corner's klt status. A corner klt sim did not measure is OPEN with its
    klt status named, never FAIL: an unmeasured corner is bench evidence,
    not a macro failure."""
    v = grade_ops_corner(corner, OPS)
    v["klt_status"] = corner.get("status", "?")
    return v


TB_NAME = re.compile(r"tb_min_clk_(h\d+_l\d+)(_blload)?\.klt\.spice")


def parse_report(
    report, *, netlist_name: re.Pattern[str] = TB_NAME, bench: str = "min-clock-pulse"
) -> tuple[str, str, dict]:
    """One variant report, read once: (variant_tag, bit-line load, report).

    `report` is a decoded report or the path to one. The netlist name is
    matched here alone, so one reading of a file yields both the variant tag
    and the `LOADS` key of its bit-line load. `grade-set` parses every report
    up front and grades those same decoded rows, so its mixed-load check and
    its corner grading can never see two readings of one file (#1049).

    `sim/clk-pattern` shares this reader with its own `netlist_name` (group 1
    the variant tag, group 2 the `LOADS` suffix, if any) and the `bench` name
    a refused report is reported against."""
    rep = report if isinstance(report, dict) else json.loads(Path(report).read_text())
    m = netlist_name.search(rep.get("netlist", {}).get("path", ""))
    if not m:
        raise ValueError(f"report is not a {bench} variant: {rep.get('netlist')}")
    load = next(k for k, s in LOADS.items() if s == (m.group(2) or ""))
    return m.group(1), load, rep


def grade_corners(tag: str, rep: dict) -> dict:
    """{corner_id: verdict} of one decoded report: the corner grading both
    `check-klt` and `grade-set` run.

    A report must carry each corner_id on exactly one row. The verdict map is
    keyed by corner_id, so a repeat would silently keep its LAST row and the
    grade would follow row order -- e.g. a merge of partial collections that
    added a row instead of replacing one. This is where the raw rows are
    first graded, so the repeat is refused here (`klt_bench.refuse_repeated_corners`,
    raising DuplicateCornerError), whether the rows conflict or are identical:
    nothing downstream can see it (#839). A report with fewer corners -- a
    one-corner debug probe -- is valid."""
    refuse_repeated_corners(tag, rep["corners"])
    return {c["corner_id"]: grade_corner(c) for c in rep["corners"]}


def grade_report(report) -> tuple[str, dict]:
    """Grade a whole report; return (variant_tag, {corner_id: verdict})."""
    tag, _, rep = parse_report(report)
    return tag, grade_corners(tag, rep)


def check_klt(report) -> int:
    """Grade one variant's report; print RESULT lines in the repo convention.
    Exit 1 on any FAIL, 2 if only OPEN rows remain, 0 if every corner passed.
    A report repeating a corner_id is not graded: ERROR on stderr, no RESULT
    line, exit 1 (#839)."""
    try:
        tag, verdicts = grade_report(report)
    except DuplicateCornerError as e:
        return e.print_errors()
    fail, open_ = print_variant_verdicts(tag, verdicts)
    return 1 if fail else 2 if open_ else 0


def fold_axis(statuses: dict[float, str]) -> tuple[str, str]:
    """Reduce one corner's validated width-to-verdict map for one axis.
    Returns (display, note). The reported minimum is the smallest grid
    width that passes AND has no failing or unmeasured point above it; a pass
    island below it is recorded in the note, not smoothed. Sentinels per AC2:
    any unmeasured width -> OPEN (the sweep is incomplete at this corner); no
    passing width -> OPEN; smallest passing width == largest grid point ->
    `>= <max grid>` (the grid does not bracket the minimum from above)."""
    unmeas = sorted(w for w, s in statuses.items() if s == OPEN)
    if unmeas:
        return OPEN, f"unmeasured at {[f'{w:g} ns' for w in unmeas]}"
    passing = sorted(w for w, s in statuses.items() if s == PASS)
    if not passing:
        return OPEN, "no passing width in the swept grid"
    last_fail = max((w for w, s in statuses.items() if s != PASS), default=float("-inf"))
    first_above = bisect_right(passing, last_fail)
    if first_above == len(passing):  # the largest grid point failed
        return f">= {last_fail:g} ns", (
            "every passing width has a failing width above it (pass islands);"
            " no bracketed minimum"
        )
    islands, w_star = passing[:first_above], passing[first_above]
    note = ""
    if islands:
        note = "pass island at " + ", ".join(f"{w:g} ns" for w in islands)
    if w_star == passing[-1]:  # passing[-1] is the largest grid point here
        return f">= {w_star:g} ns", (
            (note + "; " if note else "")
            + "smallest passing width is the largest grid point; the grid does not bracket the minimum"
        )
    return f"{w_star:g} ns", note


def grade_set(reports) -> int:
    """Fold per-variant verdicts into the per-corner minimum on each axis.
    Exit 0 if every corner is bracketed on both axes; 2 if any corner carries
    a sentinel (OPEN / >= max) -- recorded evidence, not a crash; 1 on a
    structural problem (a variant off the grid, an axis missing or repeating
    a variant, a corner short of the full variant set, reports disagreeing
    on the corner-id set, or one report repeating a corner id -- refused as
    its corners are graded, #839, since the repeat would collapse to one row
    before the corner sets are compared; or a mix of bit-line loads, refused
    once every report is parsed and before any corner is graded, #1049).
    Every report must carry the same corner-id set, so the supplied variant
    tags are the same under every corner: completeness is therefore a SET
    test against each axis's grid tags ONCE per axis -- never a count, never per
    corner -- so an on-axis off-grid tag cannot substitute for an omitted
    grid point (#365, #382); both axes' tags are validated before anything
    folds, so no MIN line precedes an ERROR."""
    by_tag = {}  # variant_tag -> {corner_id: status}
    seen_axes = {"high": Counter(), "low": Counter()}  # axis -> {tag: count},
    # one increment per report-axis visit (the 10/10 baseline lands on both).
    corner_ids = None  # every report must carry the same corner-id set
    first_tag = None  # the report corner_ids was seeded from (#403)
    sentinels = 0
    parsed = [parse_report(path) for path in reports]
    if len(loads := {load for _, load, _ in parsed}) > 1:
        print(f"ERROR: reports mix bit-line loads: {sorted(loads)}", file=sys.stderr)
        return 1
    for tag, _, rep in parsed:
        try:
            verdicts = grade_corners(tag, rep)
        except DuplicateCornerError as e:
            return e.print_errors()  # nothing has printed yet: no MIN line (#839)
        ids = set(verdicts)
        if corner_ids is None:
            corner_ids = ids
            first_tag = tag
        elif ids != corner_ids:
            # a short corners[] array (e.g. a reduced re-collection patch
            # run) must surface here, not later as a per-corner axis
            # shortfall (#382). Without an expected corner set the code
            # cannot tell which side is short, so the message names both
            # reports -- the current tag and the baseline's -- instead of
            # blaming whichever arrived second (#403).
            parts = []
            if missing := sorted(corner_ids - ids):
                parts.append(f"missing: {missing}")
            if unexpected := sorted(ids - corner_ids):
                parts.append(f"unexpected: {unexpected}")
            print(
                f"ERROR: {tag}: corner set differs from {first_tag}"
                f" ({'; '.join(parts)})",
                file=sys.stderr,
            )
            return 1
        by_tag[tag] = {cid: v["status"] for cid, v in verdicts.items()}
        high, low = parse_variant(tag)
        if low == CLK_LOW_HELD:
            axes = ["high"]  # a high-axis variant (incl. the 10/10 baseline)
        else:
            axes = ["low"]
        if high == CLK_HIGH_HELD and low == CLK_LOW_HELD:
            axes.append("low")  # the shared baseline is the low axis's 10 ns point
        for axis in axes:
            seen_axes[axis][tag] += 1
    # Validation pass: each axis's tag counts once, high before low, checked
    # before anything folds or prints (#382 AC3). Every report carries the
    # same corner set (checked above), so one tally stands for every corner;
    # the diagnostics keep the first sorted corner id as their attribution.
    # With no corner to fold (no reports, or reports with an empty corners[])
    # there is nothing to validate, as before.
    # axis -> {variant_tag: swept width}; the high axis sweeps point[0].
    axis_widths = {
        axis: {variant_tag(*point): point[i] for point in _axis_points(axis)}
        for i, axis in enumerate(("high", "low"))
    }
    cids = sorted(corner_ids or ())
    if cids:
        first_cid = cids[0]
        for axis, widths in axis_widths.items():
            seen = seen_axes[axis]
            want = widths.keys()
            if seen.keys() != want:  # set equality, not a distinct count (#382)
                parts = []
                if missing := sorted(want - seen.keys()):
                    parts.append(f"missing: {missing}")
                if unexpected := sorted(seen.keys() - want):
                    parts.append(f"unexpected: {unexpected}")
                # both halves when both are non-empty (the substitution case
                # has missing and unexpected at once, and the distinct count
                # can equal the grid size -- 6 of 6, still wrong -- so no
                # "N of M" framing here).
                print(
                    f"ERROR: {first_cid}: {axis} axis variant set does not match"
                    f" the grid ({'; '.join(parts)})",
                    file=sys.stderr,
                )
                return 1
            repeated = sorted(t for t, n in seen.items() if n > 1)
            if repeated:
                for tag in repeated:
                    print(
                        f"ERROR: {first_cid}: {axis} axis has {tag} more than once"
                        " (one report per variant)",
                        file=sys.stderr,
                    )
                return 1
    # Fold pass: reached only when both axes' tags are complete, so every
    # corner's derived axis map holds exactly the grid and no structural error can
    # follow a printed MIN line.
    def status_str(m):
        return " ".join(f"{w:g}:{s[0]}" for w, s in sorted(m.items()))

    for cid in cids:
        high, low = (
            {width: by_tag[tag][cid] for tag, width in widths.items()}
            for widths in axis_widths.values()
        )
        high_min, high_note = fold_axis(high)
        low_min, low_note = fold_axis(low)
        sentinels += sum(d == OPEN or d.startswith(">=") for d in (high_min, low_min))
        print(
            f"MIN: {cid} high={high_min} low={low_min}"
            f"  [high {status_str(high)} | low {status_str(low)}]"
        )
        for axis, note in (("high", high_note), ("low", low_note)):
            if note:
                print(f"NOTE: {cid} {axis}: {note}")
    print(
        f"RESULT: grade-set over {len(cids)} corners x {len(reports)} variants"
        f" ({sentinels} sentinel axes: OPEN or >= max grid)"
    )
    return 2 if sentinels else 0


def gen_all(out_tb: Path = TB_DIR, out_req: Path = REQ_DIR, load: str = "20ff") -> list[Path]:
    """Write every grid point's body + request. A pure function of this
    module (and, for the layout load, the committed load file), so re-running
    leaves `git status` clean (idempotency is pinned by the offline test)."""
    prepared_load = load_banner_and_standin(load)
    out_tb.mkdir(parents=True, exist_ok=True)
    out_req.mkdir(parents=True, exist_ok=True)
    written = []
    for high, low in grid_points():
        schedule = prepare_schedule(high, low)
        request = klt_request(high, low, load, schedule=schedule)
        deck_path = out_tb / Path(request["netlist"]).name
        stem = deck_path.name.removeprefix("tb_").removesuffix(".klt.spice")
        request_path = out_req / f"{stem}.json"
        deck_path.write_text(gen_klt(high, low, load, prepared_load=prepared_load, schedule=schedule))
        request_path.write_text(json.dumps(request, indent=2) + "\n")
        written.extend([deck_path, request_path])
    return written


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("gen-klt", help="write all bodies + requests")
    gen.add_argument("--load", choices=sorted(LOADS), default="20ff", help="bit-line load (default: %(default)s)")
    ck = sub.add_parser("check-klt", help="grade one variant's klt sim report")
    ck.add_argument("report")
    gs = sub.add_parser("grade-set", help="fold variant reports into per-corner minimums")
    gs.add_argument("reports", nargs="+")
    a = ap.parse_args()
    if a.cmd == "gen-klt":
        for p in gen_all(load=a.load):
            print(f"wrote {p}")
    elif a.cmd == "check-klt":
        sys.exit(check_klt(a.report))
    else:
        sys.exit(grade_set(a.reports))
