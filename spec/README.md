# spec

The ratified spec is [`sram.md`](sram.md). The other files are decision records
and two notes.

This index says what each file decides. For status, measurements and open
items, read the record's header and dated addenda. Update the record when
the evidence changes. Update this index only when you add a record or change
a decision.

| File | What it decides | Issue |
|---|---|---|
| [`sram.md`](sram.md) | The ratified target covers a 256 × 32 SRAM with one read/write port, 27 PVT corners, deliverables and signoff | #2 |
| [`bitcell-decision.md`](bitcell-decision.md) | Draw a custom 6T bitcell. The foundry supplies its bitcell only inside four fixed-size macros | #1 |
| [`macro-interface-decision.md`](macro-interface-decision.md) | Pin widths and polarity, per-bit `WEN` masking, read latency, Liberty corner names and the cell name `sram_256x32` | #198, #847 |
| [`periphery-architecture.md`](periphery-architecture.md) | 4:1 column mux, 64 × 128 physical array, decoder, sense amp, write driver, floorplan and pin placement. The wordline decision supersedes rows 1 and 4, the floorplan, the 4:1 consequences and the fallback list | #202 |
| [`wordline-rc-decision.md`](wordline-rc-decision.md) | Drive each wordline from the centre as two 64-column halves. The header predates the operator's [ratification on PR #228](https://github.com/2AMLogic/gf180-sram/pull/228#issuecomment-6305444417) | #204 |
| [`write-pulse-width-decision.md`](write-pulse-width-decision.md) | Measure write margin with a fixed 2 ns pulse. There is no separate write timing target | #7 |
| [`statistical-treatment-decision.md`](statistical-treatment-decision.md) | Read SNM, hold SNM and write margin require Monte Carlo evidence in addition to the 27 PVT corners | #20 |
| [`target-yield-decision.md`](target-yield-decision.md) | No numeric yield target applies to read SNM, hold SNM or write margin | #90 |
| [`area-clock-pulse-power-decision.md`](area-clock-pulse-power-decision.md) | Record area, minimum clock pulse and power without a pass threshold | #293 |
| [`clock-pulse-bound-decision.md`](clock-pulse-bound-decision.md) | Which `CLK` pulse widths, clock period and input setup/hold bounds integrators can rely on, and the limits of that evidence | #1006, #1010, #1027, #1104 |
| [`antenna-decision.md`](antenna-decision.md) | The macro LEF carries pin antenna areas derived from the GDS | #1059 |
| [`density-fill-decision.md`](density-fill-decision.md) | The macro ships without fill. The chip integrator closes density. This choice was automatic, without an operator ruling | #861 |
| [`corner-count-correction.md`](corner-count-correction.md) | The ratified corner set has 27 points. The original `sram.md` said 9 | #53 |
| [`pdk-variant-decision.md`](pdk-variant-decision.md) | Build against the `gf180mcuD` PDK variant | #86 |
| [`environment-pin-decision.md`](environment-pin-decision.md) | New simulation campaigns use the pinned ngspice environment | #389 |
| [`block-kind-decision.md`](block-kind-decision.md) | The T1 block kind is `analog` | #19 |
| [`t1-verdict-scope-decision.md`](t1-verdict-scope-decision.md) | The T1 verdict grades the assembled macro, including the periphery | #858 |
| [`t1-grant-2026-10-02.md`](t1-grant-2026-10-02.md) | The operator granted Bronze (T1) on 2026-10-02 with the disclosed exceptions | #126 |
| [`t1-checklist-reread-2026-08-22.md`](t1-checklist-reread-2026-08-22.md) | A dated manual audit of the T1 checklist. [`signoff/`](../signoff/README.md) supersedes it as the verdict of record | #100 |
| [`kb-scale-integration.md`](kb-scale-integration.md) | Integration options for memories larger than the foundry's 0.5 KB macro. The ratified spec is unchanged | #73 |
