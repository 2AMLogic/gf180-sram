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

## Layout-derived bit-line load (issue #851)

Everything above loads each bit line with 20 fF in place of the rows the
reduced array leaves out. `bl_load.py` generates the same body (it imports
`smoke.py`'s `gen_klt()`) with two differences and nothing else (the
read-path probes added for #869, below, are a third):

- the stand-in is what `sim/pex/bitline-load/` extracts from
  `layout/macro/sram_256x32.gds`: 51.576794 fF of wire per line (the heaviest
  of the 256 extracted bit-line nets, as one capacitor to `VSS`) and one off
  access device per replaced row, as the extracted device card with `m=61`
  (the deck populates rows 0, 15 and 41 of 64; wordline at `VSS`, storage side
  at `VDD`). `sim/pex/bitline-load/README.md` has the arithmetic and what the
  extraction does not model;
- probe sources, and per read cycle the time `s_en` rises through VDD/2 and
  the selected column's `BL - BLB` at that instant, for all 32 bits.

| Request | Body | Record | Result |
|---|---|---|---|
| `requests/macro_write_read_blload.json` | `testbench/tb_macro_write_read_blload.klt.spice` (+ `sram_256x32.noarray.spice`) | `records/20261221-175221-518770e.md` | **0/27 corners return the expected words.** Every wrong bit is a 0 read as 1 (2,400 of the 2,430 sampled bits that should read 0; no 1 is read as 0). The bit lines had split the right way at every corner when `s_en` rose: 243.3 mV at the smallest (`ss/2.970V/-40C`). Filed as #869 |

The control is the same deck with the committed stand-in (`bl_load.py gen-klt
--standin 20ff`, which is `tb_macro_write_read.klt.spice`'s cards plus the
probes). At `tt/3.300V/25C`, run once on the fleet and once on a local
simulator build, it returns the seven words of the committed 20 fF
record, with 519.7 / 563.8 mV on the bit lines at `s_en` against 290.4 /
337.9 mV at the layout-derived load. So the 20 fF results above stand as what
they are -- results at a 20 fF stand-in -- and the read does not survive the
load the layout puts on a bit line.

`bl_load.py check-klt <klt-sim-report.json>` prints one `RESULT:` line per
ratified corner (word verdict from the shared OPS grader, the smallest
differential of each polarity), the tally of wrong bits by direction, the
overall minimum and its corner. Exit `1` if any corner's words fail, `2` if a
corner or a probe is uncollected, `0` otherwise. The differential is signed
towards the stored data and is **recorded, not graded**: no ratified number
exists for it, and sense-amp offset is a Monte Carlo question
(`spec/statistical-treatment-decision.md`). `bl_load.py table <report>` renders
the record's per-corner table.

The first record at this load does not say where between the bit line and
`Q` the read is lost (the sense node and `q_clk` are not probed in it),
carries no wire resistance, and measures load, not the leakage of the
unselected cells; its Limits list the rest. The 27-corner sweep is a batch
submit (the request carries `remote.hosts: 14`); the record gives the
command line. The read path is measured in the next section.

## Read path at both loads (issue #869)

`bl_load.py`'s deck now also probes the path from the latch to the `Q`
register, on both loads (`--standin layout`, the default, and `--standin
20ff`, committed as `testbench/tb_macro_write_read_blload_control.klt.spice`
with `requests/macro_write_read_blload_control.json`). Per read cycle:

- the `wl_en` rising and falling crossings and the `q_clk` rising crossing;
- every I/O slice's stored-bit side at the `q_clk` crossing (`low<b>_qclk`:
  `mbl` for a stored 0, which is what the `Q` flop clocks, `mblb` for a
  stored 1), against half of the corner's own VDD;
- on slices 0 and 4 (a read of each polarity in each addressed word) the
  other side at `q_clk`, both nodes at `s_en` and at the `Q` sample instant,
  and when each node next falls through half of VDD inside the cycle. A node
  that never does is `not_reached` (`on_unreached: "null"`) and is recorded
  as `never`; any other probe without a value leaves the read path
  uncollected.

The request stays under the repo-hygiene size cap (8 MiB per tracked file)
by reading one side per slice at `q_clk`: 634 measurements per corner, a
6.5 MiB report for 27 corners.

`grade_path` classifies each probed bit-read from the crossings alone, never
from the sampled word: the stored bit's side fell first at or before `q_clk`
(`on_time`) or after it (`late`), the other side fell first (`wrong`), or
neither fell (`never`); what had settled by the sample instant is recorded
beside it. `check-klt` prints one `readpath` line per corner and exits `2`
if a corner's read path is uncollected; `path-table <report>` renders the
record's read-path table. Everything on that path is **recorded, not
graded**: the sampled words decide a corner.

| Request | Body | Record | Result |
|---|---|---|---|
| `requests/macro_write_read_blload.json` | `testbench/tb_macro_write_read_blload.klt.spice` | `records/20261221-234509-c85f461.md` | **0/27 corners**, as in the first record. The latch resolves towards the stored data in every probed bit-read and its stored-bit side crosses half of VDD before `q_clk` in 262 of 270, yet at the strobe that side is still at 0.40-0.51 of VDD and the `Q` flop captures a 1 in 1,384 of 1,404 stored-0 bit-reads |
| `requests/macro_write_read_blload_control.json` | `testbench/tb_macro_write_read_blload_control.klt.spice` | same record | 27/27 corners. Same control timing; the stored-bit side is at 0.15-0.28 of VDD at the strobe and crosses half of VDD 0.17-0.53 ns after `s_en` (0.42-1.09 ns at the layout-derived load) |

So the read is lost between the latch and the `Q` register: at the
layout-derived load the latch has not pulled the stored bit's side far
enough down by the committed `q_clk` for the flop to capture a 0.

### Simulation-only variants (`variants/`, issue #869)

To separate the three candidate causes, three copies of the array-stripped
DUT, each with one named edit, were run with a deck per copy at the
layout-derived load and the same probes, on one-corner requests
(`<variant>_nominal.json`: `tt/3.300V/25C`; `<variant>_slow.json`:
`ss/2.970V/-40C`); the two edits that recover the read also have a
27-corner sweep request (`<variant>_sweep.json`). The copies derive from
`netlist-snapshots/20261221-234509-c85f461-dut.spice`,
the array-stripped DUT as the diagnostic record ran it (sha256 `61514f95...`).
At the time of the record nothing under `design/` or `layout/` changed;
since the fix, `eqn_wl_en` **is** the committed wiring (next section), and
the three decks remain the diagnostic record's inputs, not proposed changes.

**`variants/` is frozen (#1029).** The generator that wrote it,
`bl_load.py gen-variant`, is retired from the tree: nothing regenerates or
drift-checks these files, and their "GENERATED by ... gen-variant" headers
stay as committed. The last commit that carries the generator is
`01efd8ea`; there, from `sim/macro-smoke/`, the check reproduces all 14
committed files byte for byte:

```sh
git worktree add ../gf180-sram-gen-variant 01efd8ea
cd ../gf180-sram-gen-variant/sim/macro-smoke && python3 bl_load.py gen-variant --check
```

`check-klt` and `path-table` need no generator, so the archived reports of
these decks still grade as below.

| Variant | The one edit | Isolates |
|---|---|---|
| `eqn_wl_en` | the 32 `XXio<n>` latch-gate pins tied to `wl_en` instead of `wl_en_n`, so the `sa_latch` pull-ups are off during an access and on in idle (the wiring `sim/sense-latch-precharge` measured at 20 fF, #854) | the `eqn` pull-ups opposing the latch's pull-down |
| `qclk_later` | eight more `inv_dly` stages from `s_en` to `q_clk` in `sram_ctrl` (`XXdq3` drives `s_d1`, `XXdq4`..`XXdq10` end at `s_d`) | the latch pulling the selected bit line below the `Q` flop's capture point too late for `q_clk` |
| `sym_load` | an unloaded `dff` on `mblb` in every `io_slice` (`XXfsym`), so both latch inputs carry the `Q`-flop load | the latch offset `sim/sa-offset` infers from that load on `mbl` alone (#876) |

Grade a one-corner run with `bl_load.py check-klt <report> --subset`, a
sweep without `--subset`; `path-table` renders either. At the two probed
corners `eqn_wl_en` and `qclk_later` return the expected words and `sym_load`
fails as before; over the 27 corners both recovering edits pass 27/27
(`eqn_wl_en`: the stored bit's side at 0.09-0.17 of VDD at the strobe;
`qclk_later`: 0.15-0.25). The record gives the outcome of each, the verdict on
each candidate cause and the fix it selects: drive the latch pull-ups'
gate from `wl_en`, which removes the contention instead of adding latency.

## The fix: `eqn` on `wl_en` (issue #869)

`design/generate_periphery.py` now instantiates `sa_latch` with `eqn="wl_en"`:
the 64 pull-ups are off during an access and hold the latch nodes at VDD in
idle. `io_slice` takes `wl_en` as its port in place of `wl_en_n`, `sram_ctrl`
brings `wl_en` out on its bottom edge for the io bands and no longer exports
`wl_en_n` (`Xwe2` stays as the load `wl_en` carried when the pulse timing was
characterised), and the schematics, netlists, layout and LEF are regenerated
(`design/README.md`, `layout/README.md`). The strobe timing (`N_QCLK`) and
every ratified value are unchanged.

| Record | Result |
|---|---|
| `records/20261222-033529-7051582.md` | **The fix verified on the bench that recorded the failure.** At the layout-derived load, 27 of 27 corners return the seven expected words and no bit is wrong in 6,048 sampled bits; the read path is collected at every corner. The stored bit's side crosses half of VDD 0.196-0.398 ns after `s_en` (0.464-1.086 ns before) and sits at 0.123-0.166 of VDD at `q_clk` (0.405-0.507 before); the bit-line differential minimum is 415.4 mV (243.3 mV before). The 20 fF control on the same netlist passes 27 of 27 (differential minimum 823.5 mV). The deck bodies are those of `records/20261221-234509-c85f461.md`, byte for byte; only the DUT they include changed |
| `records/20261222-033730-7051582.md` | The control-block pulses on the committed deck, whose 500 fF stand-in for the latch gates moved onto `wl_en` with them: `wr_wpn_width` 2.60-6.14 ns, >= 2 ns at all 27 corners (80-180 ps longer per corner than the earlier record) |
| `requests/macro_write_read.json` | The 20 fF smoke on the committed netlist: 27 of 27 corners return every expected word (`records/20261222-033529-7051582-smoke.md`) |

The bit-line load was re-extracted from the regenerated macro GDS and is
unchanged (`sim/pex/bitline-load/README.md`). The records before the fix stand
as what they are: the failure (`20261221-175221-518770e`), its diagnosis and
the variants (`20261221-234509-c85f461`), and the macro-level records that
`sim/README.md` lists as collected at 20 fF on the pre-fix netlist.
