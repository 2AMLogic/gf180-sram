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
vocabulary), `models.lib` resolved via `$PDK_ROOT`/`$PDK` (env-var
expansion, matching this repo's existing PDK-pin convention -- portable,
no machine-specific path committed).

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

Running the extracted leg for real surfaced a **fourth** structural gap,
not identified during #23: `klt extract --parasitics` lands every net's
substrate-coupling capacitance on an internal net named `vsubs`, which is
**not** exposed as a `.SUBCKT` pin -- it is a private, per-instantiation
net inside the extracted `.SUBCKT`. With no DC path to any external
reference, ngspice's DC/transient solve on the extracted leg hits a
singular matrix on that node at *every* corner:

```
Warning: singular matrix:  check node xdut.vsubs
Warning: singular matrix:  check node xdut.vsubs
Warning: Dynamic gmin stepping failed
...
```

ngspice's own gmin-stepping recovery sometimes produces *a* result anyway,
but the recovered operating point was observed to be inconsistent between
two different `print` passes in the same run during this issue's own
investigation -- not trustworthy evidence. `.options rshunt=1e12` (a large
resistor from every node to ground, ngspice's own documented remedy for
exactly this floating-node-singularity class) clears the warning entirely
and produces a stable, reproducible operating point; declared
unconditionally in both PEX-native testbench bodies (confirmed
byte-identical measured values with/without it on the schematic leg, which
has no floating nodes). This is worth its own klayout-tools friction
report (generic, no design-specific detail) as a follow-up to
klayout-tools#1255 -- filed as **klayout-tools#1263**, "`klt extract
--parasitics`: substrate-coupling net not exposed as a pin or globally
tied, causing a singular-matrix DC solve on every simulated corner of the
extracted netlist."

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

**Current (post-issue-#103 bitcell, re-run by issue #106 and regenerated at
report schema 2 under klt 0.9.0 by issue #498 -- same geometry, same 27/27
`pass` verdicts; extracted series R decreased between klt 0.2.0 and
0.8.0/0.9.0, nudging `extracted_value` and `delta_pct` slightly at all 27
corners while the 3-sig-fig `tt/3.300V/25C` examples and summary bands
below still hold; see the #498 freshness section below):**

`write-access-time`: extracted access time is consistently **~32-46%
slower** than schematic across the matrix (e.g. `tt/3.300V/25C`: schematic
70.9ps, extracted 98.4ps, `delta_pct: +38.8`) -- expected, since the write
path routes current through the extracted netlist's series-R/ground-C on
`BL`/`BLB`/`Q`/`QB` that the schematic leg has none of. 27/27 corners
`status: pass`.

`read-access-time`: extracted is **~3-5% slower** (e.g. `tt/3.300V/25C`:
schematic 25.8ps, extracted 26.8ps) -- a smaller relative delta than write
access time because the read proxy metric (bit-line sensing differential)
is dominated by the 20fF bit-line capacitance placeholder both legs share,
not by the bitcell's own extracted parasitics. 27/27 corners `status: pass`.

Full per-corner data: `access-time/reports/write-access-time.pex.json`,
`access-time/reports/read-access-time.pex.json`.

No corner's `pass`/`fail` verdict moved relative to the pre-issue-#103
baseline preserved at `pre-issue-103/access-time/reports/*.pex.json`
(both directions were `27/27 pass` before and after the bitcell fix) -- the
shift is confined to the `delta_pct` magnitudes above, from the wider
`CO_ENC_M1` M1 straps.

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
that corner: it is not a full-grid receipt, `generate.sh` has still not been
run end to end (its 27-corner grid and mint are unexercised), and the
extracted leg ran the committed klt-0.2.0-era `dut/extracted-netlist.spice`,
not a re-extraction -- see the receipt's Limits.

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

**Superseded (bitcell VSS untied; post-issue-#103 bitcell, re-run by issue
#106):**

Extracted write trip voltage is consistently **~0.2-2.9% lower** than
schematic across all 27 corners (e.g. `tt_25c_3.30v`: schematic 1.910V,
extracted 1.878V, `delta_pct: -1.687`) -- physically sensible: bit-line and
internal-node parasitic loading from the extracted layout makes the write
path slightly weaker, so the weakest '0' the driver can still successfully
write is slightly closer to 0V (a smaller trip voltage) than the ideal
schematic case. 27/27 corners `status: pass`. Full per-corner table:
`write-margin/delta/20260822-093425-fc6ce30_vs_20260822-093435-fc6ce30.md`.

No corner's `pass`/`fail` verdict moved relative to the pre-issue-#103
baseline (`write-margin/delta/20260821-085734-b56cc29_vs_20260821-085745-b56cc29.md`,
also `27/27 pass`) -- the shift is confined to the `delta_pct` magnitudes,
from the wider `CO_ENC_M1` M1 straps.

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

Every parasitic number under `sim/pex/` was originally extracted from the
bitcell GDS **as it stood before issue #103** (`provenance.input.content_hash`
`sha256:6b90b7d6...`). Issue #103 fixed 21 real native-deck DRC violations in
`layout/bitcell/generate.py`, which changed the drawn geometry — most
relevantly the Metal1 cross-couple strap width (0.28µm -> 0.36µm, from
`CO_ENC_M1` 0.03 -> 0.07) and the row pitch (5.39µm -> 5.40µm). Issue #106
re-ran every `generate.sh` in this directory against the post-#103 GDS
(`sha256:53d2b7aa...`, matching the currently-committed
`layout/bitcell/sram_bitcell_6t.gds`):

- `extract-report.json` / `extracted-netlist/sram_bitcell_6t.spice` --
  re-extracted; `provenance.input.content_hash` now equals
  `sha256sum layout/bitcell/sram_bitcell_6t.gds`.
- `access-time/reports/{read,write}-access-time.pex.json` -- re-run,
  `27/27 pass` both directions, same as pre-#103 (see "Results" above).
- `write-margin/` -- new record pair
  `20260822-093425-fc6ce30` (schematic) /`20260822-093435-fc6ce30`
  (extracted), new delta `write-margin/delta/20260822-093425-fc6ce30_vs_20260822-093435-fc6ce30.md`,
  `27/27 pass`, same as pre-#103.

**No PASS/FAIL verdict moved** in either the access-time or write-margin
27-corner deltas -- the wider M1 straps shifted `delta_pct` magnitudes by a
small amount (see each subdirectory's "Results" section above) but did not
flip any corner. `sim/signoff-summary.md` and
`measurements/characterization-report.md` were therefore left unchanged
(neither file cites `sim/pex/`'s PEX-native deltas at all -- both roll up
the ratified `sim/{read-snm,hold-snm,write-margin,access-time}/` schematic
records directly, which this issue did not touch).

Per `CLAUDE.md`, `sim/` is append-only evidence — the pre-#103 records were
never overwritten or back-dated. Because `sim/pex/generate.sh` and
`access-time/generate.sh` (unlike `write-margin/`'s own
`sim/lib/run_corner_sweep.sh`-based records) write to a single fixed path
rather than minting a per-run record ID, issue #106 first snapshotted their
pre-#103 output byte-for-byte into `pre-issue-103/` (see that directory's
own `README.md`) before re-running them -- so the pre-fix evidence stays
directly readable in the tree, not just recoverable via `git log`.

## Freshness: regenerated under report schema 2 (issue #498)

Issue #492 removed `access-time/generate.sh`'s post-hoc DUT-path rewrite
(obsolete since klt 0.8.0), which left the **committed** reports one klt
generation behind what the generator emits: schema 1 with a plain-string
`reference_netlist`, while klt >= 0.8.0 writes report schema 2
(klayout-tools#1261) with `reference_netlist`/`testbenches[].netlist`/
`schematic_netlist` in the committable `{path, scope: "repo"}` shape. Issue
#498 regenerated both benches so the evidence matches the generator
(`access-time/generate.sh`, unchanged except its header comments), and
re-graded the signoff manifest in the same change so
`scripts/ci/check-signoff-freshness.sh` stays green.

- **Same geometry and verdicts; extracted R and per-corner values shifted
  from the `klt 0.2.0` (#106) baseline.** The bitcell GDS is untouched
  (`provenance.input.content_hash` still `sha256:53d2b7aa...`, the
  post-#103 revision), `schematic_value` is unchanged at all 27 corners of
  both benches, and both benches again report `status: pass` over 27/27
  corners with 27 passing delta rows -- the parity #492 left
  undemonstrated. The regenerated `extracted-netlist.spice` for both
  benches did change relative to the #106 (`klt 0.2.0`) artifacts archived
  under [`pre-issue-498/`](pre-issue-498/):
  - **Observed netlist diff** (`pre-issue-498/` vs live, identical in both
    benches): all 10 `Q`/`QB` terminal star resistors scaled by **x0.700**
    (`RQ_t0`/`RQB_t0` `19.5605550824` -> `13.6875065396` ohm,
    `RQ_t1`/`RQB_t2` `20.1080678035` -> `14.0706287935` ohm,
    `RQ_t2`/`RQB_t1` `24.5260897033` -> `17.162141452` ohm,
    `RQ_t3`/`RQB_t3` `23.9573630229` -> `16.7641747213` ohm,
    `RQ_t4`/`RQB_t4` `13.616924388` -> `9.52844849363` ohm); both
    word-line star resistors (`RWL_t0`, `RWL_t1`) scaled by **x0.837**
    (`102.29785` -> `85.64375` ohm); `BL`/`BLB`/`VDD`/`VSS` resistors and
    every capacitance (substrate and coupling, e.g. `CQ Q vsubs
    7.83841e-16`) are byte-identical; and extraction now emits `.GLOBAL
    vsubs` plus `Rvsubs_dctie vsubs 0 1e+12` (with a header line
    documenting `--substrate-tie-ohms`, the upstream fix for
    klayout-tools#1263).
  - **Observed per-corner shift** (54 changed fields per bench: all 27
    `extracted_value` and all 27 `delta_pct` rows moved slightly faster):
    `read-access-time` `extracted_value` shifted by `-17.1` to `-23.1` fs
    (`-0.044%` to `-0.133%`) and `delta_pct` by `-0.045` to `-0.140`
    percentage points (range `2.984-5.418%` -> `2.939-5.278%`; e.g.
    `ff/2.970V/-40C` `1.73739e-11` -> `1.73522e-11` s, `delta_pct` `5.36`
    -> `5.229`; `tt/3.300V/25C` `2.68356e-11` -> `2.68147e-11` s,
    `delta_pct` `3.863` -> `3.782`). `write-access-time` `extracted_value`
    shifted by `-16.1` to `-24.0` fs (`-0.015%` to `-0.024%`) and
    `delta_pct` by `-0.022` to `-0.034` percentage points (range
    `32.184-46.432%` -> `32.156-46.409%`; e.g. `ff/2.970V/25C`
    `8.83278e-11` -> `8.83064e-11` s, `delta_pct` `41.873` -> `41.839`;
    `tt/3.300V/25C` `9.83804e-11` -> `9.83603e-11` s, `delta_pct` `38.803`
    -> `38.775`). At 3 significant figures, the `tt/3.300V/25C` examples
    in "Results" above still round to 70.9ps/98.4ps write and
    25.8ps/26.8ps read.
  - **Attribution (measured: `0.2.0` -> `0.8.0`, not `0.8.0` -> `0.9.0`).**
    A single-corner local run (`KLT_SIM_BACKEND=local`, `tt/3.300V/25C`)
    under throwaway `klayout-tools==0.8.0` and `klayout-tools==0.9.0`
    environments (`uvx`) produced **byte-identical**
    `extracted-netlist.spice` files (`diff -u` exit 0 against each other
    and against the committed `reports/klt-pex-artifacts/*/extracted-netlist.spice`:
    `0.8.0` already emits `RQ_t0 = 13.6875065396` ohm, `RWL_t0 = 85.64375`
    ohm, and `Rvsubs_dctie vsubs 0 1e+12`) and **value-identical**
    `delta[0]` rows on both benches (`read_access_time`:
    `2.58375e-11` / `2.68147e-11` s, `delta_pct: 3.782`;
    `write_access_time`: `7.08776e-11` / `9.83603e-11` s,
    `delta_pct: 38.775`, matching the committed `0.9.0` fleet rows
    digit-for-digit). So the `klt extract` R-model and `vsubs` DC-tie
    changes landed between `klt 0.2.0` (which minted the #106 reports,
    deck `sha256:6a323622...`) and `klt 0.8.0` (deck `sha256:0eb6df1b...`;
    `0.9.0` deck `sha256:cf44de63...` leaves this cell's extracted netlist
    untouched), and the repo's pinned `klayout-tools==0.8.0` reproduces
    the committed extraction and per-corner values identically.
  - The schema-1 bytes this run replaced are preserved byte-for-byte under
    [`pre-issue-498/`](pre-issue-498/) (see that directory's own
    `README.md`), per the append-only rule and the `pre-issue-103/`
    precedent.
- **Requests are now PDK-relative (batch-submittable).** The two request
  documents' `models` block changed from the env-expanded
  `{"lib": "$PDK_ROOT/$PDK/libs.tech/ngspice/sm141064.ngspice"}` to
  `{"pdk": "gf180mcuD", "lib": "libs.tech/ngspice/sm141064.ngspice"}`,
  and each request gained `batch.capacity_wait_s: 600` (the
  `--wait-for-capacity` equivalent; `klt pex` has no such CLI flag, so
  the request field is the only path). The old shape resolved only on a
  host with `PDK_ROOT`/`PDK` exported to a matching install, and the
  batch fleet refused it outright (`models_lib_pdk_unresolved`, issue
  #497): the runner exports `$PDK` only from a declared `models.pdk`.
  The PDK-relative shape resolves through klt's own PDK discovery on
  whichever box runs a leg -- on the fleet runner it resolved
  `/opt/pdk/gf180mcuD`, whose `open_pdks f6eeac7...` stamp matches this
  repo's `sim/lib/pdk_pin.txt` pin (`pdk_stamp_comparison: match` in each
  report's `environment.remote`).
- **Fleet execution and the runner version gate (disclosed).** The
  27-corner grid ran on the Spot batch fleet, one job per bench per side
  (job ids and full receipts in each report's
  `testbenches[].sides.<side>.environment.remote`, plus per-side
  `batch-receipt.json` under `reports/klt-pex-artifacts/`). The fleet
  runner image runs klt 0.9.0 and its runner-side version gate compares
  major.minor and refused the repo's pinned klt 0.8.0 `klt pex` client --
  measured, not assumed: a 0.8.0 full-grid attempt errored 27/27 with
  `batch_job_failed` (job command exited 87, "the fleet runner runs klt
  0.9.0 but the submitting client is 0.8.0"; filed as
  klayout-tools#7857). The grid therefore ran under the released
  `klayout-tools==0.9.0` PyPI wheel in a throwaway venv. Both report-shape
  and extracted-value parity between the 0.8.0 pin and the 0.9.0 wheel
  were verified locally at `tt/3.300V/25C` (`KLT_SIM_BACKEND=local`, see
  above): key-for-key schema-2 envelope parity, byte-identical
  `extracted-netlist.spice`, and identical `delta[0]` numbers, while the
  graded signoff report is still produced by the pinned 0.8.0 grader
  (`signoff/regenerate.sh`, `check-signoff-freshness.sh` green).
- **New in the schema-2 envelope (grading-relevant).** The reports now
  carry a `body_bias` block (`status: biased`, 0 unbiased devices/nets --
  the signoff item-7 citation's "no body-bias statement" disclosure is
  retired accordingly), and the 0.8.0 grader now verifies and echoes
  `pex_inputs` sha256 pins for the request, netlist, and DUT references.
- **Host-path echoes (disclosed).** Unlike the archived schema-1
  `*.pex.json` reports (which contained no `/home/...` strings), the
  regenerated batch reports echo
  `sides.<side>.environment.client_ngspice_binary`
  (`"/home/ubuntu/.local/bin/ngspice"`, the submitting host's binary path).
  That upstream batch-report echo is tracked by `klayout-tools#7381`
  (closed after the released `klayout-tools==0.9.0` wheel was cut, adding
  portable batch-report output that omits `client_ngspice_binary`), so it
  is expected to be eliminable on a future klt pin bump. Separately, the
  regenerated `klt-pex-artifacts/**` swapped-request copies embed the
  generating worktree's absolute `--outdir` path (though `models` is now
  PDK-relative and no longer embeds a host `.volare` path) -- the same
  scratch-artifact class `pre-issue-103/` and `pre-issue-498/` already
  carry; CI's provenance-hygiene gate covers `layout/` and `views/`, not
  `sim/` testbench-run evidence. Since issue #262 a new run stores those
  copies instead of committing them ("Stored evidence for new runs" above).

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

```bash
./sim/pex/generate.sh                 # regenerates extract-report.json + extracted-netlist/ (unbound, R/C-summary only)
./sim/pex/access-time/dut/generate.sh # regenerates the schematic SUBCKT DUT wrapper
./sim/pex/access-time/generate.sh     # re-mints the read/write access-time klt pex reports; stores the run's raw output
./sim/pex/write-margin/generate.sh    # regenerates the by-hand write-margin schematic-vs-extracted delta (mints new append-only records)
```

## What was tried against the #24 testbenches themselves (original #23 findings, preserved)

All three findings below were reproduced directly against this repo's own
committed layout and testbenches during #23, not hypothesized, and remain
true today: `klt pex` still cannot run any of the five ratified #24
testbenches *unmodified*. #95's own new artifacts above work around each
one without touching those files, per #95's own guardrails.

### 1. `write-margin`/`access-time` testbenches: `klt pex` refuses up front

Each of these four testbenches `.include`s **two** files: its own
`./corner.inc` (PVT parameter/model selection, generated by the sweep
runner before each run -- `sim/lib/run_corner_sweep.sh` at the time,
`sim/lib/deck_adapter.py` since the #230 cutover; see `sim/README.md`) and
the DUT (`design/netlist/bitcell_6t.spice`). `klt pex` requires **exactly
one** `.include`/`.inc` line per testbench (a deliberate, documented
restriction -- see `docs/cli/pex.md` "Exactly one `.include`/`.inc` line is
required", the fix for klayout-tools#1030) and refuses when it sees two,
naming both lines:

```
$ klt pex layout/bitcell/sram_bitcell_6t.gds <write-margin-request>.json --deck gf180mcu
testbench netlist has 2 `.include`/`.inc` directives (line 30: `.include
'./corner.inc'`; line 55: `.include
'@@REPO_ROOT@@/design/netlist/bitcell_6t.spice'`) -- klt pex swaps exactly
one of them for the extracted netlist and cannot tell which one is the DUT
...
```

### 2. Even with exactly one `.include` line, the extracted-side leg fails in ngspice

Folding `corner.inc`'s contents inline (so exactly one `.include` line
remains, pointing at the DUT) clears check 1 -- but the extracted-side run
then fails inside `ngspice`, not at `klt pex`'s own validation. The reason
is a real structural mismatch between the two sides' DUT netlists:

- `design/netlist/bitcell_6t.spice` is netlisted **flat** -- its own
  `.subckt`/`.ends` wrapper is commented out by xschem's batch netlister
  (see `sim/README.md` "Why two of the testbenches don't `.include` the
  DUT"), so `.include`ing it exposes `Q`, `QB`, and every other internal
  node as an ordinary top-level net. Every testbench that reads/drives
  `Q`/`QB` directly (`tb_write_margin.spice`, both `tb_*_access_time.spice`)
  depends on exactly this.
- `klt extract`'s output is **always** `.SUBCKT <top> <pins> ... .ENDS`
  wrapped (see `layout/reports/extract-bitcell.json`'s underlying
  `.spice`). `klt pex`'s `.include` swap re-points the one `.include` line
  at this file but does not add a matching `X`-instantiation, so on the
  extracted side `Q`/`QB`/etc. are **not** top-level nodes at all.

The read-access-time testbench's `.ic v(Q)=0 v(QB)=...` card (needed to
avoid a cross-coupled pair's DC solve landing on the unstable metastable
point -- see that testbench's own header) then targets a node that does
not exist on the extracted side:

```
Warning : IC on non-existent node - q, ignored
Warning : IC on non-existent node - qb, ignored
Error on line 156 or its substitute:
  .ic v(Q)=0 v(QB)=    3.300000000000000e+00
 Error: .ic syntax error.
    Simulation interrupted due to error!
```

`klt pex`'s own `pin_count_mismatch` diagnostic does not fire here -- it
only compares pin counts when *both* sides declare a `.SUBCKT`; the
schematic side here never does. Filed as klayout-tools#1255 ("Gap 2"). #95's
`access-time/dut/bitcell_6t_subckt.spice` is the direct fix: a `.SUBCKT`
wrapper on the schematic side too, so both legs declare the same interface.

### 3. `read-snm`/`hold-snm` testbenches: silently accepted, vacuous result

These two testbenches don't `.include` the DUT at all -- they build a
device-level replica of one storage inverter instead, the documented
workaround for sweeping SNM on a bistable cell with no port to break its
feedback loop from outside (see `sim/README.md`). Their only `.include`
line is `./corner.inc`. `klt pex`'s "exactly one `.include`" check is
satisfied -- by the wrong file:

```
$ klt pex layout/bitcell/sram_bitcell_6t.gds <read-snm-request>.json --deck gf180mcu
{ "status": "pass", "reference_netlist": ".../sim/read-snm/testbench/corner.inc", "delta": [], ... }
```

`status: pass` with `delta: []` and `reference_netlist` naming a PVT
parameter file, not the DUT -- a silent, vacuous result, not an error.
Filed as klayout-tools#1255 ("Gap 1"). #95 confirmed (see "read-snm/hold-snm:
no PEX-compatible path" above) that this pair has no fix at all, DUT-swap
convention or otherwise -- the *tool*-side gap klayout-tools#1255 tracks
(a silent vacuous pass rather than a loud refusal) is still worth fixing
upstream, independent of this repo-side conclusion.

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

- **klayout-tools#1255** -- the two structural `klt pex` gaps in
  "What was tried against the #24 testbenches themselves" above, filed
  during #23, still open.
- **klayout-tools#1263** -- the `.options rshunt` / floating `vsubs`
  substrate-coupling-node finding above, filed during #95.
- **klayout-tools#1376** (closed) -- klt 0.2.0 exposed the absolute
  `--pdk-root` path in the extract report (#109). For an external PDK,
  klt 0.8.0 writes `pdk.root` as `{"path": null, "scope": "external"}`,
  so `write-margin/dut/generate.sh` preserves the report as emitted.
- **klayout-tools#1378** (closed) -- two `klt pex` findings from #109: (1) a
  relative `--outdir` containing a `../` segment corrupts `klt pex`'s own
  internal intermediate-artifact path join and the run fails outright, so
  `access-time/generate.sh` keeps `--outdir` absolute as a workaround; (2)
  `reference_netlist`/`testbenches[].schematic_netlist` were always echoed
  absolute regardless of whether every other path argument was passed
  relative, so `access-time/generate.sh` rewrote that one known value back
  to its repo-relative equivalent after the fact. Finding (2) is fixed as
  of klt 0.8.0 (report schema 2, per klayout-tools#1261: those fields are
  emitted in the repo-relative `{path, scope}` shape
  `env_provenance.repo_relative_path` defines, never an absolute path), so
  the rewrite was removed in #492 and the committed report is exactly the
  bytes `klt pex` wrote (see that script's own comments for both).
- **klayout-tools#10207** -- a parasitic pass cannot be scoped to an
  unlabelled net in one run (the `$N` placeholder is only known after an
  extraction), so `bitline-load/generate.sh` extracts twice. Filed during
  #851; the cost of the unscoped pass it avoids is klayout-tools#9372.
- **gf180-sram#106** -- re-extract and re-run everything in this directory
  against the issue #103 bitcell revision. **Done** -- see "Freshness"
  above.
