# Decision record: build against the `gf180mcuD` PDK variant

**Status**: Decided, 2026-08-19. The comparison below was repeated on 2027-01-01
at the current PDK pin.
**Resolves**: #86
**Leaves unchanged**: every target in `spec/sram.md`, which chooses no variant

## Decision

Design, simulate and verify this block against `gf180mcuD`.

The `open_pdks` revision is a separate pin, held in `sim/lib/pdk_pin.txt`.
`sim/lib/pdk_env.sh` refuses any other revision.

## Why `gf180mcuD`

The program's GF180 blocks reach silicon through wafer.space, whose shuttle uses
the D metal stack. Tiny Tapeout's GF180 runs go through wafer.space too. The
ruling covers every `gf180-*` block (`gf180-tmds-tx#9`, committed there as
[DR-0010](https://github.com/2AMLogic/gf180-tmds-tx/blob/main/spec/decisions/0010-pdk-variant.md)).

Before this decision the repo cited `gf180mcuC`. Nobody had chosen it: the
bitcell survey (`spec/bitcell-decision.md`) happened to read that variant, and
later work copied it.

## What differs between C and D

Both variants have five metal layers. Metal5, the top layer, is 0.9 µm thick in
C and 1.1 µm in D. At `open_pdks` `f6eeac7`:

| Compared | C against D |
|---|---|
| All eight model files in `libs.tech/ngspice` | Byte-identical |
| Foundry SRAM macros: GDS, SPICE, CDL, LEF, Liberty, Verilog | Byte-identical |
| KLayout DRC deck | Byte-identical. Choosing C or D changes only the Metal5 thickness used by the antenna rules |
| Magic technology file | Apart from the variant's name, one line differs: the name of the Metal5 resistor device |
| The PDK's KLayout deck run on `layout/macro/sram_256x32.gds` | The same 8 density violations ([`density-fill-decision.md`](density-fill-decision.md)) |

The first comparison, on 2026-08-19, used the earlier revision `c6d73a3`. The
four model files and three foundry SRAM files it checked were identical too.
Magic's Metal5 width, spacing, area and resistance values differed there.

## What this means for the evidence

- **Layout.** The macro draws nothing above Metal3, so the Metal5 difference
  does not reach it. `klt`'s own `gf180mcu` deck does not depend on the variant.
- **Simulation.** Both variants load the same transistor models, so changing
  from C to D changes no simulated value.
- **Older records.** Records from before this decision used C and stay as
  written. The variant is no reason to re-run them, but two later corrections
  are reasons not to quote them:
  - Read and hold SNM records from before 2026-11-17 are too high, because
    [the extraction method was wrong](../sim/README.md#earlier-snm-values-over-read-issue-213).
  - Write-margin and `sim/access-time/` records from before 2026-12-22 were
    taken with
    [the bitcell's VSS net floating](../sim/README.md#bitcell-vss-tie-2026-12-22-issue-950).
    So was the
    [far-cell write-margin record](../sim/wordline-rc/records/20261222-102543-e0cb0aa8.md)
    taken that day.

## PDK revision

The pin moved from `c6d73a35f524070e85faff4a6a9eef49553ebc2b` (installed with
volare) to `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (ciel 2.6.1) on 2026-10-15
(#173). The signoff corner sweeps and the three Monte Carlo campaigns were re-run
at the new revision on 2026-11-17 (#272). Write margin and both access times
came out the same at all 27 corners, so the move changed no value there. Those
three sweeps were collected again on 2026-12-22 with VSS grounded (#950), and
every corner's value changed. Records from before the move stay as written.
[`sim/signoff-summary.md`](../sim/signoff-summary.md) names the current ones.

## Repeating the comparison

```bash
C=~/.ciel/gf180mcuC D=~/.ciel/gf180mcuD
diff -r $C/libs.tech/ngspice $D/libs.tech/ngspice
diff -r $C/libs.tech/klayout/tech/drc $D/libs.tech/klayout/tech/drc
for v in gds spice cdl lef lib verilog; do
  diff -r $C/libs.ref/gf180mcu_fd_ip_sram/$v $D/libs.ref/gf180mcu_fd_ip_sram/$v
done
diff <(sed s/gf180mcuC/X/g $C/libs.tech/magic/gf180mcuC.tech) \
     <(sed s/gf180mcuD/X/g $D/libs.tech/magic/gf180mcuD.tech)
uvx --from klayout-tools==0.8.0 --with klayout==0.30.12 klt drc --engine klayout \
  --deck-file $C/libs.tech/klayout/tech/drc/gf180mcu.drc \
  --deck-var topcell=sram_256x32 --deck-var variant=gf180mcuC --deck-var metal_top=9K \
  --deck-var metal_level=5LM --deck-var mim_option=B --deck-var decks=all \
  --deck-var run_mode=deep --deck-var threads=2 --expect-rule-categories 771 \
  --format json layout/macro/sram_256x32.gds > /tmp/native-c.json
```

The first three comparisons print nothing, and the Magic one prints the resistor
line. The DRC run takes about 30 seconds and exits 3 because of the 8
violations. Its `violations` list equals the one in
`layout/reports/drc-native-macro.json`, which is the D run.

The full 2026-08-19 comparison, with its commands and output, is in
[the original version of this record](https://github.com/2AMLogic/gf180-sram/blob/86df32419099df27ddc643b4d73a2ea9e87f1494/spec/pdk-variant-decision.md).
