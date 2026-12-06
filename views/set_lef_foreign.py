#!/usr/bin/env python3
"""Set the FOREIGN offset of a freshly generated klt 0.8.0 LEF (klayout-tools#9153)."""
import argparse
import json
from decimal import Decimal
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket", type=Path, help="socket descriptor used by klt")
    parser.add_argument("lef", type=Path, help="klt output to update in place")
    args = parser.parse_args()

    socket = json.loads(args.socket.read_text(), parse_float=Decimal)
    name = socket["name"]
    x, y = (Decimal(socket["outline"][key]).normalize() for key in ("x0", "y0"))
    # Match the pinned emitter's complete line so a format change is visible.
    original = f"\n  FOREIGN {name} 0 0 ;\n"
    text = args.lef.read_text()
    if text.count(original) != 1:
        parser.exit(1, f"{args.lef}: expected one klt FOREIGN {name} 0 0 statement\n")
    if x or y:
        args.lef.write_text(text.replace(original, f"\n  FOREIGN {name} {x:f} {y:f} ;\n"))


if __name__ == "__main__":
    main()
