#!/usr/bin/env python3
"""Generate the Liberty timing views of the 256 x 32 1RW SRAM macro (issue #200).

    python3 views/gen_liberty.py [--out-dir DIR] [--timing-record PATH]

writes, under ``DIR`` (default: this repository's ``views/``),
* ``liberty/sram_256x32__<corner>.lib`` -- one NLDM Liberty per shipped corner,
  named by the rule of ``spec/macro-interface-decision.md``
  (``<macro>__<process>_<temp>_<volt>``, e.g. ``sram_256x32__ff_n40C_2v97``);
* ``reports/sram_256x32.liberty-coverage.json`` -- every ratified corner as
  shipped or omitted with the record's own reason, and the record row behind
  every number written.

and removes a ``liberty/sram_256x32__*.lib`` it did not write this run, so a
corner that stops shipping never leaves a stale file behind. The output is
byte-deterministic: nothing in it depends on the time of day or on where the
checkout sits (``views/check_liberty.py --fresh`` regenerates and diffs).

## Why this reads the record and not the raw reports

Every number comes from the append-only evidence record
``sim/macro-timing/records/20261207-161405-0f6deee1.md`` (issue #559), the
graded form of the ``klt sim`` reports, and from the CLK pulse-width sweep
``sim/min-clock-pulse/records/20261115-010427-185a422.md`` (issue #328) that
the timing record reuses. Re-grading the raw reports is
``sim/macro-timing/timing.py``'s job, not a view generator's. The record is
parsed defensively: a table whose shape is not the one relied on, a corner
that appears twice or not at all, a summary line that disagrees with its own
table, and a pulse table that is not exactly the ratified matrix (#585) all
fail the run; nothing is dropped silently.

## Which corners ship

A corner ships only when every deck the #200 acceptance criteria need --
``clkq_c20`` and ``clkq_c100`` (clock-to-Q at the two measured ``Q`` loads)
and the eight ``arc_*`` setup/hold decks -- carries a *clean* PASS row for
it: a complete sweep whose bracket has no note, a CLK-to-Q row with every arc
timed and no glitch. Every other ratified corner is written to the coverage
report as omitted with the record's own text for each deck it lacks, so
nothing is back-filled.

## Which end of a bracket is written

The record gives ``-0.40 < T_su <= -0.30 ns`` for a setup sweep and
``+0.30 < T_h <= +0.40 ns`` for a hold sweep. The closed end is the measured
pass bound and is the conservative choice for both: for setup the latest
arrival that passed (a larger ``T_su`` asks more of the input), for hold the
earliest departure that passed (a larger ``T_h`` asks more). The open end is
the first failing grid point and claims more than was measured. Clock-to-Q
is the last 50 % crossing delay, the slowest over every ``Q`` bit and timed
read (the record's own advice: take the last), at each measured load. A
minimum pulse width is the smallest swept width that passed, which
over-constrains the floor-limited corners and is marked as such in the
coverage report.

## Table shape: what was measured, stated

One input slew (the bench's 0.1 ns linear ramp, 0 to 100 % of VDD, which is
0.08 ns at this library's 10-90 % thresholds) and two ``Q`` loads (20 and
100 fF per bit) were measured, so ``cell_rise`` / ``cell_fall`` are one-row,
two-column tables and every constraint is a scalar; the header says so.
Nothing is extrapolated: no ``rise_transition`` / ``fall_transition`` (the
record measures no ``Q`` slew), no pin ``capacitance``, no
``max_capacitance``, no ``min_period`` (no cycle time is ratified,
``spec/macro-interface-decision.md``).

## Which arcs, under which condition

Each ``timing()`` group carries the state the deck measured it under as its
``when``: ``A`` and ``CEN`` were measured separately in read mode (``GWEN``
high) and write mode (``GWEN`` low), ``D`` and ``WEN`` in write mode only,
``GWEN`` with ``CEN`` low. Only the transition a deck exercised gets a
constraint table -- ``CEN`` setup for its fall and hold for its rise, ``D``
setup for a rise and hold for a fall, ``WEN`` the reverse -- because the
record lists the opposite polarity as not exercised; a reader then reports no
check for that polarity. The record's "Exercised patterns" rows are pinned
here, so a deck that changes what it exercises fails this generator instead
of writing the wrong polarity.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

sys.path.insert(0, str(ROOT / "sim" / "lib"))

from corner_matrix import corners, corner_id, corner_ids  # noqa: E402

MACRO = "sram_256x32"
TIMING_RECORD = "sim/macro-timing/records/20261207-161405-0f6deee1.md"
PULSE_RECORD = "sim/min-clock-pulse/records/20261115-010427-185a422.md"
INTERFACE_DECISION = "spec/macro-interface-decision.md"
LEF = "views/sram_256x32.lef"
LIB_SUBDIR = "liberty"
COVERAGE_REPORT = "reports/sram_256x32.liberty-coverage.json"
SCHEMA = "gf180-sram/liberty-coverage/1"
CLKQ_DECKS = ("clkq_c20", "clkq_c100")
CLKQ_LOAD_PF = {"clkq_c20": "0.020", "clkq_c100": "0.100"}
ARC_DECKS = (
    "arc_a_r",
    "arc_a_w",
    "arc_cen_r",
    "arc_cen_w",
    "arc_gwen_r",
    "arc_gwen_w",
    "arc_d",
    "arc_wen",
)
REQUIRED_DECKS = CLKQ_DECKS + ARC_DECKS
ARC_TITLE = {
    "arc_a_r": "A (read, GWEN=1)",
    "arc_a_w": "A (write, GWEN=0)",
    "arc_cen_r": "CEN (read)",
    "arc_cen_w": "CEN (write)",
    "arc_gwen_r": "GWEN (read)",
    "arc_gwen_w": "GWEN (write)",
    "arc_d": "D (write)",
    "arc_wen": "WEN (write, per-bit)",
}
CLKQ_HEAD = [
    "Corner",
    "words",
    "CLK-to-Q rise (ns)",
    "CLK-to-Q fall (ns)",
    "arcs timed",
    "multi-crossing arcs",
    "glitch arcs",
    "missing arcs",
    "unmeasured arcs",
    "verdict",
]
PULSE_HEAD = [
    "Corner",
    "min CLK high (ns)",
    "high-axis map",
    "min CLK low (ns)",
    "low-axis map",
]
PULSE_REUSE_HEAD = [
    "Corner",
    "min CLK high",
    "high-axis map (ns:P/F)",
    "min CLK low",
    "low-axis map (ns:P/F)",
]
SUMMARY_SECTION = "Decks and collection"
CONDITIONS_SECTION = (
    "Characterization conditions (what every number below is measured under)"
)
EXERCISED_SECTION = "Exercised patterns (what each setup / hold bracket covers)"
PULSE_REUSE_SECTION = "External `CLK` high / low width (reused from `sim/min-clock-pulse`, 2 ns grid, 4 ns floor)"
EXERCISED = {
    "`A` (read, write)": (
        "the whole address moves `0xA7 <-> 0x3C` as a group",
        "the whole address moves `0xA7 <-> 0x3C` as a group",
    ),
    "`CEN`, `GWEN`": (
        "`CEN` falls, `GWEN` read rises / write falls",
        "hold: leaves it",
    ),
    "`D` (write)": ("setup: `D[i]` rises `0 -> 1`", "hold: `D[i]` falls `1 -> 0`"),
    "`WEN` (write)": (
        "setup: `WEN[i]` falls `1 -> 0`",
        "hold: `WEN[i]` rises `0 -> 1`",
    ),
}
CONDITIONS = ("`CLK` 10 ns high / 10 ns low", "0.1 ns linear ramps")
CONSTRAINT_ARCS = (
    (
        "A",
        "setup_rising",
        "!CEN & GWEN",
        (
            ("rise_constraint", "arc_a_r", "setup"),
            ("fall_constraint", "arc_a_r", "setup"),
        ),
    ),
    (
        "A",
        "hold_rising",
        "!CEN & GWEN",
        (
            ("rise_constraint", "arc_a_r", "hold"),
            ("fall_constraint", "arc_a_r", "hold"),
        ),
    ),
    (
        "A",
        "setup_rising",
        "!CEN & !GWEN",
        (
            ("rise_constraint", "arc_a_w", "setup"),
            ("fall_constraint", "arc_a_w", "setup"),
        ),
    ),
    (
        "A",
        "hold_rising",
        "!CEN & !GWEN",
        (
            ("rise_constraint", "arc_a_w", "hold"),
            ("fall_constraint", "arc_a_w", "hold"),
        ),
    ),
    ("CEN", "setup_rising", "GWEN", (("fall_constraint", "arc_cen_r", "setup"),)),
    ("CEN", "hold_rising", "GWEN", (("rise_constraint", "arc_cen_r", "hold"),)),
    ("CEN", "setup_rising", "!GWEN", (("fall_constraint", "arc_cen_w", "setup"),)),
    ("CEN", "hold_rising", "!GWEN", (("rise_constraint", "arc_cen_w", "hold"),)),
    (
        "GWEN",
        "setup_rising",
        "!CEN",
        (
            ("rise_constraint", "arc_gwen_r", "setup"),
            ("fall_constraint", "arc_gwen_w", "setup"),
        ),
    ),
    (
        "GWEN",
        "hold_rising",
        "!CEN",
        (
            ("fall_constraint", "arc_gwen_r", "hold"),
            ("rise_constraint", "arc_gwen_w", "hold"),
        ),
    ),
    ("D", "setup_rising", "!CEN & !GWEN", (("rise_constraint", "arc_d", "setup"),)),
    ("D", "hold_rising", "!CEN & !GWEN", (("fall_constraint", "arc_d", "hold"),)),
    ("WEN", "setup_rising", "!CEN & !GWEN", (("fall_constraint", "arc_wen", "setup"),)),
    ("WEN", "hold_rising", "!CEN & !GWEN", (("rise_constraint", "arc_wen", "hold"),)),
)
SIGNAL_PINS = ("A", "CEN", "GWEN", "CLK", "D", "WEN", "Q")
CLKQ_WHEN = "!CEN & GWEN"
LIB_TEMP = {"-40": "n40C", "25": "025C", "125": "125C"}
INPUT_SLEW_NS = "0.080"


class RecordError(ValueError):
    """The record does not have the shape this generator relies on."""


_SPEC_ROW = re.compile(
    r"^\| `(?P<sim>\w+_-?\d+c_[\d.]+v)` \| `(?P<lib>\w+)` \| (?P<volt>[\d.]+) \| (?P<partner>[^|]+) \|$"
)
_CORNER_PARTS = re.compile(r"(\w+)_(-?\d+)c_([\d.]+)v")


def liberty_corner(cid: str) -> str:
    """The Liberty corner name of `spec/macro-interface-decision.md`'s rule."""
    process, temp, vdd = _CORNER_PARTS.fullmatch(cid).groups()
    return f"{process}_{LIB_TEMP[temp]}_{vdd.replace('.', 'v')}"


def interface_mapping(path: Path) -> dict[str, dict]:
    """The decision record's 27-row table as {sim corner id: {liberty, volt, partner}}.
    The rule is applied to the ratified matrix and every result must be a row
    of the table with the same Liberty name, so the spec stays the owner of
    the mapping and a drift between the two fails here.
    """
    rows = {}
    for line in path.read_text().splitlines():
        m = _SPEC_ROW.match(line.strip())
        if m:
            rows[m.group("sim")] = {
                "liberty": m.group("lib"),
                "volt": m.group("volt"),
                "partner": m.group("partner").strip().replace("\u2212", "-"),
            }
    for process, temp, vdd in corners():
        cid = corner_id(process, temp, vdd)
        row = rows.get(cid)
        if row is None:
            raise RecordError(f"{path.name}: no corner-table row for {cid}")
        if row["liberty"] != liberty_corner(cid) or row["volt"] != vdd:
            raise RecordError(
                f"{path.name}: row {cid} names {row['liberty']} at {row['volt']} V; the rule gives {liberty_corner(cid)} at {vdd} V"
            )
    return rows


def lef_area(path: Path) -> str:
    """``W x H`` of the macro LEF's ``SIZE``, in um^2, as Liberty's ``area``."""
    with path.open() as handle:
        head = "".join(handle.readline() for _ in range(200))
    m = re.search(r"^\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)\s*;", head, re.M)
    if not m:
        raise RecordError(f"{path}: no SIZE in its first 200 lines")
    return f"{Decimal(m.group(1)) * Decimal(m.group(2)):.4f}"


def pin_widths() -> dict[str, int]:
    """``{bus: bit width}`` in the #198 order, from the single owner of the pin
    list (``design/check_macro_pins.py``), the list the LEF is checked against."""
    sys.path.insert(0, str(ROOT))
    from layout.common import load_module  # noqa: E402  (path-injected import)

    expected = load_module(
        "_check_macro_pins_gen_liberty", "design/check_macro_pins.py"
    ).expected()
    names = list(dict.fromkeys(name.split("[")[0] for name in expected))
    if names != list(SIGNAL_PINS) + ["VDD", "VSS"]:
        raise RecordError(
            f"design/check_macro_pins.py: the pin list is no longer {', '.join(SIGNAL_PINS)}, VDD, VSS: {names}"
        )
    widths = {}
    for name in expected:
        m = re.fullmatch(r"(\w+)\[(\d+)\]", name)
        if m:
            widths[m.group(1)] = max(widths.get(m.group(1), 0), int(m.group(2)) + 1)
    return widths


_SECTION = re.compile(r"^#{3,4} (.*)$")


def read_sections(text: str, label: str) -> dict[str, str]:
    """The record's ``###``/``####`` sections as {heading: body}. A heading
    that appears twice is an error: a deck read from the wrong table would
    silently give a corner the wrong numbers."""
    out: dict[str, list[str]] = {}
    name = None
    for line in text.splitlines():
        m = _SECTION.match(line)
        if m:
            name = m.group(1).strip()
            if name in out:
                raise RecordError(f"{label}: section heading appears twice: {name!r}")
            out[name] = []
        elif name is not None:
            out[name].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def table_rows(section: str, label: str) -> list[list[str]]:
    """The cells of the first markdown table of `section`, header first. Every
    row must have the header's cell count, or the table is not the one relied on."""
    rows: list[list[str]] = []
    for line in section.splitlines():
        if line.startswith("|"):
            row = [c.strip() for c in line.strip()[1:-1].split("|")]
            if rows and len(row) != len(rows[0]):
                raise RecordError(
                    f"{label}: row has {len(row)} cells, header has {len(rows[0])}: {line}"
                )
            rows.append(row)
        elif rows:
            break
    if len(rows) < 2 or not all(re.fullmatch(r":?-+:?", c) for c in rows[1]):
        raise RecordError(f"{label}: no markdown table with a separator row")
    return [rows[0]] + rows[2:]


def index_rows(
    rows: list[list[str]], head: list[str], label: str
) -> dict[str, list[str]]:
    """{corner id: cells} of a per-corner table with header `head`; a corner
    twice, a corner that is not ratified, or a missing corner is an error. The
    ratified ids are built once per table and reused for every row's
    membership check and for the missing-row report, in matrix order (#603)."""
    if rows[0] != head:
        raise RecordError(f"{label}: header is {rows[0]}, expected {head}")
    ratified = corner_ids()
    out: dict[str, list[str]] = {}
    for row in rows[1:]:
        m = re.fullmatch(r"`([\w.-]+)`", row[0])
        if not m or m.group(1) not in ratified:
            raise RecordError(
                f"{label}: corner cell is not a ratified corner id: {row[0]!r}"
            )
        if m.group(1) in out:
            raise RecordError(f"{label}: corner {m.group(1)} appears twice")
        out[m.group(1)] = row
    missing = [c for c in ratified if c not in out]
    if missing:
        raise RecordError(f"{label}: no row for {', '.join(missing)}")
    return out


_SUMMARY_STATUS = re.compile(r"^pass (\d+)(?:, fail (\d+))?(?:, not collected (\d+))?$")


def parse_summary(section: str) -> dict[str, dict]:
    """The "Decks and collection" table as {deck: measured/total/pass/status}."""
    out: dict[str, dict] = {}
    for row in table_rows(section, SUMMARY_SECTION)[1:]:
        deck = row[0].strip("`")
        ratio = [i for i, c in enumerate(row) if re.fullmatch(r"\d+ / \d+", c)]
        status = (
            next(
                (
                    c
                    for c in row[ratio[-1] :]
                    if c.startswith("pass ") or c == "not run"
                ),
                None,
            )
            if ratio
            else None
        )
        if status is None:
            raise RecordError(
                f"{SUMMARY_SECTION}: cannot read the row of {deck}: {row}"
            )
        measured, total = map(int, row[ratio[-1]].split(" / "))
        m = _SUMMARY_STATUS.match(status)
        out[deck] = {
            "measured": measured,
            "total": total,
            "pass": int(m.group(1)) if m else 0,
            "status": status,
        }
    return out


def has_values(cell: str) -> bool:
    """Whether a row's status cell (``words`` for a clkq deck, ``sweep`` for an
    arc deck) carries a measurement rather than the grader's not-collected or
    duplicate placeholders."""
    return not cell.startswith(("not collected", "duplicate corner"))


_CROSSING = re.compile(
    r"^(?P<f_lo>\d+\.\d+)\.\.(?P<f_hi>\d+\.\d+)(?: / (?P<l_lo>\d+\.\d+)\.\.(?P<l_hi>\d+\.\d+))?$"
)
_BRACKET = re.compile(
    r"^(?P<open>[+-]?\d+\.\d{2}) < T_(?P<kind>su|h) <= (?P<closed>[+-]?\d+\.\d{2}) ns(?: \[(?P<note>[^\]]*)\])?$"
)


def clkq_result(row: list[str]) -> dict:
    """One CLK-to-Q row as {rise, fall, multi} (each {ns, record}) or {reasons}:
    the row's own cells, each behind its column title, that keep it from being
    a clean PASS."""
    cid, words, rise, fall, arcs, multi, glitch, missing, unmeasured, verdict = row
    reasons = []
    if verdict != "PASS":
        reasons.append(f"verdict {verdict}")
    if not words.startswith("PASS ("):
        reasons.append(f"words {words}")
    for title, value in (
        ("glitch arcs", glitch),
        ("missing arcs", missing),
        ("unmeasured arcs", unmeasured),
    ):
        if value != "0":
            reasons.append(f"{title} {value}")
    if not re.fullmatch(r"(\d+)/\1", arcs):
        reasons.append(f"arcs timed {arcs}")
    parsed = {}
    for edge, title, text in (
        ("rise", CLKQ_HEAD[2], rise),
        ("fall", CLKQ_HEAD[3], fall),
    ):
        m = _CROSSING.match(text)
        if m:
            parsed[edge] = {
                "ns": f"{Decimal(m.group('l_hi') or m.group('f_hi')):.3f}",
                "record": text,
            }
        elif not reasons:
            reasons.append(f"{title} {text}")
    return {"reasons": reasons} if reasons else {**parsed, "multi": int(multi)}


def bracket_cells(row: list[str], deck: str) -> tuple[list[str], dict[str, dict]]:
    """`([], {setup: {ns, record}, hold: {...}})` for a clean PASS row -- a
    complete sweep with two clean brackets -- else the row's own cells, each
    behind its column title, that keep it from being one."""
    _, sweep, su, hold = row
    if sweep != "complete":
        return [f"sweep {sweep}"], {}
    reasons, values = [], {}
    for kind, text in (("setup", su), ("hold", hold)):
        title = f"{ARC_TITLE[deck]}: T_{'su' if kind == 'setup' else 'h'}"
        m = _BRACKET.match(text)
        if (
            not m
            or m.group("kind") != ("su" if kind == "setup" else "h")
            or m.group("note")
        ):
            reasons.append(f"{title} {text}")
            continue
        if not Decimal(m.group("open")) < Decimal(m.group("closed")):
            raise RecordError(f"{deck} row {row[0]}: bracket is empty: {text}")
        values[kind] = {"ns": f"{Decimal(m.group('closed')):.2f}", "record": text}
    return reasons, values


def check_exercised(section: str) -> None:
    """The record must still state the transitions the arc table assumes."""
    rows = table_rows(section, EXERCISED_SECTION)
    if rows[0] != ["Arc", "Exercised transition", "Not exercised (no measurement)"]:
        raise RecordError(f"{EXERCISED_SECTION}: header is {rows[0]}")
    seen = set()
    for arc, exercised, _not in rows[1:]:
        if arc not in EXERCISED:
            raise RecordError(f"{EXERCISED_SECTION}: unknown arc row {arc!r}")
        for text in EXERCISED[arc]:
            if text not in exercised:
                raise RecordError(
                    f"{EXERCISED_SECTION}: {arc} no longer states {text!r}: {exercised}"
                )
        seen.add(arc)
    if seen != set(EXERCISED):
        raise RecordError(
            f"{EXERCISED_SECTION}: rows for {', '.join(sorted(set(EXERCISED) - seen))} are missing"
        )


def check_conditions(section: str) -> None:
    for text in CONDITIONS:
        if text not in section:
            raise RecordError(f"{CONDITIONS_SECTION}: no longer states {text!r}")


_PULSE_CORNER = re.compile(
    r"^`(?P<process>\w+)/(?P<volt>\d+\.\d{3})V/(?P<temp>-?\d+)C`$"
)
_PULSE_MIN = re.compile(r"^(\d+) ns( \(grid floor\))?$")
_PULSE_MAP = re.compile(r"^(?:\d+:[PF] )*\d+:[PF]$")


def parse_pulse(path: Path) -> dict[str, dict]:
    """The pulse sweep's per-corner minimum CLK high/low widths, joined to the
    ratified matrix by numeric axes at millivolt precision (#585): the rows
    must be exactly the matrix, each once, each map monotonic and consistent
    with its stated minimum and floor marker. The matrix is materialized once
    per table as ``(process, temp, millivolts) -> corner id`` in matrix order,
    which resolves every row and orders the missing-row report (#603)."""
    out: dict[str, dict] = {}
    result = read_sections(path.read_text(), PULSE_RECORD)["Result"]
    rows = table_rows(result, f"{PULSE_RECORD}: Result")
    if rows[0] != PULSE_HEAD:
        raise RecordError(
            f"{PULSE_RECORD}: Result: header is {rows[0]}, expected {PULSE_HEAD}"
        )
    corner_of = {
        (p, t, int(Decimal(v) * 1000)): corner_id(p, t, v) for p, t, v in corners()
    }
    for row in rows[1:]:
        label = f"{PULSE_RECORD}: {row[0]}"
        m = _PULSE_CORNER.match(row[0])
        if not m:
            raise RecordError(f"{label}: corner cell is not <process>/<volts>V/<temp>C")
        millivolt = int(Decimal(m.group("volt")) * 1000)
        cid = corner_of.get((m.group("process"), m.group("temp"), millivolt))
        if cid is None:
            raise RecordError(f"{label}: not on the ratified matrix")
        if cid in out:
            raise RecordError(f"{label}: duplicate pulse row")
        entry = {"record_corner": row[0].strip("`")}
        for axis, text, map_text in (
            ("high", row[1], row[2].strip("`")),
            ("low", row[3], row[4].strip("`")),
        ):
            mm = _PULSE_MIN.match(text)
            if not mm or not _PULSE_MAP.match(map_text):
                raise RecordError(
                    f"{label}: cannot read the {axis} width: {text!r} / {map_text!r}"
                )
            width = int(mm.group(1))
            verdicts = {
                int(w): s for w, s in (point.split(":") for point in map_text.split())
            }
            if width not in verdicts or any(
                (s == "P") != (w >= width) for w, s in verdicts.items()
            ):
                raise RecordError(
                    f"{label}: {axis} width {text!r} does not follow from its map {map_text!r}"
                )
            at_floor = mm.group(2) is not None
            if at_floor != (width == min(verdicts)):
                raise RecordError(
                    f"{label}: {axis} width {text!r} misstates the grid floor"
                )
            entry[axis] = {
                "ns": f"{Decimal(width):.2f}",
                "record": text,
                "map": map_text,
                "grid_floor": at_floor,
            }
        out[cid] = entry
    missing = [c for c in corner_of.values() if c not in out]
    if missing:
        raise RecordError(f"{PULSE_RECORD}: no pulse row for {', '.join(missing)}")
    return out


def parse_pulse_reuse(section: str) -> dict[str, tuple[str, str, str, str]]:
    """The timing record's reused pulse table as {corner id: (high, high map, low, low map)}."""
    rows = table_rows(section, PULSE_REUSE_SECTION)
    return {
        cid: (r[1], r[2].strip("`"), r[3], r[4].strip("`"))
        for cid, r in index_rows(rows, PULSE_REUSE_HEAD, PULSE_REUSE_SECTION).items()
    }


_DECK_SECTION = re.compile(r"^`(clkq_c\d+|arc_\w+)`(?: -- Q load (\d+) fF per bit)?$")
_NETLIST = re.compile(r"DUT `(design/netlist/\S+)` at `([0-9a-f]+)`")
_CIRCUIT = re.compile(
    r"reduced array -- (rows \d+, \d+ and \d+ populated)[^\n]*?, a (\d+ fF) lumped stand-in per bit line"
)


def collect(timing: Path, pulse: Path) -> tuple[dict, dict, dict]:
    """``(provenance, values, missing)`` over the ratified matrix:
    `values[cid]` holds every number of a corner each required deck covers
    with a clean PASS row, `missing[cid]` the record's own text for each deck
    any other corner lacks."""
    text = timing.read_text()
    sections = read_sections(text, timing.name)
    for name in (
        SUMMARY_SECTION,
        CONDITIONS_SECTION,
        EXERCISED_SECTION,
        PULSE_REUSE_SECTION,
    ):
        if name not in sections:
            raise RecordError(f"{timing.name}: no {name!r} section")
    summary = parse_summary(sections[SUMMARY_SECTION])
    check_conditions(sections[CONDITIONS_SECTION])
    check_exercised(sections[EXERCISED_SECTION])
    widths = parse_pulse(pulse)
    for cid, got in parse_pulse_reuse(sections[PULSE_REUSE_SECTION]).items():
        want = (
            widths[cid]["high"]["record"],
            widths[cid]["high"]["map"],
            widths[cid]["low"]["record"],
            widths[cid]["low"]["map"],
        )
        if got != want:
            raise RecordError(
                f"{timing.name}: reused pulse row {cid} {got} differs from {PULSE_RECORD} {want}"
            )
    netlist, circuit = (
        _NETLIST.search(text),
        _CIRCUIT.search(sections[CONDITIONS_SECTION]),
    )
    if not netlist or not circuit:
        raise RecordError(
            f"{timing.name}: the netlist provenance or the reduced-array circuit line is not in the shape relied on"
        )
    provenance = {
        "dut": f"{netlist.group(1)} at {netlist.group(2)}",
        "circuit": f"{circuit.group(1)}, a {circuit.group(2)} stand-in per bit line for the other rows, no wire RC",
    }
    tables = {}
    for heading, body in sections.items():
        m = _DECK_SECTION.match(heading)
        if not m or m.group(1) not in REQUIRED_DECKS:
            continue
        deck = m.group(1)
        if deck in tables:
            raise RecordError(f"{timing.name}: deck {deck} has two sections")
        if deck in CLKQ_DECKS and m.group(2) != deck[len("clkq_c") :]:
            raise RecordError(
                f"{timing.name}: section {heading!r} disagrees with its deck name"
            )
        head = (
            CLKQ_HEAD
            if deck in CLKQ_DECKS
            else [
                "Corner",
                "sweep",
                f"{ARC_TITLE[deck]}: T_su",
                f"{ARC_TITLE[deck]}: T_h",
            ]
        )
        tables[deck] = index_rows(
            table_rows(body, f"{timing.name}: {deck}"), head, f"{timing.name}: {deck}"
        )
    for deck, rows in tables.items():
        s = summary.get(deck)
        measured = sum(has_values(r[1]) for r in rows.values())
        passed = (
            sum(r[9] == "PASS" for r in rows.values())
            if deck in CLKQ_DECKS
            else sum(r[1] == "complete" for r in rows.values())
        )
        if s is None or (s["total"], s["measured"], s["pass"]) != (
            len(rows),
            measured,
            passed,
        ):
            raise RecordError(
                f"{SUMMARY_SECTION}: {deck} reads {s}; its table has {len(rows)} rows, {measured} with values, {passed} passing"
            )
    absent = {
        d: f"no `{d}` table in the record ({summary[d]['status']})"
        if d in summary
        else f"`{d}` is not in the record"
        for d in REQUIRED_DECKS
        if d not in tables
    }
    values, missing = {}, {}
    for process, temp, vdd in corners():
        cid = corner_id(process, temp, vdd)
        entry: dict = {"pulse": widths[cid]}
        lack = {d: [why] for d, why in absent.items()}
        for deck in CLKQ_DECKS:
            if deck in tables:
                result = clkq_result(tables[deck][cid])
                if "reasons" in result:
                    lack[deck] = result["reasons"]
                else:
                    entry[deck] = result
        for deck in ARC_DECKS:
            if deck in tables:
                reasons, cells = bracket_cells(tables[deck][cid], deck)
                if reasons:
                    lack[deck] = reasons
                else:
                    entry[deck] = cells
        if lack:
            missing[cid] = {d: " | ".join(why) for d, why in lack.items()}
        else:
            values[cid] = entry
    return provenance, values, missing


def number(text: str) -> str:
    """A Liberty number without a leading plus or trailing zeros (`+0.75` and
    `3.30` read `0.75` and `3.3`); the record's own precision is otherwise kept."""
    d = Decimal(text)
    return f"{d:f}" if d == d.to_integral() else f"{d.normalize():f}"


def corner_tables(cid: str, entry: dict) -> list[dict]:
    """Every table of one corner's cell as a flat, ordered list of entries
    {pin, timing_type, when, table, values, record, record_file, deck}: the
    shape the cell is written from and the coverage report records. `values`,
    `record` and `deck` are parallel lists -- `values[i]` is written for
    `deck[i]` from the record text `record[i]` of `record_file`."""
    out = [
        {
            "pin": "Q",
            "timing_type": "rising_edge",
            "when": CLKQ_WHEN,
            "table": table,
            "template": "clk_to_q",
            "index_1": [INPUT_SLEW_NS],
            "index_2": [CLKQ_LOAD_PF[d] for d in CLKQ_DECKS],
            "record_file": "timing_record",
            "deck": list(CLKQ_DECKS),
            "multi_crossing_arcs": [entry[d]["multi"] for d in CLKQ_DECKS],
            "values": [entry[d][edge]["ns"] for d in CLKQ_DECKS],
            "record": [entry[d][edge]["record"] for d in CLKQ_DECKS],
        }
        for table, edge in (("cell_rise", "rise"), ("cell_fall", "fall"))
    ]
    for pin, timing_type, when, arcs in CONSTRAINT_ARCS:
        for table, deck, kind in arcs:
            out.append(
                {
                    "pin": pin,
                    "timing_type": timing_type,
                    "when": when,
                    "table": table,
                    "template": "scalar",
                    "record_file": "timing_record",
                    "deck": [deck],
                    "sweep": [kind],
                    "values": [entry[deck][kind]["ns"]],
                    "record": [entry[deck][kind]["record"]],
                }
            )
    out.extend(
        {
            "pin": "CLK",
            "timing_type": "min_pulse_width",
            "when": None,
            "table": table,
            "template": "scalar",
            "record_file": "pulse_record",
            "deck": [axis],
            "record_corner": [entry["pulse"]["record_corner"]],
            "map": [entry["pulse"][axis]["map"]],
            "grid_floor": [entry["pulse"][axis]["grid_floor"]],
            "values": [entry["pulse"][axis]["ns"]],
            "record": [entry["pulse"][axis]["record"]],
        }
        for table, axis in (("rise_constraint", "high"), ("fall_constraint", "low"))
    )
    return out


def header_lines(cid: str, partner: str, provenance: dict) -> list[str]:
    """The leading comment block: where every number comes from, under what
    conditions it was measured, what is and is not written, and how to use it."""
    vdd = _CORNER_PARTS.fullmatch(cid).group(3)
    paragraphs = [
        f"Liberty timing view: {MACRO}, corner {liberty_corner(cid)} (gf180-sram issue #200). "
        f"sim/ corner id {cid}, supply {vdd} V. Logic-library partner: {partner}.",
        "Source of every number (append-only evidence; nothing is re-simulated or extrapolated here): "
        f"{TIMING_RECORD} (issue #559: the macro top netlist, {provenance['dut']}, with a reduced array -- "
        f"{provenance['circuit']} -- at schematic level with nominal devices); "
        f"{PULSE_RECORD} (issue #328: the external CLK high/low widths); "
        f"{INTERFACE_DECISION} (pin widths, polarity, corner name); "
        f"views/{COVERAGE_REPORT} (the record row behind each value).",
        "Characterization conditions (the record's own): CLK 10 ns high / 10 ns low, 0.1 ns linear input ramps "
        "(0.08 ns at this library's 10-90 % slew thresholds), delays at 50 % of VDD, Q load 20 fF and 100 fF "
        "per bit, ideal input sources.",
        "What is written, and which end of each bracket: cell_rise / cell_fall -- CLK 50 % rising crossing to "
        "the LAST Q 50 % crossing, the slowest of all 32 bits and timed reads, at each measured load (index_2) "
        "and at the one input slew (index_1); setup_rising -- the closed end of T_su, the latest passing "
        "arrival (the capture edge is the macro's buffered clock, so these values are NEGATIVE); hold_rising -- "
        "the closed end of T_h, the earliest passing departure; min_pulse_width -- rise_constraint is the "
        "smallest swept CLK high width that passed and fall_constraint the low width (2 ns grid, 4 ns floor; a "
        "4 ns value is the grid floor, not a measured minimum).",
        "Not in this file because it was not measured: Q output transition times (a reader warns of the missing "
        "rise_transition/fall_transition and propagates a zero slew on Q), pin capacitances, max_capacitance, "
        "min_period, any power, and dependence on slew or load beyond the points above. The address trials "
        "moved A[0], A[1], A[3], A[4], A[7] as a group and each D / WEN bit supplied one grid offset, so "
        "bit-to-bit equivalence is not shown.",
        "Use: CEN and GWEN select the arc by `when`; set_case_analysis 0 CEN and set_case_analysis 1 GWEN "
        "(read) or 0 GWEN (write) resolves them. Only the polarity each deck exercised carries a constraint, "
        "so a reader reports no check for a CEN rise (setup) or fall (hold), a D fall (setup) or rise (hold), "
        "or a WEN rise (setup) or fall (hold); a GWEN rise is checked against the read bracket and a GWEN "
        "fall against the write bracket.",
        "The macro layout is not LVS-verified (gf180-sram#247).",
    ]
    out: list[str] = []
    for paragraph in paragraphs:
        out += textwrap.wrap(
            paragraph, width=76, break_long_words=False, break_on_hyphens=False
        ) + [""]
    return out[:-1]


def render_timing(
    pin: str, timing_type: str, when: str | None, groups: list[dict], indent: str
) -> list[str]:
    out = [
        f"{indent}timing () {{",
        f'{indent}  related_pin : "CLK";',
        f"{indent}  timing_type : {timing_type};",
    ]
    if pin == "Q":
        out += [f"{indent}  timing_sense : non_unate;"]
    if when is not None:
        out += [f'{indent}  when : "{when}";']
    for g in groups:
        if g["template"] == "scalar":
            out += [
                f"{indent}  {g['table']} (scalar) {{",
                f'{indent}    values ("{g["values"][0]}");',
                f"{indent}  }}",
            ]
        else:
            out += [
                f"{indent}  {g['table']} ({g['template']}) {{",
                f'{indent}    index_1 ("{", ".join(g["index_1"])}");',
                f'{indent}    index_2 ("{", ".join(g["index_2"])}");',
                f'{indent}    values ("{", ".join(g["values"])}");',
                f"{indent}  }}",
            ]
    out += [f"{indent}}}"]
    return out


def render_liberty(
    cid: str,
    tables: list[dict],
    area: str,
    partner: str,
    provenance: dict,
    widths: dict[str, int],
) -> str:
    corner, vdd, temp = (
        liberty_corner(cid),
        _CORNER_PARTS.fullmatch(cid).group(3),
        _CORNER_PARTS.fullmatch(cid).group(2),
    )
    out = (
        ["/*"]
        + [
            f" * {line}" if line else " *"
            for line in header_lines(cid, partner, provenance)
        ]
        + [" */"]
    )
    out += [
        f"library ({MACRO}__{corner}) {{",
        "  delay_model : table_lookup;",
        '  time_unit : "1ns";',
        '  voltage_unit : "1V";',
        "  capacitive_load_unit (1, pf);",
        "  nom_process : 1;",
        f"  nom_temperature : {temp};",
        f"  nom_voltage : {number(vdd)};",
        "  slew_derate_from_library : 1.000;",
        "  slew_lower_threshold_pct_fall : 10.000;",
        "  slew_upper_threshold_pct_fall : 90.000;",
        "  slew_lower_threshold_pct_rise : 10.000;",
        "  slew_upper_threshold_pct_rise : 90.000;",
        "  input_threshold_pct_fall : 50.000;",
        "  input_threshold_pct_rise : 50.000;",
        "  output_threshold_pct_fall : 50.000;",
        "  output_threshold_pct_rise : 50.000;",
        f"  operating_conditions ({corner}) {{",
        "    process : 1;",
        f"    temperature : {temp};",
        f"    voltage : {number(vdd)};",
        '    tree_type : "balanced_tree";',
        "  }",
        f"  default_operating_conditions : {corner};",
    ]
    for pg, volts in (("VDD", number(vdd)), ("VSS", "0")):
        out += [f"  voltage_map ({pg}, {volts});"]
    out += [
        "  lu_table_template (clk_to_q) {",
        "    variable_1 : input_net_transition;",
        "    variable_2 : total_output_net_capacitance;",
        "  }",
    ]
    for bus_type, bus in (("A_BUS", "A"), ("DATA_BUS", "D")):
        out += [
            f"  type ({bus_type}) {{",
            "    base_type : array;",
            "    data_type : bit;",
            f"    bit_width : {widths[bus]};",
            f"    bit_from : {widths[bus] - 1};",
            "    bit_to : 0;",
            "    downto : true;",
            "  }",
        ]
    out += [
        f"  cell ({MACRO}) {{",
        "    interface_timing : true;",
        f"    area : {area};",
    ]
    groups: dict[tuple, list[dict]] = {}
    for t in tables:
        groups.setdefault((t["pin"], t["timing_type"], t["when"]), []).append(t)
    for name in SIGNAL_PINS:
        if name not in widths:
            out += [f"    pin ({name}) {{", "      direction : input;"]
            if name == "CLK":
                out += ["      clock : true;"]
        else:
            out += [
                f"    bus ({name}) {{",
                f"      bus_type : {'A_BUS' if name == 'A' else 'DATA_BUS'};",
                f"      direction : {'output' if name == 'Q' else 'input'};",
            ]
        for (pin, timing_type, when), ts in groups.items():
            if pin == name:
                out += render_timing(pin, timing_type, when, ts, "      ")
        out += ["    }"]
    for pg, kind in (("VDD", "primary_power"), ("VSS", "primary_ground")):
        out += [
            f"    pg_pin ({pg}) {{",
            f"      voltage_name : {pg};",
            f"      pg_type : {kind};",
            "    }",
        ]
    out += ["  }", "}"]
    return "\n".join(out) + "\n"


def coverage_report(
    provenance: dict,
    tables: dict[str, list[dict]],
    missing: dict,
    interface: dict,
    area: str,
) -> dict:
    """The coverage report: every ratified corner in matrix order, shipped
    with the very tables `generate_views` handed `render_liberty` for it
    (`tables`, keyed by corner id) or omitted with the record's own `missing`
    text."""
    shipped, omitted = [], []
    for process, temp, vdd in corners():
        cid = corner_id(process, temp, vdd)
        base = {
            "corner_id": cid,
            "liberty_corner": liberty_corner(cid),
            "process": process,
            "nom_temperature_c": int(temp),
            "nom_voltage_v": vdd,
            "logic_library_partner": interface[cid]["partner"],
        }
        if cid in missing:
            omitted.append({**base, "missing": missing[cid]})
        else:
            shipped.append(
                {
                    **base,
                    "file": f"{LIB_SUBDIR}/{MACRO}__{liberty_corner(cid)}.lib",
                    "tables": tables[cid],
                }
            )
    report = {
        "schema": SCHEMA,
        "macro": MACRO,
        "generator": "views/gen_liberty.py",
        "sources": {
            "timing_record": TIMING_RECORD,
            "pulse_record": PULSE_RECORD,
            "interface_decision": INTERFACE_DECISION,
            "lef": LEF,
        },
        "characterization": {
            "dut": provenance["dut"],
            "circuit": provenance["circuit"],
            "input_slew_ns": {
                "index": INPUT_SLEW_NS,
                "bench": "0.1 ns linear ramp, 0 to 100 % of VDD",
            },
            "q_loads_pf": [CLKQ_LOAD_PF[d] for d in CLKQ_DECKS],
            "delay_threshold": "50 % of the corner's own VDD on CLK and on every Q bit",
            "clk": "10 ns high / 10 ns low",
            "written_end": {
                "setup": "closed end of T_su (latest passing arrival)",
                "hold": "closed end of T_h (earliest passing departure)",
                "clk_to_q": "last 50 % crossing, slowest bit and read",
                "pulse": "smallest swept width that passed (2 ns grid, 4 ns floor)",
            },
        },
        "cell": {"name": MACRO, "area_um2": area, "area_source": f"{LEF} SIZE"},
        "ratified_corners": len(corner_ids()),
        "shipped_count": len(shipped),
        "omitted_count": len(omitted),
        "shipped": shipped,
        "omitted": omitted,
    }
    return report


def generate_views(
    out_dir: Path, timing: Path, pulse: Path, interface_path: Path, lef_path: Path
) -> tuple[list[Path], str]:
    """Write `liberty/` and the coverage report under `out_dir`: the paths
    written and the summary line the CLI prints, whose counts are the report's
    own, never read back from the file. Each shipped corner's tables are built
    once, here, and that one list is what its Liberty file is rendered from
    and what the coverage report records."""
    interface = interface_mapping(interface_path)
    provenance, values, missing = collect(timing, pulse)
    widths = pin_widths()
    if widths != {"A": 8, "D": 32, "WEN": 32, "Q": 32}:
        raise RecordError(
            f"design/check_macro_pins.py: bus widths are no longer A 8, D/WEN/Q 32: {widths}"
        )
    area = lef_area(lef_path)
    per_corner = {cid: corner_tables(cid, entry) for cid, entry in values.items()}
    lib_dir = out_dir / LIB_SUBDIR
    lib_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for cid, tables in per_corner.items():
        path = lib_dir / f"{MACRO}__{liberty_corner(cid)}.lib"
        path.write_text(
            render_liberty(
                cid,
                tables,
                area,
                interface[cid]["partner"],
                provenance,
                widths,
            )
        )
        written.append(path)
    for stale in lib_dir.glob(f"{MACRO}__*.lib"):
        if stale not in written:
            stale.unlink()
    report = out_dir / COVERAGE_REPORT
    report.parent.mkdir(parents=True, exist_ok=True)
    coverage = coverage_report(provenance, per_corner, missing, interface, area)
    report.write_text(json.dumps(coverage, indent=2) + "\n")
    summary = (
        f"wrote {len(written)} Liberty views under {lib_dir}: "
        f"{coverage['shipped_count']} shipped, {coverage['omitted_count']} omitted"
    )
    return written + [report], summary


def generate(
    out_dir: Path, timing: Path, pulse: Path, interface_path: Path, lef_path: Path
) -> list[Path]:
    """:func:`generate_views`'s written paths alone."""
    return generate_views(out_dir, timing, pulse, interface_path, lef_path)[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=HERE,
        help="where to write liberty/ and reports/ (default: views/)",
    )
    ap.add_argument(
        "--timing-record",
        type=Path,
        default=ROOT / TIMING_RECORD,
        help="the sim/macro-timing record to read",
    )
    ap.add_argument(
        "--pulse-record",
        type=Path,
        default=ROOT / PULSE_RECORD,
        help="the sim/min-clock-pulse record to read",
    )
    ap.add_argument(
        "--interface-decision",
        type=Path,
        default=ROOT / INTERFACE_DECISION,
        help="the record that maps corner ids to Liberty corner names",
    )
    ap.add_argument(
        "--lef",
        type=Path,
        default=ROOT / LEF,
        help="the macro LEF whose SIZE becomes the cell's area",
    )
    a = ap.parse_args(argv)
    try:
        _written, summary = generate_views(
            a.out_dir, a.timing_record, a.pulse_record, a.interface_decision, a.lef
        )
    except (RecordError, OSError, KeyError, ValueError) as exc:
        print(f"FAIL: {type(exc).__name__}: {exc}")
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
