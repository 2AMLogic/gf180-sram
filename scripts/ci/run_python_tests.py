#!/usr/bin/env python3
"""Discover and run standalone Python harness test scripts (issue #637).

Discovers direct ``test_*.py`` files in ``sim/lib``, ``sim/access-power``,
and ``scripts/ci``, prints each script's path before execution, and runs each
script directly with ``python3`` in its own process, stopping on the first
nonzero exit. ``layout/reports/test_commit_report.py`` stays in the
``provenance-hygiene`` CI job where the pinned ``klt`` is installed.

Run: python3 scripts/ci/run_python_tests.py   (or via `npm test`)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

TEST_DIRS = (
    "sim/lib",
    "sim/access-power",
    "scripts/ci",
)

BANNER = (
    "The ngspice testbenches under sim/ need the pinned gf180mcu PDK, "
    "which CI does not install -- see sim/README.md for cold-start invocation. "
    "What DOES run here is the pure-Python extraction math those testbenches feed."
)


def discover_test_scripts(root: Path) -> list[Path]:
    scripts: list[Path] = []
    for rel_dir in TEST_DIRS:
        directory = root / rel_dir
        if not directory.is_dir():
            raise FileNotFoundError(f"test directory not found: {rel_dir}")
        matches = sorted(
            (p for p in directory.glob("test_*.py") if p.is_file()),
            key=lambda p: p.name,
        )
        if not matches:
            raise FileNotFoundError(f"no test_*.py scripts found in {rel_dir}")
        scripts.extend(matches)
    return scripts


def run_test_scripts(root: Path, python: str = sys.executable) -> int:
    print(BANNER, flush=True)
    try:
        scripts = discover_test_scripts(root)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for script in scripts:
        rel = script.relative_to(root).as_posix()
        print(f"==> {rel}", flush=True)
        proc = subprocess.run([python, rel], cwd=root, check=False)
        if proc.returncode != 0:
            return proc.returncode if proc.returncode > 0 else 128 - proc.returncode
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        print(
            "usage: python3 scripts/ci/run_python_tests.py",
            file=sys.stderr,
        )
        return 2
    root = Path(__file__).resolve().parents[2]
    return run_test_scripts(root)


if __name__ == "__main__":
    raise SystemExit(main())
