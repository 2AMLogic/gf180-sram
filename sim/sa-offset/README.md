# sim/sa-offset — sense-amp input-referred offset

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
| `mc/raw-logs/<record-id>/` | the 2026-12-21 campaign only: one line per draw with its level, sample index, seed and outcome. A later campaign stores its reduction instead (see "Running a campaign") |
| `testbench/load_sweep.py` | four mismatch-off arms comparing the Q-flop load with and without the selected bit line: `build`, `read`, `collect` and `replay` |
| `records/` | deterministic load-sweep measurements and replay commands |
| `corners/<record-id>/` | per-level samples, klt reports, executed input hashes and per-corner logs of ngspice result lines for each arm (and the first record's pilot) |

## Mismatch-off load comparison (#876)

The [nominal-corner record](records/20261221-233034-48a1ce9b.md) compares
the shipped slice with a dummy `dff` on `mblb` and repeats that comparison
with column 0 selected; the [nine-corner record](records/20261222-012401-2b2d9b36.md)
repeats all four arms at the nine #856 corners. The loaded arms use the wire
capacitance and access-device geometries from
[the extraction](../pex/bitline-load/bitline-load.json) for all 64 rows. All
four arms inherit the strobe, precharge phase and sample time from the #856
bench. The sign of a small sampled voltage can help locate the balance point
even when neither logic state has resolved.

Submit one deck-list request per arm from the repository root on a
batch-capable host. Set `KLT_BATCH_PROVISION_SCRIPT` to the fleet's
`batch-fleet-provision.sh` if klt cannot locate it. To validate the requests
without submitting jobs, add `--dry-run` to the klt command and stop after
the loop. Each dry-run report should list 387 planned units. The jobs run in
minutes, but klt warns that their fully serial bound exceeds the fleet's job
ceiling: that bound assumes every deck uses its whole 300 s timeout.

```bash
set -e
sweep=sim/sa-offset/testbench/load_sweep.py
run=$(mktemp -d)
record_id="$(date -u +%Y%m%d-%H%M%S)-$(git rev-parse --short=8 HEAD)"
evidence="sim/sa-offset/corners/$record_id"
python3 "$sweep" build "$run/stage"
for arm in shipped mirrored shipped-layout mirrored-layout; do
  mkdir -p "$run/out/$arm"
  klt sim "$run/stage/$arm/$arm.json" --backend batch --max-workers 2 \
    --wait-for-capacity 600 -o "$run/out/$arm" \
    --report-out "$run/out/$arm/report.json" --format json > /dev/null
done
python3 "$sweep" collect "$run/stage" "$run/out" "$evidence" > "$run/samples.tsv"
python3 "$sweep" replay "$evidence" --bounds
```

The four requests contain 43 levels per corner from −1.00 to +1.00 V. The
reader verifies the expected grid, circuit and executed inputs against the
reports. It preserves each unresolved sample's differential. In `--bounds`
output, `last_low_V` and `first_high_V` are the closest **resolved**
decisions on either side. `balance_lo_V` and `balance_hi_V` are the imposed
levels giving the last strictly negative and first strictly positive sampled
differentials, including unresolved samples. An empty endpoint means that
side was never observed. A gap wider than 0.05 V between the resolved endpoints
must be reported at its measured width.

`collect` reduces a finished run and writes what `replay` needs into a new
directory (it refuses an existing one): the sample table, the shared input
hashes and PDK identity, one portable klt report per arm, and one log per
arm and corner holding each unit's ngspice result lines and include hashes.
`replay` reads whichever corners the logs name, so the same command serves
the nominal record's evidence and the nine-corner one. Where the executing
host's install path names no revision, the PDK identity is kept with a null
version and the record must say the revision is unverified.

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
- **Control phase**: as the committed control block gives it. The records
  on file were collected with `eqn = wl_en_n` low while `s_en` is high, so
  the latch pull-ups were on for the whole strobe; that deck and the
  `io_slice` netlist it ran are pinned under `netlist-snapshots/
  20261221-233034-48a1ce9b/`, and `load_sweep.py replay` reads them from
  there. Since #869 the committed wiring is `eqn = wl_en` (the slice's
  `wl_en` port): the deck now holds the pull-ups off for the whole strobe
  and on after it, and the offset under that phase is not yet recorded.
  `s_en` is a 2 ns pulse (the smallest `rd_sen_width` in the committed
  control record) with 100 ps edges.
- **Outcome**: `mblb` high 50 ps before `s_en` falls is "decided high".

## Running a campaign

A campaign is submitted as a batch set, one request per member (here one per
process), so that each member fits the fleet's job ceiling. The record's
Reproduce block carries the exact commands and parameters.

```bash
python3 sim/lib/threshold_campaign.py build sa-offset \
  --corner ff:-40:2.97 --corner ff:25:3.30 --corner ff:125:2.97 \
  --level <V> [--level ...] --n 40 --n-control 2 --n-nc 40 --nc-mismatch-scale 3 \
  --seed <base> --stage-dir <scratch>/ff --request-out <scratch>/ff/ff.request.json
# likewise <scratch>/tt/tt.request.json and <scratch>/ss/ss.request.json
klt sim --batch-set <scratch>/ff/ff.request.json <scratch>/tt/tt.request.json <scratch>/ss/ss.request.json \
  --backend batch --max-workers 2 --wait-for-capacity 600 -o <out> --format json
python3 sim/lib/threshold_campaign.py reduce <scratch>/ff/ff.request.json <out>/ff/report.json \
  --outdir <out>/ff --json-out <receipt>/ff.json      # and tt, ss
python3 sim/lib/threshold_campaign.py merge <receipt>/ff.json <receipt>/tt.json <receipt>/ss.json \
  --json-out <receipt>/reduced.json
python3 sim/lib/mint_threshold_records.py --reduced <receipt>/reduced.json \
  [--supersedes "<record-id> (<reason>)"]
# store the run under the name the record gives, sa-offset-mc. reduced.json
# has every draw's seed, and the reason for each excluded draw:
cp <receipt>/reduced.json <scratch>/*/*.request.json <out>/
python3 scripts/store_artifacts.py sa-offset-mc <record-id> <out> \
  --skip-committed --note "what the run was"
```

Commit the manifest and summary that the last command writes with the record
([`manifests/README.md`](../../manifests/README.md)).

`build` stages one deck per (corner, kind, level, draw) with the level in the
unit's `corner.inc` and seeds from `run_mc_campaign.derive_seed`; `reduce`
fails closed on missing units, deck drift, seed drift, run directories whose
inputs (`corner.inc`, staged DUT) are not the request's and units without a
decision. A klt unit failure keeps the reduction open even when its stdout
contains a decision. A successful unit with an unresolved latch contributes
an excluded draw. The reducer checks the model path in each executed
`corner.inc` against the ratified `gf180mcuD` variant. A versioned install
path must match the project pin. For an unversioned path the record marks the
open_pdks revision unverified. Older reductions without this provenance must
be regenerated from the run before minting.
`merge` refuses members whose PDK identity, seed, draw counts or DUT differ, and
the record shows every corner of the 9-corner matrix, collected or not.
The record's bench conditions are the header comment of
`testbench/tb_sa_offset.spice`, quoted verbatim with the deck's sha256, so the
minter refuses a reduction whose `testbench_sha256` is not the deck in the
tree: mint from a commit that has the deck the campaign ran. It also refuses
one that names another testbench path, or whose `composed_deck_sha256` is not
what that deck composes to: every `load_sweep.py` arm but `shipped` runs a
modified deck, which the header does not describe. `--supersedes` is written
verbatim into the record's Supersedes field and repeated in its Reproduce
command; name the record on file that a new campaign replaces.
`sim/lib/test_threshold_campaign.py` and `sim/lib/test_mint_threshold_records.py`
cover both offline with stub reports.
