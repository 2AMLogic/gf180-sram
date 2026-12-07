#!/usr/bin/env bash
# Thin wrapper so the CI workflow (and local runs) have a single stable
# entry point, independent of how the underlying check is implemented —
# the same shape as scripts/ci/check-evidence-format.sh.
#
# Usage: scripts/ci/check-signoff-freshness.sh
#
# Re-runs `klt signoff --manifest` against the committed block manifest and
# requires the rendered tier report to be byte-identical to the committed
# signoff/signoff-report.json, the verdict of record. Requires klt on PATH —
# the pinned released version (`signoff/klt-version`), installed by
# .github/workflows/ci.yml's `signoff` job.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v klt >/dev/null 2>&1; then
    KLT_VERSION="$(cat "$SCRIPT_DIR/../../signoff/klt-version")"
    echo "FATAL: klt (klayout-tools) is required on PATH." >&2
    echo "       pip install \"klayout-tools==$KLT_VERSION\"   # pinned released version (signoff/klt-version)" >&2
    exit 1
fi

exec python3 "$SCRIPT_DIR/check_signoff_freshness.py"
