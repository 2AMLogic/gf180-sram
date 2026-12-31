#!/usr/bin/env python3
"""The antenna areas of the macro's pins, measured on its GDS and written
into its LEF abstract (issue #1059, ``spec/antenna-decision.md``).

A router's antenna check reads the gates a net reaches inside a hard macro
from two statements on the macro's ``PIN``: ``ANTENNAGATEAREA`` (the
thin-oxide gate area on the pin's net) and ``ANTENNADIFFAREA`` (the
diffusion area on it, which the rule counts as a discharge path). ``klt
lef-abstract`` writes neither (klayout-tools#11330), so the abstract is
produced in two steps: ``klt lef-abstract`` writes the geometry, then this
module adds the two statements to every signal pin that has the area, and
``views/verify.sh`` compares the result with the committed
``views/sram_256x32.lef`` byte for byte. ``views/check_lef.py`` holds each
written value to a fresh measurement of the same GDS.

What is measured, and how, follows the PDK's own antenna deck
(``libs.tech/klayout/tech/drc/rule_decks/antenna.rb``, open_pdks ``f6eeac7``)
so that the number a router reads is the number the deck's ``ANT.16_i_*``
rules act on:

* a net is what ``antenna.rb``'s ``connect`` calls join: Poly2 to the gate
  electrode and to Contact, Contact to each diffusion class and to the
  N-tap, the N-tap to Nwell, Contact to Metal1 and each metal to the next
  through its via -- and shapes of one layer that touch. The pin's net is
  the one under the pin's GDS label;
* the gate area is the net's ``nom_gate``: Poly2 and Comp, less Dualgate
  (``generic_layers.rb``); the deck's ``ANT.16_i`` rules grade thin gates;
* the diffusion area is the deck's ``darea``: ``n_diode`` (n+ diffusion
  outside Poly2, outside Nwell) plus ``p_diode`` (p+ diffusion outside
  Poly2, inside Nwell) plus Nwell on the net.

Layers that would change those classes -- Dualgate, the resistor marker,
deep N-well, the natural-Vt marker -- are refused rather than approximated:
the macro draws none, and a number derived through a class this module
does not model would be wrong without saying so.

The JSON report also measures the metal the net draws inside the macro
(area, and side area as perimeter times thickness, on Poly2, Metal1,
Metal2 and Metal3). The decision record uses these numbers to quantify
how far the router's ratio is optimistic.

Needs the ``klayout`` module, no PDK.

    python3 views/antenna.py --lef abstract.lef --gds layout/macro/sram_256x32.gds -o out.lef
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import klayout.db as kdb

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))

TOP = "sram_256x32"
GDS = os.path.join(ROOT, "layout", "macro", "sram_256x32.gds")

# gf180mcu: the GDS layer number of each LEF routing layer this macro draws
# on, which are the layers a pin label sits on
# (libs.tech/klayout/tech/gf180mcu.map: 34 Metal1, 36 Metal2, 42 Metal3; a
# layer's drawing and label datatypes share the number). views/check_lef.py
# imports this map.
ROUTING = {"Metal1": 34, "Metal2": 36, "Metal3": 42}
LABEL_DATATYPE = 10
# GDS layer and datatype of each drawn layer this model reads
# (libs.tech/klayout/tech/drc/generic_layers.rb of the PDK).
DRAWN = {
    "comp": (22, 0), "poly2": (30, 0), "nplus": (32, 0), "pplus": (31, 0), "nwell": (21, 0),
    "contact": (33, 0), "Via1": (35, 0), "Via2": (38, 0),
    **{name: (layer, 0) for name, layer in ROUTING.items()},
}
# A drawn layer that would change what the gate and diffusion classes are.
UNMODELLED = {"Dualgate": (55, 0), "the resistor marker": (110, 5), "deep N-well": (12, 0),
              "the natural-Vt marker": (5, 0)}
# antenna.rb's connect() calls, as (layer, layer); shapes of one layer that
# touch are connected without a call, which LayoutToNetlist needs told.
CONNECTIONS = (
    ("poly2", "gate"), ("poly2", "contact"), ("contact", "n_diode"), ("contact", "p_diode"),
    ("contact", "ntap"), ("ntap", "nwell"), ("contact", "Metal1"), ("Metal1", "Via1"),
    ("Via1", "Metal2"), ("Metal2", "Via2"), ("Via2", "Metal3"),
)
# THICKNESS of Metal1, Metal2 and Metal3 in the 9-track tech LEF; the
# thickness antenna.rb multiplies a metal's perimeter by (a top metal's
# differs, and the macro is not placed on one).
THICKNESS_UM = 0.54
# The layers whose metal on a pin's net is measured for the record.
METAL = ("poly2", "Metal1", "Metal2", "Metal3")

GATE, DIFF = "ANTENNAGATEAREA", "ANTENNADIFFAREA"


class AntennaError(ValueError):
    """The GDS is outside the model this module measures, or the LEF is not
    one the statements can be added to."""


def _read(path: str) -> kdb.Layout:
    layout = kdb.Layout()
    layout.read(path)
    return layout


def measure(layout: kdb.Layout, *, top: str = TOP, include_metal: bool = True) -> dict[str, dict]:
    """``{pin: {"gate", "diff", "metal"}}`` in um^2 for every GDS label on a
    routing layer of the top cell ``top``: ``gate`` is the thin-gate area on
    the label's net, ``diff`` the deck's ``darea`` on it, and ``metal`` maps
    each of :data:`METAL` to ``{"area", "side"}`` of that net's metal on the
    layer, the side area being the perimeter times :data:`THICKNESS_UM`.
    With ``include_metal=False``, only ``gate`` and ``diff`` are measured and returned.
    Raises :class:`AntennaError` when the layout draws a layer of
    :data:`UNMODELLED`, when a pin has two labels or lies on two nets, or
    when a label lies on no drawn metal."""
    cell = layout.cell(top)
    if cell is None:
        raise AntennaError(f"no top cell {top}")
    for name, (layer, datatype) in UNMODELLED.items():
        if layout.find_layer(layer, datatype) is not None:
            raise AntennaError(f"the layout draws {name} (GDS {layer}/{datatype}): this model "
                               "reads thin gates and plain diffusion only")

    def drawn(name: str) -> kdb.Region:
        index = layout.find_layer(*DRAWN[name])
        return kdb.Region(cell.begin_shapes_rec(index)) if index is not None else kdb.Region()

    comp, poly, nplus, pplus, nwell = (drawn(n) for n in ("comp", "poly2", "nplus", "pplus", "nwell"))
    ncomp, pcomp = comp & nplus, comp & pplus
    layers = {"poly2": poly}
    layers.update({name: drawn(name) for name in ("contact", "Metal1", "Via1", "Metal2", "Via2", "Metal3")})
    layers.update({
        "gate": poly & comp,
        "n_diode": (ncomp - poly) - nwell,
        "p_diode": (pcomp - poly) & nwell,
        "ntap": ncomp & nwell,
        "nwell": nwell,
    })

    l2n = kdb.LayoutToNetlist(kdb.RecursiveShapeIterator(layout, cell, []))
    for name, region in layers.items():
        l2n.register(region, name)
    for region in layers.values():
        l2n.connect(region, region)
    for a, b in CONNECTIONS:
        l2n.connect(layers[a], layers[b])
    l2n.extract_netlist()
    circuit = l2n.netlist().circuit_by_name(top)
    if circuit is None:
        raise AntennaError(f"the extraction made no circuit named {top}")

    names: set[str] = set()  # every label, across the routing layers
    # per routing layer: all its probes, and (pin, probe) in source order
    probes: dict[str, tuple[kdb.Region, list[tuple[str, kdb.Region]]]] = {}
    for name, layer in ROUTING.items():
        index = layout.find_layer(layer, LABEL_DATATYPE)
        if index is None:
            continue
        for text in kdb.Texts(cell.begin_shapes_rec(index)).each():
            if text.string in names:
                raise AntennaError(f"two GDS labels named {text.string}")
            probe = kdb.Region(kdb.Box(text.x - 1, text.y - 1, text.x + 1, text.y + 1))
            names.add(text.string)
            if name not in probes:
                probes[name] = (kdb.Region(), [])
            aggregate, pin_probes = probes[name]
            aggregate += probe
            pin_probes.append((text.string, probe))

    def um2(dbu2: float) -> float:
        return dbu2 * layout.dbu * layout.dbu

    pins: dict[str, dict] = {}
    for net in circuit.each_net():
        hits = []
        # this net's probed layers, kept only for the metal measurement
        regions: dict[str, kdb.Region] | None = {} if include_metal else None
        for name, (aggregate, pin_probes) in probes.items():
            shapes = l2n.shapes_of_net(net, layers[name], True)
            if regions is not None:
                regions[name] = shapes
            if shapes.is_empty():
                continue
            candidates = shapes.interacting(aggregate)
            if candidates.is_empty():
                continue
            hits += [pin for pin, probe in pin_probes if not candidates.interacting(probe).is_empty()]
        if not hits:
            continue
        device = {name: um2(l2n.shapes_of_net(net, layers[name], True).area())
                  for name in ("gate", "n_diode", "p_diode", "nwell")}
        areas: dict = {"gate": device["gate"],
                       "diff": device["n_diode"] + device["p_diode"] + device["nwell"]}
        if regions is not None:
            metal = {}
            for name in METAL:
                shapes = regions[name] if name in regions else l2n.shapes_of_net(net, layers[name], True)
                metal[name] = {"area": um2(shapes.area()),
                               "side": shapes.perimeter() * layout.dbu * THICKNESS_UM}
            areas["metal"] = metal
        for pin in hits:
            if pin in pins:
                raise AntennaError(f"label {pin} lies on two nets")
            pins[pin] = areas.copy()
    unlabelled = sorted(names - set(pins))
    if unlabelled:
        raise AntennaError(f"GDS label(s) on no drawn metal of a net: {unlabelled}")
    return pins


def statements(pin: str, areas: dict[str, dict]) -> list[str]:
    """The antenna statement lines of one signal pin, in the order they are
    written: the gate area, then the diffusion area; neither when the GDS
    measures none."""
    lines = []
    if areas[pin]["gate"] > 0:
        lines.append(f"    {GATE} {areas[pin]['gate']:.4f} ;\n")
    if areas[pin]["diff"] > 0:
        lines.append(f"    {DIFF} {areas[pin]['diff']:.4f} ;\n")
    return lines


def add_to_lef(text: str, areas: dict[str, dict]) -> str:
    """``text``, a ``klt lef-abstract`` output, with each signal ``PIN``'s
    statements from :func:`statements` added after its ``USE`` line, where
    the PDK's own LEFs carry them; a supply pin, or a signal pin whose net
    measures neither area, gets none. A ``PIN`` the GDS does not label, a
    GDS label no ``PIN`` carries, and a text that already carries an
    ``ANTENNA`` statement are refused: the abstract would then state
    something this module did not measure."""
    if "ANTENNA" in text:
        raise AntennaError("the LEF already carries an ANTENNA statement")
    out: list[str] = []
    pin = None
    seen: set[str] = set()
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("PIN "):
            pin = stripped.split()[1]
        out.append(line)
        if pin is not None and stripped.startswith("USE "):
            if pin not in areas:
                raise AntennaError(f"PIN {pin} has no GDS label on a routing layer")
            if stripped.split()[1] == "SIGNAL":
                out += statements(pin, areas)
            seen.add(pin)
            pin = None
    missing = sorted(set(areas) - seen)
    if missing:
        raise AntennaError(f"GDS label(s) with no PIN to carry them: {missing}")
    return "".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lef", help="the klt lef-abstract output to add the statements to")
    ap.add_argument("--gds", default=GDS, help="default: layout/macro/sram_256x32.gds")
    ap.add_argument("-o", "--output", help="default: stdout")
    ap.add_argument("--json", action="store_true", help="print the measured areas instead of a LEF")
    args = ap.parse_args(argv)
    if not args.json and not args.lef:
        ap.error("--lef is required unless --json")

    try:
        areas = measure(_read(args.gds), include_metal=args.json)
        if args.json:
            out = json.dumps(areas, indent=1, sort_keys=True) + "\n"
        else:
            with open(args.lef, encoding="utf-8") as handle:
                out = add_to_lef(handle.read(), areas)
    except (AntennaError, OSError) as exc:
        print(f"FAIL: {exc}")
        return 1
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(out)
    else:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
