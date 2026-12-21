"""Check the empty SramCore scope described in the native macro DRC report."""

import sys

import klayout.db as kdb


def check_sramcore_scope(gds: str, top_name: str) -> None:
    layout = kdb.Layout()
    layout.read(gds)
    top = layout.cell(top_name)
    if top is None:
        raise SystemExit(f"{gds}: missing DRC top cell {top_name}")

    layer = layout.find_layer(108, 5)
    if layer is not None:
        shapes = top.begin_shapes_rec(layer)
        shapes.shape_flags = kdb.Shapes.SRegions  # boxes, polygons and paths
        if not shapes.at_end():
            raise SystemExit(
                f"{gds}: {top_name} contains SramCore geometry on 108/5. "
                "Review the SRAM rule scope before regenerating the native DRC report."
            )


if __name__ == "__main__":
    check_sramcore_scope(*sys.argv[1:])
