# Decision record: the T1 verdict of record grades the assembled macro

**Status**: Decided by the operator on 2026-12-22
([ruling on #858](https://github.com/2AMLogic/gf180-sram/issues/858#issuecomment-7942916031)),
and carried out the same day by #946 (PR #952).
**Changes**: what the tier claim of
[`t1-grant-2026-10-02.md`](t1-grant-2026-10-02.md) covers. No ratified value in
[`sram.md`](sram.md) changes.

## Decision

**The block's T1 verdict grades the layout that ships,
`layout/macro/sram_256x32.gds`.** The verdict is
[`signoff/block-manifest.json`](../signoff/block-manifest.json) and the report
graded from it.

Before this, items 2, 3, 4 and 11 graded the 256 x 32 array core,
`layout/sram_256x32/sram_256x32_array.gds`. Bronze was granted on that array,
before the macro was assembled. The macro is built from two 64 x 64 array halves
and does not contain it, so the verdict covered a layout that was not the one
shipping.

| Item | Evidence on the macro |
|---|---|
| 2. Layout | [`layout/macro/layout.signoff.json`](../layout/macro/layout.signoff.json) |
| 3. DRC clean | [`layout/reports/drc-macro.json`](../layout/reports/drc-macro.json) |
| 4. LVS clean | [`layout/reports/lvs-macro.json`](../layout/reports/lvs-macro.json) |
| 11. Power delivery | [`layout/reports/erc-macro-supply.json`](../layout/reports/erc-macro-supply.json) with `lvs-macro.json` |

The ruling did not change the other seven items. Items 5 to 8 rest on
bitcell-level simulation, which `sram.md` allows where simulating the full array
is impractical.

## Disclosures that go with the tier

The ruling attached two disclosures to the macro claim until #835 and #849
landed. Both have landed, and both disclosures are still true:

1. **The macro LVS treats the bitcells as black boxes**, and its reference hash
   is that of a scratch netlist with a pin-only bitcell, not of the committed
   netlist.
2. **The macro DRC uses klt's curated deck**, which does not model most of the
   PDK's rules.

[`README.md`](../README.md#current-state) gives both with current numbers,
along with the other disclosures that go with the tier.

## Options declined

- **Keep grading the array core and say so next to the tier.** The verdict would
  never cover the block that ships.
- **Keep two manifests, one for the core and one for the macro.** The fleet
  roll-up reads one verdict per block, so it would be unclear which one counts.
- **Re-base as a side effect of #285 or #835.** That would change the scope of a
  tier claim without the person who granted it.

## Not settled by this ruling

**Does the block kind stay `analog` now that the macro has a periphery?**
[`block-kind-decision.md`](block-kind-decision.md) covers the bitcell and array,
and leaves any later periphery open. The periphery drawn since is
transistor-level schematics and generator-scripted layout, with no RTL or
synthesis flow. The manifest's `kind` stays `analog` until the operator amends
that record.

The ruling also left open whether #285, a re-run of the array-core LVS, should
close. The operator
[closed it as superseded](https://github.com/2AMLogic/gf180-sram/issues/285#issuecomment-8016494733)
in a ruling dated 2026-12-23. The array-core layout stays in the repo, and its
reports stay as dated evidence. No T1 item cites either.

The
[original record](https://github.com/2AMLogic/gf180-sram/blob/597c8587c80845f7360b4438f2acb0b580303bd5/spec/t1-verdict-scope-decision.md)
has the evidence as it stood before the re-base.
