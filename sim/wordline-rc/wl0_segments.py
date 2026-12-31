"""Resistor cards and end-node ports of the extracted WL0 chain."""

import re
from collections import Counter


_SEGMENT = re.compile(
    r"^(?P<prefix>RWL0_seg\d+ (?P<node1>\S+) (?P<node2>\S+) )(?P<resistance>\S+)$", re.M
)
_PORT_LINE = re.compile(r"^(\+ .*\bVDD VSS WL0)$", re.M)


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
