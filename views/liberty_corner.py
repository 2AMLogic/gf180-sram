#!/usr/bin/env python3
"""Single owner of the Liberty corner naming rule
(`spec/macro-interface-decision.md` "Liberty corner names") and of the
reading of that record's corner table.

A ``sim/`` corner id -- ``tt_25c_3.30v``, the evidence label every record
row carries -- and a Liberty corner name -- ``tt_025C_3v30``, the foundry's
spelling -- are two writings of one corner. The decision record's rule
turns the first into the second:

    <process>_<temp>_<volt>      e.g.  tt_025C_3v30

* ``<process>``: the id's own, ``ff`` / ``tt`` / ``ss``;
* ``<temp>``: ``n40C``, ``025C``, ``125C`` -- the foundry's zero-padding,
  and ``n`` for a negative temperature;
* ``<volt>``: the id's supply text with ``v`` for the decimal point, so
  the trailing zero of ``3.30`` is kept: ``3v30``.

Why this module exists (#690). ``views/gen_liberty.py`` named each corner
with ``liberty_corner()`` and its own temperature table, and
``views/check_liberty.py``, reading the decision record's corner table
back, decomposed the same id and built the same name again from a second
copy of both: a change to the convention took two matching edits, and
nothing held the copies together. :func:`corner_parts` (the id
decomposition) and :func:`liberty_corner` (the name formatting) are the
one implementation, and both commands import them from here.

And the table too (#714). The same two commands then read that corner
table with two row grammars and two matrix checks: the generator a
four-column row with a required partner column, every ratified id present
but an extra id or a duplicate taken; the checker a three-column row,
counted after indexing by Liberty name, so a row with no partner passed.
:func:`corner_table` is now the one read. The generator's simulation-id
lookup is that read itself and the checker's Liberty-name lookup a
projection of it, each in its own error class. A row's id is looked up in
the ratified matrix (``sim/lib/corner_matrix.py``), which holds its three
axes under that id, so the read does not take the id's text apart again
(#2344).

What each command still does on its own is unchanged. The checker does not
import the generator: it runs it as a subprocess, parses the Liberty it
wrote with its own parser, traces every value to its record row, and holds
each coverage entry to the rule through this module alone.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sim" / "lib"))

from corner_matrix import corner_axes  # noqa: E402

LIB_TEMP = {"-40": "n40C", "25": "025C", "125": "125C"}
_CORNER_PARTS = re.compile(r"(?P<process>\w+)_(?P<temp>-?\d+)c_(?P<vdd>[\d.]+)v")
_CORNER_HEADER = [
    "`sim/` corner id",
    "Liberty corner",
    "V",
    "Logic-library partner (offset)",
]


class CornerNameError(ValueError):
    """The text is not a ``sim/`` corner id (``<process>_<temp>c_<vdd>v``)."""


class CornerTableError(ValueError):
    """The decision record's corner table is not the ratified matrix."""


def corner_parts(cid: str) -> tuple[str, str, str]:
    """``(process, temperature, vdd)`` as the ``sim/`` corner id `cid` writes
    them (``tt_25c_3.30v`` gives ``("tt", "25", "3.30")``), each axis as the
    spec's own text; :class:`CornerNameError` when `cid` is no corner id."""
    m = _CORNER_PARTS.fullmatch(cid)
    if not m:
        raise CornerNameError(f"not a sim/ corner id: {cid!r}")
    return m["process"], m["temp"], m["vdd"]


def liberty_corner(cid: str) -> str:
    """The Liberty corner name of the ``sim/`` corner id `cid` by the rule of
    `spec/macro-interface-decision.md`: ``tt_25c_3.30v`` gives ``tt_025C_3v30``."""
    return _format_liberty_corner(*corner_parts(cid))


def _format_liberty_corner(process: str, temp: str, vdd: str) -> str:
    """The Liberty corner name of one corner's three axes, each as the spec's
    own text: what :func:`corner_parts` reads from an id and what the
    ratified matrix holds under it."""
    return f"{process}_{LIB_TEMP[temp]}_{vdd.replace('.', 'v')}"


def _table_cells(line: str) -> list[str]:
    row = line.strip().removeprefix("|").removesuffix("|")
    return [cell.strip() for cell in row.split("|")]


def corner_table(path: Path) -> dict[str, dict[str, str]]:
    """The corner table of the decision record `path` as ``{sim/ corner id:
    {"liberty", "volt", "partner"}}`` in file order. Every row is four
    columns -- ``<sim/ corner id>``, ``<Liberty corner>``, ``<volts>``,
    ``<partner>`` -- whose Liberty name and volts are the naming rule's for
    the axes the ratified matrix holds under the id, the same as
    :func:`liberty_corner` and :func:`corner_parts` make of it; the
    partner is the cell's own text with a minus sign written ``-``. The rows
    must be exactly the ratified matrix: a row that is not four columns, an
    id the matrix does not ratify, an id twice and a ratified id with no
    row each raise :class:`CornerTableError` instead of feeding a view or a
    check."""
    label = path.name
    lines = path.read_text().splitlines()
    headers = [i for i, line in enumerate(lines) if _table_cells(line) == _CORNER_HEADER]
    if len(headers) != 1:
        raise CornerTableError(
            f"{label}: expected one corner-table header, found {len(headers)}"
        )
    rows = iter(lines[headers[0] + 1 :])
    separator = _table_cells(next(rows, ""))
    if len(separator) != len(_CORNER_HEADER) or not all(
        re.fullmatch(r":?-+:?", cell) for cell in separator
    ):
        raise CornerTableError(f"{label}: invalid corner-table separator")

    ratified = corner_axes()
    out: dict[str, dict[str, str]] = {}
    for line in rows:
        if not line.strip():
            break
        cells = _table_cells(line)
        sim = cells[0].strip("`")
        if len(cells) != len(_CORNER_HEADER) or not all(cells):
            raise CornerTableError(
                f"{label}: row {sim} is not a four-column row: "
                "`<sim/ corner id>` | `<Liberty corner>` | <volts> | <partner>"
            )
        sim_cell, lib_cell, volt, partner = cells
        if sim_cell != f"`{sim}`" or sim not in ratified:
            raise CornerTableError(
                f"{label}: row {sim} is not a corner of the ratified matrix"
            )
        if sim in out:
            raise CornerTableError(f"{label}: row {sim} appears twice")
        process, temp, vdd = ratified[sim]
        lib = _format_liberty_corner(process, temp, vdd)
        if lib_cell != f"`{lib}`" or volt != vdd:
            raise CornerTableError(
                f"{label}: row {sim} names {lib_cell} at {volt} V; "
                f"the rule gives {lib} at {vdd} V"
            )
        out[sim] = {
            "liberty": lib,
            "volt": volt,
            "partner": partner.replace("\u2212", "-"),
        }
    missing = [cid for cid in ratified if cid not in out]
    if missing:
        raise CornerTableError(
            f"{label}: no corner-table row for {', '.join(missing)}"
        )
    return out
