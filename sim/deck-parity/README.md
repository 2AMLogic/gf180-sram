# sim/deck-parity: parity receipts for the `klt sim` migration (#230)

Until 17 November 2026, two local launchers ran this repo's corner grids and
Monte Carlo campaigns. Both are retired. `sim/lib/deck_adapter.py` now stages
the same testbenches as `klt sim` deck requests, and the batch fleet runs them.
The receipts here show that the new path gives the same numbers as the
committed records at the same corners.

**These are not characterization records.** No value here may be quoted as a
measurement of the cell. Those are in each experiment's `records/` directory.

## Receipts

| Receipt | What ran | Result |
|---|---|---|
| [`20261114-tt_25c_3.30v.md`](20261114-tt_25c_3.30v.md) | all 5 characterization families at `tt_25c_3.30v` | Parity holds. The 3 families that print `RESULT:` lines match exactly, and the 2 SNM families match within 3 uV |
| [`20261114-tt_25c_3.30v-spiceinit-pin.md`](20261114-tt_25c_3.30v-spiceinit-pin.md) | the same, with the pinned `.spiceinit` (#338) | The pin reaches the fleet worker, and all 7 record metrics match exactly |
| [`20261115-full-grid.md`](20261115-full-grid.md) | all 5 families at all 27 corners | Parity holds at every corner: 108 of 108 `RESULT:` metrics match exactly, read SNM within 1 uV and hold SNM within 7 uV (gate 30 uV) |
| [`20261115-mc-2corner.md`](20261115-mc-2corner.md) | the 3 Monte Carlo families at 2 corners, 3,040 units | Every mismatch sample matches exactly. 5 negative-control units are `OPEN`, and the committed record excludes the same draws |
| [`20261116-mc-9corner.md`](20261116-mc-9corner.md) | the 3 Monte Carlo families at all 9 corners, 13,680 units | All 5,400 mismatch samples are within the gate: write margin exact, SNM within 6 uV. Some SNM negative-control values differ, because the committed campaign ran without the `.spiceinit` pin |
| [`20261221-pex-write-margin.md`](20261221-pex-write-margin.md) | both post-layout write-margin legs at `tt_25c_3.30v` (#437) | 4 of 4 record metrics match exactly |

The SNM comparisons use the extractor from before #213, as the records they
are compared with did.

[`20261117-mc-unpinned-environment-annotation.md`](20261117-mc-unpinned-environment-annotation.md)
is a note, not a receipt. It marks the three Monte Carlo sample sets of
21 September 2026 as taken without the pin. The re-run it waits for has landed
(#272): the `20261117-*` records under `sim/{read-snm,hold-snm,write-margin}/mc/records/`
supersede them.

## Committed-bytes rule

These receipts were committed before raw run output moved to the artifact
store (#262), so their directories hold some of it:

| File | Kept for |
|---|---|
| `request.json`, `report.json`, `reduced.json` | every family: the request, the `klt sim` report and the reducer's grading |
| `corner.inc` | every corner. Monte Carlo: the SNM families only, one per corner, sample kind and side |
| `*_sweep.txt` | the SNM families. Monte Carlo: the determinism controls and the first 5 mismatch samples |
| `stdout.log`, `open-units/` | the two one-corner receipts of 14 November. After that, only units not graded `recorded` |
| `result-lines.txt` | Monte Carlo write margin: the raw `RESULT:` lines |
| `unit.json` | the post-layout receipt: shows which DUT netlist the worker ran |
| `parity-compare.md`, `parity-summary.json` | the full grid and both Monte Carlo receipts: the comparator's output |
| `snm-pre213-crosscheck.log` | the two one-corner receipts: the pre-#213 extractor's output on the returned sweeps |
| `batch-set-envelope.json`, `set-manifest.json` | one or both in every receipt but the post-layout one: the batch set's summary, and which jobs ran each request |
| `shard-map.*.json`, `pin-attribution/` | the nine-corner receipt: how its two submits were split into jobs, and the local runs with and without the pin behind its negative-control finding |

The staged `units/` trees are not kept. Their sources are in this repo, and each
request records the deck hashes that the report is checked against.

**What cannot be recomputed.** The full grid's `reduced.json` files do not carry
the raw `RESULT:` lines (#374 added them later), and its engine output was not
kept. Its SNM values can be recomputed from the sweeps, but its write-margin and
access-time values cannot. Each later receipt has its own section, "What is
re-derivable from committed bytes".

**For a new receipt, do not copy this layout.** CI rejects newly committed
reports, sweeps, logs, unit files and batch files. Store the run as
[sim/README.md](../README.md) describes under "Stored evidence for new runs",
then commit the receipt with its manifest and summary.

**CI check.** Every path in a receipt's `` ## Files in `<dir>/` `` table must match a
committed file, where `<...>` stands for one path segment. A row about files left
out on purpose must say `(none committed)`. Paths in prose are not checked
(#372). A `| File | What |` table under any other heading only draws a warning.

## Running it again

To run a grid or a campaign today, see "Cold-start invocation" and "Running a
campaign" in [sim/README.md](../README.md). Each receipt lists the commands it
used.

The script that compared the results, `parity_compare.py`, was retired in
December 2026 (#476) and is only in git history. The full-grid comparison can
still be repeated from committed files at `365a88a0`, which has the script. Each
output should equal the committed `parity-compare.md`, so the loop prints nothing:

```bash
git worktree add ../parity-replay 365a88a0
cd ../parity-replay
pre213=$(mktemp)
git show e140796^:sim/lib/snm_extract.py > "$pre213"
for family in read-snm hold-snm write-margin read-access write-access; do
  dir="sim/deck-parity/20261115-full-grid/$family"
  snm=()
  [[ "$family" == *-snm ]] && snm=(--sweep-dir "$dir" --pre213 "$pre213")
  PYTHONPATH=sim/lib python3 -m parity_compare "$family" "$dir/reduced.json" \
    --request "$dir/request.json" "${snm[@]}" | cmp - "$dir/parity-compare.md"
done
rm "$pre213"
```

Keep the temporary file: the `<(git show ...)` form in the receipt does not work.

The Monte Carlo comparisons (comparator at `d00a258e` for two corners and
`fd3a7117` for nine) cannot be repeated. They need every unit's `corner.inc`,
and the full unit trees were neither committed nor stored.
