#!/usr/bin/env python3
"""Single owner of the Markdown record shape shared between record writers and
readers: the reading of the CLK pulse sweep's per-corner table, taken by two
generators, ``views/gen_liberty.py`` (the Liberty views) and
``sim/macro-timing/timing.py`` (the timing record's renderer), and the headings
of the timing and pin-capacitance records.

:func:`read_sections` splits a record into its ``###`` / ``####`` sections
and :func:`table_rows` reads the first Markdown table of one, every row under
the header's cell count. :func:`pulse_result_rows` is the one lookup of the
pulse sweep's result: the first table of the record's ``Result`` section,
refused unless its header is :data:`PULSE_HEAD`. A row under any other
heading, or a ``Result`` table under another header, supplies none.

Why this module exists (#772). The Liberty generator read that table through
these two readers; the timing renderer scanned the whole document for rows of
the table's shape. Two consumers read one source through two rules: in a copy
of the record with ``Result`` renamed, or with one corner's valid row moved
into an appendix, the renderer still built all 27 rows while the generator
refused the copy. Both now take the same rows from :func:`pulse_result_rows`
and keep their own checks on them: the renderer joins each row's whole label
to the ratified matrix, exactly (#585), and prints its width and map text as
written; the generator joins by numeric axes and holds every width to its
map and floor marker before using it.

:class:`RecordError` is every reader's failure: the record does not have the
shape the reader relies on. ``views/check_liberty.py`` keeps a reader of its
own (#731): it runs the generator as a subprocess and shares no parse with
it, so a wrong read cannot pass by agreeing with itself.

:data:`PULSE_RECORD` is the one pin to the pulse sweep's record of reference,
repo-relative, that both generators resolve their default from (#939): the
timing renderer's reused width table and the Liberty generator's
``minimum_pulse_width`` tables are read from that one path, so a refreshed
sweep moves both consumers with one edit and the generator's pulse-reuse
equality check keeps holding between them. (Which high / low pair a view
states is chosen from ``sim/clk-pattern``'s record, issue #1104.)

:data:`PULSE_RECORD_LAYOUT` pins the same sweep's record at the
layout-derived bit-line load (#1010), which states the same widths (no row
moved against :data:`PULSE_RECORD`) and is the record ``sim/clk-pattern``
reads each corner's stated pair from at that load; the Liberty generators
still read :data:`PULSE_RECORD`, and cite :data:`PULSE_RECORD_LAYOUT` in each
header as the cross-check on those rows, never as their source (#1095).

:data:`PULSE_MIN` is the syntax of a width cell of that table that states a
minimum: the whole cell is the width in whole ns, then optionally the record's
``(grid floor)`` marker, each its own group (#2455). Its three readers are
the Liberty generator, ``sim/clk-pattern/pattern.py`` and
``sim/write-pulse/writepulse.py``. The write bench used to match only the
start of the cell, so ``6 ns (OPEN)`` gave it a 6 ns clock from a record the
other two refused. Which cells a reader takes stays its own: the write bench
needs the high minimum alone, and the clock-pattern bench takes a sentinel on
either axis as no pair.

:func:`pulse_minimum` holds a stated minimum to the pass/fail map beside it,
for the same three readers (#2701). The Liberty generator held that check
alone; the two benches converted the width cell and dropped the map. In a
copy of the layout-load record with the ``ss/2.970V/25C`` high minimum
changed from ``8 ns`` to ``6 ns`` under its map of ``6:F 8:P``, the generator
refused the row, the clock-pattern bench read 6 / 4 ns and the write bench
offered 6 ns high / 10 ns low, a clock the sweep records as failing, to both
write benches, their graders and the Monte Carlo staging. The rule is the
sweep's own (``sim/min-clock-pulse/README.md``, "Grading"): the minimum is
the first passing width above the last failing one, so a pass recorded below
it does not refuse the row. The Liberty generator asks for a monotonic map
and refuses that too, as it did before. ``views/check_liberty.py`` keeps its
own reading of the maps, for the reason above.

:func:`pulse_corner_rows` is the join of that table's rows to the ratified
corners that the two benches share (#2590): one row per corner, checked over
the whole table before either reads a width. ``sim/clk-pattern/pattern.py``
held that check alone; the write bench filled a dict row by row, so a second
row for a corner replaced the first. In a copy of the layout-load record with
a second ``ss/2.970V/25C`` row stating 6 ns after the real 8 ns one, the
clock-pattern and Liberty readers refused the record and the write bench
offered 6 ns high / 10 ns low, a width that corner's own map records as
failing, to both write benches, their graders and the Monte Carlo staging;
with the rows the other way round it offered 8 ns. The Liberty generator and
the timing renderer keep their own joins (by numeric axes, and by the whole
label) on the rows of :func:`pulse_result_rows`.

:data:`CLKQ_HEAD`, :data:`SLEW_HEAD`, :data:`PULSE_REUSE_HEAD` and the section
titles :data:`PULSE_REUSE_SECTION` and :data:`EXERCISED_SECTION` are the
timing record's own headings, defined here once for the same two files
(#1052): the renderer writes each table under them and the generator refuses
a table under any other, so a column renamed on one side cannot leave the
other silently reading the old shape. ``views/check_liberty.py`` keeps its
own copies of the two table headers for the reason above.

:data:`ARC_TITLE` names each setup / hold arc by its (signal, mode) pair and
:func:`arc_columns` builds that arc's two column headings from it, for the
same two files (#1969). Which arc a deck measures stays with the reader.

:data:`CAP_LOW_SECTION`, :data:`CAP_CLK_SECTION`, :data:`CAP_WIRE_SECTION`,
:data:`CAP_SPREAD_SECTION`, the table headers :data:`CAP_LOW_HEAD`,
:data:`CAP_CLK_HEAD` and :data:`CAP_WIRE_HEAD`, and the data pin order
:data:`CAP_PINS` are the pin-capacitance record's, shared the same way by its
writer ``sim/pin-cap/pincap.py`` and the Liberty generator (#1800).
``views/check_liberty.py`` keeps its own section names, for the same reason.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PULSE_RECORD = "sim/min-clock-pulse/records/20261222-123251-f385d44c.md"
PULSE_RECORD_LAYOUT = "sim/min-clock-pulse/records/20261226-022307-4771ff4c.md"


class RecordError(ValueError):
    """The record does not have the shape the reader relies on."""


_SECTION = re.compile(r"^ {0,3}(#{1,4})([ \t].*|$)")


def read_sections(text: str, label: str) -> dict[str, str]:
    """Collect level-three and level-four sections by name. A level-one or
    level-two heading closes the current section. Duplicate names are ambiguous."""
    out: dict[str, list[str]] = {}
    name = None
    for line in text.splitlines():
        m = _SECTION.match(line)
        if m:
            if len(m.group(1)) < 3:
                name = None
                continue
            name = m.group(2).strip()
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


PULSE_SECTION = "Result"
PULSE_HEAD = [
    "Corner",
    "min CLK high (ns)",
    "high-axis map",
    "min CLK low (ns)",
    "low-axis map",
]
# A whole width cell of that table stating a minimum: the width, and the
# record's floor marker. The sweep's sentinels (`OPEN`, `>= <max grid> ns`)
# state none.
PULSE_MIN = re.compile(r"^(\d+) ns( \(grid floor\))?$")
# The map beside it: every swept width with its verdict, PASS or FAIL. The
# sweep gives an axis with an unmeasured width a sentinel, not a minimum.
PULSE_MAP = re.compile(r"^(?:\d+:[PF] )*\d+:[PF]$")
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
SLEW_HEAD = [
    "Corner",
    "words",
    "Q rise transition (ns)",
    "Q fall transition (ns)",
    "50 % delay rise (ns)",
    "50 % delay fall (ns)",
    "edges paired",
    "ambiguous edges",
    "missing crossings",
    "unmeasured edges",
    "verdict",
]
PULSE_REUSE_HEAD = [
    "Corner",
    "min CLK high",
    "high-axis map (ns:P/F)",
    "min CLK low",
    "low-axis map (ns:P/F)",
]
PULSE_REUSE_SECTION = "External `CLK` high / low width (reused from `sim/min-clock-pulse`, 2 ns grid, 4 ns floor)"
EXERCISED_SECTION = "Exercised patterns (what each setup / hold bracket covers)"
WRITE_ZERO = "write-zero"  # the mode of `arc_d_zero`'s sweeps: D in write mode, the edge captures 0
ARC_TITLE = {
    ("A", "read"): "A (read, GWEN=1)",
    ("A", "write"): "A (write, GWEN=0)",
    ("CEN", "read"): "CEN (read)",
    ("CEN", "write"): "CEN (write)",
    ("GWEN", "read"): "GWEN (read)",
    ("GWEN", "write"): "GWEN (write)",
    ("D", "write"): "D (write)",
    ("WEN", "write"): "WEN (write, per-bit)",
    ("D", WRITE_ZERO): "D (write, capturing 0)",
}


def arc_columns(sig: str, mode: str) -> list[str]:
    """The setup and hold column headings of the (`sig`, `mode`) arc."""
    title = ARC_TITLE[sig, mode]
    return [f"{title}: T_su", f"{title}: T_h"]


CAP_PINS = ("A", "CEN", "GWEN", "D", "WEN")  # the data pins, the record's column order
CAP_LOW_SECTION = "Device load, CLK low (master latch transparent) (fF)"
CAP_CLK_SECTION = "Device load of `CLK` (fF)"
CAP_WIRE_SECTION = "Wire capacitance, from the macro layout (fF, nominal extraction, the same at every corner)"
CAP_SPREAD_SECTION = "Bit spread"
CAP_LOW_HEAD = ["Corner"] + [f"{p} {e}" for p in CAP_PINS for e in ("rise", "fall")]
CAP_CLK_HEAD = ["Corner", "rise, inputs 0", "fall, inputs 0", "rise, inputs 1", "fall, inputs 1"]
CAP_WIRE_HEAD = ["Pin", "bits", "smallest", "largest"]


def pulse_result_rows(text: str, label: str) -> list[list[str]]:
    """Return the per-corner rows from the sweep text's ``Result`` table.
    Each row holds the corner, high width and map, and low width and map
    as written, including backticks. `label` names the record in errors."""
    sections = read_sections(text, label)
    if PULSE_SECTION not in sections:
        raise RecordError(f"{label}: no {PULSE_SECTION!r} section")
    where = f"{label}: {PULSE_SECTION}"
    rows = table_rows(sections[PULSE_SECTION], where)
    if rows[0] != PULSE_HEAD:
        raise RecordError(f"{where}: header is {rows[0]}, expected {PULSE_HEAD}")
    return rows[1:]


def pulse_minimum(
    width_cell: str, map_cell: str, where: str, axis: str, *, monotonic: bool = False
) -> tuple[int, bool] | None:
    """The minimum one axis of a ``Result`` row states, held to that axis's
    own pass/fail map: ``(width in ns, whether it is at the grid floor)``.
    None when `width_cell` states no minimum (:data:`PULSE_MIN`); whether
    that is a sentinel or a refusal is the reader's to say, and the map of
    such a cell is not read.

    `map_cell` is the map as written, with or without its backticks. No width
    may be recorded both passing and failing, the stated width must be the
    first recorded passing above the last recorded failing, and the cell
    carries the ``(grid floor)`` marker exactly when its width is the
    smallest the map records. A pass recorded below the minimum is the
    sweep's to note, not to smooth, so such a row is read; with `monotonic`
    it is refused like any other width the map does not bear out.

    Raise :class:`RecordError` otherwise, naming `where` (the record and the
    row's corner) and `axis` (``high`` or ``low``)."""
    m = PULSE_MIN.fullmatch(width_cell)
    if not m:
        return None
    map_text = map_cell.strip("`")
    if not PULSE_MAP.fullmatch(map_text):
        raise RecordError(
            f"{where}: cannot read the {axis} width: {width_cell!r} / {map_text!r}"
        )
    width = int(m.group(1))
    points = [point.split(":") for point in map_text.split()]
    passed = {int(w) for w, verdict in points if verdict == "P"}
    failed = {int(w) for w, verdict in points if verdict == "F"}
    above = [w for w in passed if w > max(failed, default=-1)]
    if (
        passed & failed
        or not above
        or min(above) != width
        or (monotonic and min(passed) != width)
    ):
        raise RecordError(
            f"{where}: {axis} width {width_cell!r} does not follow from its map {map_text!r}"
        )
    at_floor = m.group(2) is not None
    if at_floor != (width == min(passed | failed)):
        raise RecordError(f"{where}: {axis} width {width_cell!r} misstates the grid floor")
    return width, at_floor


def pulse_corner_rows(rows, label: str, corners) -> list[tuple[str, list[str]]]:
    """Join `rows`, the sweep's ``Result`` rows (:func:`pulse_result_rows`),
    to `corners`, the calling bench's ratified corner labels: one row each.

    Return ``(corner, row)`` per row, in the record's order. ``corner`` is
    the row's first cell without its backticks, the label a bench joins on;
    ``row`` is the row as written, so an error about one of its cells can
    quote the corner cell as the record spells it. `label` names the record.

    Raise :class:`RecordError` for a row that names no ratified corner, for a
    second row of a corner (whether or not it repeats the first), and for any
    corner left without a row. Every row is checked before one is returned,
    so no width is read from a table that is refused."""
    ratified = frozenset(corners)
    waiting = set(ratified)
    joined = []
    for row in rows:
        corner = row[0].strip("`")
        if corner not in waiting:
            reason = "listed twice" if corner in ratified else "not a ratified corner"
            raise RecordError(f"{label}: {row[0]}: {reason}")
        waiting.remove(corner)
        joined.append((corner, row))
    if waiting:
        raise RecordError(f"{label}: no row for {', '.join(sorted(waiting))}")
    return joined
