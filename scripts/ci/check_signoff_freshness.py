#!/usr/bin/env python3
"""Re-grade the committed klt signoff block manifest and require the report to match.

This is the "CI re-runs it, so a manifest citing an artifact that has since
changed fails rather than rotting" half of issue #125's acceptance criteria.
signoff/signoff-report.json is the verdict of record; this check re-runs
`klt signoff --manifest signoff/block-manifest.json --format json` with the
same pinned released klt -- grading against the checklist that wheel
bundles, so the report's `source_doc`/`source_doc_content_hash` pin the
bundled checklist (see signoff/regenerate.sh for why the distribution
identity matters) -- and requires byte-identical output. Any drift fails
loudly:

  - a cited artifact whose committed content changed (layout GDS, reference
    netlist, PEX report, MC samples document, characterization report)
    changes a pinned content_hash check from `met` to `stale_evidence`,
  - a manifest edit changes rows or citations,
  - a grading-klt change (including its bundled checklist, pinned in the
    report's `source_doc_content_hash`) renders differently under the same
    manifest,
  - a cited envelope's versioned checked-work coverage block is malformed
    (issue #635). The pinned grader has no per-part coverage gate on item
    11, so it rendered `met` off the klt-0.6.0-era ERC report whose
    `coverage.skipped` was a placeholder string, while `klt signoff` 0.10.0
    rendered the same citation `unmet` / `malformed_coverage`. The pinned
    wheel carries the same validator; this check runs it over every cited
    envelope (`coverage_contract.py`), so the byte-identical re-grade can
    no longer vouch for a block its own validator rejects.

The fix for any of those is the same one-liner: ./signoff/regenerate.sh
(then commit the refreshed report — that is the ceremony that keeps the
mechanical verdict honest instead of hand-patched). For a malformed
coverage block, re-mint the report through layout/reports/generate.sh
first: the block must hold `{id, reason}` work records.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# sys.path bootstrap only (#337): the fixed depth survives just here, where a
# wrong depth is a loud ImportError instead of a silently wrong tree.
SIM_LIB = Path(__file__).resolve().parents[2] / "sim" / "lib"
sys.path.insert(0, str(SIM_LIB))
import signoff_grader
from coverage_contract import (
    cited_evidence_files,
    coverage_contract_errors,
)
from repo_root import find_repo_root

REPO_ROOT = find_repo_root(Path(__file__))
MANIFEST = REPO_ROOT / "signoff" / "block-manifest.json"
COMMITTED_REPORT = REPO_ROOT / "signoff" / "signoff-report.json"

FATAL = "\033[31m"
RESET = "\033[0m"


def fail(message: str) -> None:
    print(f"{FATAL}FATAL:{RESET} {message}", file=sys.stderr)
    sys.exit(1)


def render_fresh_report() -> str:
    """Grade with the klt on PATH through the shared pinned-grader contract."""
    try:
        return signoff_grader.grade("klt", REPO_ROOT)
    except signoff_grader.GraderError as err:
        fail(str(err))
        raise  # unreachable; fail() exits


def summarize_item_differences(
    committed_text: str, fresh_text: str
) -> str:
    """A compact per-item diff when both sides parse as JSON but differ."""
    try:
        committed = json.loads(committed_text)
        fresh = json.loads(fresh_text)
    except json.JSONDecodeError:
        return "reports differ and at least one side is not valid JSON"
    lines = []
    if committed.get("t1_met_count") != fresh.get("t1_met_count"):
        lines.append(
            f"T1 met count: committed {committed.get('t1_met_count')}"
            f" -> fresh {fresh.get('t1_met_count')}"
        )
    fresh_items = {
        (i.get("tier"), i.get("id"), i.get("title")): i
        for i in fresh.get("items", [])
    }
    committed_items = {
        (i.get("tier"), i.get("id"), i.get("title")): i
        for i in committed.get("items", [])
    }
    for key in sorted(
        set(fresh_items) | set(committed_items),
        key=lambda k: (str(k[0]), -1 if k[1] is None else k[1]),
    ):
        old = committed_items.get(key)
        new = fresh_items.get(key)
        if old == new:
            continue
        where = f"{key[0]} item {key[1]}" if key[1] is not None else f"{key[0]}"
        if old is None:
            lines.append(f"{where} ({key[2]}): missing from committed report")
        elif new is None:
            lines.append(f"{where} ({key[2]}): missing from fresh report")
        elif old.get("status") != new.get("status"):
            lines.append(
                f"{where} ({key[2]}): status "
                f"{old.get('status')}/{old.get('reason')} -> "
                f"{new.get('status')}/{new.get('reason')}"
            )
        else:
            lines.append(f"{where} ({key[2]}): same verdict, citation drifted")
    return "\n".join(f"  - {line}" for line in lines) or "  - byte drift only"


def malformed_cited_coverage() -> list[str]:
    """``"<cited file>: <block>: <validator message>"`` per malformed block.

    A citation that is unreadable or not a JSON object is left to the
    grader's own verdict (`invalid_evidence`); this check only speaks for
    envelopes it could read.
    """
    manifest = json.loads(MANIFEST.read_text())
    errors = []
    for cited in sorted(set(cited_evidence_files(manifest))):
        try:
            envelope = json.loads((REPO_ROOT / cited).read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(envelope, dict):
            errors += [f"{cited}: {error}" for error in coverage_contract_errors(envelope)]
    return errors


def main() -> None:
    for path in (MANIFEST, COMMITTED_REPORT):
        if not path.is_file():
            fail(f"missing {path.relative_to(REPO_ROOT)}")
    malformed = malformed_cited_coverage()
    if malformed:
        print(
            f"{FATAL}malformed checked-work coverage in cited evidence:{RESET} "
            "a versioned coverage block must hold {id, reason} work records, "
            "never a placeholder string.",
            file=sys.stderr,
        )
        for error in malformed:
            print(f"  - {error}", file=sys.stderr)
        print(
            "The pinned grader renders item 11 without a per-part coverage "
            "gate, so its `met` is not evidence here; klt signoff 0.10.0 "
            "renders this `unmet` / `malformed_coverage`. Re-mint the report "
            "through layout/reports/generate.sh (issue #635).",
            file=sys.stderr,
        )
        sys.exit(1)
    fresh_text = render_fresh_report()
    committed_text = COMMITTED_REPORT.read_text()

    if fresh_text == committed_text:
        report = json.loads(fresh_text)
        print(
            "signoff report fresh: "
            f"{report['block']} kind={report['kind']} "
            f"T1 {report['t1_met_count']}/{report['t1_item_count']} items met, "
            "byte-identical to signoff/signoff-report.json"
        )
        return

    print(
        f"{FATAL}signoff report is stale:{RESET} re-grading "
        f"{MANIFEST.relative_to(REPO_ROOT)} does not reproduce the committed "
        f"{COMMITTED_REPORT.relative_to(REPO_ROOT)}.",
        file=sys.stderr,
    )
    print(
        summarize_item_differences(committed_text, fresh_text), file=sys.stderr
    )
    print(
        "\nA cited artifact, the manifest, or the grading klt (or the "
        "checklist it bundles) changed since the report was committed.",
        file=sys.stderr,
    )
    print(
        "Regenerate and commit the verdict of record:  ./signoff/regenerate.sh",
        file=sys.stderr,
    )
    sys.exit(1)


if __name__ == "__main__":
    main()
