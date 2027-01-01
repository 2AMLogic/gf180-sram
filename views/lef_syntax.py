#!/usr/bin/env python3
"""Single owner of the grammar ``klt lef-abstract`` writes: the one reader
of the delivered LEF subset.

``views/sram_256x32.lef`` feeds two checks, and both need its ``MACRO``,
``SIZE``, ``PIN``, ``PORT``, ``LAYER`` and ``RECT`` statements: the geometry
check (``views/check_lef.py``, issue #199), which holds every ``PIN`` and
``OBS`` shape to the drawn metal and, since issue #1059, each pin's
``ANTENNAGATEAREA`` and ``ANTENNADIFFAREA`` to the GDS; and the routed-net
check (``views/route/check_route.py``, issue #855), which lands the DEF's
wiring on each pin's ``PORT`` rectangle. The Liberty generator
(``views/gen_liberty.py``, issue #901) reads the same file for one more
thing, the ``MACRO``'s ``SIZE``, which becomes the cell's ``area``.

Why this module exists (#875). The geometry check joined each statement
across line breaks to its ``;``; the route check, added later, read one
line at a time. One file therefore read two ways: with a line break
between ``SIZE 669.3300`` and ``BY 611.6250 ;`` -- one formatting change
in the generator -- the geometry check passed and the route check failed
with ``cannot read 'SIZE 669.3300'``, which looks like a routing problem.
A syntax adjustment needed matching work in two readers, and nothing held
them together. :func:`parse_lef` is now the one read, and each of the three
imports it from here.

What each check still does on its own is unchanged; each sets the two
knobs of the one read:

* ``number`` turns a coordinate's text into a value. ``float`` (the
  default) is what the geometry check compares to the GDS.
  ``decimal.Decimal`` keeps what the file wrote, which the route check
  needs: it tests exact membership of the DEF's grid, and a coordinate
  such as ``32.7600`` leaves a 1/1000 um grid once rounded through
  ``float`` (``32.76 * 1000`` is ``32759.999999999996`` there).
* ``skip_obs`` leaves ``"obs"`` empty. The route check grades pins only and
  the generator reads only the ``SIZE``, and the committed abstract's
  obstructions are nothing either reads. An ``OBS`` is a block still: it
  must close before its ``MACRO`` does.

Geometry other than ``RECT`` and ``POLYGON`` is refused by name rather
than skipped: it is outside what ``klt lef-abstract`` emits, and a reader
that stepped over a ``PATH`` would grade an abstract against metal it
never read. An antenna statement other than the two ``views/antenna.py``
writes is refused the same way (issue #1059): the checker holds those two
to the GDS, and a third it stepped over would be one nobody measures.

Standard library only, so the route check stays plain Python.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import TypeVar

_BLOCKS = ("MACRO", "PIN", "PORT", "OBS", "END")
# The text is split into lines a batch at a time (#2350): up to this many
# characters, then the rest of the line they end in and that line's whole
# ending, so a batch never ends inside a line or between the two characters
# of a CRLF. The endings are the ones ``str.splitlines()`` splits at: the
# lines are the same ones, and a file written with any of them is read in
# batches. A batch runs past this size only to finish its last line.
_BATCH_CHARS = 65536
_LINE_BATCH = re.compile(
    rf".{{1,{_BATCH_CHARS}}}.*?(?:\r\n|[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]|\Z)",
    re.DOTALL,
)
# The antenna statements of a PIN this reader keeps, and no other.
ANTENNA = ("ANTENNAGATEAREA", "ANTENNADIFFAREA")
_N = TypeVar("_N", float, Decimal)


class LefError(ValueError):
    """The text is not the LEF subset ``klt lef-abstract`` emits."""


def _lines(text: str) -> Iterator[str]:
    """The lines of ``text.splitlines()``, in order, without the list of
    them all: a batch of complete lines is split once the one before it is
    used up. The macro abstract is tens of thousands of lines, and a read
    that keeps only its pins or its ``SIZE`` held little else (#2350)."""
    for batch in _LINE_BATCH.finditer(text):
        yield from batch[0].splitlines()


def _statements(text: str):
    """Split LEF text into statements, each its complete text, left for the
    reader to split into words if it reads it. A block keyword
    (``MACRO n``, ``PIN n``, ``PORT``, ``OBS``, ``END [n]``) is a statement on
    its own; any other statement runs to its ``;`` across line breaks. ``#``
    starts a comment. A ``;`` with nothing before it is refused.

    A statement that ends on its own line is yielded from that line, and only
    the lines before a ``;`` on a later one are joined to it (#2458): what
    ``klt lef-abstract`` emits is complete on one line, and each of the
    abstract's tens of thousands of statements was buffered only to be joined
    back alone."""
    pending: list[str] = []
    for raw in _lines(text):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if not pending and line.split(None, 1)[0].upper() in _BLOCKS:
            yield line
            continue
        if line.endswith(";"):
            if pending:
                line = f"{' '.join(pending)} {line}"
                pending = []
            statement = line[:-1]
            if not statement:
                raise LefError("empty statement: ';' terminates nothing")
            yield statement
        else:
            pending.append(line)
    if pending:
        raise LefError(f"unterminated statement '{' '.join(pending)}'")


def _numbers(words: list[str], number: Callable[[str], _N], *, count: int | None = None) -> list[_N]:
    if count is not None and len(words) != count:
        raise LefError(f"{' '.join(words)}: expected {count} numbers, got {len(words)}")
    try:
        return [number(w) for w in words]
    except (ValueError, ArithmeticError) as exc:
        raise LefError(f"{' '.join(words)}: not numbers") from exc


def parse_lef(text: str, *, number: Callable[[str], _N] = float, skip_obs: bool = False) -> list[dict]:
    """Parse the LEF subset ``klt lef-abstract`` emits into its ``MACRO``
    blocks: ``{"name", "class", "foreign", "origin", "size", "pins", "obs"}``.
    A pin is ``{"name", "direction", "use", "ports", "antenna"}``, its
    ``"ports"`` a list of ``{"layers": [(layer, shapes), ...]}`` and its
    ``"antenna"`` a list of ``(keyword, value, layer)`` in file order, one
    per ``ANTENNAGATEAREA value [LAYER name]`` or ``ANTENNADIFFAREA value
    [LAYER name]`` statement, ``layer`` being ``None`` without one. Each of a macro's
    ``"obs"`` is the same kind of block. A shape is ``("RECT", [x0, y0, x1,
    y1])`` or ``("POLYGON", [x, y, ...])`` in micrometres, each coordinate
    made by ``number`` from its text. Statements that carry no geometry or
    identity (``VERSION``, ``SYMMETRY``) are skipped. Raises
    :class:`LefError` on text that does not nest: an unclosed block, an
    ``END`` closing nothing that is open, a statement outside its block, a
    ``PATH`` or ``VIA`` where only a ``RECT`` or ``POLYGON`` is read, an
    antenna statement outside a ``PIN`` or inside its ``PORT``, malformed,
    or one of any other kind. With ``skip_obs`` the ``OBS`` statements are
    stepped over unread, and every macro's ``"obs"`` stays empty."""
    macros: list[dict] = []
    macro = pin = section = None
    skipping = False
    for statement in _statements(text):
        if skipping:
            skipping = statement.strip().upper() != "END"
            continue
        words = statement.split()
        kw = words[0].upper()
        if kw == "MACRO":
            if macro is not None or len(words) != 2:
                raise LefError(f"MACRO {' '.join(words[1:])}: inside another MACRO or without one name")
            macro = {"name": words[1], "class": None, "foreign": None, "origin": None,
                     "size": None, "pins": [], "obs": []}
            macros.append(macro)
        elif kw == "PIN":
            if macro is None or pin is not None or section is not None or len(words) != 2:
                raise LefError(f"PIN {' '.join(words[1:])}: outside a MACRO, nested, or without one name")
            pin = {"name": words[1], "direction": None, "use": None, "ports": [], "antenna": []}
            macro["pins"].append(pin)
        elif kw in ("PORT", "OBS"):
            owner = pin if kw == "PORT" else macro
            if owner is None or section is not None or (kw == "OBS" and pin is not None) or len(words) != 1:
                raise LefError(f"{kw}: outside its block or nested")
            if skip_obs and kw == "OBS":
                skipping = True
                continue
            section = {"layers": []}
            (pin["ports"] if kw == "PORT" else macro["obs"]).append(section)
        elif kw == "END":
            name = words[1] if len(words) > 1 else None
            if name is None and section is not None:
                section = None
            elif name is None:
                raise LefError("END closes nothing that is open")
            elif section is None and pin is not None and name == pin["name"]:
                pin = None
            elif section is None and pin is None and macro is not None and name == macro["name"]:
                macro = None
            elif name == "LIBRARY":
                pass
            else:
                raise LefError(f"END {name} closes nothing that is open")
        elif kw == "LAYER":
            if section is None or len(words) != 2:
                raise LefError(f"LAYER {' '.join(words[1:])}: outside a PORT or OBS")
            section["layers"].append((words[1], []))
        elif kw == "RECT":
            if section is None or not section["layers"]:
                raise LefError("RECT outside a LAYER of a PORT or OBS")
            section["layers"][-1][1].append(("RECT", _numbers(words[1:], number, count=4)))
        elif kw == "POLYGON":
            if section is None or not section["layers"] or len(words) < 7 or len(words) % 2 != 1:
                raise LefError("POLYGON outside a LAYER of a PORT or OBS, or with an odd number of coordinates")
            section["layers"][-1][1].append(("POLYGON", _numbers(words[1:], number)))
        elif kw in ("PATH", "VIA"):
            raise LefError(f"{kw}: not read, only RECT and POLYGON geometry is")
        elif kw in ANTENNA:
            if pin is None or section is not None:
                raise LefError(f"{kw} outside a PIN, or inside its PORT")
            if len(words) not in (2, 4) or (len(words) == 4 and words[2].upper() != "LAYER"):
                raise LefError(f"{' '.join(words)}: expected {kw} value [LAYER name]")
            pin["antenna"].append((kw, _numbers([words[1]], number)[0], words[3] if len(words) == 4 else None))
        elif kw.startswith("ANTENNA"):
            raise LefError(f"{kw}: not read, only {' and '.join(ANTENNA)} are")
        elif kw in ("DIRECTION", "USE"):
            if pin is None or section is not None or len(words) != 2:
                raise LefError(f"{kw} outside a PIN")
            pin[kw.lower()] = words[1].upper()
        elif kw == "FOREIGN":
            if macro is None or pin is not None or section is not None or len(words) != 4:
                raise LefError("expected FOREIGN cell x y inside a MACRO")
            if macro["foreign"] is not None:
                raise LefError("duplicate FOREIGN in MACRO")
            macro["foreign"] = (words[1], *_numbers(words[2:], number))
        elif kw == "CLASS":
            if macro is None or len(words) < 2:
                raise LefError(f"{kw} outside a MACRO or without a value")
            macro[kw.lower()] = words[1]
        elif kw == "ORIGIN":
            if macro is None or section is not None:
                raise LefError("ORIGIN outside a MACRO")
            macro["origin"] = tuple(_numbers(words[1:], number, count=2))
        elif kw == "SIZE":
            if macro is None or len(words) != 4 or words[2].upper() != "BY":
                raise LefError("SIZE outside a MACRO or not 'SIZE w BY h'")
            width, height = _numbers([words[1], words[3]], number)
            macro["size"] = (width, height)
    if macro is not None or pin is not None or section is not None:
        raise LefError("unclosed block at the end of the file")
    return macros
