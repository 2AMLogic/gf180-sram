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
other two refused. Only the syntax is shared: the write bench needs the high
minimum alone, the clock-pattern bench takes a sentinel on either axis as no
pair, and the Liberty generator holds each width to its map and floor marker.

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
