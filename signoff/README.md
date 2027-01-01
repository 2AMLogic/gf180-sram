# signoff/ — the block's graded T1 state

This directory is the **verdict of record** for this block's gap to T1
("sim-validated", the `klt
signoff --manifest` tier-verdict report) — the state
[`spec/t1-checklist-reread-2026-08-22.md`](../spec/t1-checklist-reread-2026-08-22.md)
used to hand-carry. That re-read is retained unchanged as the dated
2026-08-22 audit snapshot it is; from the merge of the manifest onward, the
checklist state lives here and is re-derived, not re-read.

| File | What it is |
|---|---|
| `block-manifest.json` | The block manifest: this block's declared `kind` and, per T1 item, the evidence envelope cited behind it, each pinned to a `content_hash` of the committed artifact it grades. This is the file the fleet roll-up (2AMLogic/2am#956) consumes. |
| `signoff-report.json` | The committed `klt signoff --manifest block-manifest.json --format json` output — the graded per-item `met`/`unmet` table with a `reason` on every `unmet` row. Regenerate with `./signoff/regenerate.sh`. |
| `regenerate.sh` | Refreshes the item-1/8/9/10 wrapper pins and the item-2 regeneration claim (minted from a real run of the macro generator into the scratch dir; the retired array envelope's claim beside it), re-pins every manifest citation from the cited file's own `provenance.input.content_hash` (item 6's yield report records none and stays as it is), and re-grades the manifest with the pinned released klt, overwriting `signoff-report.json`. |
| `klt-version` | The one owner of the `klayout-tools` version pin: a bare version string that every site installing or asserting the grader reads (`git grep -n klt-version` lists them). A bump edits this one line, then re-runs `./signoff/regenerate.sh`. |

One consumer deliberately does not read `klt-version`: the macro LVS
(`layout/macro/lvs.sh`, run by `layout/verify.sh` step 12 and
`layout/reports/generate.sh --macro`) pins a klayout-tools *release* of its own
in `layout/macro/klt-version` (`0.10.1`), because its request needs the native
net anchors and pin declarations of klayout-tools#9145/#9146/#9179/#9194, which
the T1 pin's `0.8.0` does not carry. That pin moved on its own, in issue #835,
and leaves the T1 pin alone; `layout/macro/klt-revision` keeps the commit it
ran on before that release, to reproduce the earlier evidence.
`layout/reports/README.md` "The macro LVS pair" has the details.

A second one is the one-macro routing run (`views/route/run.sh`, issue #855):
it reads the release in `views/route/klt-release`, because the pinned 0.8.0
writes no power grid for a macro and so cannot land one on the macro's supply
straps (`views/route/README.md`, "Tool versions"). That evidence is not a T1
item and no manifest citation grades it.
| *(retired)* `design-evidence-tiers.md` | Formerly a vendored copy of `klayout-tools`' checklist definition, passed via `--tiers-doc` because no released `klt` before 0.6.0 bundled the eleventh item (item 11, "Power delivery (structural)", klayout-tools#2025). Retired by issue #158: the then-pinned `klayout-tools` 0.6.0 wheel (0.7.0, which bundles it too) bundles the eleven-item checklist itself (`t1_item_count: 11`, `build_t1_item_count: 11`), so grading passes no `--tiers-doc`. The report's `source_doc` is now the bundled `docs/design-evidence-tiers.md`, and `source_doc_content_hash` pins the bundled copy's content, so a checklist change inside the grading wheel shows up as report drift. |

CI (the `signoff` job in `.github/workflows/ci.yml`) re-grades the manifest on
every PR and requires byte-identical output to the committed
`signoff-report.json` — so a manifest citation whose underlying artifact has
since changed (layout GDS, reference netlist, PEX report, MC samples
document, characterization report) fails CI instead of silently rotting. The
fix is always the same one-liner: `./signoff/regenerate.sh`, then commit the
refreshed report.

Three pinned inputs are ordinary repo files rather than graded artifacts:
`README.md`, `LICENSE` and `.github/workflows/ci.yml` are content-hash-pinned
by the item-10 wrapper `repo-hygiene.signoff.json`, so editing any of them —
including a comment-only edit to `ci.yml` — moves a pin and needs the same
`./signoff/regenerate.sh` plus a commit of the refreshed pins and report in
the same PR (#459). The warning also lives in `ci.yml`'s own header comment,
where an editor of that file will see it. These three are not the complete
set of pinned ordinary files: the item-1 design wrapper
(`design/design.signoff.json`) and the item-9 testbenches wrapper
(`sim/testbenches.signoff.json`) content-hash-pin their directories' READMEs
too — each carries the same warning in a note at the top of the file it pins
(#461).

## Grader distribution discipline

Regeneration and CI grade with the **released PyPI registry wheel** of the
`klayout-tools` version pinned in `klt-version`, never the `klt` already on
this host. Under the same version string, a `uv tool install git+...`
snapshot or a full-checkout install of the klayout-tools repo can grade
differently. This was observed
live under the previous 0.5.0 pin: an 11-item-era full-repo install under
the name "0.5.0", and the v0.5.0 tag snapshot whose bundled checklist
predated item 11 entirely (filed upstream as klayout-tools#2216). The
released wheel reports the git tag it was built from. For the active pin,
`klt version --format json` reports `package_version: 0.8.0`,
`git_tag: v0.8.0`, `is_release: true` (git commit
`c572046be644e0407f693f2410f3abb799d68a3a`, `grading_ruleset_id`
`sha256:46c446d84423b7399ee1cf957b3d49801ae4f42a0bda53da92f435776cf977c4`;
the report's own `build` block echoes the same identity). `regenerate.sh`
and `scripts/ci/check_signoff_freshness.py` both grade through
`scripts/ci/signoff_grader.py`, which asserts that identity before grading
(one implementation of the release guard and the grading invocation). `klt-version` is the one owner of the version pin: every
site that installs or asserts the grader's version reads it, so a bump edits
that one line, re-runs `./signoff/regenerate.sh` and refreshes the release
identity quoted above.

Re-grade on 0.8.0 (issue #275): the pin moved from 0.7.0 to 0.8.0 and the
record was regenerated with no evidence artifact or manifest edited. **The
verdict changed: 11/11 -> 8/11 met.** Items 1 (Design sources), 9 (Testbenches
shipped) and 10 (Repo hygiene) now grade `unmet` / `wrong_kind`: the 0.8.0
grader no longer accepts the placeholder citations (the native envelopes
issue #126 cited there) for those rows. Items 2-8 and 11 stay `met`, with
citation fields re-rendered. The spec was not relaxed and no citation was
swapped to restore 11/11; choosing evidence of the right kind for items 1, 9
and 10 is tracked as a follow-up issue.

Re-cite on 0.8.0 (issue #277): items 1, 9 and 10 now cite artifact-anchored
`kind: generic` wrappers (`design/design.signoff.json`,
`sim/testbenches.signoff.json`, `repo-hygiene.signoff.json`), each declaring
its `t1_item` and pinning a named file set through `provenance.input.paths`;
`./signoff/regenerate.sh` refreshes those pins. The verdict is back to 11/11
met, tier T1. Item 2 was re-cited by issue #284 (see below).

Re-cite item 2 (issue #284): item 2 now cites `layout/layout.signoff.json`, a
`kind: generic`, `t1_item: 2` envelope binding
`layout/sram_256x32/sram_256x32_array.gds` by path and content hash, with a
`provenance.regeneration` claim (`generator` plus `regenerated_hash`).
`./signoff/regenerate.sh` mints the claim from a real run: it regenerates the
array GDS into its scratch dir and hashes that output, never the committed
file. The report row now carries `artifact_binding.input_verified: true` and a
`regeneration` disclosure with `executed_by_klt: false` (klt echoes the
generator, it does not run it). Item 3 keeps citing `layout/reports/drc-array.json`.

Re-base on the macro (issue #946, 2026-12-22): on the operator's ruling
([`spec/t1-verdict-scope-decision.md`](../spec/t1-verdict-scope-decision.md),
resolving #858) items 2, 3, 4 and 11 now cite the assembled macro,
`layout/macro/sram_256x32.gds`, or reports minted on it -- the layout that
ships -- instead of the 256 x 32 array core. The array-core evidence
(`layout/layout.signoff.json`, `layout/reports/drc-array.json`,
`lvs-array.json`, `erc-array-supply.json`) stays committed as dated
evidence, cited by no item; `regenerate.sh` still mints the array envelope's
claim, so that file stays a true record. **No pin move:** the pinned 0.8.0
grades the two citations that did not exist before -- the item-2 macro
envelope and the item-11 macro supply ERC -- `met` with `input_verified:
true`, as it already graded the macro DRC and LVS reports, and the verdict
is 11/11 met, tier T1. The count did not change; the scope did: what the
four items bind, and the disclosures they carry, are in their rows below.

Re-grade on 0.7.0 (issue #194): the pin moved from 0.6.0 to 0.7.0 and the
record was regenerated with no evidence artifact edited. **No row changed
status or reason**; the verdict stays 11/11 met, tier T1. What did change in
the record: `build` (0.7.0 identity above), `source_doc_content_hash` (the
bundled checklist moved to `sha256:4c67ffc5...` from `sha256:63eeec72...`),
the checklist prose carried in the item 6, 8 and 11 rows' `text`, and two
disclosure fields the 0.7.0 grader newly echoes -- `yield_campaign` on item
6's citation (`sample_size: sufficient`, `negative_control: detected`, no
undersized or undetected measurements) and `power_delivery.supply_unlabelled_islands`
on item 11's (`{}`: the cited ERC supply spec declares no `nets[].roles`, so
the severed-rail question is "not measured", not "zero"). Item 6's blocker
(#160, missing native `yield` extension) is unchanged and out of scope here.

The 0.6.0 wheel bundles the full eleven-item checklist and item 11's
grading rules, so grading no longer passes a vendored `--tiers-doc`
(issue #158). Moving from 0.5.0 to 0.6.0 changed no verdict on items 1-10.
It did add disclosure fields to every citation: `input_verified` (true
when the grader re-hashed the envelope's own input artifact and it
matched) and, on item 3, the DRC `coverage` summary. `input_verified` is
disclosure only and no grading rule reads it. It is `true` on items 2, 3, 6
and 7. It is `null` on items 1, 4 and 10, whose LVS envelopes name a
layout netlist that lived in the mint's scratch directory, on items 5 and
9, whose minted sim envelope names no netlist, and on item 8, a generic
envelope. Item 6's `true` comes from repository-root grading: its yield
report's `samples` path is repo-relative and resolves from the working
directory.

## Block kind: `analog`

The manifest's `kind` is **`analog`** — the ratified decision recorded in
[`spec/block-kind-decision.md`](../spec/block-kind-decision.md) (Decided,
2026-08-19, resolving #19), which grades items 1, 2, 5, 7 and 11 against the
checklist's Analog column. The issue that requested this manifest
tentatively proposed `mixed-signal`; the ratified spec record wins over the
issue's proposal, exactly as that issue asked ("confirm it against the block
rather than taking it from this issue"). Nothing changes if and until a
digital-synthesized periphery is actually designed and that decision record
is amended.

## The verdict, row by row

`klt signoff` renders every T1 item either `met` (a cited, freshly-pinned,
passing check backs it) or `unmet` with a `reason`. Today's committed
verdict is **11/11 met, tier T1** (graded by the released `klt` 0.8.0; see
"Re-grade on 0.8.0", "Re-cite on 0.8.0" and "Re-base on the macro" above).
Since issue #946 it grades the **assembled macro**,
`layout/macro/sram_256x32.gds`: items 2, 3, 4 and 11 bind that GDS or
reports minted on it, not the 256 x 32 array core they bound before. Read
it with its caveats: item 2 is `met` through an artifact-anchored generic envelope (issues #284, #946): the grader checks that the macro GDS re-hashes to the pin and that the regeneration claim equals it; it does not run the generator, and CI does not either. Items 1, 9 and 10 are `met` through
artifact-anchored generic wrappers (issue #277): the grader checks that the
named files re-hash to the pins, not that their content bears on the item, so
the wrapper summaries state only what the files are and what the pins do not
prove. Item 11 became `met` with issue #159 (the `ties[]` re-mint and the
compound ERC + LVS citation, see its row) and cites the macro's own supply
ERC since #946. (Historical: when this
directory was created, a mostly-`unmet` mechanical reading was the expected
and accepted outcome, because the checklist moved on 2026-09-17 and no
hand-read survived that change.)

**What the re-based T1 claim carries.** Wherever the tier is claimed, these
four disclosures go with it (each row has the detail):

1. **The macro LVS keeps the bitcell hierarchical.** The 8,192 bitcells are
   black boxes in the macro compare (`abstracted_cells`); their 49,152
   transistors are compared once, by `layout/reports/lvs-bitcell.json`.
2. **The macro LVS reference hash is a scratch stub's.**
   `environment.reference_sha256` in `lvs-macro.json` hashes a scratch copy
   of `design/netlist/sram_256x32.spice` with `.subckt bitcell_6t` replaced
   by a pin-only stub, not the committed netlist; the report's `_note` says
   so and names the committed netlist's sha256. The layout hash is the
   committed GDS's own.
3. **The macro DRC is the curated deck, with its unmodeled rules
   disclosed** (744 in the committed report, against 51 checked), and the
   PDK's native deck on the same bytes reports 8 density findings, disclosed
   beside the curated `clean` (item 3's row).
4. **The grader pin is not every mint's klt.** The T1 pin
   (`signoff/klt-version`) is 0.8.0; the macro LVS was minted by the
   released 0.10.1 and the macro DRC by a development build
   (`0.10.11.dev116`); the macro supply ERC was minted at the pin. The
   pinned release grades all four items `met` with their inputs verified,
   so the pin did not move with the re-base.

| Item | Verdict today | Why — and what would change it |
|---|---|---|
| 1 — Design sources | **met** (issue #277) | Cites `design/design.signoff.json`, a `kind: generic`, `t1_item: 1` wrapper whose `provenance.input.paths` pins `design/README.md`, `design/generate_array.py`, the bitcell and 256×32 array schematics, and the netlists derived from them (`design/netlist/bitcell_6t.spice`, `sram_256x32_array.spice`). Not proven by the grader or CI: that the netlists were regenerated from the schematics -- `design/README.md` documents the commands and a hand-verified freshness check; CI does not re-run xschem. |
| 2 — Layout | **met** (issues #284, #946) | Cites `layout/macro/layout.signoff.json`, a `kind: generic`, `t1_item: 2` envelope whose `provenance.input` pins `layout/macro/sram_256x32.gds` -- the assembled macro, top cell `sram_256x32`, the layout that ships -- and whose `provenance.regeneration` records the generator (`python3 layout/macro/generate.py`) and the hash of a fresh scratch-directory regeneration, minted by `./signoff/regenerate.sh` from the generator's own `-o` output. The grader checks that the stream re-hashes to the pin and that `regenerated_hash` equals it (`stale_artifact` otherwise); it echoes the generator without running it, and CI does not re-run the generator (`./layout/verify.sh` step 1 does). Not proven: DRC/LVS cleanliness (items 3 and 4) or the currency of the block GDS files the generator places. Until #946 this row cited the array core through `layout/layout.signoff.json` (issue #284), the same kind of envelope over `layout/sram_256x32/sram_256x32_array.gds`; that envelope stays committed, its claim still minted. |
| 3 — DRC clean | **met** (re-based #946) | Cites `layout/reports/drc-macro.json` -- `status: clean`, 0 violations, over the committed macro GDS, its `provenance.input.content_hash` pinning that GDS byte-for-byte (`input_verified: true`). **The deck is klt's curated gf180mcu deck, and its holes are part of the claim.** Read from the committed report, not assumed: 51 rules checked on 11 of the deck's 40 layers, 77 rules inapplicable, **744 unmodeled**, 4 approximated. That report was minted 2026-12-22 by a development build (`klt_version: 0.10.11.dev116`, not a release), which enumerates the unmodeled rules at native-deck rule granularity; the 2026-11-14 mint under the pinned 0.8.0 read 63 inapplicable and 97 unmodeled. Either count says the same thing: a curated-deck `clean` is a clean against a deck with disclosed holes. Beside it, the PDK's **native deck** on the same bytes (`layout/reports/drc-native-macro.json`, issue #849) reads `status: violations`, 8 findings, every one a die-level density minimum (`DCF.1b`, `PL.8`, `M1.4` to `M5.4`, `MT.3`) on a macro that carries no fill. A `violations` report is not item-3 evidence, and whether those findings are filled, waived or accepted is #861's decision, not this row's. Until #946 this row cited `drc-array.json` (its reading, unchanged: `layout/reports/README.md` "Item 3"). |
| 4 — LVS clean | **met** (re-based #946) | Cites `layout/reports/lvs-macro.json` -- `status: match`, 0 errors, minted by the released klt 0.10.1 that `layout/macro/klt-version` names (issue #835) over the committed macro GDS: all 4,476 peripheral devices (`W` and `L` compared), 1,863 top-level nets, the 109 pins and the five connections of each of the 8,192 bitcell instances match `design/netlist/sram_256x32.spice`; `provenance.input.content_hash` and `environment.layout_sha256` are the committed GDS's sha256 (`input_verified: true`). Two disclosures ride with the `met`. **The bitcell stays hierarchical:** the 8,192 bitcells are black boxes in this compare (`abstracted_cells`); their 49,152 transistors are compared once, by `layout/reports/lvs-bitcell.json`. **The reference hash is a scratch stub's:** `environment.reference_sha256` hashes a scratch copy of the netlist with `.subckt bitcell_6t` replaced by a pin-only stub, not the committed netlist -- the report's `_note` says so and names the committed netlist's sha256; the layout hash is the committed GDS's own. `klt lvs --check` cannot re-derive the reference side of the committed report for that reason; the compare is reproducible via `layout/reports/generate.sh --macro` and `./layout/verify.sh` step 12, which also runs its cut-wire negative control. Until #946 this row cited `lvs-array.json`, whose own input pin is what issue #285 is blocked on (`layout/reports/README.md` "Item 4" and "Known gap"). |
| 5 — Full corner verification | **met** | Cites `sim/signoff-sim-envelope.json` — the minted `klt sim`-shaped envelope issue #128 asked for, transcribed verbatim from the same five append-only corner records [`sim/signoff-summary.md`](../sim/signoff-summary.md) rolls up: `status: pass` over all 27 corners, per-row worst-case (binding) corner recorded, the manifest pin equal to its `provenance.input.content_hash` (the sha256 of those five record files). It is **a minted envelope, not a live `klt sim` run** — the envelope's own `mint` block discloses this, names its five sources by path and sha256, and states the reason: the sweeps ran under `klt sim` deck mode, which runs each testbench as a whole deck and reports only whether it ran -- `sim/lib/deck_adapter.py` takes the measurements, so no `klt sim` report carries them. A mint is weaker evidence than a first-party report would be; the disclosure cost is paid in `sim/README.md` § "The minted `klt sim` envelope" and in CI check 6, which keeps the envelope byte-identical to `sim/lib/mint_sim_envelope.py`'s output. If a `klt sim` release ever reports these measurements itself, re-run under the verb and retire the mint. |
| 6 — Monte Carlo evidence | **met** | Cites the read-SNM `klt yield` report re-rendered by issue #160 (`sim/read-snm/mc/yield-reports/20260921-124232-cf5e975.relpath.json`, `status: reported` — still no `target_yield`, per `spec/target-yield-decision.md`) from the unchanged samples document, so the manifest's samples `content_hash` pin (`sha256:d4b9192d…`) is unchanged. Its `samples` field is report-relative (`../samples/20260921-124232-cf5e975.json`): the grader (0.6.0+) looks beside the report first, so the samples document is re-located and re-hashed from any working directory, not only the repository root. The `.relpath` re-renders carry identical statistics to the superseded `20260921-124232-cf5e975.json` (which stays, append-only, with its repo-relative `samples` path); the hold-SNM and write-margin campaigns have matching `.relpath` pairs. The report was minted by the issue #128 campaign with the #109-fixed harness. Read SNM is cited as the most binding of the three statistical rows (its worst-case corner holds the smallest margin, 0.215 V vs hold SNM's 0.930 V and write margin's 1.641 V); the manifest's evidence shape holds one citation per item until `klt signoff` accepts compound per-item citations. All three campaigns were re-run with the same seeds, sample counts, negative controls, and corner subsets as their committed 2026-08-17 predecessors — per-instance mismatch draws differ (host ngspice RNG), and the harness-fidelity control pins each campaign to the deterministic 27-corner records exactly (`PINNED (identical)` at every corner, reproducibility preserved by recorded seeds): `sim/read-snm/mc/records/20260921-124232-cf5e975.md`, `sim/hold-snm/mc/records/20260921-124534-cf5e975.md`, `sim/write-margin/mc/records/20260921-124804-cf5e975.md`. The old yield reports stay committed (append-only) with their superseded, still-correct statistics. |
| 7 — Post-layout verification | **met** | Cites `sim/pex/access-time/reports/read-access-time.pex.json` — `klt pex`, `status: pass`, 27/27 corners, read access time schematic-vs-extracted, `provenance.input.content_hash` pinning the committed bitcell GDS byte-for-byte. Item 7 accepts a `klt pex` report and nothing else. Regenerated at report schema 2 by issue #498 (same GDS, same 27/27 verdicts, minor per-corner `extracted_value`/`delta_pct` shift from a `klt 0.2.0` -> `0.8.0` extraction series-R update; schema-1 predecessor archived under `sim/pex/pre-issue-498/`), so the citation now carries a `body_bias` block — `status: biased`, 0 unbiased devices/nets — and the grader verifies and echoes `pex_inputs` sha256 pins for the request, netlist, and DUT references (the fleet leg ran under the released klt 0.9.0 wheel against the 0.9.0 runner image — the runner's version gate refuses the pinned 0.8.0 client; schema-2 shape, byte-identical `extracted-netlist.spice`, and identical `delta[]` values between 0.8.0 and 0.9.0 verified locally at `tt/3.300V/25C`, grading still by the pinned 0.8.0 — see `sim/pex/README.md`'s #498 freshness section). Read/hold SNM have no PEX-compatible path for a structural reason Seevinck's method imposes — fully investigated and disclosed in [`sim/pex/README.md`](../sim/pex/README.md), needing a new isolated-inverter layout deliverable rather than a re-verification. |
| 8 — Characterization report | **met** | Cites `measurements/characterization.signoff.json` — a hand-rolled `kind: generic` envelope (the one item this wrapper is allowed to satisfy) asserting the aggregated [`characterization-report.md`](../measurements/characterization-report.md): per-spec-row values across all 27 corners plus the MC/yield summaries, with the envelope's `provenance.input.content_hash` pinning that report and CI's existing check 5 keeping it byte-identical to `measurements/generate_report.py`'s output. |
| 9 — Testbenches shipped | **met** (issue #277) | Cites `sim/testbenches.signoff.json`, a `kind: generic`, `t1_item: 9` wrapper pinning `sim/README.md` (inventory, pinned PDK revision, cold-start invocation), `sim/lib/pdk_pin.txt`, `sim/lib/deck_adapter.py` (the deck-mode adapter the cold-start section invokes) and the committed ngspice testbenches -- including the nested post-layout `sim/pex/<experiment>/testbench/` family, which `scripts/ci/check_evidence_format.py`'s coverage gate requires to stay pinned at any depth (#392). Not proven: that the testbenches run -- that needs ngspice and the pinned PDK, which CI does not install. |
| 10 — Repo hygiene | **met** (issue #277) | Cites `repo-hygiene.signoff.json`, a `kind: generic`, `t1_item: 10` wrapper pinning the root `README.md` (what the block is, a spec table, a how-to-reproduce index), `LICENSE` (Apache-2.0) and `.github/workflows/ci.yml`. Not proven: that CI is green -- the pins only fix which files were attested. |
| 11 — Power delivery (structural) | **met** (issues #159, #635, #946; `graded_by_build: true`) | Compound citation, a list of two reports, both over the committed macro GDS since #946. (a) `layout/reports/erc-macro-supply.json`: a verbatim `klt erc` 0.8.0 run (`--findings-only --omit-antenna-tables`, at the pin; minted by `layout/reports/generate.sh --macro-erc`) over the macro against `layout/macro/erc-supply-spec.json` -- `erc_status: clean`, `erc_finding_count: 0`. `VDD` and `VSS` each resolve to exactly **one** labelled island (`nets[].matched_islands: 1`; zero `erc.unconnected_net`, zero `erc.supply_short`), and `erc.missing_tie` is computed for all four declared ties with zero findings. `nwell_tie` (Nwell 21/0, tap = Comp 22/0 ∩ Nplus 32/0 ∩ Contact 33/0, net VDD) checks each of the 217 merged N-wells on its own. The VSS substrate class (tap = Comp ∩ Pplus 31/0 ∩ Contact 33/0; gf180mcu draws no p-well) is declared three times, because in this layout the substrate outside the wells is one continuous region and each asserted polygon must hold its own tap: `substrate_tie` (`well_complement_of` Nwell 21/0: everything outside the wells, the periphery included -- on its own it proves only that some tap reaches VSS), `substrate_rows` (128 `well_boxes`, one per row gap of each array half) and `substrate_periphery` (14 periphery substrate pockets with the drawn N-wells cut out, as 241 rectangles; derived from the GDS by `layout/macro/erc_periphery_boxes.py`, whose check `generate.sh --macro-erc` runs before the mint). `erc_coverage` lists all four `erc.missing_tie` identities and `erc.net_connectivity` for VDD/VSS, plus 17,431 `erc.floating_gate` checks, as checked, with `skipped: []`, `inapplicable: []` and `layers_in_stream_without_declaration: []`; `checked_by_well_assertion` names the three substrate ties, whose regions are the spec's assertion (non-degenerate and falsifiable, but asserted, not drawn), and `well_assertion_coverage` discloses, per tie, the share of the drawn Comp its own boxes leave outside them (89.9% for `substrate_periphery`, 56.4% for `substrate_rows`); taken together the two box sets hold every diffusion and every p+ tap outside the N-wells (measured on the committed GDS), and the other 46.9% of the substrate -- the side margins, the strap area, the lower strip of each precharge band, the channels around and below the control block -- is field, covered by `substrate_tie` only. `supply_unlabelled_islands` is `{}` -- not measured: no metal in this macro belongs to one supply outright, so `nets[].roles` is not declared, and since the island count counts *labelled* islands and the macro labels each supply once, a severed supply fragment carrying no label is not seen by it; the LVS report beside it is the complementary evidence. The report's input `content_hash` equals the committed macro GDS (`sha256:ac091fa9...`) and its spec `content_hash` the committed spec; both parts are `input_verified: true`. Negative controls on scratch copies of the GDS (2026-12-22, `layout/README.md` "The macro"): a cut `VDD` strap reports 147 `erc.missing_tie` on `nwell_tie` while the island count still reads 1; a cut `VSS` strap reports 64 on `substrate_rows` and 7 on `substrate_periphery` and none on `substrate_tie`; a bar between the straps reports one `erc.supply_short`; removing `sram_ctrl`'s tap Contact cuts reports 12 on `nwell_tie` and 1 on `substrate_periphery`; leaving its only substrate tap inside an extended N-well makes the box check reject the spec, and with re-derived boxes reports 1 on `substrate_periphery` (with the committed boxes klt alone reads `clean`). (b) `layout/reports/lvs-macro.json` (`status: match`, `VDD`/`VSS` paired in `net_correspondence`, both `pin: true`), pinned as item 4 pins it. Until #946 this row cited `erc-array-supply.json` + `lvs-array.json`; the array reading is unchanged in `layout/reports/README.md` § "Item 11". |

**Item 2: what `met` means here.** Until 2026-10-02 items 1, 2, 9 and 10
were deliberately left uncited. On 2026-10-02 the operator granted bronze (T1)
on the human-audited record ([`spec/t1-grant-2026-10-02.md`](../spec/t1-grant-2026-10-02.md))
and, in issue #126, directed that they be re-cited. Under 0.8.0 the native
placeholder citations stopped grading for items 1, 9 and 10 and were replaced
by artifact-anchored generic wrappers (issue #277); item 2 followed in issue
#284 with `layout/layout.signoff.json`; issue #946 re-cited it on the macro
with `layout/macro/layout.signoff.json`. `met` there means the committed
macro GDS re-hashes to the pin and a regeneration run (minted by
`regenerate.sh`) reproduced it byte-for-byte; the substance beyond that
remains the human audit (`./layout/verify.sh` step 1).
