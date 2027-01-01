# sim/macro-smoke — macro write/read smoke (issue #203)

This functional simulation checks write and readback on the macro top netlist
(`design/netlist/sram_256x32.spice`) and measures the control block's pulse
widths. It does not establish timing, margins or Monte Carlo yield. Macro pin
timing is in [`sim/macro-timing/`](../macro-timing/README.md), and the bitcell
margins are in [`sim/signoff-summary.md`](../signoff-summary.md).

## Current results

Each row is one committed request, run with `klt sim` at all 27 corners
(ff/tt/ss × −40/25/125 °C × 2.97/3.30/3.63 V) on the committed netlist.

| Request | Bit-line load | Result | Record |
|---|---|---|---|
| `requests/macro_write_read_blload.json` | from the macro layout | 27 of 27 corners return all seven expected words | [`20261222-033529-7051582`](records/20261222-033529-7051582.md) |
| `requests/macro_write_read_blload_control.json` | 20 fF stand-in, same probes | 27 of 27 | [`20261222-033529-7051582`](records/20261222-033529-7051582.md) |
| `requests/macro_write_read.json` | 20 fF stand-in | 27 of 27 | [`20261222-033529-7051582-smoke`](records/20261222-033529-7051582-smoke.md) |
| `requests/ctrl_pulse.json` | control block alone | internal write pulse (`wr_wpn_width`) 2.60 to 6.14 ns, at least 2 ns at every corner | [`20261222-033730-7051582`](records/20261222-033730-7051582.md) |

Before #869 was fixed, the read failed at all 27 corners at the layout-derived
load. See [The fix](#the-fix-eqn-on-wl_en-issue-869) below.

## Files

| File | What |
|---|---|
| `smoke.py` | `gen-klt` writes the macro body and request from its `OPS` table. `check-klt` grades a `klt sim` report per corner and with `--words` prints every sampled `Q` word it rebuilt beside the expected one |
| `bl_load.py` | the same bench at the layout-derived bit-line load, with its probes and grader |
| `requests/*.json` | the `klt sim` requests (27 corners each) |
| `testbench/tb_macro_write_read*.klt.spice` | ten cycles covering an idle start, two writes, two reads, a per-bit-masked write, two reads, a `CEN`=1 no-write cycle and a last read |
| `testbench/tb_ctrl_pulse.klt.spice` | pulse widths and delays for the write pulse, `wl_en`, `s_en` and `q_clk` on `sram_ctrl` alone |
| `testbench/sram_256x32.noarray.spice` | `design/netlist/sram_256x32.spice` with the `sram_64x128_array` block removed (`awk '/^\.subckt sram_64x128_array /{skip=1} !skip{print} skip&&/^\.ends/{skip=0}'`), because ngspice keeps the first of two same-named subcircuits |
| `variants/` | frozen inputs of the #869 diagnosis ("The fix", below) |
| `records/`, `corners/`, `netlist-snapshots/` | append-only evidence. Raw output from new runs goes to the [artifact store](../../manifests/README.md) |

The macro decks use a **reduced array**. They populate rows 0, 15 and 41, the
three that `OPS` addresses, and a stand-in loads each bit line for the other
61. The full 8,192-cell transient did not finish in 10 minutes. Each record's
"Limits" lists what is not shown.

## Running and grading

A macro corner takes about 3 to 8 minutes and a control-block corner about
5 seconds. The 27-corner runs go to the batch fleet. Each current record
gives its exact `klt sim` command.

For a single debug corner, copy a request beside the original. Drop the
`remote` block if present and keep one entry per corner axis (e.g. process
`tt`, `vvdd` `[3.3]`, temperature `[25]`). Run
`klt sim <request.json> --backend local -o <outdir> --report-out <report.json>`.
Use `python3 smoke.py check-klt <report.json>` for the plain 20 fF deck or
`python3 bl_load.py check-klt --subset <report.json>` for either deck with read-path probes.

To re-grade the committed macro reports, run these commands from this directory.

```sh
python3 smoke.py check-klt --full-sweep corners/20261222-033529-7051582-smoke/klt-sim-report.json
python3 bl_load.py check-klt corners/20261222-033529-7051582/klt-sim-report.json
python3 bl_load.py check-klt corners/20261222-033529-7051582/control-20ff/klt-sim-report.json
```

A full-sweep PASS requires exactly one row for each ratified combination of
process, supply and temperature, with every sampled word passing at that
corner's own VDD. The grader names each missing, repeated or off-grid corner
and exits nonzero if it finds one.

Each corner samples seven `Q` words (`OPS` rows 3-9, 224 probes). `smoke.py`'s
`words=` counts words with all 32 probes measured. The sweep totals count
those words and every probe with a value, including probes from partial
words. A measured mismatch or undefined bit gives the word a FAIL. Otherwise,
a missing probe leaves the word OPEN and a fully measured match gives it a PASS.

## Layout-derived bit-line load (issue #851)

`bl_load.py` imports `smoke.py`'s `gen_klt()` to generate the smoke deck with
a different stand-in and added probes.

- The stand-in comes from [the bit-line extraction](../pex/bitline-load/README.md)
  of `layout/macro/sram_256x32.gds`. Each bit line gets 51.576794 fF of wire
  capacitance (the heaviest of the 256 extracted bit-line nets, as one
  capacitor to `VSS`) and one off access device per replaced row, as the
  extracted device card with `m=61` (wordline at `VSS`, storage side at `VDD`).
  The deck omits wire resistance and leakage from the unselected cells.
- Per read cycle, the probes give the time `s_en` rises through VDD/2 and the
  selected column's `BL - BLB` at that instant for all 32 bits. They also
  measure the read path described in the next section.

`bl_load.py gen-klt --standin 20ff` writes the control deck with the same
probes at the 20 fF stand-in.

`bl_load.py check-klt <klt-sim-report.json>` prints one `RESULT:` line per
ratified corner (word verdict from the shared OPS grader, the smallest
differential of each polarity), the tally of wrong bits by direction, the
overall minimum and its corner. It exits `1` if any corner's words fail,
`2` for incomplete coverage or probes, `0` otherwise. The differential is
signed towards the stored data. It has no ratified threshold and does not
affect the verdict. Sense-amp offset is a [Monte Carlo question](../../spec/statistical-treatment-decision.md).
`bl_load.py table <report>` renders the record's per-corner table.

## Read path at both loads (issue #869)

Both `bl_load.py` decks also probe the path from the latch to the `Q`
register. Each read cycle measures the following signals.

- The `wl_en` rising and falling crossings and the `q_clk` rising crossing.
- Every I/O slice's stored-bit side at the `q_clk` crossing (`low<b>_qclk`),
  against half of the corner's own VDD. This is `mbl` for a stored 0 (the
  node the `Q` flop clocks) and `mblb` for a stored 1.
- On slices 0 and 4 (a read of each polarity in each addressed word), the
  other side at `q_clk`, both nodes at `s_en` and at the `Q` sample instant,
  and when each node next falls through half of VDD inside the cycle. A node
  that never does is `not_reached` (`on_unreached: "null"`) and is recorded
  as `never`. Any other probe without a value leaves the read path uncollected.

`grade_path` classifies each probed bit-read from the crossings alone. The
stored bit's side fell first at or before `q_clk` (`on_time`) or after it
(`late`), the other side fell first (`wrong`), or neither fell (`never`).
It also records what had settled by the sample instant. `check-klt` prints
one `readpath` line per corner and flags an uncollected read path as
incomplete. `path-table <report>` renders the record's read-path table.
Only the sampled words decide whether a fully collected corner passes.

## The fix: `eqn` on `wl_en` (issue #869)

At the layout-derived load the macro used to read a stored 0 as 1. The sense
latch resolved the right way, but its two pull-ups, gated by `wl_en_n`,
conducted through the whole access and opposed the pull-down. The stored bit's
side was still at 0.40-0.51 of VDD when `q_clk` rose. `io_slice` now ties the
pull-up gates (`eqn`) to `wl_en`, so they are off during an access and hold the
latch nodes at VDD in idle. The strobe timing and every ratified value are
unchanged. [`design/README.md`](../../design/README.md) describes the wiring.

| At the layout-derived load, over the 27 corners | Before | After |
|---|---|---|
| Corners that return the expected words | 0 | 27 |
| Stored-0 side at `q_clk` (fraction of VDD) | 0.405-0.507 | 0.123-0.166 |
| Delay from `s_en` to that side falling through half of VDD | 0.464-1.086 ns | 0.196-0.398 ns |
| Smallest bit-line differential at `s_en` | 243.3 mV | 415.4 mV |

Three copies of the array-stripped DUT under `variants/`, each with one edit,
separated the candidate causes.

| Variant | The one edit | Outcome at the layout-derived load |
|---|---|---|
| `eqn_wl_en` | latch pull-up gates on `wl_en` | 27 of 27 corners pass. This is now the committed wiring |
| `qclk_later` | eight more delay stages from `s_en` to `q_clk` | 27 of 27 pass, at the cost of latency |
| `sym_load` | an unloaded `dff` on `mblb` in every `io_slice` | fails at both corners tried |

**`variants/` is frozen (#1029).** Nothing in the tree regenerates or
drift-checks it. `01efd8ea` is the last commit with its generator, and
`python3 sim/macro-smoke/bl_load.py gen-variant --check` reproduces all 14
files there. `bl_load.py check-klt` still grades the archived reports (add
`--subset` for a one-corner run).

## Earlier records

These describe the netlist before #869, or a bench that has since been removed.
They stay as append-only evidence.

| Record | What it is |
|---|---|
| [`20261018-072247-f452949`](records/20261018-072247-f452949.md), [`20261018-072248-f452949`](records/20261018-072248-f452949.md) | single-corner runs of the local `tb_*.spice` bench removed in #224. Commit `28d8b36` still has those decks in `testbench/` |
| [`20261018-082301-37ba562`](records/20261018-082301-37ba562.md) | the control-block pulses, 27 corners |
| [`20261018-082302-37ba562`](records/20261018-082302-37ba562.md) | the macro smoke at 20 fF, 27 of 27. Its "all 8 sampled words" is a miscount. [`20261221-163645-8bb55827`](records/20261221-163645-8bb55827.md) regrades the same report and finds seven (#843) |
| [`20261221-175221-518770e`](records/20261221-175221-518770e.md) | the failure at the layout-derived load, 0 of 27 |
| [`20261221-234509-c85f461`](records/20261221-234509-c85f461.md) | the read-path diagnosis at both loads and the variants |
