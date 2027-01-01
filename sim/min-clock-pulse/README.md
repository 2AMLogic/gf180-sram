# sim/min-clock-pulse — minimum clock pulse width (issue #328)

The shortest `CLK` high and low width at which the macro still completes a
correct write and read, per corner. Each width is found with the other phase
held at 10 ns. `spec/area-clock-pulse-power-decision.md` asks for these numbers
with no pass threshold. They are not a cycle time.

## Result

| Corners | Min `CLK` high | Min `CLK` low |
|---|---|---|
| `ff/3.300V/-40C`, `ff/3.630V/-40C` | 4 ns (grid floor) | 4 ns (grid floor) |
| the 20 corners not listed here | 6 ns | 4 ns (grid floor) |
| `tt/2.970V/125C`, `ss/2.970V/25C`, `ss/3.300V/125C`, `ss/3.630V/125C` | 8 ns | 4 ns (grid floor) |
| `ss/2.970V/125C` | 8 ns | 6 ns |

The grid has 2 ns steps and starts at 4 ns. Nothing shorter was run, so a
minimum at the grid floor may be lower. Every corner passes at every swept high
width from 8 ns up.

**A corner's two minima are not usable together.** Applied as a pair at the
layout-derived bit-line load, they fail at 9 of 27 corners
([`sim/clk-pattern`](../clk-pattern/README.md)). The Liberty `min_pulse_width`
tables state one pair per corner that was recorded passing together: the two
minima at 18 corners, and a pair with one or both widths longer at the other 9
(issue #1104; "The `CLK` widths" in
[`../../views/README.md`](../../views/README.md)).

Three runs of the whole grid give this same table, corner for corner. Each has
243 corner-runs, 212 PASS and 31 FAIL. The failures are the widths below the
minimum.

| Record | Netlist | Bit-line load |
|---|---|---|
| [`20261226-022307-4771ff4c`](records/20261226-022307-4771ff4c.md) | since #869 | layout-derived |
| [`20261222-123251-f385d44c`](records/20261222-123251-f385d44c.md) | since #869 | 20 fF stand-in |
| [`20261115-010427-185a422`](records/20261115-010427-185a422.md) | before #869 | 20 fF stand-in |

## What is swept

The circuit and stimulus are those of `sim/macro-smoke`, imported from its
`smoke.py`. `klt sim`'s corner axes are PVT only, so each grid point has its own
generated deck and request. Two sweeps share the 10 / 10 ns baseline, which
makes 9 variants:

| Sweep | Swept | Held | Variants |
|---|---|---|---|
| High | `clk_high` = 4, 6, 8, 10, 12, 14 ns | `clk_low` = 10 ns | `h04_l10` … `h14_l10` |
| Low | `clk_low` = 4, 6, 8, 10 ns | `clk_high` = 10 ns | `h10_l04` … `h10_l10` |

`smoke.py`'s fixed stimulus times suit a 10 / 10 ns clock and would give a false
minimum at other widths. `pulse.py` derives them per variant instead:
`PERIOD = high + low`, `SAMPLE = high − 1.0`, `SETUP = min(6.0, low − 1.0)`. Each
deck's header states them. At 10 / 10 ns they equal `smoke.py`'s, and the deck's
circuit lines are those of `tb_macro_write_read.klt.spice`.

The default decks put the 20 fF stand-in on each bit line. `gen-klt --load
layout` (issue #1010) writes the same grid with the load of
`sim/pex/bitline-load/bitline-load.json`: the extracted wire capacitance to
`VSS` plus one off access device per replaced row. Each such deck names that
file and its sha256. Bit-line series resistance is not modelled.

| File | What |
|---|---|
| `pulse.py` | `gen-klt` writes the decks and requests, `check-klt` grades one variant's report, `grade-set` folds all nine into the per-corner minimum |
| `testbench/tb_min_clk_<h>_<l>.klt.spice`, `requests/min_clk_<h>_<l>.json` | one deck and one 27-corner request per grid point (generated); `_blload` marks the layout-derived load |
| [`../macro-smoke/testbench/sram_256x32.noarray.spice`](../macro-smoke/testbench/sram_256x32.noarray.spice) | the DUT every deck includes |
| `records/`, `netlist-snapshots/<record-id>.<variant>.spice` | append-only records and the decks as run |
| `corners/<record-id>/` | raw output of the two 20 fF records. Later runs are in the artifact store ([manifests/README.md](../../manifests/README.md)) |
| [`../lib/test_min_clock_pulse.py`](../lib/test_min_clock_pulse.py) | offline tests (`npm test`) |

## Grading

`check-klt` passes a corner when all 7 sampled words match and no bit is
undefined. A bit is defined within 20 % of a rail at that corner's own VDD
(`sim/lib/klt_bench.py`). A corner `klt sim` did not measure is OPEN, never
FAIL.

`grade-set` takes each variant's report once. The minimum on an axis is the
smallest width that passes with no failing or unmeasured width above it. A
passing width below that is printed as a note. An axis prints `>= <width>` when
the grid does not bracket the minimum and `OPEN` when a width is unmeasured or
none passes.

Both commands refuse a report that repeats a `corner_id` (exit 1, nothing
graded), because the result would depend on row order. `grade-set` also refuses
a missing, repeated or off-grid variant, reports with different corner sets, and
a mix of the two loads. A report with fewer corners is valid.

## Re-run

The three runs took 22 to 29 CPU-hours each, 5 to 7 minutes per corner-run on
average, so the grid goes to the batch fleet:

```bash
python3 sim/min-clock-pulse/pulse.py gen-klt
klt sim --batch-set sim/min-clock-pulse/requests/min_clk_h??_l??.json \
  --wait-for-capacity 600 --max-in-flight 4 --hosts 9 --max-units-per-job 3 \
  -o <outdir> --format json
python3 sim/min-clock-pulse/pulse.py check-klt <outdir>/min_clk_h08_l10/report.json
python3 sim/min-clock-pulse/pulse.py grade-set <outdir>/min_clk_*/report.json
```

For the layout-derived load, use `gen-klt --load layout` and the
`min_clk_h??_l??_blload.json` requests.

To probe one corner locally, copy `requests/min_clk_h10_l10.json`, reduce it to
process `tt`, `vvdd` `[3.3]` and temperature `[25]`, run `klt sim <copy>
--backend local -o <dir>` and grade it with `check-klt`. It must pass, as the
macro-smoke baseline does.
