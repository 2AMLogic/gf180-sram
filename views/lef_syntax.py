#!/usr/bin/env python3
"""The one reader of the LEF that ``klt lef-abstract`` writes.

``views/check_lef.py``, ``views/route/check_route.py`` and
``views/gen_liberty.py`` all read ``views/sram_256x32.lef`` through
:func:`parse_lef`, so a change in how the file is laid out reaches all three
the same way (issue #875).

It reads only what klt writes, plus the two antenna statements that
``views/antenna.py`` adds. Anything else is refused, because a shape or an area
that was skipped would be one that nobody checks.

Standard library only, so the route check needs no klayout.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator

ANTENNA = ("ANTENNAGATEAREA", "ANTENNADIFFAREA")
# The block each statement belongs in. None is the top level of the file.
PLACES = {
    **dict.fromkeys(("VERSION", "BUSBITCHARS", "DIVIDERCHAR", "MACRO"), (None,)),
    **dict.fromkeys(("CLASS", "FOREIGN", "ORIGIN", "SIZE", "SYMMETRY", "PIN", "OBS"), ("MACRO",)),
    **dict.fromkeys(("DIRECTION", "USE", *ANTENNA, "PORT"), ("PIN",)),
    **dict.fromkeys(("LAYER", "RECT", "POLYGON"), ("PORT", "OBS")),
}
BLOCKS = ("MACRO", "PIN", "PORT", "OBS", "END")
# A line ends wherever ``str.splitlines()`` ends one. A comment runs to the end
# of its line, so if only ``\n`` ended a line, a comment followed by a bare CR
# would hide the statement after it.
_ENDS = r"\n\r\v\f\x1c-\x1e\x85\u2028\u2029"
_LINE = re.compile(rf"[^{_ENDS}]+")
# A run of lines that each hold one whole LAYER, RECT or POLYGON statement and
# nothing else, which is what an OBS is made of. The possessive *+ keeps the
# match from storing every line.
_SHAPES = re.compile(rf"(?:\s*(?:LAYER|RECT|POLYGON)[ \t][A-Za-z0-9_.+\- \t]*[ \t];[ \t]*(?=[{_ENDS}]|\Z))*+")


class LefError(ValueError):
    """The text is not the LEF subset ``klt lef-abstract`` emits."""


def _statements(text: str, skip_obs: bool = False) -> Iterator[list[str]]:
    """Each statement as its words. A block keyword has its line to itself;
    anything else runs to its ``;``, over as many lines as it takes. ``#``
    starts a comment. A ``;`` is a word of its own and the last on its line:
    ``Y;`` would end nothing, and the lines after it would be read as part of
    the same statement.

    With ``skip_obs`` the one-line shapes that follow an ``OBS`` line are
    stepped over without being split into words. :func:`parse_lef` would not
    read them, and it still sees the ``OBS`` and whatever comes after them."""
    words: list[str] = []
    pos = 0
    while line := _LINE.search(text, pos):
        pos = line.end()
        code = line[0].split("#", 1)[0]
        words += code.split()
        if ";" in code and (code.count(";") > 1 or words[-1] != ";"):
            raise LefError(f"';' is not the last word of its line in '{' '.join(words)}'")
        if words and (words[0] in BLOCKS or words[-1] == ";"):
            if skip_obs and words == ["OBS"]:
                pos = _SHAPES.match(text, pos).end()
            yield words
            words = []
    if words:
        raise LefError(f"unterminated statement '{' '.join(words)}'")


def parse_lef(text: str, *, number: Callable = float, skip_obs: bool = False) -> list[dict]:
    """The ``MACRO`` blocks of ``text``: ``{"name", "class", "foreign",
    "origin", "size", "pins", "obs"}``, where a statement the file lacks is
    ``None``. A pin is ``{"name", "direction", "use", "ports", "antenna"}``.
    ``"ports"`` and ``"obs"`` list ``{"layers": [(layer, shapes), ...]}``, a
    shape is ``("RECT" or "POLYGON", [x, y, ...])`` in micrometres, and
    ``"antenna"`` lists ``(keyword, value, layer or None)``.

    ``number`` converts the text of each coordinate and size. The route check
    passes ``Decimal``, because it needs the written value exactly. ``skip_obs``
    leaves ``"obs"`` empty: the obstructions are 99% of the file, and neither
    the route check nor the Liberty generator uses them. An ``OBS`` must still
    be a closed block of ``LAYER``, ``RECT`` and ``POLYGON`` statements in a
    ``MACRO``. Only their layers and coordinates go unread.

    ``VERSION``, ``BUSBITCHARS``, ``DIVIDERCHAR`` and ``SYMMETRY`` are not kept,
    but their arguments are checked like any other. One that lacks its ``;``
    runs on through the next statement, which would otherwise go unread: a
    hidden ``ORIGIN`` reads as the default one."""
    macros: list[dict] = []
    stack: list[tuple] = []  # the open blocks, as (keyword, name, block)
    for words in _statements(text, skip_obs):
        kind, name, block = stack[-1] if stack else (None, None, None)
        keyword, *args = words
        if keyword == "END":
            if stack and args == ([name] if name else []):
                stack.pop()
            elif args != ["LIBRARY"]:
                raise LefError(f"{' '.join(words)} closes nothing that is open")
            elif stack:
                break
            continue
        if kind not in PLACES.get(keyword, ()):
            raise LefError(f"{keyword}: not read {f'inside {kind}' if kind else 'outside a MACRO'}")
        if keyword not in BLOCKS:
            args.pop()  # the ;
        if skip_obs and kind == "OBS":
            continue
        try:
            if keyword == "MACRO":
                name, = args
                macros.append({"name": name, "class": None, "foreign": None, "origin": None,
                               "size": None, "pins": [], "obs": []})
                stack.append((keyword, name, macros[-1]))
            elif keyword == "PIN":
                name, = args
                block["pins"].append({"name": name, "direction": None, "use": None, "ports": [], "antenna": []})
                stack.append((keyword, name, block["pins"][-1]))
            elif keyword in ("PORT", "OBS"):
                () = args
                section = {"layers": []}
                if keyword == "PORT" or not skip_obs:
                    block["ports" if keyword == "PORT" else "obs"].append(section)
                stack.append((keyword, None, section))
            elif keyword == "LAYER":
                layer, = args
                block["layers"].append((layer, []))
            elif keyword in ("RECT", "POLYGON"):
                values = [number(a) for a in args]
                if not block["layers"]:
                    raise ValueError(f"{keyword} outside a LAYER of a PORT or OBS")
                if len(values) % 2 or (len(values) != 4 if keyword == "RECT" else len(values) < 6):
                    raise ValueError("wrong number of coordinates")
                block["layers"][-1][1].append((keyword, values))
            elif keyword in ANTENNA:
                value, *layer = args
                if layer and (len(layer) != 2 or layer[0] != "LAYER"):
                    raise ValueError("expected LAYER name")
                block["antenna"].append((keyword, float(value), layer[1] if layer else None))
            elif keyword in ("CLASS", "DIRECTION", "USE", "FOREIGN", "ORIGIN", "SIZE"):
                if block[keyword.lower()] is not None:
                    raise ValueError("second one in its block")
                if keyword == "FOREIGN":
                    cell, x, y = args
                    value = (cell, number(x), number(y))
                elif keyword == "ORIGIN":
                    x, y = args
                    value = (number(x), number(y))
                elif keyword == "SIZE":
                    width, by, height = args
                    if by != "BY":
                        raise ValueError("expected 'SIZE w BY h'")
                    value = (number(width), number(height))
                else:
                    value, = args
                    if not value.isupper():  # "USE power" must not pass a check that looks for POWER
                        raise ValueError("expected a keyword in upper case")
                block[keyword.lower()] = value
            elif keyword == "SYMMETRY":
                if not args or set(args) - {"X", "Y", "R90"}:
                    raise ValueError("expected only X, Y and R90")
            elif len(args) != 1:  # VERSION, BUSBITCHARS and DIVIDERCHAR
                raise ValueError("expected one value")
        except (ValueError, ArithmeticError) as exc:
            raise LefError(f"cannot read '{' '.join(words)}' ({exc or type(exc).__name__})") from exc
    if stack:
        raise LefError("unclosed block at the end of the file")
    return macros
