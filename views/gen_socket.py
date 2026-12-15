#!/usr/bin/env python3
"""Generate the socket descriptors `klt socket-check` / `klt lef-abstract`
read, one per committed layout:

* ``sram_256x32_array.socket.json`` -- the 256 x 32 storage-array core, straight
  from ``layout/sram_256x32/generate.py``'s own drawn geometry;
* ``sram_256x32.socket.json`` -- the full 1RW macro, from the committed
  ``layout/macro/sram_256x32.gds`` and the behavioural model's port
  declarations (issue #199).

## The array core: why this reads the layout back instead of re-deriving coordinates

``layout/sram_256x32/generate.py`` already computes every port's exact
position once, when it draws that port's text label (``BL<col>``/
``BLB<col>`` on Metal1, ``WL<row>`` on its Metal1 landing pad, ``VDD``/
``VSS`` on Metal3 -- see that module's docstring and its ``build()``
function; the wordline landing pads are issue #121). Re-implementing
those 322 coordinate formulas here, by hand, a second time would be exactly
the "hand-typed 322 entries" issue #120 says not to do -- and worse, it
would silently drift from the generator the moment either changes without
the other being updated.

Instead, this script **builds the same ``kdb.Layout`` the generator itself
builds** (calling its ``build()`` function directly -- not re-parsing the
committed GDS, so this stays a generator-to-generator relationship with no
extra serialisation round-trip) and reads the text labels straight back off
it: one socket ``pins[]`` entry per drawn text shape, named and positioned
exactly as the generator placed it. The array's outline comes from the same
built layout's own bounding box, so a change to ``ROWS``/``COLS`` or to the
bitcell pitch regenerates a self-consistent socket automatically.

## Pin layer choice: the label layer, not the drawing layer

``klt socket-check``'s ``pins`` check looks for a **text label** on each
pin's declared ``(layer, datatype)`` at its declared position (see
``klayout_tools.socket_check`` module docstring: "every declared pin has a
text label, on its declared layer"). ``layout/bitcell/generate.py`` and
``layout/sram_256x32/generate.py`` draw every port label on a dedicated
``_LBL`` datatype -- ``Metal1_Label`` (34, 10), ``Metal3_Label`` (42, 10) --
separate from the drawn conductor's own datatype (``*_0``), matching
gf180mcu's own ``libs.tech/klayout/tech/gf180mcu.map`` convention (that
file's ``PIN`` purpose lines resolve those same ``_LBL`` datatypes to the
same LEF layer name as the drawing datatype). So each pin's socket ``layer``
here is deliberately the *label* datatype -- the only choice ``klt
socket-check`` can actually find a match against for this committed GDS. See
``views/README.md`` ("Pin geometry: every pin comes back `drawn`") for the
history of what this choice meant downstream, in `klt lef-abstract`.

Since issue #121 the array draws a Poly2-to-Metal1 landing pad per wordline
and labels ``WL<row>`` on that pad, so **every** pin in this descriptor now
sits on a ``Metal1_Label``/``Metal3_Label`` layer that resolves to a `TYPE
ROUTING` LEF layer. ``Poly2_Label`` (30, 10) is deliberately no longer read:
nothing is labelled there any more, and Poly2 never resolved to a routing
layer, which is exactly why all 256 ``WL<row>`` pins used to come back
``geometry_source: "none"``.

## Direction / use classification

Per issue #120's Scope item 1: ``WL*`` -> ``INPUT``/``SIGNAL`` (a wordline
is driven into the array, never driven out of it, in this core-only macro);
``BL*``/``BLB*`` -> ``INOUT``/``SIGNAL`` (a bitline is both driven, on a
write, and sensed, on a read, by periphery this macro does not draw);
``VDD`` -> ``INOUT``/``POWER``; ``VSS`` -> ``INOUT``/``GROUND``.

## The full macro: the committed GDS and the behavioural model

The macro's descriptor (issue #199) is read from the committed
``layout/macro/sram_256x32.gds`` -- the file `klt lef-abstract` abstracts and
``layout/macro/check_pins.py`` checks -- not from ``layout/macro/generate.py``'s
``build()``. That generator re-reads five committed block GDS files and the
64 x 128 array to assemble the macro, and ``layout/verify.sh`` step 1 already
proves the committed file is what it draws. There is one ``pins[]`` entry per
name of ``design/check_macro_pins.py``'s ``expected()``, placed where the GDS
labels it: ``Metal2_Label`` (36, 10) for the 107 signals at the bottom edge,
``Metal3_Label`` (42, 10) for ``VDD``/``VSS`` along the top. A pin without
exactly one label, a label the pin list does not name, or a model whose ports
differ from that list fails the run; nothing is skipped or defaulted.

``direction`` is the behavioural model ``sram_256x32.v``'s own port
declaration (``verilog_port_directions``), so the LEF ``PIN DIRECTION``
cannot drift from the model a consumer simulates with; ``use`` is
``SIGNAL``, or ``POWER`` for ``VDD`` and ``GROUND`` for ``VSS``. The outline
is the GDS bounding box in GDS coordinates, lower-left corner at
(0, -252.525) um, which is the frame `klt socket-check` checks and the one
`klt lef-abstract` shifts out of.

The two supplies also declare ``metal_layer`` -- the Metal3 they are drawn
on, where the label datatype (42, 10) carries text only -- and the
descriptor requests ``power_ports``, so `klt socket-check` grades each supply
for an edge-accessible port instead of reporting ``geometry_source: none``
against the label datatype. ``VDD``'s strap touches the top, left and right
edges; ``VSS``'s sits under ``VDD``'s, its top 2.5 um short of the edge, and
reaches the left and right edges.

## Determinism

Run from the repo root::

    uv run --with klayout python3 views/gen_socket.py               # both descriptors
    uv run --with klayout python3 views/gen_socket.py --target macro

Writes ``views/sram_256x32_array.socket.json`` (or ``--out``'s target) and
``views/sram_256x32.socket.json`` (or ``--macro-out``'s target) with a
fixed, sorted key order and 2-space indent, so re-running leaves ``git
diff`` empty -- exactly the same determinism contract
``layout/sram_256x32/generate.py``'s GDS output already makes, extended to
these descriptors.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(_HERE, "..")))

from design import check_macro_pins  # noqa: E402  (repo root put on sys.path above)
from layout.common import L_METAL3, ROOT, load_module  # noqa: E402  (repo root put on sys.path above)

MACRO_GDS = "layout/macro/sram_256x32.gds"
MACRO_MODEL = "views/sram_256x32.v"
MACRO_TOP = "sram_256x32"
SUPPLY_USE = {"VDD": "POWER", "VSS": "GROUND"}


def _classify(name: str) -> tuple[str, str]:
    if name.startswith("WL"):
        return "INPUT", "SIGNAL"
    if name.startswith("BL"):  # matches both BL<n> and BLB<n>
        return "INOUT", "SIGNAL"
    if name == "VDD":
        return "INOUT", "POWER"
    if name == "VSS":
        return "INOUT", "GROUND"
    raise ValueError(f"unclassified port name: {name!r}")


def build_descriptor(array_gen, rows: int, cols: int) -> dict:
    bitcell = array_gen.bitcell

    layout = array_gen.build(rows=rows, cols=cols)
    top = layout.cell(array_gen.TOP_CELL)
    dbu = layout.dbu

    bbox = top.bbox()
    outline = {
        "x0": round(bbox.left * dbu, 6),
        "y0": round(bbox.bottom * dbu, 6),
        "x1": round(bbox.right * dbu, 6),
        "y1": round(bbox.top * dbu, 6),
    }

    label_layers = (
        bitcell.L_METAL1_LBL,  # BL<col> / BLB<col> / WL<row> (issue #121)
        array_gen.L_METAL3_LBL,  # VDD / VSS
    )

    pins = []
    for layer_pair in label_layers:
        layer_index = layout.find_layer(*layer_pair)
        if layer_index is None:
            continue
        for shape in top.shapes(layer_index).each():
            if not shape.is_text():
                continue
            text = shape.text
            name = text.string
            direction, use = _classify(name)
            pins.append(
                {
                    "name": name,
                    "layer": [layer_pair[0], layer_pair[1]],
                    "x": round(text.x * dbu, 6),
                    "y": round(text.y * dbu, 6),
                    "direction": direction,
                    "use": use,
                }
            )

    pins.sort(key=lambda p: p["name"])

    return {
        "schema": "klt.socket/1",
        "name": array_gen.TOP_CELL,
        "outline": outline,
        "pins": pins,
    }


def build_macro_descriptor(gds_path: str, model_path: str) -> dict:
    """``klt.socket/1`` descriptor of the full macro: the top cell's bounding
    box, and one pin per name of ``check_macro_pins.expected()`` where the
    GDS labels it, classified from the model's port declarations."""
    import klayout.db as kdb

    names = check_macro_pins.expected()
    directions = check_macro_pins.verilog_port_directions(model_path)
    if sorted(directions) != sorted(names):
        raise SystemExit(f"{model_path}: its ports differ from the expected() pin list")

    layout = kdb.Layout()
    layout.read(gds_path)
    top = layout.cell(MACRO_TOP)
    if top is None:
        raise SystemExit(f"{gds_path}: no top cell {MACRO_TOP}")
    dbu = layout.dbu
    bbox = top.bbox()
    labels = {}
    for layer_index in layout.layer_indexes():
        info = layout.get_info(layer_index)
        for shape in top.shapes(layer_index).each():
            if shape.is_text():
                labels.setdefault(shape.text.string, []).append(
                    ((info.layer, info.datatype), shape.text.x, shape.text.y)
                )

    pins = []
    for name in names:
        hits = labels.pop(name, [])
        if len(hits) != 1:
            raise SystemExit(f"{gds_path}: {len(hits)} label(s) named {name} in {MACRO_TOP}, expected one")
        layer_pair, x, y = hits[0]
        pin = {
            "name": name,
            "layer": list(layer_pair),
            "x": round(x * dbu, 6),
            "y": round(y * dbu, 6),
            "direction": directions[name],
            "use": SUPPLY_USE.get(name, "SIGNAL"),
        }
        if name in SUPPLY_USE:
            pin["metal_layer"] = list(L_METAL3)
        pins.append(pin)
    if labels:
        raise SystemExit(f"{gds_path}: label(s) in {MACRO_TOP} that are not macro pins: {sorted(labels)}")
    pins.sort(key=lambda p: p["name"])

    return {
        "schema": "klt.socket/1",
        "name": MACRO_TOP,
        "outline": {
            "x0": round(bbox.left * dbu, 6),
            "y0": round(bbox.bottom * dbu, 6),
            "x1": round(bbox.right * dbu, 6),
            "y1": round(bbox.top * dbu, 6),
        },
        "pins": pins,
        "power_ports": {},
    }


def write_descriptor(descriptor: dict, path: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(descriptor, handle, indent=2, sort_keys=False)
        handle.write("\n")
    print(f"wrote {path}")
    print(f"{len(descriptor['pins'])} pins, outline {descriptor['outline']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--target",
        choices=("all", "array", "macro"),
        default="all",
        help="which descriptor to write (default: both)",
    )
    parser.add_argument("--rows", type=int, default=None, help="default: the array generator's own ROWS (256)")
    parser.add_argument("--cols", type=int, default=None, help="default: the array generator's own COLS (32)")
    parser.add_argument(
        "-o",
        "--out",
        default=os.path.join(_HERE, "sram_256x32_array.socket.json"),
        help="the array core descriptor's output path",
    )
    parser.add_argument(
        "--macro-out",
        default=os.path.join(_HERE, "sram_256x32.socket.json"),
        help="the full-macro descriptor's output path",
    )
    args = parser.parse_args()

    if args.target in ("all", "array"):
        array_gen = load_module("sram_array_generate", "layout/sram_256x32/generate.py")
        rows = args.rows if args.rows is not None else array_gen.ROWS
        cols = args.cols if args.cols is not None else array_gen.COLS
        write_descriptor(build_descriptor(array_gen, rows, cols), args.out)

    if args.target in ("all", "macro"):
        descriptor = build_macro_descriptor(
            os.path.join(ROOT, MACRO_GDS), os.path.join(ROOT, MACRO_MODEL)
        )
        write_descriptor(descriptor, args.macro_out)


if __name__ == "__main__":
    main()
