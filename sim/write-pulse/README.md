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
on the line that goes low for the write. Headroom is the highest floor that
still writes minus the lowest level the actual low line reaches.

Each write samples one enabled bit per combination of prior and target data.
The first write to each address has unknown prior data. In the masked write
to A7 (op 5), the bench replays both bit 16 (1→1, BL67/BLB67) and bit 17
(0→1, BL71/BLB71). Both observers start at 0 and both contribute to the row
verdict and minimum headroom. The low-line floor advances in steps of 0.10 × VDD
up to 0.20 × VDD, then in steps of 0.025 × VDD up to 0.65 × VDD. The first
(floor 0) trial takes the actual low line unclipped, undershoot included; if
it is the only trial that writes, no headroom is resolved and the case is OPEN.

`writemargin.py check-klt` verifies the deck, DUT and extracted row hashes
and checks `environment.models_lib_sha256` against the pinned open_pdks
`gf180mcuD` device model. That one file holds every process section, so the
grader also requires each corner's `process_sections` to equal the committed
request's mapping, and `process_section_lib_sha256` to be the pinned digest. A
report that lacks either (a `klt` too old to record them) is rejected.
The netlist digests do not cover the `.meas` cards, so the report's
`environment.request_identity` must also match the committed request.
Published headroom is rounded down to 1 mV. With a valid preset, a zero-floor
cell that settles back to its old state is a failed write, including when the
DUT's low line stays above VDD/2 or a wordline crossing is absent. A corner
that `klt` marks `error` only because far-cell wordline crossings were never
reached (engine exit 0, no other error) is still graded, so a wrong readback
word or a failed write stays FAIL. Any other `error` corner is OPEN.

```bash
python3 sim/write-pulse/writemargin.py gen-klt
PDK_ROOT=<pdk root> klt sim --batch-set sim/write-pulse/requests/wrmargin_*.json \
  --backend batch --wait-for-capacity 600 -o <outdir> --format json
python3 sim/write-pulse/writemargin.py check-klt <outdir>/*/report.json
```

**Current status: OPEN** pending evidence from the corrected fixture.
The [historical record](records/20261230-091500-a6e0c751.md) reported 54 passes
and 1.188 V from a fixture with a shared high-side resistor and an added
far-cell load. `check-klt` rejects its reports against the current decks.
Offline tests: `sim/lib/test_write_margin_delivered.py`.
