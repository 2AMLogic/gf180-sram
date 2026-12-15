#!/usr/bin/env bash
# fixture-dir.sh — the tool-stub fixture directory shared by the two
# dispatch-contract suites, test-generate-dispatch.sh and
# test-verify-dispatch.sh (issue #755). Source it; it is not an entry point.
#
# Both suites replace the tools their script calls (klt, uv, ...) with
# stubs on PATH. Those stubs must live somewhere the kernel will execute
# them from: the default tmp dir may be a noexec mount, and a PATH lookup
# silently skips a non-executable stub and falls through to the REAL tool
# of the same name — a stubbed run that then reaches the real generator and
# overwrites committed reports (issue #621). So each candidate directory
# is probed by executing its klt stub through its absolute path before the
# suite runs anything, and the suite aborts when no candidate passes.
#
# Contract. The sourcing suite defines its own stub builder,
#   make_stubs <dir>   build the suite's stub set under <dir>/bin, with
#                      <dir>/bin/klt the stub the probe executes,
# and then calls
#   fixture_select <suite> <prefix> <guarded>
#                      make_stubs in each candidate in turn (TMPDIR, /dev/shm,
#                      XDG_RUNTIME_DIR, ~/.cache) and keep the first whose klt
#                      stub executes: FX is that directory. With none, print
#                      the ABORT line naming <suite> and <guarded> (the real
#                      script that was NOT run) to stderr and return 1.
# Every candidate, chosen or not, is removed on exit: the EXIT trap is
# installed here. stubs_exec <dir> is the probe, callable on its own for
# the non-executable-stub regression (test-generate-dispatch.sh section 6).

FX=""
CANDS=()

fixture_cleanup() {
    local d
    for d in "${CANDS[@]}"; do rm -rf "$d"; done
}
trap fixture_cleanup EXIT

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

# fixture_select <suite> <prefix> <guarded> — pick an exec-capable fixture
# dir (the default tmp dir may be noexec) into FX. Calls make_stubs in each
# candidate in turn and keeps the first whose stubs pass stubs_exec; with
# none, prints the ABORT line and returns 1, so the caller exits before
# running its real script.
fixture_select() {
    local suite="$1" prefix="$2" guarded="$3"
    local base cand
    for base in "${TMPDIR:-/tmp}" /dev/shm "${XDG_RUNTIME_DIR:-}" "$HOME/.cache"; do
        [ -n "$base" ] && [ -d "$base" ] || continue
        cand="$(mktemp -d "$base/$prefix.XXXXXX" 2>/dev/null)" || continue
        CANDS+=("$cand")
        make_stubs "$cand"
        if stubs_exec "$cand"; then
            # FX is read by the sourcing suite, not here.
            # shellcheck disable=SC2034
            FX="$cand"
            return 0
        fi
    done
    echo "$suite: ABORT — no exec-capable directory for the tool stubs" \
         "(tried TMPDIR, /tmp, /dev/shm, XDG_RUNTIME_DIR, ~/.cache); $guarded" \
         "was NOT run" >&2
    return 1
}
