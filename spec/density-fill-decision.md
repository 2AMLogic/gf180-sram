# Decision record: global density closure belongs to chip integration, and the macro ships without fill

**Status**: Decided -- option `chip-level`, **auto-selected under `--yolo`
(confidence 85 %), not an operator ruling**: selected by the attended
`/fleet:decide` round `20261222-r47` (`r47-d06`) on 2026-12-22
([the decision comment](https://github.com/2AMLogic/gf180-sram/issues/861#issuecomment-7942732519)).
Filed here per `CLAUDE.md`'s "spec changes go through `spec/` with a decision
record" and ratified into the tree via PR approval (2AMLogic/2am#357 standing
policy), which is the only ratification it carries.
**Resolves**: #861, the disposition of the eight die-wide density violations
the PDK's native DRC deck reports on the assembled macro (#849, PR #866)
**Changes**: no geometry, no LEF or Liberty view, no ratified value in
`spec/sram.md`, no deck rule, no committed DRC report. It adds one measurement
and its record -- [`layout/reports/fill_area.py`](../layout/reports/fill_area.py)
and [`fill-area-macro.json`](../layout/reports/fill-area-macro.json) -- and
the pointers to them.
**Read at**: `origin/main` @ `e0cb0aa8`, 2026-12-22, and the PDK at the pin,
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (`sim/lib/pdk_pin.txt`)

## Question

Issue #849 (PR #866) ran the pinned gf180mcuD tree's own DRC deck on the
assembled `layout/macro/sram_256x32.gds` and committed the report as
[`drc-native-macro.json`](../layout/reports/drc-native-macro.json). Its verdict
is `status: violations` with 8 violations. Every one is a global density
minimum from the deck's `rule_decks/density.rb`, a rule "over the entire die"
that the run measures over the macro because the macro is the whole layout in
it. No geometry rule reports anything (771 rule categories declared and
checked). The macro carries no fill, and before this record no `spec/` text
said whether it must, or who closes density once it is placed in a die.

Should the delivered macro meet the global density minima itself, or is density
closure the chip integrator's responsibility?

## Answer

**`chip-level`: global density closure belongs to chip integration.**

The reasons the option was selected on: the flagged minima are defined over
the entire die, and the deliverable is a reusable hard macro, so fill and
density closure go where the die's floorplan and fill are decided. Filling
inside the macro would mean re-running DRC, LVS and characterization, and
would still not prove full-die density: closure depends on the eventual die
floorplan and fill, so the macro alone cannot establish that result.

What that leaves on the macro: it keeps its native-deck report with the eight
die-wide density violations visible, and this record states the integration
obligation, the fill area available and the macro's fill restrictions.

### Provenance, and how to reverse it

- #861 was held for an operator decision with two ranked options. On
  2026-12-22 the attended `/fleet:decide` round `20261222-r47` cleared the
  hold with `r47-d06`, option `chip-level`.
- **The option was auto-selected under `--yolo` (confidence 85 %). It is not
  an operator ruling.** This record claims no operator ruling behind it.
- **To reverse it:** re-add `loom:operator` to #861 and file a macro-level
  fill issue. A record from that issue supersedes this one; until then this
  one stands.

### Declined: `macro-level`

**Require the standalone macro to meet the global density minima.** Declined.
It gives a stronger standalone density target and eases the integrator's fill
burden, but it needs a separately scoped fill implementation on the affected
layers, an assessment of its electrical and parasitic effects, and new native
DRC, LVS and characterization evidence; full-die density would still need
verifying. The measurement below adds a reason: at the PDK fill scripts' own
spacing, fill confined to the macro's footprint could not reach `M2.4`'s 30 %
even under the loosest bound the estimate allows (14.39 % drawn + 13.73 %
eligible = 28.12 %), and under the scripts' keep-outs neither `M2.4` (24.20 %)
nor `M3.4` (12.89 %) is reachable.

## What the macro ships, unchanged

[`drc-native-macro.json`](../layout/reports/drc-native-macro.json) stays
`status: violations`, 8 violations, one marker over the whole macro each. Its
`provenance.input.content_hash` is the committed GDS's sha256 (`ac091fa9...`),
re-checked against `sha256sum` for this record, as the decision asked once
PR #866 landed; PR #866 merged on 2026-12-21. Not claimed anywhere: that the
macro meets the PDK's density rules.

| Rule | Minimum the deck states | Drawn coverage of the macro |
|---|---|---|
| `DCF.1b` | COMP + dummy COMP >= 25 % | 10.63 % |
| `PL.8` | Poly2 >= 14 % | 8.67 % |
| `M1.4` | Metal1 > 30 % | 21.33 % |
| `M2.4` | Metal2 > 30 % | 14.39 % |
| `M3.4` | Metal3 > 30 % | 2.31 % |
| `M4.4` | Metal4 > 30 % | 0 % (not drawn) |
| `M5.4` | Metal5 > 30 % | 0 % (not drawn) |
| `MT.3` | MetalTop > 30 % | 0 % (not drawn) |

The coverage is the merged area `fill_area.py` measures. It agrees with the
deck's own log lines ([`layout/reports/README.md`](../layout/reports/README.md),
"The macro against the PDK's native DRC deck") to within 0.01 percentage
points. `MT.3` reads `top_metal`, which the deck's `generic_layers.rb` aliases
to `metal5` at `metal_level=5LM`, the gf180mcuD stack: it measures the same
shapes as `M5.4`, and this stack has no separate top-metal layer.

## Obligations on the integrator

Whoever places this macro in a die carries these. Nothing in this repository
discharges any of them.

1. **Close density at the die.** Each rule above is an average over the entire
   die. The macro contributes its drawn coverage to that average and nothing
   more. What lifts the die above each minimum -- fill, other circuitry, or
   both -- is decided with the die's floorplan.
2. **Show native-deck density evidence for the completed die before
   tape-out.** That is a run of the pinned tree's deck on the assembled die in
   which none of the density rules reports. The macro's report is not that
   evidence and is not meant to be: it is kept, violations visible, so the
   starting point can be seen.
3. **Decide how chip-level fill treats the macro, and make it hold.** The
   macro does not keep fill off itself ("Macro fill restrictions" below), so
   whether fill lands inside its footprint is settled by the integrator's
   flow, not by the macro.

## Fill area available inside the macro footprint

Measured by [`fill_area.py`](../layout/reports/fill_area.py) into
[`fill-area-macro.json`](../layout/reports/fill-area-macro.json), which binds
the committed GDS's sha256. **A geometric estimate, not a demonstrated
density**: no fill was placed and no DRC was run, and the numbers say only
where fill geometry may go under the spacings named.

Inside the macro's bounding box (676.53 x 611.625 um, 413,782.66 um^2) the
script measures, for each layer the density deck counts, the drawn coverage and
the area left after subtracting what the PDK's fill scripts keep clear, under
two sets of assumptions:

- **Same-layer spacing only** (`eligible.same_layer`): the layer's own drawn
  shapes grown by the fill script's same-layer spacing -- COMP 3.5 um, Poly2
  5 um, each metal 2 um -- and nothing else. An upper bound.
- **Every keep-out of the PDK's fill script** (`eligible.pdk_fill_script`):
  all the `fill_region` terms of the script that fills the layer at the pin
  (`fill_comp.rb`, `fill_poly2.rb`, `fill_metal.rb` under
  `libs.tech/klayout/tech/scripts`): for a metal also the metals below and
  above it, for COMP and Poly2 also the other layer, the wells as rings, and
  the marker layers. The JSON names each term with the script's own variable
  and value.

| Layer | Drawn coverage | Eligible, same-layer spacing only | Eligible, every keep-out of the script |
|---|---|---|---|
| COMP | 10.63 % | 35.89 % (148,513 um^2) | 34.74 % (143,748 um^2) |
| Poly2 | 8.67 % | 35.25 % (145,858 um^2) | 10.85 % (44,912 um^2) |
| Metal1 | 21.33 % | 37.13 % (153,656 um^2) | 11.90 % (49,260 um^2) |
| Metal2 | 14.39 % | 13.73 % (56,814 um^2) | 9.81 % (40,578 um^2) |
| Metal3 | 2.31 % | 84.01 % (347,639 um^2) | 10.58 % (43,784 um^2) |
| Metal4 | 0 % | 100 % | 84.01 % (347,639 um^2) |
| Metal5 | 0 % | 100 % | 100 % |

Not applied: the scripts' 26 um scribe-line margin, which belongs to a die
edge and not to the macro's boundary, and `fill_comp.rb`'s tile-border term.
Not modelled: the fill pattern's own pitch and cell size, whether an eligible
region is wide enough to hold a whole fill cell, and every DRC rule on fill
shapes.

What the numbers say:

- Metal4 and Metal5 are not drawn, and the footprint is open to them: at these
  spacings a fill on either could cover most or all of the macro's area
  (Metal4 loses the 16 % within 2 um of Metal3).
- On the layers the macro draws, the PDK script's adjacent-metal rule is the
  binding restriction: `fill_metal.rb` keeps 2 um from the metal below and the
  metal above each fill, which leaves about a tenth of the footprint for
  Metal1 to Metal3.
- As a ceiling -- drawn coverage plus every eligible square micrometre
  covered, which no fill pattern achieves -- the footprint reaches at most
  28.12 % on Metal2 under the loosest bound and 24.20 % on Metal2 and 12.89 %
  on Metal3 under the script's keep-outs, against the deck's 30 %. That is
  arithmetic on this estimate at the PDK scripts' spacing, not a statement
  about every legal fill.

To re-measure: `uv run --with klayout==0.30.12 python3
layout/reports/fill_area.py --output layout/reports/fill-area-macro.json` (a
few seconds, no PDK); `--check` in place of `--output` exits 1 unless the
committed file is what a fresh run writes.
[`scripts/ci/test_fill_area.py`](../scripts/ci/test_fill_area.py) runs that
check in CI, so the JSON cannot go stale against the GDS or the PDK pin, and
with the pinned PDK installed it also asserts every spacing above against the
fill scripts' own values.

## Macro fill restrictions

**Established**, by reading and measuring the committed tree at `e0cb0aa8`:

1. **The macro carries no fill and declares no blockage.** It draws 13 layers
   (`layers_drawn` in the JSON): Nwell, COMP, Poly2, both implants, Contact,
   Via1, Via2, Metal1 to Metal3, and the Metal2 and Metal3 label layers. No
   shape sits on a dummy layer (`22/4`, `30/4`, `34/4`, `36/4`, `42/4`,
   `46/4`, `81/4`) or on the `SramCore` marker (108/5).
2. **The PDK's fill scripts would fill inside the macro's footprint.**
   `fill_all.rb` tiles each pattern over the top cell's bounding box and
   subtracts only its own keep-outs; it reads no cell boundary and no block
   layer. Of the ten marker, fuse and pad layers the scripts clear wherever
   they are drawn -- `FuseTop` 75/0, `POLYFUSE` 220/0, `FUSEWINDOW_D` 96/1,
   `PMNDMY` 152/5, `NDMY` 111/5, `MTPMK` 122/5, `OTP_MK` 173/5, `RES_MK`
   110/5, `IND_MK` 151/5 and `Pad` 37/0 -- the macro draws none
   (`marker_layers_drawn` is empty). A run of those scripts over a die that
   holds the macro therefore does not stay out of the macro.
3. **No keep-out inside the macro is established.** Nothing in this
   repository marks a region or a layer of the macro where fill is forbidden
   or required: not `spec/`, not `layout/README.md`, and not the LEF
   abstract, which declares routing obstructions on Metal1 to Metal3 and no
   `DENSITY` entry. Read the absence as a gap in what has been shown, not as
   a finding that fill is harmless.
4. **The Liberty views carry no fill effect.** Each of the 27 files under
   `views/liberty/` states in its header that its numbers come from the macro
   netlist at schematic level with nominal devices, a reduced array and no
   wire RC. They represent no parasitics, so none of them is a fill effect
   and none can be cited for a filled macro.
5. **The extracted evidence is fill-free too.** The post-layout records under
   `sim/pex/` extract the committed bitcell (`access-time/`, `write-margin/`)
   and the committed macro's bit-line load (`bitline-load/`, issue #851);
   neither layout carries fill.

**Not established:**

1. **The effect of dummy fill on timing and margins.** It has not been
   characterized: no testbench in `sim/` models fill and no extracted
   netlist includes it.
2. **What the foundry requires of fill over an SRAM array or its periphery.**
   Each density rule's text refers to the DRM's dummy-fill guidelines; those
   guidelines are not in this repository and this record does not paraphrase
   them.
3. **What any fill flow other than the PDK's scripts keeps clear.** The areas
   above are the PDK scripts' own keep-outs, not a foundry flow's.

**If fill is ever added to the macro's GDS** (not done here; the declined
option), the file's sha256 changes, and with it the binding of every record
that names that digest: `drc-macro.json`, `extract-macro.json`,
`lvs-macro.json`, `drc-native-macro.json` and `fill-area-macro.json` under
`layout/reports/`, the LEF abstract's report and the route check under
`views/`, and `sim/pex/bitline-load/` (#946, open at `e0cb0aa8`, also moves
T1 items 2, 3, 4 and 11 onto this file). DRC, LVS, the native-deck run and the
T1 evidence are then re-established, and item 1 under "Not established" is
answered before the Liberty views are regenerated.

## What this record does not change

- **`layout/macro/sram_256x32.gds`**, and every report bound to its digest.
- **`layout/reports/drc-native-macro.json`**: still `status: violations`, 8
  violations. Nothing in it is edited, waived or re-run.
- **`views/sram_256x32.lef` and the 27 Liberty views.** No fill effect is
  added, removed or claimed.
- **Every ratified value in `spec/sram.md`.** The spec assigns no density
  responsibility and still does not; the assignment is this record's.
- **The curated-deck reports.** `drc-macro.json`'s `clean` is unchanged and
  still says nothing about density: the curated deck does not model it.
- **`NATIVE_MACRO_RULE_CATEGORIES`** in `layout/reports/generate.sh` (771).
  The eight density rules keep firing, so the count stands.

## References

- #861 (this decision), #849 and PR #866 (the native-deck report and its
  re-check), #946 (the T1 re-base onto the macro), #851 (the bit-line load).
- [`layout/reports/README.md`](../layout/reports/README.md), "The macro against
  the PDK's native DRC deck": how the report is minted and what it does not
  claim.
- The pinned PDK tree: `libs.tech/klayout/tech/drc/rule_decks/density.rb`
  (the eight rules), `drc/generic_layers.rb` (the layers each counts, and
  `top_metal`), `drc/options.rb` (gf180mcuD is `metal_level=5LM`), and
  `libs.tech/klayout/tech/scripts/fill_all.rb`, `fill_comp.rb`,
  `fill_poly2.rb`, `fill_metal.rb` (the keep-outs measured above).
- [`views/README.md`](../views/README.md), "The Liberty timing views": the
  schematic-level basis of every Liberty number.
- [`sim/pex/README.md`](../sim/pex/README.md) and
  [`sim/pex/bitline-load/README.md`](../sim/pex/bitline-load/README.md): the
  post-layout records.
- `CLAUDE.md`: "Spec changes go through `spec/` with a decision record; agents
  do not relax the ratified spec to make results pass", the rule this record
  follows; and 2AMLogic/2am#357, the standing policy under which a builder
  drafts the record as a PR and the operator's PR approval files it in the
  tree.
