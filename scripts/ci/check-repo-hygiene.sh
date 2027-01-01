#!/usr/bin/env bash
# Fail if a commit tracks something that should never enter history: a file over
# 8 MiB, a binary other than the GDS under layout/, or a Python virtualenv. A PR
# once added 216 MiB of virtualenv with every other check green (issue #361).
# Usage: scripts/ci/check-repo-hygiene.sh [<ref>]   (default: HEAD)
set -euo pipefail
export LC_ALL=C # compare paths byte by byte, whatever their encoding

commit="$(git rev-parse --verify "${1:-HEAD}^{commit}")"
empty="$(git hash-object -t tree /dev/null)"
no_index="$(git rev-parse --absolute-git-dir)/check-repo-hygiene-no-index"

# Plain assignments, so that a Git error stops the script instead of passing.
# With -z Git prints every path as it is, unquoted. tr then puts one entry on
# each line and shows a newline inside a path as "?".
files="$(git ls-tree -r -l -z "$commit" | tr '\n\0' '?\n')"
[[ -n "$files" ]] || { echo "check-repo-hygiene: no tracked files at $commit" >&2; exit 2; }
# Git counts no lines ("-") in a binary file. Reading attributes from the empty
# tree keeps a tracked .gitattributes from relabelling a binary as text. With no
# index, Git reads every file from its object store and never from the checkout,
# so a file it cannot read stops the script.
lines="$(GIT_INDEX_FILE="$no_index" git --attr-source="$empty" diff-tree -r --numstat --no-renames -z "$empty" "$commit" | tr '\n\0' '?\n')"

# The path is everything after the leading fields, so a tab inside it is kept.
# The && matters: set -e is off inside $( ), so without it a failed first awk
# would go unnoticed.
found="$(
    awk -F'\t' '
        { split($1, meta, " "); size = meta[4]; path = substr($0, length($1) + 2) }
        size + 0 > 8 * 1024 * 1024 { print "over 8 MiB: " path " (" size " bytes)" }
        path ~ /(^|\/)(pyvenv\.cfg$|site-packages(\/|$))/ { print "virtualenv: " path }
    ' <<<"$files" &&
    awk -F'\t' '
        { path = substr($0, length($1) + length($2) + 3) }
        $1 == "-" && path !~ /^layout\/.*\.gds$/ { print "binary outside layout/**/*.gds: " path }
    ' <<<"$lines"
)"
if [[ -n "$found" ]]; then
    printf '%s\ncheck-repo-hygiene: FAILED at %s\n' "$found" "$commit" >&2
    exit 1
fi
echo "check-repo-hygiene: $(wc -l <<<"$files") tracked files pass at $commit"
