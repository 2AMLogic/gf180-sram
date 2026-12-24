# sim/deck-parity -- parity receipts for the `klt sim` deck-mode migration (#230)

Evidence that `klt sim`'s **precomposed-deck** transport reproduced what the
hand-rolled local launchers (`sim/lib/run_corner_sweep.sh`, the
`sim/lib/run_mc_campaign.py` process pool) measured, at the same corner,
from the same unmodified testbench decks -- blocker 2 of the staged
migration described in `sim/README.md` "Staged migration to `klt sim` deck
mode". That migration completed at cutover: the receipts below are the
evidence the operator rulings gated the launchers' retirement on, and both
launchers are now retired (the deterministic one deleted outright; the MC
one reduced to the identity library `deck_adapter.py` imports), so these
receipts are also the standing proof the fleet generator and the retired
local generators are the same measurement.

**These are not characterization records.** Nothing here mints, edits or
supersedes a record under `sim/*/records/`, and no value here may be quoted as
a measurement of the cell. A receipt answers one question only: does the
migrated generator produce the committed number? Characterization evidence
stays in the per-experiment `records/` directories, which are append-only.

```
sim/deck-parity/
  <date>-<corner-id|full-grid>.md    # the receipt: what ran, job ids, executor
                                     # identity, the comparison table, the limits
  <date>-mc-<n>corner.md             # MC receipts name their corner count
  <date>-pex-write-margin.md         # the #437 pex write-margin port receipt
                                      # (both by-hand legs, one corner)
  <date>-<corner-id|full-grid>/
    batch-set-envelope.json      # klt sim --batch-set aggregate envelope
    set-manifest.json            # per-member request -> job id mapping
    <family>/
      request.json               # the deck-list request as submitted
      report.json                # klt sim's deck report (environment.remote)
      reduced.json               # deck_adapter.py reduce --request output
                                 # (MC receipts: mc-reduce --json-out output);
                                 # deterministic receipts must carry the
                                 # raw RESULT: lines each corner's reducer
                                 # matched (corners[].result_lines; the
                                 # committed-bytes rule below says which
                                 # committed receipts are exempt); MC
                                 # receipts carry theirs as per-corner
                                 # result-lines.txt -- see the
                                 # committed-bytes rule below
      parity-compare.md          # the retired parity_compare.py's full
                                  # comparison table (see "The comparator
                                  # step is historical" below)
      parity-summary.json        # its machine-readable summary
      <corner-id>/               # one subdirectory per corner run
        corner.inc               # the generated corner include (MC receipts:
                                 # one representative per (corner, kind[, side]),
                                 # named corner.inc.<kind>[-<side>])
        stdout.log               # the worker's engine stdout -- see the
                                 # committed-bytes rule below
        *_sweep.txt              # declared sweep outputs the fleet returned
                                 # (MC receipts: ctrl + first 5 mm units only,
                                 # under <corner-id>/sweeps/<unit-id>/)
      open-units/                # MC receipts: captured streams of units that
                                 # graded other than recorded
```

A request's `units/` scratch tree is deliberately **not** committed: the decks
are already in the repo (`sim/*/testbench/`, `design/netlist/`) and each
request's `x_gf180_sram_adapter` block carries the source-testbench and
composed-deck sha256, which the report's `units[].deck_sha256` is checked
against. So a receipt is auditable without duplicating netlists.

**Committed-bytes rule** (introduced with the full-grid receipt; the MC
receipt extends it): per family, commit `request.json`, `report.json`,
`reduced.json` and the per-corner `corner.inc`; commit the returned
`*_sweep.txt` for the SNM families (they are what makes the pre-#213
crosscheck auditable); commit a unit's `stdout.log` **only** when that unit
graded anything other than `recorded`; and the deterministic `reduce`
output must carry, per corner, the raw `RESULT:` lines its reducer matched
(`corners[].result_lines`) so the graded numbers are re-derivable from
committed bytes. That requirement is keyed to the `corners[]` shape
`deck_adapter.py reduce` emits; `reduce_mc_report()` has no `corners[]`,
and the MC rule below supplies the equivalent for its one `RESULT:`-emitting
family -- the raw lines as a per-corner `result-lines.txt` -- so that
family's MC grading is re-derivable from committed bytes through that file.
That preserved
grading input is cheap -- the matched lines are ~9.6 KB of raw text across
the five families of the full-grid receipt (~3.9 KB of it for the three
`RESULT:`-emitting ones); as committed bytes the rule's cost is measured at
9,504 B for the two SNM families, re-reducing both from the receipt's
committed inputs under this rule (5,778 B of raw text plus ~23 B per
preserved line of JSON array formatting), with the three
`RESULT:`-emitting families adding at least their measured 3,996 B of raw
text (their clean-run `stdout.bin` was discarded, so their serialized
growth is not directly measurable on this receipt) -- all of it well under
1% of the ~2 MB full stdout would add -- while omitting it leaves the three
`RESULT:`-emitting families' numbers unverifiable: their raw lines lived in
the per-unit `stdout.bin` this rule discards for clean runs, and only the two
SNM families stay re-derivable, via their committed sweeps. The two
one-corner receipts (both 2026-11-14 -- the transport run and the
spiceinit-pin run) predate this rule and committed each family's single
`stdout.log`/`corner.inc`/sweep flat at the family level; the full-grid
receipt (2026-11-15, 135 units) introduced the per-corner subdirectories and
the rule, because committing all 135 engine stdout streams would add ~2 MB of
raw stream that the graded `reduced.json` already summarises. The full-grid
receipt predates the `corners[].result_lines` clause specifically (#374
added that clause after the receipt was committed) and is exempt from it
only: its committed `reduced.json` files carry no `result_lines`, so the
three `RESULT:`-emitting families' graded numbers are not re-derivable from
committed bytes (the two SNM families stay re-derivable via their committed
sweeps, as above) -- the rule's other clauses (the five core files, the
per-corner `corner.inc`, the committed SNM sweeps, the conditional
`stdout.log`) it satisfies.

**MC receipts do not commit one sweep per unit** (a rule that does not
scale): one SNM sweep pair-side is ~22 KB, so per-unit sweeps would have been
~52 MB for the 2026-11-15 MC receipt's two corners alone. The MC rule
instead commits, per family: the five core files above; **one representative
`corner.inc` per (corner, kind[, side])** (every unit's seed is in the
committed request manifest); raw `*_sweep.txt` only for **all `ctrl` units
and the first 5 `mm` sample indices** per (family, corner), so the pre-#213
extractor path stays spot-auditable; `stdout`/`stderr` **only for units that
graded other than `recorded`**; and -- for the `RESULT:`-emitting family --
the raw `RESULT:` lines as one compact per-corner `result-lines.txt` so the
exact-match claim is re-derivable from committed bytes. The receipt must
state which claims are re-derivable from committed bytes and which are not
(the MC receipt has a section for exactly this).

A receipt's `## Files in` table -- whose heading names the receipt directory
the table's paths live under -- is gated by CI
(`scripts/ci/check-evidence-format.sh`): every backticked path in the table's
File column must resolve to at least one committed file under the receipt
directory, with `<...>` placeholders matched as per-segment globs (so
`<family>/<corner-id>/stdout.log` demands a committed `stdout.log` under some
family/corner pair). A row that documents artifacts deliberately **not**
committed -- today, the full-grid `stdout.log` row above -- must carry the
literal token `(none committed)` in its What cell; the gate skips such a row.
This keeps a receipt from citing evidence it does not commit (issue #356).

**Prose committed-bytes sections are deliberately out of scope for that
gate** (issue #372). A receipt may additionally -- or instead -- document
its artifacts in prose (both MC receipts do, under `## What is re-derivable
from committed bytes`); CI does not resolve prose-cited paths. Prose claims
are not machine-checkable: the receipt's machine-checkable inventory is its
`## Files in` table, and a receipt that documents committed artifacts in
prose only sits outside the gate. Two pieces of visibility keep that from
being silent: the check's success line reports its coverage -- receipt
`Files in` tables gated, rows resolved -- so a zero-coverage receipt shows
up as a dropped count rather than the same green line as a fully-gated one;
and a deck-parity receipt whose `| File | What |` table sits under a heading
the gate cannot see (a one-character heading deviation) draws a warning,
never a CI failure, naming the doc and the unmatched heading. Tables in the
other experiments' READMEs are directory listings, not receipts, and are
outside the warning.

## Receipts

The first three receipts answer the deck-transport question (the #230
migration this directory scopes itself to); the `spiceinit-pin` receipt
answers a different one -- generator **environment**: whether the staged,
pinned `.spiceinit` (#338) reaches the fleet worker and reproduces the
committed values. The `mc-9corner` receipt completes the MC half of the
transport question and records a new finding about that environment: the
committed *MC* records were taken unpinned, so the pin moves the SNM
negative-control values off them (fully attributed in the receipt). The
`pex-write-margin` receipt answers the same generator question for a later
port: #437 moved the by-hand pex write-margin legs
(`sim/pex/write-margin/`) onto the deck path after the cutover, and the
receipt shows that path reproduces the launcher-era pex records at
`tt_25c_3.30v` on both legs.

| Receipt | Corner(s) | Families | Result |
|---|---|---|---|
| [`20261114-tt_25c_3.30v.md`](20261114-tt_25c_3.30v.md) | `tt_25c_3.30v` | all 5 characterization families | parity holds; the 3 `RESULT:`-emitting families match the committed value exactly, the 2 SNM families match to <= 3 uV once the documented #213 extractor change is held fixed |
| [`20261115-full-grid.md`](20261115-full-grid.md) | all 27 | all 5 characterization families | parity holds at every corner: 108/108 record metrics exact across the 3 `RESULT:`-emitting families, the 2 SNM families within 1 uV / 7 uV of the committed value (gate 30 uV) under the pre-#213 crosscheck, 0 `OPEN` units |
| [`20261115-mc-2corner.md`](20261115-mc-2corner.md) | `tt_25c_3.30v`, `ff_125c_2.97v` | the 3 MC families (`read-snm`, `hold-snm`, `write-margin`) | first live Monte Carlo run (3,040 units, one batch-set): every mm sample of the committed arrays reproduced -- `write-margin` exact, the SNM families exact under the pre-#213 `--pair` extractor (max delta 0.0 V) -- every ctrl anchor pinned, every nc errored count and surviving value matched; 5 `OPEN` nc units reported (committed record excluded the same draws) |
| [`20261116-mc-9corner.md`](20261116-mc-9corner.md) | all 9 (full committed MC matrix) | the 3 MC families | 13,680 units in two phases (first submit crashed mid-upload at `klayout-tools#5880`; its 16 collected shards were reused after a byte-identical re-staging provenance check, 5 missing shards re-submitted): all 5,400 mm samples within gate (`write-margin` exact, worst SNM delta 6 uV), 108/108 ctrl anchors exact under the #346 pin, nc errored sets exact everywhere; nc surviving values diverge only for the known-bad draws and are attributed by a committed local A/B to the pin (the committed MC campaign ran unpinned) |
| [`20261114-tt_25c_3.30v-spiceinit-pin.md`](20261114-tt_25c_3.30v-spiceinit-pin.md) | `tt_25c_3.30v` | all 5 characterization families | parity holds with the `.spiceinit` pin staged (#338): all 7 committed record metrics across the 5 families reproduce exactly -- the 3 `RESULT:`-emitting families exact, the 2 SNM families exact under the pre-#213 extractor crosscheck |
| [`20261221-pex-write-margin.md`](20261221-pex-write-margin.md) | `tt_25c_3.30v` | the 2 by-hand pex write-margin legs (`pex-write-margin-schematic`, `pex-write-margin-extracted`) | parity holds on both legs: 4/4 record metrics exact (`write_trip_voltage_v` 1.91003 schematic, 1.8778 extracted), each leg running its own staged DUT (attested by the committed `unit.json`); the first live exercise of `generate.sh`'s step-2 path, bounded to one corner -- not an end-to-end `generate.sh` run |

**The pex write-margin receipt adds one file to the committed set**: each
unit's `unit.json`, beside the five core files. A pex leg's DUT rides the
deck's include closure (a relative `.include` resolving next to the deck),
not `decks[].inputs[]`, so neither `report.json` nor the request attests
which DUT bytes the worker staged; `unit.json`'s `key.includes` does. That
is what makes "the extracted leg ran the committed extracted netlist"
re-derivable from committed bytes -- the gap #437 closed.

## Reproducing one

Deck-mode runs go to the batch fleet, never a local grid (host policy). The
exact commands for each receipt are in the receipt itself; the shape is:

```bash
python3 sim/lib/deck_adapter.py build <family> [--corner tt:25:3.30] \
  --stage-dir <scratch> --request-out <scratch>/<family>/request.json
klt sim [--batch-set <requests> ...] --backend batch --wait-for-capacity 600 \
  -o <out> --report-out <out>/report.json
python3 sim/lib/deck_adapter.py reduce <family> <out>/report.json \
  --request <scratch>/<family>/request.json --outdir <out>
```

Note the request lands *inside* its `--stage-dir`: `klt sim` resolves a deck
request's relative `units/...` paths against the request file's own directory.

`--request` pins the reducer's expected coverage to the corners the request
actually asked for, and checks the executed `deck_sha256` against the composed
deck; without it the reducer expects all 27 corners and a bounded run grades
`OPEN`. A single corner may also be probed with `--backend local` as a debug
probe before spending fleet capacity -- on a host with the pinned PDK; a host
without one probes through the same batch path instead.

The Monte Carlo counterpart uses `mc-build` / `mc-reduce`:

```bash
python3 sim/lib/deck_adapter.py mc-build <family> --corner tt:25:3.30 --corner ff:125:2.97 \
  --n 200 --n-control 4 --n-nc 100 --seed 20260817 [--nc-mismatch-scale N] [--nc-vdd V] \
  --stage-dir <scratch>/<family> --request-out <scratch>/<family>/request.json
klt sim --batch-set <scratch>/<fam1>/request.json ... --wait-for-capacity 600 \
  -o <out> --report-out <out>/batch-set-envelope.json
python3 sim/lib/deck_adapter.py mc-reduce <family> <request.json> <report.json> \
  --outdir <out>/<member> --json-out <family>-reduced.json
```

### The comparator step is historical

The dated receipts that name `sim/lib/parity_compare.py` end their own command
lists with one more step -- the mechanical comparison that produced the
committed `<family>/parity-compare.md` and `parity-summary.json`. Corner mode
required an exact match for the `RESULT:` families and a pre-#213 crosscheck
within the 30 uV gate for the SNM families. MC mode compared the per-sample
arrays against the committed sample-sets. Both modes required each returned
`deck_sha256` to match the request and exited non-zero on a mismatch,
coverage gap or `OPEN` corner. MC mode also checked the seed in each
returned unit's `corner.inc` against the seed derived from the request.

The comparator, its offline fixtures (`sim/lib/test_parity_compare.py`) and the
`MC_SAMPLE_SETS` sample-set bindings its `mc` mode read from
`render_signoff_table.py` were retired once #230 and #272 closed (operator
ruling of 2026-12-02, #476): nothing at runtime, in CI or in signoff consumed
it, and its SNM defaults had gone stale against the post-#272 records. The
tool stays in git history. Run historical commands from the repository root
at the commit listed for the receipt.

| Receipt | Comparator as committed at |
|---|---|
| `20261114-tt_25c_3.30v.md`, `20261114-tt_25c_3.30v-spiceinit-pin.md` | predates the comparator (no `parity-compare.md`; the receipt's own comparison table is the record) |
| `20261115-full-grid.md` | `365a88a0` (corner mode) |
| `20261115-mc-2corner.md` | `d00a258e` (`mc` mode) |
| `20261116-mc-9corner.md` | `fd3a7117` (`mc` mode) |

For the deterministic full grid, create a worktree with
`git worktree add ../parity-replay 365a88a0` and run the comparison from
`../parity-replay`. For the three `RESULT:` families, pass the family's
committed `reduced.json` and `--request request.json` as in the
[full-grid receipt](20261115-full-grid.md#how-it-was-run).
The two SNM families also require their committed per-corner sweeps and the
pre-#213 extractor.

```bash
pre213=$(mktemp)
git show e140796^:sim/lib/snm_extract.py > "$pre213"
for family in read-snm hold-snm; do
  dir="sim/deck-parity/20261115-full-grid/$family"
  python3 sim/lib/parity_compare.py "$family" "$dir/reduced.json" \
    --request "$dir/request.json" --sweep-dir "$dir" --pre213 "$pre213"
done
rm "$pre213"
```

A full MC replay requires the family's committed `reduced.json`,
`request.json` and `report.json` **and the collected unit tree**. Pass that
tree to `--unit-dir` so the comparator can read every `<unit-id>/corner.inc`.
For `read-snm` and `hold-snm`, also pass the tree to `--sweep-dir` for the
returned left/right sweep pairs and supply the same pre-#213 extractor.

```bash
python3 sim/lib/parity_compare.py mc <family> <receipt>/<family>/reduced.json \
  --request <receipt>/<family>/request.json --report <receipt>/<family>/report.json \
  --unit-dir <collected-unit-tree> \
  [--sweep-dir <collected-unit-tree> --pre213 <pre-#213-snm_extract.py>]
```

The MC archives retain representative includes and selected sweeps. For the
checks possible from those files alone, see “What is re-derivable from
committed bytes” in the [two-corner receipt](20261115-mc-2corner.md#what-is-re-derivable-from-committed-bytes)
and the [nine-corner receipt](20261116-mc-9corner.md#what-is-re-derivable-from-committed-bytes).
