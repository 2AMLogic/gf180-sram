#!/usr/bin/env python3
"""Check that klt reports hold well-formed coverage blocks (issue #635).

A coverage block lists what klt checked and what it skipped. The klt release
that grades T1 still passes item 11 when a cited report's block is damaged, for
example when a long list was cut by hand. So this runs klt's own validator on
each block.

Usage: coverage_contract.py FILE...   (exits 1 if any block is malformed)
       coverage_contract.py < cited-paths

With no FILE the reports are the paths on stdin, one per line, each read
once. A cited path that is unreadable, not JSON or not an object is left
to the grader's own verdict; as a FILE it is refused instead.
scripts/ci/check-signoff-freshness.sh uses this mode.
"""

import json
import sys
from pathlib import Path

# A top-level object with any of these keys is a coverage block. The `coverage`
# object of an older DRC report has none of them and is not checked.
BLOCK_KEYS = {"schema_version", "known", "checked", "skipped", "inapplicable", "unknown"}


def coverage_contract_errors(report: dict) -> list[str]:
    """`<block>: <validator message>` for each malformed block."""
    blocks = {
        name: value
        for name, value in report.items()
        if (BLOCK_KEYS & value.keys() if isinstance(value, dict)
            else name == "coverage" and value is not None)
    }
    if not blocks:
        return []
    try:
        from klayout_tools.coverage import coverage_validation_error
    except ImportError as err:
        sys.exit(f"FATAL: cannot import the klt pinned in signoff/klt-version: {err}")
    return [f"{name}: {error}" for name, value in blocks.items()
            if (error := coverage_validation_error(value))]


def cited_object(name: str) -> dict | None:
    """The JSON object in the cited file `name`, or None when the file is
    unreadable, not JSON or not an object."""
    try:
        report = json.loads(Path(name).read_text())
    except (OSError, ValueError):
        return None
    return report if isinstance(report, dict) else None


def report_errors(name: str, report: dict) -> bool:
    """Print the verdict on `name`; True when one of its blocks is malformed."""
    errors = coverage_contract_errors(report)
    print(f"coverage contract: {name}: {'; '.join(errors) or 'ok'}")
    return bool(errors)


if __name__ == "__main__":
    failed = False
    if sys.argv[1:]:
        for name in sys.argv[1:]:
            failed |= report_errors(name, json.loads(Path(name).read_text()))
    elif sys.stdin.isatty():
        sys.exit("usage: coverage_contract.py FILE...   (or cite the paths on stdin)")
    else:
        for name in filter(None, sys.stdin.read().splitlines()):
            if (report := cited_object(name)) is not None:
                failed |= report_errors(name, report)
    sys.exit(failed)
