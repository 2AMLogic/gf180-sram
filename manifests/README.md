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
   checks the manifest klt wrote against the local sha256 and size of every
   file, runs `klt artifact verify` on it, and only then writes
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

## Which runs are stored by a script

Most benches have no script of their own: stage the run and store it with the
steps above. One stored run can hold the reports of several requests.

| Run | How it is stored |
|---|---|
| PEX write margin | `sim/pex/write-margin/generate.sh` checks the store before the extraction and stores each leg once its record is minted. After a store failure, do not commit that record. |
| PEX access time | `sim/pex/access-time/generate.sh` checks the store before the grids and installs the two re-minted reports only once the run is stored ([details](../sim/pex/README.md#stored-evidence-for-new-runs-issue-262)). Then run `./signoff/regenerate.sh`: a signoff item cites one of the reports. |
| One `klt sim` request on the batch fleet | `scripts/klt_sim_stored.sh <bench> <run-id> <request.json> [--note LINE]` checks the store, runs the request and stores the result. It keeps the scratch copy of the report for the bench's `check-klt`. |
| Deck-mode corner grid, run by hand | Mint the record with `--corner-logs-to <staging tree>`, then store that tree ([details](../sim/README.md#stored-evidence-for-new-runs)). |

All three scripts exit 10 on a store failure and keep the staged files for a
retry.

The `klt` reports in `layout/reports/` stay in git, because CI re-grades them
([details](../layout/reports/README.md#stored-evidence-what-stays-committed-what-goes-to-the-store-issue-262)).
The one exception is the unabridged array ERC report. It was stored by hand
before this directory existed, and its manifest is
[`../layout/reports/erc-array-full.manifest.json`](../layout/reports/erc-array-full.manifest.json).

## CI

The `evidence-format` job and `npm run lint` run two checks. Neither contacts
the broker.

- `scripts/ci/check-artifact-manifests.sh` validates every manifest's schema,
  accepts only `artifact:<key>` URIs, rejects any bucket-scheme or cloud-ARN
  text, and fails if a stored object's bytes are also tracked in git. It does
  not prove that the bytes are in the store; `klt artifact verify` does.
- `scripts/ci/check-evidence-format.sh`, among other checks, fails on any
  tracked raw run output under `sim/`, `layout/` or `measurements/`.
  `raw_run_output_kind` in `scripts/ci/check_evidence_format.py` defines which
  file names count, and `.gitignore` skips the same names under `sim/`. The
  2175 files committed before the store was adopted are listed with their
  hashes in `scripts/ci/raw-run-output-baseline.txt`. Do not add a new run
  there, and do not overwrite or delete a listed file. Store new output
  instead.
