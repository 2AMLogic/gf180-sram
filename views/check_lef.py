#!/usr/bin/env python3
"""Check the macro's LEF abstract against the layout it abstracts (issue #199).

    python3 views/check_lef.py [--lef PATH] [--gds PATH] [--controls]
                               [--abstract PATH]

``klt lef-abstract`` writes ``views/sram_256x32.lef`` from
``layout/macro/sram_256x32.gds``. This reads both again and fails unless:

* the ``MACRO`` is a ``BLOCK`` with the name, size and lower-left corner of the
  GDS top cell. LEF coordinates start at that corner, GDS ones do not;
* the pins are exactly ``design/check_macro_pins.py``'s ``expected()``, with
  the behavioural model's directions. A signal pin is one Metal2 rectangle that
  reaches the bottom edge. ``VDD`` and ``VSS`` are one Metal3 rectangle each, in
  the top 12 um and touching an edge. Each holds its one GDS label
  (``spec/periphery-architecture.md``, "Pin placement and layers");
* the GDS labels each of those pins once and holds no other text, on any layer
  of any cell. A signal's label is on 36/10 and a supply's on 42/10. The 4 x 4
  dbu square centred on a label is all drawn metal of its own layer, 36/0 or
  42/0. A supply's label is itself in the top 12 um, and ``D[i]``, ``WEN[i]``
  and ``Q[i]`` each run left to right as ``i`` increases;
* ``PIN`` and ``OBS`` together are exactly the drawn Metal1, Metal2 and Metal3;
* each signal pin states the gate and diffusion area that ``views/antenna.py``
  measures on its net, and the supplies state none (``spec/antenna-decision.md``).

``--abstract`` takes klt's own output. With the antenna areas added it must be
the LEF byte for byte. ``--controls`` also runs the antenna check on three wrong
copies of the pins and fails if it accepts one. ``views/verify.sh`` uses both.

Needs the ``klayout`` module, no PDK.
"""
from __future__ import annotations

import argparse
import difflib
import os
import re
import sys
from collections import Counter
from decimal import Decimal
from functools import cache
from itertools import islice
from pathlib import Path

import klayout.db as kdb

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from antenna import DIFF, DRAWN, GATE, LABEL_DATATYPE, ROUTING, AntennaError, add_to_lef, measure  # noqa: E402
from design import check_macro_pins  # noqa: E402
from lef_syntax import LefError, parse_lef  # noqa: E402

TOP = "sram_256x32"
GDS = "layout/macro/sram_256x32.gds"
LEF = "views/sram_256x32.lef"
MODEL = "views/sram_256x32.v"
SIGNAL_LAYER, SUPPLY_LAYER = "Metal2", "Metal3"
PROBE_DBU = 2  # a label has its own drawn metal this far to every side
SLICE_BUSES = ("D", "WEN", "Q")  # bit i is in slice i, and slice i is the i-th from the left
ANTENNA_TOLERANCE_UM2 = 0.5e-4  # the LEF states four decimals


def antenna_errors(pins: list[dict], areas: dict[str, dict]) -> list[str]:
    """The ``pins`` whose antenna statements are not the measured ``areas``."""
    errors = []
    for pin in pins:
        name, stated = pin["name"], pin["antenna"]
        if name not in areas and name not in check_macro_pins.SUPPLY_USE:
            errors.append(f"{name}: views/antenna.py measured no area for this pin, so none is checked")
            continue
        want = {} if name in check_macro_pins.SUPPLY_USE else {
            keyword: areas[name][kind] for keyword, kind in ((GATE, "gate"), (DIFF, "diff")) if areas[name][kind] > 0}
        # "not <=" rather than ">", so that a stated nan is not within the tolerance
        if sorted(k for k, _, _ in stated) != sorted(want) or any(
                layer or not abs(value - want[k]) <= ANTENNA_TOLERANCE_UM2 for k, value, layer in stated):
            errors.append(f"{name}: states the antenna areas {stated}, the GDS measures {want} um^2")
    return errors


def missed_controls(pins: list[dict], areas: dict[str, dict]) -> list[str]:
    """The wrong antenna statements that :func:`antenna_errors` accepts."""
    def with_area(keyword: str) -> dict:
        return next((p for p in pins if any(k == keyword for k, _, _ in p["antenna"])), pins[0])

    gate, diff = with_area(GATE), with_area(DIFF)
    vdd = next(p for p in pins if p["name"] == "VDD")
    wrong = {
        "a gate area 0.01 um^2 too large": (gate, [(k, v + 0.01 * (k == GATE), l) for k, v, l in gate["antenna"]]),
        "a missing diffusion area": (diff, [a for a in diff["antenna"] if a[0] != DIFF]),
        "an area on VDD": (vdd, [(DIFF, 1.0, None)]),
    }
    return [f"negative control: {what} was not reported" for what, (pin, antenna) in wrong.items()
            if not antenna_errors([{**pin, "antenna": antenna}], areas)]


def validate(lef: bytes, layout: kdb.Layout, *, top: str, names, directions: dict,
             controls: bool = False, areas: dict[str, dict] | None = None) -> tuple[list[str], str | None]:
    """Every difference between the ``lef`` text and ``layout``, and the line
    the CLI prints when there is none. ``names`` are the expected pins and
    ``directions`` the model's. ``areas`` saves measuring them again."""
    dbu, step = layout.dbu, Decimal(repr(layout.dbu))
    cell = layout.cell(top)
    if cell is None:
        return [f"the GDS has no top cell {top}"], None

    @cache  # the macro's 747,056 coordinates are 9,948 different texts
    def to_dbu(text: str) -> int:
        value = Decimal(text) / step  # exact, where a float would need a tolerance
        if value % 1:
            raise ValueError(f"{text} is off the {dbu:g} um grid")
        if abs(value) >= 2 ** 31:
            raise ValueError(f"{text} is beyond the coordinates a layout holds")
        return int(value)

    try:
        macros = parse_lef(lef.decode(), number=to_dbu)
    except (LefError, UnicodeDecodeError) as exc:
        return [f"not a readable LEF abstract ({exc})"], None
    if len(macros) != 1:
        return [f"expected exactly one MACRO, found {len(macros)}"], None
    macro, = macros
    pins = macro["pins"]
    box = cell.bbox()
    errors: list[str] = []

    def expect(what: str, found, wanted) -> None:
        if found != wanted:
            errors.append(f"{what} {found}, expected {wanted}")

    expect("MACRO", macro["name"], top)
    expect("CLASS", macro["class"], "BLOCK")
    expect("ORIGIN (in dbu)", macro["origin"] or (0, 0), (0, 0))
    expect("FOREIGN (in dbu)", macro["foreign"], (top, box.left, box.bottom))
    expect("SIZE (in dbu)", macro["size"], (box.width(), box.height()))
    found, wanted = Counter(p["name"] for p in pins), Counter(names)
    errors += [f"{what} pins: {sorted(extra)}" for what, extra in
               (("missing", wanted - found), ("unexpected or repeated", found - wanted)) if extra]

    # Each text the top cell places, in the GDS frame, and each it does not.
    texts: dict[str, list] = {}
    unplaced: list[str] = []
    drawn = {number: kdb.Region() for number in ROUTING.values()}
    shift = kdb.Trans(-box.left, -box.bottom)
    placed = {cell.cell_index(), *cell.called_cells()}
    for index in layout.layer_indexes():
        info = layout.get_info(index)
        on = f"{info.layer}/{info.datatype}"
        for text in kdb.Texts(cell.begin_shapes_rec(index)).each():
            texts.setdefault(text.string, []).append((on, kdb.Point(text.x, text.y)))
        unplaced += [f"{shape.text.string} on {on} in {other.name}" for other in layout.each_cell()
                     if other.cell_index() not in placed for shape in other.shapes(index).each(kdb.Shapes.STexts)]
        if info.layer in drawn:
            drawn[info.layer] += kdb.Region(cell.begin_shapes_rec(index))
    spare = sorted(f"{string} on {on}" for string, each in texts.items() if string not in wanted for on, _ in each)
    errors += [f"GDS text {what}: {extra}" for what, extra in
               (("that labels no pin", spare), (f"in cells that {top} does not place", sorted(unplaced))) if extra]
    # The lowest height in the top band is the last whole dbu inside it, so the distance rounds down.
    top_band = box.top - int(Decimal(str(check_macro_pins.TOP_EDGE_UM)) // step)

    def label_errors(name: str) -> list[str]:
        """What the GDS labels of one pin break, whatever the LEF says of it."""
        layer = SUPPLY_LAYER if name in check_macro_pins.SUPPLY_USE else SIGNAL_LAYER
        number, datatype = DRAWN[layer]
        metal, wrong = layout.find_layer(number, datatype), []
        layers = [on for on, _ in texts.get(name, [])]
        if layers != [f"{number}/{LABEL_DATATYPE}"]:
            wrong.append(f"{name}: GDS layer of each label {layers}, expected {[f'{number}/{LABEL_DATATYPE}']}")
        for _, at in texts.get(name, []):
            where = f"{name}: GDS label at {at.to_dtype(dbu)} um in the GDS frame"
            probe = kdb.Box(at.x - PROBE_DBU, at.y - PROBE_DBU, at.x + PROBE_DBU, at.y + PROBE_DBU)
            bare = kdb.Region(probe)
            if metal is not None:  # only the shapes at the probe, which may be several and in several cells
                bare -= kdb.Region(cell.begin_shapes_rec_touching(metal, probe))
            if not bare.is_empty():
                wrong.append(f"{where}: {number}/{datatype} metal does not cover {bare.area()} dbu^2 of the "
                             f"{probe.width()} x {probe.height()} dbu square centred on it")
            if layer == SUPPLY_LAYER and at.y < top_band:
                wrong.append(f"{where} is below the top {check_macro_pins.TOP_EDGE_UM:g} um")
        return wrong

    # A pin the LEF lacks is labelled all the same, and a repeated one only once.
    labelled = {name: label_errors(name) for name in dict.fromkeys([p["name"] for p in pins] + list(names))}

    for pin in pins:
        name = pin["name"]
        use = check_macro_pins.SUPPLY_USE.get(name, "SIGNAL")
        layer = SIGNAL_LAYER if use == "SIGNAL" else SUPPLY_LAYER
        expect(f"{name}: DIRECTION", pin["direction"], directions.get(name))
        expect(f"{name}: USE", pin["use"], use)
        errors += labelled.pop(name, [])
        port = [[(l, [kind for kind, _ in shapes]) for l, shapes in p["layers"]] for p in pin["ports"]]
        expect(f"{name}: PORT", port, [[(layer, ["RECT"])]])
        if port != [[(layer, ["RECT"])]]:
            continue
        rect = kdb.Box(*pin["ports"][0]["layers"][0][1][0][1])
        where = f"{name}: PORT {rect.to_dtype(dbu)} um"
        errors += [f"{where} does not contain its GDS label at {(shift * at).to_dtype(dbu)}"
                   for _, at in texts.get(name, []) if not rect.contains(shift * at)]
        if use == "SIGNAL":
            if rect.bottom != 0:
                errors.append(f"{where} does not reach the bottom edge")
            continue
        if rect.top + box.bottom < top_band:
            errors.append(f"{where} is not in the top {check_macro_pins.TOP_EDGE_UM:g} um")
        if rect.left > 0 and rect.bottom > 0 and rect.right < box.width() and rect.top < box.height():
            errors.append(f"{where} touches no edge")
    errors += [error for wrong in labelled.values() for error in wrong]

    for bus in SLICE_BUSES:
        bits = {int(bit[1]): [at for _, at in each] for name, each in texts.items()
                if (bit := re.fullmatch(re.escape(bus) + r"\[(\d+)\]", name))}
        for low, high in zip(sorted(bits), sorted(bits)[1:]):
            left, right = max(bits[low], key=lambda at: at.x), min(bits[high], key=lambda at: at.x)
            if left.x >= right.x:
                errors.append(f"{bus}[i]: the GDS labels do not run left to right as i increases: {bus}[{high}] at "
                              f"{right.to_dtype(dbu)} um is not right of {bus}[{low}] at {left.to_dtype(dbu)} um, "
                              f"both in the GDS frame")
                break

    abstract = {layer: kdb.Region() for layer in ROUTING}
    count = 0
    for block in [port for pin in pins for port in pin["ports"]] + macro["obs"]:
        for layer, shapes in block["layers"]:
            count += len(shapes)
            if layer not in abstract:
                errors.append(f"LEF layer {layer} is not one the macro draws on")
                continue
            for kind, v in shapes:
                abstract[layer].insert(kdb.Box(*v) if kind == "RECT" else kdb.SimplePolygon(
                    [kdb.Point(x, y) for x, y in zip(v[::2], v[1::2])]))
    for layer, number in ROUTING.items():
        metal = drawn[number].merged().transformed(shift)
        if not (metal ^ abstract[layer]).is_empty():
            lost, spare = ((a - b).area() * dbu * dbu for a, b in
                           ((metal, abstract[layer]), (abstract[layer], metal)))
            errors.append(f"{layer}: {lost:g} um^2 of drawn metal in neither PIN nor OBS, "
                          f"{spare:g} um^2 of PIN or OBS over no metal")
    if errors:
        return errors, None

    try:
        areas = areas or measure(layout, top=top, include_metal=False)
    except AntennaError as exc:
        return [f"antenna areas not measurable ({exc})"], None
    errors = antenna_errors(pins, areas) or (missed_controls(pins, areas) if controls else [])
    if errors:
        return errors, None
    stated = Counter(keyword for pin in pins for keyword, _, _ in pin["antenna"])
    supplies = check_macro_pins.SUPPLY_USE
    label_layers = " or ".join(f"{ROUTING[layer]}/{LABEL_DATATYPE}" for layer in (SIGNAL_LAYER, SUPPLY_LAYER))
    return [], (f"PASS: MACRO {top}, SIZE {box.width() * dbu:g} BY {box.height() * dbu:g} um, the GDS "
                f"bounding box; {len(pins)} pins, exactly the #198 list, no duplicate; every "
                f"DIRECTION is the model's; the GDS labels each pin once, on {label_layers} over drawn "
                f"metal of its own layer, and holds no other text; the {'/'.join(SLICE_BUSES)} labels run left "
                f"to right in bit order; {len(pins) - len(supplies)} signal pins on "
                f"{SIGNAL_LAYER} reach the bottom edge, {'/'.join(supplies)} on {SUPPLY_LAYER} lie "
                f"in the top {check_macro_pins.TOP_EDGE_UM:g} um and touch an edge; PIN + OBS ({count} shapes) are "
                f"exactly the drawn {'/'.join(ROUTING)} once the GDS origin ({box.left * dbu:g}, "
                f"{box.bottom * dbu:g}) is subtracted; {stated[GATE]} {GATE} and {stated[DIFF]} {DIFF} "
                f"equal the areas measured on the GDS" + ("; 3 negative controls reported" if controls else ""))


def check(lef_path, gds_path, *, top: str, names, directions: dict) -> list[str]:
    """:func:`validate`'s errors alone, for two files."""
    layout = kdb.Layout()
    layout.read(str(gds_path))
    return validate(Path(lef_path).read_bytes(), layout, top=top, names=names, directions=directions)[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lef", default=os.path.join(ROOT, LEF), help="default: " + LEF)
    ap.add_argument("--gds", default=os.path.join(ROOT, GDS), help="default: " + GDS)
    ap.add_argument("--controls", action="store_true",
                    help="also fail unless three wrong antenna statements are each reported")
    ap.add_argument("--abstract", help="klt lef-abstract's output: with the antenna statements "
                                       "added it must be byte for byte the LEF")
    args = ap.parse_args()
    name = os.path.relpath(args.lef, ROOT)
    areas, stopped = None, []
    try:
        lef = Path(args.lef).read_bytes()
        layout = kdb.Layout()
        layout.read(args.gds)
        if args.abstract:
            abstract = Path(args.abstract).read_text(encoding="utf-8")
            try:
                areas = measure(layout, top=TOP, include_metal=False)
                expected = add_to_lef(abstract, areas).encode()
            except AntennaError as exc:  # report it beside what validate() finds, which names a label at fault
                stopped = [f"antenna areas not added to {args.abstract} ({exc})"]
            else:
                if expected != lef:
                    print(f"FAIL: regenerated LEF differs from the committed {name}")
                    old, new = (b.decode(errors="replace").splitlines() for b in (expected, lef))
                    print("\n".join(islice(difflib.unified_diff(old, new, "regenerated", "committed", lineterm=""), 60))
                          or "only the line endings differ")
                    return 1
                print(f"PASS: regenerated LEF is byte-identical to the committed {name}")
    except (OSError, RuntimeError, UnicodeDecodeError) as exc:
        print(f"FAIL: {exc}")
        return 1
    errors, summary = validate(
        lef, layout, top=TOP, names=check_macro_pins.expected(), controls=args.controls, areas=areas,
        directions=check_macro_pins.verilog_port_directions(os.path.join(ROOT, MODEL)))
    errors = stopped + errors
    print("\n  ".join([f"FAIL: {len(errors)} problem(s) in {name}", *errors]) if errors else summary)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
