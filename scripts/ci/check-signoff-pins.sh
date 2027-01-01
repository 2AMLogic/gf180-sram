#!/usr/bin/env bash
# Check offline that every file pinned by the three multi-file T1 wrappers still
# has its pinned SHA-256 (issue #750). The `klt signoff` job proves the same and
# more; this names the changed file in well under a second. Items 2 and 8 pin a
# single source file and are left to that job.
# Usage: scripts/ci/check-signoff-pins.sh [<root>]
set -euo pipefail
unset CDPATH # or a relative root could resolve to another checkout
cd -- "${1:-$(dirname -- "${BASH_SOURCE[0]}")/../..}"

status=0
for wrapper in repo-hygiene.signoff.json design/design.signoff.json sim/testbenches.signoff.json; do
    jq -r '.provenance.input.paths[] | "\(.content_hash | ltrimstr("sha256:"))  \(.path)"' "$wrapper" |
        sha256sum --check --strict --quiet || {
        echo "check-signoff-pins: FAILED: files pinned by $wrapper (listed above)" >&2
        status=1
    }
done
if ((status)); then
    echo "check-signoff-pins: run ./signoff/regenerate.sh and commit everything it refreshes in this PR" \
        "(the wrapper pins, signoff/block-manifest.json and signoff/signoff-report.json)" >&2
fi
exit "$status"
