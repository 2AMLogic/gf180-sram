# sim/min-clock-pulse — minimum clock pulse width (issue #328)

The "Minimum clock pulse" row of `spec/area-clock-pulse-power-decision.md`
("shortest `CLK` high/low width at which the macro still completes a correct
read/write, per corner", status *not yet measured*): this directory is that
measurement. It is not a pass threshold, a cycle-time claim, or Liberty
content (#200); the spec's status table is dated and stays as is.

## What is swept

The same reduced-array macro bench as `sim/macro-smoke` (identical `OPS`
table, `reduced_array()` and 20 fF bit-line stand-in, imported from
`smoke.py` per the `access_power.py` pattern — pinned by
`sim/lib/test_min_clock_pulse.py`), with `(clk_high, clk_low)` as
generator arguments. `klt sim`'s corner axes are PVT only, so the swept axis
lives outside the request: one generated body + request per grid point, the
`sim/wordline-rc/` shape. Two 1-D sweeps sharing the 10/10 ns baseline
(9 variants, not 10; **2 ns resolution, deliberate**):

| Sweep | Swept axis | Held | Variants |
|---|---|---|---|
| High | `clk_high` ∈ {4, 6, 8, 10, 12, 14} ns | `clk_low` = 10 ns | `h04_l10` … `h14_l10` |
| Low | `clk_low` ∈ {4, 6, 8, 10} ns | `clk_high` = 10 ns | `h10_l04`, `h10_l06`, `h10_l08`, (`h10_l10` = baseline) |

The grid brackets **above** 10 ns on purpose: the control chain at
`ss_125c_2.97v` already needs 7.78 ns (write) / 8.68 ns (read) of the high
phase (`sim/macro-smoke/records/20261018-082301-37ba562.md`), so a grid
stopping at 10 ns would report "no passing width" at the slow corners without
having bracketed them.

`smoke.py`'s timing constants are not parameterised on pulse width and would
fabricate a false minimum if swept naively (`SAMPLE = 9.0` ns is only a valid
probe time while `CLK_HIGH > 9.0`; `SETUP = 6.0` ns must sit inside the low
phase). `pulse.py` **derives** them per variant instead —
`PERIOD = high + low`, `SAMPLE = high − 1.0`, `SETUP = min(6.0, low − 1.0)` —
and stamps them in each generated body's header. At (10, 10) they reproduce
smoke.py's exactly and the body is line-for-line `tb_macro_write_read.klt.spice`.

| File | What |
|---|---|
| `pulse.py` | `gen-klt`: all bodies + requests; `check-klt`: grade one variant's report per corner; `grade-set`: fold variants → per-corner minimum |
| `testbench/tb_min_clk_<h>_<l>.klt.spice` | one body per grid point (generated) |
| [`../macro-smoke/testbench/sram_256x32.noarray.spice`](../macro-smoke/testbench/sram_256x32.noarray.spice) | the stripped DUT every body includes (the macro-smoke bench's file; no copy here) |
| `testbench/tb_min_clk_<h>_<l>_blload.klt.spice`, `requests/min_clk_<h>_<l>_blload.json` | the same grid at the layout-derived bit-line load (below) |
| `requests/min_clk_<h>_<l>.json` | one 27-corner request per grid point (generated) |
| [`../lib/test_min_clock_pulse.py`](../lib/test_min_clock_pulse.py) | offline grader tests and the scenario table used to build their stub reports (`npm test`) |
| `corners/<record-id>/` | per-corner logs + the `klt-sim-report.json` per variant (append-only) (committed up to the artifact store's adoption; a new run's are stored, not committed -- [manifests/README.md](../../manifests/README.md)) |
| `records/` | append-only summary record |
| `netlist-snapshots/<record-id>.<variant>.spice` | frozen body per variant, as actually run |

## Bit-line load

The default decks carry the 20 fF stand-in on each bit line. `gen-klt --load
layout` (issue #1010) writes the same grid with the load of
`sim/pex/bitline-load/bitline-load.json` instead (`bl_load.standin_layout()`):
the extracted wire capacitance to `VSS` plus one off access device per replaced
row. Each such body names the load file and its sha256. Bit-line series
resistance is not modelled. Clock, stimulus and measurements are unchanged, and
`grade-set` refuses reports that mix the two loads.

Each load has its own record: `20261222-123251-f385d44c` at the stand-in and
`20261226-022307-4771ff4c` at the layout-derived load. At the 2 ns grid no row moved
between the two (the Records table).

These are per-phase minima, each found with the other phase at 10 ns, and they
are **not usable together**: applied as a pair at the layout-derived load they
fail at 9 of 27 corners (`sim/clk-pattern`). The Liberty `min_pulse_width`
tables therefore state one pair per corner recorded passing together, which at
those corners is not these minima (issue #1104; see "The `CLK` widths" in
[`../../views/README.md`](../../views/README.md)).

## Grading

`check-klt <report>` grades each corner against that corner's own VDD (a bit
is defined if within 20 % of a rail — the shared rule in
`sim/lib/klt_bench.py`); a variant passes a
corner only if all 7 sampled words match and no bit is undefined. A corner
`klt sim` did not measure (errored/failed, missing values) is **OPEN**, never
FAIL — bench evidence, not a macro failure.

A report must carry each `corner_id` on exactly **one** row. A repeated id —
conflicting rows or identical ones, e.g. a merge of partial collections that
added a row instead of replacing one — is refused by both `check-klt` and
`grade-set` as the report is read: one `ERROR: <variant>: corner <id> appears
N times in one report` line per repeated id on stderr, exit 1, and nothing
graded (no `RESULT:` or `MIN:` line). Which row would win is an accident of
row order, so no verdict is taken from either. A report with *fewer* corners,
such as the single-corner debug probe below, is valid.

`grade-set <reports...>` folds the per-variant verdicts into the per-corner
minimum on each axis: the smallest grid width that passes **and** has no
failing or unmeasured width above it. Pass each variant's report exactly
once, and pass only reports that all carry the same corner set: once that
corner set is confirmed, each axis's variant tags are validated against its
grid **once** — the set of tags must equal the grid exactly, so an off-grid
tag is as much an error as a missing one — before any minimum prints. A
structural error (a variant off the grid or repeated on an axis, an axis
short of the full variant set, reports disagreeing on the corner-id
set, or one report repeating a corner id) is an `ERROR:` line on stderr and
exit 1, with **no** minimums reported. A pass island below the reported
minimum is recorded in a NOTE, not smoothed. Sentinels per AC2, never
dropped: `>= <max grid>` (smallest passing width is the largest grid point —
the grid does not bracket the minimum) and `OPEN` (nothing passes, or a
width went unmeasured).

## Runtime and how to re-run

~5–7 min per corner per variant (tran length scales with `PERIOD`); the
9-variant × 27-corner grid is ≈ 22 CPU-hours, so it belongs on the batch
fleet, never a local loop:

```bash
python3 sim/min-clock-pulse/pulse.py gen-klt
klt sim --batch-set sim/min-clock-pulse/requests/min_clk_h??_l??.json \
  --wait-for-capacity 600 --max-in-flight 4 --hosts 9 --max-units-per-job 3 \
  -o <outdir> --format json
python3 sim/min-clock-pulse/pulse.py check-klt <outdir>/.../klt-sim-report.json
python3 sim/min-clock-pulse/pulse.py grade-set <outdir>/.../*.json
```

For the layout-derived load, generate with `gen-klt --load layout` and submit
`requests/min_clk_*_blload.json` instead.

Single-corner debug probe (the only local run this bench warrants): copy
`requests/min_clk_h10_l10.json`, reduce each corner axis to one point
(process `tt`, `vvdd` `[3.3]`, temperature `[25]`), run
`klt sim <copy> --backend local -o <dir>`, and grade with `check-klt`; the
10/10 ns variant must reproduce the macro-smoke baseline verdict (all words
match, `undefined_bits=0`) — that equivalence is also pinned offline by
`sim/lib/test_min_clock_pulse.py`.

## Records

| Record | Result |
|---|---|
| `records/20261115-010427-185a422.md` | collection complete: 243/243 corner-runs ran (`klt sim` status `pass`; two-phase: batch-set + 51 re-collected `lost_shard` corners), functional grading 212/243 PASS, 31 FAIL -- the fails are the sub-minimum widths the sweep exists to find (9 variants x 27 corners); min CLK high = 4 ns at the two `ff`/−40 C/fast-supply corners (grid floor), 6 ns at 20 corners, 8 ns at 5 corners (`ss` 125 C at every supply, `tt/2.970V/125C`, `ss/2.970V/25C`); min CLK low = 4 ns (grid floor) at 26 of 27 corners, 6 ns at `ss_125c_2.97v` |
| [`records/20261222-123251-f385d44c.md`](records/20261222-123251-f385d44c.md) | re-collection on the committed netlist (issue #939; #869 moved the sense latch's pull-up gates onto `wl_en`): collection complete, 243/243 corner-runs (`klt sim` status `pass`; one Spot-interrupted shard of `h04_l10` resumed, nothing re-billed), functional grading 212/243 PASS, 31 FAIL -- the same 31 sub-minimum widths as before; **no row of the result moved at the 2 ns grid**: min CLK high = 4 ns at the two `ff`/high-supply/-40 C corners (grid floor), 6 ns at 20 corners, 8 ns at 5 corners; min CLK low = 4 ns (grid floor) at 26 of 27 corners, 6 ns at `ss_125c_2.97v`. The Liberty views take their `CLK` width tables from this record |
| [`records/20261226-022307-4771ff4c.md`](records/20261226-022307-4771ff4c.md) | the same grid at the **layout-derived bit-line load** (issue #1010; decks `tb_min_clk_<h>_<l>_blload.klt.spice`): collection complete over two fleet sessions, 243/243 corner-runs (`klt sim` status `pass`), functional grading 212/243 PASS, 31 FAIL -- **no row of the result moved against `20261222-123251-f385d44c`**: min CLK high = 4 ns (grid floor) at 2 corners, 6 ns at 20, 8 ns at 5; min CLK low = 4 ns (grid floor) at 26, 6 ns at `ss/2.970V/125C`. Each width is shown alone, the other phase at 10 ns; the pairs applied together are `sim/clk-pattern/records/20261226-022308-4771ff4c.md` (18 of 27 corners pass their own pair, 9 fail) |
