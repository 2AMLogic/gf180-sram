#!/usr/bin/env bash
set -euo pipefail

# Guide treats stdout as additional paths to stage.
# A diff that cannot be read must not look like one with nothing to reject.
if ! patch="$(git diff --cached --no-ext-diff --no-textconv --text --no-color \
    --unified=0 -- WORK_LOG.md)"; then
    echo 'Cannot read the staged WORK_LOG.md diff.' >&2
    exit 1
fi
status=0
grep -E '^\+- \*\*PR #[0-9]+\*\*: docs: Guide document maintenance update$' \
    <<<"$patch" >&2 || status=$?
if [[ $status -eq 0 ]]; then
    echo 'Remove the Guide maintenance PR from the staged work log.' >&2
    exit 1
elif [[ $status -ne 1 ]]; then
    echo 'Cannot search the staged WORK_LOG.md diff.' >&2
    exit 1
fi

if git diff --cached --quiet -- WORK_PLAN.md; then
    exit 0
fi
if ! git show :WORK_PLAN.md | python3 scripts/ci/test_work_plan.py --stdin >&2; then
    echo 'Regenerate WORK_PLAN.md with render_plan_body() in .loom/roles/guide-documents.md.' >&2
    exit 1
fi
