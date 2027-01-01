#!/usr/bin/env bash
# Self-test for scripts/ci/check-repo-hygiene.sh: it passes on a clean commit,
# fails, naming the file, on each kind of file it is there to stop, and stops
# with an error when it cannot read what the commit tracks.
set -euo pipefail
GATE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/check-repo-hygiene.sh"
FX="$(mktemp -d)"
trap 'rm -rf "$FX"' EXIT
cd "$FX"
git init -q
git config user.email ci@test.local
git config user.name "CI fixture"
git config core.looseCompression 0 # so that the damaged file below keeps a readable size
commit() { git add -A && git commit -qm "$1"; }
text() { head -c "$1" /dev/zero | tr '\0' a; }
object() { local oid; oid="$(git rev-parse "HEAD:$1")" && echo ".git/objects/${oid:0:2}/${oid:2}"; }

mkdir -p layout/macro/nested "a dir" docs/my-site-packages
printf 'GDS\0' >layout/macro/sram_256x32.gds
printf 'GDS\0' >$'layout/macro/nested/not UTF-8 \351.gds'
text $((8 * 1024 * 1024)) >"a dir/at the cap.lef"
: >docs/empty.txt
# Names that only look like a virtualenv's.
echo notes >docs/site-packages.md
echo notes >docs/pyvenv.cfg.md
echo notes >docs/my-site-packages/my-pyvenv.cfg
commit clean
# A submodule has no size and no content to read.
git update-index --add --cacheinfo "160000,$(git rev-parse HEAD),a-submodule"
git commit -qm submodule
mkdir a-submodule
"$GATE"
echo "PASS: clean commit"

# expect_fail <text the output must contain>: commit the working tree, then undo it
expect_fail() {
    local out
    commit "$1"
    if out="$("$GATE" 2>&1)"; then echo "FAIL: '$1' passed" >&2; exit 1; fi
    [[ "$out" == *"$1"* ]] || { echo "FAIL: no '$1' in: $out" >&2; exit 1; }
    echo "PASS: $1"
    git reset -q --hard HEAD~
}

text $((8 * 1024 * 1024 + 1)) >"a dir/too big.lef"
expect_fail "over 8 MiB: a dir/too big.lef (8388609 bytes)"
mkdir -p docs/layout && printf 'GDS\0' >docs/layout/cell.gds
expect_fail "binary outside layout/**/*.gds: docs/layout/cell.gds"
echo '*.so diff' >.gitattributes
printf 'ELF\0' >lib.so
expect_fail "binary outside layout/**/*.gds: lib.so"
mkdir venv && echo home >venv/pyvenv.cfg
expect_fail "virtualenv: venv/pyvenv.cfg"
mkdir -p venv/lib/site-packages && echo x >venv/lib/site-packages/x.py
expect_fail "virtualenv: venv/lib/site-packages/x.py"

# No character in a path may hide the file: not a tab, a newline (shown as "?"),
# a quote, a backslash or a non-ASCII byte.
odd=$'a\tb\nc"d\\e\303\251'
mkdir "$odd" && echo home >"$odd/pyvenv.cfg"
expect_fail "virtualenv: ${odd//$'\n'/?}/pyvenv.cfg"
mkdir $'layout/cell.gds\t' && printf 'ELF\0' >$'layout/cell.gds\t/lib.so'
expect_fail $'binary outside layout/**/*.gds: layout/cell.gds\t/lib.so'
mkdir $'layout/cell.gds\n' && printf 'ELF\0' >$'layout/cell.gds\n/lib.so'
expect_fail "binary outside layout/**/*.gds: layout/cell.gds?/lib.so"

# expect_stop <label> [<ref>]: the check must stop with an error (not exit 0 or 1)
expect_stop() {
    local rc=0
    "$GATE" "${@:2}" >/dev/null 2>&1 || rc=$?
    ((rc > 1)) || { echo "FAIL: $1: exit $rc" >&2; exit 1; }
    echo "PASS: $1"
}

expect_stop "unknown ref" no-such-ref
expect_stop "commit with no files" "$(git commit-tree -m empty "$(git hash-object -t tree /dev/null)")"
# A failed awk must stop the check as well. This one fails the first time the
# check calls it. It is an exported function, so it needs no executable file.
(
    # shellcheck disable=SC2317 # called by the check, not from here
    awk() {
        if [[ -z "${awk_ran:-}" ]]; then awk_ran=1 && return 3; fi
        command awk "$@"
    }
    export -f awk
    expect_stop "failed awk"
)
# Both files stay checked out and intact; only Git's own copy is lost or cut short.
echo missing >z.txt
commit "missing file"
rm -f "$(object z.txt)"
expect_stop "file missing from Git's object store"
git reset -q --hard HEAD~
text 5000 >notes.txt
commit "damaged file"
chmod u+w "$(object notes.txt)"
truncate -s 4096 "$(object notes.txt)"
expect_stop "file damaged in Git's object store"
