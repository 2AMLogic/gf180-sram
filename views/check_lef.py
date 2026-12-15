#!/usr/bin/env python3
"""Check the full-macro LEF abstract against what it abstracts (issue #199).

``views/sram_256x32.lef`` is ``klt lef-abstract``'s abstract of the committed
``layout/macro/sram_256x32.gds``, written through ``views/sram_256x32.socket.json``.
``views/verify.sh`` regenerates the LEF and sets its FOREIGN offset from the
socket. This checker independently reads the delivered LEF and fails on

* a ``MACRO`` that is not the GDS top cell ``sram_256x32`` (the behavioural
  model's module name too), is not ``CLASS BLOCK``, or is not the GDS
  bounding box in size, or whose FOREIGN offset differs from its lower-left;
* a pin set that is not exactly ``design/check_macro_pins.py``'s
  ``expected()``, or a duplicated ``PIN``;
* a ``DIRECTION`` that differs from the model's port declaration, a ``USE``
  that is not ``SIGNAL`` (``POWER`` for ``VDD``, ``GROUND`` for ``VSS``), a
  signal pin that is not one Metal2 ``PORT`` rectangle containing its GDS
  label and reaching the bottom edge, or a supply pin that is not one Metal3
  ``PORT`` rectangle containing its GDS label, lying in the top 12 um and
  touching an edge of the outline (``spec/periphery-architecture.md``, "Pin
  placement and layers");
* ``PIN`` + ``OBS`` geometry that is not exactly the drawn Metal1/Metal2/Metal3
  once the GDS bounding box's lower-left corner is subtracted. ``klt
  lef-abstract`` works in the GDS frame and shifts by the socket outline's
  ``x0``/``y0``; this macro's lower-left corner is at (0, -252.525) um, so a
  LEF ``y`` is the GDS ``y`` + 252.525. Metal in neither a ``PIN`` nor an
  ``OBS``, and a ``PIN``/``OBS`` shape over no metal, both fail.

Needs the ``klayout`` module (``uv run --with klayout python3 ...``), no PDK.

    python3 views/check_lef.py [--lef PATH] [--gds PATH]
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from collections import Counter
from pathlib import Path

import klayout.db as kdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from layout.common import ROOT, load_module  # noqa: E402

TOP = "sram_256x32"
GDS = "layout/macro/sram_256x32.gds"
LEF = "views/sram_256x32.lef"
MODEL = "views/sram_256x32.v"

# gf180mcu: the GDS layer number of each LEF routing layer this macro draws
# on (libs.tech/klayout/tech/gf180mcu.map: 34 Metal1, 36 Metal2, 42 Metal3; a
# layer's drawing and label datatypes share the number).
ROUTING = {"Metal1": 34, "Metal2": 36, "Metal3": 42}
SIGNAL_LAYER, SUPPLY_LAYER = "Metal2", "Metal3"
# spec/periphery-architecture.md "Pin placement and layers", read as
# layout/macro/check_pins.py reads it on the GDS: a signal pin is a Metal2 stub
# at the bottom edge; the supply straps lie within TOP_EDGE_UM of the top,
# where only VDD touches it -- VSS's strap ends 2.5 um short of the edge and,
# like VDD, runs out to the left and right edges.
TOP_EDGE_UM = 12.0
SUPPLY_USE = {"VDD": "POWER", "VSS": "GROUND"}

_BLOCKS = ("MACRO", "PIN", "PORT", "OBS", "END")


class LefError(ValueError):
    """The text is not the LEF subset ``klt lef-abstract`` emits."""


def _statements(text: str):
    """Split LEF text into statements, each a list of words. A block keyword
    (``MACRO n``, ``PIN n``, ``PORT``, ``OBS``, ``END [n]``) is a statement on
    its own; any other statement runs to its ``;`` across line breaks. ``#``
    starts a comment."""
    pending = ""
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if not pending and line.split()[0].upper() in _BLOCKS:
            yield line.split()
            continue
        pending = f"{pending} {line}".strip()
        if pending.endswith(";"):
            yield pending[:-1].split()
            pending = ""
    if pending:
        raise LefError(f"unterminated statement '{pending}'")


def _numbers(words: list[str], count: int) -> list[float]:
    if len(words) != count:
        raise LefError(f"{' '.join(words)}: expected {count} numbers, got {len(words)}")
    try:
        return [float(w) for w in words]
    except ValueError as exc:
        raise LefError(f"{' '.join(words)}: not numbers") from exc


def parse_lef(text: str) -> list[dict]:
    """Parse the LEF subset ``klt lef-abstract`` emits into its ``MACRO``
    blocks: ``{"name", "class", "foreign", "origin", "size", "pins", "obs"}``.
    A pin is ``{"name", "direction", "use", "ports"}``; a PORT and an OBS are
    lists of ``(layer, shapes)``, each shape ``("RECT", [x0, y0, x1, y1])`` or
    ``("POLYGON", [x, y, ...])`` in micrometres. Statements that carry no
    geometry or identity (``VERSION``, ``SYMMETRY``, antenna areas) are
    skipped. Raises :class:`LefError` on text that does not nest: an unclosed
    block, an ``END`` closing nothing that is open, a statement outside its
    block."""
    macros: list[dict] = []
    macro = pin = section = None
    for words in _statements(text):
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
            pin = {"name": words[1], "direction": None, "use": None, "ports": []}
            macro["pins"].append(pin)
        elif kw in ("PORT", "OBS"):
            owner = pin if kw == "PORT" else macro
            if owner is None or section is not None or (kw == "OBS" and pin is not None) or len(words) != 1:
                raise LefError(f"{kw}: outside its block or nested")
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
            section["layers"][-1][1].append(("RECT", _numbers(words[1:], 4)))
        elif kw == "POLYGON":
            if section is None or not section["layers"] or len(words) < 7 or len(words) % 2 != 1:
                raise LefError("POLYGON outside a LAYER of a PORT or OBS, or with an odd number of coordinates")
            section["layers"][-1][1].append(("POLYGON", _numbers(words[1:], len(words) - 1)))
        elif kw in ("DIRECTION", "USE"):
            if pin is None or section is not None or len(words) != 2:
                raise LefError(f"{kw} outside a PIN")
            pin[kw.lower()] = words[1].upper()
        elif kw == "FOREIGN":
            if macro is None or pin is not None or section is not None or len(words) != 4:
                raise LefError("expected FOREIGN cell x y inside a MACRO")
            if macro["foreign"] is not None:
                raise LefError("duplicate FOREIGN in MACRO")
            macro["foreign"] = (words[1], *_numbers(words[2:], 2))
        elif kw == "CLASS":
            if macro is None or len(words) < 2:
                raise LefError(f"{kw} outside a MACRO or without a value")
            macro[kw.lower()] = words[1]
        elif kw == "ORIGIN":
            if macro is None or section is not None:
                raise LefError("ORIGIN outside a MACRO")
            macro["origin"] = tuple(_numbers(words[1:], 2))
        elif kw == "SIZE":
            if macro is None or len(words) != 4 or words[2].upper() != "BY":
                raise LefError("SIZE outside a MACRO or not 'SIZE w BY h'")
            width, height = _numbers([words[1], words[3]], 2)
            macro["size"] = (width, height)
    if macro is not None or pin is not None or section is not None:
        raise LefError("unclosed block at the end of the file")
    return macros


def _um(dbu: float, box: kdb.Box) -> str:
    return (f"({box.left * dbu:g}, {box.bottom * dbu:g}) .. "
            f"({box.right * dbu:g}, {box.top * dbu:g}) um")


def validate(lef_path, gds_path, *, top: str, names, directions: dict) -> tuple[list[str], str | None]:
    """Every way the LEF abstract at ``lef_path`` disagrees with the GDS at
    ``gds_path`` (top cell ``top``), the expected pin ``names`` and the model's
    ``{name: "INPUT" | "OUTPUT" | "INOUT"}`` ``directions``, and when there is
    none the PASS line the CLI prints -- both from one read of each input. An
    unreadable or malformed LEF is one error on its own; beside any error the
    line is ``None``."""
    try:
        macros = parse_lef(Path(lef_path).read_text())
    except (LefError, OSError, UnicodeDecodeError) as exc:
        return [f"{lef_path}: not a readable LEF abstract ({exc})"], None
    if len(macros) != 1:
        return [f"{lef_path}: expected exactly one MACRO, found {len(macros)}"], None
    m = macros[0]
    errors: list[str] = []
    if m["name"] != top:
        errors.append(f"MACRO {m['name']}: expected the GDS top cell name {top}")
    if m["class"] != "BLOCK":
        errors.append(f"MACRO {m['name']}: CLASS {m['class']}, expected BLOCK")
    if m["origin"] not in (None, (0.0, 0.0)):
        errors.append(f"ORIGIN {m['origin'][0]:g} {m['origin'][1]:g}: expected 0 0, every "
                      "coordinate is read from the bounding box's lower-left corner")

    ly = kdb.Layout()
    ly.read(gds_path)
    cell = ly.cell(top)
    if cell is None:
        return [f"{gds_path}: no top cell {top}"], None
    bb = cell.bbox()
    dbu = ly.dbu
    origin = (bb.left * dbu, bb.bottom * dbu)
    if m["foreign"] is None:
        errors.append("no FOREIGN cell and origin")
    else:
        name, x, y = m["foreign"]
        if name != top:
            errors.append(f"FOREIGN {name}: expected the GDS cell {top}")
        if not all(math.isclose(a, b, rel_tol=0, abs_tol=1e-9) for a, b in zip((x, y), origin)):
            errors.append(f"FOREIGN {name} {x:g} {y:g}: expected the GDS lower-left "
                          f"({origin[0]:g}, {origin[1]:g}) um")
    if m["size"] is None:
        errors.append("no SIZE")
    elif tuple(round(v / dbu) for v in m["size"]) != (bb.width(), bb.height()):
        errors.append(f"SIZE {m['size'][0]:g} BY {m['size'][1]:g}: differs from the GDS "
                      f"bounding box {bb.width() * dbu:g} BY {bb.height() * dbu:g} um")

    drawn_by_number = {number: kdb.Region() for number in ROUTING.values()}
    labels: dict[str, list] = {}
    for li in ly.layer_indexes():
        number = ly.get_info(li).layer
        if number in drawn_by_number:
            drawn_by_number[number] += kdb.Region(cell.begin_shapes_rec(li))
        for text in kdb.Texts(cell.begin_shapes_rec(li)).each():
            labels.setdefault(text.string, []).append((number, text.x, text.y))

    def dbu_box(values: list[float]) -> kdb.Box:
        return kdb.Box(*(round(v / dbu) for v in values))

    pins = m["pins"]
    counts = Counter(p["name"] for p in pins)
    duplicates = sorted(n for n, c in counts.items() if c > 1)
    if duplicates:
        errors.append(f"duplicate PIN blocks: {duplicates}")
    missing = [n for n in names if n not in counts]
    if missing:
        errors.append(f"missing pins: {missing}")
    unexpected = sorted(set(counts) - set(names))
    if unexpected:
        errors.append(f"unexpected pins: {unexpected}")

    for p in pins:
        n = p["name"]
        supply = n in SUPPLY_USE
        layer = SUPPLY_LAYER if supply else SIGNAL_LAYER
        if p["direction"] != directions.get(n):
            errors.append(f"{n}: DIRECTION {p['direction']}, the model declares {directions.get(n)}")
        if p["use"] != SUPPLY_USE.get(n, "SIGNAL"):
            errors.append(f"{n}: USE {p['use']}, expected {SUPPLY_USE.get(n, 'SIGNAL')}")
        ports = p["ports"]
        if (len(ports) != 1 or len(ports[0]["layers"]) != 1 or ports[0]["layers"][0][0] != layer
                or [k for k, _v in ports[0]["layers"][0][1]] != ["RECT"]):
            found = "; ".join(f"PORT on {l} with {len(sh)} shape(s)"
                              for port in ports for l, sh in port["layers"]) or "no PORT"
            errors.append(f"{n}: expected one PORT on {layer} with one RECT, found {found}")
            continue
        rect = dbu_box(ports[0]["layers"][0][1][0][1])
        hits = labels.get(n, [])
        if len(hits) != 1:
            errors.append(f"{n}: {len(hits)} GDS label(s) named like the pin, expected one")
            continue
        number, x, y = hits[0]
        if number != ROUTING[layer]:
            errors.append(f"{n}: GDS label on GDS layer {number}, which is not {layer} ({ROUTING[layer]})")
        point = kdb.Point(x - bb.left, y - bb.bottom)
        if not rect.contains(point):
            errors.append(f"{n}: PORT {_um(dbu, rect)} does not contain its GDS label at "
                          f"({point.x * dbu:g}, {point.y * dbu:g}) um once the GDS origin "
                          f"({origin[0]:g}, {origin[1]:g}) is subtracted")
        if supply:
            if rect.top < bb.top - bb.bottom - round(TOP_EDGE_UM / dbu):
                errors.append(f"{n}: PORT {_um(dbu, rect)} does not lie in the top "
                              f"{TOP_EDGE_UM:g} um of the macro")
            if not (rect.left <= 0 or rect.bottom <= 0
                    or rect.right >= bb.width() or rect.top >= bb.height()):
                errors.append(f"{n}: PORT {_um(dbu, rect)} touches no edge of the macro")
        elif rect.bottom != 0:
            errors.append(f"{n}: PORT {_um(dbu, rect)} does not reach the bottom edge of the macro")

    blocks = [port for p in pins for port in p["ports"]] + m["obs"]
    abstracts = {layer: kdb.Region() for layer in ROUTING}
    unmapped: set[str] = set()
    shapes = 0
    for b in blocks:
        for l, sh in b["layers"]:
            shapes += len(sh)
            abstract = abstracts.get(l)
            if abstract is None:
                unmapped.add(l)
                continue
            for kind, values in sh:
                if kind == "RECT":
                    abstract.insert(dbu_box(values))
                else:
                    abstract.insert(kdb.SimplePolygon(
                        [kdb.Point(round(x / dbu), round(y / dbu))
                         for x, y in zip(values[0::2], values[1::2])]))
    if unmapped:
        errors.append(f"LEF layer(s) no GDS layer is mapped to: {sorted(unmapped)}")

    shift = kdb.Trans(-bb.left, -bb.bottom)
    outline = kdb.Region(kdb.Box(0, 0, bb.width(), bb.height()))
    for layer, number in ROUTING.items():
        drawn = drawn_by_number[number].merged().transformed(shift) & outline
        abstract = abstracts[layer]
        if drawn.is_empty() and abstract.is_empty():
            continue
        diff = drawn ^ abstract
        if not diff.is_empty():
            lost = (drawn - abstract).area() * dbu * dbu
            spare = (abstract - drawn).area() * dbu * dbu
            errors.append(f"{layer}: PIN + OBS differ from the drawn metal on GDS layer {number}: "
                          f"{lost:g} um^2 of metal in neither PIN nor OBS, "
                          f"{spare:g} um^2 of PIN/OBS over no metal")
    if errors:
        return errors, None
    return [], (f"PASS: MACRO {m['name']}, SIZE {m['size'][0]:g} BY {m['size'][1]:g} um, the GDS "
                f"bounding box; {len(pins)} pins, exactly the #198 list, no duplicate; every "
                f"DIRECTION is the model's; {len(pins) - len(SUPPLY_USE)} signal pins on "
                f"{SIGNAL_LAYER} reach the bottom edge, {'/'.join(SUPPLY_USE)} on {SUPPLY_LAYER} lie "
                f"in the top {TOP_EDGE_UM:g} um and touch an edge; PIN + OBS ({shapes} shapes) are "
                f"exactly the drawn {'/'.join(ROUTING)} once the GDS origin ({origin[0]:g}, "
                f"{origin[1]:g}) is subtracted")


def check(lef_path, gds_path, *, top: str, names, directions: dict) -> list[str]:
    """:func:`validate`'s diagnostics alone."""
    return validate(lef_path, gds_path, top=top, names=names, directions=directions)[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lef", default=os.path.join(ROOT, LEF), help="default: " + LEF)
    ap.add_argument("--gds", default=os.path.join(ROOT, GDS), help="default: " + GDS)
    args = ap.parse_args()
    lef_path, gds_path = args.lef, args.gds

    pins = load_module("_check_lef_macro_pins", "design/check_macro_pins.py")
    errors, summary = validate(lef_path, gds_path, top=TOP, names=pins.expected(),
                               directions=pins.verilog_port_directions(os.path.join(ROOT, MODEL)))
    if errors:
        print(f"FAIL: {len(errors)} problem(s) in {os.path.relpath(lef_path, ROOT)}")
        for e in errors:
            print("  " + e)
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
