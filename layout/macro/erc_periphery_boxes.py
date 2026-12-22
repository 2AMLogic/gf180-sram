#!/usr/bin/env python3
"""Check the macro ERC substrate boxes against the N-wells in the GDS.

The tie must require, in each periphery substrate pocket, a contacted p+ tap
*outside* the drawn N-wells. ``klt erc`` (0.8.0) cannot subtract a layer from
asserted ``well_boxes``, so the boxes are (pocket bounding boxes) minus
Nwell 21/0, cut into rectangles. They are only true of the stream they were
derived from: ``generate.sh --macro-erc`` runs the check below first, so a
moved or grown N-well stops the mint instead of being asserted as substrate.
The fixed ``substrate_rows`` boxes must also be clear of drawn N-well.

    erc_periphery_boxes.py GDS SPEC           # check, exit 1 if SPEC is stale
    erc_periphery_boxes.py GDS SPEC --write   # check rows, rewrite periphery boxes

Needs the ``klayout`` Python module (run it through the pinned klt's uvx).
"""

import json
import sys

import klayout.db as kdb

# One bounding box per periphery substrate pocket, um, measured as
# (block footprint - Nwell), merged: four per io_slice band, the upper strip
# of each precharge_slice band, the row strip, sram_ctrl and two in col_decode.
POCKETS = [
    (3.6, -58.5, 289.04, -51.96),
    (3.6, -46.84, 289.04, -35.41),
    (3.6, -29.29, 289.04, -16.21),
    (3.6, -9.09, 289.04, 0.0),
    (387.49, -58.5, 672.93, -51.96),
    (387.49, -46.84, 672.93, -35.41),
    (387.49, -29.29, 672.93, -16.21),
    (387.49, -9.09, 672.93, 0.0),
    (3.6, 351.84, 289.04, 353.1),
    (387.49, 351.84, 672.93, 353.1),
    (303.47, -48.75, 357.06, 348.575),
    (304.365, -236.525, 342.155, -64.75),
    (346.155, -114.975, 368.95, -77.49),
    (346.155, -74.54, 368.95, -64.75),
]


def box_in_dbu(coords, dbu):
    """Use the same nearest-dbu rounding as klt 0.8.0 for well_boxes."""
    return kdb.Box(*(round(value / dbu) for value in coords))


def derive_periphery_boxes(nwell, dbu):
    pockets = kdb.Region()
    for box in POCKETS:
        pockets.insert(box_in_dbu(box, dbu))
    substrate = (pockets.merged() - nwell).merged()
    boxes = []
    for polygon in substrate.decompose_trapezoids_to_region().each():
        if not polygon.is_box():
            sys.exit("error: non-rectilinear N-well; cannot express as boxes")
        b = polygon.bbox()
        boxes.append([round(v * dbu, 3) for v in (b.left, b.bottom, b.right, b.top)])
    return sorted(boxes, key=lambda b: (b[1], b[0]))


def main(argv):
    if len(argv) not in (2, 3) or argv[2:] not in ([], ["--write"]):
        sys.exit(__doc__)
    gds, spec_path = argv[:2]
    with open(spec_path, encoding="utf-8") as handle:
        spec = json.load(handle)
    layout = kdb.Layout()
    layout.read(gds)
    nwell = kdb.Region(layout.top_cell().begin_shapes_rec(layout.layer(21, 0))).merged()
    ties = {t["name"]: t for t in spec["ties"]}
    rows = ties["substrate_rows"]["well_boxes"]
    for coords in rows:
        row = box_in_dbu(coords, layout.dbu)
        if not (kdb.Region(row) & nwell).is_empty():
            sys.exit(f"error: {spec_path}: substrate_rows box {coords} overlaps N-well in {gds}")
    print(f"substrate_rows: {len(rows)} boxes clear of N-well in {gds}")

    tie = ties["substrate_periphery"]
    boxes = derive_periphery_boxes(nwell, layout.dbu)
    if argv[2:]:
        tie["well_boxes"] = boxes
        with open(spec_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    elif tie["well_boxes"] != boxes:
        sys.exit(
            f"error: {spec_path}: substrate_periphery boxes do not match {gds}; "
            "re-derive them with --write"
        )
    print(f"substrate_periphery: {len(boxes)} boxes match {gds}")


if __name__ == "__main__":
    main(sys.argv[1:])
