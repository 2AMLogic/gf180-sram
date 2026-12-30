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
   file (hashed once, before the repo-copy check),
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
- `sim/pex/access-time/generate.sh` checks the store before its two `klt
  pex` grids, runs them into `.artifact-scratch/pex-access-time-<run-id>/`,
  stores each bench's outdir and the requests as run, and installs the two
  re-minted `*.pex.json` reports into `reports/` only once the store has
  them ([../sim/pex/README.md](../sim/pex/README.md), "Stored evidence for
  new runs").
- The by-hand deck-mode flow ends with the same store step
  ([sim/README.md](../sim/README.md), "Stored evidence for new runs").
- [`../layout/reports/erc-array-full.manifest.json`](../layout/reports/erc-array-full.manifest.json)
  predates this directory: the unabridged array ERC report was stored by hand
  the same way and is cited from the signoff manifest
  ([layout/reports/README.md](../layout/reports/README.md), "Item 11").
- `layout/reports/` is classified rather than wired in: its committed `klt`
  reports are the reduced graded records that CI's `klt signoff` job
  re-grades, so they stay committed and are re-minted in place, and a run's
  unabridged tool output is raw run output that never reaches git
  ([layout/reports/README.md](../layout/reports/README.md), "Stored
  evidence"). The one unabridged report kept on record is that array ERC.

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

**No new raw run output is committed, stored or not.** The same job's
`scripts/ci/check-evidence-format.sh` (check 2 of
`scripts/ci/check_evidence_format.py`) fails on any tracked file under `sim/`,
`layout/` or `measurements/` that is a `klt sim` report (`klt-sim-report.json`,
`report.json`), a batch receipt (`batch-*.json`, `set-manifest.json`,
`shard-map*.json`), a unit tree file (`unit.json`, `stdout.bin`, `stderr.bin`,
`result-lines.txt`, `*_sweep.txt`), a `.log`, a `.raw`/`.vcd`/`.vvp`, or anything
under `mc/raw-logs/`, unless the path is listed in
`scripts/ci/raw-run-output-baseline.txt`. The baseline is the raw output that
was already committed when the store was adopted (2175 paths at `cf4576fa`),
each line in `sha256sum`'s form with the hash of its committed bytes:
manifest-forward only, it is never added to for a new run, and an entry that
is no longer tracked or whose bytes have changed fails too. The hash is what
makes "never rewritten" hold for a file a generator still names: such a run
must store its output, not overwrite the committed file. `.gitignore`
ignores the same names under
`sim/`, so a plain `git add` skips them; the check is the backstop for a
forced add. A run recorded the stored way -- manifest, summary and reduced
record committed, raw output not -- passes it without the broker
(`StoredRunFixture` in `scripts/ci/test_check_evidence_format.py`).

## Flows that store

- **Deck-mode corner grid, scripted**: `sim/pex/write-margin/generate.sh`
  (preflight first; the per-corner logs are minted straight into the store
  staging tree with `mint_corner_records.py --corner-logs-to`, so the record
  and the netlist snapshot are all that lands in the repo).
- **Deck-mode corner grid, by hand**: `deck_adapter.py build` / `klt sim` /
  `reduce` into scratch, then `mint_corner_records.py ... --corner-logs-to
  <staging tree>` and `scripts/store_artifacts.py <family> <record-id>
  <staging tree>`; the record's Raw logs line names the manifest.
- **`klt sim` report benches** (`macro-smoke`, `macro-timing`,
  `min-clock-pulse`, `access-power`, `wordline-rc`,
  `sense-latch-precharge`): `scripts/klt_sim_stored.sh <bench> <run-id>
  <request.json> [--note LINE]` runs the request into `.artifact-scratch/`,
  stores report, request as run and the unit tree, and keeps the scratch
  copy of the report for the family's own `check-klt` grader; commit the
  manifest, summary and the record. Its control flow is
  `python3 scripts/ci/test_klt_sim_stored.py`.
- **`klt pex`** (`sim/pex/access-time`): `./sim/pex/access-time/generate.sh`
  checks the store first, runs both benches into
  `.artifact-scratch/pex-access-time-<run-id>/`, stores each bench's outdir
  and the requests as run, then re-mints the two `*.pex.json` reports in
  `reports/`. Commit the manifest, summary and the two reports, after
  `./signoff/regenerate.sh` re-pins item 7's citation. Its control flow is
  `python3 scripts/ci/test_pex_access_time_generate.py`.
- **Monte Carlo** (`mc-build` / `klt sim` / `mc-reduce`): the same by-hand
  step over the run's outdir and report. `sim/write-margin/mc/raw-logs/`
  and the deck-parity receipt trees are pre-store committed bytes and stay
  where they are.
