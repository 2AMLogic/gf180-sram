#!/usr/bin/env python3
"""Build the LVS inputs of the macro from the committed files (issue #247).

``klt lvs`` cannot compare ``macro/sram_256x32.gds`` with
``design/netlist/sram_256x32.spice`` as committed. A flat compare of the
~53k-device macro reaches no verdict: the 8,192 identical bitcells cannot be
told apart by their neighbourhood, so KLayout's comparer backtracks
(klayout-tools#5310). The bitcell is therefore kept hierarchical on both
sides and compared once, in its own request (``verify.sh`` step 5); this
script prepares the inputs that needs (klayout-tools#5322). All of them are
scratch files -- nothing here is committed:

* ``macro-with-stub.spice``: the committed netlist with ``.subckt bitcell_6t``
  replaced by a pin-only stub named after the GDS cell,
  ``.subckt sram_bitcell_6t BL BLB WL VDD VSS``, at every call. The periphery
  is untouched, so ``options.flatten_reference`` can flatten it and keep the
  stub (the keep-list form).
* ``lvs-macro-request.json``: the ``klt lvs`` request over that stub and the
  committed macro GDS, read as it is -- no scratch copy of the layout, so the
  report's layout digest is the committed file's own (issue #665). The array
  generator suppresses the bitcell pin texts (8,192 copies of a cell-level
  label would name 8,192 physically distinct nets alike) but
  ``layout.abstract_cells`` resolves a black box's pins from the labels drawn
  inside it, so ``layout.abstract_cell_pins`` declares the five instead, at
  the cell-local positions read from the committed standalone bitcell. klt
  draws them in memory; the leaf's drawing layers are asserted identical to
  the standalone bitcell's first, and the top cell keeps its 109 labels
  untouched. ``options.derive_net_anchors`` pairs the nets of the schematic's
  top subcircuit with the extracted ones inside the compare (klayout-tools
  #9146), so the request states no ``hints.same_nets`` and each verdict costs
  one extraction.

``--cut-net NAME`` also writes ``macro-cut.gds`` and
``lvs-macro-cut-request.json``: the same layout with a 100 nm gap across the
``Metal2`` stub that carries ``NAME`` to the bottom edge, built from a fresh
read of the committed GDS. It is the negative control of the macro LVS
(``verify.sh`` step 12): a broken wire must come back ``mismatch``. The two
requests differ only in their layout path; ``options.anchor_top_level_pins``
makes the cut an explicit assertion that the ``NAME`` pin is the same net on
both sides, which the comparer refuses.

    uv run --with klayout python3 layout/macro/lvs_inputs.py OUTDIR [--cut-net CLK]

Prints one line per output. Exits 1 when an assertion fails, or without the
``klayout`` module (``uv run --with klayout python3 ...``); only
:func:`stub_reference` and :func:`pin_declarations` run without it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

try:
    import klayout.db as kdb
except ImportError:  # the netlist helper and its tests run without it; main() needs it
    kdb = None

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))

from layout.common import ROOT, load_module, save_options  # noqa: E402

MACRO_GDS = os.path.join(HERE, "sram_256x32.gds")
BITCELL_GDS = os.path.join(ROOT, "layout", "bitcell", "sram_bitcell_6t.gds")
NETLIST = os.path.join(ROOT, "design", "netlist", "sram_256x32.spice")

TOP = "sram_256x32"
DECK = "gf180mcu"
LEAF_CELL = "sram_bitcell_6t"          # the GDS cell the macro instantiates 8,192 times
LEAF_SUBCKT = "bitcell_6t"             # the same cell in the schematic
LEAF_PORTS = ("BL", "BLB", "WL", "VDD", "VSS")
L_M2, L_M2_LBL, L_V1, L_V2 = (36, 0), (36, 10), (35, 0), (38, 0)
CUT_GAP_UM = 0.1                       # the missing Metal2, across the stub's full width
CUT_OFFSET_UM = 4.475                  # how far above the stub's bottom edge the gap starts
COMPARE_TIMEOUT_S = 600                # bounds the compare if the derived anchors ever stop resolving it

CUT_GDS = "macro-cut.gds"
STUB_SPICE = "macro-with-stub.spice"
REQUEST = "lvs-macro-request.json"
REQUEST_CUT = "lvs-macro-cut-request.json"


def fail(msg: str) -> None:
    raise SystemExit(f"FAIL: {msg}")


def read(path: str) -> kdb.Layout:
    ly = kdb.Layout()
    ly.read(path)
    return ly


def texts(cell: kdb.Cell, ly: kdb.Layout, layer_index: int) -> list[str]:
    return sorted(s.text.string for s in cell.shapes(layer_index).each() if s.is_text())


def all_texts(ly: kdb.Layout, cell: kdb.Cell) -> list[str]:
    return sorted(t for li in ly.layer_indexes() for t in texts(cell, ly, li))


def assert_leaf_identical(macro: kdb.Layout, bitcell: kdb.Layout) -> None:
    """Fail unless the macro's leaf cell is the standalone bitcell, drawing layer
    for drawing layer (datatype 0), so that the pins declared from the one name
    nets of the very cell ``lvs-bitcell.json`` compares."""
    leaf = macro.cell(LEAF_CELL)
    if leaf is None:
        fail(f"the macro has no {LEAF_CELL} cell")
    source = bitcell.top_cell()
    for li in bitcell.layer_indexes():
        info = bitcell.get_info(li)
        if info.datatype != 0:
            continue
        mi = macro.find_layer(info.layer, info.datatype)
        want = sorted(str(s) for s in source.shapes(li).each() if not s.is_text())
        got = ([] if mi is None
               else sorted(str(s) for s in leaf.shapes(mi).each() if not s.is_text()))
        if want != got:
            fail(f"{LEAF_CELL} differs from {os.path.relpath(BITCELL_GDS, ROOT)} on "
                 f"{info.layer}/{info.datatype}")


def leaf_pin_texts(bitcell: kdb.Layout) -> list[tuple[str, int, int, int, int]]:
    """The ``(name, layer, datatype, x, y)`` of the standalone bitcell's pin texts.

    These are what ``layout.abstract_cell_pins`` declares for the macro's leaf
    cell, in cell-local database units.
    """
    source = bitcell.top_cell()
    pins = []
    for li in bitcell.layer_indexes():
        info = bitcell.get_info(li)
        for s in source.shapes(li).each():
            if s.is_text() and s.text.string in LEAF_PORTS:
                pins.append((s.text.string, info.layer, info.datatype, s.text.x, s.text.y))
    got = sorted(p[0] for p in pins)
    if got != sorted(LEAF_PORTS):
        fail(f"the standalone bitcell carries pin texts {got}, want one text each for "
             f"{sorted(LEAF_PORTS)}")
    return pins


def pin_declarations(pins: list[tuple[str, int, int, int, int]]) -> dict:
    """``layout.abstract_cell_pins`` for the leaf cell, from :func:`leaf_pin_texts`' output."""
    return {LEAF_CELL: {name: [[layer, datatype, x, y]] for name, layer, datatype, x, y in pins}}


def cut_stub(macro: kdb.Layout, name: str) -> kdb.Box:
    """Remove a ``CUT_GAP_UM`` slice across the ``Metal2`` stub under ``name``.

    The stub is the one top-cell ``Metal2`` box that contains the pin label.
    The gap goes across its full width, so the label end is left dangling.
    """
    top = macro.cell(TOP)
    label = [s.text for s in top.shapes(macro.layer(*L_M2_LBL)).each()
             if s.is_text() and s.text.string == name]
    if len(label) != 1:
        fail(f"{len(label)} top-cell labels named {name!r}, want exactly 1")
    label = label[0]
    m2 = macro.find_layer(*L_M2) or macro.layer(*L_M2)
    stubs = [s for s in top.shapes(m2).each_overlapping(kdb.Box(label.x, label.y, label.x, label.y))
             if s.is_box() and s.box.contains(label.x, label.y)]
    if len(stubs) != 1:
        fail(f"{len(stubs)} top-cell Metal2 boxes under the {name} label, want exactly 1")
    stub = stubs[0].box
    dbu = macro.dbu
    gap, offset = round(CUT_GAP_UM / dbu), round(CUT_OFFSET_UM / dbu)
    if stub.bottom + offset + gap >= stub.top - gap:
        fail(f"the {name} stub is too short for the cut (box {stub})")
    cut = kdb.Box(stub.left, stub.bottom + offset, stub.right, stub.bottom + offset + gap)
    for lp in (L_M2, L_V1, L_V2):
        li = macro.find_layer(*lp)
        area = kdb.Region(cut)
        if li is not None:
            drawn = kdb.Region(top.begin_shapes_rec_touching(li, cut)) & area
            if lp == L_M2 and drawn.area() != area.area():
                fail(f"Metal2 does not fill the cut box {cut}")
            if lp != L_M2 and not drawn.is_empty():
                fail(f"layer {lp[0]}/{lp[1]} is drawn inside the cut box {cut}")
    stubs[0].delete()
    top.shapes(m2).insert(kdb.Box(stub.left, stub.bottom, stub.right, cut.bottom))
    top.shapes(m2).insert(kdb.Box(stub.left, cut.top, stub.right, stub.top))
    if not (kdb.Region(top.begin_shapes_rec_touching(m2, cut)) & kdb.Region(cut)).is_empty():
        fail("Metal2 still crosses the cut")
    return cut


def stub_reference(text: str) -> tuple[str, int]:
    """Replace the leaf subcircuit by a pin-only stub named after the GDS cell.

    Every other byte of the netlist is kept: continuation lines, quoted
    parameters and comments are passed through untouched, and only the
    ``.subckt``/``.ends`` block of the leaf and the subcircuit name at the end
    of its calls are rewritten.
    """
    out: list[str] = []
    statement: list[str] = []
    calls = replaced = 0
    inside = False

    def flush() -> None:
        nonlocal calls, replaced, inside
        if not statement:
            return
        tokens = " ".join(line.strip().lstrip("+") for line in statement).split()
        if inside:
            if tokens and tokens[0].lower() == ".ends":
                inside = False
            return
        if tokens and tokens[0].lower() == ".subckt" and len(tokens) > 1 \
                and tokens[1].lower() == LEAF_SUBCKT.lower():
            if tuple(t.lower() for t in tokens[2:]) != tuple(p.lower() for p in LEAF_PORTS):
                fail(f".subckt {LEAF_SUBCKT} has ports {tokens[2:]}, want {list(LEAF_PORTS)}")
            out.append(f".subckt {LEAF_CELL} {' '.join(LEAF_PORTS)}\n"
                       f".ends {LEAF_CELL}\n")
            replaced += 1
            inside = True
            return
        last = statement[-1]
        tail = re.search(r"(?i)(" + re.escape(LEAF_SUBCKT) + r")([ \t\r]*\n?)$", last)
        if tokens and tokens[0][0] in "xX" and tail:
            statement[-1] = last[:tail.start(1)] + LEAF_CELL + tail.group(2)
            calls += 1
        out.extend(statement)

    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if not statement and (stripped.startswith("*") or not stripped.strip()):
            out.append(line)
        elif stripped.startswith("+"):
            statement.append(line)
        else:
            flush()
            statement = [line]
    flush()
    if replaced != 1:
        fail(f"replaced {replaced} .subckt {LEAF_SUBCKT} blocks, want exactly 1")
    return "".join(out), calls


def request(gds: str, stub: str, ports: list[str], cell_pins: dict) -> dict:
    """The ``klt lvs`` request over the committed inputs.

    The shape is the one klayout-tools#9147 documents for this macro: the
    bitcell abstracted on the layout side with its pins declared, the stub
    kept while the rest of the reference is flattened, and the boundary
    restricted to the schematic's ports. ``ports`` goes in sorted: the report
    echoes the list, and klt sorts it anyway. The nets are paired by klt
    itself (``options.derive_net_anchors``) under the top-level pin anchors,
    so no ``hints`` are stated.
    """
    return {
        "layout": {"file": os.path.abspath(gds), "deck": DECK, "top": TOP, "top_cell_pins": True,
                   "declared_pins": sorted(ports), "abstract_cells": [LEAF_CELL],
                   "abstract_cell_pins": cell_pins},
        "reference": {"netlist": os.path.abspath(stub), "top": TOP, "form": "subckt-call"},
        "options": {"flatten_reference": [LEAF_CELL], "derive_net_anchors": True,
                    "anchor_top_level_pins": True, "compare_timeout_s": COMPARE_TIMEOUT_S},
    }


def main() -> int:
    if kdb is None:
        fail("the klayout module is needed (uv run --with klayout python3 ...)")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("outdir", help="scratch directory for the prepared inputs")
    ap.add_argument("--cut-net", metavar="NAME", help="also write the negative-control inputs")
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)

    def out(name: str) -> str:
        return os.path.join(args.outdir, name)

    with open(NETLIST, encoding="utf-8") as handle:
        stubbed, calls = stub_reference(handle.read())
    stub_path = out(STUB_SPICE)
    with open(stub_path, "w", encoding="utf-8") as handle:
        handle.write(stubbed)
    ports = load_module("_check_macro_pins", "design/check_macro_pins.py").ports(stub_path)
    print(f"{STUB_SPICE}: {os.path.relpath(NETLIST, ROOT)} with .subckt {LEAF_SUBCKT} -> pin-only "
          f"{LEAF_CELL} at {calls} calls; {len(ports)} ports")

    macro = read(MACRO_GDS)
    top_labels = all_texts(macro, macro.cell(TOP))
    if sorted(ports) != top_labels:
        fail(f"the stub netlist's {len(ports)} ports differ from the macro's "
             f"{len(top_labels)} labels")
    bitcell = read(BITCELL_GDS)
    assert_leaf_identical(macro, bitcell)
    cell_pins = pin_declarations(leaf_pin_texts(bitcell))
    with open(out(REQUEST), "w", encoding="utf-8") as handle:
        json.dump(request(MACRO_GDS, stub_path, ports, cell_pins), handle, indent=1)
        handle.write("\n")
    print(f"{REQUEST}: the committed {os.path.relpath(MACRO_GDS, ROOT)} as the layout, "
          f"{len(LEAF_PORTS)} {LEAF_CELL} pins declared from "
          f"{os.path.relpath(BITCELL_GDS, ROOT)} (drawing layers identical); abstract "
          f"{LEAF_CELL}, keep the stub, {len(ports)} declared pins, anchors derived by klt")

    if args.cut_net:
        cut = cut_stub(macro, args.cut_net)
        macro.write(out(CUT_GDS), save_options())
        with open(out(REQUEST_CUT), "w", encoding="utf-8") as handle:
            json.dump(request(out(CUT_GDS), stub_path, ports, cell_pins), handle, indent=1)
            handle.write("\n")
        print(f"{CUT_GDS}: {CUT_GAP_UM:g} um gap across the {args.cut_net} Metal2 stub "
              f"at y = {cut.bottom * macro.dbu:.3f} um; {REQUEST_CUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
