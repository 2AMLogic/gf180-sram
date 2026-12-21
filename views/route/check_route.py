#!/usr/bin/env python3
"""Check the routed one-macro wrapper against the macro LEF abstract (issue #855).

``views/route/sram_256x32_wrap.def`` is the routed DEF of one ``sram_256x32``
instance with one standard cell on each signal pin, written by ``klt
place-and-route`` against the committed ``views/sram_256x32.lef``
(``views/route/run.sh``). This reads the DEF, the LEF's ``PIN`` blocks, the
``klt place-and-route`` report and the run record back, and fails unless

* the DEF places exactly the LEF's ``MACRO`` as the instance, north-oriented,
  inside the die;
* **every signal pin sits on a routed net**: each of the 107 signal pins of
  ``design/check_macro_pins.py``'s ``expected()`` is on exactly one net, that
  net has another terminal and routed wiring, and a routed point or via on
  the pin's own layer lies on the pin's ``PORT`` rectangle as placed;
* **both supply straps have a grid landing**: VDD has USE POWER and VSS has
  USE GROUND, and at least one via of each pin's special net, defined on
  the strap's layer, is centred on its ``PORT`` rectangle as placed;
* the report says what the record claims: ``status: ok``, ``stage_reached:
  route``, ``route_drc_violation_count: 0``, no unrouted, partially routed or
  open net, the same placement as the DEF, and the wrapper netlist it hashed
  is the committed one;
* the two ``klt drc`` reports of the merged GDS say what the record claims:
  the control run (no row end caps) is clean, and every violation of the run
  of record is an N-well rule at the macro's left or right edge, where the
  flow's row end caps stand (``views/route/README.md``, "DRC of the merged
  GDS") -- a violation anywhere else, or in any other rule, fails;
* the run record includes every required input and output hash, and each
  matches the committed file and any alternate path actually checked --
  a regenerated abstract makes the route stale, and says so here.

It also measures, without grading it, the signal routing that lies inside the
macro outline: wire centreline length per layer and via count. The LEF
obstructs only drawn metal, so a router is free to use the rest.

Pure Python: no PDK, no klt, no klayout, no OpenROAD.

    python3 views/route/check_route.py [--def PATH] [--lef PATH] [--report PATH]
                                       [--drc PATH] [--drc-control PATH]
                                       [--record PATH] [--json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)

from design import check_macro_pins  # noqa: E402

INSTANCE = "u_sram"
LEF = "views/sram_256x32.lef"
GDS = "layout/macro/sram_256x32.gds"
WRAPPER = "views/route/sram_256x32_wrap.v"
DEF = "views/route/sram_256x32_wrap.def"
REPORT = "views/route/reports/sram_256x32_wrap.place-and-route.json"
REPORT_CONTROL = "views/route/reports/sram_256x32_wrap.no-endcap.place-and-route.json"
DRC = "views/route/reports/sram_256x32_wrap.drc.json"
DRC_CONTROL = "views/route/reports/sram_256x32_wrap.no-endcap.drc.json"
RECORD = "views/route/reports/sram_256x32_wrap.run.json"
# Required artifacts are the inputs and outputs written by run.sh.
RECORD_FILES = {
    "inputs": (LEF, GDS, WRAPPER, "views/route/par_sram_256x32_wrap.json",
               "views/route/par_sram_256x32_wrap.no-endcap.json"),
    "outputs": (DEF, REPORT, DRC, REPORT_CONTROL, DRC_CONTROL),
}
# A violation the run of record may carry: an N-well rule whose marker comes
# within this of the macro's left or right edge. gf180mcu_fd_sc_mcu9t5v0's
# end cap draws its N-well 2.93 um past its own boundary and the flow ends a
# row 2.24 um (left) and 2.11 um (right) from the macro, so that well stops
# 0.69 um and 0.82 um inside the outline.
DRC_EDGE_BAND_UM = 1.0
DRC_EDGE_RULE_PREFIX = "nwell."
SUPPLY_PINS = {"VDD": "POWER", "VSS": "GROUND"}
ORIENTATIONS = ("N", "S", "E", "W", "FN", "FS", "FE", "FW")


class RouteCheckError(ValueError):
    """An input is not the LEF or DEF subset this check reads."""


# ---------------------------------------------------------------------------
# LEF: the MACRO's name, SIZE and PIN blocks (the OBS shapes are not read)
# ---------------------------------------------------------------------------
def read_lef_pins(text: str) -> dict:
    """``{"name", "size": (w, h), "pins": {name: {"use", "rects"}}}`` of the
    one ``MACRO`` in ``text``, micrometres as :class:`~decimal.Decimal`; a
    rect is ``(layer, x0, y0, x1, y1)``. Reads ``klt lef-abstract``'s output:
    one statement a line, a ``PORT`` of ``RECT``s."""
    macros: list[dict] = []
    macro = pin = layer = None
    in_port = in_obs = False
    for number, raw in enumerate(text.splitlines(), 1):
        words = raw.split("#", 1)[0].split()
        if not words:
            continue
        key = words[0].upper()
        if in_obs:
            in_obs = not (key == "END" and len(words) == 1)
            continue
        try:
            if key == "MACRO":
                macro = {"name": words[1], "size": None, "pins": {}}
                macros.append(macro)
            elif macro is None:
                continue
            elif key == "SIZE" and pin is None:
                macro["size"] = (Decimal(words[1]), Decimal(words[3]))
            elif key == "OBS" and pin is None:
                in_obs = True
            elif key == "PIN":
                if words[1] in macro["pins"]:
                    raise RouteCheckError(f"LEF line {number}: PIN {words[1]} is declared twice")
                pin = {"use": "SIGNAL", "rects": []}
                macro["pins"][words[1]] = pin
            elif pin is not None and key == "USE":
                pin["use"] = words[1].upper()
            elif pin is not None and key == "PORT":
                in_port, layer = True, None
            elif in_port and key == "LAYER":
                layer = words[1]
            elif in_port and key == "RECT":
                if layer is None:
                    raise RouteCheckError(f"LEF line {number}: RECT before any LAYER")
                x0, y0, x1, y1 = (Decimal(w) for w in words[1:5])
                pin["rects"].append((layer, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
            elif in_port and key in ("POLYGON", "PATH", "VIA"):
                raise RouteCheckError(f"LEF line {number}: a PORT {key} is not read by this check")
            elif key == "END":
                if in_port and len(words) == 1:
                    in_port = False
                elif pin is not None and len(words) == 2 and macro["pins"].get(words[1]) is pin:
                    pin = None
                elif pin is None and len(words) == 2 and words[1] == macro["name"]:
                    macro = None
        except (IndexError, InvalidOperation) as exc:
            raise RouteCheckError(f"LEF line {number}: cannot read '{raw.strip()}'") from exc
    if len(macros) != 1:
        raise RouteCheckError(f"expected one MACRO in the LEF, found {len(macros)}")
    if macros[0]["size"] is None:
        raise RouteCheckError(f"MACRO {macros[0]['name']} has no SIZE")
    return macros[0]


# ---------------------------------------------------------------------------
# DEF: UNITS, DIEAREA, COMPONENTS, VIAS, NETS and SPECIALNETS
# ---------------------------------------------------------------------------
_SECTION = r"^{name}\s+\d+\s*;(.*?)^END\s+{name}\b"


def _entries(text: str, section: str) -> list[list[str]]:
    """The ``- ... ;`` entries of one DEF section, each a list of words; ``[]``
    when the DEF has no such section."""
    match = re.search(_SECTION.format(name=section), text, re.S | re.M)
    if not match:
        return []
    entries, current = [], None
    for word in match.group(1).split():
        if current is None:
            if word != "-":
                raise RouteCheckError(f"{section}: expected '-' to open an entry, found '{word}'")
            current = []
        elif word == ";":
            entries.append(current)
            current = None
        else:
            current.append(word)
    if current is not None:
        raise RouteCheckError(f"{section}: the last entry is not closed by ';'")
    return entries


def _group(words: list[str], at: int) -> tuple[list[str], int]:
    """The words between the ``(`` at ``words[at]`` and its ``)``, and the
    index after it."""
    if at >= len(words) or words[at] != "(":
        raise RouteCheckError(f"expected '(' at '{' '.join(words[max(at - 3, 0):at + 3])}'")
    try:
        end = words.index(")", at)
    except ValueError as exc:
        raise RouteCheckError(f"unclosed '(' at '{' '.join(words[at:at + 6])}'") from exc
    return words[at + 1:end], end + 1


def _wiring(words: list[str], at: int, special: bool) -> tuple[list[dict], int]:
    """Parse one ``ROUTED``/``FIXED``/``COVER`` wiring statement whose first
    layer name is at ``words[at]``. Returns its paths and the index of the
    ``+`` that ends it (or ``len(words)``). A path is ``{"layer", "points":
    [(x, y), ...], "breaks": {index, ...}, "vias": [(x, y, name), ...]}``;
    consecutive points are one centreline segment unless the later one's
    index is in ``breaks`` (a ``VIRTUAL`` jump)."""
    paths: list[dict] = []
    i = at
    while i < len(words):
        path = {"layer": words[i], "points": [], "breaks": set(), "vias": []}
        paths.append(path)
        i += 1
        if special:
            i += 1  # routeWidth
        last = None
        while i < len(words):
            word = words[i]
            if word == "NEW":
                i += 1
                break
            if word == "+":
                if i + 1 < len(words) and words[i + 1] in ("SHAPE", "STYLE"):
                    i += 3
                    continue
                return paths, i
            if word == "(":
                group, i = _group(words, i)
                if len(group) not in (2, 3):
                    raise RouteCheckError(f"routing point '( {' '.join(group)} )' is not x y [ext]")
                if "*" in group[:2] and last is None:
                    raise RouteCheckError("routing point uses '*' with no point before it")
                x = last[0] if group[0] == "*" else int(group[0])
                y = last[1] if group[1] == "*" else int(group[1])
                last = (x, y)
                path["points"].append(last)
            elif word in ("TAPER",):
                i += 1
            elif word in ("TAPERRULE", "STYLE", "MASK"):
                i += 2
            elif word == "RECT":
                _, i = _group(words, i + 1)
            elif word == "VIRTUAL":
                group, i = _group(words, i + 1)
                last = (int(group[0]), int(group[1]))
                path["breaks"].add(len(path["points"]))
                path["points"].append(last)
            elif word == "DO":
                # viaName DO nx BY ny STEP sx sy: repeat the via just read
                nx, ny, sx, sy = (int(words[i + k]) for k in (1, 3, 5, 6))
                x0, y0, name = path["vias"].pop()
                path["vias"] += [(x0 + a * sx, y0 + b * sy, name) for a in range(nx) for b in range(ny)]
                i += 7
            elif word in ORIENTATIONS and path["vias"] and words[i - 1] == path["vias"][-1][2]:
                i += 1
            else:
                if last is None:
                    raise RouteCheckError(f"via '{word}' with no routing point before it")
                path["vias"].append((last[0], last[1], word))
                i += 1
    return paths, i


def _net(words: list[str], special: bool) -> dict:
    net = {"name": words[0], "terms": [], "use": None, "paths": []}
    i = 1
    while i < len(words) and words[i] == "(":
        group, i = _group(words, i)
        if len(group) < 2:
            raise RouteCheckError(f"net {net['name']}: terminal '( {' '.join(group)} )' is not 'instance pin'")
        net["terms"].append((group[0], group[1]))
    while i < len(words):
        if words[i] != "+":
            raise RouteCheckError(f"net {net['name']}: expected '+' at '{' '.join(words[i:i + 4])}'")
        key = words[i + 1] if i + 1 < len(words) else ""
        if key in ("ROUTED", "FIXED", "COVER"):
            paths, i = _wiring(words, i + 2, special)
            net["paths"] += paths
            continue
        if key == "USE" and i + 2 < len(words):
            net["use"] = words[i + 2]
        i += 2
        while i < len(words) and words[i] != "+":
            i += 1
    return net


def parse_def(text: str) -> dict:
    """``{"design", "dbu", "die", "components", "vias", "nets",
    "specialnets"}``. Lengths are integer database units, ``dbu`` of them to a
    micrometre. ``components`` maps an instance to ``{"master", "status",
    "x", "y", "orient"}`` (``status`` is ``None`` when it is unplaced);
    ``vias`` maps a via the DEF defines to its layer names."""
    units = re.search(r"^UNITS\s+DISTANCE\s+MICRONS\s+(\d+)\s*;", text, re.M)
    die = re.search(r"^DIEAREA\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*;", text, re.M)
    design = re.search(r"^DESIGN\s+(\S+)\s*;", text, re.M)
    if not (units and die and design):
        raise RouteCheckError("the DEF lacks DESIGN, UNITS DISTANCE MICRONS or a rectangular DIEAREA")

    components = {}
    for words in _entries(text, "COMPONENTS"):
        if len(words) < 2:
            raise RouteCheckError(f"COMPONENTS: entry '{' '.join(words)}' is not 'instance master ...'")
        placed = {"master": words[1], "status": None, "x": None, "y": None, "orient": None}
        for at, word in enumerate(words):
            if word in ("PLACED", "FIXED", "COVER") and words[at - 1] == "+":
                try:
                    point, end = _group(words, at + 1)
                    placed.update(status=word, x=int(point[0]), y=int(point[1]), orient=words[end])
                except (ValueError, IndexError) as exc:
                    raise RouteCheckError(f"COMPONENTS: cannot read the placement of {words[0]} ({exc})") from exc
        if words[0] in components:
            raise RouteCheckError(f"COMPONENTS: {words[0]} is listed twice")
        components[words[0]] = placed

    vias = {}
    for words in _entries(text, "VIAS"):
        layers = []
        for at, word in enumerate(words):
            if word == "LAYERS" and words[at - 1] == "+":
                layers += words[at + 1:at + 4]
            elif word == "RECT" and words[at - 1] == "+":
                layers.append(words[at + 1])
        vias[words[0]] = layers

    def nets(section: str, special: bool) -> dict:
        out = {}
        for words in _entries(text, section):
            try:
                net = _net(words, special)
            except RouteCheckError as exc:
                raise RouteCheckError(f"{section}: {words[0] if words else '?'}: {exc}") from exc
            except (ValueError, IndexError) as exc:
                raise RouteCheckError(f"{section}: cannot read the entry of {words[0] if words else '?'} ({exc})") from exc
            if net["name"] in out:
                raise RouteCheckError(f"{section}: {net['name']} is listed twice")
            out[net["name"]] = net
        return out

    return {
        "design": design.group(1),
        "dbu": int(units.group(1)),
        "die": tuple(int(g) for g in die.groups()),
        "components": components,
        "vias": vias,
        "nets": nets("NETS", False),
        "specialnets": nets("SPECIALNETS", True),
    }


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------
def _dbu(value: Decimal, dbu: int, what: str) -> int:
    scaled = value * dbu
    if scaled != scaled.to_integral_value():
        raise RouteCheckError(f"{what} = {value} um is not on the DEF's 1/{dbu} um grid")
    return int(scaled)


def _layer_above(layer: str) -> str | None:
    """``Metal2`` -> ``Metal3``: the routing layer a via written on ``layer``
    reaches. The gf180mcu tech LEF names its routing layers by level, and
    OpenROAD writes a routed via on its lower layer."""
    match = re.fullmatch(r"(.*?)(\d+)", layer)
    return f"{match.group(1)}{int(match.group(2)) + 1}" if match else None


def _via_layers(name: str, path_layer: str, defined: dict) -> set[str]:
    if name in defined:
        return set(defined[name])
    return {path_layer, _layer_above(path_layer)} - {None}


def _inside(point, rect) -> bool:
    return rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]


def _um(value: int, dbu: int) -> float:
    return round(value / dbu, 4)


def _clip(a, b, box):
    """The part of the centreline ``a``-``b`` strictly inside ``box``, as
    ``((x0, y0), (x1, y1))``, or ``None`` (a wire along the boundary, or
    ending on it, is not inside)."""
    (ax, ay), (bx, by) = a, b
    if ax == bx:
        low, high = max(min(ay, by), box[1]), min(max(ay, by), box[3])
        return ((ax, low), (ax, high)) if box[0] < ax < box[2] and low < high else None
    if ay == by:
        low, high = max(min(ax, bx), box[0]), min(max(ax, bx), box[2])
        return ((low, ay), (high, ay)) if box[1] < ay < box[3] and low < high else None
    raise RouteCheckError(f"non-Manhattan routing segment {a} - {b}")


def check(design: dict, macro: dict, *, instance: str, signal_pins: list[str]) -> tuple[list[str], dict]:
    """Hold the routed DEF to the macro's pins. Returns ``(errors, summary)``;
    the summary's measurements are filled in as far as the placement allows."""
    errors: list[str] = []
    dbu = design["dbu"]
    summary = {
        "design": design["design"],
        "instance": instance,
        "macro": macro["name"],
        "signal_pins": len(signal_pins),
        "signal_pins_on_a_routed_net": 0,
        "signal_pin_access": {},
        "supply_strap_landings": {},
        "signal_routing_inside_macro_outline": None,
    }

    component = design["components"].get(instance)
    if component is None:
        return [f"the DEF has no component {instance}"], summary
    masters = sorted(name for name, c in design["components"].items() if c["master"] == macro["name"])
    if masters != [instance]:
        errors.append(f"expected {macro['name']} placed once, as {instance}; the DEF places it as {masters}")
    if component["master"] != macro["name"]:
        return errors + [f"{instance} is a {component['master']}, not the LEF's MACRO {macro['name']}"], summary
    if component["status"] is None:
        return errors + [f"{instance} is not placed"], summary
    if component["orient"] != "N":
        return errors + [f"{instance} is placed {component['orient']}; this check reads a north (R0) placement only"], summary

    ox, oy = component["x"], component["y"]
    width = _dbu(macro["size"][0], dbu, "SIZE width")
    height = _dbu(macro["size"][1], dbu, "SIZE height")
    outline = (ox, oy, ox + width, oy + height)
    die = design["die"]
    if not (die[0] <= outline[0] and die[1] <= outline[1] and outline[2] <= die[2] and outline[3] <= die[3]):
        errors.append(f"{instance}'s outline {outline} leaves the die {die}")
    summary["placement_um"] = [_um(ox, dbu), _um(oy, dbu)]
    summary["outline_um"] = [_um(v, dbu) for v in outline]

    def placed_rects(name: str) -> list[tuple]:
        return [
            (layer, (ox + _dbu(x0, dbu, name), oy + _dbu(y0, dbu, name),
                     ox + _dbu(x1, dbu, name), oy + _dbu(y1, dbu, name)))
            for layer, x0, y0, x1, y1 in macro["pins"][name]["rects"]
        ]

    # -- every signal pin on a routed net that reaches it -------------------
    by_term: dict[tuple, list[str]] = {}
    for net in design["nets"].values():
        for term in net["terms"]:
            by_term.setdefault(term, []).append(net["name"])
    access = Counter()
    for name in signal_pins:
        pin = macro["pins"].get(name)
        if pin is None:
            errors.append(f"{name}: the LEF has no such PIN")
            continue
        if pin["use"] in SUPPLY_PINS.values() or not pin["rects"]:
            errors.append(f"{name}: the LEF PIN is {pin['use']} with {len(pin['rects'])} PORT rectangle(s), not a routable signal pin")
            continue
        names = by_term.get((instance, name), [])
        if len(names) != 1:
            errors.append(f"{name}: on {len(names)} nets of the DEF ({', '.join(names) or 'none'}), expected exactly one")
            continue
        net = design["nets"][names[0]]
        if len(net["terms"]) < 2:
            errors.append(f"{name}: net {net['name']} has no other terminal")
            continue
        if not any(path["points"] for path in net["paths"]):
            errors.append(f"{name}: net {net['name']} has no routed wiring")
            continue
        rects = placed_rects(name)
        how = None
        for path in net["paths"]:
            for layer, rect in rects:
                if any(_inside((x, y), rect) and layer in _via_layers(via, path["layer"], design["vias"])
                       for x, y, via in path["vias"]):
                    how = how or "via"
                if path["layer"] == layer and any(
                        _inside(point, rect) for point in path["points"]
                        if point not in {(x, y) for x, y, _ in path["vias"]}):
                    how = "wire"
        if how is None:
            layers = sorted({layer for layer, _ in rects})
            errors.append(f"{name}: net {net['name']} is routed, but no routed point or via on {'/'.join(layers)} "
                          f"lies on the pin's PORT rectangle")
            continue
        access[how] += 1
        summary["signal_pins_on_a_routed_net"] += 1
    summary["signal_pin_access"] = dict(sorted(access.items()))

    # -- both required supply straps reached by the grid -------------------
    for name, use in SUPPLY_PINS.items():
        summary["supply_strap_landings"][name] = 0
        pin = macro["pins"].get(name)
        if pin is None:
            errors.append(f"{name}: the LEF has no such PIN")
            continue
        if pin["use"] != use:
            errors.append(f"{name}: the LEF PIN has USE {pin['use']}, expected {use}")
            continue
        carriers = [net for net in design["specialnets"].values()
                    if (instance, name) in net["terms"] or ("*", name) in net["terms"]]
        if len(carriers) != 1:
            errors.append(f"{name}: carried by {len(carriers)} special nets of the DEF, expected exactly one")
            continue
        landings = 0
        for layer, rect in placed_rects(name):
            for path in carriers[0]["paths"]:
                landings += sum(
                    1 for x, y, via in path["vias"]
                    if _inside((x, y), rect) and layer in _via_layers(via, path["layer"], design["vias"])
                )
        summary["supply_strap_landings"][name] = landings
        if landings < 1:
            errors.append(f"{name}: no via of special net {carriers[0]['name']} lands on the strap's PORT rectangle")

    # -- measured, not graded: signal routing inside the outline -----------
    wire = Counter()
    vias = Counter()
    nets_inside = set()
    reach: list[tuple] = []
    for net in design["nets"].values():
        for path in net["paths"]:
            points = path["points"]
            for at in range(1, len(points)):
                if at in path["breaks"]:
                    continue
                part = _clip(points[at - 1], points[at], outline)
                if part:
                    wire[path["layer"]] += abs(part[1][0] - part[0][0]) + abs(part[1][1] - part[0][1])
                    nets_inside.add(net["name"])
                    reach += part
            for x, y, via in path["vias"]:
                if outline[0] < x < outline[2] and outline[1] < y < outline[3]:
                    vias[via] += 1
                    nets_inside.add(net["name"])
                    reach.append((x, y))
    summary["signal_routing_inside_macro_outline"] = {
        "wire_um_by_layer": {layer: _um(length, dbu) for layer, length in sorted(wire.items())},
        "vias_by_name": dict(sorted(vias.items())),
        "nets": len(nets_inside),
        # how far in it goes, in the macro's own frame (the LEF's coordinates)
        "extent_in_macro_frame_um": [
            _um(min(x for x, _ in reach) - ox, dbu), _um(min(y for _, y in reach) - oy, dbu),
            _um(max(x for x, _ in reach) - ox, dbu), _um(max(y for _, y in reach) - oy, dbu),
        ] if reach else None,
    }
    return errors, summary


def check_report(report: dict, design: dict, summary: dict, *, instance: str, netlist_sha256: str | None) -> list[str]:
    """Hold the committed ``klt place-and-route`` report to the verdict the
    record states, and to the DEF beside it."""
    errors = []

    def want(label: str, got, expected) -> None:
        if got != expected:
            errors.append(f"report: {label} is {got!r}, expected {expected!r}")

    want("status", report.get("status"), "ok")
    want("stage_reached", report.get("stage_reached"), "route")
    want("route_drc_violation_count", report.get("route_drc_violation_count"), 0)
    completeness = ((report.get("congestion") or {}).get("completeness") or {})
    want("congestion.completeness.unrouted_net_count", completeness.get("unrouted_net_count"), 0)
    want("congestion.completeness.partially_routed_net_count", completeness.get("partially_routed_net_count"), 0)
    want("congestion.completeness.pin_connectivity.open_nets",
         (completeness.get("pin_connectivity") or {}).get("open_nets"), [])
    want("hdl_toplevel", report.get("hdl_toplevel"), design["design"])
    macros = [m for m in report.get("macros") or [] if m.get("instance") == instance]
    if len(macros) != 1:
        errors.append(f"report: {len(macros)} macros[] entries for {instance}, expected one")
    elif "placement_um" in summary:
        want(f"macros[{instance}] placement", [macros[0].get("x_um"), macros[0].get("y_um")], summary["placement_um"])
        want(f"macros[{instance}].orientation", macros[0].get("orientation"), "R0")
    if netlist_sha256 is not None:
        want("provenance.input.content_hash", ((report.get("provenance") or {}).get("input") or {}).get("content_hash"),
             "sha256:" + netlist_sha256)
    return errors


def check_drc(drc: dict, control: dict, summary: dict) -> list[str]:
    """Hold the two committed ``klt drc`` reports of the merged GDS to the
    record: the control is clean, and the run of record's violations are all
    N-well markers at the macro's left or right edge."""
    errors = []
    summary["drc"] = {
        "status": drc.get("status"),
        "violation_count": drc.get("violation_count"),
        "rule_counts": drc.get("rule_counts"),
        "control_status": control.get("status"),
        "control_violation_count": control.get("violation_count"),
    }
    if control.get("status") != "clean" or control.get("violation_count") != 0:
        errors.append(f"drc control: status {control.get('status')!r} with {control.get('violation_count')!r} "
                      f"violations, expected a clean run")
    violations = drc.get("violations")
    if drc.get("status") not in ("clean", "violations") or not isinstance(violations, list):
        return errors + [f"drc: status {drc.get('status')!r} is not a verdict with a violations list"]
    if drc.get("violation_count") != len(violations):
        errors.append(f"drc: violation_count {drc.get('violation_count')!r} but {len(violations)} violations listed")
    outline = summary.get("outline_um")
    if violations and outline is None:
        return errors + ["drc: violations cannot be located without the macro's placement"]
    scale = drc.get("dbu_um")
    elsewhere = []
    for violation in violations:
        box = violation.get("bbox") or {}
        try:
            left, bottom, right, top = (box[key] * scale for key in ("left", "bottom", "right", "top"))
        except (KeyError, TypeError):
            elsewhere.append(f"{violation.get('rule')} with no readable bbox")
            continue
        at_an_edge = any(left - DRC_EDGE_BAND_UM <= x <= right + DRC_EDGE_BAND_UM for x in (outline[0], outline[2]))
        beside_the_macro = bottom >= outline[1] and top <= outline[3]
        if not (str(violation.get("rule", "")).startswith(DRC_EDGE_RULE_PREFIX) and at_an_edge and beside_the_macro):
            elsewhere.append(f"{violation.get('rule')} at ({left:.3f}, {bottom:.3f}) .. ({right:.3f}, {top:.3f}) um")
    if elsewhere:
        errors.append(f"drc: {len(elsewhere)} violation(s) that are not N-well markers at the macro's left or right "
                      f"edge, e.g. {'; '.join(elsewhere[:3])}")
    return errors


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_record(record: dict, root: str, graded: dict | None = None,
                 artifacts: dict[str, tuple[str, str]] | None = None) -> list[str]:
    """Require the run's artifact hashes and match them to the checkout and
    to the (path, sha256) of the bytes actually read in ``artifacts``. Each
    DRC report in ``graded`` must have graded the merged GDS the record names."""
    if not isinstance(record, dict):
        return ["record: expected a JSON object"]
    errors = []
    merged = record.get("merged_gds_sha256", {})
    if not isinstance(merged, dict):
        errors.append("record: merged_gds_sha256 must be an object")
        merged = {}
    for key in ("place_and_route", "control"):
        digest = merged.get(key)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            errors.append(f"record: missing or invalid merged GDS sha256 for {key}")
    for key, report in sorted((graded or {}).items()):
        want = merged.get(key)
        got = ((report.get("provenance") or {}).get("input") or {}).get("content_hash")
        if not isinstance(want, str) or got != "sha256:" + want:
            errors.append(f"record: the {key} DRC report graded {got}, the run recorded merged GDS sha256 {want}")
    for section, required in RECORD_FILES.items():
        files = record.get(section, {})
        if not isinstance(files, dict):
            errors.append(f"record: {section} must be an object")
            continue
        for rel in required:
            if rel not in files:
                errors.append(f"record: missing required {section} entry for {rel}")
        for rel, expected in sorted(files.items()):
            path = os.path.join(root, rel)
            if not os.path.isfile(path):
                errors.append(f"record: {rel} is recorded but not in the checkout")
                continue
            got = sha256(path)
            if got != expected:
                errors.append(f"record: {rel} is sha256 {got}, the run recorded {expected} -- the route is stale, "
                              f"re-run views/route/run.sh")
            if artifacts is not None and rel in artifacts:
                actual, actual_hash = artifacts[rel]
                if actual_hash != expected and (actual != path or actual_hash != got):
                    errors.append(f"record: {rel} being graded from {actual} is sha256 {actual_hash}, "
                                  f"the run recorded {expected}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--def", dest="def_path", default=os.path.join(ROOT, DEF), help="the routed DEF")
    parser.add_argument("--lef", default=os.path.join(ROOT, LEF), help="the macro LEF abstract")
    parser.add_argument("--report", default=os.path.join(ROOT, REPORT),
                        help="the klt place-and-route report ('' to skip it)")
    parser.add_argument("--drc", default=os.path.join(ROOT, DRC),
                        help="klt drc report of the merged GDS ('' to skip both DRC reports)")
    parser.add_argument("--drc-control", default=os.path.join(ROOT, DRC_CONTROL),
                        help="klt drc report of the control run's merged GDS")
    parser.add_argument("--record", default=os.path.join(ROOT, RECORD), help="the run record ('' to skip it)")
    parser.add_argument("--instance", default=INSTANCE, help="the macro instance in the DEF")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON instead of text")
    args = parser.parse_args()

    artifacts: dict[str, tuple[str, str]] = {}

    def read_artifact(rel: str, path: str) -> str:
        with open(path, "rb") as handle:
            data = handle.read()
        artifacts[rel] = (path, hashlib.sha256(data).hexdigest())
        return data.decode("utf-8")

    signal_pins = [name for name in check_macro_pins.expected() if name not in SUPPLY_PINS]
    try:
        macro = read_lef_pins(read_artifact(LEF, args.lef))
        design = parse_def(read_artifact(DEF, args.def_path))
        errors, summary = check(design, macro, instance=args.instance, signal_pins=signal_pins)
        graded = {}
        if args.drc:
            graded["place_and_route"] = json.loads(read_artifact(DRC, args.drc))
            graded["control"] = json.loads(read_artifact(DRC_CONTROL, args.drc_control))
            errors += check_drc(graded["place_and_route"], graded["control"], summary)
        if args.report:
            report = json.loads(read_artifact(REPORT, args.report))
        netlist_sha256 = None
        if args.record:
            with open(args.record, encoding="utf-8") as handle:
                record = json.load(handle)
            errors += check_record(record, ROOT, graded, artifacts)
            inputs = record.get("inputs") if isinstance(record, dict) else None
            if isinstance(inputs, dict) and isinstance(inputs.get(WRAPPER), str):
                netlist_sha256 = inputs[WRAPPER]
        if args.report:
            errors += check_report(report, design, summary, instance=args.instance,
                                   netlist_sha256=netlist_sha256)
            summary["report"] = {
                "status": report.get("status"),
                "stage_reached": report.get("stage_reached"),
                "route_drc_violation_count": report.get("route_drc_violation_count"),
                "antenna_violation_count": report.get("antenna_violation_count"),
                "unrouted_net_count": ((report.get("congestion") or {}).get("completeness") or {}).get("unrouted_net_count"),
            }
    except (OSError, RouteCheckError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"FAIL: {exc}")
        return 1

    if args.json:
        print(json.dumps({"errors": errors, **summary}, indent=2))
        return 1 if errors else 0
    for error in errors:
        print("FAIL: " + error)
    inside = summary["signal_routing_inside_macro_outline"]
    if inside is not None:
        print(f"{summary['signal_pins_on_a_routed_net']} of {summary['signal_pins']} signal pins on a routed net that "
              f"reaches the pin ({summary['signal_pin_access']})")
        print(f"supply-strap landings: {summary['supply_strap_landings']}")
        print(f"signal routing inside the macro outline (measured, not graded): wire um by layer "
              f"{inside['wire_um_by_layer']}, vias {inside['vias_by_name']}, {inside['nets']} net(s), "
              f"extent in the macro's frame {inside['extent_in_macro_frame_um']}")
    if "report" in summary:
        print(f"report: {summary['report']}")
    if "drc" in summary:
        print(f"klt drc of the merged GDS: {summary['drc']}")
    if errors:
        return 1
    print(f"PASS: {os.path.relpath(args.def_path, ROOT)} routes all {summary['signal_pins']} signal pins of "
          f"{summary['macro']} and lands the grid on {len(summary['supply_strap_landings'])} supply straps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
