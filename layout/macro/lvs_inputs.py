#!/usr/bin/env python3
"""Build the inputs of the macro LVS from the committed files (issue #247).

    uv run --with klayout python3 layout/macro/lvs_inputs.py OUTDIR [--cut-net CLK]

A flat compare stalls on the 8,192 identical bitcells (klayout-tools#5310).
The macro compare treats them as black boxes. Step 5 of layout/verify.sh
compares the standalone bitcell once. See layout/README.md for details.

Write the pin-only stub netlist and klt request to OUTDIR. The array omits
pin texts, so declare the standalone pins only after checking the drawings.
With --cut-net NAME, also write a copy of the GDS with a 100 nm gap in the
Metal2 stub at NAME and the corresponding negative-control request.

Exits 1 with a FAIL line when the committed files do not fit together.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import klayout.db as kdb
except ModuleNotFoundError:
    kdb = None

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from design.check_macro_pins import ports as netlist_ports  # noqa: E402
from layout.common import iter_cell_texts, save_options  # noqa: E402

MACRO_GDS = ROOT / "layout/macro/sram_256x32.gds"
BITCELL_GDS = ROOT / "layout/bitcell/sram_bitcell_6t.gds"
NETLIST = ROOT / "design/netlist/sram_256x32.spice"

TOP = "sram_256x32"
LEAF_CELL = "sram_bitcell_6t"  # the bitcell's name in the GDS
LEAF_SUBCKT = "bitcell_6t"  # and in the schematic
LEAF_PORTS = ("BL", "BLB", "WL", "VDD", "VSS")
L_M2, L_M2_LBL, L_V1, L_V2 = (36, 0), (36, 10), (35, 0), (38, 0)
CUT_GAP_UM = 0.1  # the missing Metal2, across the stub's full width
CUT_OFFSET_UM = 4.475  # from the stub's bottom edge to the gap


def fail(msg: str) -> None:
    raise SystemExit(f"FAIL: {msg}")


def read(path: Path) -> kdb.Layout:
    ly = kdb.Layout()
    ly.read(str(path))
    return ly


def drawing(ly: kdb.Layout, cell: kdb.Cell) -> dict[str, list[str]]:
    """Every shape in ``cell`` and the cells under it except texts, by layer."""
    layers = {}
    for li in ly.layer_indexes():
        it = cell.begin_shapes_rec(li)
        it.shape_flags = kdb.Shapes.SAll & ~kdb.Shapes.STexts
        if shapes := sorted(f"{i.shape()} {i.trans()}" for i in it.each()):
            layers[str(ly.get_info(li))] = shapes
    return layers


def leaf_pins(macro: kdb.Layout, bitcell: kdb.Layout) -> dict:
    """``layout.abstract_cell_pins`` from the standalone bitcell's labels, once the
    macro's own bitcell is known to be drawn the same on every layer."""
    leaf, source = macro.cell(LEAF_CELL), bitcell.top_cell()
    if leaf is None:
        fail(f"the macro has no {LEAF_CELL} cell")
    if macro.dbu != bitcell.dbu:  # the drawings are compared in database units
        fail(f"the macro's database unit is {macro.dbu} um, {BITCELL_GDS.name} has {bitcell.dbu} um")
    got, want = drawing(macro, leaf), drawing(bitcell, source)
    if differ := sorted(layer for layer in got | want if got.get(layer) != want.get(layer)):
        fail(f"the macro's {LEAF_CELL} differs from {BITCELL_GDS.name} on {', '.join(differ)}")
    texts = [(t.string, [*lp, t.x, t.y]) for lp, t in iter_cell_texts(bitcell, source) if t.string in LEAF_PORTS]
    names = sorted(name for name, _ in texts)
    if names != sorted(LEAF_PORTS):
        fail(f"the bitcell's pin texts are {names}, want one each of {sorted(LEAF_PORTS)}")
    return {LEAF_CELL: {name: [at] for name, at in texts}}


def stub_reference(text: str) -> str:
    """The netlist with the bitcell's body dropped and its calls renamed. Every other byte is kept."""
    pins = " ".join(LEAF_PORTS)
    head = f"{LEAF_SUBCKT} {pins}"
    stub = f".subckt {LEAF_CELL} {pins}\n.ends {LEAF_CELL}\n"
    # A statement continues on the next `+` line, even past blank and comment lines.
    whole = r"(?!(?:[ \t]*(?:\*.*)?\n)*[ \t]*\+)"
    # Never skip over another directive to find .ends.
    body = rf"{whole}(?:(?![ \t]*\.).*\n)*"
    text, blocks = re.subn(rf"^\.subckt {head}\n{body}\.ends(?: {LEAF_SUBCKT})?\n", stub, text, flags=re.M)
    # The last token of a continued line can be a node. Leave it for the check below to refuse.
    call = rf"^(X\S*(?: \S+){{{len(LEAF_PORTS)}}}) {LEAF_SUBCKT}\n{whole}"
    text = re.sub(call, rf"\1 {LEAF_CELL}\n", text, flags=re.M)
    if blocks != 1 or re.search(rf"^(?!\*).*\b{LEAF_SUBCKT}\b", text, re.M | re.I):
        fail(f"cannot stub {LEAF_SUBCKT}: {blocks} `.subckt {head}` blocks, want 1 and every call on one line")
    return text


def cut_stub(macro: kdb.Layout, name: str) -> None:
    """Cut a gap across the one top-cell ``Metal2`` box under pin label ``name``."""
    top, m2 = macro.cell(TOP), macro.layer(*L_M2)
    at = [(t.x, t.y) for lp, t in iter_cell_texts(macro, top) if lp == L_M2_LBL and t.string == name]
    stubs = [s for s in top.shapes(m2).each() if s.is_box() and len(at) == 1 and s.box.contains(*at[0])]
    if len(stubs) != 1:
        fail(f"{len(at)} {name} labels over {len(stubs)} top-cell Metal2 boxes, want one of each")
    box = stubs[0].box
    bottom = box.bottom + round(CUT_OFFSET_UM / macro.dbu)
    cut = kdb.Box(box.left, bottom, box.right, bottom + round(CUT_GAP_UM / macro.dbu))
    if cut.top >= box.top - cut.height():
        fail(f"the {name} stub {box} is too short for the cut")

    def drawn(lp: tuple[int, int]) -> kdb.Region:
        return kdb.Region(top.begin_shapes_rec_touching(macro.layer(*lp), cut)) & kdb.Region(cut)

    if drawn(L_M2).area() != cut.area():
        fail(f"Metal2 does not fill the cut {cut}")
    stubs[0].delete()
    top.shapes(m2).insert(kdb.Box(box.left, box.bottom, box.right, cut.bottom))
    top.shapes(m2).insert(kdb.Box(box.left, cut.top, box.right, box.top))
    for lp in (L_M2, L_V1, L_V2):
        if not drawn(lp).is_empty():
            fail(f"layer {lp[0]}/{lp[1]} is drawn inside the cut {cut}")


def main() -> int:
    if kdb is None:
        fail("the klayout module is needed (uv run --with klayout python3 ...)")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("outdir", type=Path, help="scratch directory for the prepared inputs")
    ap.add_argument("--cut-net", metavar="NAME", help="also write the negative-control inputs")
    args = ap.parse_args()
    out = args.outdir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    stub = out / "macro-with-stub.spice"
    stub.write_text(stub_reference(NETLIST.read_text(encoding="utf-8")), encoding="utf-8")
    ports = sorted(netlist_ports(stub))
    macro = read(MACRO_GDS)
    labels = sorted(text.string for _, text in iter_cell_texts(macro, macro.cell(TOP)))
    if ports != labels:
        fail(f"the netlist's {len(ports)} ports differ from the macro's {len(labels)} labels: "
             f"{sorted(set(ports) ^ set(labels))}")
    request = {
        "layout": {"file": str(MACRO_GDS), "deck": "gf180mcu", "top": TOP, "top_cell_pins": True,
                   "declared_pins": ports, "abstract_cells": [LEAF_CELL],
                   "abstract_cell_pins": leaf_pins(macro, read(BITCELL_GDS))},
        "reference": {"netlist": str(stub), "top": TOP, "form": "subckt-call"},
        # klt pairs the nets itself. The timeout bounds a compare that stops converging.
        "options": {"flatten_reference": [LEAF_CELL], "derive_net_anchors": True,
                    "anchor_top_level_pins": True, "compare_timeout_s": 600},
    }
    (out / "lvs-macro-request.json").write_text(json.dumps(request, indent=1) + "\n")
    print(f"wrote {out}/lvs-macro-request.json: {len(ports)} pins, {LEAF_CELL} as a black box")
    if args.cut_net:
        cut_stub(macro, args.cut_net)
        macro.write(str(out / "macro-cut.gds"), save_options())
        request["layout"]["file"] = str(out / "macro-cut.gds")
        (out / "lvs-macro-cut-request.json").write_text(json.dumps(request, indent=1) + "\n")
        print(f"wrote {out}/lvs-macro-cut-request.json: the same with {args.cut_net} cut")
    return 0


if __name__ == "__main__":
    sys.exit(main())
