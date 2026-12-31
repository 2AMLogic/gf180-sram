#!/usr/bin/env python3
"""Check the full-macro LEF abstract against what it abstracts (issue #199).

``views/sram_256x32.lef`` is ``klt lef-abstract``'s abstract of the committed
``layout/macro/sram_256x32.gds``, written through ``views/sram_256x32.socket.json``.
``views/verify.sh`` regenerates the LEF and compares it byte for byte. This
checker independently reads the delivered LEF and fails on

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
  ``OBS``, and a ``PIN``/``OBS`` shape over no metal, both fail;
* an antenna statement that differs from the GDS (issue #1059,
  ``spec/antenna-decision.md``): ``views/antenna.py`` measures each pin's
  net on the GDS the way the PDK's antenna deck does, and a signal pin's
  ``ANTENNAGATEAREA`` and ``ANTENNADIFFAREA`` must state exactly the gate
  and diffusion area it measures -- a missing statement, one the GDS does
  not back, a wrong value, a ``LAYER`` qualifier and any statement on
  ``VDD`` or ``VSS`` each fail.

``views/lef_syntax.py`` reads the LEF text -- the one grammar, which
``views/route/check_route.py`` reads the same file through as well (issue
#875). This checker owns what that text is held to.

Needs the ``klayout`` module (``uv run --with klayout python3 ...``), no PDK.

    python3 views/check_lef.py [--lef PATH] [--gds PATH] [--controls]
                               [--abstract PATH]

``--abstract`` takes ``klt lef-abstract``'s bare output, adds the antenna
statements to it (``views/antenna.py``'s ``add_to_lef``) and fails, before any
other check, unless the result is byte for byte the LEF at ``--lef``.
``views/verify.sh`` uses this mode to parse the bytes just compared and
check their antenna areas and geometry against the same loaded layout.

``--controls`` then runs the antenna check on the same read with one gate
statement written 0.01 um^2 off, one diffusion statement missing and one
added to ``VDD``, and fails unless each rewrite is reported: the proof
that the check can fail (``views/verify.sh`` runs it).
"""
from __future__ import annotations

import argparse
import difflib
import io
import math
import os
import sys
from collections import Counter
from itertools import islice
from pathlib import Path

import klayout.db as kdb

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from antenna import GATE, DIFF, ROUTING, AntennaError, add_to_lef, measure  # noqa: E402
from design import check_macro_pins  # noqa: E402
from lef_syntax import LefError, parse_lef  # noqa: E402

TOP = "sram_256x32"
GDS = "layout/macro/sram_256x32.gds"
LEF = "views/sram_256x32.lef"
MODEL = "views/sram_256x32.v"

SIGNAL_LAYER, SUPPLY_LAYER = "Metal2", "Metal3"
# views/antenna.py writes the areas with four decimals; a written value is
# the measured one within half of that.
ANTENNA_TOLERANCE_UM2 = 0.5e-4


def _um(dbu: float, box: kdb.Box) -> str:
    return (f"({box.left * dbu:g}, {box.bottom * dbu:g}) .. "
            f"({box.right * dbu:g}, {box.top * dbu:g}) um")


def antenna_errors(pins: list[dict], areas: dict[str, dict]) -> list[str]:
    """Every way the ``PIN`` blocks ``pins`` of one ``MACRO`` state an antenna
    area other than what ``views/antenna.py`` ``measure``d on the GDS
    (``areas``): a signal pin without the statement its measured area calls
    for, with one the GDS does not back, with a value off by more than
    :data:`ANTENNA_TOLERANCE_UM2`, with a ``LAYER`` qualifier or a second
    statement of one kind, and a supply pin with any."""
    errors: list[str] = []
    for p in pins:
        n = p["name"]
        if n not in areas:
            continue
        if check_macro_pins.SUPPLY_USE.get(n, "SIGNAL") != "SIGNAL":
            errors += [f"{n}: carries {kw}, a supply pin carries no antenna statement"
                       for kw in dict.fromkeys(kw for kw, _value, _layer in p["antenna"])]
            continue
        written: dict[str, list] = {}
        for kw, value, layer in p["antenna"]:
            written.setdefault(kw, []).append((value, layer))
        for kw, entries in written.items():
            if len(entries) != 1 or entries[0][1] is not None:
                errors.append(f"{n}: {kw} is written {len(entries)} time(s), LAYER {entries[0][1]}: expected it once, without a layer")
                continue
            value = entries[0][0]
            area = areas[n]["gate" if kw == GATE else "diff"]
            if area == 0:
                errors.append(f"{n}: {kw} {value:.4f}, the GDS measures no "
                              f"{'gate' if kw == GATE else 'diffusion'} on the pin's net")
            elif abs(value - area) > ANTENNA_TOLERANCE_UM2:
                errors.append(f"{n}: {kw} {value:.4f}, the GDS measures {area:.4f} um^2")
        for kw, area in ((GATE, areas[n]["gate"]), (DIFF, areas[n]["diff"])):
            if area > 0 and kw not in written:
                errors.append(f"{n}: no {kw}, the GDS measures {area:.4f} um^2 on the pin's net")
    return errors


def control_errors(pins: list[dict], areas: dict[str, dict]) -> tuple[int, list[str]]:
    """:func:`antenna_errors` run on a rewritten copy of one pin of ``pins``
    per control: the first pin with a gate area written 0.01 um^2 larger, the
    first with a diffusion area written without its statement, and ``VDD``
    with one added -- the number of those rewrites that had a pin to act on,
    and a diagnostic for each the check does not report. No diagnostic means
    the check can fail; no rewrite means it was not tried."""
    expected = []
    run = 0
    for kw, rewrite, want in (
        (GATE, lambda entries, kw=GATE: [(k, v + 0.01 if k == kw else v, l) for k, v, l in entries],
         "the GDS measures"),
        (DIFF, lambda entries: [e for e in entries if e[0] != DIFF], f"no {DIFF}"),
    ):
        pin = next((p for p in pins if any(k == kw for k, _v, _l in p["antenna"])), None)
        if pin is None:
            continue
        run += 1
        target = dict(pin, antenna=rewrite(pin["antenna"]))
        if not any(e.startswith(target["name"] + ": ") and want in e for e in antenna_errors([target], areas)):
            expected.append(f"{target['name']}: {kw} rewritten on its pin was not reported")
    vdd = next((p for p in pins if p["name"] == "VDD"), None)
    if vdd is not None:
        run += 1
        target = dict(vdd, antenna=[*vdd["antenna"], (DIFF, 1.0, None)])
        if not any(e.startswith("VDD: carries ") for e in antenna_errors([target], areas)):
            expected.append("VDD: an antenna statement on a supply pin was not reported")
    return run, expected


def abstract_diff(expected: bytes, committed: bytes) -> list[str]:
    """Return up to 60 unified diff lines if the regenerated and committed LEF bytes differ."""
    if expected == committed:
        return []
    # repr() a line that differs only in its ending, which would not show
    old, new = (b.decode("utf-8", "replace").splitlines() for b in (expected, committed))
    if old == new:
        old, new = ([repr(l) for l in b.splitlines(keepends=True)] for b in (expected, committed))
    diff = difflib.unified_diff(old, new, "regenerated", "committed", lineterm="")
    return list(islice(diff, 60))


def validate(lef_path, gds_path, *, top: str, names, directions: dict,
             controls: bool = False, areas: dict[str, dict] | None = None,
             layout: kdb.Layout | None = None, lef_bytes: bytes | None = None,
             ) -> tuple[list[str], str | None]:
    """Every way the LEF abstract at ``lef_path`` disagrees with the GDS at
    ``gds_path`` (top cell ``top``), the expected pin ``names`` and the model's
    ``{name: "INPUT" | "OUTPUT" | "INOUT"}`` ``directions``, and when there is
    none the PASS line the CLI prints -- both from one read of each input. An
    unreadable or malformed LEF is one error on its own; beside any error the
    line is ``None``. With ``controls`` the negative controls of
    :func:`control_errors` are run on the same read, and a rewrite the antenna
    check does not report is an error like any other. A caller that has
    already measured antenna ``areas`` can pass them with the ``layout``
    read from ``gds_path`` for that measurement. Pass ``lef_bytes`` to parse
    the delivered LEF bytes already compared with the regeneration."""
    try:
        with (Path(lef_path).open() if lef_bytes is None
              else io.TextIOWrapper(io.BytesIO(lef_bytes))) as handle:
            macros = parse_lef(handle.read())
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

    if layout is None:
        layout = kdb.Layout()
        layout.read(gds_path)
    cell = layout.cell(top)
    if cell is None:
        return [f"{gds_path}: no top cell {top}"], None
    bb = cell.bbox()
    dbu = layout.dbu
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

    indices_by_number: dict[int, list[int]] = {number: [] for number in ROUTING.values()}
    pins = m["pins"]
    counts = Counter(p["name"] for p in pins)
    # Only declared pin names are looked up, and a position only when there is
    # one match: count every match, keep the first, on any layer or depth.
    label_counts: Counter[str] = Counter()
    label_at: dict[str, tuple[int, int, int]] = {}
    for li in layout.layer_indexes():
        number = layout.get_info(li).layer
        if number in indices_by_number:
            indices_by_number[number].append(li)
        for text in kdb.Texts(cell.begin_shapes_rec(li)).each():
            name = text.string
            if name in counts:
                label_counts[name] += 1
                label_at.setdefault(name, (number, text.x, text.y))

    def dbu_box(values: list[float]) -> kdb.Box:
        return kdb.Box(*(round(v / dbu) for v in values))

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
        supply = n in check_macro_pins.SUPPLY_USE
        layer = SUPPLY_LAYER if supply else SIGNAL_LAYER
        if p["direction"] != directions.get(n):
            errors.append(f"{n}: DIRECTION {p['direction']}, the model declares {directions.get(n)}")
        if p["use"] != check_macro_pins.SUPPLY_USE.get(n, "SIGNAL"):
            errors.append(f"{n}: USE {p['use']}, expected {check_macro_pins.SUPPLY_USE.get(n, 'SIGNAL')}")
        ports = p["ports"]
        if (len(ports) != 1 or len(ports[0]["layers"]) != 1 or ports[0]["layers"][0][0] != layer
                or [k for k, _v in ports[0]["layers"][0][1]] != ["RECT"]):
            found = "; ".join(f"PORT on {l} with {len(sh)} shape(s)"
                              for port in ports for l, sh in port["layers"]) or "no PORT"
            errors.append(f"{n}: expected one PORT on {layer} with one RECT, found {found}")
            continue
        rect = dbu_box(ports[0]["layers"][0][1][0][1])
        if label_counts[n] != 1:
            errors.append(f"{n}: {label_counts[n]} GDS label(s) named like the pin, expected one")
            continue
        number, x, y = label_at[n]
        if number != ROUTING[layer]:
            errors.append(f"{n}: GDS label on GDS layer {number}, which is not {layer} ({ROUTING[layer]})")
        point = kdb.Point(x - bb.left, y - bb.bottom)
        if not rect.contains(point):
            errors.append(f"{n}: PORT {_um(dbu, rect)} does not contain its GDS label at "
                          f"({point.x * dbu:g}, {point.y * dbu:g}) um once the GDS origin "
                          f"({origin[0]:g}, {origin[1]:g}) is subtracted")
        if supply:
            # VSS ends 2.5 um short of the top but reaches the left and right edges.
            if rect.top < bb.top - bb.bottom - round(check_macro_pins.TOP_EDGE_UM / dbu):
                errors.append(f"{n}: PORT {_um(dbu, rect)} does not lie in the top "
                              f"{check_macro_pins.TOP_EDGE_UM:g} um of the macro")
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
                    coordinates = iter(values)
                    abstract.insert(kdb.SimplePolygon(
                        [kdb.Point(round(x / dbu), round(y / dbu))
                         for x, y in zip(coordinates, coordinates)]))
    if unmapped:
        errors.append(f"LEF layer(s) no GDS layer is mapped to: {sorted(unmapped)}")

    shift = kdb.Trans(-bb.left, -bb.bottom)
    for layer, number in ROUTING.items():
        drawn = kdb.Region(kdb.RecursiveShapeIterator(layout, cell, indices_by_number[number]))
        drawn.merge()
        drawn.transform(shift)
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
    if areas is None:
        try:
            areas = measure(layout, top=top, include_metal=False)
        except AntennaError as exc:
            return [f"{gds_path}: antenna areas not measurable ({exc})"], None
    errors += antenna_errors(pins, areas)
    run = 0
    if not errors and controls:
        run, unreported = control_errors(pins, areas)
        errors += [f"negative control: {e}" for e in unreported]
    if errors:
        return errors, None
    written = Counter(kw for p in pins for kw, _value, _layer in p["antenna"])
    return [], (f"PASS: MACRO {m['name']}, SIZE {m['size'][0]:g} BY {m['size'][1]:g} um, the GDS "
                f"bounding box; {len(pins)} pins, exactly the #198 list, no duplicate; every "
                f"DIRECTION is the model's; {len(pins) - len(check_macro_pins.SUPPLY_USE)} signal pins on "
                f"{SIGNAL_LAYER} reach the bottom edge, {'/'.join(check_macro_pins.SUPPLY_USE)} on {SUPPLY_LAYER} lie "
                f"in the top {check_macro_pins.TOP_EDGE_UM:g} um and touch an edge; PIN + OBS ({shapes} shapes) are "
                f"exactly the drawn {'/'.join(ROUTING)} once the GDS origin ({origin[0]:g}, "
                f"{origin[1]:g}) is subtracted; {written[GATE]} {GATE} and {written[DIFF]} {DIFF} "
                f"equal the areas measured on the GDS"
                + (f"; {run} negative controls reported" if controls else ""))


def check(lef_path, gds_path, *, top: str, names, directions: dict) -> list[str]:
    """:func:`validate`'s diagnostics alone."""
    return validate(lef_path, gds_path, top=top, names=names, directions=directions)[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lef", default=os.path.join(ROOT, LEF), help="default: " + LEF)
    ap.add_argument("--gds", default=os.path.join(ROOT, GDS), help="default: " + GDS)
    ap.add_argument("--controls", action="store_true",
                    help="then fail unless three rewritten antenna statements are each reported")
    ap.add_argument("--abstract", help="klt lef-abstract's output: with the antenna statements "
                                       "added it must be byte for byte the LEF")
    args = ap.parse_args()
    lef_path, gds_path = args.lef, args.gds
    layout = None
    areas = None
    lef_bytes = None
    if args.abstract:
        name = os.path.relpath(lef_path, ROOT)
        try:
            layout = kdb.Layout()
            layout.read(gds_path)
            areas = measure(layout, top=TOP, include_metal=False)
            expected = add_to_lef(Path(args.abstract).read_text(encoding="utf-8"), areas).encode("utf-8")
            lef_bytes = Path(lef_path).read_bytes()
            diff = abstract_diff(expected, lef_bytes)
        except (AntennaError, OSError, UnicodeDecodeError) as exc:
            print(f"FAIL: {exc}")
            return 1
        if diff:
            print(f"FAIL: regenerated LEF differs from the committed {name}")
            print("\n".join(diff))
            return 1
        print(f"PASS: regenerated LEF is byte-identical to the committed {name}")
    directions = check_macro_pins.verilog_port_directions(os.path.join(ROOT, MODEL))

    errors, summary = validate(lef_path, gds_path, top=TOP, names=check_macro_pins.expected(),
                               directions=directions, controls=args.controls, areas=areas,
                               layout=layout, lef_bytes=lef_bytes)
    if errors:
        print(f"FAIL: {len(errors)} problem(s) in {os.path.relpath(lef_path, ROOT)}")
        for e in errors:
            print("  " + e)
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
