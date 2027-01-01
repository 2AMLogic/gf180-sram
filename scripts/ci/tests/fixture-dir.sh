#!/usr/bin/env bash
# fixture-dir.sh — the stub probe shared by the two dispatch-contract
# suites, test-generate-dispatch.sh and test-verify-dispatch.sh (issue
# #755). Source it; it is not an entry point.
#
# Both suites replace the tools their script calls (klt, uv, ...) with
# stubs on PATH. Those stubs must live somewhere the kernel will execute
# them from: the default tmp dir may be a noexec mount, and a PATH lookup
# silently skips a non-executable stub and falls through to the REAL tool
# of the same name — a stubbed run that then reaches the real generator and
# overwrites committed reports (issue #621).
#
# Each suite takes its fixture directory from scripts/ci/fixture_dir.py,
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
