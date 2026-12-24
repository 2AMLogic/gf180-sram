# manifests -- stored-evidence manifests

New sim and signoff evidence **bytes** go to the fleet's common artifact
store, not to git. Git keeps, per run, a small manifest and a Markdown
summary under `manifests/artifacts/`. Evidence bytes are private; manifests
are public, so committing one is safe. This is manifest-forward only: evidence
already committed (including the append-only `corners/*.log` and
`mc/raw-logs/` trails) stays where it is, and history is not rewritten.

## Flow

1. Stage the run's raw outputs in the git-ignored `.artifact-scratch/<bench>-<run-id>/`
   (or any directory outside the repo). For a `klt sim` run they are the
   report, the request as run and everything under the run's outdir. A
   zero-byte file (an empty `stderr.bin`) is listed in the summary, not
   stored: the store takes at least one byte. The store holds what was staged
   and nothing else: an input that is not in that tree is attested only by
   whatever hash the report or request records for it.
2. From a fleet worker (`$KLT_ARTIFACT_BROKER` is set for agent sessions there):

   ```
   python3 scripts/store_artifacts.py --preflight
   python3 scripts/store_artifacts.py <bench> <run-id> .artifact-scratch/<bench>-<run-id> --note "what the run was"
   ```

   `--preflight` only checks that a run could be stored from here, so a
   runner can refuse before spending fleet time. The store runs `klt
   artifact put` over the staged tree (logical names `<bench>/<run-id>/...`),
   checks the manifest klt wrote against a local re-hash of every file,
   runs `klt artifact verify` on it, and only then writes
   `manifests/artifacts/<bench>-<run-id>.manifest.json` and
   `manifests/artifacts/<bench>-<run-id>.summary.md` (name, size, sha256 per
   object, plus the `--note` lines).

   A staged file whose bytes the repo also holds (tracked, or untracked and
   not ignored, such as a just-minted netlist snapshot) is refused before
   anything is put. `--skip-committed` leaves such files out of the store and
   lists them in the summary with the repo path that has the bytes.
3. Commit those two files. Re-check or fetch them from a fleet worker:

   ```
   klt artifact verify manifests/artifacts/<bench>-<run-id>.manifest.json
   klt artifact get manifests/artifacts/<bench>-<run-id>.manifest.json#<name> -o <out>
   ```

   `verify` exits 0 when every object is present and re-hashes to its entry;
   `get` writes an object only after the same check.

The writer **fails closed**: if `$KLT_ARTIFACT_BROKER` is unset, `klt` lacks
`artifact put` or is older than klayout-tools `7e3561f` (it would write
bucket-naming uris), the broker is unreachable or refuses this caller, a put
fails, the manifest does not match the staged files, or `verify` does not
confirm the stored objects, it exits 10 and writes nothing. The staged bytes
stay where they are. There is no fallback to committing bytes. Never write
the broker URL, a bucket, an account ID or a storage-scheme URI into this
repo.

## Where it is wired in

- `sim/pex/write-margin/generate.sh` runs the preflight before its extraction
  and stores each leg's raw run outputs (`klt-sim-report.json`, `request.json`,
  the reducer's grading, the unit tree) right after the leg's record is
  minted, under the record id. A store failure exits 10, keeps the scratch
  tree for a retry and says not to commit the minted record.
- The by-hand deck-mode flow ends with the same store step
  ([sim/README.md](../sim/README.md), "Stored evidence for new runs").
- [`../layout/reports/erc-array-full.manifest.json`](../layout/reports/erc-array-full.manifest.json)
  predates this directory: the unabridged array ERC report was stored by hand
  the same way and is cited from the signoff manifest
  ([layout/reports/README.md](../layout/reports/README.md), "Item 11").

## CI

`scripts/ci/check-artifact-manifests.sh` (job `evidence-format`, and
`npm run lint`) validates every manifest's schema, accepts only
`artifact:<key>` URIs, rejects any bucket-scheme or cloud-ARN text, and fails if a
stored object's bytes (by sha256) are also tracked in git. It does not contact
the broker, so it proves the schema, not the hashes; `klt artifact verify`
does that. Unit tests: `python3 scripts/ci/test_check_artifact_manifests.py`
(the checker, and the writer's fail-closed paths against a stub `klt`);
the runner's control flow, store steps included, is
`python3 scripts/ci/test_write_margin_generate.py`.
