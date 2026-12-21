# sim/sa-offset — sense-amp input-referred offset (Monte Carlo, issue #856)

Decision row 6 of `spec/periphery-architecture.md` assigns the latch sense
amp's offset tolerance a Monte Carlo evaluation, and `design/README.md` recorded
that none had been made. This directory is that measurement: the input-referred
offset of the `io_slice` sense latch under per-instance device mismatch, at the
9-corner Monte Carlo subset the three bitcell campaigns use.

The offset is **recorded, not graded**. No ratified threshold exists for it and
nothing here adds one.

| File | What |
|---|---|
| `testbench/tb_sa_offset.spice` | one draw: the committed `io_slice` given an imposed differential, strobed, and read for which side latched |
| `mc/records/<record-id>.md` | append-only record: per-corner fitted offset mean and sigma with intervals, the controls, the bench conditions and the limits |
| `mc/samples/<record-id>*.json` | the `klt yield-threshold` records documents: every draw as `(stimulus, outcome)` |
| `mc/yield-reports/<record-id>*.{json,txt}` | `klt yield-threshold` on each, verbatim |
| `mc/raw-logs/<record-id>/` | one line per draw: level, sample index, seed, outcome |

## What a draw measures

The sense latch never shows its offset: a draw only reports which way it
decided at the differential it was given. So the campaign is a stimulus sweep
and the reduction is the probit fit `klt yield-threshold` makes over the
per-draw outcomes:

```
P(decided high | s) = Phi((s - mu) / sigma)
```

`s` is the imposed `mblb`-minus-`mbl` differential at `s_en`. The fitted `mu`
is the differential that flips the decision (the input-referred offset) and
`sigma` its mismatch-driven spread, each with a profile-likelihood interval
per corner. No estimate is pooled across corners.

## The bench

- **DUT**: the committed `io_slice`, unmodified, so the latch sees the loading
  it ships with on `mbl`/`mblb` (four `tg_mux` gates per line, the `wdrv`
  output devices, the `Q`-flop input). The selected column's bit-line
  capacitance is absent: that load is issue #851's.
- **Stimulus**: the muxed lines held at VDD and `VDD - |s|` through ideal
  switches, released as `s_en` rises.
- **Control phase**: as the committed control block gives it, `eqn = wl_en_n`
  is low while `s_en` is high, so the latch pull-ups are on for the whole
  strobe. `s_en` is a 2 ns pulse (the smallest `rd_sen_width` in the committed
  control record) with 100 ps edges.
- **Outcome**: `mblb` high 50 ps before `s_en` falls is "decided high".

## Running a campaign

```bash
python3 sim/lib/threshold_campaign.py build sa-offset --corner tt:25:3.30 --corner ff:125:2.97 \
  --level <V> [--level ...] --n 200 --n-control 2 --n-nc 100 --nc-mismatch-scale 3 \
  --seed <base> --stage-dir <scratch>/sa-offset --request-out <scratch>/sa-offset/request.json
klt sim <scratch>/sa-offset/request.json --wait-for-capacity 600 \
  -o <out> --report-out <out>/report.json --format json
python3 sim/lib/threshold_campaign.py reduce <request> <out>/report.json --outdir <out> --json-out <receipt>/reduced.json
python3 sim/lib/mint_threshold_records.py --reduced <receipt>/reduced.json --request <request>
```

`build` stages one deck per (corner, kind, level, draw) with the level in the
unit's `corner.inc` and seeds from `run_mc_campaign.derive_seed`; `reduce`
fails closed on missing units, deck drift, seed drift and units without a
decision. The record's Reproduce block carries the exact campaign parameters.
`sim/lib/test_threshold_campaign.py` and `sim/lib/test_mint_threshold_records.py`
cover both offline with stub reports.
