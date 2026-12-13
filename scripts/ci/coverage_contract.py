#!/usr/bin/env python3
"""Validate the versioned checked-work coverage blocks of cited envelopes.

Issue #635. Every instrumented `klt` verb reports what it checked, skipped
or found inapplicable in versioned coverage blocks: top-level objects
carrying the common v1 contract (`schema_version`, `known`, `checked`,
`skipped`, `inapplicable`, `unknown` -- klayout-tools'
`docs/coverage-contract.md`). `checked` holds work identities; every
`skipped`/`inapplicable`/`unknown` entry is a `{id, reason[, count][,
missing]}` work record.

The array ERC report minted by issue #159 was abridged by hand before it
was committed: its antenna `coverage.skipped` and `coverage.inapplicable`
arrays were replaced with placeholder strings. No reader that validates
the block accepts that -- `klt signoff` 0.10.0 renders T1 item 11 `unmet`
/ `malformed_coverage` ("skipped: work records require id and reason") --
and the pinned 0.8.0 wheel carries the very same validator. Only its
grader did not consult it on item 11's route (klayout-tools#5643 closed
that), which is how a report its own pinned validator rejects kept
grading `met`.

So this module runs the pinned wheel's validator where the pinned grader
does not:

  * `check_signoff_freshness.py` calls :func:`coverage_contract_errors`
    over every envelope the block manifest cites, so a malformed block
    fails the `klt signoff (T1 tier-verdict freshness)` job whatever the
    pinned grader renders for the item;
  * `layout/reports/generate.sh` runs the CLI on the ERC report it is
    about to leave in the tree, so a placeholder cannot be minted again;
  * :func:`with_placeholder_records` builds the negative fixture the tests
    and `check-erc-coverage-readers.sh` grade: the real committed report
    with the historical placeholder strings substituted for its real
    skipped and inapplicable records.

The validator is imported from `klayout_tools.coverage` -- the same
function the 0.10.0 `malformed_coverage` gate reads -- so this check and
that reader cannot disagree about what a well-formed block is. It is
imported lazily and a missing install is a hard error, never a pass.

CLI:   python3 scripts/ci/coverage_contract.py FILE...
       exit 0 when every versioned block in every FILE validates,
       1 when one is malformed, 2 when the validator cannot run.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

#: The keys a top-level object carries when it claims the common v1
#: contract. A block with none of them is legacy data (a DRC report's
#: `coverage`, which enumerates rule families) and is not validated.
CONTRACT_FIELDS = frozenset(
    {"schema_version", "known", "checked", "skipped", "inapplicable", "unknown"}
)

#: The strings issue #159's abridgement wrote in place of the antenna
#: scope's per-record work lists (`layout/reports/pre-issue-635/`).
HISTORICAL_PLACEHOLDER = "<{n} entries omitted as bulk -- see _note>"
HISTORICAL_SKIPPED = 49920
HISTORICAL_INAPPLICABLE = 16640

KLT_VERSION_FILE = Path(__file__).resolve().parents[2] / "signoff" / "klt-version"


def versioned_coverage_blocks(envelope: Mapping[str, Any]) -> Iterator[tuple[str, Any]]:
    """Yield ``(name, block)`` for every top-level block claiming the contract."""
    for name, block in envelope.items():
        if isinstance(block, dict) and CONTRACT_FIELDS & block.keys():
            yield name, block


def _validator():
    try:
        from klayout_tools.coverage import coverage_validation_error
    except ImportError as err:
        sys.exit(
            "FATAL: the pinned klt (klayout-tools) is required to validate "
            f"coverage blocks and could not be imported ({err}).\n"
            f"       pip install \"klayout-tools=={KLT_VERSION_FILE.read_text().strip()}\""
            "   # pinned released version (signoff/klt-version)"
        )
    return coverage_validation_error


def coverage_contract_errors(envelope: Mapping[str, Any]) -> list[str]:
    """``"<block>: <validator message>"`` for each malformed block, else ``[]``."""
    errors = []
    blocks = []
    for name, block in envelope.items():
        if name == "coverage" and block is not None and not isinstance(block, dict):
            errors.append(f"{name}: coverage must be an object")
        elif isinstance(block, dict) and CONTRACT_FIELDS & block.keys():
            blocks.append((name, block))
    if not blocks:
        return errors
    validate = _validator()
    for name, block in blocks:
        problem = validate(block)
        if problem:
            errors.append(f"{name}: {problem}")
    return errors


def with_placeholder_records(envelope: Mapping[str, Any]) -> dict[str, Any]:
    """The negative fixture: the historical collapse in place of the real records.

    A deep copy of ``envelope`` whose antenna ``coverage.skipped`` and
    ``coverage.inapplicable`` hold the placeholder strings of the
    klt-0.6.0-era report instead of their work records. Nothing else
    changes, so a reader that accepts this accepts the historical report.
    """
    fixture = copy.deepcopy(dict(envelope))
    fixture["coverage"]["skipped"] = [
        HISTORICAL_PLACEHOLDER.format(n=HISTORICAL_SKIPPED)
    ]
    fixture["coverage"]["inapplicable"] = [
        HISTORICAL_PLACEHOLDER.format(n=HISTORICAL_INAPPLICABLE)
    ]
    return fixture


def cited_evidence_files(manifest: Mapping[str, Any]) -> list[str]:
    """Every file-backed citation of a block manifest, list citations included."""
    files = []
    for entry in (manifest.get("evidence") or {}).values():
        for citation in entry if isinstance(entry, list) else [entry]:
            if isinstance(citation, str):
                files.append(citation)
            elif isinstance(citation, Mapping) and isinstance(citation.get("file"), str):
                files.append(citation["file"])
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", help="envelope JSON files to validate")
    args = parser.parse_args(argv)
    status = 0
    for name in args.files:
        envelope = json.loads(Path(name).read_text())
        if not isinstance(envelope, dict):
            sys.exit(f"FATAL: {name} is not a JSON object")
        errors = coverage_contract_errors(envelope)
        blocks = [block for _, block in versioned_coverage_blocks(envelope)]
        if errors:
            status = 1
            print(f"coverage contract: {name} is malformed:", file=sys.stderr)
            for error in errors:
                print(f"  - {error}", file=sys.stderr)
        else:
            print(
                f"coverage contract: {name} ok "
                f"({len(blocks)} versioned block(s) validated)"
            )
    return status


if __name__ == "__main__":
    sys.exit(main())
