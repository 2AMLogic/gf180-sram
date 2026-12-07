# sim/macro-timing — macro pin timing for the Liberty tables (issue #559)

The Liberty generator in #200 needs measured timing at the external pins of
the 256 x 32 1RW SRAM: when `Q` crosses its output threshold after the
rising `CLK` edge of a read, and when each input may change around the
sampling edge. `sim/macro-smoke` samples `Q` at a fixed instant and
`sim/access-time` stops at a bit-line differential; neither records either.
This directory is that measurement. It produces numbers for #200 to select
from; it writes no Liberty file and ratifies no limit.

Everything runs on the macro top netlist (`design/netlist/sram_256x32.spice`)
with the same reduced array as `sim/macro-smoke` and `sim/min-clock-pulse`
(rows 0, 15 and 41 populated, a 20 fF stand-in per bit line for the other
rows, imported from `smoke.py`, not copied) and the same stimulus: 10 ns high
/ 10 ns low `CLK`, 0.1 ns linear input ramps, `Q` sampled 9 ns after the
edge. The periphery, decode, mux, sense amps, write drivers and flops are the
unmodified macro netlist.

| File | What |
|---|---|
| `timing.py` | `gen-klt`: bodies + requests + the DUT copy; `check-klt`: grade one deck's report; `record`: corner-indexed markdown tables |
| `testbench/tb_macro_timing_<deck>.klt.spice` | one circuit body per deck (generated) |
| `testbench/sram_256x32.noarray.spice` | copy of `sim/macro-smoke/testbench/`'s stripped DUT (same file, byte for byte) |
| `requests/<deck>.json` | one 27-corner request per deck (generated) |
| `corners/<record-id>/` | the `klt sim` reports and batch receipts per deck (append-only) |
| `records/` | append-only summary record |
| `netlist-snapshots/<record-id>.<deck>.spice` | frozen body per deck, as actually run |

## Decks

| Deck | Measures | Cycles |
|---|---|---|
| `clkq_c<load>` | rising-edge CLK-to-Q, rise and fall, all 32 `Q` bits, at a per-bit `Q` load of `<load>` fF. `0xA7` is written `0x00000000` and `0x3C` `0xFFFFFFFF`, then read alternately 5 times | 9 |
| `arc_a_r`, `arc_a_w` | setup and hold of `A` in read mode (`GWEN`=1) and write mode (`GWEN`=0) | 11, 19 |
| `arc_cen_r`, `arc_cen_w` | setup and hold of `CEN` in read and write mode | 14, 17 |
| `arc_gwen_r`, `arc_gwen_w` | setup and hold of `GWEN` in read (`GWEN`=1) and write (`GWEN`=0) mode | 14, 17 |
| `arc_d` | setup and hold of `D` in write mode, 32 parallel trials per sweep | 9 |
| `arc_wen` | setup and hold of `WEN` in write mode, 32 parallel trials per sweep | 10 |

Every input is registered inside the macro by the same `dff` cell on the same
buffered clock (`clk_buf`): `A`, `CEN`, `GWEN` in `sram_ctrl`, `D` and `WEN`
in each `io_slice`. The arcs are measured at the pin, where the `clk_buf`
delay appears as skew: the capture window starts after the external edge (a
negative setup time in Liberty terms) and ends a little later still.

### Offset convention

`off` is an input's 50 % crossing relative to the `CLK` 50 % crossing of the
cycle's rising edge, in ns; negative is before the edge. With the 0.1 ns
ramp on both signals the PWL corner of the transition sits at `edge + off`.

Two schedules per arc, each graded by what the macro did in that cycle:

- **setup sweep** — the input *arrives* (transitions to the value the edge
  must capture) at `edge + off`. A read passes only if the target word comes
  back; a write passes only if a read of the target address next cycle
  returns the written word. `T_su` is the latest arrival that still passes.
- **hold sweep** — the input is at the captured value well before the edge and
  *leaves* at `edge + off`. Same pass rule. `T_h` is the earliest departure
  that still passes.

Every trial is told apart from its miss outcome by construction: a base read
puts the miss word on `Q` before a read trial, both words are restored before
a write trial, and an idle or prime cycle puts the swept flop in the opposite
state before a setup trial (a flop that already holds the target value cannot
show a miss). `check-klt` grades a trial OPEN when its precondition sample
(the base read, or the prime read before the `GWEN`-write and `WEN` setup
trials) is missing or not PASS.

### Grids

- `A`, `CEN`, `GWEN`: `off` in {0, +0.75} ns, one trial per offset. The
  result is a bracket with a 0.75 ns window or an explicit sentinel
  (`passes at every swept offset`, `fails at every swept offset`, `OPEN`).
  Both limits sit after the external edge (the `clk_buf` skew), so the
  points bracket `-0.75 < T_su <= 0` and `0 < T_h <= +0.75`.
- `D`, `WEN`: bit `i` transitions at grid point `i`, `off` in -1.6 … +1.5 ns
  in 0.1 ns steps, so one write covers 32 offsets; the window is 0.1 ns.

### What each bracket covers

A bracket is a measurement of the transitions the deck exercises, not a
bus-wide or opposite-polarity constraint:

- `A`: the whole address moves `0xA7 <-> 0x3C` as a group; XOR `0x9B`, so only
  `A[0]`, `A[1]`, `A[3]`, `A[4]`, `A[7]` transition. `A[2]`, `A[5]`, `A[6]`
  never transition in these trials.
- `CEN`, `GWEN`: one polarity each (arrival at the capturing level for setup,
  departure from it for hold).
- `D`: setup is a rising input (`0 -> 1`), hold a falling one (`1 -> 0`);
  `WEN`: setup is a falling input (`1 -> 0`, write enabled), hold a rising one.
  The opposite polarities are not measured. Each bit supplies one offset per
  sweep, so a bit's offset and its position are confounded and bit-to-bit
  equivalence is not shown.

The record's `Measured envelope` table derives every summary range from the
graded rows; quote it, not hand-typed figures.

### Thresholds, loads and pass/fail rule

- CLK-to-Q: `t(`Q[b]` 50 % crossing) - t(CLK 50 % rising crossing)` of the
  read's own cycle, 50 % of each corner's own VDD (the `crossings` level
  `frac_of`), read on ideal buffer aliases `Qn[b]` (a bracketed node name
  does not resolve in the crossing series). `first` is a bit's first crossing
  after the edge and `last` its last. Each read window ends before the next
  measured CLK rise, and the final window runs through the request's transient
  stop. A truncated CLK series can still bound reads between returned edges,
  and a truncated Q series covers crossings through its last returned time.
  A wrong-way crossing in a bounded read or the absence of a required crossing
  in a fully covered window fails the corner. Available samples that show a
  wrong or undefined bit also fail the corner. Remaining gaps in evidence
  give an OPEN verdict.
- A bit is defined only if its sample is strictly below 0.2 x or strictly
  above 0.8 x the corner's own VDD (the shared `sim/lib/klt_bench.py` rule); a
  sample at either threshold or between them, or an unmeasured one, never
  passes. `D` / `WEN` trials apply the rule to each bit's own sample.
- `Q` load 20 fF per bit (the load every macro bench in this repo uses) in
  every deck; `clkq_c100` repeats the CLK-to-Q deck at 100 fF.
- Input slew 0.1 ns 0-100 % on every pin and on `CLK`.

## Grading and re-run

```bash
python3 sim/macro-timing/timing.py gen-klt
klt sim --batch-set sim/macro-timing/requests/clkq_c20.json ... \
  --wait-for-capacity 600 --max-in-flight 3 --max-concurrent-jobs 2 \
  --hosts 9 --max-units-per-job 3 -o <outdir> --format json
python3 sim/macro-timing/timing.py check-klt <outdir>/<deck>/report.json
python3 sim/macro-timing/timing.py record <outdir>/<deck>/report.json ...
```

`check-klt` exits 1 on any FAIL (a word mismatch, an undefined bit, a
missing `Q` crossing, or a glitch -- a crossing against the read's direction,
reported as `glitch=` with each crossing's edge and time, apart from `missing=`), 2 if only OPEN rows remain, 0 when
every corner passed. `record` prints the tables the summary record carries.

Report corners are joined to the ratified matrix through the shared corner
index in `sim/lib/klt_bench.py` (the access-power grader's join: the numeric
axes at millivolt precision), never by the report's own label. A corner the
report carries more than once is `OPEN` as `duplicate corner in report` in
`check-klt` and in every `record` table: none of its copies is graded, so no
verdict, recorded bound or envelope range depends on row order. A supply off
the matrix grid (`3.301 V`, say) fills no row -- that corner is `not
collected`.

Single-corner debug probe (the only local run these decks warrant): copy a
request, keep one entry per corner axis (process `tt`, `vvdd` `[3.3]`,
temperature `[25]`), point `netlist` at the body, run
`klt sim <copy> --backend local -o <dir>` and grade with `check-klt`.
`sim/lib/test_macro_timing.py` (in `npm test`) covers the generator and the
grader offline with stub reports; stub results are contract checks, not
physical evidence.

## Records

| Record | Result |
|---|---|
| `records/20261207-002231-6b85c777.md` | first campaign (243 corner-runs): CLK-to-Q 2.485 .. 5.845 ns rising and 2.466 .. 5.795 ns falling at 24 of 27 corners with the 20 fF load; every measured corner of every arc puts the capture window after the external edge -- `D` and `WEN` resolve it to 0.1 ns (`D`: `-0.70 < T_su <= -0.30` and `+0.20 < T_h <= +0.70` ns; `WEN`: `-0.50 < T_su <= -0.20` and `+0.30 < T_h <= +0.60` ns, each over the corners it measured), `A`, `CEN` and `GWEN` confirm `-0.75 < T_su <= 0` and `0 < T_h <= +0.75` ns in read and write mode; `CLK` high / low widths reused from `sim/min-clock-pulse`. Collection stopped at the campaign's time box: 3 to 12 corners per deck are explicit not-collected rows (fleet capacity), `clkq_c100` was not run |
