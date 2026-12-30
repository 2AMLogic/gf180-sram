#!/usr/bin/env python3
"""Compare this run's macro reports with the committed ones (views/verify.sh step 5).

The two reports under views/reports/ carry host-specific provenance (klt and
klayout versions, PDK content hashes, the resolved tech LEF path) that is
expected to vary by install, so those fields are not compared. Every other
top-level field of the socket-check report and of the lef-abstract report
must equal this run's; an absent key differs from the other report's null.
Each report prints its own verdict, and the exit status is 1 if either is
stale. scripts/ci/test_verify_report_compare.py runs this same script.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MISSING = object()
LEF_EXCLUDED = ("provenance", "tech_lef", "output")


def load(path: Path) -> dict:
    with open(path) as handle:
        return json.load(handle)


def stale_fields(fresh: dict, committed: dict, excluded: tuple[str, ...]) -> list[str]:
    return sorted(
        k
        for k in fresh.keys() | committed.keys()
        if k not in excluded and fresh.get(k, MISSING) != committed.get(k, MISSING)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "fresh_socket", type=Path, help="this run's klt socket-check report"
    )
    parser.add_argument(
        "committed_socket", type=Path, help="the committed socket-check report"
    )
    parser.add_argument(
        "fresh_lef", type=Path, help="this run's klt lef-abstract report"
    )
    parser.add_argument(
        "committed_lef", type=Path, help="the committed lef-abstract report"
    )
    args = parser.parse_args(argv)

    pairs = [
        ("socket-check", load(args.fresh_socket), load(args.committed_socket), ()),
        ("lef-abstract", load(args.fresh_lef), load(args.committed_lef), LEF_EXCLUDED),
    ]
    failed = False
    for label, fresh, committed, excluded in pairs:
        differs = stale_fields(fresh, committed, excluded)
        if not differs:
            print(
                f"PASS: committed {label} report equals this run's"
                f"{', apart from ' + ', '.join(excluded) if excluded else ''}"
            )
        else:
            failed = True
            print(
                f"FAIL: committed {label} report is stale -- field(s) {differs} differ"
                " from this run's; re-mint it with the commands in views/README.md"
            )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
