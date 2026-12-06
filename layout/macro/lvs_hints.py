#!/usr/bin/env python3
"""Derive the ``hints.same_nets`` pairs of the macro LVS from connectivity (issue #247).

The macro's top level is a graph of thousands of identical instances (8,192
bitcells, 64 row drivers, 32 column slices), and KLayout's comparer cannot tell
those nets apart by their neighbourhood: unhinted, it was still backtracking
after 100 minutes of CPU on this macro (klayout-tools#5310, #5322). So the
nets of the schematic's own top subcircuit are paired for it -- the 64
wordlines, 256 bit-lines, the control nets and the 109 pins -- and this script
says which layout net is which, from the netlists' structure and never from a
name lookup:

* Both netlists are read into one graph model. A net is a vertex; every
  transistor and every kept subcircuit instance is a vertex joined to the nets
  on its terminals (source and drain share one role: extraction cannot tell
  them apart). The layout side is the ``klt extract`` output. The reference is
  flattened except for the kept subcircuit (``--keep``, the bitcell stub), as
  ``options.flatten_reference``'s keep-list flattens it at compare time.
* Both graphs are then colour-refined together (1-WL): a vertex's new colour
  is its old colour plus the multiset of ``(role, neighbour colour)`` around
  it, repeated until no colour splits further. The only names used are the
  top-level pin names, which the layout labels and the schematic ports share.
* A colour that holds exactly one net on each side is a pair.

Only nets of the top subcircuit itself are emitted: the nets inside a
flattened instance are named by ``klt lvs`` when it flattens, so they cannot
be addressed from here. The periphery's internal nets are therefore left to
the comparer, which resolves them in seconds once the array's nets are pinned.

``klt lvs`` takes the pairs as hard assertions (``must_match``): it refuses a
pair the two nets' neighbourhoods contradict and reports ``mismatch``, so a
wrong or stale list cannot turn a broken layout into a match. The script also
refuses graphs that do not refine cleanly -- every net unique on both sides,
the two sides with the same colours -- because on this macro that is the
state the compare finishes in. A faulty layout never refines cleanly (a fault
changes the colours of every net connected to it), so its pairs are not
derived but carried over from the intact run with ``--port-to``: a pair moves
to the net of the other extraction that has the same endpoints, and a pin
whose layout net no longer has them keeps its own name. That last pair is
the one the comparer has to refuse.

    python3 layout/macro/lvs_hints.py LAYOUT.spice REFERENCE.spice \
        [--top sram_256x32] [--keep sram_bitcell_6t] \
        [--port-to OTHER-LAYOUT.spice] [--into REQUEST.json]

Prints ``{"same_nets": [[layout net, reference net], ...]}`` on stdout and one
summary line on stderr; with ``--into`` it instead writes the pairs into the
``klt lvs`` request document ``REQUEST.json`` (its ``hints.same_nets``) and
prints nothing on stdout. Exits 1 on an unsupported card, an unknown model, a
pin that does not pair with its own name, a graph that does not refine
cleanly, or a pair that cannot be carried over. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict


class Fail(Exception):
    pass


def tokenize(line: str) -> list[str]:
    """Whitespace-split a SPICE line outside quotes; a backslash escapes."""
    tokens: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in line:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif quote:
            if ch == quote:
                quote = None
            else:
                current.append(ch)
        elif ch in "'\"":
            quote = ch
        elif ch.isspace():
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if quote or escaped:
        raise Fail(f"unterminated quote or escape in: {line.strip()}")
    if current:
        tokens.append("".join(current))
    return tokens


def statements(text: str) -> list[list[str]]:
    """Continuation-joined, tokenized cards; comment lines dropped."""
    out: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.lstrip()
        if not stripped or stripped.startswith("*"):
            continue
        tokens = tokenize(stripped[1:] if stripped.startswith("+") else stripped.split(";", 1)[0])
        if stripped.startswith("+"):
            if not out:
                raise Fail(f"continuation line without a card: {line.strip()}")
            out[-1] += tokens
        elif tokens:
            out.append(tokens)
    return out


class Netlist:
    """The ``.subckt`` definitions of a SPICE netlist.

    ``subckts`` maps the upper-cased name to ``{"ports": [...], "body":
    [(letter, tokens), ...]}``; ports keep the netlist's own spelling.
    """

    def __init__(self, text: str, what: str) -> None:
        self.subckts: dict[str, dict] = {}
        stack: list[dict] = []
        for tokens in statements(text):
            head = tokens[0].upper()
            if head == ".SUBCKT":
                if len(tokens) < 2:
                    raise Fail(f"{what}: .subckt without a name")
                ports = []
                for token in tokens[2:]:
                    if "=" in token:
                        break
                    ports.append(token)
                sub = {"ports": ports, "body": []}
                self.subckts[tokens[1].upper()] = sub
                stack.append(sub)
            elif head == ".ENDS":
                if not stack:
                    raise Fail(f"{what}: .ends without .subckt")
                stack.pop()
            elif stack:
                stack[-1]["body"].append((tokens[0][0].upper(), tokens))
            elif head not in (".END", ".OPTION", ".OPTIONS", ".PARAM", ".GLOBAL", ".INCLUDE",
                              ".LIB"):
                raise Fail(f"{what}: {tokens[0]} outside every .subckt")
        if stack:
            raise Fail(f"{what}: unterminated .subckt")


class Graph:
    """Nets, then one vertex per transistor or kept instance.

    ``names`` is the net's or card's own name, the latter what a carried pair
    tracks a net by. ``top`` holds the upper-cased names of the nets the top
    subcircuit itself declares -- the only reference nets a hint can name.
    """

    def __init__(self) -> None:
        self.nets: list[str] = []
        self.kinds: list[str] = []
        self.names: list[str] = []
        self.edges: list[list[tuple[str, int]]] = []
        self.top: set[str] = set()
        self._net_index: dict[str, int] = {}
        self._nodes: list[tuple[str, str, list[tuple[str, int]]]] = []

    def net(self, name: str) -> int:
        key = name.upper()
        if key not in self._net_index:
            self._net_index[key] = len(self.nets)
            self.nets.append(name)
        return self._net_index[key]

    def node(self, kind: str, name: str, terminals: list[tuple[str, str]]) -> None:
        self._nodes.append((kind, name, [(role, self.net(net)) for role, net in terminals]))

    def finish(self, pins: list[str]) -> None:
        """Lay the vertices out: nets, their kinds from ``pins``, then the nodes."""
        # A pin nothing connects to is still a net (a cut stub's end).
        pin_nets = [self.net(pin) for pin in pins]
        self.kinds = ["net"] * len(self.nets)
        self.names = list(self.nets)
        self.edges = [[] for _ in self.nets]
        for pin, wire in zip(pins, pin_nets):
            self.kinds[wire] = "pin:" + pin.upper()
        for kind, name, terminals in self._nodes:
            vertex = len(self.kinds)
            self.kinds.append(kind)
            self.names.append(name)
            self.edges.append(terminals)
            for role, wire in terminals:
                self.edges[wire].append((role, vertex))

    def index(self, name: str) -> int:
        return self._net_index[name.upper()]

    def endpoints(self, net: int) -> frozenset:
        """What the net touches: its pin, and each device or instance terminal."""
        out = set()
        if self.kinds[net].startswith("pin:"):
            out.add(("port", self.kinds[net][4:]))
        for role, other in self.edges[net]:
            kind = "x" if self.kinds[other].startswith("cell:") else "m"
            out.add((kind, role, self.names[other]))
        return frozenset(out)


def flatten(graph: Graph, netlist: Netlist, subckt: str, keep: set[str], path: tuple[str, ...] = (),
            binding: dict[str, str] | None = None) -> None:
    """Add ``subckt``'s contents to ``graph``, flattening every subcircuit but ``keep``.

    ``binding`` maps a subcircuit's port names to the caller's net names; a net
    of the instance that is not a port belongs to the instance and is named by
    its instance path.
    """
    binding = binding or {}
    sub = netlist.subckts.get(subckt.upper())
    if sub is None:
        raise Fail(f"no .subckt {subckt} in the netlist")

    def resolve(name: str) -> str:
        """The caller-side name of ``name``: the bound port's net, else the instance's own."""
        bound = binding.get(name.upper())
        if bound is not None:
            return bound
        net = ".".join(path + (name,))
        if not path:
            graph.top.add(net.upper())
        return net

    def transistor(name: str, tokens: list[str]) -> None:
        model = tokens[5].lower() if len(tokens) > 5 else ""
        polarity = next((p for p in ("nfet", "pfet") if model.startswith(p)), "")
        if not polarity or len(tokens) < 5:
            raise Fail(f"{name}: not a MOSFET with four terminals (model {model!r})")
        graph.node(polarity, name, list(zip(("sd", "g", "sd", "b"), map(resolve, tokens[1:5]))))

    for letter, tokens in sub["body"]:
        name = tokens[0]
        if letter == "M":
            transistor(name, tokens)
        elif letter == "X":
            target = None
            for i in range(len(tokens) - 1, 1, -1):
                if "=" not in tokens[i] and tokens[i].upper() in netlist.subckts:
                    target = tokens[i]
                    nets = tokens[1:i]
                    ports = netlist.subckts[target.upper()]["ports"]
                    break
            if target is None:
                # A schematic may call the transistor model as a subcircuit
                # (``X.. d g s b pfet_03v3 L=.. ``); klt lvs turns the same
                # cards into devices under ``form: subckt-call``.
                transistor(name, tokens)
            elif len(nets) != len(ports):
                raise Fail(f"{name}: {len(nets)} nets on a call to {target}, which has "
                           f"{len(ports)} ports")
            elif target.upper() in keep:
                graph.node("cell:" + target.lower(), name,
                           [(p.lower(), resolve(n)) for p, n in zip(ports, nets)])
            else:
                flatten(graph, netlist, target, keep, path + (name,),
                        {p.upper(): resolve(n) for p, n in zip(ports, nets)})
        else:
            raise Fail(f"{name}: unsupported {letter} card")


def build(netlist: Netlist, top: str, keep: set[str]) -> Graph:
    graph = Graph()
    flatten(graph, netlist, top, keep)
    graph.finish(netlist.subckts[top.upper()]["ports"])
    for port in netlist.subckts[top.upper()]["ports"]:
        graph.top.add(port.upper())
    return graph


def load(path: str, top: str, keep: set[str]) -> Graph:
    with open(path, encoding="utf-8") as handle:
        return build(Netlist(handle.read(), path), top, keep)


def refine(graphs: list[Graph]) -> list[list[int]]:
    """1-WL colour refinement over both graphs together."""
    def assign(sigs: list[object]) -> list[int]:
        order: dict[object, int] = {}
        return [order.setdefault(sig, len(order)) for sig in sigs]

    colors = [assign([kind for graph in graphs for kind in graph.kinds])]
    offset = 0
    split = []
    for graph in graphs:
        split.append(colors[0][offset:offset + len(graph.kinds)])
        offset += len(graph.kinds)
    colors = split
    while True:
        # Both sides share one colour space, so every signature is numbered
        # in the same table.
        signatures = [
            (side[v], tuple(sorted((role, side[u]) for role, u in graph.edges[v])))
            for graph, side in zip(graphs, colors)
            for v in range(len(side))
        ]
        numbered = assign(signatures)
        if len(set(numbered)) == len({c for side in colors for c in side}):
            return colors
        colors, offset = [], 0
        for graph in graphs:
            colors.append(numbered[offset:offset + len(graph.kinds)])
            offset += len(graph.kinds)


def pairs(graphs: list[Graph], colors: list[list[int]]) -> tuple[list[list[str]], int, int]:
    """``([layout net, reference net], ...), ambiguous colours, nets not one-to-one``.

    A pair needs a colour holding exactly one net on each side, and its
    reference net has to be one of the top subcircuit's own. Only nets are
    counted: two parallel transistors are one colour on both sides and stop
    nothing, two nets on one side do.
    """
    by_color: dict[int, list[list[str]]] = defaultdict(lambda: [[], []])
    for side, (graph, color) in enumerate(zip(graphs, colors)):
        for net, kind in zip(graph.nets, color):
            by_color[kind][side].append(net)
    ambiguous = unpaired = 0
    out = []
    for kind, (layout, reference) in sorted(by_color.items()):
        if len(layout) == 1 and len(reference) == 1:
            if reference[0].upper() in graphs[1].top:
                out.append([layout[0], reference[0]])
        else:
            ambiguous += 1
            unpaired += len(layout) + len(reference)
    out.sort(key=lambda pair: (len(pair[0]), pair[0]))
    return out, ambiguous, unpaired


def port(found: list[list[str]], source: Graph, target: Graph) -> tuple[list[list[str]], int]:
    """Move ``found`` from the ``source`` extraction to ``target``'s net names.

    Returns the moved pairs and how many of them moved by pin name alone
    (their layout net no longer has the endpoints it had in ``source``).
    """
    seen: dict[frozenset, list[str]] = defaultdict(list)
    for net in range(len(target.nets)):
        seen[target.endpoints(net)].append(target.nets[net])
    by_endpoints = {ends: nets[0] for ends, nets in seen.items() if len(nets) == 1}
    pins = {net.upper(): net for net, kind in zip(target.nets, target.kinds)
            if kind.startswith("pin:")}
    moved = []
    by_name = 0
    for layout, reference in found:
        ends = source.endpoints(source.index(layout))
        if ends in by_endpoints:
            moved.append([by_endpoints[ends], reference])
        elif reference.upper() in pins:
            moved.append([pins[reference.upper()], reference])
            by_name += 1
        else:
            raise Fail(f"{reference}: no net of the other extraction has the endpoints of "
                       f"{layout}, and it is not a pin")
    if len({m[0].upper() for m in moved}) != len(moved):
        raise Fail("two pairs moved onto one net of the other extraction")
    return moved, by_name


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("layout", help="the klt extract output (bitcells abstracted)")
    ap.add_argument("reference", help="the schematic netlist, leaf as a pin-only stub")
    ap.add_argument("--top", default="sram_256x32")
    ap.add_argument("--keep", action="append", default=[], help="subcircuit kept hierarchical "
                    "on both sides (repeatable; default sram_bitcell_6t)")
    ap.add_argument("--port-to", metavar="SPICE", help="address the pairs to this other "
                    "extraction of the layout instead")
    ap.add_argument("--into", metavar="REQUEST", help="write the pairs into this klt lvs request")
    args = ap.parse_args()
    keep = {k.upper() for k in (args.keep or ["sram_bitcell_6t"])}
    try:
        layout = load(args.layout, args.top, keep)
        reference = load(args.reference, args.top, keep)
        graphs = [layout, reference]
        found, ambiguous, unpaired = pairs(graphs, refine(graphs))
        if ambiguous or unpaired:
            raise Fail(f"{ambiguous} ambiguous colour(s), {unpaired} net(s) not one-to-one -- "
                       "the two netlists do not refine to the same graph")
        by_layout = {pair[0].upper(): pair[1] for pair in found}
        pins = [n for n, kind in zip(layout.nets, layout.kinds) if kind.startswith("pin:")]
        if len(pins) != len({n.upper() for n in pins}):
            raise Fail("a top-level pin is declared twice")
        for pin in pins:
            if by_layout.get(pin.upper(), "").upper() != pin.upper():
                raise Fail(f"pin {pin} does not pair with its own name")
        summary = (f"{len(found)} pairs for {len(reference.top)} nets of the top subcircuit "
                   f"({len(layout.nets)} layout / {len(reference.nets)} reference nets, "
                   f"{len(layout.kinds) - len(layout.nets)} devices and instances a side)")
        if args.port_to:
            found, by_name = port(found, layout, load(args.port_to, args.top, keep))
            summary += f"; {len(found)} moved to {args.port_to}, {by_name} of them by pin name"
    except Fail as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"lvs-hints: {summary}", file=sys.stderr)
    if args.into:
        with open(args.into, encoding="utf-8") as handle:
            request = json.load(handle)
        request["hints"] = {"same_nets": found}
        with open(args.into, "w", encoding="utf-8") as handle:
            json.dump(request, handle, indent=1)
            handle.write("\n")
    else:
        print(json.dumps({"same_nets": found}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
