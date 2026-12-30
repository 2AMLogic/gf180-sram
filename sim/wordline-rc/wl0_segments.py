"""Resistor cards in the extracted WL0 chain."""

import re
from collections import Counter


_SEGMENT = re.compile(
    r"^(?P<prefix>RWL0_seg\d+ (?P<node1>\S+) (?P<node2>\S+) )(?P<resistance>\S+)$", re.M
)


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
