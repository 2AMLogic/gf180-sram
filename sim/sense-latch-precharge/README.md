# sim/sense-latch-precharge — sense-latch precharge polarity (issue #854)

`sa_latch`'s MPE1 and MPE2 pull the muxed bit-line pair to VDD. Their common
gate (`eqn`) is the I/O slice port `wl_en_n`, which the macro top ties to the
controller's inverted access pulse, so the committed netlist enables both
pull-ups during an access and disables them in idle. That is the opposite of
the intent stated where the latch is defined ("keep the latch nodes at VDD
whenever no access is in flight"). This directory measures what the committed
wiring does to a read and a write, against a simulation-only copy of the
netlist in which the latch gate follows `wl_en` instead.

**Since #869 the committed netlist is the second leg.** The latch gate now
follows `wl_en` in `design/`, and the records here describe the netlist as it
was. Both legs include the pre-fix array-stripped DUT that the records cite,
pinned as `sim/macro-smoke/netlist-snapshots/20261221-234509-c85f461-dut.spice`
(sha256 `61514f95...`): the `baseline` deck by path, the `inverted` copy by
derivation. They therefore still replay the recorded comparison and are no
longer a statement about the committed file.

**A recorded quantity, with no pass threshold.** The second leg exists only
as a generated netlist. The testbench attestation and generated `signoff/`
manifest and report were updated to include the new benches. This corrects
the scope statement in the current measurement record,
[`20261221-204412-771e5be`](records/20261221-204412-771e5be.md).
Its "Limits" describe the scope of the measurement, starting with one corner.

| File | What |
|---|---|
| `polarity.py` | `gen-klt`: writes both bodies, both requests and the inverted DUT copy from the pinned pre-fix DUT (`RECORDED_DUT`); `check-klt`: grades the paired reports and prints the inverted-minus-baseline deltas |
| `testbench/tb_sa_polarity_baseline.klt.spice` | the macro-smoke circuit and stimulus, `.include`ing the pinned pre-fix array-stripped DUT (generated) |
| `testbench/tb_sa_polarity_inverted.klt.spice` | the same circuit on the inverted DUT copy (generated) |
| `testbench/sram_256x32.noarray.eqn_wl_en.spice` | the committed DUT with the 32 `XXio<n>` latch-gate pins tied to `wl_en` (generated; simulation only) |
| `requests/sa_polarity_baseline.json`, `requests/sa_polarity_inverted.json` | one `klt sim` request per leg: the one corner `tt` / 3.30 V / 25 C, the same 245 measurements under the same names |
| `corners/<record-id>/<leg>/` | the returned `klt-sim-report.json` and the engine log of each leg (append-only) |
| `netlist-snapshots/<record-id>.<leg>.spice` | each body as actually run |
| `records/<record-id>.md` | the append-only record (`sim/README.md` format) |
| [`sim/lib/test_sense_latch_precharge.py`](../lib/test_sense_latch_precharge.py) | offline tests, no PDK and no ngspice: the DUT diff, byte-identical regeneration, the request shape and the grader's fail-closed contract — runs in `npm test` |

## The one connection the second leg changes

In the committed netlist the `eqn` input of every `sa_latch` is the `io_slice`
port `wl_en_n`, tied at the macro top to the controller output
`wl_en_n = inv_x8(wl_en)`. The `inverted` leg's DUT connects the same 32
`XXio<n>` pins to `wl_en`: 32 tokens on 32 instance lines and no other byte,
so the pull-ups are off during an access and on in idle. `gen-klt` derives
the copy from the committed file by that substitution alone and refuses to
write anything if the committed file no longer has the shape it relies on.

Moving the 64 pull-up gates from `wl_en_n` to `wl_en` also changes what the
timing-critical control net drives; the requests time `wl_en`, `s_en` and
`q_clk` in the read cycle so the record can state the cost. ngspice merges a
subcircuit port into the net wired to it, so the latch gate has no node of its
own: the gate probe reads the controller net, `wl_en_n` in one leg and
`wl_en` in the other. That is the only card that differs between the two
measurement sets.

## The circuit is macro-smoke's, deliberately

Both bodies are emitted by `smoke.gen_klt()` (imported from
[`sim/macro-smoke/smoke.py`](../macro-smoke/smoke.py), not forked): the same
reduced two-row array, the same 20 fF bit-line stand-ins, the same 32 x 20 fF
`Q[*]` load and the same ten-cycle PWL stimulus. The baseline leg therefore
runs at the operating point `sim/macro-smoke` grades functionally and
[`sim/access-power`](../access-power/README.md) integrates, and its report
must reproduce the nominal smoke words. Its include-expanded netlist identity
equals the access-power deck's, which the record cites.

## What is measured, and the sign convention

Per leg, at `tt` / 3.30 V / 25 C:

- every sampled `Q` word of the smoke stimulus, including the masked write
  and its readback, classified bit by bit with the shared `level` function
  from the exact requested smoke probe names;
- `q_write` and `q_read`, `INTEG i(vvdd)` over the same edge-to-edge windows
  `sim/access-power` uses (imported from `access_power.py`, never re-typed):
  `q = -INTEG(i(vvdd))`, `E = q x VDD`;
- the latch gate voltage in idle and at sense enable;
- the latch's two input nodes on bits 0 and 4 at sense enable, the `s_en`
  rising VDD/2 crossing, in the two reads that put opposite data on those
  bits, and at the first read's `Q` sample instant. The differential is
  `V(mbl) - V(mblb)`, positive when the non-inverting side is higher, which
  is the data-1 side because `XXfq` clocks `mbl`;
- the `VDD/2` crossing times of `wl_en`, `s_en` and `q_clk` in the read cycle,
  and of `s_en` in the second read.

Sense enable is a literal 1.65 V because ngspice refuses an expression as a
`WHEN` target; the test pins that literal to the one corner the requests
name. The `RISE=` ordinals are derived from the `OPS` table (an access cycle
per `wl_en` edge, a read cycle per `s_en` edge), and the grader refuses a
crossing that falls outside its own cycle window. It then withholds that read's
sense-enable samples, so no voltage is shown under a cycle it did not come from.

## Grading contract

`check-klt <baseline report> <inverted report>` prints one `RESULT:` block
per leg, the inverted-minus-baseline deltas, and a rollup.

A requested sample is unavailable if its exact name is absent or repeated, or
if its value is null, boolean or cannot be converted to a number. Numeric
strings are accepted. Non-finite values are unavailable except for `q_write`
and `q_read`, which opt in to keeping NaN and infinity for the charge check.
See [`measurement_values`](../lib/klt_bench.py).

| Condition | Leg status |
|---|---|
| nominal corner absent or duplicated | `OPEN` |
| a measured Q bit wrong or undefined, a present charge zero, negative or non-finite after sign correction, or a gate at the wrong level for this leg | `FAIL` |
| any requested sample unavailable or a crossing outside its cycle window, with no `FAIL` finding | `OPEN` |
| all requested samples available, words correct, sign-corrected charges finite and positive, gate levels correct and crossings in their windows | `PASS` |

A corner outside the nominal point is reported `OPEN` on a `coverage` line.
A zero differential is printed `sign_ok=no_sign`. Word grading and display use
the same 32 exact requested probe names per sampled operation. An alternate
spelling cannot substitute for a requested probe. A word with an unmeasured or
undefined bit prints as `unresolved(<bits>)`, and the leg's status line names
the operation and bit. If a leg has both `FAIL` and `OPEN` findings, its status
is `FAIL` and the status line reports both. A differential
whose sign disagrees with the stored bit is printed
(`sign_ok=0`), not failed: the sampled words decide function. A leg with a
wrong word still prints its energies, because a changed word is a result to
record. Exit `1` on any `FAIL`, `2` if only `OPEN` remains, `0` otherwise.

## Running it

Each request names one corner, so `klt sim` runs it on the host; the record
was taken with the two legs as two single-unit processes. Each takes about
14 to 18 minutes.

```bash
PDK_ROOT=<pdk root> PDK=gf180mcuD klt sim sim/sense-latch-precharge/requests/sa_polarity_baseline.json \
  -o <dir>/baseline --report-out <dir>/baseline/klt-sim-report.json --format json
PDK_ROOT=<pdk root> PDK=gf180mcuD klt sim sim/sense-latch-precharge/requests/sa_polarity_inverted.json \
  -o <dir>/inverted --report-out <dir>/inverted/klt-sim-report.json --format json
python3 sim/sense-latch-precharge/polarity.py check-klt <dir>/baseline/klt-sim-report.json <dir>/inverted/klt-sim-report.json
```

Before committing a run, `polarity.py retain <report>...` (on reports written
under `corners/<record-id>/<leg>/`) moves each engine log beside its report and
replaces the host paths in it (`sim/README.md`, "Provenance hygiene").
Run it on fresh reports whose scratch corner directory is beside the report.
It refuses mismatched artifact paths or an existing retained log before
changing any files. The original superseded run is kept as committed.

The requests pin the repo's ngspice environment through
`options.ngspice_init`, taking the `set` lines of
`sim/lib/deck_adapter.py`'s `SPICEINIT_TEXT` rather than a copy, and keep the
engine log (`options.keep_artifacts`). A multi-corner follow-up belongs on
the batch fleet, never a local loop.

`gen-klt` regenerates every file under `testbench/` and `requests/`
byte-identically from the committed netlist; `gen-klt --check` exits `1` on
drift.
