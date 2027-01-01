# gf180mcu's SRAM design rules, and DRC on this bitcell and the foundry's (issue #8)

gf180mcu has looser design rules for layout drawn inside its `SramCore` marker
(GDS 108/5). This repo's bitcell does not draw the marker, so the generic rules
apply to it. Checked with the PDK's own DRC deck, it breaks only density
minimums, which are limits on a whole die and are met there with dummy fill.

| Layout | klt's curated deck | The PDK's own deck |
|---|---|---|
| This repo's bitcell, and a 3x3 tile of it | 0 violations | 6, all density minimums (`DCF.1b`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3`) |
| Foundry macro `gf180mcu_fd_ip_sram__sram64x8m8wm1` | 2,010, none of them a real defect (B.1) | 3, all density minimums (`M4.4`, `M5.4`, `MT.3`) |

These were measured on 2027-01-01 with klt 0.8.0, KLayout 0.30.12 and the PDK
revision in [`sim/lib/pdk_pin.txt`](../../sim/lib/pdk_pin.txt). The assembled
macro has its own committed report,
[`drc-native-macro.json`](drc-native-macro.json), described in
[`README.md`](README.md).

## Part A: what the marker relaxes

Fourteen rules in the PDK's deck apply only inside the marker. Each replaces a
generic rule with a smaller limit. The `_LV` rules apply where the marker covers
3.3 V devices (`rule_decks/sram_3p3.rb`) and the `_MV` rules where it covers 5 V
devices (`rule_decks/sram_5p0.rb`).

| Rule | Generic limit | Limit inside the marker |
|---|---|---|
| Poly2 overlap of contact, 3.3 V | `CO.3`: 0.07 µm | `S.CO.3_LV`: 0.04 µm |
| COMP overlap of contact, 3.3 V | `CO.4`: 0.07 µm | `S.CO.4_LV`: 0.03 µm |
| COMP overlap of contact, 5 V | `CO.4`: 0.07 µm | `S.CO.4_MV`: 0.04 µm |
| Metal1 overlap of contact, on the edge next to one with little overlap, 3.3 V | `CO.6b`: 0.06 µm | `S.CO.6_ii_LV`: 0.04 µm in the deck's code (its message says 0.02 µm) |
| Field Poly2 to COMP space, 5 V | `PL.5a_MV`, `PL.5b_MV`: 0.3 µm | `S.PL.5a_MV`, `S.PL.5b_MV`: 0.12 µm |
| Nwell overlap of PCOMP outside DNWELL, 3.3 V | `DF.4c_LV`: 0.43 µm | `S.DF.4c_LV`: 0.4 µm |
| Nwell overlap of PCOMP outside DNWELL, 5 V | `DF.4c_MV`: 0.6 µm | `S.DF.4c_MV`: 0.45 µm |
| COMP extension beyond gate, 5 V | `DF.6_MV`: 0.4 µm | `S.DF.6_MV`: 0.32 µm |
| LVPWELL space to PCOMP inside DNWELL, 5 V | `DF.7_MV`: 0.6 µm | `S.DF.7_MV`: 0.45 µm |
| LVPWELL overlap of NCOMP inside DNWELL, 5 V | `DF.8_MV`: 0.6 µm | `S.DF.8_MV`: 0.45 µm |
| Nwell to NCOMP space outside DNWELL, 3.3 V | `DF.16_LV`: 0.43 µm | `S.DF.16_LV`: 0.4 µm |
| Nwell to NCOMP space outside DNWELL, 5 V | `DF.16_MV`: 0.6 µm | `S.DF.16_MV`: 0.45 µm |
| Metal1 width, 3.3 V | `M1.1`: 0.23 µm | `S.M1.1_LV`: 0.22 µm |

Three generic rules are switched off inside the marker with nothing in their
place: `DF.6_LV` (COMP extension beyond gate, 0.24 µm) where the marker covers
3.3 V devices, and `CO.3` and `CO.6b` where it covers 5 V devices. The implant,
density and antenna rules never refer to the marker, and neither does any
latch-up rule.

The bitcell could legally be drawn tighter inside the marker. That would be a
new layout, and nobody has tried it here.

## Part B: the two decks on real layouts

### B.1: klt's curated deck

[`drc-foundry-bitcell.json`](drc-foundry-bitcell.json) is
`klt drc --deck gf180mcu` on the foundry macro. All 2,010 violations are
`comp.enclosing.contact.1`, the generic 0.07 µm `CO.4` limit, and all are in the
foundry's bitcells and dummy bitcells, inside the marker. The marker there
covers 5 V devices, so the limit that applies is 0.04 µm (`S.CO.4_MV`). The
curated deck has no rules for the marker, so it applies the generic limit
everywhere. The PDK's own deck finds no contact violation in the macro.

The report comes from klt 0.2.0 and an earlier PDK revision. klt 0.8.0 on the
pinned revision's macro gives the same 2,010.

### B.2: the PDK's own deck

`klt drc --engine klayout` runs it. The commands are under "Reproducing". They
set the deck's options on the command line. The pinned deck's defaults give the
bitcell the same result, but the August 2026 deck, left to its defaults, checked
nothing and still reported `clean`
([klayout-tools#1302](https://github.com/2AMLogic/klayout-tools/issues/1302)).
`--expect-rule-categories` fails a run that loads the wrong number of rules.

No report is committed for the standalone bitcell, and CI does not run this
deck. Run it again after changing the cell.

### B.4: the 21 violations fixed in #103

The first run of this deck, in August 2026, found 21 violations in the bitcell.
All 21 were real. Each came from a constant in
[`layout/bitcell/generate.py`](../bitcell/generate.py) that cited the wrong rule:

| Rule | What it checks | Violations | Fix |
|---|---|---|---|
| `NP.5a` | Nplus overlap of an N-channel gate, 0.23 µm | 6 | `IMP_ENC_GATE = 0.23`, split from `IMP_ENC_COMP` |
| `PP.5a` | Pplus overlap of a P-channel gate, 0.23 µm | 2 | the same |
| `CO.6a` | Metal1 overlap of contact at a line end, 0.06 µm | 6 | `CO_ENC_M1` from 0.03 to 0.07 |
| `CO.6b` | Metal1 overlap of contact on the edge next to one with little overlap, 0.06 µm | 6 | the same |
| `DF.4c_LV` | Nwell overlap of PCOMP outside DNWELL, 0.43 µm | 1 | `NW_ENC_PCOMP = 0.45`, split from `NW_ENC_COMP` |

After the fix the same run found none, and the cell was 0.01 µm taller
(5.40 µm). In the same August runs a 3x3 tile went from 189 violations to 0 and
the 256 x 32 array from 172,032 to 0, exactly the per-cell counts times the
number of cells. Those runs used 547 rules of an earlier deck revision and did
not check density.

The curated deck of that time reported 0 before and after the fix, because it
modelled none of these five rules. klt 0.8.0's curated deck models `NP.5a` and
`PP.5a` and reports those 8 on the old cell. It still misses the other 13.

## Reproducing

From the repository root, with the pinned PDK installed:

```bash
source sim/lib/pdk_env.sh
native_drc() {  # <gds> <top cell> <rule categories>
  uvx --from "klayout-tools==$(cat signoff/klt-version)" --with klayout==0.30.12 \
    klt drc --engine klayout --min-klayout-version 0.30.12 \
    --deck-file "$GF180_VARIANT_DIR/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    --deck-var "topcell=$2" --deck-var variant=gf180mcuD --deck-var metal_top=11K \
    --deck-var metal_level=5LM --deck-var mim_option=B --deck-var decks=all \
    --deck-var run_mode=deep --deck-var threads=2 \
    --expect-rule-categories "$3" --format json "$1"
}
# This repo's bitcell: about 10 s
native_drc layout/bitcell/sram_bitcell_6t.gds sram_bitcell_6t 769
# A 3x3 tile of it
uv run --with klayout==0.30.12 python3 layout/sram_256x32/generate.py \
  --rows 3 --cols 3 -o /tmp/tile3x3.gds
native_drc /tmp/tile3x3.gds sram_256x32_array 769
# The foundry macro: about 3 minutes
macro=gf180mcu_fd_ip_sram__sram64x8m8wm1
native_drc "$GF180_VARIANT_DIR/libs.ref/gf180mcu_fd_ip_sram/gds/$macro.gds" "$macro" 766
```

Exit code 3 means the run finished and found violations. The category count is
the 763 the deck always declares plus one for each density rule that fails.

To see the 21 violations again, run the first command on the cell from before
the fix: `git show c9faa825^:layout/bitcell/sram_bitcell_6t.gds > /tmp/old.gds`.
It reports them plus the same six density minimums.

The curated deck's column is `klt drc --deck gf180mcu --format json <gds>` on
the same files.

For Part A, run
`grep -rn sramcore "$GF180_VARIANT_DIR/libs.tech/klayout/tech/drc/rule_decks"`.
