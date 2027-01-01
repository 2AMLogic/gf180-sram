#!/usr/bin/env bash
# sim/pex/access-time/generate.sh -- issue #95. Regenerates the
# klt-pex-native access-time evidence: runs `klt pex` (Phase 1a of
# klayout-tools Epic #709) against the bitcell layout and the two request
# documents in ./requests/, producing a genuine per-corner
# schematic-vs-extracted delta for each of read/write access time.
#
# What lands where (issue #262):
#
#   sim/pex/access-time/reports/{read,write}-access-time.pex.json
#       the `klt pex` reports, re-minted in place -- the graded records.
#       T1 item 7 cites the read one (signoff/README.md), so they stay
#       committed at these fixed paths. A re-mint must be followed by
#       ./signoff/regenerate.sh, which re-pins the manifest.
#   manifests/artifacts/pex-access-time-<run-id>.{manifest.json,summary.md}
#       everything else the run wrote: the extracted netlist, the generated
#       testbench and request copies and the batch bookkeeping under each
#       `--outdir`, plus the requests as run. Those bytes go to the fleet
#       artifact store (scripts/store_artifacts.py, manifests/README.md) and
#       are never committed -- the klt-pex-artifacts/ tree that is committed
#       under reports/ predates the store and is left exactly as it is
#       (scripts/ci/raw-run-output-baseline.txt pins its bytes).
#
# The store is checked before anything is spent: a run that could not be
# stored stops at the preflight, before the two 27-corner grids. The reports
# are installed into reports/ only after the store has taken the run's raw
# output; a store failure exits 10 with the committed reports untouched and
# the run directory kept for a retry. There is no fallback to committing
# bytes.
#
# Invokes `klt pex` with cwd = ./testbench/ (NOT the repo root) -- the two
# testbench bodies' own DUT `.include '../dut/...'` line is written
# relative to that directory deliberately, to satisfy both klt pex's own
# Python-side include resolution (relative to the testbench file's own
# directory, used for the JSON report's `reference_netlist`) and ngspice's
# own nested-`.include` resolution (relative to its process cwd) at once --
# see either testbench file's header for the full explanation. Issue #109:
# `layout`/`request`/`-o` are passed relative to that same cwd (so the
# report's echoed copies of them land repo-relative too); `--pdk-root` and
# `--outdir` stay absolute (see the inline comments below for why each
# specific one does).
#
# Requires: `klt` (klayout-tools) on PATH, a gf180mcu PDK install resolvable
# the same way sim/lib/pdk_env.sh resolves one (PDK_ROOT+PDK,
# GF180_PDK_PATH, or a standard install prefix), and -- from a fleet worker,
# where $KLT_ARTIFACT_BROKER is set -- an artifact store that admits this
# repo (python3 scripts/store_artifacts.py --preflight says which).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
SELF_DIR="$ROOT/sim/pex/access-time"

echo "=== 0/3: artifact store preflight (issue #262) ==="
python3 "$ROOT/scripts/store_artifacts.py" --preflight

# shellcheck source=../../lib/pdk_env.sh
source "$ROOT/sim/lib/pdk_env.sh"
# Normalize to PDK_ROOT/PDK regardless of which of pdk_env.sh's three
# resolution branches fired -- the `--pdk`/`--pdk-root` CLI flags below
# need both set consistently. (The requests' own `models` block stopped
# depending on them in issue #498: it is now PDK-relative
# `{"pdk": "gf180mcuD", "lib": "libs.tech/..."}` -- resolved through klt's
# own PDK discovery on whichever host runs a leg, the only shape the batch
# fleet accepts, where an env-expanded $PDK would reach the runner
# unexpanded: issue #497's `models_lib_pdk_unresolved` refusal.)
export PDK_ROOT
export PDK
PDK_ROOT="$(dirname "$GF180_VARIANT_DIR")"
PDK="$(basename "$GF180_VARIANT_DIR")"

# Checkout-relative: `klt pex` is handed it behind $to_root (below).
LAYOUT="layout/bitcell/sram_bitcell_6t.gds"
REPORTS_DIR="$SELF_DIR/reports"
TESTBENCH_DIR="$SELF_DIR/testbench"
BENCHES=(write-access-time read-access-time)

# One run, one id -- the launcher's `<UTC stamp>-<short git sha>` convention
# (sim/lib/mint_corner_records.py new_record_id) -- and one git-ignored run
# directory under the store's staging root, never reused: the store is
# append-only, and so are run ids. The run writes into two trees under it:
#   store/   what the store takes (klt pex's --outdir per bench, the
#            requests as run) -- the only thing handed to store_artifacts.py
#   reports/ the two `klt pex` reports pending install into reports/; they
#            are the committed records, so they are never staged for the
#            store (a stored object's bytes must not also be committed)
run_id="$(date -u +%Y%m%d-%H%M%S)-$(git -C "$ROOT" rev-parse --short HEAD)"
run_rel=".artifact-scratch/pex-access-time-$run_id"
run_dir="$ROOT/$run_rel"
[ ! -e "$run_dir" ] || { echo "$run_dir already exists: run ids are append-only" >&2; exit 1; }
mkdir -p "$run_dir/reports" "$run_dir/store/requests"
installed=0
# The run directory is removed on exit -- unless the run stopped before its
# reports were installed: then its staged bytes and pending reports are what
# a retry needs (issue #262).
trap 'if [ "$installed" -eq 1 ]; then rm -rf "$run_dir"; else echo "run directory kept: $run_dir" >&2; fi' EXIT

# Issue #109: `klt pex` echoes its `layout`/`netlist`/`request` CLI-argument
# paths back verbatim into the committed *.pex.json report -- pass every
# CLI-argument path relative to the cwd `klt pex` actually runs from
# (`$TESTBENCH_DIR`, per the header comment above) instead of absolute, so
# those three echoed fields land repo-relative in the committed report (klt
# does not re-normalize a relative CLI argument to an absolute one before
# echoing it back -- verified against this repo's own `klt extract`'s
# `"file"` field, which already preserves a relative argument as-is).
# `--pdk-root` stays absolute (a PDK install is genuinely outside the repo,
# and this report's `provenance.pdk` block already carries its identity
# without a path -- verified this does not leak here).
#
# `netlist.path` therefore names the extracted netlist where this run wrote
# it, under .artifact-scratch/ (the staging tree the store takes): a
# repo-relative path to a git-ignored file. The bytes are in the store, as
# the manifest entry whose sha256 is the report's own
# `extraction.netlist_sha256`.
#
# `reference_netlist`/`testbenches[].schematic_netlist` need no such care
# any more: since klt 0.8.0 (report schema 2, klayout-tools#1261) `klt pex`
# emits those fields itself in the committable `{path, scope}` shape of
# `env_provenance.repo_relative_path` (`{"path":
# "sim/pex/access-time/dut/bitcell_6t_subckt.spice", "scope": "repo"}` for
# both testbenches here), never an absolute path. The pre-0.8.0 workaround
# -- rewriting the one known absolute echo back to its repo-relative
# equivalent after the fact (klt 0.2.0 behavior, klayout-tools#1378
# finding 2, since fixed and closed) -- was removed in issue #492: the
# committed report is now exactly the bytes `klt pex` wrote, and the
# summary step below only ever reads it.
#
# The layout and the extracted netlist are both reached through the
# checkout, so they share one prefix -- the way back to it from that cwd --
# computed once here and put in front of their checkout-relative names. The
# request is a sibling of that cwd and needs no more than `../requests/`.
to_root="$(python3 -c 'import os, sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "$ROOT" "$TESTBENCH_DIR")"

for name in "${BENCHES[@]}"; do
  echo "=== 1/3: klt pex: $name ==="
  request="${name}.request.json"
  # Staged, not reports/<name>.pex.json: the report is installed only once
  # the store has taken the run (step 3/3), so a failed store leaves the
  # committed report as it is.
  report="$run_dir/reports/${name}.pex.json"
  # Checkout-relative, the one name for this bench's staged output: relative
  # behind $to_root for the echoed `-o`, absolute under $ROOT for `--outdir`.
  artifacts="$run_rel/store/klt-pex-artifacts/${name}"
  mkdir -p "$ROOT/$artifacts"
  status=0
  # -o: redirect klt extract's own written netlist into this run's staging
  # tree -- klt pex's default (`<layout>` with its extension replaced by
  # `.spice`) would otherwise write next to the layout GDS under
  # layout/bitcell/, outside this issue's own sim/pex/ tree.
  #
  # --outdir stays absolute: passing it as a relative path (with a leading
  # `../`, since it climbs back out of $TESTBENCH_DIR) empirically breaks
  # `klt pex`'s own internal artifact-path join -- verified 2026-08-25,
  # `klt 0.2.0` doubles the relative outdir segment onto its own generated
  # intermediate-testbench path and fails with "netlist not found"; filed as
  # klayout-tools#1378. `--outdir` is a scratch-artifact directory, not one
  # of the leaking echoed fields (`layout`/`netlist`/`reference_netlist`/
  # `request`/`schematic_netlist` -- see the report's own fields below), so
  # keeping it absolute does not reintroduce the leak issue #109 fixed.
  (cd "$TESTBENCH_DIR" && klt pex "$to_root/$LAYOUT" "../requests/$request" --deck gf180mcu \
    --pdk "$PDK" --pdk-root "$PDK_ROOT" \
    -o "$to_root/$artifacts/extracted-netlist.spice" \
    --outdir "$ROOT/$artifacts" \
    --format json) >"$report" || status=$?
  # Exit 0 (all delta rows pass) and 3 (a delta row failed its declared
  # limits, none declared here -- so not expected in practice) both mean
  # the run completed; only 1 (failed to run at all) is a hard error. See
  # docs/cli/pex.md "Exit codes".
  if [[ "$status" -eq 1 ]]; then
    echo "klt pex exited 1 (failed to run) for $name -- see $report" >&2
    exit 1
  fi
  python3 -c "
import json
d = json.load(open('$report'))
print('status:', d.get('status'), '| corners:', d.get('corner_count'), '| delta rows:', len(d.get('delta') or []), '| passed/failed/errored:', d.get('passed'), d.get('failed'), d.get('errored'))
print('reference_netlist:', d.get('reference_netlist'))
pcm = d.get('pin_count_mismatch')
print('pin_count_mismatch:', 'null' if pcm is None else pcm)
"
  # Issue #492: exit 4 (errored corners -- the report is still written and
  # parsed above, so its diagnostics print first) or any other nonzero
  # status is a failed run: propagate klt's own exit status so a failed run
  # can never look like success now that the summary step no longer
  # rewrites (and so no longer crashes on) the report. See docs/cli/pex.md
  # "Exit codes".
  if [[ "$status" -ne 0 && "$status" -ne 3 ]]; then
    echo "klt pex exited $status for $name -- see $report" >&2
    exit "$status"
  fi
  # The request as run: a committed input, so the store lists it in the
  # summary rather than storing a second copy (--skip-committed below).
  cp "$SELF_DIR/requests/$request" "$run_dir/store/requests/$request"
done

echo "=== 2/3: store the run's raw output (issue #262) ==="
# What `klt pex` wrote besides its reports. A staged file whose bytes the
# repo already holds (the requests; an extracted netlist that re-extracts
# byte-identically to the committed one) is left out of the store and listed
# in the summary with the committed path that holds the bytes, hence
# --skip-committed: a stored object's bytes must not also be committed.
# The writer fails closed (exit 10, nothing written to the repo); the run
# directory it leaves is what a retry needs, so the reports are not
# installed and the committed ones stay as they are.
if ! python3 "$ROOT/scripts/store_artifacts.py" pex-access-time "$run_id" "$run_dir/store" \
    --skip-committed \
    --note "raw run outputs behind sim/pex/access-time/reports/*.pex.json (klt pex access-time workflow, issue #95; reports re-minted in place, raw output stored under this run id, issue #262)"; then
  echo "the run's raw output is NOT stored: the reports were NOT installed and nothing was written to the repo." >&2
  echo "once the cause is fixed, retry with:" >&2
  echo "  python3 scripts/store_artifacts.py pex-access-time $run_id $run_dir/store --skip-committed --note <what the run was>" >&2
  echo "  cp $run_dir/reports/*.pex.json $REPORTS_DIR/ && rm -rf $run_dir" >&2
  echo "then commit the manifest and summary (manifests/README.md) with the re-minted reports." >&2
  exit 10
fi

echo "=== 3/3: install the reports ==="
# Only now that the store holds the run's raw output. These two files and
# the manifest and summary are all a re-mint commits.
for name in "${BENCHES[@]}"; do
  cp "$run_dir/reports/${name}.pex.json" "$REPORTS_DIR/${name}.pex.json"
  echo "Wrote sim/pex/access-time/reports/${name}.pex.json"
done
installed=1
echo
echo "stored: manifests/artifacts/pex-access-time-$run_id.manifest.json -- commit it and its summary with the reports."
echo "a re-minted report changes a pinned citation: run ./signoff/regenerate.sh before committing."
