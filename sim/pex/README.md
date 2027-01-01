# sim/pex -- post-layout PEX (issue #23 T1 item 7, closed out by #95)

## Status

Issue #23 grouped T1 items 3 (DRC clean), 4 (LVS clean), and 7 (post-layout
PEX) into one verification pass. Items 3 and 4 closed with committed,
provenance-carrying reports (`layout/reports/`). Item 7 could **not** close
against the ratified T1-item-9 testbenches directly (#24,
`sim/{read-snm,hold-snm,write-margin,access-time}/testbench/*.spice`) --
`klt pex` refuses to run against any of the five without modification, for
reasons that turned out to be structural, not a missing flag or a stale
tool version (see "What was tried against the #24 testbenches themselves"
below, preserved from the original #23 writeup).

Issue #95 closed item 7 for real, per-measurement, with **new, parallel**
artifacts -- none of the ratified #24 testbench sources were modified:

| Measurement | Path | Result |
| --- | --- | --- |
| Write access time | `klt pex`-native (`access-time/`) | **Closed** -- genuine 27-corner schematic-vs-extracted delta, `status: pass`, `delta` non-empty, `reference_netlist` names the real DUT. |
| Read access time | `klt pex`-native (`access-time/`) | **Closed** -- same, 27/27 corners. |
| Write margin (write trip voltage) | By-hand extraction workflow (`write-margin/`) | **Closed** -- `klt pex` itself cannot run this testbench's bisection search (no `.meas`-only equivalent), so this replicated its intent by hand: `klt extract --parasitics` + the since-retired `sim/lib/run_corner_sweep.sh` run twice (schematic SUBCKT vs extracted netlist), diffed per corner. 27/27 corners, genuine non-vacuous delta. (Regeneration now runs through the deck-mode path since #437 -- see the regeneration note below; that path reproduced both launcher-era records exactly at `tt_25c_3.30v`, [`sim/deck-parity/20261221-pex-write-margin.md`](../deck-parity/20261221-pex-write-margin.md).) Since #950 both legs tie the cell's `VSS` (`VVSS`); the current pair is `20261222-140214-5fd05e0a` (schematic) and `20261222-140345-5fd05e0a` (extracted), 27/27 corners. |
| Read SNM / hold SNM | N/A | **No PEX-compatible path exists** -- structural, not a tooling gap; see "read-snm/hold-snm: no PEX-compatible path" below. |

Issue #106 re-ran every measurement above against the post-issue-#103
bitcell revision (see "Freshness" below); the pre-#103 records that first
closed item 7 remain committed, unedited, under `pre-issue-103/`.

Per `CLAUDE.md`'s "no claim without a testbench": every delta below is a
real `ngspice` run, not an interpolation or an assumption, and none of it
relaxes `spec/sram.md`'s ratified corner set or measurement definitions --
each parallel testbench measures the same physical quantity the ratified
#24 testbench measures, at the same 27 ratified corners, with the specific,
disclosed simplifications each subdirectory's own testbench file documents
inline.

## `access-time/` -- `klt pex`-native (closed)

`access-time/dut/bitcell_6t_subckt.spice` -- a `.SUBCKT`-wrapped copy of
`design/netlist/bitcell_6t.spice`'s own six device cards (mechanically
derived by `access-time/dut/generate.sh`, never hand-transcribed), with a
pin interface (`BL BLB Q QB VDD VSS WL`) matching `klt extract`'s own
output byte-for-byte. This is what makes a `klt-pex`-native testbench
possible at all: the ratified testbenches `.include` `bitcell_6t.spice`
**flat** (its own `.subckt`/`.ends` wrapper is commented out by xschem's
netlister -- see `sim/README.md`), which is exactly what those testbenches
need but is incompatible with `klt pex`'s DUT-`.include`-swap convention
(`docs/cli/pex.md` "The DUT `.include` swap" needs a `.SUBCKT` on both
sides with a matching interface).

`access-time/testbench/tb_{read,write}_access_time.pex.spice` -- new,
parallel `klt sim` request netlist bodies (circuit-body-only, no
`.control`/`.end` of their own, per `docs/cli/sim.md`'s "Netlist
convention"). Each `.include`s exactly one file (the DUT wrapper above) and
instantiates it via `XDUT BL BLB Q QB VDD VSS WL sram_bitcell_6t`. Three
disclosed simplifications relative to the ratified #24 testbenches (each
documented inline, in the file that makes the tradeoff):

1. **PVT axis via `corners.process`/`supply_v`/`temperature_c`, not
   `corner.inc`.** A `klt sim` request's netlist body is corner-invariant
   text -- it cannot run the ratified testbenches' own `.param VDDC`-based
   per-corner substitution. Every voltage waveform that needs to track the
   swept VDD instead references the real `VDD` circuit node through a
   behavioral B-source (`V='V(ctrl)*V(VDD)'`), since `corners.supply_v`
   `alter`s that node directly and a behavioral expression re-evaluates
   against its actual value every timestep.
2. **Fixed literal `.ic` starting point (2.8V), not a per-corner one.** The
   ratified testbenches set `.ic v(QB)='VDDC'` (the exact corner voltage,
   available via `.param VDDC`); this file's body cannot reference the
   swept VDD in a `.ic` card, so it uses 2.8V -- comfortably below the
   27-corner matrix's lowest supply (2.97V) and far from the Q=QB
   metastable point, so the pair's own feedback settles onto whichever
   corner's real VDD is actually altered in, well before the measured
   event. See "Verification of the `.ic` simplification" below.
3. **Fixed literal sensing/switch thresholds, not per-corner-VDD-relative
   ones.** The ratified read-access-time testbench's bit-line switch model
   and 3%-of-VDD sensing threshold are corner-relative (`Vt='VDDC/2'`,
   `val=VDDC*0.03`); `.meas` cards here are supplied by the request
   document as literal text reused across every corner, so they use fixed
   nominal-VDD-relative values (`Vt=1.65V`, `Vh=0.1V`, a 0.1V sensing
   differential) instead. These are a **different**, simpler proxy
   threshold than the ratified testbench's own -- not a claim of numeric
   equivalence to it. They still work at every ratified corner (PRE/WL
   swing rail-to-rail via the same behavioral-source technique regardless
   of the fixed threshold's exact value).

`access-time/requests/{read,write}-access-time.request.json` -- the `klt
sim` request documents: full 3x3x3 process/temperature/supply matrix
(`ff`/`typical`/`ss` bundled as `ff`/`tt`/`ss`, matching this repo's
vocabulary). `models` names the PDK variant and a path inside it, because the
batch fleet refuses a path expanded from `$PDK_ROOT` (#497). The capacity wait
is set here too, because `klt pex` in the pinned klt 0.8.0 has no
`--wait-for-capacity` flag.

`access-time/generate.sh` runs `klt pex layout/bitcell/sram_bitcell_6t.gds
<request> --deck gf180mcu --pdk $PDK --pdk-root $PDK_ROOT` for both
measurements and re-mints `access-time/reports/{read,write}-access-time.pex.json`
(the full `klt pex` JSON envelope: `delta[]`, `provenance`, `pin_count_mismatch:
null`) in place. Everything else the run writes -- the extracted netlist, the
generated testbench and request copies and the batch bookkeeping under each
bench's `--outdir`, which earlier runs committed under
`access-time/reports/klt-pex-artifacts/<name>/` "for inspection" -- goes to
the fleet artifact store under a run id, and git keeps only its manifest and
summary under `manifests/artifacts/` (issue #262; see "Stored evidence for
new runs" below). That committed `klt-pex-artifacts/` tree predates the
store and stays exactly as it is.

### `.options rshunt` -- a new finding beyond #23's own three

`klt extract --parasitics` puts every net's substrate capacitance on `vsubs`,
a net inside the extracted `.SUBCKT` that is not a pin. Under klt 0.2.0 it had
no DC path, so ngspice reported a singular matrix at every corner, and two
`print` passes in one run disagreed on the recovered operating point.
`.options rshunt=1e12` in both testbenches cleared the warning. It leaves the
schematic leg's measured values byte-identical.

klt now ties the net itself (klayout-tools#1263), and the extracted netlists
behind the current reports carry that tie, `Rvsubs_dctie vsubs 0 1e+12`. The
testbenches still set the option, and the current reports were taken with it.

### Verification of the `.ic` simplification

Both PEX-native testbench bodies start from a fixed `.ic v(QB)=2.8` (not a
per-corner value) -- see simplification 2 above for why. The committed
27-corner results in `access-time/reports/*.pex.json` are the evidence this
does not silently break at either end of the ratified matrix: **every**
corner from `ff/2.970V/-40C` (lowest ratified supply) through
`ss/3.630V/125C` (highest) produced `status: "pass"` with no `error`/`fail`
row and no diagnostic naming a convergence anomaly -- inspect any
`delta[]` row's `corner_id` in either committed report to confirm.

### Results

All 27 corners pass on both benches (klt 0.9.0, #498):

| Bench | Extracted against schematic | `tt/3.300V/25C` |
|---|---|---|
| `write-access-time` | 32.2 to 46.4 % slower | 70.9 ps to 98.4 ps (+38.8 %) |
| `read-access-time` | 2.9 to 5.3 % slower | 25.8 ps to 26.8 ps (+3.8 %) |

The write path drives current through the extracted series R and ground C on
`BL`/`BLB`/`Q`/`QB`, which the schematic leg does not have. The read delta is
smaller because the 20 fF bit-line placeholder that both legs share dominates
the measured bit-line differential.

Full per-corner data: `access-time/reports/write-access-time.pex.json`,
`access-time/reports/read-access-time.pex.json`.

### Stored evidence for new runs (issue #262)

A re-run of `access-time/generate.sh` commits two things and stores a
third:

| Output | Where it goes | Why |
|---|---|---|
| `reports/{read,write}-access-time.pex.json` | committed, re-minted in place | The graded records. T1 item 7 cites `read-access-time.pex.json` and the signoff manifest pins it by path and content hash ([`../../signoff/README.md`](../../signoff/README.md)), so CI's `klt signoff` job must be able to read it without the artifact broker. A re-mint is followed by `./signoff/regenerate.sh`, which re-pins the citation. |
| `manifests/artifacts/pex-access-time-<run-id>.manifest.json` and `.summary.md` | committed | The store's record of the run: name, size and sha256 of every stored object ([`../../manifests/README.md`](../../manifests/README.md)). |
| Everything under each bench's `--outdir` (`extracted-netlist.spice`, the `00-<name>.request.*` copies, the per-side `batch-receipt.json`, any unit tree), plus the requests as run | stored, never committed | What `klt pex` wrote besides its report: run output, which nothing grades. A request, or an extracted netlist that re-extracts byte-identically to the committed one, is listed in the summary as "not stored: in git as `<path>`" instead of being stored twice. |

The run goes in order. The store preflight comes first, so a run that could
not be stored stops before the two 27-corner grids are spent. Then `klt pex`
runs once per bench into the git-ignored
`.artifact-scratch/pex-access-time-<run-id>/` (`store/` for what the store
takes, `reports/` for the two reports pending). Then the store. Only then
are the reports installed into `reports/`. A store failure exits 10 with the
committed reports untouched and the run directory kept for the retry it
names; there is no fallback to committing bytes.
`scripts/ci/test_pex_access_time_generate.py` pins this control flow under
stubbed tools.

Two consequences for the committed report. It is still exactly the bytes
`klt pex` wrote (#492: nothing is rewritten after the fact), so its
`netlist.path` names the extracted netlist where the run wrote it,
`.artifact-scratch/pex-access-time-<run-id>/store/klt-pex-artifacts/<name>/extracted-netlist.spice`
-- repo-relative (`scope: repo`) but git-ignored. The bytes are in the
store: the manifest entry whose sha256 is the report's own
`extraction.netlist_sha256`.

The `klt-pex-artifacts/` tree committed under `reports/` is the pre-store
output and stays as it is (manifest-forward only: nothing committed is
moved, deleted or rewritten). CI pins it:
[`../../scripts/ci/raw-run-output-baseline.txt`](../../scripts/ci/raw-run-output-baseline.txt)
lists its four `batch-receipt.json`, like every other grandfathered raw run
output, with the sha256 of the committed bytes, and the `evidence-format`
job fails on a changed hash. Before #262 a re-run of this script overwrote
those four tracked files with new bytes, and a gate that compared paths
only let it through.

## `write-margin/` -- by-hand extraction workflow (closed)

`klt pex` cannot run the ratified write-margin testbench's own search at
all -- its write-trip-voltage bisection (`dowhile`/`alterparam`, see
`sim/write-margin/testbench/tb_write_margin.spice`'s own header) is a
`.control`-block *algorithm*, not a single declarative `.meas` card `klt
sim`'s request format can express. Per issue #95's own suggested path,
this instead replicated `klt pex`'s intent **by hand**, using the then
*existing* `sim/lib/run_corner_sweep.sh` machinery (unmodified) against
two new, parallel testbenches that are otherwise byte-identical to the
ratified one:

- `write-margin/testbench/tb_write_margin_schematic.spice` -- same
  `VBL`/`VBLB`/`VWL` phases and bisection `.control` block as the ratified
  testbench, `.include`s `../access-time/dut/bitcell_6t_subckt.spice`
  (reused, not duplicated) via `X`-instantiation instead of a flat
  `.include`.
- `write-margin/testbench/tb_write_margin_extracted.spice` -- identical
  except its DUT `.include` targets `write-margin/dut/extracted-netlist.spice`
  (a fresh `klt extract --deck gf180mcu --pdk gf180mcuD --parasitics`
  run, `--pdk`-bound to real `nfet_03v3`/`pfet_03v3` subcircuits --
  see "Why `--pdk` binding matters" below).

`write-margin/generate.sh` ran `write-margin/dut/generate.sh` (the
extraction), then `sim/lib/run_corner_sweep.sh` against both testbenches
(minting two ordinary append-only evidence records under
`write-margin/{corners,records,netlist-snapshots}/`, in the exact same
format every other `sim/<experiment>/` directory uses), then
`write-margin/compare_records.py` (a small script that reads both records'
per-corner `RESULT: write_trip_voltage_v = ...` lines and writes a
`delta[]`-shaped table to `write-margin/delta/<schematic-id>_vs_<extracted-id>.md`
-- deliberately mirroring `klt pex`'s own JSON `delta[]` schema in
Markdown form, since `klt pex` itself never runs this measurement).

**Delta table (since #995):** `compare_records.py` is retired.
`generate.sh` now writes the table with the shared
[`sim/lib/compare_corner_records.py`](../lib/compare_corner_records.py)
(`--labels schematic extracted`), which reads the two records' Result rows.
The tables already under `write-margin/delta/` are unchanged; their shape
differs from the new one, and only the retired script (in git history)
regenerates them byte for byte.

**Regeneration path (deck mode, since #437):** the launcher this workflow
originally drove (`run_corner_sweep.sh`) was retired at the #230 cutover;
`generate.sh` now runs each leg through the deck-mode path instead. Each
leg is a `FAMILIES` entry in `sim/lib/deck_adapter.py` whose DUT file is
staged into every unit at its repo-relative path (the testbench's
`@@REPO_ROOT@@` include becomes `.`), so `deck_adapter.py build` →
`klt sim --backend batch --wait-for-capacity 600` → `deck_adapter.py
reduce` → `sim/lib/mint_corner_records.py` reproduces the launcher's
scratch directory, grid, grading and append-only record format. A leg
mints only when its full-grid grading is `recorded` (an OPEN grid refuses
rather than minting partially-open evidence). Each leg then stores its raw
run outputs (the `klt sim` report, the request as run, the reducer's
grading and the unit tree) in the fleet artifact store under its record id,
after an artifact-store preflight that runs before the extraction, so a run
that could not be stored refuses before anything is spent (issue #262,
[`manifests/README.md`](../../manifests/README.md)). The **parity receipt** is
[`sim/deck-parity/20261221-pex-write-margin.md`](../deck-parity/20261221-pex-write-margin.md)
(#437 criterion 4, operator-authorized 2026-12-20): one bounded live run per
leg at `tt_25c_3.30v` through `generate.sh`'s own step-2 command line, and
both legs reproduce the launcher-era record exactly -- `write_trip_voltage_v`
`1.91003` schematic / `1.8778` extracted, 4/4 record metrics, zero delta,
each leg running its own staged DUT. The equivalence claim is bounded to
that corner: it is not a full-grid receipt, and the extracted leg ran the
committed klt-0.2.0-era `dut/extracted-netlist.spice`, not a re-extraction --
see the receipt's Limits. The #950 pair below has since taken the 27-corner
grid and the mint through the same commands. `generate.sh` itself has still
not been run end to end.

**Bitcell VSS tie (#950).** Both legs connect the DUT's `VSS` pin to a
top-level net that no source drove, so until #950 the cell's NMOS sources
floated on both legs and `.options rshunt` was that net's only path to
ground. Every record and receipt above this note was taken that way: the
two launcher-era pairs (`20260821-085734-b56cc29`/`20260821-085745-b56cc29`,
`20260822-093425-fc6ce30`/`20260822-093435-fc6ce30`) and the #437 parity
receipt, which stands as a receipt of the deck-mode generator against the
then-committed untied decks. Each leg now carries one `VVSS VSS 0 DC 0`
source and nothing else changed; the pair below is the first on the tied
fixture, on the same pinned DUTs (no re-extraction), collected through the
deck-mode path `generate.sh` drives per leg (`deck_adapter.py build`, `klt sim
--backend batch --wait-for-capacity 600`, `reduce`, `mint_corner_records.py`)
without its re-extraction step. The one-corner tied/untied A/B and each leg's
corrected value against its prior record are in
[`sim/vss-tie/`](../vss-tie/README.md).

**Known cosmetic limitation (launcher-era records)**: the retired
`run_corner_sweep.sh` (reused unmodified,
per this issue's own guardrails and its "Affected Files" note that it is
"existing PVT sweep machinery, reusable for a by-hand extraction
workflow") always writes its generated record's own **Netlist provenance**
field as `schematic (<testbench path>, DUT per design/netlist/bitcell_6t.spice
at <sha>)` verbatim, regardless of which testbench it ran or what DUT that
testbench actually `.include`s -- it has no "extracted" mode and does not
introspect the testbench body. Both write-margin records here therefore
carry that same boilerplate string even for the extracted-leg record
(whose real DUT is `write-margin/dut/extracted-netlist.spice`, not
`design/netlist/bitcell_6t.spice`); each record's own **Claim** line and
the testbench *path* in that same provenance field (`tb_write_margin_extracted.spice`
vs `tb_write_margin_schematic.spice`) are the authoritative signal, not the
auto-generated "DUT per ..." clause. (Records minted after #437 close this:
`sim/lib/mint_corner_records.py` names the family's real staged DUT file and
uses the leg's own provenance word -- `extracted` for the extracted leg.)

### Why `--pdk` binding matters

`klt extract --deck gf180mcu --parasitics` (no `--pdk`) -- the invocation
`../generate.sh` (top-level `sim/pex/generate.sh`) uses for the committed
`extracted-netlist/sram_bitcell_6t.spice` -- writes each transistor as an
`M`-card whose model name is gf180mcu's bare, curated-deck class label
(`nfet`/`pfet`), which **no real PDK ships as a directly-simulatable
model** (see `docs/cli/extract.md` "SPICE model binding"). That netlist is
correct, useful evidence for the R/C summary it reports, but it cannot
itself be `.lib`'d against `sm141064.ngspice` and simulated. Adding `--pdk
gf180mcuD` binds each device to a real `X ... nfet_03v3`/`pfet_03v3`
subcircuit call instead, which is what both the `access-time/` PEX-native
testbenches and this by-hand write-margin workflow actually need to run
`ngspice`. `write-margin/dut/generate.sh` and `access-time/generate.sh`
both pass `--pdk`/`--pdk-root` for exactly this reason.

### Results

**Current (bitcell VSS tied, issue #950):**

Extracted write trip voltage is **0.28-1.06 % lower** than schematic across
all 27 corners (e.g. `tt_25c_3.30v`: schematic 1.69612 V, extracted 1.68787
V, `delta_pct: -0.486`; the gap is 0.004 to 0.017 V) -- the same direction
and a narrower band than the untied pair below, for the same reason: bit-line
and internal-node parasitic loading from the extracted layout makes the write
path slightly weaker, so the weakest '0' the driver can still successfully
write is slightly closer to 0 V than in the ideal schematic case. Both legs'
minimum is at `ss_-40c_2.97v` (schematic 1.33762 V, extracted 1.33128 V), and
the schematic leg grades the ratified tied bench's value at every corner.
27/27 corners `pass`. Full per-corner table:
`write-margin/delta/20261222-140214-5fd05e0a_vs_20261222-140345-5fd05e0a.md`.

Tying the cell's source moved each leg by the same pattern as the ratified
bench (`sim/vss-tie/`): against their untied priors both legs read 0.24-0.46 V
lower at every `ss` corner, lower at every `tt` corner and at four `ff`
corners, and up to 0.18 V higher at the other five `ff` corners.

The two earlier pairs, taken with `VSS` untied, also passed at all 27 corners.
Their tables are still in `write-margin/delta/`.

## `read-snm`/`hold-snm`: no PEX-compatible path

**Conclusion: no PEX-compatible path exists for read SNM or hold SNM --
this is structural, not a tool gap, and not fixable by a different DUT-swap
convention.**

Both ratified testbenches (`sim/read-snm/testbench/tb_read_snm.spice`,
`sim/hold-snm/testbench/tb_hold_snm.spice`) build a **device-level
replica** of one storage inverter directly -- their `XMP`/`XMN`/`XMA`
device cards are hand-copied literals (same models, same W/L, same
parasitic-area formulas as `design/netlist/bitcell_6t.spice`, cited
verbatim in each testbench's own header), not an `.include` +
`X`-instantiation of any DUT file at all. This is the documented,
deliberate workaround for a structural limitation Seevinck's own SNM
method runs into on a black-box bistable cell: the classic butterfly-curve
extraction needs to sweep one storage inverter's input while independently
reading the *other* inverter's output, which means **breaking the
cross-coupled feedback loop** -- and `bitcell_6t`'s two storage nodes (Q,
QB) are wired directly to each other's gates with no port to inject a
decoupling source through from outside (see `sim/README.md`'s "Why two of
the testbenches don't `.include` the DUT").

This rules out `klt pex`'s DUT-`.include`-swap convention by construction
(item 3 in "What was tried against the #24 testbenches themselves" below)
-- but it *also* rules out a hand-rolled comparison analogous to
write-margin's, for a reason specific to PEX rather than to the testbench
format:

- A hand-rolled PEX comparison needs an **extracted** netlist for the
  circuit the schematic-side fixture measures -- i.e. parasitics for *one
  isolated storage inverter with its output independently accessible*, the
  same decoupled topology the schematic fixture builds at the device
  level.
- The only layout artifact that exists is `layout/bitcell/sram_bitcell_6t.gds`
  -- the **whole** 6T cell, laid out and routed as one placed unit with no
  drawn boundary demarcating "one inverter's own geometry" from the other's
  or from the shared bit-line/word-line routing. `klt extract`
  (and `klt pex`) extract a named top cell's full geometry; there is no
  mechanism (in this tool or in the SNM measurement's own definition) to
  partition an already-laid-out 6T cell into an independently-extractable
  half-cell with a physically meaningful parasitic boundary at the break
  point Seevinck's method needs.
- Using the *whole-cell* extracted netlist instead (`access-time/dut`'s or
  `write-margin/dut`'s extraction, both of which **do** expose `Q`/`QB` as
  real `.SUBCKT` pins) does not solve this either: forcing one of those pins
  externally to sweep the other inverter's input would fight the *other*
  inverter's own extracted devices, which are still actively driving that
  same node inside the extracted `.SUBCKT` -- exactly the loop-breaking
  problem the schematic-level fixture exists to route around, reproduced
  identically (not solved) at the extracted level. There is no pin-forcing
  trick that decouples a loop from the *outside* when both halves of that
  loop are still wired together on the *inside*.

Closing this for real would need laying out and independently extracting
one storage inverter in isolation (a new, from-scratch layout deliverable,
not a testbench adaptation) -- out of this issue's scope by construction
(issue #95 is a testbench-adaptation issue against the existing, already-
ratified `layout/bitcell/sram_bitcell_6t.gds`). This conclusion itself is
the honest result issue #95's own acceptance criteria asked for on this
pair: "an explicit statement (with evidence) that a hand-rolled comparison
is the honest path for this pair" is itself not available either, for the
structural reason above -- narrower than write-margin's own "by-hand
extraction, then diff" resolution.

## Freshness: re-extracted against the issue #103 bitcell revision (issue #106)

The first numbers here came from the bitcell GDS as it was before #103, which
widened the Metal1 cross-couple strap from 0.28 to 0.36 um and the row pitch
from 5.39 to 5.40 um. #106 re-extracted the cell and re-ran every bench on the
current GDS (`sha256:53d2b7aa...`). No corner changed verdict. The fixed-path
files it replaced are in [`pre-issue-103/`](pre-issue-103/README.md).

## Freshness: regenerated under report schema 2 (issue #498)

#498 re-ran both access-time benches on the same GDS under klt 0.9.0, because
the committed reports still had the klt 0.2.0 format. Every schematic value is
unchanged and every corner still passes. The extracted leg moved a little:

- The extracted `Q` and `QB` resistors are 0.700 of their klt 0.2.0 values and
  the wordline ones 0.837. Capacitances are unchanged. The change came between
  klt 0.2.0 and 0.8.0. At `tt/3.300V/25C`, 0.8.0 and 0.9.0 give the same
  netlist and the same delays.
- Extracted access times fell by 16 to 24 fs, at most 0.13 %.

Two things to know when reading or re-running these reports:

- The grid ran under 0.9.0 rather than the pinned 0.8.0 because the fleet
  refused a 0.8.0 client (klayout-tools#7857, since closed).
- The reports contain the submitting host's `ngspice` path
  (`client_ngspice_binary`). klayout-tools#7381 fixed that after 0.9.0.
  The request copies under `klt-pex-artifacts/` contain the path of the
  worktree that ran them.

The replaced reports are in [`pre-issue-498/`](pre-issue-498/README.md). The
full before-and-after figures are in
[this file at `bd60dadf`](https://github.com/2AMLogic/gf180-sram/blob/bd60dadf/sim/pex/README.md#freshness-regenerated-under-report-schema-2-issue-498).

## `generate.sh` / `extracted-netlist/` / `extract-report.json`

`./generate.sh`, `./extract-report.json`, and
`./extracted-netlist/sram_bitcell_6t.spice` were introduced by PR #96 and
re-run against the post-#103 GDS by issue #106: a
`klt extract --deck gf180mcu --parasitics` run (no `--pdk` binding -- see
"Why `--pdk` binding matters" above for why that specific invocation is not
directly simulatable, and is retained here only as R/C-summary evidence,
superseded for simulation purposes by
`access-time/dut/bitcell_6t_subckt.spice`'s klt-pex-native extraction and
`write-margin/dut/extracted-netlist.spice`'s `--pdk`-bound one).

`./generate.sh` overwrites both files in place. They are klt 0.2.0 output and
are cited by [`../../spec/clock-pulse-bound-decision.md`](../../spec/clock-pulse-bound-decision.md)
and [`bitline-load/README.md`](bitline-load/README.md). The pinned klt 0.8.0
writes different `Q`, `QB` and wordline resistances, so archive the current
pair before a re-run, as `pre-issue-103/` does.

```bash
./sim/pex/generate.sh                 # regenerates extract-report.json + extracted-netlist/ (unbound, R/C-summary only)
./sim/pex/access-time/dut/generate.sh # regenerates the schematic SUBCKT DUT wrapper
./sim/pex/access-time/generate.sh     # re-mints the read/write access-time klt pex reports; stores the run's raw output
./sim/pex/write-margin/generate.sh    # regenerates the by-hand write-margin schematic-vs-extracted delta (mints new append-only records)
```

## What was tried against the #24 testbenches themselves (original #23 findings, preserved)

`klt pex` still cannot run any of the five ratified #24 testbenches
*unmodified*. It needs exactly one `.include` line, and that line must name a
DUT netlist with the same `.SUBCKT` interface as the extracted one. #23 found
three ways the testbenches miss that, and the pinned klt 0.8.0 names each one:

| Testbench | Why it does not fit | `klt pex` 0.8.0 |
|---|---|---|
| 1. write margin, read and write access time | Two `.include` lines: `./corner.inc` and the DUT | Refuses, exit 1 |
| 2. The same three with `corner.inc` folded in, so the DUT is the only `.include` | The DUT, `design/netlist/bitcell_6t.spice`, is flat, and the testbench drives `Q` and `QB` as top-level nets. The extracted cell is a `.SUBCKT` that nothing instantiates | `status: error` with `flat_dut_mismatch`, exit 4 |
| 3. read SNM, hold SNM | No DUT file at all: the devices are written in the testbench, and the one `.include` is `./corner.inc` | Refuses, exit 1 |

When #23 ran them in August 2026, case 2 failed inside ngspice with an `.ic`
syntax error, and case 3 returned `status: pass` with an empty `delta[]`.
Both were reported as klayout-tools#1255 and are fixed.

`access-time/dut/bitcell_6t_subckt.spice` is this repo's answer to cases 1
and 2. Case 3 has none (see "`read-snm`/`hold-snm`: no PEX-compatible path"
above).

## `bitline-load/` -- the load on one macro bit line (issue #851)

Not a T1 item-7 artifact and not a bitcell extraction: `bitline-load/` runs
`klt extract --parasitics` on the **macro** layout of record
(`layout/macro/sram_256x32.gds`), scoped to its 256 bit lines and the supply
nets, and reduces the report to the per-bit-line wire capacitance (51.576794 fF
on the heaviest line) and the access-device diffusion on the line. Its
consumer is `sim/macro-smoke/bl_load.py`, which loads the macro smoke deck's
bit lines with it in place of the 20 fF stand-in. See
[`bitline-load/README.md`](bitline-load/README.md) for the arithmetic, the two
passes and what the lumped model leaves out.

## Follow-up

Every tool gap filed from this directory is closed upstream. Two of the fixes
leave something to know here:

- **klayout-tools#1263** (floating `vsubs`): extraction now ties the net to
  ground through 1 Tohm. `write-margin/dut/extracted-netlist.spice` predates
  that, so its testbench still needs `.options rshunt`.
- **klayout-tools#10207** (scoping a parasitic pass to unlabelled nets): a
  `--probe` name can now select the net in the same run, but not in the
  pinned klt 0.8.0, so `bitline-load/generate.sh` still extracts twice.
