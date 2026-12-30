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
`runner_model_library_closure`. When a resume report lists
`environment.remote.run.jobs`, each measured corner's `job_id` must name an
observed record that lists the corner. An earlier job may also list a corner
that it skipped. Missing producer evidence prevents credit for the report.

Every request pins ngspice to the `set` lines of `deck_adapter.SPICEINIT_TEXT`
through `options.ngspice_init`
([decision](../../spec/environment-pin-decision.md)). Each worker that supplies
a measured row must record those lines (`worker_environment.ngspice_init`).
When KLT reports a lost shard, failed job, timeout or other recognized skip
with no engine result or measured values, the row is OPEN with KLT's reason.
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

The KLT client and the worker build must both emit
`model_library_closure`. Commit `f3c51ea0` does; release `v0.10.16` does not,
and its reports are rejected.

```bash
python3 sim/write-pulse/writemargin.py gen-klt
PDK_ROOT=<pdk root> klt sim --batch-set sim/write-pulse/requests/wrmargin_*.json \
  --backend batch --wait-for-capacity 600 -o <outdir> --format json
python3 sim/write-pulse/writemargin.py check-klt <outdir>/*/report.json
```

**Criterion 3 is OPEN.** The corrected fixture still needs its 54 nominal
corner/clock results. Closure also requires Monte Carlo evidence for the far
cell under the delivered drive, as described in
[section 3 of the clock-pulse decision](../../spec/clock-pulse-bound-decision.md#3-the-wordline-pulse-at-the-minimum-high-width).
The [historical record](records/20261230-091500-a6e0c751.md) reported 54 passes
and 1.188 V from a fixture with a shared high-side resistor and an added
far-cell load. `check-klt` rejects its reports against the current decks.
Offline tests: `sim/lib/test_write_margin_delivered.py`.
