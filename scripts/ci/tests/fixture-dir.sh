#!/usr/bin/env bash
# fixture-dir.sh — the stub probe of the dispatch-contract suite
# test-verify-dispatch.sh (issue #755). Source it; it is not an entry
# point. The sibling suite, test-generate-dispatch.sh, stubs its tools with
# exported shell functions instead (issue #2637) and does not use it.
#
# The suite replaces the tools its script calls (klt, uv, ...) with stubs
# on PATH. Those stubs must live somewhere the kernel will execute
# them from: the default tmp dir may be a noexec mount, and a PATH lookup
# silently skips a non-executable stub and falls through to the REAL tool
# of the same name — a stubbed run that then reaches the real self-check and
# overwrites committed reports (issue #621).
#
# It takes its fixture directory from scripts/ci/fixture_dir.py,
# the one search for an exec-capable directory (issue #2462), builds its
# stubs there, and calls stubs_exec on it before it runs anything.

# stubs_exec <dir> — true only if the stub really executes from <dir>/bin
# (a noexec mount makes it fail). Invoked by absolute path on purpose: a
# PATH lookup silently skips a non-executable stub and falls through to
# the REAL tool of the same name (issue #621), which is the failure this
# gate exists to stop.
stubs_exec() {
    local log="$1/probe.log"
    : > "$log"
    STUB_LOG="$log" STUB_EXIT=0 "$1/bin/klt" probe >/dev/null 2>&1 || return 1
    [ -s "$log" ]
}
