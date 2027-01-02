#!/usr/bin/env python3
"""Check the macro top netlist exposes exactly the #198 pins (issue #203).

Reads design/netlist/sram_256x32.spice and compares the `.subckt sram_256x32`
port list, in order, with spec/macro-interface-decision.md's table: A[7:0],
CEN, GWEN, CLK, D[31:0], WEN[31:0], Q[31:0] (all `[N-1:0]` descending) plus
VDD and VSS. Fails if any port is missing, extra or reordered, which also
catches an internal net (WL*, BL*, BLB*, control nets) leaking onto the macro
boundary. Polarity is a property of the logic, not the name; the functional
smoke test (sim/macro-smoke/) is what exercises it.

A `.v`/`.sv` argument (issue #468) is checked the same way against the
behavioural model's `module sram_256x32` port list: buses expand in
declaration order, so a reversed range (`[0:7]`) or a reordered header fails
exactly like a reordered .subckt. `expected()` stays the single owner of the
list (views/check_lef.py holds the macro's GDS labels and LEF pins to it);
`verilog_port_directions()` stays the single owner of the port directions
(views/check_lef.py checks the macro's LEF abstract against it, issue #199).

    python3 design/check_macro_pins.py [netlist-or-verilog]
"""
import re
import sys
from pathlib import Path

DEFAULT = Path(__file__).parent / "netlist" / "sram_256x32.spice"
# Ratified signal ports in order. An MSB denotes [msb:0], None a scalar.
SIGNAL_PORTS = (
    ("A", 7),
    ("CEN", None),
    ("GWEN", None),
    ("CLK", None),
    ("D", 31),
    ("WEN", 31),
    ("Q", 31),
)
# The macro's supply pins, in port order, with the LEF ``USE`` of each. The view
# tools classify the macro's supplies from this.
SUPPLY_USE = {"VDD": "POWER", "VSS": "GROUND"}
# Maximum distance from the macro's top edge for the supply straps, in micrometres.
TOP_EDGE_UM = 12.0


def port_pins(port, msb):
    """Yield each pin's full name and bit index (None for a scalar)."""
    if msb is None:
        yield port, None
    else:
        for bit in range(msb, -1, -1):
            yield f"{port}[{bit}]", bit


def expected_signals():
    """Return the signal pin names in macro port order."""
    return [name for port, msb in SIGNAL_PORTS for name, _ in port_pins(port, msb)]


def expected():
    return expected_signals() + list(SUPPLY_USE)


def ports_from_lines(lines, netlist):
    """Read the macro's ports in declaration order, naming netlist on failure."""
    lines = iter(lines)
    for line in lines:
        line = line.rstrip("\r\n")
        if re.match(r"\.subckt\s+sram_256x32\s", line, re.I):
            tokens = line.split()[2:]
            for cont in lines:
                if not cont.startswith("+"):
                    break
                tokens += cont[1:].split()
            return tokens
    raise SystemExit("no live .subckt sram_256x32 in " + str(netlist))


def ports(netlist):
    with open(netlist, encoding="utf-8") as handle:
        return ports_from_lines(handle, netlist)


# ANSI header with scalar ports or one literal packed range per declaration.
_VERILOG_PORT = re.compile(
    r"\s*(?P<qualifiers>(?:(?:input|output|inout|wire|wand|wor|tri|tri0|tri1|"
    r"reg|logic|signed|unsigned|supply0|supply1|scalared|vectored)\b\s*)*)"
    r"(?:\[\s*(?P<left>\d+)\s*:\s*(?P<right>\d+)\s*\]\s*)?"
    r"(?P<name>[A-Za-z_][\w$]*)\s*"
)

_VERILOG_DIRECTIONS = ("input", "output", "inout")


def _verilog_header_ports(path):
    """Yield ``(name, direction)`` for each port of ``module sram_256x32
    (...)`` in a Verilog source, expanded in declaration order: a bus declared
    ``[H:L]`` yields bus[H], bus[H-1], ... bus[L], so the descending ``[N-1:0]``
    order of the decision record is what ``expected()`` matches and a reversed
    ``[0:N-1]`` declaration fails. ``direction`` is the declared
    ``input``/``output``/``inout`` in LEF spelling, kept by every port after it
    until another is declared (``input [7:0] A, B`` makes B an 8-bit input as
    well); it is ``None`` while no direction has been declared."""
    text = Path(path).read_text()
    text = re.sub(r"//[^\n]*", " ", text)
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    m = re.search(r"\bmodule\s+sram_256x32\s*\((.*?)\)\s*;", text, re.S)
    if not m:
        raise SystemExit("no module sram_256x32(...) header in " + str(path))
    bits = None
    direction = None
    for declaration in m.group(1).split(","):
        port = _VERILOG_PORT.fullmatch(declaration)
        if not port:
            raise SystemExit(f"unsupported Verilog port in {path}: {declaration.strip()}")
        if port["left"] is not None:
            left, right = int(port["left"]), int(port["right"])
            step = -1 if left > right else 1
            bits = range(left, right + step, step)
        elif port["qualifiers"]:
            bits = None
        declared = [q for q in port["qualifiers"].split() if q in _VERILOG_DIRECTIONS]
        if declared:
            direction = declared[-1].upper()
        # A bare name in the same declaration inherits the previous range.
        name = port["name"]
        for bit in ((None,) if bits is None else bits):
            yield (name if bit is None else f"{name}[{bit}]"), direction


def verilog_ports(path):
    """Port list of `module sram_256x32 (...)` in a Verilog source, expanded
    in declaration order: a bus declared `[H:L]` yields bus[H], bus[H-1], ...
    bus[L], so the descending `[N-1:0]` order of the decision record is what
    `expected()` matches and a reversed `[0:N-1]` declaration fails."""
    return [name for name, _direction in _verilog_header_ports(path)]


def verilog_port_directions(path):
    """``{name: "INPUT" | "OUTPUT" | "INOUT"}`` over the same expanded port
    list as :func:`verilog_ports`. The macro's LEF abstract (issue #199) is
    checked against this, so its ``PIN DIRECTION`` can never drift from the
    model a consumer simulates with. A port no declaration has given a
    direction (a non-ANSI header) is refused: there is nothing to read."""
    directions = {}
    for name, direction in _verilog_header_ports(path):
        if direction is None:
            raise SystemExit(f"no input/output/inout declared for port {name} in " + str(path))
        directions[name] = direction
    return directions


def main():
    arg = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    if arg.suffix in (".v", ".sv"):
        got, kind = verilog_ports(arg), "Verilog model"
    else:
        got, kind = ports(arg), "netlist"
    want = expected()
    if got != want:
        print(f"FAIL: {kind} {arg} has {len(got)} ports, expected {len(want)}")
        print("  missing:", [p for p in want if p not in got])
        print("  extra:  ", [p for p in got if p not in want])
        if sorted(got) == sorted(want):
            print("  same set, different order")
        return 1
    print(f"PASS: {kind} {arg.name} boundary is exactly the "
          f"{len(want) - 2} #198 signals + VDD/VSS, in order")
    return 0


if __name__ == "__main__":
    sys.exit(main())
