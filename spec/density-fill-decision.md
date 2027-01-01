# Decision record: the chip integrator closes density, and the macro ships without fill

**Status**: Decided 2026-12-22. The option was
[auto-selected under `--yolo`](https://github.com/2AMLogic/gf180-sram/issues/861#issuecomment-7942732519)
(confidence 85 %), which is **not an operator ruling**. Approval of the PR that added
this record is its only ratification (2AMLogic/2am#357 standing policy).
**Resolves**: #861
**To reverse it**: re-add `loom:operator` to #861 and file a macro-level fill issue.
**Rewritten**: 2027-01-01 (#2644). The decision is unchanged ([what changed](#earlier-version)).

## Decision

The macro does not have to meet the PDK's density minimums by itself. Whoever places it
in a die closes density there.

The rules average over a whole die, so a macro alone cannot show that a die passes.
Filling the macro would also mean repeating its DRC, LVS and characterization. That
option, `macro-level`, was declined.

## What the integrator must do

1. **Close density on the die**, with fill, other circuitry or both.
2. **Before tape-out, run the PDK's DRC deck on the finished die** and show that no
   density rule reports. The macro's own report does not show this.
3. **Decide whether chip-level fill may enter the macro.** Nothing in the macro keeps it
   out. To exclude it, exclude the macro's outline in your fill flow.

## What the macro contributes

[The PDK's deck](../layout/reports/drc-native-macro.json) reports eight violations on the
macro, all of them density minimums, and no geometry violation. They are kept visible,
not waived.

| Rule | Layer | Minimum | Macro as shipped | With the PDK's fill |
|---|---|---|---|---|
| `DCF.1b` | COMP | 25 % | 10.63 % | 23.3 % |
| `PL.8` | Poly2 | 14 % | 8.67 % | 9.1 % |
| `M1.4` | Metal1 | 30 % | 21.33 % | 23.3 % |
| `M2.4` | Metal2 | 30 % | 14.39 % | 15.7 % |
| `M3.4` | Metal3 | 30 % | 2.31 % | 3.8 % |
| `M4.4` | Metal4 | 30 % | 0 % | 31.8 % |
| `M5.4`, `MT.3` | Metal5, the top metal | 30 % | 0 % | 25.2 % |

Percentages are of the macro's footprint. The last column is a trial, not a delivered
layout: the PDK's `fill_all.rb` was run on a scratch die holding the macro and an empty
100 µm border ([how](#repeating-the-fill-trial)). Two wider borders changed it by at most
0.4 points. The PDK's deck found no geometry violation on the filled die.

- **Only Metal4 reaches its minimum over the macro.** The rest of the die has to make up
  the difference on every other layer.
- **The PDK's Metal5 fill is not enough by itself.** It covers about 25 % even where
  Metal5 is empty, as it is over this macro. The die also needs drawn Metal5 or a denser
  fill.
- **The deck's log reads higher than the area this fill covers.** `fill_all.rb` placed
  1.6 to 4.0 % of each layer's fill squares three times in the same spot. KLayout's deep
  mode, which the deck run below uses, counts all three copies, and its flat mode counts
  one. On the scratch die the log gave 26.5 % COMP and 31.8 % Metal4 where 25.0 % and
  30.1 % are covered. The table counts each spot once.

[`fill-area-macro.json`](../layout/reports/fill-area-macro.json) estimates the area open
to fill. Do not read it as the density fill can add: it does not check whether a gap is
wide enough for a fill square, and the trial placed far less.

## Fill inside the macro

- **The PDK's fill script does not stay out.** It reads no cell boundary, and the macro
  draws none of the marker layers it avoids. The trial placed fill inside the macro on
  all seven layers.
- **The effect on timing and margins is unknown.** No simulation or extraction in this
  repository includes fill. Two inputs to the Liberty views come from the unfilled layout:
  the wire part of each input capacitance ([`sim/pin-cap`](../sim/pin-cap/README.md)) and
  the bit-line load used to choose the `CLK` pulse pair
  ([`sim/clk-pattern`](../sim/clk-pattern/README.md)).
- **The foundry's guidance has not been checked.** The six metal rules refer to the DRM's
  dummy-fill guidelines, which are not in this repository.
- **Adding fill to the macro's GDS invalidates the evidence tied to that file.**
  `git grep -l ac091fa9` lists the files that record its hash. DRC, LVS, extraction and
  the Liberty inputs above would have to be repeated.

## Repeating the fill trial

Needs KLayout (0.30.12 was used) and the pinned PDK. Save this as `/tmp/fill.rb`:

```ruby
die = RBA::Layout::new
die.read($gds)
macro = die.cell("sram_256x32")
top = die.create_cell("die")
top.insert(RBA::CellInstArray::new(macro.cell_index, RBA::Trans::new))
top.shapes(die.layer(0, 0)).insert(macro.dbbox.enlarged(100.0, 100.0))
die.write($out)

$input, $output, $threads = $out, $out, 2
load "#{$pdk}/libs.tech/klayout/tech/scripts/fill_all.rb"

box = $ly.cell("sram_256x32").bbox
percent = lambda do |layer, datatype|
  shapes = RBA::Region::new($ly.top_cell.begin_shapes_rec($ly.layer(layer, datatype)))
  (shapes & RBA::Region::new(box)).area * 100.0 / box.area
end
{ COMP: 22, Poly2: 30, Metal1: 34, Metal2: 36, Metal3: 42, Metal4: 46, Metal5: 81 }.each do |name, layer|
  drawn, fill = percent[layer, 0], percent[layer, 4]
  puts format("%-6s drawn %5.2f  fill %5.2f  sum %5.2f", name, drawn, fill, drawn + fill)
end
```

```bash
source sim/lib/pdk_env.sh
klayout -zz -rd gds=layout/macro/sram_256x32.gds -rd pdk="$GF180_VARIANT_DIR" \
  -rd out=/tmp/filled.gds -r /tmp/fill.rb
klayout -b -r "$GF180_VARIANT_DIR/libs.tech/klayout/tech/drc/gf180mcu.drc" \
  -rd input=/tmp/filled.gds -rd report=/tmp/filled.lyrdb -rd topcell=die \
  -rd variant=gf180mcuD -rd metal_top=11K -rd metal_level=5LM -rd mim_option=B \
  -rd decks=all -rd run_mode=deep -rd threads=2
```

The first command prints the table's figures in under half a minute. The second takes a
minute or two and reports five violations: `M1.4`, `M2.4`, `M3.4`, `M5.4` and `MT.3`.
`DCF.1b` and `PL.8` do not report, because of the fill in the scratch die's empty border
and not because of fill over the macro.

## Earlier version

The [original record](https://github.com/2AMLogic/gf180-sram/blob/0a006020c3088fdb25e7b838c6803e1669a10750/spec/density-fill-decision.md)
gave only upper bounds for fill, and no fill had been run. It said fill could cover most
or all of the footprint on Metal4 and Metal5, where the trial reached 32 % and 25 %. It
also said the Liberty views represent no parasitics. Since #1014 their input capacitances
include wire capacitance from the unfilled layout.
