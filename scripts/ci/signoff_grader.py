#!/usr/bin/env python3
"""The one pinned-grader contract shared by signoff regeneration and CI.

`signoff/regenerate.sh` (executable from its throwaway venv) and
`scripts/ci/check_signoff_freshness.py` (executable on PATH) both grade the
block manifest through this module, so the accepted grader identity, the
grading arguments, and the rendered exit codes live in exactly one place:

  1. the executable must be the pinned *released* registry wheel: package
     version == signoff/klt-version, git tag == v<version>, and a strict
     Boolean `is_release` (a same-version snapshot or full-checkout install
     can grade differently -- see signoff/README.md);
  2. only then is `klt signoff --manifest <repo-relative path> --format json`
     run from the repo root, with the checklist bundled in the wheel;
  3. exit codes 0 (tier T1) and 3 (rendered, >=1 unmet item) are rendered
     reports; anything else is a failed grade.

Callers keep their own report handling: regeneration writes the report,
the freshness check compares it byte-for-byte with the committed one.

CLI (used by regenerate.sh): prints the raw report on stdout.
    python3 scripts/ci/signoff_grader.py --klt /path/to/klt
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_REL = "signoff/block-manifest.json"
KLT_VERSION_FILE = REPO_ROOT / "signoff" / "klt-version"

RENDERABLE_EXIT_CODES = {0, 3}  # 0 = tier T1; 3 = rendered, >=1 unmet item


class GraderError(Exception):
    """The grader is not the pinned release, or did not render a report."""


def pinned_version(root: Path = REPO_ROOT) -> str:
    return (root / "signoff" / "klt-version").read_text().strip()


def assert_release(klt: str, version: str) -> None:
    run = subprocess.run(
        [klt, "version", "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode != 0:
        raise GraderError(f"klt version exited {run.returncode}: {run.stderr.strip()}")
    info = json.loads(run.stdout)
    expected_tag = f"v{version}"
    if (
        info.get("package_version") != version
        or info.get("git_tag") != expected_tag
        or info.get("is_release") is not True
    ):
        raise GraderError(
            f"the grading klt ({klt}) is not the pinned released grader "
            f"(expected package_version={version}, git_tag={expected_tag}, "
            "is_release=true; got "
            f"package_version={info.get('package_version')}, "
            f"git_tag={info.get('git_tag')}, "
            f"is_release={info.get('is_release')}). A same-version snapshot "
            "or full-checkout install grades this checklist differently "
            "(its bundled checklist or grading rules may differ from the "
            f"release's); pip install klayout-tools=={version}"
        )


def grade(klt: str, root: Path = REPO_ROOT) -> str:
    """Verify `klt`, grade the manifest from the repo root, return raw stdout."""
    assert_release(klt, pinned_version(root))
    # Repo root + repo-relative manifest: citation paths in the manifest (and
    # the grader's working-directory fallbacks) are relative to the root, and
    # an absolute path could make the output differ from the committed report.
    # No --tiers-doc: the grader uses the checklist bundled in the wheel.
    run = subprocess.run(
        [klt, "signoff", "--manifest", MANIFEST_REL, "--format", "json"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode not in RENDERABLE_EXIT_CODES:
        detail = (run.stderr.strip() or run.stdout.strip())[:500]
        raise GraderError(
            f"klt signoff exited {run.returncode} — not a rendered tier "
            f"report: {detail}"
        )
    return run.stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--klt", required=True, help="grading klt executable")
    args = parser.parse_args(argv)
    try:
        sys.stdout.write(grade(args.klt))
    except GraderError as err:
        print(f"FATAL: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
