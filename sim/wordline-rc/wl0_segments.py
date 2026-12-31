"""Pin header, resistor cards and end-node ports of the extracted WL0 chain."""

import re
from collections import Counter


_SEGMENT = re.compile(
    r"^(?P<prefix>RWL0_seg\d+ (?P<node1>\S+) (?P<node2>\S+) )(?P<resistance>\S+)$", re.M
)
_SUBCKT = re.compile(r"^\.subckt (\S+)((?:[ \t]+\S+|\n\+[^\n]*)*)", re.M | re.I)
_PORT_LINE = re.compile(r"^(\+ .*\bVDD VSS WL0)$", re.M)


def subckt_header(text: str) -> tuple[str, list[str]]:
    """Name and ordered pins of the first subckt, `+` continuation lines
    included. Raises ValueError when there is none."""
    m = _SUBCKT.search(text)
    if not m:
        raise ValueError("no .subckt in the extracted row")
    return m.group(1), m.group(2).replace("\n+", " ").split()


def add_ports(text: str, pad: str, far: str) -> tuple[str, int]:
    """Expose `pad` and `far` after the pins of every subckt continuation line
    ending in `VDD VSS WL0`; return the edited text and the number of lines
    edited. Callers require exactly one."""
    return _PORT_LINE.subn(rf"\1 {pad} {far}", text)


def end_nodes(text: str) -> list[str]:
    degrees = Counter()
    for card in _SEGMENT.finditer(text):
        degrees.update((card["node1"], card["node2"]))
    return sorted(node for node, degree in degrees.items() if degree == 1)


def scale_resistances(text: str, factor: float) -> str:
    def scaled_card(card: re.Match) -> str:
        resistance = float(card["resistance"]) * factor
        return f"{card['prefix']}{resistance:.9g}"

    return _SEGMENT.sub(scaled_card, text)


def resistances(text: str) -> list[float]:
    return [float(card["resistance"]) for card in _SEGMENT.finditer(text)]
