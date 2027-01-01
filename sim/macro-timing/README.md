# sim/macro-timing — macro pin timing for the Liberty tables (issues #559, #840)

Timing at the external pins of the 256 x 32 1RW SRAM: the CLK-to-`Q` delay, the
`Q` output transition, and setup and hold of every registered input.
`views/gen_liberty.py` builds the Liberty views from the three current records
below. These are measurements; nothing here sets a limit.

## Current results

All 13 decks ran at all 27 corners (ff/tt/ss x -40/25/125 C x
2.97/3.30/3.63 V) on the committed netlist: 351 corner-runs, all PASS. Each
range is the smallest and largest value over the corners.

| Quantity | `Q` load | Rise (ns) | Fall (ns) | Record |
|---|---|---|---|---|
| CLK-to-`Q` | 20 fF | 2.569 .. 6.039 | 2.546 .. 5.980 | [`20261222-123250-f385d44c`](records/20261222-123250-f385d44c.md) |
| CLK-to-`Q` | 100 fF | 2.972 .. 6.885 | 2.923 .. 6.729 | same |
| `Q` transition, 10-90 % | 20 fF | 0.272 .. 0.567 | 0.235 .. 0.484 | [`20261222-143706-d6f81402`](records/20261222-143706-d6f81402.md) |
| `Q` transition, 10-90 % | 100 fF | 1.136 .. 2.366 | 0.947 .. 1.923 | same |

Setup and hold are the measured passing bounds, relative to the rising `CLK`
edge at the pin. A negative setup time means the input may still arrive after
that edge, because the flops run on the later, buffered clock.

| Input | Setup (ns) | Hold (ns) | Grid step | Record |
|---|---|---|---|---|
| `D`, capturing 1 | -0.60 .. -0.30 (rising) | +0.30 .. +0.70 (falling) | 0.1 ns | `20261222-123250-f385d44c` |
| `D`, capturing 0 | -0.60 .. -0.20 (falling) | +0.40 .. +0.80 (rising) | 0.1 ns | [`20261222-123920-f385d44c`](records/20261222-123920-f385d44c.md) |
| `WEN`, capturing 0 | -0.60 .. -0.20 (falling) | +0.40 .. +0.70 (rising) | 0.1 ns | `20261222-123250-f385d44c` |
| `A`, `CEN`, `GWEN` | 0 | +0.75 | 0.75 ns | `20261222-123250-f385d44c` |

Before using these numbers:

- **The delays may be too short.** The decks put 20 fF on each bit line in
  place of 61 missing rows. The layout has
  [up to 51.6 fF of wire](../pex/bitline-load/README.md) there, plus those rows'
  devices. #1013 tracks the re-measurement.
- **Four edges are not measured:** setup of a rising `CEN` or `WEN`, and hold of
  a falling one (#1015).
- **Devices are nominal and the netlist is schematic.** Each record's Limits
  section has the rest.
- **The Liberty `CLK` widths are not from this bench.** Record
  `20261222-123250-f385d44c` repeats the widths of `sim/min-clock-pulse`, each
  found with the other phase at 10 ns. The views use pairs that passed together
  ([`sim/clk-pattern/`](../clk-pattern/README.md)).

## Earlier records

These ran the netlist from before #869, which moved the sense latch's pull-up
gates to `wl_en`. CLK-to-`Q` is 80 to 194 ps later since then, and no setup or
hold bracket moved. They stay as evidence; do not quote them for the current
macro.

| Record | What it holds | Replaced by |
|---|---|---|
| [`20261207-002231-6b85c777`](records/20261207-002231-6b85c777.md) | first campaign; 3 to 12 corners per deck not collected | `20261207-161405-0f6deee1` |
| [`20261207-161405-0f6deee1`](records/20261207-161405-0f6deee1.md) | the missing 73 corner-runs, and the 100 fF load | `20261222-123250-f385d44c` |
| [`20261221-161745-b8267667`](records/20261221-161745-b8267667.md) | `Q` transitions | `20261222-143706-d6f81402` |
| [`20261221-162319-8bb55827`](records/20261221-162319-8bb55827.md) | `D` capturing 0 | `20261222-123920-f385d44c` |

**Clarification to `20261221-161745-b8267667`.** Its Transition condition gives
the subtraction for a rising edge. For a falling edge the 90 % crossing comes
first, so the duration is `t10 - t90`. The grader used that order, and the
record's values are correct.

## Circuit and stimulus

The macro top netlist (`design/netlist/sram_256x32.spice`) with the reduced
array of `sim/macro-smoke`, imported from its `smoke.py`: rows 0, 15 and 41
populated, and 20 fF per bit line for the other rows. Everything outside the
array is the unmodified netlist. `CLK` is 10 ns high and 10 ns low, `CLK` and
every input ramp linearly in 0.1 ns, and `Q` is sampled 9 ns after the edge.

| File | What |
|---|---|
| `timing.py` | `gen-klt` writes decks and requests; `check-klt` grades one deck's reports; `record` prints the record's tables; `followup` writes requests for corners with no values |
| `testbench/tb_macro_timing_<deck>.klt.spice`, `requests/<deck>.json` | one body and one 27-corner request per deck (generated) |
| [`../macro-smoke/testbench/sram_256x32.noarray.spice`](../macro-smoke/testbench/sram_256x32.noarray.spice) | the DUT every body includes |
| `requests/followup/<deck>.json` | the requests of the 7 December follow-up |
| `records/`, `netlist-snapshots/` | append-only records, and each deck as it ran |
| `corners/<record-id>/` | reports committed before the artifact store; new ones are stored ([manifests/README.md](../../manifests/README.md)) |

## Decks

| Deck | Measures | Cycles |
|---|---|---|
| `clkq_c20`, `clkq_c100` | CLK-to-`Q`, rise and fall, all 32 bits, at 20 or 100 fF per `Q` bit. `0xA7` is written `0x00000000` and `0x3C` `0xFFFFFFFF`, then they are read alternately 5 times | 9 |
| `clkq_slew_c20`, `clkq_slew_c100` | `Q` transition on the same circuit and stimulus, from crossings at 10 %, 50 % and 90 % of VDD | 9 |
| `arc_a_r`, `arc_a_w` | setup and hold of `A`, read and write mode | 11, 19 |
| `arc_cen_r`, `arc_cen_w` | setup and hold of `CEN`, read and write mode | 14, 17 |
| `arc_gwen_r`, `arc_gwen_w` | setup and hold of `GWEN`, capturing 1 (read) and 0 (write) | 14, 17 |
| `arc_d`, `arc_d_zero` | setup and hold of `D`, capturing 1 and capturing 0 | 9, 11 |
| `arc_wen` | setup and hold of `WEN`, capturing 0 | 10 |

The setup and hold decks use 20 fF per `Q` bit.

### How setup and hold are found

`off` is the input's 50 % crossing minus the `CLK` 50 % crossing, in ns;
negative is before the edge.

- **Setup sweep:** the input arrives at the value to capture at `off`. `T_su`
  is set by the latest arrival that still passes.
- **Hold sweep:** the input leaves that value at `off`. `T_h` is the earliest
  departure that still passes.

A read passes if the target word comes back. A write passes if a read in the
next cycle returns the written word. Each trial first puts the opposite value in
place, so a missed capture cannot look like a pass. If the sample that checks
this is missing or wrong, the trial is OPEN.

- `A`, `CEN`, `GWEN`: one trial each at 0 and +0.75 ns.
- `D`, `WEN`: bit `i` takes grid point `i`, from -1.6 to +1.5 ns in 0.1 ns
  steps, so one write covers 32 offsets.

### What each bracket covers

A bracket covers only the transitions its deck makes:

- `A`: the address moves `0xA7 <-> 0x3C` as a group, so `A[2]`, `A[5]` and
  `A[6]` never change.
- `CEN` and `WEN`: only setup of a falling input and hold of a rising one.
- `GWEN`: setup rising and hold falling in read mode, the reverse in write mode.
- `D`: both polarities, from two decks.
- `D` and `WEN`: each bit tests one offset per sweep, so a bit's offset and its
  position cannot be separated. Bit-to-bit equivalence is not shown.

Quote ranges from the record's `Measured envelope` table, which is derived from
the graded rows.

### Pass, fail and open

- **Bits:** a sample counts only if it is strictly below 20 % or above 80 % of
  the corner's own VDD.
- **CLK-to-`Q`:** 50 % crossing to 50 % crossing within the read's own cycle. A
  wrong word, an undefined bit, a missing crossing or a crossing in the wrong
  direction fails the corner.
- **`Q` transition:** one crossing of each level, in order. An edge with extra,
  missing or out-of-order crossings fails the corner. The Liberty views use the
  largest transition at each load.
- **Missing evidence** (a lost unit, a truncated series, a corner reported twice
  or off the matrix) is OPEN or not collected, never PASS.

`check-klt` exits 0 when every corner passes, 1 on any FAIL, and 2 if only OPEN
rows remain.

## Re-run

Run on the batch fleet, from a fleet worker. CI refuses new raw reports in git,
so keep the output in `.artifact-scratch/` and store it:

```bash
export PDK_ROOT=<pdk root>
run=.artifact-scratch/macro-timing-<record-id>
python3 scripts/store_artifacts.py --preflight
python3 sim/macro-timing/timing.py gen-klt
klt sim --batch-set sim/macro-timing/requests/*.json \
  --wait-for-capacity 600 --max-in-flight 3 --max-concurrent-jobs 2 \
  --hosts 9 --max-units-per-job 3 -o "$run/out" --format json
python3 sim/macro-timing/timing.py check-klt "$run/out/<deck>/report.json"   # each deck
python3 sim/macro-timing/timing.py record "$run"/out/*/report.json
```

If the fleet lost some corners, collect only those. A corner that has values,
passed or failed, is not run again:

```bash
python3 sim/macro-timing/timing.py followup "$run"/out/*/report.json -o "$run/followup"
klt sim --batch-set "$run"/followup/*.json \
  --wait-for-capacity 600 --max-in-flight 3 --max-concurrent-jobs 2 \
  --max-units-per-job 2 -o "$run/out-followup" --format json
python3 sim/macro-timing/timing.py record "$run"/out/*/report.json "$run"/out-followup/*/report.json
```

Then store the run and commit its manifest and summary with the record:

```bash
python3 scripts/store_artifacts.py macro-timing <record-id> "$run" --skip-committed --note "..."
```

- Two units per job keeps a job inside the fleet's time limit at the 1500 s
  timeout per unit.
- `record` reads each corner from the first report that has values for it, and
  its `Sources` table names that report.
- `record --no-pulse-widths` leaves out the repeated `CLK` width table. Use it
  for a record that adds one deck to an earlier collection.
- For a single-corner probe, copy a request, keep one value per corner axis, fix
  its `netlist` path and run `klt sim <copy> --backend local -o <dir>`.

`sim/lib/test_macro_timing.py` (in `npm test`) tests the generator and grader
offline with stub reports.
