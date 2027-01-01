# sim/wordline-rc -- wordline RC gate (issue #204)

`spec/periphery-architecture.md` adopted the 4:1, 64 x 128 array **conditionally**: #204 must
extract the far-end wordline delay at `ss_125c_2.97v` and compare it with the 2 ns write-pulse
floor and the read path. This directory is that measurement. The decision it led to and the
options not taken are in `spec/wordline-rc-decision.md`; the numbers are in `records/`.

## What is simulated

A real `rowdrv` (`design/netlist/rowdrv.spice`, 6u/3u output stage) drives an extracted wordline
from its landing-pad end. The wordline is one row of the committed array generator
(`layout/sram_256x32/generate.py --rows 1 --cols N`) extracted with parasitics:

```
source sim/lib/pdk_env.sh
V="$(basename "$GF180_VARIANT_DIR")"; R="$(dirname "$GF180_VARIANT_DIR")"
python3 layout/sram_256x32/generate.py --rows 1 --cols 128 --top-name wl_row_128 -o row128.gds
python3 layout/sram_256x32/generate.py --rows 1 --cols 64  --top-name wl_row_64  -o row64.gds
klt extract --deck gf180mcu --pdk "$V" --pdk-root "$R" --parasitics --distributed-rc \
  --critical-net WL0 row128.gds -o sim/wordline-rc/dut/wl_row_128.extracted.spice
klt extract ... row64.gds -o sim/wordline-rc/dut/wl_row_64.extracted.spice      # same flags
```

`dut/*.extracted.spice` are those outputs verbatim (frozen). The extracted `WL0` is a per-segment
RC chain through every access-gate (21.97 kohm and 110.7 fF of wire for 128 cells; 10.99 kohm
and 55.4 fF for 64). Device gate capacitance is the PDK model's, from the 256 (128) `nfet_03v3`
access transistors in the same netlist.

`gen.py` writes `testbench/`, `requests/` and the `dut/*.ported.spice` copies. Three topologies
x two resistance cases:

| Topology | What it is |
|---|---|
| `row128` | the 4:1 row as first proposed, 128 cells, fed from the left landing pad |
| `centre` | the ratified row, 4:1 with a centre decoder: one `rowdrv` feeding two 64-cell halves from their pad ends |
| `row64` | 2:1: a 64-cell row fed from the left |

`x1` uses the extractor's Poly2 resistance as reported; `x1p5` multiplies every `WL0` segment by 1.5.
The extractor applies no process or temperature scaling to Poly2 R, so `x1p5` brackets that
unknown. 1.5 is an assumed sensitivity, not a PDK-characterized bound or a corner.

Each run applies two input pulses: 2.0 ns (the floor of `spec/write-pulse-width-decision.md`)
and 5.88 ns (the `wl_en` width the control block makes at this corner, `sim/macro-smoke`
record `20261018-082301-37ba562`). Probes are digitised at 10/50/90 % of `VDD` and masked per
pulse, so a level the far end never reaches in a pulse shows as an `error` measurement
("out of interval"), not as a crossing borrowed from the other pulse. That is why the `row128`
runs report corner status `error`; it is the result.

## Re-run

```
python3 sim/wordline-rc/gen.py
PDK_ROOT=<pdk root> klt sim sim/wordline-rc/requests/wl_rc_row128_x1.json --backend local --format json
```

One corner per request, so `--backend local` is the right backend (one unit, about 12 s).
A 27-corner sweep belongs on the batch fleet.

## Known limits of the bench (also in the record)

* Single corner, `ss_125c_2.97v`, as the architecture record names. Not the 27-corner set.
* The extracted `WL0` pin node is the 129th of 256 gates, in the **middle** of the chain
  (2AMLogic/klayout-tools#3937), so driving the pin feeds the line from its centre. The first
  version of this bench did exactly that and read as a pass; the `*.ported.spice` copies expose
  the pad-end node instead. The `centre` topology reproduces that earlier (wrong for the
  as-drawn array) figure on purpose: it is the centre-decoder case.
* The drive is an ideal pulse into both `rowdrv` inputs, not the predecoder's slew.
* The bit lines are held at `VDD` and the cells' storage nodes are left to the simulator's
  operating point; only the access gates load the wordline here.
* Measurements are on digitised probes at a 5 ps step, so values are good to about 5 ps.

## Far-cell write margin at 15 ohm/sq, 27 corners (issue #848)

`spec/wordline-rc-decision.md`'s pass criterion (operator ruling, 2026-10-20; execution granted
2026-12-22) asks whether the wordline pulse **at the far cell** still writes: the write trip
voltage (WTV) of `sim/write-margin/testbench/tb_write_margin.spice`, with its ideal WL source
replaced by the far end of the centre-fed row at the PDK's high-end Poly2 sheet resistance,
must be strictly positive at all 27 corners. Record `20261222-102543-e0cb0aa8` is that
collection: **27/27 PASS on the 2 ns floor pulse, minimum 1.530 V at `ss_125c_2.97v`**.

| File | What it is |
|---|---|
| `farcell.py` | `gen` writes the two inputs below; `build --variant {floor,oper,ideal}` stages one `klt sim` deck-list unit per corner; `reduce` grades the deck reports fail-closed; `mint` writes the record. `gen --check` is the drift test (`sim/lib/test_farcell.py`) |
| `dut/wl_row_64.r15.ported.spice` | the frozen `wl_row_64.extracted.spice` with every WL0 segment resistance x 15000/7300 (`resist (allpolynonres)/active`: the PDK's high-end over nominal sheet resistance, 15 over 7.3 ohm/sq) and the pad-end and far-end nodes exposed as ports. Total WL0 R 10.99 kohm -> 22.58 kohm |
| `testbench/tb_write_margin_farcell.spice` | the write-trip search with one substitution: a real `rowdrv` drives two `wl_row_64.r15` halves from their pad ends (`wl_pad`; the extractor's mid-chain `WL0` pin undriven) and the far end of half A, node `WL`, is the test cell's wordline. Phases, bit lines, the 14-step bisection over `VWRITE`, the success test and the `RESULT:` grammar are `tb_write_margin.spice`'s; the search block is that bench's line for line. `WPULSE`, carried in each unit's `corner.inc`, is the driver-input pulse width |
| `requests/farcell_floor.json` | 27 units, `WPULSE=2n` everywhere: the write-pulse floor of `spec/write-pulse-width-decision.md`, the graded case |
| `requests/farcell_oper.json` | 27 units, `WPULSE` = that corner's `wr_wl_en_width` from `sim/macro-smoke/records/20261222-033730-7051582.md` (2.46n .. 5.84n): the second, operating-pulse measurement |
| `requests/ideal_control.json` | The ideal-wordline control uses the historical write-margin deck with floating VSS. Its values reproduce record `20261117-122609-3aa0490` exactly |

Per unit the deck prints, with `VWRITE = 0`, the trial pulse's far-end waveform (`far_rise50/90_s`,
`far_fall50/90_s`, `far_peak_v`, times from the driver input's 50 % crossing; a level the far end
never reaches is an empty value, recorded as `never`), the cell's state entering the trial
(`q_preset_v`, `qb_preset_v` at 10 ns; a preset the degraded wordline did not complete is an open
result), then the search's `write_trip_voltage_v` and `write_vdd_v`. So every trip voltage in the
record traces to the waveform and the pulse that produced it, from the same deck.

What the record shows, briefly. On the 2 ns floor pulse the far end peaks at 88.9-92.5 % of VDD
and stays above 50 % for 1.85-1.93 ns. The floor WTV reads below the ideal-WL control at 12
corners -- every ss corner and the three tt corners at 2.97 V, by 0.014 to 0.201 V (largest cost
-0.201 V at `ss_-40c_2.97v`); at the four ss corners on 2.97 V or 125 C the far end never reaches
90 %. It reads above the control at the other 15 corners, by 0.029 to 0.175 V: a fixture effect
(the far end decays for a nanosecond or more while the trial differential is still held, where
the control restores the bit line as its ideal WL falls), not a benefit of the RC. On the
operating pulse every corner reads 0.090-0.177 V above the control. The graded case is the floor.

Limits, all in the record: ideal driver input (no predecoder slew, one `rowdrv`); the test cell's
two access gates load the far-end node in addition to the row's own last cell; the extractor's
geometry scaled by the sheet-resistance ratio (1.37x a plain stripe at 15 ohm/sq, since its square
count includes the gate stubs); the trial differential held to the end of the run; WTV is the
cell-level figure with `tb_write_margin.spice`'s stiff-complement bias (issue #588) and its
floating bitcell VSS, both inherited unchanged so the control isolates the wordline; 20 ps step.

Since #950 the ratified `tb_write_margin.spice` ties the bitcell's VSS to ground, which leaves
this bench and its ideal-WL control as the two decks still on the untied fixture, deliberately:
the record above is a like-for-like comparison and stands as collected, and its WTV values are
not re-qualified by #950's re-collection (`sim/vss-tie/`). The control therefore builds from the
frozen deck of record (`farcell.py`'s `IDEAL_SNAPSHOT`, the circuit of
`sim/write-margin/records/20261117-122609-3aa0490`'s deck) rather than the live testbench, and
`sim/lib/test_farcell.py` checks the staged deck bytes against the composed-deck
SHA-256 in `requests/ideal_control.json`. The rebuilt request names the snapshot as its testbench.

Re-run (the deck paths in the committed requests are relative to the request file, so `build`
regenerates the stage beside a fresh copy):

```
python3 sim/wordline-rc/farcell.py gen --check
S=$(mktemp -d)
for v in floor oper ideal; do python3 sim/wordline-rc/farcell.py build --variant $v --stage-dir $S \
  --request-out $S/$( [ $v = ideal ] && echo ideal_control || echo farcell_$v ).json; done
PDK_ROOT=<pdk root> klt sim --batch-set $S/farcell_floor.json $S/farcell_oper.json $S/ideal_control.json \
  --backend batch --wait-for-capacity 600 -o $S/out --format json
python3 sim/wordline-rc/farcell.py reduce \
  --variant floor=$S/farcell_floor.json,$S/out/farcell_floor/report.json,$S/out/farcell_floor \
  --variant oper=$S/farcell_oper.json,$S/out/farcell_oper/report.json,$S/out/farcell_oper \
  --variant ideal=$S/ideal_control.json,$S/out/ideal_control/report.json,$S/out/ideal_control \
  --json-out $S/reduced.json
python3 sim/wordline-rc/farcell.py mint $S/reduced.json
```

One unit is about 40 s of ngspice (17 transients of 22 ns over a 3,300-node circuit), so the
whole collection is 81 units in three batch jobs; a single corner may be probed locally with
`build --corner ss:125:2.97 ... && klt sim <request> --backend local`. The unit streams (about
2.7 MB each) are not committed; `corners/<id>/{floor,oper,ideal}/klt-sim-report.json` carry each
unit's `deck_sha256`, status and duration, and the record carries the `RESULT:` lines.
