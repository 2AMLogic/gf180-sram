#!/usr/bin/env bash
# scripts/klt_sim_stored.sh -- run one `klt sim` request and store its raw
# output in the fleet artifact store instead of the repo (issue #262).
#
#   scripts/klt_sim_stored.sh <bench> <run-id> <request.json> [--note LINE] [-- <klt sim args>]
#
# The `klt sim` report benches (sim/macro-smoke, macro-timing,
# min-clock-pulse, access-power, wordline-rc, sense-latch-precharge) used to
# run a request straight into sim/<family>/corners/<run-id>/ and commit the
# report, the batch receipts and the unit tree with the record. CI now
# refuses that as raw run output (scripts/ci/check_evidence_format.py). This
# wrapper runs the request into the git-ignored .artifact-scratch/ and stores
# what the run produced under the run id: the report, the request as run and
# everything under the outdir. Git keeps only the manifest and summary under
# manifests/artifacts/ (manifests/README.md).
#
# Fail closed: the store is checked before the fleet is spent, and a store
# failure exits 10 with nothing written to the repo -- there is no fallback
# to committing bytes. The scratch tree is kept either way, so the bench's
# own checker can grade the report on the spot:
#
#   python3 <family>/check-klt .artifact-scratch/<bench>-<run-id>/klt-sim-report.json
#
# and later, from any fleet worker:
#
#   klt artifact get manifests/artifacts/<bench>-<run-id>.manifest.json#<bench>/<run-id>/klt-sim-report.json -o <out>
#
# Run from anywhere. Exit status: the failing step's own (`klt sim`'s on a
# failed run, 10 from the store), 1 on usage.
set -euo pipefail

usage() {
  echo "usage: $0 <bench> <run-id> <request.json> [--note LINE] [-- <klt sim args>]" >&2
  exit 1
}

[ "$#" -ge 3 ] || usage
bench="$1" run_id="$2" request="$3"
shift 3
notes=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --note) [ "$#" -ge 2 ] || usage; notes+=(--note "$2"); shift 2 ;;
    --) shift; break ;;
    *) usage ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Resolved against the caller's directory, before the cd to the repo root.
request="$(realpath "$request")"
[ -f "$request" ] || { echo "no request at $request" >&2; exit 1; }
cd "$ROOT"

# The store's staging tree: git-ignored, and append-only like the store
# itself (run ids are never reused).
stage=".artifact-scratch/$bench-$run_id"
[ ! -e "$stage" ] || { echo "$stage already exists: run ids are append-only" >&2; exit 1; }
mkdir -p "$stage"

echo "=== 1/3: artifact store preflight (issue #262) ==="
python3 scripts/store_artifacts.py --preflight

echo "=== 2/3: klt sim on the batch fleet ==="
klt sim "$request" --backend batch --wait-for-capacity 600 \
  -o "$stage/out" --report-out "$stage/klt-sim-report.json" --format json "$@"
cp "$request" "$stage/request.json"

echo "=== 3/3: store the run's raw output ==="
# The outdir carries inputs the repo already holds (the staged deck), hence
# --skip-committed: those are left out of the store and listed in the summary.
python3 scripts/store_artifacts.py "$bench" "$run_id" "$stage" --skip-committed \
  --note "raw output of klt sim $(basename "$request") (scripts/klt_sim_stored.sh, issue #262)" \
  ${notes+"${notes[@]}"}

echo
echo "stored: manifests/artifacts/$bench-$run_id.manifest.json -- commit it and its summary with the record."
echo "scratch kept for grading: $stage/klt-sim-report.json"
