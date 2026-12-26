#!/usr/bin/env python3
"""The one `check()` and test runner shared by the standalone test scripts in
sim/lib (#1067).

A script whose `test_*` functions take no arguments ends with
`raise SystemExit(run(globals()))`: every top-level `test_*` callable in the
namespace runs, in definition order, and the failures recorded by `check()`
are reported under the script's name. A script whose tests take arguments
calls them itself and ends with `report(globals())`.

`scripts/ci/run_python_tests.py` only runs `test_*.py`, so this module is not
a test of its own.
"""

from __future__ import annotations

from pathlib import Path

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if not cond:
        FAILURES.append(f"{name}: {detail}")


def report(namespace: dict) -> int:
    """Print every failure recorded so far; 0 when there are none, else 1."""
    label = Path(namespace.get("__file__", "checks")).stem
    if FAILURES:
        print(f"\n{label}: {len(FAILURES)} failure(s):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print(f"\n{label}: all checks passed")
    return 0


def run(namespace: dict) -> int:
    """Call every top-level `test_*` callable in `namespace` in definition
    order, then `report(namespace)`."""
    for name, fn in list(namespace.items()):
        if name.startswith("test_") and callable(fn):
            fn()
    return report(namespace)
