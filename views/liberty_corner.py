#!/usr/bin/env python3
"""Single owner of the Liberty corner naming rule
(`spec/macro-interface-decision.md` "Liberty corner names").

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
decomposition) and :func:`liberty_corner` (the name formatting) are now
the one implementation, and both commands import them from here.

What each command still does on its own is unchanged. The generator
checks every ratified corner against the decision record's table and
reads the logic-library partner column. The checker does not import the
generator: it runs it as a subprocess, parses the Liberty it wrote with
its own parser, traces every value to its record row, and holds each
table row and each coverage entry to the rule through this module alone.
"""

from __future__ import annotations

import re

LIB_TEMP = {"-40": "n40C", "25": "025C", "125": "125C"}
_CORNER_PARTS = re.compile(r"(?P<process>\w+)_(?P<temp>-?\d+)c_(?P<vdd>[\d.]+)v")


class CornerNameError(ValueError):
    """The text is not a ``sim/`` corner id (``<process>_<temp>c_<vdd>v``)."""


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
    process, temp, vdd = corner_parts(cid)
    return f"{process}_{LIB_TEMP[temp]}_{vdd.replace('.', 'v')}"
