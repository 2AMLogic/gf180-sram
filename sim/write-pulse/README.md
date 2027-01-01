# sim/write-pulse — the write pulse at the stated CLK bounds (issue #1006)

`spec/clock-pulse-bound-decision.md` states minimum `CLK` widths. The 2 ns
write margin applies at the row driver's input (`sim/wordline-rc`) or the cell
wordline (`sim/write-margin`), and `sim/clk-pattern` measures `wl_en`, upstream
of both. This bench measures the two downstream points.

It is the `sim/macro-smoke` reduced-array macro at the layout-derived bit-line
load. In each of the three write cycles (ops 1, 2 and 5; rows 41, 15 and 41) it
measures the interval when both selected `rowdrv` inputs exceed threshold
(`ph5` and `pl1` for row 41, `ph1` and `pl7` for row 15) and the pulse on
`WL41` / `WL15`, at 10 %, 50 % and 90 % of VDD.

Two clocks are run at each of the 27 corners (54 corner-runs):

| Source | Clock |
|---|---|
| `liberty` | the (high, low) pair of the corner view's `min_pulse_width` |
| `high` | the corner's per-corner `CLK` high minimum, `CLK` low at 10 ns |

`check-klt` verifies the report's netlist SHA-256 and the closure hashes for
the variant deck and its included DUT against the files in `testbench/`.
Missing or mismatched identity evidence causes the command to refuse the
report. Those hashes describe the files before any run-time replacement, so a
report that declares `environment.netlist_overrides` or `environment.stimulus`
is also refused. Rows are matched on their reported process, supply and
temperature; a disagreeing `corner_id`, a repeated corner or a corner outside
the variant refuses the report. `check-klt` also prints the KLT corner status alongside each verdict.
Only a `pass` solve can supply evidence. Any other or missing status is
OPEN. For a passing solve, missing Q samples are OPEN and a fully sampled
word mismatch is FAIL.

Each width uses the first rise and fall at that level between the write's
rising CLK edge (inclusive) and the next rising edge (exclusive). Both
crossings must exist in that window, with the rise first. The `drv` probe uses
the lower of the two input voltages, so its interval starts when the later
input crosses the threshold and ends when the first input falls below it.
Each probe subtracts its fraction of VDD from the measured voltage and
interpolates the analog zero crossings. For each write and probe, the 90 %
interval must lie inside the 50 % interval, and that inside the 10 % one.
Crossings outside that nesting invalidate the widths at all levels for the
probe. The printed 10/50/90 % widths are the shortest across all three writes
at each probe and level. A dash means the set of writes lacks a valid width
at that level.

With matching Q samples, a clock is PASS when all widths are valid and each
write holds both driver inputs above 50 % of VDD for at least 2 ns. A shorter
overlap is OPEN and needs a margin run at the measured width. Missing pulse
evidence is OPEN. The far-cell bench drives both row-driver inputs with the
same ideal 2 ns pulse and uses ideal bit-line sources. The 10 % and 90 % widths
describe the delivered pulse shape. A direct margin measurement under that
waveform would also capture the effect of its slew. A PASS therefore does not
show write margin: the far-cell bench also holds its bit-line differential
through the wordline decay and has a floating cell VSS
(`spec/clock-pulse-bound-decision.md` section 3).

```bash
python3 sim/write-pulse/writepulse.py gen-klt
PDK_ROOT=<pdk root> klt sim --batch-set sim/write-pulse/requests/wrpulse_*.json \
  --wait-for-capacity 600 -o <outdir> --format json
python3 sim/write-pulse/writepulse.py check-klt <outdir>/*/report.json
python3 scripts/store_artifacts.py write-pulse <record-id> <outdir> --skip-committed --note "..."
```

**Collected**: [`records/20261230-050300-e6bbf31a.md`](records/20261230-050300-e6bbf31a.md) has
all 54 corner-runs (54 PASS). A PASS is a pulse-width and readback check, not
a write-margin result (margin is the separate collection below). Records are
append-only. Offline tests: `sim/lib/test_write_pulse.py`.

The record's reports are in the artifact store
(`manifests/artifacts/write-pulse-20261230-050300-e6bbf31a.manifest.json`).

## Write margin at the far cell

`writemargin.py` adds observers to each write-pulse deck, without loading the
DUT: copies of the selected row driver's inputs drive the extracted centre-fed
row at 15 ohm/sq. Grounded test cells take their two access gates from the
taps of the row's own far cell without adding row load. BL uses `WL0__t120`
and BLB uses `WL0__t19` for both write polarities. Each cell sees the DUT's
bit-line waveforms through its own series resistors, with a ladder of floors
applied to the copied waveform before the low line's 111.1 ohm resistor.
Source-side low-line headroom is the highest floor that still writes minus
the minimum voltage measured on the DUT's low line during the write cycle.
The voltage at the cell terminal also reflects the instantaneous drop across
the series resistor.

All BL and BLB ports of the extracted row replicas are held at VDD. The
replicas supply the wordline waveforms with that fixed bit-line bias. Only
the grounded test cells replay the switching DUT bit lines. The DUT write
driver discharges lumped capacitance, and the series resistors carry only
the individual test cell's current.

The first write to each address samples one enabled bit per target value
with unknown prior data. In the masked write
to A7 (op 5), the bench replays both bit 16 (1→1, BL67/BLB67) and bit 17
(0→1, BL71/BLB71). Both observers start at 0 and both contribute to the row
verdict and minimum headroom. The low-line floor advances in steps of 0.10 × VDD
up to 0.20 × VDD, then in steps of 0.025 × VDD up to 0.65 × VDD. The first
(floor 0) trial takes the actual low line unclipped, undershoot included; if
it is the only trial that writes, no headroom is resolved and the case is OPEN.

`writemargin.py check-klt` verifies the deck, DUT, extracted row and
measurement request. For each corner it checks the requested process
sections and the hash of the pinned `sm141064.ngspice` library. Those sections
load the transistor parameters from `sm141064.spice`, so the grader also
requires that file's hash in each selection's `model_library_closure`.
For batch runs it checks the producing job's `runner_models_lib_sha256` and
`runner_model_library_closure`. For each measured row, the same job must
carry KLT's worker or receipt verification of the staged deck and all its
includes (`netlist_closure_verified_by`). When a resume report lists
`environment.remote.run.jobs`, each measured corner's `job_id` must name an
observed record that lists the corner. An earlier job may also list a corner
that it skipped. Missing producer evidence prevents credit for the report.

Every request pins ngspice to the `set` lines of `deck_adapter.SPICEINIT_TEXT`
through `options.ngspice_init`
([decision](../../spec/environment-pin-decision.md)). Each worker that supplies
a measured row must record those lines (`worker_environment.ngspice_init`).
When KLT reports a lost shard, failed job, timeout or other recognized skip
with no engine result or measured values, the row is OPEN with KLT's reason.
The same rule applies when KLT withholds a worker's measurements because
its PDK stamp differs or cannot be compared.
A job that returned no corner IDs supplies no evidence. The grader checks
and publishes the other workers' rows, including any measured failures.

Published headroom is rounded down to 1 mV. A case with positive headroom
below 1 mV is OPEN, so every PASS publishes a positive bound. A corner whose
measured VDD differs from its `supply_v.vvdd` by more than 1 mV is OPEN with
both voltages; other corners are graded as usual. The limiting-write columns
name a failed or unresolved case when there is one. With a valid preset, a zero-floor
cell that settles back to its old state is a failed write, including when the
DUT's low line stays above VDD/2 or a wordline crossing is absent. A corner
with a completed transient can carry a `not_reached` result for each missed
wordline crossing. The pulse width is then unknown, but an independently
measured wrong word or failed baseline write still yields FAIL. A KLT error
or an unexplained missing crossing leaves the corner OPEN.

**Collected**: [`records/20270101-060539-30e244e5.md`](records/20270101-060539-30e244e5.md)
has all 54 rows (54 PASS, nominal devices). The smallest headroom is at least
1.188 V, at `ss/2.970V/25C` on its 8 / 4 ns Liberty pair. Criterion 3 stays
OPEN for device mismatch (next section). The
[earlier record](records/20261230-091500-a6e0c751.md) used a fixture with a
shared high-side resistor and an added far-cell load. `check-klt` rejects its
reports against the current decks. Offline tests:
`sim/lib/test_write_margin_delivered.py`.

The grader needs a klt that reports each corner's process sections and model
files: tag `v0.10.17` or later. The fleet's `sim` image had 0.10.9 on
2027-01-01, and a `klt sim --backend batch` report from it
[was refused](../../manifests/artifacts/write-pulse-20270101-041613-226b5583-probe.summary.md).
The collection therefore ran `klt sim --backend local-parallel` inside
`repo-script` batch jobs. [`fleet_nominal.sh`](fleet_nominal.sh) is the
payload, and [`requirements-fleet.txt`](requirements-fleet.txt) pins the klt
each job installs in its own venv. From a fleet worker, with this checkout's
commit pushed:

```bash
python3 sim/write-pulse/writemargin.py gen-klt
<2am>/infra/aws/repo-script-submit.py --source-dir . --issue 1006 \
  --script sim/write-pulse/fleet_nominal.sh \
  --requirements sim/write-pulse/requirements-fleet.txt \
  --image-profile sim --needs tool:ngspice --needs pdk:gf180mcuD \
  --shard "h06_l10" --shard "h06_l04" --shard "h08_l06 h08_l10" \
  --shard "h04_l04 h04_l10 h08_l04 h10_l06" \
  --output fleet-out --max-launch-attempts 2 --wait-for-capacity 600 --out <outdir>
python3 sim/write-pulse/writemargin.py check-klt <outdir>/s*/files/fleet-out/*/report.json
```

A `local-parallel` report names no batch job. Store each shard's `run.json`
with it: that file records the commit, image and instance, and a digest of the
`fleet-out` tree the job produced. Once the `sim` image carries a capable klt,
`klt sim --batch-set sim/write-pulse/requests/wrmargin_*.json --backend batch
--wait-for-capacity 600` collects the same rows with the job ids in the
reports. Follow the [image rollout](https://github.com/2AMLogic/klayout-tools/issues/12319)
and [worker evidence verification](https://github.com/2AMLogic/2am/issues/10621).

## Device mismatch under the delivered drive

**Collection status: partial. Two of six populations are complete and the
other four are partly measured.**
[`records/20270101-135340-601d59b4.md`](records/20270101-135340-601d59b4.md) reduces
the whole campaign. It includes the two earlier collections,
[`records/20270101-075146-157f4f2f.md`](records/20270101-075146-157f4f2f.md) and
[`records/20270101-103346-8504e8a7.md`](records/20270101-103346-8504e8a7.md). The first has both
offered clocks at `ss/2.970V/25C`, the corner with the lowest nominal
headroom. Every measured mismatch draw is written: 200 of 200 at the 8 / 4 ns
Liberty pair and 200 of 200 at 8 / 10 ns, with at least 1.114 V of
headroom. The mismatch-off controls reproduce the
[nominal rows](records/20270101-060539-30e244e5.md) and every disabled-write
control fails to write. At `ss/2.970V/125C` the sample is partial:
168 of the 200 requested draws are measured at the 10 / 6 ns Liberty pair and
184 of 200 at 8 / 10 ns. All of them are written, with at least 1.262 V.
At `tt/3.300V/25C` the sample is partial too:
40 of 200 at the 6 / 4 ns Liberty pair and 24 of 200 at 6 / 10 ns, all
written, with at least 1.485 V. At both corners the mismatch-off controls
reproduce the nominal rows and every measured disabled-write control fails
to write. The rest of those four populations
has no draws. They use the same stage and seed, so a later
collection adds their blocks and reduces them together with the stored ones.
The [54-row pulse record](records/20261230-050300-e6bbf31a.md) establishes
readback and driver-input overlap at the two offered clocks.

Each draw represents **one grounded, six-transistor far cell** tested on
all six writes and all 21 floors. The macro, extracted row and bit-line
drivers use nominal devices at the selected PVT. The eight MC top decks
each include the corresponding corrected nominal deck and the same
[observer circuit](testbench/tb_wrmargin_mc_observers.spice). Every new
trial connects to the nominal bench's ideal waveform copies through its own
111.1 ohm resistors. It inherits the schematic storage nodes, fixed bit-line
bias on the row replicas, lumped DUT load and prior-state limitations of
the nominal bench.

KLT draws two independent Gaussian coefficients per transistor using
`monte_carlo.injected`. Their standard deviations are the pinned GF180
`fets_mm` wrapper's `par_vth` and `par_k` for the device type. The observer
uses the wrapper's effective-area scaling and applies the results to
`delvto` and `mulu0`. All copies of the same transistor consume the same
two named coefficients for that sample. The [fixture test](../lib/test_delivered_margin_mc.py)
reads both parameters back from ngspice's six primitives in two differently
biased floor trials. It also checks every trial's connection to the shared
cell definition. With the pinned PDK installed, this command regenerates the decks.

```sh
python3 sim/write-pulse/margin_mc.py gen-klt \
  --model "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.spice"
```

The default plan runs both offered clocks at every corner tied for the lowest
published nominal headroom or with a measured nominal failure. It also runs
both clocks at `tt/3.300V/25C` as a typical reference and at `ss/2.970V/125C`,
where the 10/6 ns Liberty pair differs from the 8/10 ns high-minimum clock.
Each corner and clock has its own population of 200 independent cell draws,
four mismatch-off controls and 100 independently seeded negative controls.
The negative control preserves the cell preset and disables the write
wordline at the observer. The grader checks the measured enable setting.
The base seed, corner, clock and kind identify the request seed. For each
completed transient the grader replays the sample seed and compares all
twelve expected coefficients with their ngspice measurements. It accepts a
relative difference of at most 5 parts per million at the simulator’s output
precision and requires exact zeros for mismatch-off controls.

Use the Python environment of the collection KLT (`f3c51ea0` supports both
the model-closure evidence and the seed replay), with its `yield` extra.
Stage requests in a fresh scratch directory inside the source checkout. They
reference the tracked testbenches so KLT retains all deck and include names
in its report. For replay, restore the stage at its original path relative
to the same revision.

**Through `repo-script` jobs** (the route in use while the `sim` image's own
klt is too old). One solve takes 6 to 16 minutes and a job has one hour, so
`stage --block 16` splits each population into requests of at most 16 draws.
Each block has its own seed, derived from the base seed, corner, clock, kind
and block number, so the blocks of a population are independent draws and a
draw is identified by its block and sample index. `shards` prints one
argument list per job. A job solves at most two blocks, one after the other.
[`fleet_mc.sh`](fleet_mc.sh) is the payload. It stages the point again on the
instance, at the same path, because the deck path a request names is part of
its identity. `nominal` below holds the objects of the
[nominal record](records/20270101-060539-30e244e5.md) as stored, each `sNN/`
with its `run.json`, `status.json` and `files/`.

```sh
set -e
python3 scripts/store_artifacts.py --preflight
mc=.artifact-scratch/write-pulse-mc   # fleet_mc.sh stages at this path too
python sim/write-pulse/margin_mc.py stage "$mc/stage" --seed 20261230 --block 16 \
  --nominal "$nominal"/*/s*/files/fleet-out/*/report.json
python sim/write-pulse/margin_mc.py shards "$mc/stage"   # one --shard per line
<2am>/infra/aws/repo-script-submit.py --source-dir . --issue 1006 \
  --script sim/write-pulse/fleet_mc.sh \
  --requirements sim/write-pulse/requirements-fleet.txt \
  --image-profile sim --needs tool:ngspice --needs pdk:gf180mcuD \
  --shard "<line>" --shard "<line>" \
  --output fleet-out --max-launch-attempts 2 --wait-for-capacity 600 \
  --out "$mc/fleet/<group>"
python sim/write-pulse/check_margin_mc.py "$mc/stage" "$mc/fleet" \
  --nominal "$nominal"/*/s*/files/fleet-out/*/report.json --out "$mc/results"
```

A `local-parallel` report names no batch job. The grader takes one as fleet
evidence only where `repo-script-submit.py` collected it: under a job's
`files/`, beside that job's `run.json` and `status.json`. It recomputes the
digest of the output directory and compares it with the one the job recorded
in `run.json`. The job then stands as the producer of every corner in the
report. A report copied out of its job's output, an output with a changed or
added file, and an output the job did not write are all refused. A job that
was interrupted, timed out or failed is run again from scratch, so its
partial output is passed over and its block stays uncollected. The grader
finds each block's report under the directory given, in any group, and
refuses a block collected twice. Groups submitted at different times
therefore reduce together, and a later group can add the blocks still
missing. The same rule lets `stage --nominal` and the control check read the
`repo-script` nominal reports.

**Through `klt sim --backend batch`**, once the `sim` image carries a capable
klt. `nominal` is then the output directory of a nominal batch set collected
the same way. Without `--block` a population is one request, which klt
splits across jobs itself.

```sh
mc=.artifact-scratch/write-pulse-mc
python sim/write-pulse/margin_mc.py stage "$mc/stage" \
  --nominal "$nominal"/*/report.json --seed 20261230
klt sim --batch-set "$mc"/stage/requests/*.json --backend batch \
  --wait-for-capacity 600 --max-in-flight 2 -o "$mc/out" \
  --report-out "$mc/batch-set.json" --format json
python sim/write-pulse/check_margin_mc.py "$mc/stage" "$mc/out" \
  --nominal "$nominal"/*/report.json --out "$mc/results"
```

For an incomplete nominal collection, `stage --point 'ss/2.970V/125C' liberty`
selects one explicit population. Repeat `--point` to select more. The limiting
nominal corner remains unknown while rows are OPEN. The stage records the
selection method in `campaign.json`. For a nominal selection, the grader
recomputes the points from the nominal reports it uses to grade the controls.
If the selected points change, restage from the updated reports. For either
method the request files must match the manifest's points and populations.
Interrupted batch sets can resume in the same output directory. To grade a
partial collection, run the reduction on the reports that returned.

`results/draws.json` accounts for every requested index, seed, producing job
when observed, and all six case verdicts for each graded draw. In a `--block`
stage each draw also carries its block, and the population lists one report
digest per block. The recorded digests identify the exact report bytes used
to grade both nominal and mismatch results. Each measured row must trace to
a producing fleet job: the batch job a `klt sim --backend batch` report
names, or the `repo-script` job whose recorded output holds the report.
`results/summary.md` gives the coverage, both control checks, the `klt yield`
figures and one row per collected draw as tables for the record.
The macro readback qualifies the drive for each cell draw. A wrong word or
missing bit makes the draw OPEN for yield. The record retains the readback
verdict, each observer case and the minimum headroom when all six cases pass.
At least two measured mismatch-off draws are required. All requested
mismatch-off draws must agree exactly on each case at the published
millivolt resolution. Their common result must reproduce the corrected
nominal verdict, decisions and floors, with at most 1 mV difference per
case from nominal. The disabled-write control must show a failed baseline
write.

Each corner and clock needs at least two measured mismatch draws and two
measured disabled-write draws for `klt yield` to compare empirical yields.
Clocks meeting those requirements and both control checks contribute to
`results/samples/` and `results/yield-reports/`. Each point in `draws.json`
names its yield measurement or gives a reason it is unavailable.

- With at least two numerical mismatch headrooms, `far_cell_headroom` uses
  the minimum across all six cases, rounded down to 1 mV. Its inclusive
  0.001 V limit tests a strictly positive published bound. Measured
  failures enter the empirical denominator through `failed_unmeasurable`.
- With fewer than two numerical headrooms, `far_cell_positive_headroom`
  grades the binary outcome for each measured draw. PASS contributes 1 and
  FAIL contributes 0 to both the mismatch and disabled-write samples. The
  inclusive limit is 1. Read the empirical Clopper–Pearson interval for
  this dimensionless outcome. A voltage fit is unavailable at this clock.

Both forms count OPEN or missing draws in `errored`, outside the empirical
denominator. Every population retains its PASS, FAIL and OPEN counts.
Exit 0 requires a verdict for every requested draw, matching controls and
a detectable yield degradation at each selected clock. For an explicit
selection this status applies only to the named points. Exit 2 flags an
open draw or unmet yield requirement. Older stages can still publish
per-clock results. Their selection is marked `unrecorded` and the grader
exits 2 because their coverage is unverified.

Store the staged requests, batch output and reduction with
`scripts/store_artifacts.py write-pulse-mc <record-id> "$mc" --skip-committed`.
The append-only collection record must identify that manifest, the actual
coverage, both controls and the per-population statistics. These populations
measure sampled cell headroom at specific uniform clocks. Array yield and a
numeric target yield remain outside the claim.
