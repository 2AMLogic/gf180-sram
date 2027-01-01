# Roadmap

This project builds a fixed 1 kB (256 × 32) single-port SRAM to find gaps in
`klt` and get them fixed upstream. Its gf180mcu macro GDS, LEF abstract and
Liberty views are on `main`. The next work is to qualify the timing bounds and
publish the layout and signoff evidence together in a tagged Bronze release.
[Ratified spec](spec/sram.md)

Tracker read **2027-01-01**. Repository evidence was checked on
[`main` at `226b5583`](https://github.com/2AMLogic/gf180-sram/commit/226b5583f6164dbbac930a214def627043946ad4).
For assignments after that read, see the [ready queue](https://github.com/2AMLogic/gf180-sram/issues?q=is%3Aissue+is%3Aopen+label%3Aloom%3Aissue),
[open issues](https://github.com/2AMLogic/gf180-sram/issues) and
[open PRs](https://github.com/2AMLogic/gf180-sram/pulls).
[WORK_PLAN.md](WORK_PLAN.md) is the generated tracker snapshot.

## Now

**Qualify far-cell writes at the clock settings offered to integrators.**
The macro has demonstrated a 10 ns high, 10 ns low clock across all 27 corners
at the layout-derived bit-line load. The minimum period is still unknown.
At the two clock settings offered per corner (the shipped Liberty pair and
the minimum high width with 10 ns low), pulse width and functional readback
pass for all 54 cases. The far cell is written with at least 1.188 V of headroom
at all 54 for nominal devices, under the delivered row drive and bit-line
waveforms. With device mismatch sampled on the far cell at the limiting
corner (`ss/2.970V/25C`), every measured draw is still written at both clock
settings (200 of 200 and 200 of 200). At `ss/2.970V/125C` and at
`tt/3.300V/25C` partial samples are measured and all of them are written
(168 and 184 of 200 requested draws at the two `ss/2.970V/125C` settings,
40 and 24 of 200 at `tt/3.300V/25C`). #1006 stays open for the draws not
yet measured at those two corners.
[Clock bound and measurements](spec/clock-pulse-bound-decision.md) ·
[Timing-bounds issue #1006](https://github.com/2AMLogic/gf180-sram/issues/1006)

## Next

- **Re-measure Liberty timing at the layout-derived bit-line load.** The
  published CLK-to-Q delays, Q transitions and setup/hold tables use a 20 fF
  stand-in per bit line. #1013 calls for a 27-corner comparison and regenerated
  views. Its collection is blocked on the open batch-fleet fix for stranded
  capacity reservations. [Layout-load timing #1013 and dependency check](https://github.com/2AMLogic/gf180-sram/issues/1013#issuecomment-8272687513) ·
  [Batch-fleet blocker 2am#10366](https://github.com/2AMLogic/2am/issues/10366)
- **Complete the control-pin constraints.** #1015 needs the load option from
  #1013 before it can measure rising setup and falling hold for CEN and WEN
  and add those checks to the same Liberty views. [Control-pin timing #1015](https://github.com/2AMLogic/gf180-sram/issues/1015)
- **Publish the tagged gf180mcu Bronze release.** #2336 is blocked on the
  shared release packer and checker, in development in klayout-tools.
  The tag must identify the source commit. Attach GDS and OASIS, the LVS
  netlist, layout renders, the signoff manifest and graded report, DRC and
  LVS reports, and `SHA256SUMS`. The published package must pass the shared
  check, including agreement on the layout hash. The release notes show the
  overview and disclose DRC coverage gaps and any unmet T1 items. Link the
  release and overview from the README. The operator ruled that the published
  release becomes T1 item 12, graded against the tag.
  [Block release #2336](https://github.com/2AMLogic/gf180-sram/issues/2336) ·
  [Shared tooling klayout-tools#12407](https://github.com/2AMLogic/klayout-tools/issues/12407) ·
  [Item 12 ruling](https://github.com/2AMLogic/klayout-tools/issues/12408)

## Where it stands

**The assembled macro grades 11/11 met, tier T1, under the pinned klt 0.8.0.**
Bronze was granted on 2026-10-02. Since the macro rebase, items 2, 3, 4 and
11 verify the committed `layout/macro/sram_256x32.gds`
through the macro layout envelope, curated DRC, matching LVS, and supply ERC
paired with LVS, respectively. The array-core LVS report remains historical
evidence. The operator closed #285 as superseded after the macro rebase.
[Bronze grant](spec/t1-grant-2026-10-02.md) · [Manifest](signoff/block-manifest.json) ·
[Graded report](signoff/signoff-report.json) ·
[Operator ruling on #285](https://github.com/2AMLogic/gf180-sram/issues/285#issuecomment-8016494733)

The macro LVS keeps the bitcell hierarchical and hashes a scratch reference
with a pin-only bitcell stub. Released klt 0.10.1 produced the LVS report. A
development build produced the curated DRC report, with 51 rules checked and
744 unmodeled. The native deck found eight die-level density violations on the
unfilled macro. The integrator owns density closure on the completed die.
[Scope and disclosures](README.md) · [Per-item evidence](signoff/README.md) ·
[Native DRC](layout/reports/drc-native-macro.json) · [Fill decision](spec/density-fill-decision.md)

| Delivered | Evidence |
|---|---|
| Custom bitcell with passing read SNM, hold SNM and write margin at all 27 ratified corners. Post-layout read and hold SNM remain a disclosed structural gap. | [Corner signoff](sim/signoff-summary.md) · [Post-layout coverage](sim/pex/README.md) |
| Assembled 1RW macro with row, column and control periphery. The macro and array-core LEFs both pass socket-check. | [Layout](layout/README.md) · [Macro socket check](views/reports/sram_256x32.socket-check.json) · [Array socket check](views/reports/sram_256x32_array.socket-check.json) |
| Behavioural Verilog model and 27 Liberty views, including Q transitions and both data setup/hold polarities. | [Model and view checks](views/README.md) · [Liberty coverage](views/reports/sram_256x32.liberty-coverage.json) |

New simulation runs store their raw outputs in the shared artifact store.
Git keeps the per-run manifest and summary alongside the append-only evidence
records. [Storage and retrieval](manifests/README.md)

## Open direction questions

- **Block kind.** The manifest declares `analog`. The original ruling covers
  the custom bitcell and array. Whether to amend it for the hand-drawn
  periphery remains open. [Block-kind decision](spec/block-kind-decision.md) ·
  [Macro scope ruling](spec/t1-verdict-scope-decision.md#not-settled-by-this-ruling)
- **Goal after timing qualification and release.** A shuttle seat and measured
  silicon are the next steps on the maturity ladder. The spec also allows a
  parameterized generator and a 1RW1R port as stretches. The project has yet
  to choose between pursuing silicon, taking up a stretch goal or maintaining
  the fixed macro as a T1 canary. The integration note covers existing options
  for larger memories. [Maturity ladder](README.md) · [Scope and stretch goals](spec/sram.md) ·
  [KB-scale integration](spec/kb-scale-integration.md)
- **PEX write-margin parity.** Both schematic and extracted deck-mode legs
  reproduced the launcher-era measurements at the nominal corner. Later runs
  with VSS tied provide characterization at all 27 corners. Whether to extend
  the original one-corner parity comparison to the full grid remains open.
  [Parity receipt](sim/deck-parity/20261221-pex-write-margin.md) · [Grounded-cell records](sim/pex/README.md)
