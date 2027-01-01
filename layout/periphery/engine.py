"""Shared layout engine for the periphery generators (issue #505).

Everything the column path (#205), the row decoder strip (#204) and the
control block / column decoder (#246) draw with used to live inside
``layout/periphery/column/generate.py`` and be reached from the other two by
monkey-patching that module's globals (``NCOLS``, ``SLICE_W``) before each
build -- an order-dependent hazard the moment two generators share one
process. It lives here once now, unchanged in behaviour:

* the layer / geometry constants of the 0.65 um routing grid,
* the SPICE subckt parser and device-map loader (``parse_spice`` /
  ``load_devices``),
* the 3-layer grid A* ``Router`` -- whose A* bound is the per-column
  ``bisect`` Manhattan minimum (the fast bound #299 introduced as
  ``FastRouter``; the naive min-scan version computed the same value and is
  gone),
* ``Ctx`` (shapes + labels + router) and the strip placer
  (``Strip`` / ``layout_strip``: chains of single-finger devices between two
  supply rails),
* the route / emit / GDS helpers (``add_bottom_pin``, ``route``,
  ``route_with_bumps``, ``emit_routes``, ``to_cell``) and the ``dff`` chain table
  (``dff_chains``),
* the supply rail body every generator draws (``draw_rail``),
* the per-strip rail / implant / strap helpers the row generator
  contributed (``Plan`` / ``layout_cells`` / ``draw_plan`` / ``add_strap``).

What each generator passes in instead of mutating globals: the grid width
``ncols`` (``Router`` / ``Ctx`` take it explicitly; ``layout_strip`` reads it
from ``ctx.router``). The column defaults (``SLICE_W``, ``NCOLS``, ``X0``)
remain module constants here because ``X0`` -- the x of grid column 0 --
is shared by every generator's grid, whatever its width.

No geometry, routing order, tie-breaking or A* heuristic value differs from
the pre-extraction engine: the committed GDS files regenerate byte-for-byte
(``layout/verify.sh`` step 1). See ``layout/periphery/column/generate.py``'s
docstring ("Grid") for the spacing argument behind ``G = 0.65 um``.
"""

from __future__ import annotations

import bisect
import heapq
import itertools
import math
import os
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache

import klayout.db as kdb

from layout.common import (
    ARRAY_LAYER_NAMES,
    L_METAL3,
    L_VIA2,
    ROOT,
    load_module,
    nm,
    register_layer,
)

bitcell = load_module("_sram_bitcell_generate", "layout/bitcell/generate.py")
NETLIST_DIR = os.path.join(ROOT, "design", "netlist")

# ---------------------------------------------------------------------------
# Layers (GDS layer/datatype) -- the bitcell's, plus Via2/Metal3 (as the
# array). The Via2/Metal3 numbers and names are shared with the array
# generator through layout.common (issue #475); the name table below covers
# every layer this periphery draws on.
# ---------------------------------------------------------------------------
L_NWELL, L_COMP, L_POLY2 = bitcell.L_NWELL, bitcell.L_COMP, bitcell.L_POLY2
L_PPLUS, L_NPLUS, L_CONTACT = bitcell.L_PPLUS, bitcell.L_NPLUS, bitcell.L_CONTACT
L_METAL1, L_VIA1, L_METAL2 = bitcell.L_METAL1, bitcell.L_VIA1, bitcell.L_METAL2
L_METAL1_LBL, L_METAL2_LBL = bitcell.L_METAL1_LBL, bitcell.L_METAL2_LBL
_LAYER_NAMES = {**bitcell._LAYER_NAMES, **ARRAY_LAYER_NAMES}
METAL = (L_METAL1, L_METAL2, L_METAL3)

# ---------------------------------------------------------------------------
# Geometry constants (um). Rule ids are gf180mcu DRM ids; "curated" = klt's
# bundled deck, "native" = the PDK's own deck under libs.tech/klayout.
# ---------------------------------------------------------------------------
SLICE_W = round(4 * bitcell.W_CELL, 3)  # 17.84: one I/O = four bitcell columns
G = 0.65  # routing grid pitch (see the column generator's docstring, "Grid")
NCOLS = 26
X0 = round(0.5 * (SLICE_W - (NCOLS - 1) * G), 3)  # x of column 0 (0.795)

CO = bitcell.CO_SIZE  # 0.22   CO.1
HCO = 0.5 * CO
PAD = 0.38  # Poly2 / Metal1 pad around one contact (CO.3 + margin, CO.6a)
HPAD = 0.5 * PAD
COMP_HALF = 0.18  # half-width of COMP around a contact column: CO.4 = 0.07 exactly

WIRE = 0.35  # Metal1/2/3 wire width: >= 0.341, so the "narrow line" EOL rules
HWIRE = 0.5 * WIRE  # (V1.3c/V1.4b/CO.6a, < 0.34 um) never apply
VIA_SZ = bitcell.V1_SIZE  # 0.26   V1.1 / V2.1
HVIA = 0.5 * VIA_SZ
L_GATE = bitcell.L_GATE  # 0.28
HGATE = 0.5 * L_GATE
L_LONG = 0.6  # the long-channel delay inverter (``inv_dly``, issue #246)


def hgate(dev) -> float:
    """Half the drawn poly width of ``dev``: its channel length."""
    return 0.5 * dev.l
POLY_EXT = 0.24  # PL.4 (0.22) + 0.02: poly past COMP
POLY_PAD_COMP = 0.10  # PL.5a_LV: field poly pad to COMP
IMP_ENC_GATE = bitcell.IMP_ENC_GATE  # 0.23 NP.5a / PP.5a
IMP_ENC_COMP = bitcell.IMP_ENC_COMP  # 0.16 NP.5b / PP.5b
NW_ENC_PCOMP = bitcell.NW_ENC_PCOMP  # 0.45, DF.4c_LV (0.43) + 0.02
NW_ENC_NCOMP = bitcell.NW_ENC_NCOMP  # 0.20, DF.4d_LV (0.12) + 0.08
RAIL_H = 0.40  # Metal1 supply rail (>= 0.34, contact enclosure 0.09)
M1_SPACE = 0.23  # M1.2a
M1_WIDE_SPACE = 0.30  # M1.2b / M2.2b / M3.2b: shape with an edge >= 10 um
STUB_W = bitcell.M1_STRIPE_W  # 0.30: bit-line stub == array stripe width
SUPPLY = {"N": "VSS", "P": "VDD"}


def X(c: float) -> float:
    return round(X0 + G * c, 3)


def Y(j: float) -> float:
    return round(G * j, 3)


# ---------------------------------------------------------------------------
# Netlist reader (SPICE subckts -> name-keyed transistor map)
# ---------------------------------------------------------------------------
@dataclass
class Dev:
    name: str
    w: float
    l: float
    d: str
    g: str
    s: str


@dataclass
class Subckt:
    ports: list
    mos: list = field(default_factory=list)  # (name, d, g, s, w, l)
    insts: list = field(default_factory=list)  # (name, nets, subckt)


def _logical_lines(path: str) -> Iterator[str]:
    """Yield ``path``'s SPICE logical lines, holding only the pending one.
    Blank and ``*`` lines are dropped without ending a ``+`` continuation."""
    pending: str | None = None
    with open(path) as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("*"):
                continue
            if line.startswith("+") and pending is not None:
                pending += " " + line[1:].strip()
            else:
                if pending is not None:
                    yield pending
                pending = line.strip()
    if pending is not None:
        yield pending


def parse_spice(path: str) -> dict[str, Subckt]:
    subs: dict[str, Subckt] = {}
    cur: Subckt | None = None
    for line in _logical_lines(path):
        low = line.lower()
        if low.startswith(".subckt"):
            tok = line.split()
            cur = Subckt(ports=tok[2:])
            subs[tok[1]] = cur
        elif low.startswith(".ends"):
            cur = None
        elif cur is not None and line[0] in "Xx":
            # Bulk and model are required syntax. Strip chains determine row polarity.
            m = re.match(
                r"X(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+\S+\s+(?:nfet_03v3|pfet_03v3)\s+(.*)$",
                line,
            )
            if m:
                name, d, g, s, params = m.groups()
                w = float(re.search(r"\bW=([0-9.]+)u", params).group(1))
                l = float(re.search(r"\bL=([0-9.]+)u", params).group(1))
                cur.mos.append((name, d, g, s, w, l))
            else:
                tok = line.split()
                cur.insts.append((tok[0][1:], tok[1:-1], tok[-1]))
    return subs


def load_devices(top: str) -> dict[str, Dev]:
    """Flatten ``design/netlist/<top>.spice`` below subckt ``top``, keyed by
    hierarchical device name in netlist walk order."""
    subs = parse_spice(os.path.join(NETLIST_DIR, f"{top}.spice"))
    devs: dict[str, Dev] = {}

    def walk(name: str, path: str, netmap: dict[str, str]) -> None:
        sub = subs[name]

        def net(n: str) -> str:
            if n in netmap:
                return netmap[n]
            return f"{path}{n}" if path else n

        for (dn, d, g, s, w, l) in sub.mos:
            name = f"{path}{dn}"
            devs[name] = Dev(name=name, w=w, l=l, d=net(d), g=net(g), s=net(s))
        for (iname, nets, sname) in sub.insts:
            child = subs[sname]
            assert len(nets) == len(child.ports), (iname, sname)
            walk(sname, f"{path}{iname}.", {p: net(n) for p, n in zip(child.ports, nets)})

    top_map = {p: p for p in subs[top].ports}
    walk(top, "", top_map)
    return devs


# ---------------------------------------------------------------------------
# Maze router
# ---------------------------------------------------------------------------
M1, M2, M3 = 0, 1, 2
_STEP = {  # (layer, horizontal?) -> cost
    (M1, True): 1.0, (M1, False): 1.7,
    (M2, True): 2.4, (M2, False): 1.0,
    (M3, True): 1.0, (M3, False): 2.4,
}
VIA_COST = 5.0
LAYER_HALF = (HPAD, HWIRE, HWIRE)  # conservative node half-extent per layer
ROUTE_TRIES = 40


def _gap(a, b) -> float:
    dx = max(0.0, max(a[0] - b[2], b[0] - a[2]))
    dy = max(0.0, max(a[1] - b[3], b[1] - a[3]))
    return math.hypot(dx, dy)


def _record_obstacle(index: dict[tuple, str | None], key: tuple, net: str) -> None:
    """Keep the sole nearby net, or None once distinct nets share the key."""
    if index.setdefault(key, net) != net:
        index[key] = None


class Router:
    def __init__(self, row_lo: int, row_hi: int, ncols: int):
        self.rlo, self.rhi = row_lo, row_hi
        self.ncols = ncols
        self.near: dict[tuple, str | None] = {}  # node -> sole nearby net or None
        self.enear: dict[tuple, str | None] = {}  # edge -> sole nearby net or None
        self.noviablock: set[tuple] = set()  # (c, r) where Via1 is forbidden
        self.owner: dict[tuple, str] = {}
        self.terms: dict[str, list[frozenset]] = defaultdict(list)
        self.routes: dict[str, tuple[set, set]] = {}
        self.via1: set[tuple] = set()
        self.via2: set[tuple] = set()

    # -- obstacles -----------------------------------------------------
    def add_obstacle(self, layer: int, rect, net: str, spacing: float) -> None:
        hp = LAYER_HALF[layer]
        x0, y0, x1, y1 = rect
        # A wire extends one pitch right or up from its anchor. Include that
        # reach when looking for anchors left of or below the rectangle.
        lower_margin = spacing + max(hp, G + HWIRE)
        upper_margin = spacing + max(hp, HWIRE)
        c_lo = math.floor((x0 - lower_margin - X0) / G)
        c_hi = math.ceil((x1 + upper_margin - X0) / G)
        r_lo = math.floor((y0 - lower_margin) / G)
        r_hi = math.ceil((y1 + upper_margin) / G)
        for c in range(max(0, c_lo), min(self.ncols - 1, c_hi) + 1):
            for r in range(max(self.rlo, r_lo), min(self.rhi, r_hi) + 1):
                node = (layer, c, r)
                cx, cy = X(c), Y(r)
                if _gap((cx - hp, cy - hp, cx + hp, cy + hp), rect) < spacing - 1e-9:
                    _record_obstacle(self.near, node, net)
                for key, box in (
                    ((layer, c, r, "h"), (cx - HWIRE, cy - HWIRE, X(c + 1) + HWIRE, cy + HWIRE)),
                    ((layer, c, r, "v"), (cx - HWIRE, cy - HWIRE, cx + HWIRE, Y(r + 1) + HWIRE)),
                ):
                    if _gap(box, rect) < spacing - 1e-9:
                        _record_obstacle(self.enear, key, net)

    # -- node / edge legality ------------------------------------------
    def node_ok(self, node, net) -> bool:
        _, c, r = node
        if c < 0 or c >= self.ncols or r < self.rlo or r > self.rhi:
            return False
        if self.near.get(node, net) != net:
            return False
        o = self.owner.get(node)
        return o is None or o == net

    def edge_ok(self, a, b, net) -> bool:
        (l, c, r), (_, c2, r2) = a, b
        key = (l, min(c, c2), min(r, r2), "h" if r == r2 else "v")
        return self.enear.get(key, net) == net

    # -- search --------------------------------------------------------
    def _heuristic(self, targets):
        """A* bound: ``h(c, r)`` = minimum Manhattan distance to any target.

        Targets are bucketed per column with their rows sorted, so each new
        coordinate needs at most one ``bisect`` per column (#299). All layers
        share the cached distance at that coordinate for this search.
        """
        bycol: dict[int, list[int]] = {}
        for (_, c, r) in targets:
            bycol.setdefault(c, []).append(r)
        for rows in bycol.values():
            rows.sort()
        cols = sorted(bycol)

        @cache
        def h(c: int, r: int) -> int:
            best = 1 << 30
            for tc in cols:
                dc = abs(c - tc)
                if dc >= best:
                    continue
                rows = bycol[tc]
                i = bisect.bisect_left(rows, r)
                dr = 1 << 30
                if i < len(rows):
                    dr = rows[i] - r
                if i > 0:
                    dr = min(dr, r - rows[i - 1])
                best = min(best, dc + dr)
            return best

        return h

    def _search(self, net, sources, targets):
        heap: list = []
        counter = itertools.count()
        dist: dict[tuple, float] = {}
        prev: dict[tuple, tuple] = {}
        h = self._heuristic(targets)

        def relax(parent, neighbor, via_flag, distance):
            state = (neighbor, via_flag)
            if distance < dist.get(state, 1e18) - 1e-12:
                dist[state] = distance
                prev[state] = parent
                priority = distance + h(neighbor[1], neighbor[2])
                heapq.heappush(heap, (priority, next(counter), distance, state))

        for s in sorted(sources):
            st = (s, 0)
            dist[st] = 0.0
            heap.append((h(s[1], s[2]), next(counter), 0.0, st))
        heapq.heapify(heap)
        while heap:
            _, _, g, st = heapq.heappop(heap)
            if g > dist.get(st, 1e18) + 1e-12:
                continue
            node, vflag = st
            if node in targets:
                path = [node]
                cur = st
                while cur in prev:
                    cur = prev[cur]
                    path.append(cur[0])
                path.reverse()
                return path
            l, c, r = node
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (l, c + dc, r + dr)
                if self.node_ok(nb, net) and self.edge_ok(node, nb, net):
                    relax(st, nb, 0, g + _STEP[(l, dr == 0)])
            if not vflag:
                for dl in (1, -1):
                    nl = l + dl
                    if nl < 0 or nl > 2:
                        continue
                    lo = min(l, nl)
                    if lo == M1 and (c, r) in self.noviablock:
                        continue
                    if lo == M1 and (c, r) in self.via2:
                        continue
                    if lo == M2 and (c, r) in self.via1:
                        continue
                    nb = (nl, c, r)
                    if self.node_ok(nb, net):
                        relax(st, nb, 1, g + VIA_COST)
        return None

    def _commit(self, net, path, tree, edges):
        for a, b in itertools.pairwise(path):
            if a[0] != b[0]:
                (self.via1 if min(a[0], b[0]) == M1 else self.via2).add((a[1], a[2]))
            else:
                edges.add((a, b) if a <= b else (b, a))
        for n in path:
            tree.add(n)
            self.owner[n] = net

    def route_net(self, net) -> bool:
        terms = self.terms[net]
        edges: set = set()
        tree = set(terms[0])
        for n in tree:
            self.owner[n] = net
        remaining = terms[1:]
        while remaining:
            targets = set().union(*remaining)
            path = self._search(net, tree, targets)
            if path is None:
                # release the partial route; terminals stay owned
                for n in tree.difference(*terms):
                    del self.owner[n]
                return False
            self._commit(net, path, tree, edges)
            hit = path[-1]
            keep = []
            for t in remaining:
                if hit in t:
                    for n in t:
                        self.owner[n] = net
                    tree |= t
                else:
                    keep.append(t)
            remaining = keep
        self.routes[net] = (tree, edges)
        return True

    def reset_routes(self) -> None:
        self.owner.clear()
        self.routes.clear()
        self.via1.clear()
        self.via2.clear()
        for net, ts in self.terms.items():
            if len(ts) >= 1:
                for t in ts:
                    for n in t:
                        self.owner[n] = net

    def route_all(self, nets: list[str]) -> list[str]:
        """Route ``nets``; on failure re-order (failed first) and retry."""
        order = list(nets)
        failed: list[str] = []
        for _ in range(ROUTE_TRIES):
            self.reset_routes()
            failed = []
            for net in order:
                if not self.route_net(net):
                    failed.append(net)
            if not failed:
                return []
            order = failed + [n for n in order if n not in failed]
        return failed


# ---------------------------------------------------------------------------
# Layout context
# ---------------------------------------------------------------------------
class Ctx:
    def __init__(self, row_lo: int, row_hi: int, ncols: int):
        self.shapes: dict[tuple, list] = defaultdict(list)
        self.labels: list = []
        self.router = Router(row_lo, row_hi, ncols)
        self.rails: dict[int, str] = {}
        self.rows: list = []  # (kind, side, ymin, ymax, rail_y) COMP extents of device rows

    def box(self, layer, x0, y0, x1, y1) -> None:
        self.shapes[layer].append((round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)))

    def metal1(self, rect, net, spacing=M1_SPACE) -> None:
        self.box(L_METAL1, *rect)
        self.router.add_obstacle(M1, rect, net, spacing)

    def term(self, net: str, nodes) -> None:
        self.router.terms[net].append(frozenset(nodes))


# ---------------------------------------------------------------------------
# Strips
# ---------------------------------------------------------------------------
@dataclass
class Strip:
    name: str
    a_kind: str  # kind of the bottom row: 'N' (VSS below) or 'P' (VDD below)
    chains: dict  # kind -> list[(start_col, [device names])]
    chan: int = 3  # free rows between the rows' gate pads
    bottom_rail: bool = True
    strap: bool = False  # join consecutive same-net gates of a chain with poly


@dataclass
class Placed:
    dev: Dev
    cl: int
    cg: int
    cr: int
    nl: str
    nr: str


def n_contacts(w: float) -> int:
    return int(math.floor((w - PAD + 1e-9) / G)) + 1


def relpad(w: float) -> int:
    """Rows from a row's rail-side contact row to its gate-pad row.

    The pad centre must clear the COMP edge by POLY_PAD_COMP (PL.5a_LV) plus
    half a pad; with the first contact 0.19 inside the COMP edge that is
    ``(w + POLY_PAD_COMP)`` above the contact row.
    """
    return int(math.ceil((w + POLY_PAD_COMP) / G - 1e-9))


def place_chain(devs: list[Dev], c0: int, hint: str | None = None) -> list[Placed]:
    out: list[Placed] = []
    prev_right = None
    for i, dev in enumerate(devs):
        ends = (dev.d, dev.s)
        if i == 0:
            if hint is not None:
                assert hint in ends, f"{dev.name}: hint {hint!r} not in {ends}"
                left = hint
                right = ends[1] if ends[0] == hint else ends[0]
            elif len(devs) > 1:
                nxt = (devs[1].d, devs[1].s)
                if ends[1] in nxt:
                    left, right = ends[0], ends[1]
                elif ends[0] in nxt:
                    left, right = ends[1], ends[0]
                else:
                    raise ValueError(f"{dev.name}: no net shared with {devs[1].name}")
            else:
                left, right = ends
        else:
            if prev_right not in ends:
                raise ValueError(f"{dev.name}: {prev_right!r} is not one of {ends}")
            left = prev_right
            right = ends[1] if ends[0] == left else ends[0]
        out.append(Placed(dev, c0 + 2 * i, c0 + 2 * i + 1, c0 + 2 * i + 2, left, right))
        prev_right = right
    return out


def strip_rows(wa: float | None, wb: float | None, chan: int, jrb: int, jfloor: int = 1,
               bottom_rail: bool = True) -> tuple[int, int, int, int]:
    """Grid rows ``(ja0, jb0, common_pad, jrt)`` of a strip on bottom rail row ``jrb``.

    ``wa`` / ``wb`` are the widest device of the bottom / top device row (None:
    empty row). ``ja0`` / ``jb0`` are the rows' rail-side contact rows,
    ``common_pad`` the poly pad row for gates common to both rows, and ``jrt``
    the top rail row.
    """
    ja0 = jrb + 2 if bottom_rail else jfloor + 1
    max_a_pad = jfloor if wa is None else ja0 + relpad(wa)
    max_rel_b = 0 if wb is None else relpad(wb)
    jb0 = max_a_pad + 1 + chan + max_rel_b
    if wa is not None and wb is not None:
        jb0 = max(jb0, ja0 + int(math.ceil((0.9 + wa + wb - 0.38) / G - 1e-9)))
    elif wb is not None and bottom_rail:
        jb0 = max(jb0, jrb + int(math.ceil((0.88 + wb) / G - 1e-9)))
    # one poly pad row for every common gate of the strip: midway between the
    # highest side-A pad and the lowest side-B pad (used only with both sides)
    common_pad = (max_a_pad + jb0 - max_rel_b) // 2
    return ja0, jb0, common_pad, jb0 + 2


def layout_strip(ctx: Ctx, strip: Strip, devmap: dict[str, Dev], jrb: int, jfloor: int = 1) -> int:
    """Draw one strip whose bottom rail row is ``jrb``; return its top rail row."""
    kind_a = strip.a_kind
    kind_b = "P" if kind_a == "N" else "N"
    def _chain(c0, names):
        hint = None
        if "@" in names[0]:
            names = list(names)
            names[0], hint = names[0].split("@")
        return place_chain([devmap[n] for n in names], c0, hint)

    placed = {k: [_chain(c0, names) for (c0, names) in strip.chains.get(k, [])] for k in ("N", "P")}
    # chain overlap check
    for k, chs in placed.items():
        used: set[int] = set()
        for ch in chs:
            cols = set(range(ch[0].cl, ch[-1].cr + 1))
            assert not (cols & used), f"{strip.name}: overlapping {k} chains"
            used |= cols
            assert ch[-1].cr < ctx.router.ncols, f"{strip.name}: chain runs past column {ctx.router.ncols - 1}"
    # widest device of each row (None: empty row); relpad is monotone in width
    wa, wb = (
        max((p.dev.w for ch in placed[k] for p in ch), default=None)
        for k in (kind_a, kind_b)
    )

    ja0, jb0, common_pad, jrt = strip_rows(wa, wb, strip.chan, jrb, jfloor, strip.bottom_rail)
    if strip.bottom_rail:
        ctx.rails[jrb] = SUPPLY[kind_a]
    ctx.rails[jrt] = SUPPLY[kind_b]

    # All devices on a side share the rail-facing COMP edge.
    a_ymin = Y(ja0) - 0.19
    b_ymax = Y(jb0) + 0.19
    if wa is not None:
        ctx.rows.append((kind_a, "A", round(a_ymin, 3), round(a_ymin + wa, 3), Y(jrb)))
    if wb is not None:
        ctx.rows.append((kind_b, "B", round(b_ymax - wb, 3), round(b_ymax, 3), Y(jrt)))

    by_col: dict[int, dict] = defaultdict(dict)
    for side, kind, j0, chains in (("A", kind_a, ja0, placed[kind_a]), ("B", kind_b, jb0, placed[kind_b])):
        sup = SUPPLY[kind]
        rail_row = jrb if side == "A" else jrt
        for ch in chains:
            # contact columns
            cols: dict[int, dict] = {}
            for p in ch:
                n = n_contacts(p.dev.w)
                for col, net in ((p.cl, p.nl), (p.cr, p.nr)):
                    e = cols.setdefault(col, {"net": net, "n": 0})
                    assert e["net"] == net
                    e["n"] = max(e["n"], n)
            for p in ch:
                w = p.dev.w
                assert min(abs(p.dev.l - L_GATE), abs(p.dev.l - L_LONG)) < 1e-9, \
                    f"{p.dev.name}: L != {L_GATE} / {L_LONG}"
                if side == "A":
                    yb, yt = a_ymin, a_ymin + w
                else:
                    yb, yt = b_ymax - w, b_ymax
                ctx.box(L_COMP, X(p.cl) - COMP_HALF, yb, X(p.cr) + COMP_HALF, yt)
                pr = relpad(w)
                pad = j0 + pr if side == "A" else j0 - pr
                by_col[p.cg][side] = (p, round(yb, 3), round(yt, 3), pad)
            for col, e in cols.items():
                net, nrows = e["net"], e["n"]
                step = 1 if side == "A" else -1
                rows = range(j0, j0 + step * nrows, step)  # rail side first
                if not rows:
                    raise ValueError(f"{strip.name}: no contact row fits column {col} ({net})")
                for r in rows:
                    ctx.box(L_CONTACT, X(col) - HCO, Y(r) - HCO, X(col) + HCO, Y(r) + HCO)
                    ctx.router.noviablock.add((col, r))
                lo, hi = (rows[0], rows[-1]) if side == "A" else (rows[-1], rows[0])
                if net in ("VDD", "VSS"):
                    assert net == sup, f"{net} contact in a {kind} row (strip {strip.name})"
                    if side == "A":
                        lo = rail_row
                    else:
                        hi = rail_row
                rect = (X(col) - HPAD, Y(lo) - HPAD, X(col) + HPAD, Y(hi) + HPAD)
                ctx.metal1(rect, net, M1_SPACE)
                if net not in ("VDD", "VSS"):
                    ctx.term(net, [(M1, col, r) for r in range(lo, hi + 1)])

    # ---- gates -----------------------------------------------------
    def gate_pad(col: int, jg: int, net: str) -> None:
        xg, yg = X(col), Y(jg)
        ctx.box(L_POLY2, xg - HPAD, yg - HPAD, xg + HPAD, yg + HPAD)
        ctx.box(L_CONTACT, xg - HCO, yg - HCO, xg + HCO, yg + HCO)
        ctx.metal1((xg - HPAD, yg - HPAD, xg + HPAD, yg + HPAD), net)
        ctx.router.noviablock.add((col, jg))
        ctx.term(net, [(M1, col, jg)])

    def gate_extension(side: str, p, yb: float, yt: float, pad: int) -> None:
        """Poly2 of one gate: from past its COMP onto pad row ``pad``."""
        xg, hg = X(p.cg), hgate(p.dev)
        if side == "A":
            ctx.box(L_POLY2, xg - hg, yb - POLY_EXT, xg + hg, Y(pad) + HGATE)
        else:
            ctx.box(L_POLY2, xg - hg, Y(pad) - HGATE, xg + hg, yt + POLY_EXT)

    if strip.strap:
        for kind in ("N", "P"):
            side = "A" if kind == kind_a else "B"
            for ch in placed[kind]:
                for net, run in itertools.groupby(ch, key=lambda p: p.dev.g):
                    # popped: strapped gates are skipped by the column loop below
                    grp = [by_col[p.cg].pop(side) for p in run]
                    pads = [pad for *_, pad in grp]
                    pad = max(pads) if side == "A" else min(pads)
                    for p, yb, yt, _ in grp:
                        gate_extension(side, p, yb, yt, pad)
                    ctx.box(L_POLY2, X(grp[0][0].cg) - HGATE, Y(pad) - HGATE,
                            X(grp[-1][0].cg) + HGATE, Y(pad) + HGATE)
                    gate_pad(grp[len(grp) // 2][0].cg, pad, net)
    for col, sides in sorted(by_col.items()):
        a = sides.get("A")
        b = sides.get("B")
        if a and b and a[0].dev.g == b[0].dev.g:
            pa, pb = a[3], b[3]
            assert pa <= common_pad <= pb, f"{strip.name}: no common-gate pad row for col {col}"
            xg = X(col)
            hg = hgate(a[0].dev)
            ctx.box(L_POLY2, xg - hg, a[1] - POLY_EXT, xg + hg, b[2] + POLY_EXT)
            gate_pad(col, common_pad, a[0].dev.g)
            continue
        for side, gate in (("A", a), ("B", b)):
            if gate:
                p, yb, yt, pad = gate
                gate_extension(side, p, yb, yt, pad)
                gate_pad(col, pad, p.dev.g)
    return jrt


# ---------------------------------------------------------------------------
# Ports: bottom pins
# ---------------------------------------------------------------------------
def add_bottom_pin(ctx: Ctx, net: str, col: int) -> None:
    end_row = 2
    x = X(col)
    rect = (x - HWIRE, 0.0, x + HWIRE, Y(end_row) + HWIRE)
    ctx.box(L_METAL2, *rect)
    ctx.router.add_obstacle(M2, rect, net, M1_WIDE_SPACE)
    ctx.term(net, [(M2, col, end_row)])
    ctx.labels.append((L_METAL2_LBL, net, x, 0.5 * Y(end_row)))


# ---------------------------------------------------------------------------
# Route + emit
# ---------------------------------------------------------------------------
def route(ctx: Ctx, label: str) -> None:
    r = ctx.router
    nets = [n for n, ts in r.terms.items() if len(ts) >= 2 and n not in ("VDD", "VSS")]

    def bbox_key(n):
        layers, cs, rs = zip(*itertools.chain.from_iterable(r.terms[n]))
        return (1 if M3 in layers else 0, (max(cs) - min(cs)) + (max(rs) - min(rs)), n)

    nets.sort(key=bbox_key)
    failed = r.route_all(nets)
    if failed:
        raise RuntimeError(f"{label}: unrouted nets: {failed}")


def route_with_bumps(build, label: str, max_bump: int):
    """Build and route at channel bump 0..``max_bump`` until one routes.

    ``build(bump)`` returns ``(ctx, extra)``. Returns ``(ctx, extra, bump)``
    for the first attempt that routes, logging each failed attempt to stderr;
    re-raises the last routing error if none does. Errors raised by ``build``
    itself are not retried. No geometry is emitted here.
    """
    last = None
    for bump in range(max_bump + 1):
        ctx, extra = build(bump)
        try:
            route(ctx, label)
        except RuntimeError as exc:
            last = exc
            print(f"  {label}: chan_bump={bump}: {exc}", file=sys.stderr)
            continue
        return ctx, extra, bump
    raise last


def emit_routes(ctx: Ctx) -> None:
    """Draw the routes of a fully routed context (``route`` returned).

    ``r.via1`` / ``r.via2`` then hold exactly the committed via coordinates. A
    partial attempt can leave reservations in them, but ``reset_routes`` clears
    both before each retry and ``route`` raises on exhaustion.
    """
    r = ctx.router
    for net in sorted(r.routes):
        nodes, edges = r.routes[net]
        for (l, c, rr) in nodes:
            x, y = X(c), Y(rr)
            if l == M1:
                half = HPAD if (c, rr) in r.via1 else HWIRE
            else:
                half = HWIRE
            ctx.box(METAL[l], x - half, y - half, x + half, y + half)
        for (l, c, rr), (_, c2, r2) in edges:
            x0, x1 = sorted((X(c), X(c2)))
            y0, y1 = sorted((Y(rr), Y(r2)))
            ctx.box(METAL[l], x0 - HWIRE, y0 - HWIRE, x1 + HWIRE, y1 + HWIRE)
    for layer, vias in ((L_VIA1, r.via1), (L_VIA2, r.via2)):
        for (c, rr) in vias:
            ctx.box(layer, X(c) - HVIA, Y(rr) - HVIA, X(c) + HVIA, Y(rr) + HVIA)


def to_cell(layout: kdb.Layout, name: str, ctx: Ctx) -> kdb.Cell:
    cell = layout.create_cell(name)
    handles: dict[tuple[int, int], kdb.Shapes] = {}

    def shapes(lp: tuple[int, int]) -> kdb.Shapes:
        if lp not in handles:
            handles[lp] = cell.shapes(register_layer(layout, lp, _LAYER_NAMES))
        return handles[lp]

    for lp in sorted(ctx.shapes):
        reg = kdb.Region()
        for (x0, y0, x1, y1) in ctx.shapes[lp]:
            reg.insert(kdb.Box(nm(x0), nm(y0), nm(x1), nm(y1)))
        reg.merge()
        shapes(lp).insert(reg)
    for lp, text, x, y in ctx.labels:
        shapes(lp).insert(kdb.Text(text, kdb.Trans(nm(x), nm(y))))
    return cell


# ---------------------------------------------------------------------------
# Shared chain table: the ``dff`` of the io slices and the control flops
# ---------------------------------------------------------------------------
def dff_chains(p: str) -> dict:
    def row(m):
        def n(inst, dev):
            return f"{p}.{inst}.{dev}"

        return [
            (0, [n("Xckb", m), n("Xckp", m)]),
            (5, [n("Xtm", m), n("Xtmf", m)]),
            (11, [n("Xmf", m), n("Xnm", m), n("Xts", m)]),
            (19, [n("Xns", m), n("Xsf", m), n("Xtsf", m)]),
        ]

    return {"N": row("MN"), "P": row("MP")}


# ---------------------------------------------------------------------------
# Per-strip rails, implants, wells (strips whose rails do not span the whole
# cell -- the row decoder strip and the control blocks)
# ---------------------------------------------------------------------------
EDGE = 0.4  # rail / implant overhang past the outermost column
WELL_EDGE = 0.55


class Plan:
    """Everything drawn per strip that is not a device: rails, implants, wells."""

    def __init__(self):
        self.rails: list = []  # (row, net, c_from, c_to)
        self.rows: list = []  # (kind, side, ymin, ymax, rail_y, xl, xr)

    def rail_rows(self, net: str, col: int) -> list[int]:
        """Rows of the ``net`` rails starting at column ``col``, in the order
        they were placed (the via rows of that column's supply strap)."""
        return [j for (j, n, c0, _) in self.rails if n == net and c0 == col]


def layout_cells(ctx, plan: Plan, devmap, strip, jrb, c_vss, c_vdd, c_end) -> int:
    """Run ``layout_strip`` for one strip and record the per-strip rails /
    implant extents (its own ``ctx.rails`` / ``ctx.rows`` are keyed by row
    alone, so they are taken out after each strip)."""
    ctx.rails, ctx.rows = {}, []
    jrt = layout_strip(ctx, strip, devmap, jrb)
    xl = X(min(c_vss, c_vdd)) - WELL_EDGE
    xr = X(c_end) + X0
    for j, net in ctx.rails.items():
        plan.rails.append((j, net, c_vss if net == "VSS" else c_vdd, c_end))
    for (kind, side, ymin, ymax, rail_y) in ctx.rows:
        plan.rows.append((kind, side, ymin, ymax, rail_y, xl, xr))
    return jrt


def draw_rail(
    ctx: Ctx, j: int, net: str, c0: int, c1: int, x0: float, x1: float, nwell_overhang: float
) -> None:
    """Draw the body of one supply rail on row ``j``: the Metal1 bar, its tie
    COMP stripe between grid columns ``c0`` and ``c1``, and the tie implant
    (plus, for VDD, the N-well reaching ``nwell_overhang`` past the rail's
    ``x0``/``x1``). Contacts, via exclusions, labels and straps are the
    caller's."""
    y = Y(j)
    ctx.metal1((x0, y - 0.5 * RAIL_H, x1, y + 0.5 * RAIL_H), net, M1_WIDE_SPACE)
    ctx.box(L_COMP, X(c0) - COMP_HALF, y - 0.19, X(c1) + COMP_HALF, y + 0.19)
    if net == "VSS":
        ctx.box(L_PPLUS, x0, y - 0.19 - IMP_ENC_COMP, x1, y + 0.19 + IMP_ENC_COMP)
    else:
        ctx.box(L_NPLUS, x0, y - 0.19 - IMP_ENC_COMP, x1, y + 0.19 + IMP_ENC_COMP)
        ctx.box(L_NWELL, x0 - nwell_overhang, y - 0.19 - NW_ENC_NCOMP, x1 + nwell_overhang,
                y + 0.19 + NW_ENC_NCOMP)


def draw_plan(ctx, plan: Plan) -> None:
    for (j, net, c0, c1) in plan.rails:
        y = Y(j)
        draw_rail(ctx, j, net, c0, c1, X(c0) - EDGE, X(c1) + EDGE, 0.05)
        for c in range(c0 + 1, c1 + 1, 2):
            ctx.box(L_CONTACT, X(c) - HCO, y - HCO, X(c) + HCO, y + HCO)
            ctx.router.noviablock.add((c, j))
        ctx.router.noviablock.add((c0, j))
    draw_rows(ctx, plan.rows)


def draw_rows(ctx: Ctx, rows) -> None:
    """Draw device-row implants and wells between each row's x bounds."""
    for (kind, side, ymin, ymax, rail_y, xl, xr) in rows:
        lp = L_NPLUS if kind == "N" else L_PPLUS
        ctx.box(lp, xl, ymin - IMP_ENC_GATE, xr, ymax + IMP_ENC_GATE)
        if kind == "P":
            y0 = ymin - NW_ENC_PCOMP
            y1 = ymax + NW_ENC_PCOMP
            if side == "A":
                y0 = min(y0, rail_y - 0.19 - NW_ENC_NCOMP)
            else:
                y1 = max(y1, rail_y + 0.19 + NW_ENC_NCOMP)
            ctx.box(L_NWELL, xl, y0, xr, y1)


def add_strap(
    ctx, net: str, c: int, rows: list[int], j_lo: int, j_hi: int, *, emit_label: bool = True
) -> None:
    """Vertical Metal2 strap on grid column ``c`` from row ``j_lo`` to ``j_hi``
    with a Via1 on every rail row in ``rows`` and an optional Metal2 net label."""
    x = X(c)
    rect = (x - HWIRE, Y(j_lo) - HWIRE, x + HWIRE, Y(j_hi) + HWIRE)
    ctx.box(L_METAL2, *rect)
    ctx.router.add_obstacle(M2, rect, net, M1_WIDE_SPACE)
    for j in rows:
        ctx.box(L_VIA1, x - HVIA, Y(j) - HVIA, x + HVIA, Y(j) + HVIA)
        ctx.router.noviablock.add((c, j))
    if emit_label:
        ctx.labels.append((L_METAL2_LBL, net, x, Y(j_lo) + 0.5 * RAIL_H))
