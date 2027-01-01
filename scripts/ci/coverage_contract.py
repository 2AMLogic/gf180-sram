#!/usr/bin/env python3
"""Check that klt reports hold well-formed coverage blocks (issue #635).

A coverage block lists what klt checked and what it skipped. The klt release
that grades T1 still passes item 11 when a cited report's block is damaged, for
example when a long list was cut by hand. So this runs klt's own validator on
each block.

Usage: coverage_contract.py FILE...   (exits 1 if any block is malformed)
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


def cited_evidence_files(manifest: dict) -> list[str]:
    """Every file the block manifest cites, in order."""
    entries = (manifest.get("evidence") or {}).values()
    citations = [c for entry in entries for c in (entry if isinstance(entry, list) else [entry])]
    files = [c.get("file") if isinstance(c, dict) else c for c in citations]
    return [file for file in files if isinstance(file, str)]


if __name__ == "__main__":
    failed = False
    for name in sys.argv[1:] or sys.exit("usage: coverage_contract.py FILE..."):
        errors = coverage_contract_errors(json.loads(Path(name).read_text()))
        print(f"coverage contract: {name}: {'; '.join(errors) or 'ok'}")
        failed |= bool(errors)
    sys.exit(failed)
