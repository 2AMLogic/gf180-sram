#!/usr/bin/env bash
# Offline member-pin check for the three multi-file T1 wrappers (issue #750).
# Usage: scripts/ci/check-signoff-pins.sh [<root>]
# The optional root lets the self-test exercise this entry point on a fixture.
set -euo pipefail
unset CDPATH

die() {
    echo "check-signoff-pins: $*" >&2
    exit 2
}

(( $# <= 1 )) || die "usage: $0 [<root>]  (default: this repo)"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${1:-$SCRIPT_DIR/../..}"
cd -- "$ROOT/" || die "not a directory: $ROOT"
command -v python3 >/dev/null || die "python3 is required on PATH"
exec python3 "$SCRIPT_DIR/check_signoff_pins.py"
