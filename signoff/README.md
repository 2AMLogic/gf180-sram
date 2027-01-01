# signoff/ — the block's graded T1 state

**All 11 T1 items are met (tier T1)**, graded by the released klt 0.8.0 on the
assembled macro, `layout/macro/sram_256x32.gds`. `signoff-report.json` is the
verdict of record. It superseded the
[hand audit of 2026-08-22](../spec/t1-checklist-reread-2026-08-22.md).

The [five disclosures in the top-level README](../README.md#current-state) go
with the tier wherever it is claimed. This table gives the evidence for each
item and what that evidence leaves unproven.

| Item | Evidence | What it shows, and what it does not |
|---|---|---|
| 1. Design sources | [`design.signoff.json`](../design/design.signoff.json) | Pins `design/README.md`, the array generator, and the schematic and netlist of the bitcell and the 256 x 32 array. Not proven: that the netlists came from the schematics. CI does not run xschem. |
| 2. Layout | [`layout.signoff.json`](../layout/macro/layout.signoff.json) | Pins the macro GDS and the hash of a fresh run of its generator. The two must be equal. CI does not run the generator; `regenerate.sh` and `layout/verify.sh` step 1 do. |
| 3. DRC clean | [`drc-macro.json`](../layout/reports/drc-macro.json) | `clean` on klt's curated deck: 51 rules checked on 11 of its 40 layers, 77 inapplicable, 4 approximated, **744 not modeled**. A development build of klt (`0.10.11.dev116`) wrote it. The PDK's own deck finds [8 die-level density violations](../layout/reports/drc-native-macro.json), which are the [integrator's to close](../spec/density-fill-decision.md). |
| 4. LVS clean | [`lvs-macro.json`](../layout/reports/lvs-macro.json) | `match` under klt 0.10.1: 4,476 peripheral devices (`W` and `L`), 1,863 nets, 109 pins, and the five connections of each of the 8,192 bitcells. The bitcells are black boxes here; [`lvs-bitcell.json`](../layout/reports/lvs-bitcell.json) compares their six transistors once. The reference hash is that of a scratch netlist with a pin-only bitcell, so `klt lvs --check` cannot re-derive it. The report's `_note` gives the committed netlist's hash. |
| 5. Full corner verification | [`signoff-sim-envelope.json`](../sim/signoff-sim-envelope.json) | 27 of 27 corners pass. It is transcribed from five corner records, **not written by `klt sim`**, because klt runs these testbenches without taking their measurements. [`sim/README.md`](../sim/README.md) explains how. |
| 6. Monte Carlo evidence | [read-SNM yield report](../sim/read-snm/mc/yield-reports/20261117-124156-3aa0490.json) | 200 mismatch draws at each of 9 corners, with every negative control detected. The lowest corner mean is 0.131 V, at `ff_125c_2.97v`. It reports no pass or fail, because the spec sets [no target yield](../spec/target-yield-decision.md). Read SNM has the smallest margin of the three statistical rows. The [characterization report](../measurements/characterization-report.md) covers hold SNM and write margin. |
| 7. Post-layout verification | [`read-access-time.pex.json`](../sim/pex/access-time/reports/read-access-time.pex.json) | Bitcell read access time passes at 27 of 27 corners, 2.9 to 5.3 % slower than the schematic, under klt 0.9.0. Read and hold SNM have no post-layout result ([`sim/pex/README.md`](../sim/pex/README.md)). |
| 8. Characterization report | [`characterization.signoff.json`](../measurements/characterization.signoff.json) | Pins [`characterization-report.md`](../measurements/characterization-report.md), which CI regenerates and compares. |
| 9. Testbenches shipped | [`testbenches.signoff.json`](../sim/testbenches.signoff.json) | Pins `sim/README.md`, the PDK revision, the deck adapter and the committed testbenches. Not proven: that they run. CI has neither ngspice nor the PDK. |
| 10. Repo hygiene | [`repo-hygiene.signoff.json`](../repo-hygiene.signoff.json) | Pins the top-level `README.md`, `LICENSE` and `.github/workflows/ci.yml`. Not proven: that CI is green. |
| 11. Power delivery | [`erc-macro-supply.json`](../layout/reports/erc-macro-supply.json) and `lvs-macro.json` | The supply ERC is `clean`: `VDD` and `VSS` are one labelled island each, and all four well and substrate tie checks pass. The LVS pairs both supplies. See the two notes below. |

Two notes on item 11:

- **The ERC report's `status` is `not_checked`, and the graded report repeats
  it.** That field covers antenna rules, which this run does not grade. The
  supply result is `erc_status: clean`.
- **The ERC would miss a cut-off piece of supply metal that carries no label.**
  The LVS is the evidence for that case. Three of the four tie checks use
  substrate areas the spec asserts, because gf180mcu draws no p-well:
  `substrate_tie`, `substrate_rows` and `substrate_periphery`.
  [`layout/README.md`](../layout/README.md) "The macro" gives their coverage
  and the negative controls.

## Updating the verdict

1. If you changed the macro layout or `design/netlist/sram_256x32.spice`, first
   run `./layout/reports/generate.sh --macro --native`. It writes the DRC, LVS
   and ERC reports again, and `--native` adds the PDK-deck report, which needs
   the pinned PDK. The DRC uses the `klt` on your `PATH`. klt 0.8.0 lists only
   97 unmodeled rules where the committed report lists 744, so use a build at
   least as new as the one in the report's `provenance`.
2. If you changed the bitcell layout or a file under `sim/pex/access-time/`
   that the PEX report names, first run `./sim/pex/access-time/generate.sh`.
3. Run `./signoff/regenerate.sh`. It runs the two layout generators, refreshes
   the pins and grades the manifest. **It does not run DRC, LVS, ERC or PEX.**
   It stops, and leaves `signoff-report.json` as it was, if a `met` item cites
   a report made from a different input than the committed one. The message
   names each such report; steps 1 and 2 regenerate them.
4. Commit the refreshed pins and `signoff-report.json` in the same PR.

Step 3 is also needed after any edit to a file that items 1, 9 or 10 pin,
including comments.

## What CI notices

The `signoff` job grades the manifest again on every PR and requires the same
report byte for byte. It fails when the macro GDS, the Monte Carlo samples or a
file pinned by items 1, 9 or 10 has changed. It also fails, with the same
message as step 3, when a cited DRC, LVS, ERC or PEX report was made from a
different layout than the committed one, or when the request, testbench or
schematic netlist the PEX report names has changed. The evidence-format job
covers items 5 and 8.

**CI does not notice two kinds of change:** a device edited in
`design/netlist/sram_256x32.spice` after the LVS ran, and a number edited inside
a cited DRC, LVS, ERC, PEX or Monte Carlo report. It does notice a change to
that netlist's pin list, and a number that `signoff-report.json` repeats.

In the report, `input_verified: true` means the grader hashed the evidence's
input and it matched. It is `null` on items 5 and 8, whose evidence does not
name its input in the field the grader reads. It is never `false` on a `met`
item: klt 0.8.0 alone would let that pass as a note on items 3, 4, 7 and 11,
so `scripts/ci/signoff_grader.py` refuses it.

## Files

| File | What it is |
|---|---|
| `block-manifest.json` | The block kind, and the evidence and its hash for each item. The fleet roll-up (2AMLogic/2am#956) reads it. |
| `signoff-report.json` | The graded report. Do not edit it by hand. |
| `regenerate.sh` | Refreshes the pins and writes the report. |
| `klt-version` | The grading klt. Every script that grades or installs the grader reads it. |

`regenerate.sh` and CI both grade with the PyPI release named in `klt-version`,
and `scripts/ci/signoff_grader.py` refuses any other build. Builds with the same
version string have graded differently (klayout-tools#2216). The macro LVS, LEF,
Liberty and routing steps have their own pins: `layout/macro/klt-version`,
`views/klt-lef-version`, `views/klt-liberty-version` and
`views/route/klt-release`.

The operator granted Bronze on [2026-10-02](../spec/t1-grant-2026-10-02.md) and
later [moved the verdict from the array core to the macro](../spec/t1-verdict-scope-decision.md).
No item cites the array-core reports any more. They stay as dated evidence.

## Block kind: `analog`

[`spec/block-kind-decision.md`](../spec/block-kind-decision.md) sets the
manifest's `kind`, which selects the checklist column. It predates the
hand-drawn periphery, and whether to amend it is an
[open operator question](../spec/t1-verdict-scope-decision.md#not-settled-by-this-ruling).
