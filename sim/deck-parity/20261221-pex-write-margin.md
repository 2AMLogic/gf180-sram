# Deck-mode parity receipt 20261221 -- pex write-margin, both legs at `tt_25c_3.30v` (#437)

- **What this is**: the bounded measurement-parity run the by-hand pex
  write-margin legs need now that their sweep step runs through the deck-mode
  path (#437, which ported them after the #230 cutover retired
  `sim/lib/run_corner_sweep.sh`). One corner (`tt_25c_3.30v`) per leg
  (schematic, extracted), staged by `sim/lib/deck_adapter.py build` with each
  leg's own DUT file, executed by `klt sim` **deck mode on the 2am EDA batch
  fleet** through `generate.sh`'s step-2 command line, graded by
  `sim/lib/deck_adapter.py reduce`, and compared against the committed
  launcher-era record value for the same corner.
- **What this is not**: a new characterization claim. No record under
  `sim/pex/write-margin/{records,corners,netlist-snapshots,delta}/` was
  minted, edited or superseded, and nothing here changes a recorded
  measurement. It is evidence about the **generator** (does the deck path
  reproduce the launcher's numbers?), not about the cell -- the same question
  [`20261114-tt_25c_3.30v.md`](20261114-tt_25c_3.30v.md) answered for the five
  ratified families.
- **Authorization**: operator ruling of 2026-12-20 on #437 (rjwalters,
  attended `/fleet:decide` round `20261220-r46`, item `r46-m17`; the operator
  approved the round's recommendations): "authorized: one bounded live batch
  run per leg (schematic and extracted) for the parity receipt." Exactly that
  was spent: two batch jobs, one unit each.
- **Corner**: `tt_25c_3.30v` (process `tt`, 25 C, VDD 3.30 V) -- the nominal
  point of the ratified 27-corner matrix, present in both committed records
  and the corner every other one-corner receipt in this directory used.
- **Committed trees at run time**: `origin/main` @ `c0f8d911`.

## How it was run

The scratch layout and every command line are `generate.sh`'s own `run_leg`
(`sim/pex/write-margin/generate.sh`), with one addition: `--corner tt:25:3.30`
on `build`, the bounded-run selection (#339) that `run_leg` itself does not
pass. Each `klt sim` was its own foreground invocation, schematic leg first,
extracted leg second.

```bash
S=/tmp/pex-parity-437
for fam in pex-write-margin-schematic pex-write-margin-extracted; do
  python3 sim/lib/deck_adapter.py build "$fam" --corner tt:25:3.30 \
    --stage-dir "$S/$fam" --request-out "$S/$fam/request.json"

  # generate.sh step 2, verbatim: one batch job per leg, never a local grid
  klt sim "$S/$fam/request.json" \
    --backend batch --wait-for-capacity 600 \
    -o "$S/out-$fam" \
    --report-out "$S/report-$fam.json" --format json

  python3 sim/lib/deck_adapter.py reduce "$fam" "$S/report-$fam.json" \
    --request "$S/$fam/request.json" \
    --outdir "$S/out-$fam" \
    --json-out "$S/reduced-$fam.json"
done
```

Both reduces exited `0` with `overall: recorded`, `coverage_errors: []`, and
the executed `deck_sha256` equal to the request's `composed_deck_sha256`.
`recorded` is the reducer's own grading of the testbench's `RESULT:` lines,
not the engine's exit status: deck mode reports process success only, and exit
0 is never read as a measurement pass.

`--wait-for-capacity 600` was not decorative on this run: both submits
needed two attempts (`capacity_wait.attempts: 2`; waited 54.65 s schematic,
60.17 s extracted) -- each first launch was refused for fleet capacity, and
the flag waited with backoff instead of failing the step (the
`batch_no_capacity` case, 2am#6872).

## Executor identity

Read from each report's `environment.remote`, not assumed. The two legs landed
on different spot instance types; everything else matches.

| Field | Value |
|---|---|
| Provider / region / profile | `aws-batch-fleet`, `us-east-1`, `image_profile: sim` |
| Runner `klt` version | `0.10.0` (`runner_compatibility: match`) |
| Client `klt` version | `0.10.10.dev67+g7d8ee69283f6` |
| Runner `klt` features | `runner_request_features`: `required: ["decks"]`, `missing: []`, `status: "supported"` |
| Engine on the worker | `ngspice-47` (KLU direct linear solver, built 2026-12-07), `/usr/local/bin/ngspice`, `version_probe: ok` |
| Worker concurrency per unit | `concurrency: "1"` -- consistent with the pinned `num_threads=1` |
| Report schema | `schema_version: 4` |
| Job ceiling | `conservative_serial_bound`, `job_bound_s: 420`, `max_job_seconds: 3600`, `exceeds_ceiling: false` |
| `$PDK_ROOT` include resolution | resolved on the worker (`units[].host_resolved` lists both `$PDK_ROOT/gf180mcuD/libs.tech/ngspice/{design,sm141064}.ngspice`); worker `PDK_ROOT=/opt/pdk` |

| Leg | Family | Job id | Instance (spot) | Job elapsed | Unit duration | Engine exit | Capacity wait |
|---|---|---|---|---|---|---|---|
| schematic | `pex-write-margin-schematic` | `klt-sim-f02ea44cf9a7` | `m6i.4xlarge` | 12 s | 0.437 s | 0 | 54.65 s, 2 attempts |
| extracted | `pex-write-margin-extracted` | `klt-sim-593620567568` | `c7i.4xlarge` | 21 s | 0.428 s | 0 | 60.17 s, 2 attempts |

The 2026-11-14 receipts also tabulated AMI, instance id and AZ (their
schema-3 reports carry `ami_id`/`instance_id`); a schema-4 report's
`environment.remote` carries none of those fields, so none are recorded
here.

## The staged DUT is the DUT that ran

This is the gap #437 closed: a pex bench `.include`s its own DUT through
`@@REPO_ROOT@@`, and the adapter used to stage only the flat bitcell netlist.
Each request's `x_gf180_sram_adapter.staged_inputs` names the file `build`
staged, and each unit's completion record (`unit.json`, `key.includes`)
carries the sha256 of what the worker actually staged beside the deck -- the
deck-list path transports a relative include that resolves next to the deck as
part of the deck's closure, so this is the only byte-level attestation of it.

| Leg | Staged DUT (repo-relative) | sha256 (request = `unit.json`) |
|---|---|---|
| schematic | `sim/pex/access-time/dut/bitcell_6t_subckt.spice` | `fdaca12870325b40c631063a9e47496219d74b99b3d2fd47fa31adc664e77b23` |
| extracted | `sim/pex/write-margin/dut/extracted-netlist.spice` | `80133e9b2845ee8bc173ec852535eb5030b52548a504afef8ecdc234fcd84dad` |

Both equal the committed file's hash in this tree. The Curator's edge case --
the extracted leg's include resolving inside the staged unit dir -- holds: the
composed deck's `.include './sim/pex/write-margin/dut/extracted-netlist.spice'`
resolved against `units/tt_25c_3.30v/`, was staged, and ran.

| Leg | Testbench sha256 | Composed deck sha256 (= report `deck_sha256`) |
|---|---|---|
| schematic | `4f321b2570b32b8877d170575532fec5c80eec90ba8a9cca5f2e080c548fe9ad` | `d9ac051daadf7fd5b0d6ff4a3bc3206e9538a24a9a532f4b71af31415c5aa216` |
| extracted | `81b1b860f2eba1ab87b50d47fe7af91009af8bf4cc7a0c99dd12fe906fe81de8` | `09cde823ae42fb810f494d92e21fd2473f1122546407cbaf6048c2c337f83e60` |

Shared by both units: the pinned `.spiceinit` (`key.inputs`,
`e1a1d1767609427159244035b5a761f1bf43df653e7cfd0cd40a6f762829dffc`, the #338
pin) and the generated `corner.inc`
(`757b827cf2b518076eb8327571235091def2b3ad2b370c777e4fdb4e40d0aa50`). Each
worker's engine stdout opened with `Note: Compatibility modes selected: hs a`,
so the pin reached the fleet on both legs.

## Parity against the committed records

| Leg | Metric | Committed record (corner `tt_25c_3.30v`) | Fleet deck mode | Delta |
|---|---|---|---|---|
| schematic | `write_trip_voltage_v` | `1.91003` ([`20260822-093425-fc6ce30`](../pex/write-margin/records/20260822-093425-fc6ce30.md)) | `1.91003` | **exact** |
| schematic | `write_vdd_v` | `3.3` | `3.3` | **exact** |
| extracted | `write_trip_voltage_v` | `1.8778` ([`20260822-093435-fc6ce30`](../pex/write-margin/records/20260822-093435-fc6ce30.md)) | `1.8778` | **exact** |
| extracted | `write_vdd_v` | `3.3` | `3.3` | **exact** |

Both `RESULT:` lines of both legs reproduce the committed value **exactly**,
to every digit the record prints -- 4/4 record metrics, zero delta. The
derived schematic-vs-extracted figure is therefore unchanged too: at this
corner the extracted trip voltage sits 1.687 % below schematic on the deck
path, the same `delta_pct` the committed delta table carries. At `tt_25c_3.30v`
the deck-mode path and the retired launcher are the same measurement for the
pex write-margin legs.

One cross-check, for free: the schematic leg's `1.91003` is also the ratified
`write-margin` family's committed value at this corner
([`20260817-105029-ce56f59`](../write-margin/records/20260817-105029-ce56f59.md)),
as expected -- the leg is the same six devices behind a `.SUBCKT` wrapper.

### The environment moved; the number did not

The committed pex records were taken by the launcher **unpinned**: their
corner logs open with `Note: No compatibility mode selected!`. The deck path
stages the #338 pin, and both fleet streams open with `hs a`. The three
`RESULT:`-emitting families were exact across that same mode difference,
unpinned, in [`20261114-tt_25c_3.30v.md`](20261114-tt_25c_3.30v.md); this run
shows the pex write-margin bisection is too, at this corner.

Beyond the graded lines, the fleet's raw engine stdout was diffed against the
committed launcher log for each corner (`sim/pex/write-margin/corners/<record>/tt_25c_3.30v.log`).
Each pair differs in exactly three lines: the compatibility-mode note (line
2), and the retired launcher's own two-line trailer
(`=== corner: ... ===`, `=== ngspice exit status: 0 ===`), which is the
launcher's echo, not engine output. Every other line is identical -- 440 of
the 441 lines on the schematic leg and 840 of the 841 on the extracted leg,
each stream carrying the same 16 `Doing analysis` runs (2 bisection endpoints
+ 14 iterations, `wtv_bits = 14`). No singular-matrix or gmin-stepping diagnostic
appeared on the extracted leg (`.options rshunt=1e12`, see
[`../pex/README.md`](../pex/README.md)). The 69-byte engine stderr on both
legs is `Warning: m=xx on .subckt line will override multiplier m
hierarchy!` -- the `hs`-mode diagnostic, absent from the unpinned pex logs
and present beside the same mode note in the committed `hs a`-mode corpus
([`../write-margin/corners/20260817-105029-ce56f59/tt_25c_3.30v.log`](../write-margin/corners/20260817-105029-ce56f59/tt_25c_3.30v.log),
line 4). It is benign, and it is the pin's signature, not a pex finding.

## The mint gate refuses this run, by design

`generate.sh` mints each leg's record only from a full-grid `recorded`
grading. Running its mint command (`sim/lib/mint_corner_records.py`, the
`run_leg` argument shape) against these bounded gradings refused on both legs
with exit 1 and wrote nothing:

```
ValueError: request is not a full-grid request: a record claims the full
ratified 27-corner matrix, so a bounded parity run never mints one
```

That refusal is the append-only guard doing its job on real fleet output, and
it is why this receipt sits here and not under
`sim/pex/write-margin/records/`.

## What is re-derivable from committed bytes

- **The graded values.** `reduced.json` carries, per corner, the raw
  `RESULT:` lines its reducer matched (`corners[].result_lines`); the
  committed record's `tt_25c_3.30v` line is the comparison.
- **The deck bytes.** `request.json`'s `composed_deck_sha256` equals
  `report.json`'s `units[].deck_sha256`, and the testbench in this tree
  composes to those bytes (`@@REPO_ROOT@@` -> `.`); `reduce --request` fails
  closed on any difference.
- **The DUT bytes.** `request.json`'s `staged_inputs[].sha256` equals
  `unit.json`'s `key.includes[<path>]`, and both equal the committed DUT file.
- **The environment.** `report.json`'s `environment.remote` (runner and
  client versions, engine banner, PDK stamp comparison, capacity wait) and
  `unit.json`'s `key.inputs` (the pinned `.spiceinit` hash).
- **Not re-derivable:** the full-stream diff and the stderr content in
  "The environment moved" above. The per-unit engine streams
  (`stdout.bin`/`stderr.bin`) were discarded per this directory's
  committed-bytes rule (a unit graded `recorded` commits no `stdout.log`), so
  those two observations are statements about this run, checkable only
  against the raw streams, which are gone. The graded lines they concern are
  re-derivable through `result_lines`.

## Limits

- **One corner, one sample per leg.** `tt_25c_3.30v` only. Nothing here
  speaks for the other 26 ratified corners of either pex leg. The five
  ratified families needed a full-grid receipt
  ([`20261115-full-grid.md`](20261115-full-grid.md)) after their one-corner
  one; the pex legs have not had one, and the operator authorization covered
  one bounded run per leg, not a grid.
- **`generate.sh` was not run end to end.** Exercised live: step 2's per-leg
  pipeline with `run_leg`'s exact command lines, and the mint command's
  fail-closed gate. Not exercised: step 1 (`dut/generate.sh`), the 27-corner
  grid (`run_leg` passes no `--corner`), a successful mint, or step 3
  (`compare_records.py`). A full run is 54 units and mints two records.
- **Generator parity on fixed DUT bytes, not extraction freshness.** The
  extracted leg ran the committed `write-margin/dut/extracted-netlist.spice`,
  last written by `4e9b42aa` (2026-08-22, the #106 re-run), whose
  `extract-report.json` records `klt_version: 0.2.0` and an input hash equal
  to the bitcell GDS as currently committed (`provenance.input.content_hash`
  = `sha256:53d2b7aa...` = `sha256sum layout/bitcell/sram_bitcell_6t.gds`). The
  runner's `klt` is 0.10.0, and `sim/pex/README.md` already records that the
  extracted series R moved between klt 0.2.0 and 0.8.0/0.9.0 on the
  access-time legs. A step-1 re-extraction would therefore be expected to
  move the extracted value; this receipt says nothing about that, and
  re-extraction is out of #437's scope.
- **The worker's PDK revision is not verifiable from the report**, as in
  every earlier receipt: `pdk_stamp_comparison: not_comparable`
  (`worker_stamp_unavailable`), `models_lib_comparison: not_comparable`
  (`runner_hash_unavailable`), worker diagnostic `pdk root or variant unknown
  on worker`. The exact agreement with the committed records is the only
  evidence the worker resolved equivalent models.
- **Spot instances, a different ngspice build.** `ngspice-47` built
  2026-12-07 on `m6i.4xlarge` (schematic) and `c7i.4xlarge` (extracted)
  versus whatever the 2026-08 record host ran. The bisection's 14-bit
  resolution (`VDDC/16384`, about 201 uV at 3.30 V) is the smallest step this
  measurement can express, so "exact" here means exact to that grid.

## Files in `20261221-pex-write-margin/`

Committed per this directory's committed-bytes rule: per leg, `request.json`,
`report.json`, `reduced.json` (with `corners[].result_lines`) and the
`corner.inc`; no `stdout.log`, because both units graded `recorded`. One
addition to the five core files, specific to what #437 fixed: each unit's
`unit.json`, because a pex leg's DUT rides the deck's include closure rather
than `decks[].inputs[]`, and `unit.json` is the report tree's only record of
which DUT bytes the worker staged.

| File | What |
|---|---|
| `pex-write-margin-schematic/request.json` | the bounded deck-list request as submitted (its `units/` scratch is not committed; `x_gf180_sram_adapter` carries the testbench, composed-deck, pinned-spiceinit and staged-DUT sha256) |
| `pex-write-margin-schematic/report.json` | `klt sim`'s deck report, including `environment.remote` and `worker_environment` |
| `pex-write-margin-schematic/reduced.json` | `deck_adapter.py reduce --request` output (the grading; carries the matched `RESULT:` lines) |
| `pex-write-margin-schematic/tt_25c_3.30v/corner.inc` | the generated corner include the deck pulled in |
| `pex-write-margin-schematic/tt_25c_3.30v/unit.json` | the worker's completion record: `key.deck_sha256`, `key.inputs` (pinned `.spiceinit`) and `key.includes` (the staged `.SUBCKT`-wrapped bitcell) |
| `pex-write-margin-extracted/request.json` | the bounded deck-list request as submitted (same shape; `staged_inputs` names the extracted netlist) |
| `pex-write-margin-extracted/report.json` | `klt sim`'s deck report, including `environment.remote` and `worker_environment` |
| `pex-write-margin-extracted/reduced.json` | `deck_adapter.py reduce --request` output (the grading; carries the matched `RESULT:` lines) |
| `pex-write-margin-extracted/tt_25c_3.30v/corner.inc` | the generated corner include the deck pulled in (byte-identical to the schematic leg's) |
| `pex-write-margin-extracted/tt_25c_3.30v/unit.json` | the worker's completion record: `key.deck_sha256`, `key.inputs` and `key.includes` (the staged extracted netlist, `80133e9b...`) |
| `<family>/<corner-id>/stdout.log`, `<family>/<corner-id>/stderr.bin` | the worker's engine streams -- only for units not graded `recorded` (none committed) |

Timestamp / author: 2026-12-21, agent-builder (issue #437).
