#!/usr/bin/env python3
"""Estimate the area inside the macro footprint that dummy fill could occupy (issue #861).

``spec/density-fill-decision.md`` leaves global density closure to the chip
integrator and owes that integrator the fill area the macro leaves available.
For each layer the PDK's density deck counts -- COMP, Poly2 and Metal1 to
Metal5 -- this reads ``layout/macro/sram_256x32.gds`` read-only and measures,
inside the top cell's bounding box:

* ``drawn_area_um2``: the coverage of the drawn and dummy shapes, the area
  ``rule_decks/density.rb`` divides by the die area (``density_percent``);
* ``eligible.same_layer``: the box minus the layer's own drawn shapes grown by
  the fill script's same-layer spacing -- COMP 3.5 um, Poly2 5 um, each metal
  2 um -- and nothing else. An upper bound.
* ``eligible.pdk_fill_script``: the box minus every other ``fill_region`` term
  of the pinned PDK's script that fills the layer (``fill_comp.rb``,
  ``fill_poly2.rb``, ``fill_metal.rb`` under ``libs.tech/klayout/tech/scripts``
  at the open_pdks revision ``sim/lib/pdk_pin.txt`` names): for a metal the
  layers below and above it, for COMP and Poly2 the other layer, the wells as
  rings, and the marker layers. Each term is the script's own variable and
  value, listed under ``keep_outs``.

Not applied: the scripts' 26 um scribe-line margin (``space_to_scribe_line``),
which belongs to a die edge and not to the macro's boundary, and their
tile-border term. Not modelled: the fill pattern's own pitch and cell size,
whether an eligible region is wide enough for a whole fill cell, and every DRC
rule on fill shapes. The eligible areas say where fill geometry may go. They
are a geometric estimate, not a demonstrated density.

The document also lists the layers drawn in the selected cell hierarchy,
including the fill scripts' marker layers. The scripts tile over the top cell's
bounding box and stop only at their own keep-outs, so a layout that draws none
of their marker layers is not kept clear by them.

    python3 layout/reports/fill_area.py [GDS] [--top CELL] [--output FILE] [--check FILE]

prints the document to stdout, writes it to ``FILE`` with ``--output``, or with
``--check`` measures again and exits 1 when ``FILE`` is not what a fresh run
writes (the GDS or the assumptions moved). The document is byte-deterministic:
no timestamp, host path or tool version goes into it. Needs the ``klayout``
module: ``uv run --with klayout==0.30.12 python3 layout/reports/fill_area.py``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import NamedTuple

import klayout.db as kdb

ROOT = Path(__file__).resolve().parents[2]
GDS = "layout/macro/sram_256x32.gds"
TOP = "sram_256x32"
PDK_PIN = "sim/lib/pdk_pin.txt"
GENERATOR = "layout/reports/fill_area.py"


class Layer(NamedTuple):
    """A layer the density deck counts: its drawn and dummy GDS layers, the
    rules that count them, and the fill script that fills it."""

    name: str
    drawn: tuple[int, int]
    dummy: tuple[int, int]
    density_rules: tuple[str, ...]
    script: str


COMP_DRAWN = (22, 0)
LAYERS = (
    Layer("COMP", COMP_DRAWN, (22, 4), ("DCF.1b", "DCF.1d"), "fill_comp.rb"),
    Layer("Poly2", (30, 0), (30, 4), ("PL.8",), "fill_poly2.rb"),
    Layer("Metal1", (34, 0), (34, 4), ("M1.4",), "fill_metal.rb"),
    Layer("Metal2", (36, 0), (36, 4), ("M2.4",), "fill_metal.rb"),
    Layer("Metal3", (42, 0), (42, 4), ("M3.4",), "fill_metal.rb"),
    Layer("Metal4", (46, 0), (46, 4), ("M4.4",), "fill_metal.rb"),
    # MT.3 reads ``top_metal``, which the deck's generic_layers.rb aliases to
    # metal5 at metal_level 5LM (gf180mcuD): the same shapes as M5.4, not a
    # sixth layer.
    Layer("Metal5", (81, 0), (81, 4), ("M5.4", "MT.3"), "fill_metal.rb"),
)

# fill_metal.rb's ``previous_metals`` and ``subsequent_metals`` maps. It gives
# Metal5 an empty layer as the metal above.
BELOW = {"Metal1": (30, 0), "Metal2": (34, 0), "Metal3": (36, 0), "Metal4": (42, 0), "Metal5": (46, 0)}
ABOVE = {"Metal1": (36, 0), "Metal2": (42, 0), "Metal3": (46, 0), "Metal4": (81, 0), "Metal5": None}

# fill_comp.rb and fill_poly2.rb build ``COMP_20um_spacing`` from COMP with
# ``um10``: sized by 10 um in x, then y, then sized back, corner-cutting
# (``mode=2``). fill_all.rb sets none of the ``$MetalN_ignore_active`` switches,
# so fill_metal.rb runs the branch that keeps clear of the adjacent metals.
COMP20_UM = 10.0
SCRIBE_UM = 26.0


class KeepOut(NamedTuple):
    """One ``fill_region`` term of a fill script: the script's variable, its
    value in um, the layer it clears -- ``"same"``, the layer below (``"below"``)
    or above (``"above"``) the filled one, else a GDS layer -- the rule the
    script comments it with, and how it clears: ``grown`` by the value, a
    ``ring`` of that width around the layer, or ``comp20``, the four-step
    sizing of COMP followed by the value."""

    var: str
    um: float
    layer: tuple[int, int] | str
    rule: str
    kind: str


KEEP_OUTS = {
    "fill_comp.rb": (
        KeepOut("space_to_COMP", 3.5, "same", "DCF.1a, DCF.4", "comp20"),
        KeepOut("space_to_Poly2", 1.5, (30, 0), "DCF.5", "grown"),
        KeepOut("space_to_Nwell", 1.3, (21, 0), "DCF.6a", "ring"),
        KeepOut("space_to_DNWELL", 4.0, (12, 0), "DCF.6b", "ring"),
        KeepOut("space_to_LVPWELL", 1.3, (204, 0), "DCF.6c", "ring"),
        KeepOut("space_to_Dualgate", 1.3, (55, 0), "DCF.6d", "ring"),
        KeepOut("space_to_RES_MK", 3.5, (110, 5), "DCF.8a", "grown"),
        KeepOut("space_to_Pad", 7.0, (37, 0), "DCF.9", "grown"),
        KeepOut("space_to_NDMY", 3.5, (111, 5), "DCF.11a", "grown"),
        KeepOut("space_to_IND_MK", 3.0, (151, 5), "DCF.12", "grown"),
    ),
    "fill_poly2.rb": (
        KeepOut("space_to_COMP", 3.2, COMP_DRAWN, "DPF.1a, DPF.4", "comp20"),
        KeepOut("space_to_Poly2", 5.0, "same", "DPF.5", "grown"),
        KeepOut("space_to_Nwell", 1.0, (21, 0), "DPF.6a", "ring"),
        KeepOut("space_to_DNWELL", 2.0, (12, 0), "DPF.6b", "ring"),
        KeepOut("space_to_LVPWELL", 1.0, (204, 0), "DPF.6c", "ring"),
        KeepOut("space_to_Dualgate", 1.0, (55, 0), "DPF.6d", "ring"),
        KeepOut("space_to_RES_MK", 19.7, (110, 5), "DPF.8", "grown"),
        KeepOut("space_to_Pad", 6.7, (37, 0), "DPF.9", "grown"),
        KeepOut("space_to_NDMY", 29.7, (111, 5), "DPF.11", "grown"),
        KeepOut("space_to_Metal1", 2.0, (34, 0), "DPF.12", "grown"),
        KeepOut("space_to_Metal2", 2.0, (36, 0), "DPF.13", "grown"),
        KeepOut("space_to_IND_MK", 3.0, (151, 5), "DPF.14", "grown"),
        KeepOut("space_to_MTPMK", 3.0, (122, 5), "DPF.16", "grown"),
        KeepOut("space_to_PMNDMY", 8.0, (152, 5), "DPF.19", "grown"),
    ),
    "fill_metal.rb": (
        KeepOut("space_to_Metal", 2.0, "same", "DM.3", "grown"),
        KeepOut("space_to_previous_Metal", 2.0, "below", "DM.5, DM.7", "grown"),
        KeepOut("space_to_subsequent_Metal", 2.0, "above", "DM.4, DM.6", "grown"),
        KeepOut("space_to_FuseTop", 6.0, (75, 0), "DM.8", "grown"),
        KeepOut("space_to_POLYFUSE", 6.0, (220, 0), "DM.8", "grown"),
        KeepOut("space_to_FUSEWINDOW_D", 6.0, (96, 1), "DM.8", "grown"),
        KeepOut("space_to_PMNDMY", 6.0, (152, 5), "DM.8", "grown"),
        KeepOut("space_to_MTPMK", 6.0, (122, 5), "DM.8", "grown"),
        KeepOut("space_to_OTP_MK", 6.0, (173, 5), "DM.8", "grown"),
    ),
}

# The circuit layers a keep-out term names by its GDS number. Every other
# layer the terms name is a marker, fuse or pad layer that the scripts clear
# wherever it is drawn.
CIRCUIT_LAYERS = {COMP_DRAWN, (30, 0), (34, 0), (36, 0), (21, 0), (12, 0), (204, 0), (55, 0)}
MARKERS = tuple(sorted(
    {term.layer for terms in KEEP_OUTS.values() for term in terms
     if isinstance(term.layer, tuple)} - CIRCUIT_LAYERS
))

ASSUMPTIONS = (
    (
        "Frame: the top cell's bounding box, the frame fill_all.rb gives its "
        "tiling processors ($chip)."
    ),
    (
        "eligible is the frame less the keep-outs named beside it, in um^2 and "
        "as a percentage of the frame; drawn_area_um2 is the merged coverage of "
        "the drawn and the dummy shapes, and density_percent that coverage over "
        "the frame."
    ),
    (
        "same_layer clears the layer's own drawn shapes grown by the fill "
        "script's same-layer spacing, and nothing else: an upper bound."
    ),
    (
        "pdk_fill_script clears every fill_region term of the script that fills "
        "the layer, each named by the script's own variable and the rule it "
        "comments it with. grown: the layer grown by the value. ring: a band of "
        "the value's width around the layer (the layer grown by it, less the "
        "layer shrunk by it). comp20: the layer sized by um10 in x, then in y, "
        "then sized back by um10 in x, then in y, corner-cutting as the script "
        "does (mode 2), then grown by the value."
    ),
    (
        f"Not applied: each script's {SCRIBE_UM:g} um scribe-line margin "
        "(space_to_scribe_line), which belongs to a die edge and not to the "
        "macro's boundary, and fill_comp.rb's tile-border term."
    ),
    (
        "fill_metal.rb clears the metal below and the metal above each fill "
        "unless its $MetalN_ignore_active switch is set; fill_all.rb sets none, "
        "so both are cleared here."
    ),
    (
        "Not modelled: the fill pattern's own pitch and cell size, whether each "
        "eligible region is wide enough for a whole fill cell, min-area and "
        "every other DRC rule on fill shapes, and any fill flow other than the "
        "PDK's scripts."
    ),
    (
        "A geometric estimate of where fill geometry may go, not a demonstrated "
        "density: no fill was placed and no DRC was run."
    ),
)


def lp(layer: tuple[int, int] | None) -> str:
    """``layer/datatype``, or ``none`` for the empty layer."""
    return "none" if layer is None else f"{layer[0]}/{layer[1]}"


def display_path(path: str | Path) -> str:
    """A path under the repository root relative to it; any other path by its
    basename under ``<scratch>``, so no host path is written."""
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return f"<scratch>/{Path(path).name}"


def pdk_pin() -> str:
    """The open_pdks revision ``sim/lib/pdk_pin.txt`` pins, which the keep-out
    values above were read at."""
    return (ROOT / PDK_PIN).read_text(encoding="utf-8").strip()


def measure(gds: str, top_name: str = TOP) -> dict:
    """The document for the layout ``gds``, measured inside its top cell
    ``top_name``."""
    layout = kdb.Layout()
    layout.read(gds)
    top = layout.cell(top_name)
    if top is None:
        raise SystemExit(f"{display_path(gds)}: missing top cell {top_name}")
    dbu = layout.dbu

    def dbu_of(um: float) -> int:
        return round(um / dbu)

    box = top.bbox()
    frame = kdb.Region(box)
    frame_area = frame.area()
    regions: dict[tuple[int, int], kdb.Region] = {}

    def region(layer: tuple[int, int]) -> kdb.Region:
        """The layer's shapes under the top cell, merged; empty when absent."""
        if layer not in regions:
            index = layout.find_layer(*layer)
            regions[layer] = (
                kdb.Region(top.begin_shapes_rec(index)) if index is not None else kdb.Region()
            )
        return regions[layer]

    growths: dict[tuple[tuple[int, int], int], kdb.Region] = {}

    def grown(layer: tuple[int, int], width: int) -> kdb.Region:
        """``region(layer)`` grown by ``width`` database units. Shared between
        the terms and estimates that ask for it, so not to be modified."""
        if (layer, width) not in growths:
            growths[layer, width] = region(layer).sized(width)
        return growths[layer, width]

    def um2(area_dbu2: int) -> float:
        return round(area_dbu2 * dbu * dbu, 2)

    um10 = dbu_of(COMP20_UM)
    comp20 = (region(COMP_DRAWN)
              .sized(um10, 0, 2).sized(0, um10, 2)
              .sized(-um10, 0, 2).sized(0, -um10, 2))

    def cleared_by(term: KeepOut, spec: Layer) -> tuple[kdb.Region, str]:
        """The region one keep-out term clears, and how to name it."""
        if term.layer == "same":
            source = spec.drawn
        elif term.layer == "below":
            source = BELOW[spec.name]
        elif term.layer == "above":
            source = ABOVE[spec.name]
        else:
            source = term.layer
        if source is None:
            return kdb.Region(), f"{lp(None)} ({term.var}, {term.rule})"
        width = dbu_of(term.um)
        if term.kind == "grown":
            cleared = grown(source, width)
        elif term.kind == "ring":
            cleared = region(source).sized(width) - region(source).sized(-width)
        else:
            cleared = comp20.sized(width)
        return cleared, f"{lp(source)} {term.kind} {term.um:g} um ({term.var}, {term.rule})"

    path = display_path(gds)
    layers = []
    for spec in LAYERS:
        drawn, dummy = region(spec.drawn), region(spec.dummy)
        terms = KEEP_OUTS[spec.script]
        # Unpacking requires the script to have exactly one same-layer term.
        (same,) = [term for term in terms if term.layer == "same"]
        same_area = (frame - grown(spec.drawn, dbu_of(same.um))).area()
        cleared, keep_outs = kdb.Region(), []
        for term in terms:
            region_of, name = cleared_by(term, spec)
            cleared += region_of
            keep_outs.append(name)
        pdk_area = (frame - cleared).area()
        covered = (drawn | dummy).area()
        layers.append({
            "name": spec.name,
            "drawn": lp(spec.drawn),
            "dummy": lp(spec.dummy),
            "density_rules": list(spec.density_rules),
            "fill_script": spec.script,
            "drawn_area_um2": um2(covered),
            "dummy_area_um2": um2(dummy.area()),
            "density_percent": round(covered / frame_area * 100, 4),
            "eligible": {
                "same_layer": {
                    "area_um2": um2(same_area),
                    "percent": round(same_area / frame_area * 100, 4),
                    "keep_outs": [f"{lp(spec.drawn)} grown {same.um:g} um ({same.var})"],
                },
                "pdk_fill_script": {
                    "area_um2": um2(pdk_area),
                    "percent": round(pdk_area / frame_area * 100, 4),
                    "keep_outs": keep_outs,
                },
            },
        })

    return {
        "schema_version": 1,
        "kind": "fill_area_estimate",
        "summary": (
            "Geometric estimate of the area inside the macro footprint available "
            "for dummy fill, per layer the PDK's density deck counts: the drawn "
            "coverage, and the bounding box less the regions the pinned PDK's fill "
            "scripts keep clear, under the same-layer spacing alone and under every "
            "keep-out of the script. Not a demonstrated density: no fill was "
            "placed and no DRC was run. Measured by " + GENERATOR + " for "
            "spec/density-fill-decision.md (issue #861)."
        ),
        "file": {"path": path, "scope": "scratch" if path.startswith("<scratch>") else "repo",
                 "topcell": top_name},
        "dbu_um": dbu,
        "bbox_um": {side: round(getattr(box, side) * dbu, 6)
                    for side in ("left", "bottom", "right", "top")},
        "area_um2": um2(frame_area),
        "layers_drawn": sorted(
            (f"{info.layer}/{info.datatype}" for info in layout.layer_infos()
             if not top.begin_shapes_rec(layout.layer(info)).at_end()),
            key=lambda name: tuple(int(part) for part in name.split("/")),
        ),
        "marker_layers_drawn": [lp(layer) for layer in MARKERS if not region(layer).is_empty()],
        "pdk": {
            "pin": pdk_pin(),
            "fill_scripts": "libs.tech/klayout/tech/scripts",
            "assumptions": list(ASSUMPTIONS),
        },
        "layers": layers,
        "provenance": {
            "generator": GENERATOR,
            "input": {
                "path": path,
                "content_hash": "sha256:" + hashlib.sha256(Path(gds).read_bytes()).hexdigest(),
            },
        },
    }


def render(doc: dict) -> str:
    return json.dumps(doc, indent=2) + "\n"


def mint_command(argv: list[str]) -> str:
    """The command that rewrites the file ``--check`` names: ``--check`` swapped
    for ``--output``, every other argument as given."""
    swapped, pending = [], False
    for arg in argv:
        if pending:
            swapped += ["--output", arg]
            pending = False
        elif arg == "--check":
            pending = True
        elif arg.startswith("--check="):
            swapped.append("--output=" + arg[len("--check="):])
        else:
            swapped.append(arg)
    return " ".join(["python3", GENERATOR, *swapped])


def check(path: str, fresh: str, doc: dict, argv: list[str]) -> int:
    """0 when ``path`` holds exactly ``fresh``; 1 and the reason otherwise."""
    name = display_path(path)
    fix = f"Measure it again and commit it:\n    {mint_command(argv)}"
    try:
        committed = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"{name} cannot be read ({exc.strerror}). {fix}", file=sys.stderr)
        return 1
    if committed == fresh:
        print(f"ok: {name} matches a fresh measurement of {doc['file']['path']}")
        return 0
    now = doc["provenance"]["input"]
    try:
        bound = json.loads(committed)["provenance"]["input"]
    except (ValueError, KeyError, TypeError):
        bound = {}
    if bound.get("content_hash") != now["content_hash"]:
        why = (f"it binds {bound.get('path', now['path'])} at "
               f"{bound.get('content_hash')}, and the file now hashes to {now['content_hash']}")
    else:
        why = ("the measurement of the same file differs: the assumptions in "
               f"{GENERATOR} or its reading of the layout moved")
    print(f"{name} is stale: {why}. {fix}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("gds", nargs="?", default=str(ROOT / GDS),
                        help=f"the layout to measure (default: {GDS})")
    parser.add_argument("--top", default=TOP, help="its top cell (default: %(default)s)")
    parser.add_argument("--output", help="write the document here instead of stdout")
    parser.add_argument("--check", metavar="FILE",
                        help="exit 1 unless FILE is what a fresh run writes")
    args = parser.parse_args(argv)
    doc = measure(args.gds, args.top)
    fresh = render(doc)
    if args.check:
        return check(args.check, fresh, doc, argv)
    if args.output:
        Path(args.output).write_text(fresh, encoding="utf-8")
        print(f"wrote {display_path(args.output)}: {doc['file']['path']} at "
              f"{doc['provenance']['input']['content_hash']} "
              f"(klayout {getattr(kdb, '__version__', '?')})", file=sys.stderr)
    else:
        sys.stdout.write(fresh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
