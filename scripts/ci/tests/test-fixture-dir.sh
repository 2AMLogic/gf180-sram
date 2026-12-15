#!/usr/bin/env bash
# test-fixture-dir.sh — regression check for fixture-dir.sh (issue #755).
#
# fixture_select must fail closed under the sourcing suite's `set -e`: when
# make_stubs fails to build a non-klt stub (e.g. the uv link), the suite
# must exit non-zero instead of selecting the incomplete fixture, because a
# later uv call would fall through to the REAL tool (issue #621). A caller
# that puts fixture_select on the left of `|| exit 1` suppresses set -e
# inside it; the suites call it as a standalone command for that reason.
set -euo pipefail

TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# A fake suite: klt stub works, the uv link fails, set -e as in the suites.
cat > "$WORK/suite.sh" <<SUITE
set -euo pipefail
source "$TEST_DIR/fixture-dir.sh"
make_stubs() {
    mkdir -p "\$1/bin"
    printf '#!/usr/bin/env bash\nprintf x >> "\$STUB_LOG"\n' > "\$1/bin/klt"
    chmod +x "\$1/bin/klt"
    false   # stands in for a failed: ln -s stub "\$1/bin/uv"
}
fixture_select fake-suite loom-test-fixture-dir "the real tool"
echo SELECTED
SUITE

rc=0
out="$(TMPDIR="$WORK" bash "$WORK/suite.sh" 2>&1)" || rc=$?

if [ "$rc" -ne 0 ] && [[ "$out" != *SELECTED* ]]; then
    echo "  PASS: failed non-klt stub aborts the suite (rc=$rc)"
    exit 0
fi
echo "  FAIL: incomplete fixture was accepted (rc=$rc): $out" >&2
exit 1
