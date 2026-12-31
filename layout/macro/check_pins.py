#!/usr/bin/env python3
"""Check the macro GDS pin labels against the #198 pin list (issue #247).

Compares the labels of ``layout/macro/sram_256x32.gds`` with the list
``design/check_macro_pins.py`` already holds for the netlist: A[7:0], CEN, GWEN, CLK,
D[31:0], WEN[31:0], Q[31:0], VDD, VSS. Fails on

* any pin missing, any extra label, or a duplicated one (labels in every cell count,
  so a block's leftover label is an extra pin);
* a signal label that is not on the Metal2 label layer (36/10), not over Metal2 drawn
  metal (36/0), or not on the bottom edge (``spec/periphery-architecture.md`` "Pin
  placement and layers");
* a supply label that is not on the Metal3 label layer (42/10), not over Metal3 metal
  (42/0), or not on the top edge;
* ``D[i]``/``WEN[i]``/``Q[i]`` not increasing along x with ``i`` (slice ``i`` is the
  ``i``-th 17.84 um slice from the left).

    python3 layout/macro/check_pins.py [macro.gds]

Needs the ``klayout`` module (``uv run --with klayout python3 ...``).
"""
import os
import re
import sys
from collections import Counter

import klayout.db as kdb

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)

from design.check_macro_pins import TOP_EDGE_UM, expected  # noqa: E402

DEFAULT = os.path.join(HERE, "sram_256x32.gds")
TOP = "sram_256x32"
EDGE_UM = 1.0          # a bottom-edge pin label sits within this of the bottom of the bbox


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    ly = kdb.Layout()
    ly.read(path)
    top = ly.cell(TOP)
    bbox = top.dbbox()
    layers = []                                # (index, (layer, dt))
    for li in ly.layer_indexes():
        info = ly.get_info(li)
        layers.append((li, (info.layer, info.datatype)))
    metal = {lp: ly.find_layer(*lp) for lp in ((36, 0), (42, 0))}   # None if absent
    want = expected()
    wanted = set(want)
    counts = Counter()                         # label name -> occurrences, every cell
    stray = set()                              # cells other than the top holding labels
    geometry = []                              # reported after the inventory, in scan order
    xs = {}
    for c in ly.each_cell():
        for li, lp in layers:
            for s in c.shapes(li).each(kdb.Shapes.STexts):
                text = s.text
                name = text.string
                counts[name] += 1
                if c.name != TOP:
                    stray.add(c.name)
                if name not in wanted:
                    continue
                ix, iy = text.x, text.y
                x, y = ix * ly.dbu, iy * ly.dbu
                supply = name in ("VDD", "VSS")
                want_lbl, want_mtl = ((42, 10), (42, 0)) if supply else ((36, 10), (36, 0))
                if lp != want_lbl:
                    geometry.append(f"{name}: label on {lp[0]}/{lp[1]}, expected {want_lbl[0]}/{want_lbl[1]}")
                probe = kdb.Box(ix - 2, iy - 2, ix + 2, iy + 2)
                mi = metal[want_mtl]
                near = kdb.Region(top.begin_shapes_rec_touching(mi, probe)) if mi is not None else kdb.Region()
                if not (kdb.Region(probe) - near).is_empty():
                    geometry.append(f"{name}: label at ({x:.3f}, {y:.3f}) is not over {want_mtl[0]}/{want_mtl[1]} metal")
                if supply:
                    if y < bbox.top - TOP_EDGE_UM:
                        geometry.append(f"{name}: not on the top edge (y={y:.3f}, top={bbox.top:.3f})")
                else:
                    if y > bbox.bottom + EDGE_UM:
                        geometry.append(f"{name}: not on the bottom edge (y={y:.3f}, bottom={bbox.bottom:.3f})")
                    m = re.fullmatch(r"(D|WEN|Q)\[(\d+)\]", name)
                    if m:
                        xs.setdefault(m.group(1), {})[int(m.group(2))] = x

    errors = []
    missing = [p for p in want if p not in counts]
    extra = sorted(n for n in counts if n not in wanted)
    dup = sorted(n for n, k in counts.items() if k > 1)
    if missing:
        errors.append(f"missing pins: {missing}")
    if extra:
        errors.append(f"extra labels: {extra}")
    if dup:
        errors.append(f"duplicated labels: {dup}")
    if stray:
        errors.append(f"labels outside the top cell, in {sorted(stray)}")
    errors += geometry
    for bus, byi in xs.items():
        order = [byi[i] for i in sorted(byi)]
        if any(b <= a for a, b in zip(order, order[1:])):
            errors.append(f"{bus}[i] does not increase with i along x")
    # each slice carries all three of its pins: slice i spans 17.84 um from the left half's edge
    if errors:
        print(f"FAIL: {len(errors)} pin problem(s) in {os.path.relpath(path, ROOT)}")
        for e in errors:
            print("  " + e)
        return 1
    print(f"PASS: {len(want) - 2} signal pins on Metal2 along the bottom edge + VDD/VSS Metal3 straps "
          f"on the top edge; no missing, extra or duplicate label")
    return 0


if __name__ == "__main__":
    sys.exit(main())
