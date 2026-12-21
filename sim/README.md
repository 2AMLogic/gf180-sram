# sim -- testbenches and PVT-corner evidence records

> **PINNED INPUT** — read this before editing this file (#461): this README is
> content-hash-pinned by the T1 item-9 testbenches-shipped attestation
> (`sim/testbenches.signoff.json`). ANY edit — even to this note — moves the
> pin and turns the `klt signoff (T1 tier-verdict freshness)` job red until
> you run `./signoff/regenerate.sh` and commit the refreshed pins plus
> `signoff/signoff-report.json` in the same PR.

This directory holds the ngspice testbenches and simulation results for the
four measurements `spec/sram.md`'s Characterization section ratifies (read
SNM, hold SNM, write margin, read/write access time), plus the
evidence-record convention that ties a testbench to a recorded result.
Full grids run through `sim/lib/deck_adapter.py` and `klt sim` (see
"Staged migration to `klt sim` deck mode" below); the retired local
launchers' records are the committed evidence. Per `CLAUDE.md`: "no claim
without a testbench... `sim/` results are append-only evidence."

## Testbench inventory

| Experiment dir | Testbench(es) | Measures | DUT access |
|---|---|---|---|
| `sim/read-snm/` | `testbench/tb_read_snm.spice` | Read SNM (butterfly-curve square side, cell held under a read access: BL precharged, WL asserted) | Device-level replica of one `bitcell_6t` half-cell (see "Why two of the testbenches don't `.include` the DUT" below) |
| `sim/hold-snm/` | `testbench/tb_hold_snm.spice` | Hold SNM (same fixture, WL deasserted -- standby/retention condition) | Device-level replica, as above |
| `sim/write-margin/` | `testbench/tb_write_margin.spice` | Write margin, as write trip voltage (WTV): the weakest "0" a write driver can present on the losing bit line and still flip the cell within a fixed pulse width. WTV **is** the recorded margin — a real write driver presents 0 V, so WTV bounds its head-room before the write stops working, and `spec/sram.md`'s "positive margin at every corner" applies to it verbatim. It is a cell-level figure that is optimistic against a real driver: the bench holds the complement line stiffly at VDD rather than letting a driver load it, so a real driver's head-room is at most WTV (see the bench header, issue #588). (`sim/signoff-summary.md` derives it the same way, as WTV directly; issue #59 fixed an earlier `VDD - WTV` inversion in that rollup that scored an unwritable cell as best-in-class.) | `.include`s `design/netlist/bitcell_6t.spice` directly |
| `sim/access-time/` | `testbench/tb_read_access_time.spice` | Read access time: WL assertion to a defined bit-line sensing differential (3% of VDD) developing on the precharged-then-floated bit-line pair -- see "Read access time is a proxy metric" below | `.include`s `design/netlist/bitcell_6t.spice` directly |
| `sim/access-time/` | `testbench/tb_write_access_time.spice` | Write access time: WL assertion to the internal storage node `Q` crossing VDD/2 | `.include`s `design/netlist/bitcell_6t.spice` directly |
| `sim/macro-smoke/` | `testbench/tb_macro_write_read.klt.spice`, `testbench/tb_ctrl_pulse.klt.spice` | Functional write/read smoke of the macro top netlist (issue #203) and the control block's pulse widths, run with `klt sim` (27 corners, #217); the first records are single-corner local runs of the since-removed `tb_*.spice` flavor (#224). **Not a timing or margin result**. The macro testbench replaces the 8,192-cell array with a two-row reduced array and a 20 fF bit-line stand-in; see its records' "Limits" | `.include`s `design/netlist/sram_256x32.spice` (array subckt stripped into `sram_256x32.noarray.spice`) / `design/netlist/sram_ctrl.spice` |
| `sim/wordline-rc/` | `testbench/tb_wl_rc_<topology>_<R>.klt.spice` | Far-end wordline delay of the extracted 128-cell row (left-fed), a centre-fed pair of 64-cell halves and a 64-cell row, driven by the real `rowdrv`, at `ss_125c_2.97v` (issue #204; the "Wordline RC gate" of `spec/periphery-architecture.md`). One corner only; see `sim/wordline-rc/README.md` and `spec/wordline-rc-decision.md` | Extracted netlists under `sim/wordline-rc/dut/` (`klt extract --parasitics --distributed-rc`), `.include`d via `.ported.spice` copies |
| `sim/bitcell-leakage/` | `testbench/tb_bitcell_leakage.klt.spice` | Standby (hold-state) VDD-rail leakage of one `bitcell_6t` at the DC operating point (WL=0, BL=BLB=VDD, Q=1), run with `klt sim` over the 27 corners (issue #310); arithmetic x8192 array-core bound is core-only, not macro leakage. A recorded quantity, **no threshold**; cold-corner values sit at the simulator `gmin` floor, see the record's Limits | `.include`s `design/netlist/bitcell_6t.spice` directly (flat) |
| `sim/min-clock-pulse/` | `testbench/tb_min_clk_<h><l>.klt.spice` (one generated body per swept grid point) | Minimum clock pulse width: shortest `CLK` high and low width at which the macro still completes a correct write/read, per corner of the 27-corner set, over two 1-D sweeps (high ∈ {4…14} ns at low = 10 ns; low ∈ {4…10} ns at high = 10 ns; 2 ns grid; issue #328). **No pass threshold**; the stimulus constants are derived per variant so the bench, not the macro, sets the schedule | Same reduced array as `sim/macro-smoke`: `sram_256x32.noarray.spice` copy with the array subckt replaced by the two addressed rows + 20 fF bit-line stand-ins |
| `sim/access-power/` | `testbench/tb_access_power.klt.spice` | Dynamic supply charge drawn from `VDD` over one full write cycle and one full read cycle of the macro top netlist, converted to energy per access at each corner's own supply (`E = Q x VDD`), run with `klt sim` over the 27 corners (issue #329). The circuit and stimulus are `sim/macro-smoke`'s generated body unchanged (imported from `smoke.py`, not forked), so the energy is attributable to the operating point that testbench already grades functionally. A recorded quantity, **no threshold**; the reduced array, the 20 fF bit-line stand-ins **and** the 32 x 20 fF `Q[*]` output load are all inside the number -- see the record's Limits | `.include`s `sim/macro-smoke/testbench/sram_256x32.noarray.spice` (the one checked-in array-stripped copy of `design/netlist/sram_256x32.spice`) |
| `sim/macro-timing/` | `testbench/tb_macro_timing_<deck>.klt.spice` (one generated body per deck) | Macro pin timing for the Liberty tables (issue #559): rising-edge CLK-to-`Q`, rise and fall, all 32 `Q` bits (`clkq_c<load>`, crossing series at 50 % of each corner's own VDD, per-bit `Q` load `<load>` fF), the `Q` output transition times on the same circuit (`clkq_slew_c<load>`, issue #838: the same crossing series at 10 %, 50 % and 90 % of VDD, the elapsed time between each bit's own threshold crossings (t90 - t10 for a rise, t10 - t90 for a fall)), and setup / hold of `A`, `CEN`, `GWEN` (read and write mode, one functional trial per swept offset) and `D`, `WEN` (write mode, 32 parallel per-bit trials; `D` in both data polarities, `arc_d` capturing 1 and `arc_d_zero` capturing 0 over a word read back as ones, issue #840), each graded by what the macro did in the cycle. A recorded quantity, **no threshold**; the same reduced array, 20 fF bit-line stand-ins and 20 fF `Q[*]` load as `sim/macro-smoke` -- see `sim/macro-timing/README.md` and the record's Limits | `.include`s `sim/macro-timing/testbench/sram_256x32.noarray.spice` (a byte-for-byte copy of `sim/macro-smoke/testbench/`'s array-stripped DUT) |
| `sim/sa-offset/` | `testbench/tb_sa_offset.spice` | Input-referred offset of the `io_slice` sense latch (issue #856): the committed slice given an imposed `mblb`-minus-`mbl` differential at `s_en`, with `eqn` on the committed `wl_en_n` phase, and read for which side latched. A stimulus sweep under per-instance mismatch over the 9-corner Monte Carlo subset, fitted per corner by `klt yield-threshold` (probit: offset mean and sigma with profile-likelihood intervals, a determinism control and a mismatch-scaled negative control). A recorded quantity, **no threshold**; the mean carries the slice's asymmetric `Q`-flop input load and the selected column's bit-line capacitance is absent -- see `sim/sa-offset/README.md` and the record's Limits | `.include`s `design/netlist/io_slice.spice` (the committed slice, unmodified) |
| `sim/sense-latch-precharge/` | `testbench/tb_sa_polarity_<leg>.klt.spice` (one generated body per leg) | Paired one-corner measurement of the sense-latch pull-up gate wiring (issue #854): the committed wiring, `eqn` tied to the inverted access pulse `wl_en_n` (pull-ups on during an access), against a simulation-only copy that ties it to `wl_en`, at `tt`/25 C/3.30 V. Per leg: every sampled smoke word, the `sim/access-power` write and read energies, the latch gate voltage in idle and at sense enable, the latch's input differential at sense enable for both read polarities, and the `wl_en`/`s_en`/`q_clk` crossings. A recorded quantity, **no threshold**; one corner, two of 32 bits probed for the differential, the same reduced array and stand-ins as `sim/macro-smoke` -- see `sim/sense-latch-precharge/README.md` and the record's Limits | `baseline` `.include`s `sim/macro-smoke/testbench/sram_256x32.noarray.spice`; `inverted` `.include`s `sim/sense-latch-precharge/testbench/sram_256x32.noarray.eqn_wl_en.spice` (that committed DUT with the 32 `XXio<n>` latch-gate pins tied to `wl_en`, generated) |
| `sim/pex/access-time/` (nested: post-layout, `sim/pex/README.md`) | `testbench/tb_read_access_time.pex.spice`, `testbench/tb_write_access_time.pex.spice` | Read and write access time re-measured on the extracted bitcell, `klt pex`-native, over the same 27 corners -- the parallel post-layout benches behind the schematic-vs-extracted delta that closed T1 item 7 (#95), each with its own disclosed simplifications vs. the `sim/access-time/` rows above | `.include`s `../dut/bitcell_6t_subckt.spice` (a `.SUBCKT`-wrapped copy of `design/netlist/bitcell_6t.spice`'s device cards, generated by `access-time/dut/generate.sh`), `X`-instantiated |
| `sim/pex/write-margin/` (nested: post-layout, `sim/pex/README.md`) | `testbench/tb_write_margin_schematic.spice`, `testbench/tb_write_margin_extracted.spice` | Write trip voltage by the by-hand extraction workflow: the ratified bench's phases and bisection run twice (schematic SUBCKT vs extracted netlist) over the 27 corners and diffed per corner -- the write-margin measurement that closed T1 item 7 (#95) | Same structure as `sim/write-margin/testbench/tb_write_margin.spice`, DUT-`.include`-swapped: schematic side `.include`s `../access-time/dut/bitcell_6t_subckt.spice` (reused, not duplicated), extracted side `../dut/extracted-netlist.spice` |

Each experiment directory follows the same layout (adapted from
[`2AMLogic/gf180-bandgap`](https://github.com/2AMLogic/gf180-bandgap)'s
`sim/README.md` evidence-record convention, cited per `CLAUDE.md`'s
instruction to use this org's other gf180mcu canary as a reference rather
than re-deriving one from scratch):

```
sim/
  <experiment-slug>/            # e.g. read-snm, write-margin
    testbench/                  # the fixed testbench source(s), reused
                                 # unmodified across every corner run
    netlist-snapshots/
      <record-id>.spice         # frozen copy of the testbench as actually
                                 # used for that record
    corners/
      <record-id>/
        <corner-id>.log         # raw ngspice output, one per PVT point
    records/
      <record-id>.md            # append-only summary record
```

- **`<record-id>`** = `<YYYYMMDD>-<HHMMSS>-<short-git-sha>`, minted fresh on
  every sweep invocation. Every record currently committed under
  `sim/*/records/` was minted by `sim/lib/run_corner_sweep.sh`, the local
  corner-sweep launcher the #230 deck-mode cutover retired; a re-run never
  edits an existing record, it mints a new one. Nothing under `corners/`,
  `netlist-snapshots/`, or `records/` is ever edited or deleted after being
  committed (see "Append-only rule" below).
- **`<corner-id>`** = `<process>_<temp>c_<supply>v`, e.g. `ff_-40c_2.97v`,
  `tt_25c_3.30v`, `ss_125c_3.63v` -- one per point in the ratified 27-corner
  matrix below.
- **`sim/deck-parity/`** sits beside the experiment directories and is *not* a
  record directory: it holds parity receipts for the staged `klt sim` deck-mode
  migration (#230) -- evidence that the migrated generator reproduces a
  committed number, never a new claim about the cell. See
  `sim/deck-parity/README.md` and "Staged migration to `klt sim` deck mode"
  below.

## The ratified 27-corner PVT matrix

Per `spec/sram.md`'s "Characterization" -> "Corner set" (which this repo's
testbenches sweep exhaustively, not as a subset):

| Axis | Points |
|---|---|
| Process | `ff`, `tt`, `ss` |
| Temperature | `-40 C`, `25 C`, `125 C` |
| Supply | `2.97 V`, `3.30 V`, `3.63 V` (±10% of the 3.3V target) |

3 x 3 x 3 = 27 corners, every one of them run for every record -- a corner
that fails to converge or measure is recorded as an **open result** (see
each testbench's own comments and the record-generation convention in
"Summary record format" below), never silently dropped from the set, per
`spec/sram.md`'s
Signoff definition.

`spec/sram.md`'s "Corner set" section computed this same product as "9
corners" until #53 corrected it to 27 (`spec/corner-count-correction.md`);
the *set* never changed, and records committed before that correction carry
the old "9" in their generated prose while listing all 27 rows, because
records are never edited after the fact (see "Append-only rule" below).

`process` labels `ff`/`tt`/`ss` map onto the PDK model file's own `.LIB`
section names as `ff`->`ff`, `tt`->`typical`, `ss`->`ss` (gf180mcu's
`sm141064.ngspice` calls its nominal corner "typical", not "tt" --
`sim/lib/corner_matrix.py`'s `LIB_SECTION` owns this mapping, so every
record's `<corner-id>` still reads `tt_...`, matching the ratified spec's
own vocabulary).

## Pinned PDK revision

`open_pdks` commit `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (issue #173; installed with
[ciel](https://github.com/fossi-foundation/ciel) 2.6.1 under `~/.ciel`). The
single machine-read definition is `sim/lib/pdk_pin.txt`; `sim/lib/pdk_env.sh`
and `design/xschemrc` both read it. Records
committed before #173 ran under the previous pin `c6d73a35f524070e85faff4a6a9eef49553ebc2b` (volare,
`~/.volare`) and stay as they are -- append-only evidence; re-qualification
under the new pin lands as new records. Variant `gf180mcuD` (`spec/pdk-variant-decision.md` -- the SPICE model files
`sim/lib/pdk_env.sh` resolves below are byte-identical between `gf180mcuC`
and `gf180mcuD`, so every record committed under `sim/*/records/` and
`sim/*/mc/records/` while this repo cited `gf180mcuC` remains valid
evidence; a re-run against `gf180mcuD` would reproduce the same values).
`sim/lib/pdk_env.sh` resolves the installed PDK (via `PDK_ROOT`+`PDK`,
`GF180_PDK_PATH`, or a standard install prefix -- same resolution order
`design/xschemrc` already established) and reports the resolved
`open_pdks` version whenever it is sourced (the retired
`run_corner_sweep.sh` launcher printed it at the top of every invocation;
`sim/pex/*/generate.sh` still do), so a drifted install is visible rather
than silent: `pdk_env.sh` also **fails**
(non-zero, naming found vs pinned revision) if the resolved tree's revision --
read from the `/versions/<sha>/` path component, else a `SOURCES` file -- is
not the pin, so a leftover `~/.volare` tree cannot be used silently. Reuse this same pin for
consistency unless a documented reason requires bumping it.

## Staged migration to `klt sim` deck mode (#230, complete)

`run_corner_sweep.sh` (a serial 3x3x3 bash loop of `ngspice -b`) and the
`run_mc_campaign.py` process pool were a hand-launched local grid, which
dispatch workers must not run (host policy: grids go through `klt sim`).
They were **retired at cutover** (the operator ruling of 2026-10-19's final
gate): `sim/lib/run_corner_sweep.sh` and the pool/CLI in
`sim/lib/run_mc_campaign.py` are gone as of the cutover PR, which the
operator ruling's evidence requirements had gated on (a) the full parity
receipts below and (b) the evidence-environment decision --
[`spec/environment-pin-decision.md`](../spec/environment-pin-decision.md)
(operator ruling, 2026-11-17: future campaigns run pinned). The four
characterization families carry their own `.control` blocks (`wrdata`,
bisection) and must run unmodified for comparability with the append-only
records, so the migration target was `klt sim`'s **precomposed-deck**
transport (`decks` request), not reshaping the testbenches. What survives
of the retired MC launcher is its identity library -- `run_mc_campaign.py`
now holds only `derive_seed`/`build_corner_inc`/the `RESULT:` grammar
(imported by `deck_adapter.py`, so every fleet deck stays byte-identical
to what the pool staged); running it as a CLI prints a tombstone that
points here.

**The adapter (offline stageable, live-verified):** `sim/lib/deck_adapter.py`

```bash
sim/lib/deck_adapter.py families
sim/lib/deck_adapter.py build read-snm --stage-dir /tmp/stage --request-out /tmp/stage/request.json
sim/lib/deck_adapter.py build read-snm --corner tt:25:3.30 ...  # bounded: one corner
sim/lib/deck_adapter.py reduce read-snm <klt-sim-report.json> \
  --request /tmp/stage/request.json                             # caller-owned grading
```

* `build` stages the same per-corner scratch the retired launcher composed
  (testbench, generated `corner.inc`, DUT netlist) and writes a deck-list
  request. The only
  deck-byte change is `@@REPO_ROOT@@` -> `.` (deck mode refuses absolute includes);
  source and composed sha256 are in the request's `x_gf180_sram_adapter` block.
  `--corner process:temp:vdd` (repeatable) bounds the request to those ratified
  corners instead of all 27 -- how a parity run is kept to one corner. Only a
  corner the spec already ratifies can be named, and the selection is recorded
  in the request so `reduce` expects exactly it.
* `reduce` re-applies the retired launcher's grading (`RESULT:`/`RESULT-ERROR:`,
  `snm_extract.py`). Deck mode reports process success only: exit 0 is never a
  PASS, and missing corners, duplicate/unexpected ids, missing declared outputs
  and timeouts all come back `OPEN`. Pass `--request <the file build wrote>` to
  grade a bounded run: it pins the expected corner set and checks every
  executed `units[].deck_sha256` against the composed deck -- a unit that
  reports no `deck_sha256` is itself a coverage error -- so deck drift, or a
  deck whose bytes cannot be checked, is a coverage error rather than a
  silent pass.
* `mc-build` / `mc-reduce` are the Monte Carlo counterpart (what the retired
  `run_mc_campaign.py` pool used to do): one deck per (corner, kind, sample)
  -- two (L/R) per sample for the `snm-pair` SNM families -- with
  `corner.inc` bytes from `run_mc_campaign.build_corner_inc` and seeds from
  its `derive_seed` (imported, not re-derived; the request records every
  unit's seed and `mc-reduce` refuses a request whose seeds drifted).
  `mc-reduce` regroups a deck report into the per-seed `(index, results,
  errors)` tuples the pool's `run_batch`/`run_batch_pair` returned, plus
  the `klt yield` sample-set measurement blocks. Same fail-closed
  rules as `reduce`, including the deck check: every unit's `deck_sha256`
  must equal the request's composed deck, and a unit that reports none is
  itself a coverage error; exit 0 is never a PASS. Example:
  `sim/lib/deck_adapter.py mc-build read-snm --corner tt:25:3.30 --corner ff:125:2.97 --seed 1 --stage-dir /tmp/mc --request-out /tmp/mc/request.json`
* `sim/lib/test_deck_adapter.py` (in `npm test`) covers this offline with stub
  reports. Stub results are contract checks, **not** physical evidence.

**Corner grid, verified live (2026-11-14 one corner, 2026-11-15 the full
matrix):** `sim/deck-parity/20261114-tt_25c_3.30v.md` and
`sim/deck-parity/20261115-full-grid.md` are the parity receipts the operator
ruling of 2026-11-14 authorised (the 2026-11-15 one under the Curator's
delegation to schedule the follow-up corners): first `tt_25c_3.30v`, then all
five families over **all 27 ratified corners** (one `klt sim --batch-set`,
135 units), through `klt sim` deck mode on the batch fleet. Together they
settle prerequisites 1 and 2 below for the deterministic corner grid.

**Monte Carlo, verified live (2026-11-15 two corners, 2026-11-16 the full
matrix):** `sim/deck-parity/20261115-mc-2corner.md` is the **first live run
of the MC deck-mode path** (3,040 units, unpinned environment);
`sim/deck-parity/20261116-mc-9corner.md` completes the committed **9-corner
matrix** for the three MC families (`read-snm`, `hold-snm`, `write-margin`)
-- 13,680 units in two phases (the first submit crashed mid-upload on the
serial-upload gap `2AMLogic/klayout-tools#5880`; its 16 collected shards
were reused after a byte-identical re-staging provenance check, and the 5
never-submitted shards were re-submitted and collected). All 5,400 mismatch
samples reproduce within the 30 uV gate (`write-margin` exact, worst SNM
delta 6 uV), all 108 determinism-control samples reproduce the committed
deterministic record **exactly** under the #346 `.spiceinit` pin, and the
committed negative-control **errored sets** match on every
(family, corner). The SNM negative-control *surviving values* diverge on a
minority of known-bad draws; a committed local A/B attributes every such
delta to the pin itself -- the committed MC campaign ran **unpinned** while
the deterministic campaign ran with compatibility modes -- so which
environment future campaigns standardize on is **decided** (operator
ruling, 2026-11-17): the pinned `hs a` environment, recorded as
[`spec/environment-pin-decision.md`](../spec/environment-pin-decision.md).
The comparison was made mechanically, by `parity_compare.py mc` (since
retired -- see `sim/deck-parity/README.md`, "Reproducing one"): it asserted
deck bytes and per-unit seeds against the *returned* units (independently
of `mc-reduce`'s own checks, as defense in depth) and compared per-sample
arrays.

1. *Executor capability* -- **met.** A `decks[]` request from this repo was
   accepted and executed end to end: runner `klt 0.9.0` on AMI
   `ami-09c14f55df4958cbd` (`c7i.4xlarge` spot, `us-east-1`), `ngspice 47`,
   `runner_compatibility: match`, `runner_request_features: {required:
   ["decks"], missing: [], status: "supported"}`. The `$PDK_ROOT/gf180mcuD/...`
   includes in `corner.inc` resolved on the worker (`units[].host_resolved`),
   so `build --pdk-dir` is not needed. Caveat: the worker publishes no PDK
   stamp (`PDK_ROOT=/opt/pdk`, `variant: null`), so `pdk_stamp_comparison` and
   `models_lib_comparison` come back `not_comparable` -- the measurement
   agreement is the only evidence the worker resolved equivalent models.
   (`2AMLogic/klayout-tools#4109` closed COMPLETED 2026-10-27, but its proof
   run was a sky130 `matrix-batch` request, which did not establish this.)
2. *Measurement parity receipt* -- **met for the full 27-corner deterministic
   matrix (2026-11-15) and the full 9-corner MC matrix (2026-11-16).** At
   every corner of the deterministic matrix, `write-margin`, `read-access`
   and `write-access` reproduce the committed record value exactly (108/108
   record metrics, zero delta), and `read-snm`/`hold-snm` differ against the
   record only through the documented #213 extractor change (see "Earlier
   SNM values over-read" below): with the pre-#213 extractor applied to the
   fleet's own sweep data they match to <= 1 uV (read SNM) / <= 7 uV (hold
   SNM) on the recorded metric -- no metric on any corner exceeded the 30 uV
   gate the since-retired `parity_compare.py` enforced. The Monte Carlo
   path is evidenced by `sim/deck-parity/20261115-mc-2corner.md` (first
   live run, 2 corners, 3,040 units) and
   `sim/deck-parity/20261116-mc-9corner.md` (the full
   committed matrix, 13,680 units): all 5,400 committed mismatch samples
   reproduce within the gate (`write-margin` exact, worst SNM delta 6 uV),
   all determinism-control anchors reproduce the deterministic record
   exactly under the #346 `.spiceinit` pin, and the committed
   negative-control errored sets match on every (family, corner). The SNM
   negative-control *surviving values* diverge on a minority of known-bad
   draws under the pin; the 20261116 receipt attributes every such delta to
   the pin by a committed local A/B (the committed MC campaign ran
   unpinned) -- an evidence-environment question, not a transport gap.
   `run_mc_campaign.py`'s pool is retired (cutover, below); the identity
   functions the receipts asserted with live on in that module. The
   mechanical comparison was `sim/lib/parity_compare.py` (corner and `mc`
   modes), driven per family with the record bindings from `RECORD_CLAIMS`
   in `render_signoff_table.py`; that comparator was retired after #230
   and #272 closed and remains in git history at the receipt commits (see
   `sim/deck-parity/README.md`, "Reproducing one").
3. *Cutover* -- **done.** Retiring `run_corner_sweep.sh`/the MC pool,
   switching the full-grid default to the deck-mode path, and rewriting the
   cold-start section below were gated on "the full MC matrix has its own
   receipt" (the 2026-11-16 receipt), on (a) the evidence-environment
   decision -- **decided** (operator ruling, 2026-11-17): future campaigns,
   deterministic and Monte Carlo, run under the pinned `hs a` environment,
   recorded as
   [`spec/environment-pin-decision.md`](../spec/environment-pin-decision.md)
   (the 2026-09-21 MC sample-sets are annotated unpinned by
   `sim/deck-parity/20261117-mc-unpinned-environment-annotation.md` and are
   re-qualified under the pin via #272) -- and on (b) the operator
   ruling's own final gate ("equivalent measurements and supported
   execution are established"), evidenced by the four receipts above. The
   retirement PR cites `sim/deck-parity/20261115-full-grid.md`,
   `sim/deck-parity/20261116-mc-9corner.md` and the decision record.
   Single-point probes stay local (see cold-start). The retired launcher's
   committed records are untouched, append-only evidence; minting *new*
   records (deterministic or MC) through the deck-mode path is future
   work, and the MC re-qualification under the pin is #272's.

The compat-mode history, measured rather than assumed: the committed 2026-08
deterministic logs carry `Note: Compatibility modes selected: hs a`; the
pre-#346 deck-mode fleet runs (2026-11-14/15) carried `Note: No compatibility
mode selected!` -- ngspice reads compatibility mode from the executing
host's `.spiceinit`, which deck mode did not transport. That cost a few
microvolts on the two geometric SNM metrics and nothing on the three
`RESULT:`-emitting families, quantified across the whole matrix by the
2026-11-15 full-grid receipt (worst recorded-metric delta 1 uV read SNM /
7 uV hold SNM, worst lobe 20 uV). Since #338/#346, deck mode **stages a
pinned run-directory `.spiceinit`**, and the 2026-11-16 MC receipt confirms
the deterministic anchors now reproduce **exactly** (0.0 V on all 108 ctrl
samples). The same receipt shows the pin is not value-neutral everywhere:
the committed *MC* campaign (2026-09-21) ran unpinned, so the pin moves the
SNM negative-control surviving values off those records (attributed by a
committed local A/B in that receipt) -- the two committed evidence families
were taken under different ngspice environments; which one future campaigns
standardize on is decided by
[`spec/environment-pin-decision.md`](../spec/environment-pin-decision.md)
(the pinned `hs a` environment).

This is issue #338, and the section below is its fix: a run-directory
`.spiceinit` staged onto every execution path. The request-level
`options.ngspice_init` was considered and rejected -- `klt sim` silently
drops it on the deck path (`2AMLogic/klayout-tools#5738`) -- so the staged
input, not the option, is the pin.

## The pinned ngspice environment (`.spiceinit`, issue #338)

Every ngspice invocation in this repo stages the same `.spiceinit` into the
run directory before the engine starts, so the environment a measurement
runs under is a property of the repo rather than of whichever host executes
it. Since the #230 cutover retired the two local launchers, the one
execution path is the `klt sim` deck-mode route (`sim/lib/deck_adapter.py`),
which stages the file into every unit directory as a declared deck input;
a hand-composed local single-point probe stages it via
`deck_adapter.py spiceinit` (see cold-start). Historically the retired
`run_corner_sweep.sh` and `run_mc_campaign.py` pool staged the same bytes,
and `sim/lib/test_deck_adapter.py` executed the launcher against a fake
ngspice shim to assert all three paths stayed byte-identical; the deck
staging and the CLI bytes remain asserted today. ngspice reads `.spiceinit`
from its current working directory, and every path sets that cwd to a
per-unit scratch directory; without the staged file the mode in force came
from the executing host's `~/.spiceinit` -- the committed 2026-08 corpus's
corner logs carry `Note: Compatibility modes selected: hs a`, while a
2026-11 fleet deck-mode run of the same corner carried `Note: No
compatibility mode selected!` (see `sim/deck-parity/`).

Two facts make the staged file load-bearing:

- **A run-directory `.spiceinit` *replaces* `$HOME/.spiceinit`** -- it does
  not merge with it (verified 2026-11-14, #338: a setting from the host's
  home file was not visible inside a deck that staged a `.spiceinit`). The
  staged file therefore carries every line the run needs, not just the mode.
- **`options.ngspice_init` is not a substitute on the deck path.** `klt sim`
  accepts it in a deck-list request and silently drops it
  (`2AMLogic/klayout-tools#5738`), so setting it would record a pinned mode
  that was never in force. The staged deck input is the mechanism; the
  option stays unset in every request this repo emits.

The pinned lines -- single source of truth `SPICEINIT_TEXT` in
`sim/lib/deck_adapter.py`; both builders stage it as a per-unit deck input
and record its sha256 in the request, and `sim/lib/test_deck_adapter.py`
asserts the staged bytes and the `spiceinit` CLI stdout stay identical to
the constant:

| Line | Why |
|---|---|
| `set ngbehavior=hsa` | the mode the committed corpus ran under (`hs a`), so the committed records stay reproducible, and the mode the gf180mcu ngspice model decks are written against (a distro-packaged ngspice supplies it via its own `spinit`; a locally built one does not) |
| `set num_threads=1` | fleet workers run units in parallel and rely on per-worker single-threaded ngspice; a run-directory `.spiceinit` would otherwise drop the host's setting and oversubscribe a shared worker |
| `set wnflag=1` | per-finger model binning (`W/NF`); **not** implied by `ngbehavior=hsa` (verified 2026-11-14, #338). Inert today -- every device in this repo is `nf=1`, so `W/nf == W` and bin selection cannot change -- but pinned so a future multi-finger device cannot silently change model-bin selection |

Evidence that the pin reaches the fleet and what it does to the numbers:
[deck-parity/20261114-tt_25c_3.30v-spiceinit-pin.md](deck-parity/20261114-tt_25c_3.30v-spiceinit-pin.md)
(bounded one-corner-per-family deck-mode run on the batch fleet, all five
families, worker stdout carrying the pinned mode; every committed record
value reproduced exactly).

## Cold-start invocation

Prerequisites: `klt` (klayout-tools) and `python3` on `PATH`; a gf180mcu
PDK install resolvable by `sim/lib/pdk_env.sh` (ciel-installed, or any
location it resolves -- see that file's header for the exact resolution
order). Since the #230 cutover, full grids go through `klt sim` deck mode
on the batch fleet -- never a hand-launched local `ngspice -b` loop (host
policy). The migrated path's measurement parity against the committed
records is evidenced by `sim/deck-parity/` (all 27 deterministic corners x
5 families, and the full committed 9-corner Monte Carlo matrix).

```bash
# 1. Install/point at the pinned PDK revision via ciel 2.6.1 (use
#    `uvx --from ciel==2.6.1 ciel ...` or a venv; not a host-wide install):
#      pip install ciel==2.6.1
#      ciel enable --pdk-family gf180mcu -l gf180mcu_fd_pr f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
export PDK_ROOT="$HOME/.ciel"        # parent of gf180mcuD/ -- adjust to your install
export PDK=gf180mcuD

# 2. Stage one full-grid request per family (no --corner: the all-27
#    default; add --corner process:temp:vdd, repeatable, to bound one):
mkdir -p /tmp/stage /tmp/out
for fam in read-snm hold-snm write-margin read-access write-access; do
  python3 sim/lib/deck_adapter.py build "$fam" \
    --stage-dir "/tmp/stage/$fam" --request-out "/tmp/stage/$fam/request.json"
done

# 3. Submit the whole grid as one batch set to the fleet (this is the grid
#    step: it goes through `klt sim`, never a local loop):
klt sim --batch-set /tmp/stage/*/request.json \
  --max-in-flight 5 --wait-for-capacity 600 \
  -o /tmp/out --report-out /tmp/out/batch-set-envelope.json --format json

# 4. Grade each family with the caller-owned reducer (exit 0 is never a
#    PASS; `overall: recorded` is). With five members the per-family
#    reports land at /tmp/out/request-<0..4>/report.json -- the family ->
#    member mapping is in the set envelope's manifest:
python3 sim/lib/deck_adapter.py reduce <family> /tmp/out/request-<i>/report.json \
  --request "/tmp/stage/<family>/request.json" \
  --outdir "/tmp/out/request-<i>" --json-out "/tmp/out/<family>-reduced.json"
```

Expected output: step 2 reports `wrote 27 decks` per family; step 4 prints
one line per corner (`tt_25c_3.30v: recorded {...}`, or the coverage error
that makes it `OPEN`). Every `RESULT: <key>_v = <value>` line is in volts;
every `RESULT: <key>_s = <value>` line (access time) is in seconds. A
corner that produced no valid measurement grades `OPEN` -- reported, never
silently dropped from the set, per `spec/sram.md`'s Signoff definition.

**Single-point probes stay local** (a debug probe, one operating point):
`klt sim /tmp/stage/<family>/request.json --backend local` runs one request's units
on the host, and `deck_adapter.py build <family> --corner tt:25:3.30`
bounds a request to one corner first. To drive a testbench completely by
hand instead (e.g. while iterating on the testbench itself), see "ngspice
control-language notes" below for the two substitutions (`corner.inc`,
`@@REPO_ROOT@@`) a bare `ngspice -b tb_*.spice` invocation needs done
manually first -- and stage the pinned environment into that scratch
directory: `python3 sim/lib/deck_adapter.py spiceinit > <scratch>/.spiceinit`.

## Why two of the testbenches don't `.include` the DUT

`sim/write-margin/` and `sim/access-time/` `.include` `design/netlist/bitcell_6t.spice`
directly -- and it works as a *flat* include, not a subcircuit call, because
xschem's batch netlister comments out that file's `.subckt`/`.ends` wrapper
(it was netlisted as a standalone top-level schematic, not as a child of
another one -- see `design/README.md` "Regenerating the netlists"). That
means `.include`ing it exposes its internal storage nodes `Q` and `QB` as
ordinary top-level nets alongside its `BL`/`BLB`/`WL`/`VDD`/`VSS` ports,
which is exactly what write-margin and access-time need (driving/reading
the bit lines and wordline, then reading `Q` directly).

`sim/read-snm/` and `sim/hold-snm/`, by contrast, do **not** `.include` that
file. The classical butterfly-curve SNM extraction (Seevinck et al.,
"Static-Noise Margin Analysis of MOS SRAM Cells," IEEE JSSC 1987) needs to
sweep one storage inverter's input independently of the other's output --
i.e. it needs to *break* the cross-coupled feedback loop, not just read both
sides of it. That is not possible working only with `bitcell_6t`'s exposed
nodes (`Q`/`QB` are wired directly to each other's gates by the netlist;
there is no port to inject a decoupling source through without editing the
DUT itself, which is out of this issue's scope -- `design/` is a read-only
dependency here). Both SNM testbenches instead build one storage inverter +
its access transistor at the device level, using the exact same models,
`W`/`L`, and parasitic-area formulas as `design/netlist/bitcell_6t.spice`
(cited verbatim in each testbench's header) -- this is the standard,
documented workaround for characterizing a black-box bistable cell's
noise margin, not a shortcut around the real DUT. Because `bitcell_6t`'s two
half-cells are identical devices, one inverter's Vout-vs-Vin sweep *is* the
other inverter's transfer function too (the second butterfly branch is the
same curve reflected about the `Vout=Vin` diagonal), so a single DC sweep
per corner is sufficient -- see `sim/lib/snm_extract.py`'s module docstring
for the full derivation and, importantly, for why that script composes the
sweep with itself (`f(f(x))`) rather than building an explicit
sorted-and-swapped inverse table, which turned out to be numerically
fragile near a saturated VTC rail during this issue's own validation.

## Read access time is a proxy metric

`design/sram_256x32_array.sch`'s array core (per `design/README.md`) is
storage cells only -- address decode, column mux, sense amp, and write
driver are out of scope for the design issue that produced it (#21) and have
not been drawn. `spec/sram.md`'s "valid Q output" therefore has no sense-amp
output to measure yet. `tb_read_access_time.spice` instead measures exactly
the primitive spec/sram.md itself allows for when full-array/full-macro
simulation isn't available ("a representative column/bitcell testbench"):
the delay from wordline assertion to the precharged, then floated, bit-line
pair developing a 3%-of-VDD sensing differential -- a conservative,
commonly-cited minimum offset a real sense amp would need. Once a sense amp
is designed (a downstream issue), replace this proxy with a true
clock-to-`Q` measurement through that circuit; this testbench's structure
(corner sweep, record format) does not need to change to accommodate that,
only its `.meas` target.

## ngspice control-language notes

Two mechanisms recur across these testbenches and are non-obvious enough to
call out explicitly (both were wrong on the first attempt during this
issue's implementation, and the failure mode in each case is silent/wrong
rather than a clear error):

- **`.param` values are not directly readable from a `.control` block.**
  `let x = VDDC` (where `VDDC` is a `.param`) fails with "no such device or
  model name". The documented workaround: read the value off a device that
  was itself set from that parameter, via `@<device>[<attr>]`, e.g.
  `let vddc_ctl = @vvdd[dc]` after `VVDD VDD 0 DC VDDC`. Every testbench
  here names its supply source `VVDD` for exactly this reason. Compute any
  needed derived value (half, a percentage, ...) as its own `let` first,
  then substitute it into a `meas`/`alterparam` command with `$&name` --
  `meas tran ... val=$&vddc_half rise=1` works; `val={VDDC/2}` and
  `val='VDDC/2'` do not inside a `.control` block (both parse fine in
  ordinary netlist-level lines, e.g. `.dc VIN 0 {VDDC} ...`, which is why
  the two forms look interchangeable until they aren't).
- **A parameter sweep loop is `alterparam <name> = $&<vector>` followed by
  `reset`, inside a `dowhile`/`foreach`** -- `alter <name> = ...` (no
  `param`) targets a device instance, not a `.param`, and silently fails to
  change anything for a parameter substituted into a source's waveform.
  `sim/write-margin/testbench/tb_write_margin.spice`'s bisection-style
  search over the write-trip voltage is the worked example.

## Netlist provenance and the `@@REPO_ROOT@@` substitution

`sim/write-margin/testbench/tb_write_margin.spice` and both
`sim/access-time/testbench/*.spice` files `.include` the DUT via a
`@@REPO_ROOT@@/design/netlist/bitcell_6t.spice` placeholder, not a
repo-relative path. The retired `sim/lib/run_corner_sweep.sh` substituted
`@@REPO_ROOT@@` with the checkout's absolute path before copying the
testbench into each corner's scratch working directory (a `mktemp -d`
outside the repo tree, so a repo-relative `.include` would not resolve
there); `sim/lib/deck_adapter.py`'s builders make the same substitution
with `.` (deck mode refuses absolute includes, and the DUT netlist is
staged beside the deck). Running one of these three files directly with a
bare `ngspice -b tb_*.spice` (a single-point probe, bypassing the adapter)
requires substituting that token yourself first, e.g.
`sed "s|@@REPO_ROOT@@|$(pwd)|g" tb_write_margin.spice > /tmp/tb.spice`.

## Summary record format

Each `records/<record-id>.md` (every committed one was auto-generated by
the retired `run_corner_sweep.sh`; a future re-run mints a new record the
same way through whatever generator supersedes it) carries:

- **Record ID** -- matches the filename and the corresponding
  `netlist-snapshots/`/`corners/` subdirectory.
- **Claim** -- the `spec/sram.md` row this record substantiates (passed as
  this script's 4th argument).
- **Netlist provenance** -- `schematic` for every record here. `layout/`
  now exists (issue #22) and a bitcell parasitic extraction has been
  produced (`sim/pex/`, issue #23); issue #95 closed T1 item 7 (post-layout
  PEX) with new, *parallel* schematic-vs-extracted delta artifacts under
  `sim/pex/access-time/` and `sim/pex/write-margin/` (see `sim/pex/README.md`)
  for write/read access time and write margin, and documented (with
  evidence) that no PEX-compatible path exists for read/hold SNM. None of
  that re-runs *these* ratified corner records themselves, which stay
  `schematic` -- a future post-layout re-run of one of these specific
  claims would record `extracted` here instead and reference the record it
  supersedes via **Supersedes**.
- **Corner matrix run** -- always the full 9-point matrix (see above); a
  record that ever runs a subset must say why, per this convention.
- **Statistical convention** -- `N/A` for every record under `corners/` (a
  corner-matrix claim, not a Monte Carlo/mismatch distribution claim). The
  Monte Carlo/mismatch claims live in their own record tree under
  `sim/<experiment>/mc/` and carry their own convention field -- see
  "Monte Carlo / yield evidence records" below.
- **Result** -- every corner's `RESULT:` line(s) verbatim, plus an overall
  `recorded`/`OPEN` rollup (`OPEN` for any corner that produced no valid
  `RESULT:` line -- see "Append-only rule" below for what happens to that
  record).
- **Links** -- the testbench, netlist snapshot, and raw per-corner log
  directory, all repo-relative.
- **Timestamp / author**.
- **Supersedes** -- `(none)` for every record here (all first records for
  their claim); a later corrected or post-layout re-run of the same claim
  would reference the record it supersedes.

## Append-only rule

Nothing under `corners/`, `netlist-snapshots/`, or `records/` is edited or
deleted once committed -- including a record whose Result rolls up to
**OPEN**. A corner that fails to converge or measure is not a reason to
delete or rerun-and-overwrite that record; it is the recorded evidence that
the corner was attempted and did not close, per `spec/sram.md`'s Signoff
definition ("Any corner that cannot be closed is recorded as an open result
in `sim/`, not silently dropped from the corner set"). A fix (to the
testbench, the bitcell sizing, or the corner itself) gets verified by a
**new** record, referencing the one it supersedes.

## Provenance hygiene in evidence records (issue #109)

Because every record here is committed, published, and append-only, whatever
a harness writes into one is permanent -- so the record-generating harnesses
(historically `run_corner_sweep.sh` and `run_mc_campaign.py`, and any
generator that supersedes them) never embed this host's absolute filesystem
paths (e.g. `/Users/<name>/...`, or an agent's `.loom/worktrees/issue-N/...`
checkout path) into a newly-generated record. This follows the model
`klt env-provenance` (2AMLogic/klayout-tools,
`docs/cli/env-provenance.md`) documents -- repo-relative paths for anything
inside this repo, and *identity, never location* (name + version, no path
at all) for anything genuinely external, like a PDK install:

- **No env-provenance shim**: `run_mc_campaign.py` (retired at cutover;
  its committed sample-sets are the pattern) built the `pdk` identity block
  inline. `klt env-provenance emit` (host/OS/tool-version blocks,
  `--path` normalisation) does not pin PDK variant/version, so it is not a
  drop-in for that block -- a future MC record minter reproduces the block
  the same way.
- **PDK identity, not location**: every `**PDK**:`/`pdk` field records the
  PDK variant name and its resolved `open_pdks` version (e.g. `gf180mcuD`,
  `f6eeac7...`), never the absolute install path (`~/.ciel/gf180mcuD` on
  one host, something else on another) -- the same `{name, source, version}`
  shape `klt extract`/`klt pex`'s own `provenance.pdk` block already uses.
- **`klt yield`'s echoed `samples` field**: the retired `run_mc_campaign.py`
  invoked `klt yield` from inside the `yield-reports/` directory (`cwd`)
  with a report-relative sample-set path (`../samples/<id>.json`), so the
  `samples: ...` line `klt yield` echoes into its own JSON/text report is
  relative to the report itself. The `klt signoff` grader (0.6.0+) resolves
  that path beside the report before its own working directory, so the
  cited report verifies from any grader working directory (issue #160).
  Any future MC record minter must keep this invocation shape. Reports
  minted earlier carry a repo-relative form and are kept append-only; the
  `<id>.relpath.{json,txt}` pairs are re-renders of the same sample
  documents in the report-relative form.
- **Documented exceptions** (absolute by necessity, never committed as a
  recorded value): the `@@REPO_ROOT@@` substitution above (used only inside
  a `mktemp -d` scratch directory outside the repo, never written into a
  committed file -- see "Netlist provenance and the `@@REPO_ROOT@@`
  substitution"); xschem's own `** sch_path:`/`** sym_path:` netlist header
  comments (`design/README.md`, "Absolute-path exception").

## Monte Carlo / yield evidence records

The corner records above answer "does this sizing have margin at every
ratified PVT point?" They cannot answer "does it have margin on a part that
actually came out of a fab?", because a corner matrix moves every device
together and real silicon does not: the two halves of a 6T cell draw
*independent* threshold and current-factor offsets, and inter-inverter
mismatch is the dominant real failure mode for both SNM and write margin.
That is a statistical claim, and per klayout-tools'
`docs/design-evidence-tiers.md` item 6 a statistical claim needs Monte Carlo
evidence with a recorded seed, a sample count, a deterministic negative
control, and results **combined with — not instead of —** process corners,
published as a `klt yield` JSON report.

Those records live in a parallel tree beside the corner records, never
replacing them:

```
sim/
  <experiment-slug>/
    corners/ records/ ...        # the deterministic 27-corner evidence above
    mc/
      samples/
        <record-id>.json         # the klt yield sample-set document: every
                                 #   individual draw, per corner, plus the
                                 #   negative control's own draws
      yield-reports/
        <record-id>.json         # `klt yield --format json` -- the machine-
                                 #   checkable artifact item 6 asks for
        <record-id>.txt          # the same report, `--format text`
      raw-logs/
        <record-id>/
          <corner-id>.log        # one line per draw: sample index, the seed
                                 #   that produced it, and its value (or the
                                 #   reason it produced none)
          summary.json           # per-corner rollup + full campaign metadata
      records/
        <record-id>.md           # append-only summary record, same field set
                                 #   as the corner records plus the MC rows
```

`<record-id>` and the append-only rule are exactly as above: a re-run mints a
new id and never edits an existing record.

The campaign's records carry their own conventions: the offset is a threshold that no draw
shows directly, so a campaign is a sweep of stimulus levels rather than one value per
draw and `klt yield-threshold` fits `mu`/`sigma` over the per-draw decisions.
`sim/sa-offset/` (issue #856, the sense-amp offset) is this shape; `sim/lib/threshold_campaign.py`
stages and reduces it and `sim/lib/mint_threshold_records.py` mints its tree, with the same
seed derivation, controls and append-only layout as the three bitcell campaigns above.

### Running a campaign

The three campaigns whose records are committed here were produced by the
retired local pool (`sim/lib/run_mc_campaign.py --experiment ...`); each
committed record's own "Reproduce" section carries its exact command line,
kept as the historical provenance of that evidence. Since the #230 cutover
the generator is the deck-mode path, proven end to end by
`sim/deck-parity/20261115-mc-2corner.md` and
`sim/deck-parity/20261116-mc-9corner.md` (the latter is the full committed
9-corner matrix, 13,680 units):

```bash
# one request per family -- at least two --corner points (never
# nominal-only); each family's own negative-control parameters are in its
# committed record's Reproduce block
python3 sim/lib/deck_adapter.py mc-build read-snm \
  --corner tt:25:3.30 --corner ff:125:2.97 \
  --n 200 --n-control 4 --n-nc 100 --nc-mismatch-scale 20 \
  --seed 20260817 --stage-dir /tmp/mc/read-snm --request-out /tmp/mc/read-snm.json

# the grid goes to the batch fleet as one batch set (never a local pool):
klt sim --batch-set /tmp/mc/read-snm.json /tmp/mc/hold-snm.json \
  /tmp/mc/write-margin.json --wait-for-capacity 600 \
  -o /tmp/mc/out --report-out /tmp/mc/out/envelope.json --format json

# caller-owned grading (seed identity, deck bytes, OPEN-never-PASS):
python3 sim/lib/deck_adapter.py mc-reduce read-snm /tmp/mc/read-snm.json \
  /tmp/mc/out/request-0/report.json --outdir /tmp/receipt/read-snm \
  --json-out /tmp/receipt/read-snm/reduced.json
```

`mc-reduce`'s output carries the `klt yield` sample-set measurement blocks,
so a future record minter can build a sample-set document, run `klt yield`
on it (from inside the report directory, report-relative samples path --
see "Provenance hygiene" above) and mint the next `Supersedes` record.
Minting new MC records under the pinned environment (re-qualifying the
2026-09-21 sample-sets, which were taken unpinned) is #272's
re-qualification, deliberately not done by the cutover.

### Which corners, and why not all of them

`spec/sram.md`'s corner set is process × temperature × voltage, "all
combinations". The MC campaigns run a **9-point subset** of it, chosen to
cover every one of the nine process × temperature cells and all three supply
levels, and to include the corner the deterministic records already identify
as worst for read SNM (`ff_125c_2.97v`) and the one they identify as best
(`ss_-40c_3.63v`), so the campaign brackets the observed range rather than
sampling the middle of it. Each committed record names its own corner list.

This is a subset because MC multiplies the corner count by the sample count,
not because the remaining points are uninteresting — the deterministic
records still cover the matrix exhaustively, and the MC records say so in
their "Corner matrix run" field. **No estimate is pooled across corners**:
each corner is its own measurement with its own limits, its own confidence
interval, and its own negative control, because each corner is a different
population.

### What is randomized

Per-instance device mismatch only — gf180mcu's `sm141064.ngspice` gates
threshold-voltage and current-factor jitter (`delvto='mis_vth*sw_stat_mismatch'`,
`mulu0='1-mis_k*sw_stat_mismatch'`) behind the single `.param
sw_stat_mismatch` switch, and the campaign sets it per batch. Global process
variation is *not* resampled: it is carried by the corner axis, which is what
"combined with, not instead of, process corners" means here concretely.

Seeding is reproducible end to end. The campaign takes one base `--seed`, and
each individual draw's ngspice `.options seed=` value is
`sha256(base_seed:corner_id:batch_kind:sample_index)` truncated to a positive
31-bit integer — never Python's salted built-in `hash()`. Every seed is
written into `raw-logs/<record-id>/<corner-id>.log` next to the value it
produced, so any single draw can be re-run in isolation.

### Two controls, doing different jobs

| Batch | `sw_stat_mismatch` | Question it answers |
|---|---|---|
| mismatch | `1` | The measurement. What does the margin distribution look like? |
| determinism control | `0` | Is this harness even driving the same fixture the corner records came from? Every draw must collapse onto **one** value, and that value must equal the corner record's own number for that corner. |
| negative control | a deliberate defect | Can these statistics detect a bad design at all, or are they only ever confirming a good one? |

The determinism control is what anchors the MC evidence to the ratified
corner evidence. The negative control is `docs/cli/yield.md`'s requirement:
"a yield statistic that has never been shown to detect a bad design is not
evidence, it is an assumption." `klt yield` analyses the control's own draws
against the *same* spec limits and returns `detected` only when the control's
yield is lower **and** its exact confidence interval does not overlap the
nominal draw's — a point estimate that merely looks worse is not enough.

The defect differs per measurement because the physical failure mechanisms
differ, and each record states its own:

- **read SNM** — mismatch drawn at 20× the PDK's own sigma (`docs/cli/yield.md`'s
  "a mismatch seed pushed past spec"). Read stability is mismatch-limited, so
  inflating mismatch alone breaks it.
- **hold SNM** — supply collapsed to 0.50 V, far below the ratified 2.97 V
  minimum and below this cell's data-retention voltage, with 12× mismatch.
  Hold stability is *not* mismatch-limited at 3.3 V (20× mismatch does not
  produce a single failing draw); its real failure mechanism is retention
  voltage, so that is what the control attacks.
- **write margin** — supply collapsed to 0.60 V with 6× mismatch: a write
  that no longer completes inside the fixed 1.8 ns pulse.

### A failing draw must be a number, not an error

This is the subtlety that decides whether a yield campaign means anything.
`klt yield` excludes a null/errored sample from every statistic (correctly —
an errored sample is a *measurement* failure, not a *design* failure). So if
the harness reports a design failure as an error, the exact draws the
campaign exists to count disappear from the yield, and the estimate silently
becomes "the yield among the parts that worked well enough to measure."

That is not hypothetical: the first version of this campaign did exactly
that, and its deliberately-degraded negative control came back
`not_detected` — every failing draw had been filed as an error. Both
extraction paths were changed so a failure is a value:

- `sim/lib/snm_extract.py` reports a **signed** SNM. Positive values are the
  classical Seevinck butterfly square; a draw whose two mismatched half-cells
  no longer latch reports `-d`, the *bistability deficit* — how far the
  composed loop map misses re-crossing the diagonal. `d → 0` at the
  bifurcation, so the quantity is continuous through zero rather than a
  sentinel bolted onto the failing side; `sim/lib/test_snm_extract.py` pins
  that continuity down against analytic VTCs.
- `sim/write-margin/testbench/tb_write_margin.spice` reports a **negative**
  WTV (one search resolution below zero) for a cell that does not flip even
  with the bit line pulled to ground. Previously that case was
  indistinguishable from a genuine WTV of exactly 0.

Only a draw with no measurable structure at all is still an open result, and
the campaign counts those separately (`errored` in the report, `n_errored` in
`summary.json`). **A record with a non-zero errored count states a yield
conditioned on a measurable draw** — read the two numbers together.

### Earlier SNM values over-read (issue #213)

Read/hold SNM values committed before issue #213 were extracted with a
*vertical* gap between the butterfly curves (constant x) and treated that gap
as the inscribed square's side. The side is the gap along y = x divided by
sqrt(2) (Seevinck's 45-degree construction), so the vertical gap over-reads
wherever the VTC is steep. `sim/lib/snm_extract.py` now measures the side
correctly and `sim/lib/test_snm_extract.py` checks it against an independent
brute-force largest-square search. The committed records are append-only
evidence and were **not** edited: their SNM values (and anything derived from
them, e.g. the read-SNM Cpk quoted in `spec/`) use the old, over-reading
measure until the sweeps are re-run and new records are issued.

The same episode is why `tb_write_margin.spice` now bisects instead of
scanning 41 points: at VDD/40 resolution the trip point quantized onto one
grid value for every draw at a corner, giving a sample standard deviation of
5e-16 V and a Cpk of 1.3e15. A measurement whose resolution swamps the effect
under study cannot substantiate a statistical claim. Because that changed the
testbench, the deterministic write-margin corner record was re-run against it
and the new record's **Supersedes** field names the one it replaces — the
older record stays committed, as the append-only rule requires, but stops
being the current answer. Every one of the 27 determinism-control draws
across the three campaigns reproduces its corner record's value exactly.

### Limits, and the one number this repo does not invent

Each measurement is analysed against `min = 0` — `spec/sram.md`'s own
requirement that read SNM, hold SNM, and write margin be strictly positive at
every corner. Note that `klt yield`'s `min` is **inclusive**, so a draw of
exactly `0.0` would count as passing; both extraction paths above therefore
report a failing draw as strictly negative, never as zero.

No `target_yield` is declared, and that is deliberate. `spec/sram.md`
ratifies no yield target for these rows — whether they are statistical rows
at all, and what they would have to hit, is the open operator decision
tracked as issue #20 — and agents do not extend the ratified spec to make a
result pass or fail. So `klt yield` reports these measurements rather than
grading them, and emits a run-level warning saying so. That warning is
accurate and is left in the committed reports on purpose: it is the machine-
readable form of a real, open spec gap, not noise to be silenced. The
quantitative margin statement in the meantime is **Cpk / sigma-to-spec** —
the fitted distance from the mean to the spec limit, in sample standard
deviations, with its own confidence interval.

Read the two yield estimates the report prints side by side, as
`docs/cli/yield.md` describes: the empirical (Clopper-Pearson) estimate
cannot see past the samples it has, so with zero observed failures it can
only bound from below ("at least 98.17% at 95% confidence, N = 200" — never
"100% yield"); the parametric estimate extrapolates into a tail nothing was
sampled from, and is only as good as the Anderson-Darling normality verdict
printed beside it.

## Interpreting these results against sign-off

`spec/sram.md`'s Signoff definition requires read SNM, hold SNM, and write
margin to be **strictly positive** at every one of the 27 corners, plus a
recorded access time, before this macro is "functional across PVT." The
records generated during this issue's own implementation (see
`sim/*/records/*.md`) show exactly that -- all 27 corners, all four
measurements, strictly positive margins and recorded access times -- for
the current `bitcell_6t` sizing. That is a real, if narrow, first data
point: it is evidence this sizing has *some* margin at every ratified
corner, and it is not yet informed by any deliberate SNM/write-margin
optimization (`design/README.md` already flags the current sizing as "a
first cut, not yet SNM/write-margin optimized").

The Monte Carlo records under `sim/*/mc/` extend that, but do not turn it
into a sign-off claim either. `spec/sram.md`'s Signoff definition asks for a
strictly-positive recorded margin per corner, which the corner records
supply; the MC records add what a corner matrix structurally cannot -- a
mismatch-driven distribution behind each of those numbers, with a confidence
interval and a sigma-to-spec figure. What they still do not supply is a
*yield claim*, because the spec states no yield target to claim against
(issue #20), and because a plain-random campaign at N = 200 per corner
bounds the empirical per-cell yield only to roughly 98% at 95% confidence --
whereas an 8192-bit array needs per-cell yield far beyond what a few hundred
samples can resolve. Closing that gap needs a ratified target and a
variance-reduced (importance-sampled) campaign, not more of the same draws.
Both records are schematic-level; a post-layout re-run against an extracted
netlist would supersede them.

### Explicit per-corner pass/fail rollup

The paragraph above summarizes the aggregate outcome; `sim/signoff-summary.md`
is the **explicit per-corner, per-metric PASS/FAIL** table `spec/sram.md`'s
Signoff definition calls for -- one row per corner point, with a verdict
column for read SNM, hold SNM, write margin (PASS/FAIL against the `> 0`
threshold), and read/write access time (RECORDED, since the spec only
requires these be recorded, not compared against a numeric threshold). It is
generated by `sim/lib/render_signoff_table.py` directly from the five
records above -- a read-only derivation, not a new record, so it does not
touch the append-only convention above -- and must be regenerated whenever
one of those five records is superseded by a fresh sweep:

```bash
python3 sim/lib/render_signoff_table.py > sim/signoff-summary.md
```

That regeneration is **enforced, not remembered**: `scripts/ci/check_evidence_format.py`
(the `evidence-record format` CI job, and `npm run lint` locally) re-renders
the table from whatever records are committed and fails if
`sim/signoff-summary.md` does not match byte-for-byte, printing the command
above. The check is pure Python over the committed records -- it does not
run ngspice and needs no PDK -- so landing a superseding record without
refreshing the rollup is a red CI status rather than a silently stale
signoff table. The renderer always reads the *latest* record per claim (by
`<record-id>`, which sorts chronologically), so superseding a record is the
only action needed on the evidence side.

`sim/signoff-summary.md` reports 27 corner points per record (`process x
temperature x voltage`, `3 x 3 x 3`), matching what every one of the five
records above actually contains. `spec/sram.md`'s "Corner set" section used
to compute that same product as "9 corners"; #53 corrected the spec text to
27 (`spec/corner-count-correction.md`), so the two now agree. The
correction changed no axis, no corner, and no verdict -- records written
before it still carry the old "9" in their own generated prose, which the
append-only rule preserves as-is.

### The minted `klt sim` envelope (issue #128, T1 item 5)

`sim/signoff-sim-envelope.json` is the machine-checkable form of the same
27-corner sweep: a **minted** `klt sim`-shaped evidence envelope (the only
evidence kind `klt signoff`'s tier-verdict mode accepts for T1 item 5),
transcribed verbatim from the same five records the rollup above reads by
`sim/lib/mint_sim_envelope.py`. It is minted rather than run for a stated,
structural reason this repo has already documented: `klt sim`'s measurement
contract is ngspice `.meas` cards over a bare circuit body, and this
block's three binding methodologies are not expressible that way --
read/hold SNM is a butterfly-square fit over two independently swept VTC
curves (`snm_extract.py --pair`), and write margin is a write-trip
bisection inside the testbench's own `.control` block. The envelope says
all of this about itself in its `mint` block, carries no `klt_version`
(nothing `klt`-invoked produced it), and pins its inputs the same way the
`klt`-native reports do: its `provenance.input.content_hash` is the
sha256 of the five record files' bytes, which is exactly what the signoff
manifest's item-5 citation pins.

The regeneration discipline is the same enforced-not-remembered contract
as the rollup above (`scripts/ci/check_evidence_format.py` check 6):

```bash
python3 sim/lib/mint_sim_envelope.py > sim/signoff-sim-envelope.json
./signoff/regenerate.sh   # re-pins the manifest from the cited files and re-grades it
```

A superseding corner-sweep record changes the envelope's input pin with
it, so the item-5 citation goes red in CI instead of silently pinning
transcribed values that no longer match the committed records -- re-mint,
then re-run `./signoff/regenerate.sh`, which re-pins the manifest from the
re-minted files and re-grades. If a future `klt sim` release grows a way
to host these methodologies natively, re-run the sweep under the verb and
retire the mint in favor of a first-party envelope.

