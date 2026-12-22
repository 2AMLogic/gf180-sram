# Decision record: the T1 verdict of record grades the assembled macro

**Status**: Decided — operator ruling (rjwalters, 2026-12-22, attended
`/fleet:decide` round `20261222-r47`, `r47-o06`, option `a`); filed here per
`CLAUDE.md`'s "spec changes go through `spec/` with a decision record" and
ratified into the tree via PR approval (2AMLogic/2am#357 standing policy)
**Resolves**: #858 (the scope decision). The re-base itself is #946's, not
this record's.
**Re-scopes**: what the tier claim of
[`t1-grant-2026-10-02.md`](t1-grant-2026-10-02.md) covers ("What bronze
does not claim"). No ratified value in `sram.md` changes.
**Checked on**: `main` @ `e0cb0aa8`, 2026-12-22.

## Question

The block's graded T1 state is `signoff/block-manifest.json`, the verdict of
record: one file per block, which the fleet roll-up consumes
([`../signoff/README.md`](../signoff/README.md)). Items 2 (layout), 3 (DRC),
4 (LVS) and 11 (power delivery, structural) of that manifest bind
`layout/sram_256x32/sram_256x32_array.gds` or reports minted on it.

The deliverable is no longer that file. The macro,
`layout/macro/sram_256x32.gds`, is assembled from two `sram_64x64_half`
array halves, and nothing in it instantiates `sram_256x32_array.gds`
(`../layout/README.md`, "Scope: the storage-array core"). The verdict of
record therefore grades a tiling that no shipped view contains, while
`../README.md` states Bronze (T1) for the block.

The grant was scoped to the state of its day: bronze does not claim "a
routed/integrated macro (core array only; no periphery, Liberty absent)"
([`t1-grant-2026-10-02.md`](t1-grant-2026-10-02.md)). The macro, its
periphery and its Liberty views have all landed since. Whether to re-base is
not a Builder's call, because it changes what the tier claim covers; the
operator ruled on it.

## Answer

**Option (a): re-base the verdict of record on the assembled macro, through
one follow-up implementation issue.** From #946 on, the verdict of record
grades the layout that ships. "What each T1 item binds" below names the
layout each of items 2, 3, 4 and 11 is to bind, and "Disclosures" names
what the re-based claim must say with the tier wherever it is first claimed.

Nothing under `signoff/` changes with this record. Until #946 lands, the
committed manifest keeps citing the array core, and the grant of 2026-10-02
keeps its stated core-only scope.

### Declined options

- **(b) Keep the verdict on the array core, and state the core-only scope
  where the tier is first claimed.** No manifest change and no new evidence,
  and the claim stays exactly what was granted. Declined because the verdict
  of record then never covers the block that ships, and #285 keeps spending
  effort on a layout outside the deliverable.
- **(c) Keep two manifests, one for the core and one for the macro.**
  Declined: the fleet roll-up reads one verdict of record per block, so two
  leaves open which one counts and doubles the upkeep.
- **Re-base as a side effect of #285 or #835.** Declined: it would change
  the scope of a tier claim without the grantor.

## What each T1 item binds

The target state #946 implements. The "today" column is the committed
manifest at `e0cb0aa8`.

| Item | Binds today (array core) | Binds after #946 (assembled macro) |
|---|---|---|
| 2 — Layout | `layout/layout.signoff.json`, binding `layout/sram_256x32/sram_256x32_array.gds` | An envelope of the same kind binding `layout/macro/sram_256x32.gds`, with a regeneration claim from `layout/macro/generate.py`. Regeneration is byte-for-byte deterministic (`layout/verify.sh` step 1) |
| 3 — DRC clean | `layout/reports/drc-array.json` | `layout/reports/drc-macro.json`: `status: clean` over the committed macro GDS, curated deck. The native-deck report `layout/reports/drc-native-macro.json` (#849) is disclosed beside it |
| 4 — LVS clean | `layout/reports/lvs-array.json` | `layout/reports/lvs-macro.json`: `status: match` over the committed macro GDS, minted by the released klt 0.10.1 that `layout/macro/klt-version` names (#835) |
| 11 — Power delivery (structural) | `layout/reports/erc-array-supply.json` + `layout/reports/lvs-array.json` | A supply ERC of the macro GDS, cited with `layout/reports/lvs-macro.json` as a compound citation. That ERC is not minted yet |
| 1, 5, 6, 7, 8, 9, 10 | as committed | unchanged. Items 5 to 8 are bitcell-level, which [`sram.md`](sram.md) allows ("a representative column/bitcell testbench where full-array simulation is impractical") |

Two facts #946 inherits:

- **No macro supply ERC exists.** `layout/reports/erc-array-supply.json` is
  the only structural power-delivery evidence, and nothing under
  `layout/macro/` runs `klt erc`. The item-11 grader rules need a checked
  `ties[]` spec; the array's is `layout/sram_256x32/erc-supply-spec.json`.
- **The T1 pin reads the two macro reports.** `signoff/klt-version` names
  0.8.0; `lvs-macro.json` was minted by the 0.10.1 release and
  `drc-macro.json` by a development build. Checked 2026-12-22 at `e0cb0aa8`,
  from the repository root, on an uncommitted copy of the manifest with only
  items 3 and 4 re-pointed at the two macro reports:
  `uvx --from "klayout-tools==0.8.0" klt signoff --manifest <copy>
  --format json` exits 0, tier T1, 11/11 met, items 3 and 4 `met` with
  `input_verified: true` against the committed macro GDS's sha256. The
  0.10.1 release grades the same. So items 3 and 4 need no pin move on
  today's evidence. Items 2 and 11 were not in that run: their macro
  envelopes do not exist yet, and whether the pin reads them is #946's to
  find out.

### Disclosures the re-based claim carries

The ruling qualified both "until #835 and #849 land". Both closed on
2026-12-21. Neither closing changed the fact its disclosure rests on:

1. **The macro LVS keeps the bitcell hierarchical, and its reference hash is
   a scratch stub's.** The 8,192 bitcells are black boxes in the macro
   compare (`abstracted_cells`); their 49,152 transistors are compared once,
   by `layout/reports/lvs-bitcell.json`. `environment.reference_sha256` in
   `lvs-macro.json` hashes a scratch copy of
   `design/netlist/sram_256x32.spice` with `.subckt bitcell_6t` replaced by a
   pin-only stub, not the committed netlist; the report's `_note` says so and
   names the committed netlist's sha256. The layout hash is the committed
   GDS's own. #835 moved the compare onto a released klt and changed neither
   property. A flat compare does not finish: `../layout/README.md`, "How the
   compare is made to finish".
2. **The macro DRC is the curated deck, which leaves most of the PDK's rules
   unmodeled.** The ruling's option text quotes this as "97 unmodeled
   rules": the reading of the 2026-11-14 mint of `drc-macro.json` under klt
   0.8.0 (51 checked, 63 inapplicable, 97 unmodeled). The committed report
   was re-minted on 2026-12-21 and 2026-12-22, with the macro's last two
   regenerations, and now reads `status: clean` having checked 51 rules on 11
   layers, with 77 inapplicable and 744 unmodeled: the build that minted it
   (klt `0.10.11.dev116`, a development build, not a release) enumerates the
   unmodeled rules at native-deck rule granularity and adds 4
   approximated-rule records. `../layout/reports/README.md` still quotes the
   earlier mint. Either count says the same thing: a curated-deck `clean` is
   a clean against a deck with disclosed holes, and the claim says so.
   #849 added the PDK's native deck on the same bytes:
   `drc-native-macro.json` reads `status: violations`, 8 findings, every one
   a die-level density minimum on a macro that carries no fill
   (`../layout/reports/README.md`, "The macro against the PDK's native DRC
   deck"). Whether the macro is filled is #861's decision. A `violations`
   report is not item-3 evidence; the claim discloses it beside the curated
   `clean`.

## What this record does not change

- **Nothing under `signoff/`.** Not `block-manifest.json`, not
  `signoff-report.json`, not any cited report. #946 edits the manifest.
- **Nothing under `layout/`, `views/` or `sim/`.** No report is re-minted
  or edited in place.
- **The grant of 2026-10-02.** Its basis and its disclosed exceptions stand
  as the dated record they are.
- **Any ratified value in `sram.md`.**
- **The array core is not retired.** `layout/sram_256x32/` and the
  array-core LEF stay; `../views/README.md` keeps them for their own reasons.
- **#285 and `spec/block-kind-decision.md`** — see the next section.

## Not settled by this ruling

The question put two more to the operator. The ruling chose option `a` and
answered neither. Both are recorded here as open, for the operator:

1. **Does #285 close as superseded once #946 lands?** #285 exists to make
   the array item-4 citation bind a committed input. It stays open and
   `loom:blocked` until the operator decides.
2. **Does the block kind stay `analog` with a hand-drawn periphery?**
   [`block-kind-decision.md`](block-kind-decision.md) (2026-08-19) scoped
   `analog` to what was ratified that day and did not pre-commit a future
   periphery to a kind. The periphery drawn since is transistor-level
   schematics and generator-scripted layout (`design/netlist/`,
   `layout/periphery/`), with no RTL or synthesis flow in this repo. The
   manifest's `kind` stays as it is until that record is amended.

## References

- [`t1-grant-2026-10-02.md`](t1-grant-2026-10-02.md) — the grant whose
  core-only scope this record re-bases; its "What bronze does not claim"
  points here.
- [`../signoff/README.md`](../signoff/README.md) — the verdict of record,
  its per-item readings, and "Block kind: `analog`".
- [`../layout/README.md`](../layout/README.md) — "The macro" and "Scope:
  the storage-array core".
- [`../layout/reports/README.md`](../layout/reports/README.md) — the macro
  DRC, LVS and native-deck readings.
- #858 — the decision issue: the options, the scratch grade reported there,
  and the operator's ruling.
- #946 — the follow-up implementation issue this ruling calls for.
- #285, #835, #849, #861, #247, #126.
