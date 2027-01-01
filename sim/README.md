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
"Staged migration to `klt sim` deck mode" below). Records from the retired
local launchers remain as historical evidence. Per `CLAUDE.md`: "no claim
without a testbench... `sim/` results are append-only evidence."

## Testbench inventory

Follow the directory links for methods, grading, results and limits. For
benches without a README, see the testbench header and `records/`. The
default sweep covers all 27 corners. The table notes narrower checks.

**Macro** benches replace the 64 × 128 array with three rows (0, 15 and 41).
Most include `sim/macro-smoke/testbench/sram_256x32.noarray.spice`, a copy
of `design/netlist/sram_256x32.spice` without the array. The `write-pulse`
benches include an identical copy in their own directory.
Each bit line carries a 20 fF stand-in for the other 61 rows. Decks ending in
`_blload.klt.spice`, the frozen read-path variants and the `write-pulse`
benches use the [layout-derived load](pex/bitline-load/README.md).

| Directory | Testbench | Measures | DUT |
|---|---|---|---|
| `sim/read-snm/` | `tb_read_snm.spice` | Read SNM with bit lines precharged and WL asserted | [Replica of one `bitcell_6t` half-cell](#why-two-of-the-testbenches-dont-include-the-dut) |
| `sim/hold-snm/` | `tb_hold_snm.spice` | Hold SNM with WL deasserted | Same half-cell replica |
| `sim/write-margin/` | `tb_write_margin.spice` | Write trip voltage (WTV), the highest bit-line voltage that still writes a 0 within the pulse. Holding the other line at VDD makes WTV an upper bound on driver headroom (#588) | `bitcell_6t.spice` |
| `sim/access-time/` | `tb_read_access_time.spice` | [Read access time](#read-access-time-is-a-proxy-metric) from WL assertion to a bit-line differential of 3% of VDD | `bitcell_6t.spice` |
| `sim/access-time/` | `tb_write_access_time.spice` | Write access time from WL assertion to storage node `Q` crossing VDD/2 | `bitcell_6t.spice` |
| `sim/bitcell-leakage/` | `tb_bitcell_leakage.klt.spice` | Standby leakage from VDD for one cell and the array core estimate (× 8,192) | `bitcell_6t.spice` |
| [`sim/macro-smoke/`](macro-smoke/README.md) | `tb_macro_write_read.klt.spice` | Functional write and readback | Macro |
| [`sim/macro-smoke/`](macro-smoke/README.md) | `tb_macro_write_read_blload.klt.spice` | Write and readback with read-path probes at the layout-derived load | Macro |
| [`sim/macro-smoke/`](macro-smoke/README.md) | `tb_macro_write_read_blload_control.klt.spice` | Same read-path probes at 20 fF | Macro |
| [`sim/macro-smoke/`](macro-smoke/README.md) | `tb_ctrl_pulse.klt.spice` | Control pulse widths and delays | `sram_ctrl.spice` |
| [`sim/macro-smoke/variants/`](macro-smoke/README.md) | `tb_readpath_<variant>.klt.spice` | Frozen read-path comparisons for #869 at selected corners or on the full grid | Macro with edits to the pre-fix netlist |
| [`sim/access-power/`](access-power/README.md) | `tb_access_power.klt.spice` | Supply energy per write and per read cycle | Macro |
| [`sim/macro-timing/`](macro-timing/README.md) | `tb_macro_timing_<deck>.klt.spice` | CLK-to-`Q` delay, `Q` transitions, setup and hold for the Liberty views | Macro |
| [`sim/pin-cap/`](pin-cap/README.md) | `tb_pin_cap.klt.spice`, `tb_pin_cap_empty.klt.spice`, `tb_pin_cap_solo.klt.spice` | Capacitance of each input pin. One-corner checks omit the bitcells (`_empty`) or toggle one bit per bus (`_solo`) | Macro |
| [`sim/min-clock-pulse/`](min-clock-pulse/README.md) | `tb_min_clk_<high>_<low>[_blload].klt.spice` | Shortest working `CLK` high and low widths, each swept with the other at 10 ns | Macro |
| [`sim/clk-pattern/`](clk-pattern/README.md) | `tb_clkpat_<tag>[_blload].klt.spice` | Paired `CLK` widths at applicable corners, isolated phase changes and idle runt pulses | Macro |
| [`sim/write-pulse/`](write-pulse/README.md) | `tb_wrpulse_<tag>.klt.spice` | Write pulse at the row-driver inputs and selected wordline at the offered clock bounds | Macro |
| [`sim/write-pulse/`](write-pulse/README.md) | `tb_wrmargin_<tag>.klt.spice` | Far-cell write headroom at the same clocks | Macro with extracted row and test cells |
| [`sim/write-pulse/`](write-pulse/README.md) | `tb_wrmargin_mc_<tag>.klt.spice`, `tb_wrmargin_mc_observers.spice` | Far-cell write headroom under device mismatch at selected corners | Same macro and row with observer cells |
| [`sim/wordline-rc/`](wordline-rc/README.md) | `tb_wl_rc_<topology>_<R>.klt.spice` | Far-end wordline delay at `ss_125c_2.97v` only | Extracted rows and `rowdrv.spice` |
| [`sim/wordline-rc/`](wordline-rc/README.md) | `tb_write_margin_farcell.spice` | WTV at the far cell of the centre-fed row | Extracted row, `rowdrv.spice` and `bitcell_6t.spice` |
| [`sim/sa-offset/`](sa-offset/README.md) | `tb_sa_offset.spice` | Input-referred sense-latch offset under mismatch at the nine Monte Carlo corners | `io_slice.spice` |
| [`sim/sense-latch-precharge/`](sense-latch-precharge/README.md) | `tb_sa_polarity_<leg>.klt.spice` | Latch pull-up wiring comparison (#854) at `tt_25c_3.30v` only | Macro with the pre-fix netlist and an edited copy |
| [`sim/pex/access-time/`](pex/README.md) | `tb_read_access_time.pex.spice`, `tb_write_access_time.pex.spice` | Read and write access times after extraction | `bitcell_6t` subcircuit through `klt pex` |
| [`sim/pex/write-margin/`](pex/README.md) | `tb_write_margin_schematic.spice`, `tb_write_margin_extracted.spice` | WTV comparison per corner | Schematic and extracted bitcell |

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
  every sweep invocation; a re-run never edits an existing record, it mints
  a new one. Where a record has a `Run` field, that field says how its
  simulations were run. Nothing under `corners/`, `netlist-snapshots/`, or
  `records/` is ever edited or deleted after being committed (see
  "Append-only rule" below).
- **`<corner-id>`** = `<process>_<temp>c_<supply>v`, e.g. `ff_-40c_2.97v`,
  `tt_25c_3.30v`, `ss_125c_3.63v` -- one per point in the ratified 27-corner
  matrix below.
- **`sim/deck-parity/`** sits beside the experiment directories and is *not* a
  record directory: it holds parity receipts for the staged `klt sim` deck-mode
  migration (#230) -- evidence that the migrated generator reproduces a
  committed number, never a new claim about the cell. See
  `sim/deck-parity/README.md` and "Staged migration to `klt sim` deck mode"
  below.

### Macro records before and after #869's fix (2026-12-22)

Issue #869 moved the sense latch's pull-up gate from `wl_en_n` to `wl_en`.
Previously the pull-ups stayed on during access, so a stored 0 read as 1
at the layout-derived bit-line load. The earlier records describe that
wiring. Use the right column for the corrected netlist.

| Bench | Before the fix | Since the fix |
|---|---|---|
| `macro-smoke`, layout-derived load | `20261221-175221-518770e`, `20261221-234509-c85f461` (0/27 corners) | `20261222-033529-7051582` (27/27) |
| `macro-smoke`, 20 fF | `20261018-082302-37ba562`, regraded `20261221-163645-8bb55827` (27/27) | `20261222-033529-7051582-smoke` (27/27) |
| `macro-smoke`, control pulses | `20261018-082301-37ba562` | `20261222-033730-7051582` |
| `access-power` | `20261115-004604-9b64ab2` | `20261222-033529-7051582` |
| `macro-timing`, delay and setup/hold | `20261207-002231-6b85c777`, extended by `20261207-161405-0f6deee1` | `20261222-123250-f385d44c` |
| `macro-timing`, `Q` transitions | `20261221-161745-b8267667` | `20261222-143706-d6f81402` |
| `macro-timing`, `arc_d_zero` | `20261221-162319-8bb55827` | `20261222-123920-f385d44c` |
| `min-clock-pulse` | `20261115-010427-185a422` | `20261222-123251-f385d44c` |

In `macro-timing`, CLK-to-`Q` delay increased by 80 to 194 ps across all 27
corners at both `Q` loads (20 and 100 fF). The `Q` transition times changed
by at most 3 ps. Every setup and hold bracket stayed the same.

The `sa-offset` records cover only the earlier wiring. The #869 variants
and both `sense-latch-precharge` decks use the pre-fix netlist
`sim/macro-smoke/netlist-snapshots/20261221-234509-c85f461-dut.spice`
or edited copies of it.
The `sa-offset` load sweep uses
`sim/sa-offset/netlist-snapshots/20261221-233034-48a1ce9b/`.

### Bitcell VSS tie (2026-12-22, issue #950)

Until #950 the write-margin bench, both access-time benches and both PEX
write-margin decks left the bitcell's `VSS` floating. The effective supply
was lower and varied during access. Each bench now grounds `VSS` with one
`VVSS VSS 0 DC 0` source. Values changed by different amounts across
corners, but every verdict held. Use the grounded records.

| Bench | Floating `VSS` | Grounded `VSS` |
|---|---|---|
| `write-margin` | `20261117-122609-3aa0490` | `20261222-140213-5fd05e0a` |
| `write-margin` Monte Carlo | `20260817-104116-ce56f59`, `20260921-124804-cf5e975`, `20261117-124203-3aa0490` | `20261222-153210-bd8afa6f` (#963) |
| `read-access` | `20261117-122724-3aa0490` | `20261222-140213-5fd05e0a` |
| `write-access` | `20261117-122726-3aa0490` | `20261222-140214-5fd05e0a` |
| PEX write margin, schematic | `20260822-093425-fc6ce30` | `20261222-140214-5fd05e0a` |
| PEX write margin, extracted | `20260822-093435-fc6ce30` | `20261222-140345-5fd05e0a` |

[The VSS probes](vss-tie/README.md) show the floating voltage and the
per-corner changes. The [far-cell comparison](wordline-rc/records/20261222-102543-e0cb0aa8.md)
keeps both the cell and its control on the floating fixture. The
[deck-parity receipts](deck-parity/README.md) preserve the original fixtures.

The grounded write margin is lowest at `ss_-40c_2.97v` (1.33762 V). That
corner falls outside the nine Monte Carlo corners, so the campaign's
minimum Cpk does not describe it. Among the nine, the lowest grounded
margin is 1.35883 V at `ss_25c_2.97v`, where Cpk is 16.6642.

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
`~/.volare`) and stay as they are -- append-only evidence. The signoff corner
sweeps and Monte Carlo campaigns were re-run under the new pin on 2026-11-17
(#272). Variant `gf180mcuD`: `gf180mcuC`, which the earliest records used, loads
byte-identical SPICE model files, so the variant is no reason to re-run a record
(`spec/pdk-variant-decision.md`). Two later corrections are reasons not to quote
an older record. Read and hold SNM records from before 2026-11-17 are too high;
see "Earlier SNM values over-read" below. Write-margin and `sim/access-time/`
records from before 2026-12-22 were taken with the bitcell's VSS net floating;
see "Bitcell VSS tie" above.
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
  --request /tmp/stage/request.json --outdir <run-dir>          # caller-owned grading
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

**Migration status.** All three prerequisites the receipts call "blockers" are met:

1. *Executor capability*: the batch fleet runs this repo's `decks[]` requests and
   resolves their `$PDK_ROOT` includes on the worker, so `build --pdk-dir` is not
   needed. The worker publishes no PDK stamp, so agreement with the committed
   records is the only evidence that it resolved equivalent models.
2. *Measurement parity*: shown for all 27 deterministic corners and the committed
   9-corner Monte Carlo matrix. [`deck-parity/README.md`](deck-parity/README.md)
   lists the receipts, their results and the retired comparator.
3. *Cutover*: done. New records are minted by `sim/lib/mint_corner_records.py` and
   `sim/lib/mint_records.py`, under the environment chosen in
   [`spec/environment-pin-decision.md`](../spec/environment-pin-decision.md).

## The pinned ngspice environment (`.spiceinit`, issue #338)

The [environment decision](../spec/environment-pin-decision.md) specifies
one ngspice environment for new campaigns. How a request pins it depends
on the request type.

- **Deck lists.** `sim/lib/deck_adapter.py` stages `.spiceinit` in every unit
  directory. The request records the SHA-256 of that input before klt adds
  any thread setting such as `set num_threads=1`. The adapter leaves
  `options.ngspice_init` unset. Earlier klt releases ignored that option in
  deck mode. Since 0.10.0, klt applies it and rejects requests that also
  stage the file ([klayout-tools#5738](https://github.com/2AMLogic/klayout-tools/issues/5738)).
- **Corner requests with a testbench body.** These pin the environment only
  if they list the same `set` lines in `options.ngspice_init`. Among the committed
  requests, only `sense-latch-precharge/requests/*.json` and
  `write-pulse/requests/wrmargin_*.json` do so. The other requests leave
  the compatibility mode to the host.

A run-directory `.spiceinit` replaces `$HOME/.spiceinit`, so it must include
every setting the run needs. For a hand-run probe, `deck_adapter.py spiceinit`
prints the same file (see [Cold-start invocation](#cold-start-invocation)).
`sim/lib/test_deck_adapter.py` checks that both the staged file and the CLI
output match `SPICEINIT_TEXT` in `sim/lib/deck_adapter.py` byte for byte.

| Line | Why |
|---|---|
| `set ngbehavior=hsa` | The gf180mcu models expect `hs a`, the compatibility mode used for the August 2026 deterministic records. |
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

`tb_read_access_time.spice` measures the delay from wordline assertion to a
differential of 3% of VDD on one bitcell's precharged, then floated, bit-line
pair. `spec/sram.md` allows "a representative column/bitcell testbench".
The read access times in [`sim/signoff-summary.md`](signoff-summary.md) come
from this bench.

The Liberty views use the macro's clock-to-`Q` delay through the sense amp,
measured at all 27 corners in [`macro-timing/`](macro-timing/README.md).

The 3% threshold (about 0.1 V at nominal supply) predates the sense amp.
The only [Monte Carlo offset campaign](sa-offset/README.md) on file used
the latch wiring from before #869. It fitted mean offsets of 0.24 to 0.38 V
across nine corners. The offset on the committed wiring is unrecorded.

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

Each `records/<record-id>.md` carries:

- **Record ID** -- matches the filename and the corresponding
  `netlist-snapshots/`/`corners/` subdirectory.
- **Claim** -- the `spec/sram.md` row this record substantiates.
- **Netlist provenance** -- `schematic` for the read SNM, hold SNM, write
  margin and access-time records. Separate post-layout results under
  `sim/pex/` cover access time and write margin only.
  [`pex/README.md`](pex/README.md) explains why read and hold SNM have none.
- **Corner matrix run** -- the full 27-corner matrix for those same records.
  A record that runs a subset must say why.
- **Statistical convention** -- `N/A` for every record under `corners/` (a
  corner-matrix claim, not a Monte Carlo/mismatch distribution claim). The
  Monte Carlo/mismatch claims live in their own record tree under
  `sim/<experiment>/mc/` and carry their own convention field -- see
  "Monte Carlo / yield evidence records" below.
- **Result** -- every corner's `RESULT:` line(s) verbatim, plus an overall
  `recorded`/`OPEN` rollup (`OPEN` for any corner that produced no valid
  `RESULT:` line -- see "Append-only rule" below for what happens to that
  record).
- **Links** -- the testbench, netlist snapshot and raw per-corner logs, all
  repo-relative. For logs in the artifact store, link to the manifest that
  names them (see [Stored evidence for new runs](#stored-evidence-for-new-runs)).
- **Timestamp / author**.
- **Supersedes** -- the record this one replaces and why, or `(none)` for the
  first record of a claim.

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
      records/
        <record-id>.md           # append-only summary record, same field set
                                 #   as the corner records plus the MC rows
```

`<record-id>` and the append-only rule are exactly as above: a re-run mints a
new id and never edits an existing record. Campaigns up to 2026-12-22 also have
`raw-logs/<record-id>/`, with one line per draw and a `summary.json`. Later
campaigns keep that detail in the artifact store (see "Running a campaign"),
and their records name the manifest.

The campaign's records carry their own conventions: the offset is a threshold that no draw
shows directly, so a campaign is a sweep of stimulus levels rather than one value per
draw and `klt yield-threshold` fits `mu`/`sigma` over the per-draw decisions.
`sim/sa-offset/` (issue #856, the sense-amp offset) is this shape; `sim/lib/threshold_campaign.py`
stages and reduces it and `sim/lib/mint_threshold_records.py` mints its tree, with the same
seed derivation, controls and append-only layout as the three bitcell campaigns above.

### Running a campaign

Bitcell campaigns run through the deck-mode path below. The first two
records of each campaign (2026-08-17 and 2026-09-21) came from the retired
local pool (`sim/lib/run_mc_campaign.py`). `sim/lib/mint_records.py` minted
every later one. Each record's "Reproduce" section carries its own commands.
The path was checked against the committed 9-corner Monte Carlo subset in
[`sim/deck-parity/20261116-mc-9corner.md`](deck-parity/20261116-mc-9corner.md).

```bash
# one request per family -- at least two --corner points (never
# nominal-only); each family's own negative-control parameters are in its
# committed record's Reproduce block. The request goes inside its stage
# dir: klt sim resolves each deck against the request file's directory.
python3 sim/lib/deck_adapter.py mc-build read-snm \
  --corner tt:25:3.30 --corner ff:125:2.97 \
  --n 200 --n-control 4 --n-nc 100 --nc-mismatch-scale 20 \
  --seed 20260817 --stage-dir /tmp/mc/read-snm \
  --request-out /tmp/mc/read-snm/read-snm.json

# the grid goes to the batch fleet as one batch set (never a local pool):
klt sim --batch-set /tmp/mc/read-snm/read-snm.json \
  /tmp/mc/hold-snm/hold-snm.json /tmp/mc/write-margin/write-margin.json \
  --wait-for-capacity 600 \
  -o /tmp/mc/out --report-out /tmp/mc/out/envelope.json --format json

# caller-owned grading (seed identity, deck bytes, OPEN-never-PASS). A
# member's report and unit tree land under -o, in a directory named after
# its request file's stem:
python3 sim/lib/deck_adapter.py mc-reduce read-snm /tmp/mc/read-snm/read-snm.json \
  /tmp/mc/out/read-snm/report.json --outdir /tmp/mc/out/read-snm \
  --json-out /tmp/mc/out/read-snm/reduced.json

# mint the record, the sample-set document and both klt yield reports:
python3 sim/lib/mint_records.py mc read-snm \
  --request /tmp/mc/read-snm/read-snm.json \
  --reduced /tmp/mc/out/read-snm/reduced.json \
  --klt /tmp/mc/venv/bin/klt --supersedes "<record-id> (<reason>)"

# store the run under the name the record gives, <family>-mc. reduced.json
# has every draw's seed, and the reason for each draw without a value:
cp /tmp/mc/read-snm/read-snm.json /tmp/mc/out/read-snm/request.json
python3 scripts/store_artifacts.py read-snm-mc <record-id> /tmp/mc/out/read-snm \
  --skip-committed --note "what the run was"
```

Commit the manifest and summary that the last command writes with the record
(see [Stored evidence for new runs](#stored-evidence-for-new-runs)).

`mint_records.py` rebuilds the sample-set document from `mc-reduce`'s
measurement blocks and runs `klt yield` on it from inside the report
directory, with a report-relative samples path (see "Provenance hygiene"
above). `klt yield` needs the `klt_yield_native` extension. The `klt` the
dispatch workers are provisioned with does not carry it, so `--klt` points
at a release installed with the extra in a throwaway venv
(`uv venv /tmp/mc/venv`, then `uv pip install --python
/tmp/mc/venv/bin/python "klayout-tools[yield]==<release>"`). Without it
`klt yield` exits 1 and the minter still writes a record, with `n/a` in
every statistic: check the minted record before committing it. The record
names the `klt` that produced its report.

A whole-campaign request is submitted as one job. Splitting it with
`--max-units-per-job 684`, as the 2026-11-16 receipt did, is now refused
(`batch_job_ceiling_exceeded`; klt 0.10.11.dev333, 2026-12-22,
klayout-tools#10375): a slice is sized at the sum of its decks' 300 s
timeouts, which only a slice of 11 decks or fewer keeps under the fleet's
3,600 s job ceiling. Unsplit, the same bound is only warned about, and the
job runs far inside the ceiling: 2,736 write-margin units took 453 s on the
worker.

### Which corners, and why not all of them

`spec/sram.md`'s corner set is process × temperature × voltage, "all
combinations". The MC campaigns run a **9-point subset** of it, chosen to
cover every one of the nine process × temperature cells and all three supply
levels, and to include the corner the deterministic records already identify
as worst for read SNM (`ff_125c_2.97v`) and the one they identify as best
(`ss_-40c_3.63v`), so the campaign brackets the observed range rather than
sampling the middle of it. Each committed record names its own corner list.
Those two named corners are read SNM's extremes, and the subset does not
hold every measurement's limiting corner: for write margin on the grounded
bench that corner is `ss_-40c_2.97v`, which no campaign samples (see
"Bitcell VSS tie").
`measurements/characterization-report.md` names every campaign whose
27-corner limiting corner lies outside its subset.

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
31-bit integer — never Python's salted built-in `hash()`. The stored
`reduced.json` lists every seed next to the value it produced, so any single
draw can be re-run in isolation.

### Two controls, doing different jobs

| Batch | `sw_stat_mismatch` | Question it answers |
|---|---|---|
| mismatch | `1` | The measurement. What does the margin distribution look like? |
| determinism control | `0` | Is this harness even driving the same fixture the corner records came from? Every draw must collapse onto **one** value, and that value must equal the corner record's own number for that corner. |
| negative control | a deliberate defect | Can these statistics detect a bad design at all, or are they only ever confirming a good one? |

The determinism control is what anchors the MC evidence to the ratified
corner evidence. A record's `PINNED` verdict is only the first half of that:
the minter checks that the control draws agree with each other and never
reads a corner record. The second half, that the value is the corner
record's own, is checked where both records are read:
`measurements/characterization-report.md` counts, for each campaign, the
corners whose control equals the current 27-corner record, and names the
ones that do not. The negative control is `docs/cli/yield.md`'s requirement:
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
the campaign counts those separately (`errored` in the report and in the
record). **A record with a non-zero errored count states a yield
conditioned on a measurable draw** — read the two numbers together.

### Earlier SNM values over-read (issue #213)

Read/hold SNM values committed before issue #213 were extracted with a
*vertical* gap between the butterfly curves (constant x) and treated that gap
as the inscribed square's side. The side is the gap along y = x divided by
sqrt(2) (Seevinck's 45-degree construction), so the vertical gap over-reads
wherever the VTC is steep. `sim/lib/snm_extract.py` now measures the side
correctly and `sim/lib/test_snm_extract.py` checks it against an independent
brute-force largest-square search. Records are append-only, so the SNM
records dated before 2026-11-17 keep the old, over-reading values, as do
figures quoted from them in `spec/`. The current SNM records, collected on
2026-11-17 (#272), use the corrected extractor.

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

[`spec/target-yield-decision.md`](../spec/target-yield-decision.md) (#90)
deliberately sets no numeric `target_yield`. The reports give **Cpk**,
**sigma-to-spec** (the fitted distance from the mean to the spec limit in
sample standard deviations) and the exact empirical-yield lower bound,
each with its own confidence interval. The committed reports retain the
run-level warning that `klt yield` reports these estimates without grading
them against a target.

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
current `bitcell_6t` sizing meets those requirements at all 27 corners.
[`sim/signoff-summary.md`](signoff-summary.md) lists the records.
[`design/README.md`](../design/README.md) describes the sizing as
"first-cut, not yet SNM/write-margin optimized".

The Monte Carlo records under `sim/*/mc/` add a mismatch distribution,
confidence intervals and a sigma-to-spec figure for each margin at each
sampled corner. Two limits prevent a *yield claim*. The spec sets no numeric
yield target, and even with zero failures in 200 random draws per corner,
the 95% confidence interval for per-cell yield extends down to about 98%.
An 8192-bit array needs per-cell yield far beyond what a few hundred samples
can resolve. A yield claim would require a ratified target and a
variance-reduced (importance-sampled) campaign.

The bitcell corner and Monte Carlo records are both schematic-level. See
[`sim/pex/README.md`](pex/README.md) for the post-layout results.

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
`sim/lib/mint_sim_envelope.py`. It is minted rather than read from a
`klt sim` report for a stated reason this repo has already documented: the
sweeps ran under `klt sim` deck mode, which runs each testbench as a whole
deck and reports only whether each deck ran; the measurements themselves
are taken by `sim/lib/deck_adapter.py reduce`, the caller-owned reducer --
read/hold SNM is a butterfly-square fit over two independently swept VTC
curves (`snm_extract.py --pair`), and write margin is a write-trip
bisection inside the testbench's own `.control` block -- so no `klt sim`
report carries them. The envelope says all of this about itself in its
`mint` block, carries no `klt_version`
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
re-minted files and re-grades. If a future `klt sim` release reports these
measurements itself -- a deck report that carries them, so
`sim/lib/deck_adapter.py reduce` is no longer needed to take them -- re-run
the sweep under the verb and retire the mint in favor of a first-party
envelope.


## Stored evidence for new runs

New run output is stored in the fleet artifact store; git keeps only a
manifest and summary under `manifests/artifacts/`
([`manifests/README.md`](../manifests/README.md)). For a `klt sim` run the
raw outputs are the report, the request as run and everything under the
run's outdir, and none of them is committed for a new run. Once the record
is minted, store them under the record id from a fleet worker:

```bash
python3 scripts/store_artifacts.py --preflight
python3 scripts/store_artifacts.py <family> <record-id> <run outdir> --note "what the run was"
```

then commit the manifest and summary it writes. Nothing under the run's
outdir is committed: `git grep`-able raw run output -- a `klt sim` report, a
batch receipt, a unit tree file, a `.log`, anything under `mc/raw-logs/` --
fails CI unless it is one of the paths already committed when the store was
adopted (`scripts/ci/raw-run-output-baseline.txt`), and `.gitignore` skips
the same names under `sim/`.

`sim/pex/write-margin/generate.sh` does both steps itself, the preflight
first, so a run that could not be stored refuses before the grid is spent.
The writer fails closed and never falls back to committing bytes.

Two flows do the staging for a by-hand run:

- A `klt sim` report bench: `scripts/klt_sim_stored.sh <bench> <run-id>
  <request.json> --note "what the run was"` runs the request on the batch
  fleet into `.artifact-scratch/<bench>-<run-id>/`, stores the report, the
  request as run and the outdir, and keeps the scratch copy of the report for
  the family's `check-klt` grader. Commit the manifest, summary and record.
- A deck-mode corner grid: pass `--corner-logs-to <staging tree>` to
  `sim/lib/mint_corner_records.py`, then store that tree under the record
  id. The per-corner logs are written there -- the same bytes the mint
  would put under `corners/<record-id>/` -- and the record's Raw logs line
  names the manifest instead.
