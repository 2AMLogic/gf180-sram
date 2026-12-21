# sim/macro-smoke — macro write/read smoke (issue #203)

Functional smoke simulation of the macro top netlist
(`design/netlist/sram_256x32.spice`): write then read, plus the control block's
pulse widths. Run through `klt sim` (the local-only `run.sh` flavor and its
`tb_*.spice` testbenches were removed in #224; they remain in git history, e.g.
`git show 28d8b36:sim/macro-smoke/testbench/tb_macro_write_read.spice`). The first
records (`20261018-072247`, `-072248`) are single-corner `tt_25c_3.30v` runs of
that local flavor and still cite `tb_macro_write_read.spice` as provenance;
they are append-only evidence. **Not a timing, margin or Monte Carlo result**;
PVT characterisation stays with `sim/read-snm/`, `hold-snm/`, `write-margin/`
and `access-time/`.

| File | What |
|---|---|
| `smoke.py` | `gen-klt`: writes the macro body and request from its `OPS` table; `check-klt`: grades a `klt sim` report per corner, and with `--words` prints every sampled `Q` word it rebuilt beside the expected one |
| `requests/*.json` | the `klt sim` requests (27 corners each) |
| `testbench/tb_macro_write_read.klt.spice` | ten cycles: two writes, two reads, a per-bit-masked write, reads, a `CEN`=1 no-write cycle |
| `testbench/tb_ctrl_pulse.klt.spice` | `sram_ctrl` alone: write-pulse, `wl_en`, `s_en`, `q_clk` widths/delays |

The macro run takes about 4-6 minutes per corner. It uses a **reduced array**
(the two addressed rows populated, 20 fF per bit line for the rest) because the
full 8,192-cell transient did not finish in 10 minutes; the checked-in
`sram_256x32.noarray.spice` has the `sram_64x128_array` subcircuit stripped
since ngspice keeps the first of two same-named subcircuits. Records follow the
layout in `sim/README.md` (append-only); their "Limits" lists exactly what is
not shown.

A single corner (debug probe): copy a request, keep one entry per corner axis
(e.g. process `tt`, `vvdd` `[3.3]`, temperature `[25]`) and run
`klt sim <request.json> --backend local -o <outdir>`; `smoke.py check-klt
<outdir report>` then grades it. A multi-corner sweep belongs on the batch
fleet via `klt sim`, not a local loop.

## 27-corner sweeps (issue #217)

Both testbenches have been swept over ff/tt/ss x -40/25/125 C x 2.97/3.30/3.63 V
with `klt sim` on the batch fleet. A `klt sim` request takes a circuit *body*,
so each is a `.klt.spice` body (supply = `VVDD`, stimuli scaled by `V(VDD)`
through B-sources, probes digitised at `V(VDD)/2`) and a request under
`requests/`:

| Request | Body | Record | Result |
|---|---|---|---|
| `requests/ctrl_pulse.json` | `testbench/tb_ctrl_pulse.klt.spice` | `records/20261018-082301-37ba562.md` | `wr_wpn_width` min 2.50 ns (`ff_-40c_3.63v`); >= 2 ns at all 27 corners, periphery row 12 closed |
| `requests/macro_write_read.json` | `testbench/tb_macro_write_read.klt.spice` (+ `sram_256x32.noarray.spice`) | `records/20261018-082302-37ba562.md`, regraded by `records/20261221-163645-8bb55827.md` | 27/27 corners return every expected word; 7 sampled words per corner (`OPS` rows 3-9), per the regrade record |

The macro record's own per-corner lines say "all 8 sampled words match".
That is a miscount in hand-written prose, kept as committed by the
append-only rule: the bench samples **seven** `Q` words per corner (`OPS`
rows 3-9, 7 x 32 = 224 `FIND` measurements), and the archived report holds
exactly those. The regrade record `records/20261221-163645-8bb55827.md`
(issue #843) rebuilds all seven from that report's bit probes -- 27/27
corners, 7/7 words, no undefined or unmeasured bit -- and supersedes that
reading. Read the count from the regrade record; the verdict is the same in
both.

`smoke.py gen-klt` regenerates the macro body and request; the checked-in
`testbench/sram_256x32.noarray.spice` is `design/netlist/sram_256x32.spice`
with the `sram_64x128_array` block removed (`awk '/^\.subckt sram_64x128_array /{skip=1} !skip{print} skip&&/^\.ends/{skip=0}'`).

Replay the committed macro write/read report from `sim/macro-smoke/` with

```sh
python3 smoke.py check-klt --full-sweep corners/20261018-082302-37ba562/klt-sim-report.json
```

A full-sweep PASS requires exactly one row for each ratified combination of
process, supply and temperature, with every sampled word passing at that
corner's own VDD. The grader names each missing, repeated or off-grid corner
and exits nonzero if it finds one.

Each corner's `words=` counts words with all 32 probes measured. The sweep
totals count those words and every probe with a value, including probes from
partial words. The regrade record uses `--words` to print a line for each
scheduled word. A measured mismatch or undefined bit gives the word a FAIL.
Otherwise, a missing probe leaves the word OPEN and a fully measured match
gives it a PASS.

Runs are about 40 s per corner (control) and 5-6 min per corner (macro) on the
workers; the committed records give the exact `klt sim` command lines.
