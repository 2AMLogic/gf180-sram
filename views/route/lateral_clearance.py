#!/usr/bin/env python3
"""Measure, in the merged GDS of ``views/route/run.sh``, how far the macro's
N-well and diffusion sit from what the place-and-route flow drew beside them
(issue #867).

The macro keeps ``layout/macro/generate.py``'s ``SIDE_MARGIN`` (3.6 um) inside
its left and right outline edges, and nothing but the two supply straps is
drawn there. The flow ends each standard-cell row beside the macro with an end
cap whose N-well is drawn 2.93 um past its own boundary, so that well reaches
past the macro's outline. This reads the merged GDS back and reports, for the
left and the right side,

* how far a neighbour's N-well reaches past the outline (nothing of it
  inside: null; a well that overlaps the macro's own reads as far as that),
* the macro's own N-well and diffusion (COMP) margin inside the outline,
* the least separation between the macro's N-well and a neighbour's N-well
  (NW.2a asks 0.6 um of wells that do not merge, NW.2b 1.4 um of wells at
  different potentials), and between the macro's diffusion and a neighbour's
  N-well, whose overlap of it ``nwell.enclosing.comp.1`` grades.

It measures and grades nothing: ``klt drc`` on the same file is the verdict
(``views/route/check_route.py``). ``views/route/run.sh`` writes the output
into the run record, and ``views/route/README.md`` ("DRC of the merged GDS")
reads it.

Needs the ``klayout`` module, nothing else:

    uv run --with klayout python3 views/route/lateral_clearance.py MERGED.gds
"""
from __future__ import annotations

import json
import sys

import klayout.db as kdb

MACRO = "sram_256x32"
NWELL, COMP = 21, 22   # gf180mcu Nwell (21/0) and COMP (22/0)
WINDOW_UM = 12.0     # how far outside the outline a neighbour is still read
LIMIT_UM = 20.0      # separations wider than this are not looked for


def um(value: float, dbu: float) -> float:
    return round(value * dbu, 3)


def measure(layout: kdb.Layout, top: kdb.Cell, instance: kdb.Instance) -> dict:
    dbu = layout.dbu
    outline = instance.bbox()

    def macro_box(layer: int) -> kdb.Box:
        index = layout.find_layer(layer, 0)
        if index is None:
            return kdb.Box()
        return kdb.Region(instance.cell.begin_shapes_rec(index)).transformed(instance.trans).bbox()

    whole = {NWELL: macro_box(NWELL), COMP: macro_box(COMP)}
    sides = {}
    for side, x_lo, x_hi in (("left", outline.left - round(WINDOW_UM / dbu), outline.left + round(WINDOW_UM / dbu)),
                             ("right", outline.right - round(WINDOW_UM / dbu), outline.right + round(WINDOW_UM / dbu))):
        window = kdb.Box(x_lo, outline.bottom, x_hi, outline.top)
        window_region = kdb.Region(window)

        def drawn(layer: int, macro: bool) -> kdb.Region:
            index = layout.find_layer(layer, 0)
            if index is None:
                return kdb.Region()
            src = instance.cell if macro else top
            box = window.moved(-instance.trans.disp) if macro else window
            region = kdb.Region(src.begin_shapes_rec_touching(index, box))
            return (region.transformed(instance.trans) if macro else region) & window_region

        def separation(a: kdb.Region, b: kdb.Region) -> float | None:
            least = min((pair.distance() for pair in a.separation_check(b, round(LIMIT_UM / dbu)).each()),
                        default=None)
            return None if least is None else um(least, dbu)

        def past_outline(box: kdb.Box) -> float:
            """How far ``box`` reaches past this side's outline edge: positive
            inside the outline, negative short of it."""
            return um(box.right - outline.left if side == "left" else outline.right - box.left, dbu)

        def inside_outline(box: kdb.Box) -> float:
            """How far ``box`` stays inside this side's outline edge."""
            return um(box.left - outline.left if side == "left" else outline.right - box.right, dbu)

        macro_nwell, macro_comp = drawn(NWELL, True), drawn(COMP, True)
        # Nothing of the macro crosses into a neighbour, so the subtraction
        # leaves every neighbour's polygon whole.
        neighbour_nwell = drawn(NWELL, False) - macro_nwell
        neighbour_comp = drawn(COMP, False) - macro_comp
        inside = neighbour_nwell & kdb.Region(outline)
        sides[side] = {
            "neighbour_nwell_reach_past_outline_um": past_outline(inside.bbox()) if not inside.is_empty() else None,
            "macro_nwell_margin_um": inside_outline(whole[NWELL]),
            "macro_comp_margin_um": inside_outline(whole[COMP]),
            "nwell_to_nwell_um": separation(macro_nwell, neighbour_nwell),
            "macro_comp_to_neighbour_nwell_um": separation(macro_comp, neighbour_nwell),
            "macro_nwell_to_neighbour_comp_um": separation(macro_nwell, neighbour_comp),
        }
    return {
        "macro": MACRO,
        "outline_um": [um(outline.left, dbu), um(outline.bottom, dbu),
                       um(outline.right, dbu), um(outline.top, dbu)],
        **sides,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.splitlines()[0])
        print("usage: lateral_clearance.py MERGED.gds", file=sys.stderr)
        return 2
    layout = kdb.Layout()
    layout.read(sys.argv[1])
    instances = [i for i in layout.top_cell().each_inst() if i.cell.name == MACRO]
    if len(instances) != 1:
        print(f"FAIL: {sys.argv[1]} places {MACRO} {len(instances)} times, expected once", file=sys.stderr)
        return 1
    print(json.dumps(measure(layout, layout.top_cell(), instances[0]), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
