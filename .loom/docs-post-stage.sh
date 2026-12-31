#!/usr/bin/env bash
set -euo pipefail

# Guide treats stdout as additional paths to stage.
if git diff --cached --quiet -- WORK_PLAN.md; then
    exit 0
fi
if ! git show :WORK_PLAN.md | python3 scripts/ci/test_work_plan.py --stdin >&2; then
    echo 'Regenerate WORK_PLAN.md with render_plan_body() in .loom/roles/guide-documents.md.' >&2
    exit 1
fi
