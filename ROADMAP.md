# Roadmap

gf180-sram builds a 1 kB (256 x 32) 1RW SRAM macro on the gf180mcu open PDK to
find out what breaks when `klt` is pointed at a memory array, and to get it fixed
upstream. This repo's flow generates all three deliverables ratified in
[`spec/sram.md`](spec/sram.md). The macro GDS has a clean DRC report and an
LVS match. The LEF abstract passes `klt socket-check`, and the Liberty timing
views cover all 27 ratified corners. All three are on `main`. The README's
maturity ladder has two steps left, a shuttle seat and measured silicon, and
this repo records no plan for either.

**Status as of 2026-12-21, `main` @ `6589349d`**, tracker as read that day.
This file orders the work. The evidence of record lives in the files it links:
[`signoff/`](signoff/README.md), `layout/reports/`, `views/reports/` and the
`sim/` records. [`WORK_PLAN.md`](WORK_PLAN.md) is the machine-generated label
view of the tracker, not direction.

## Where it stands

Against the README's maturity ladder (bitcell question answered → spec ratified →
bitcell characterized → array assembled → DRC/LVS-clean → abstract and Liberty
views → shuttle seat → measured silicon):

| Step | State | Evidence |
|---|---|---|
| Bitcell question, spec | Done | `spec/bitcell-decision.md`, `spec/sram.md` |
| Bitcell characterized, 27 corners | Done, overall PASS | `sim/signoff-summary.md` |
| Array assembled, DRC/LVS-clean | Done for the 256 x 32 core and the standalone 64 x 128 array | `layout/reports/drc-array.json`, `lvs-array.json`, `drc-array-64x128.json`, `lvs-array-64x128.json` (`clean` / `match`) |
| T1 checklist | 11/11 met, graded by `klt signoff` under klt 0.8.0 | `signoff/signoff-report.json`; grant record `spec/t1-grant-2026-10-02.md` |
| Macro interface and periphery architecture | Ratified | `spec/macro-interface-decision.md` (#198), `spec/periphery-architecture.md` (#202) |
| Periphery schematics, layouts and macro top netlist | Done, each block DRC-clean and LVS `match` | `design/netlist/sram_256x32.spice` (#203); row path (#204), column path (#205), `sram_ctrl` and `col_decode` (#246) |
| Macro GDS, DRC and LVS | Done (#201, #247) | `layout/macro/sram_256x32.gds`; `layout/reports/drc-macro.json` (`clean`), `lvs-macro.json` (`match`) |
| LEF abstracts | Done for the macro (#199) and the array core | `views/sram_256x32.lef` (109 pins), `views/sram_256x32_array.lef` (322 pins); both pass `klt socket-check` (`views/reports/`) |
| Liberty timing views | Done (#200) | `views/liberty/sram_256x32__<corner>.lib`, 27 of 27 ratified corners (`views/reports/sram_256x32.liberty-coverage.json`) |
| Behavioural Verilog model | Done (#468) | `views/sram_256x32.v`, checked by `views/check_model.sh` |
| Shuttle seat, measured silicon | Not started | n/a |

Known soft spots, all disclosed in the repo:

- T1 item 4 (LVS) is graded `met` with `input_verified: null`: the array LVS
  input was a temporary extracted netlist, so no committed file is re-hashed
  (#285). Item 11's compound citation reuses the same report.
- T1 item 7 has no post-layout path for read SNM and hold SNM
  (`sim/pex/README.md`, recorded as structural).
- The macro LVS verdict runs on the committed GDS, with the bitcell kept
  hierarchical on both sides, using released klt 0.10.1 (#835), pinned in
  `layout/macro/klt-version`. The T1 signoff grades the array under klt
  0.8.0 (`layout/README.md`, "The macro").
- The T1 signoff still binds the 256 x 32 array files, not the macro: items 2,
  3, 4 and 11 cite the array GDS or its reports, and the macro instantiates
  two 64 x 64 array halves (`sram_64x64_half`) instead (`layout/README.md`,
  "The macro"). Decided 2026-12-22: the verdict of record is re-based on the
  assembled macro through #946 (`spec/t1-verdict-scope-decision.md`). Until
  that lands, the committed manifest grades the array core.
- The pex write-margin deck-mode parity receipt covers one corner on both legs
  (`sim/deck-parity/20261221-pex-write-margin.md`); the other 26 corners of
  either leg have no deck-path receipt.

Since the last reading (2026-12-08): #247 closed as completed on 2026-12-21,
the macro LVS moved onto the committed GDS with klt's own net anchors (#665,
PR #771), the pex write-margin parity receipt landed (#437, PR #829), and
about seventy refactor and performance issues against the sim, layout and
views tooling closed between 2026-12-14 and 2026-12-21 (#667 to #831).

## Now

The open work verifies and characterizes the delivered macro. Queue state
changes within the hour: twelve of the issues cited in this file were opened
between 15:52 and 16:21 UTC on 2026-12-21. This section therefore names the
work and leaves each item's state to the live tracker:
[open issues](https://github.com/2AMLogic/gf180-sram/issues),
[ready queue](https://github.com/2AMLogic/gf180-sram/issues?q=is%3Aissue+is%3Aopen+label%3Aloom%3Aissue),
[open pull requests](https://github.com/2AMLogic/gf180-sram/pulls).

- **Macro LVS on a released klt** (#835, PR #846). The release 0.10.1
  package has passed both controls: a match on the committed macro GDS and a
  mismatch on the existing 100 nm CLK cut. `layout/macro/lvs.sh` reads the
  release pin, and `layout/reports/lvs-macro.json` records the released build.
  The array core under the 0.8.0 grader pin remains tracked by #285.
- **Native-deck DRC on the assembled macro** (#849). The committed macro DRC
  report used the curated `gf180mcu` deck: 51 rules checked, 97 unmodeled
  (`layout/reports/README.md`). The issue asks for a run of the PDK's native
  deck on `layout/macro/sram_256x32.gds`, as the column path already has.
- **Timing the Liberty views do not carry yet** (#838, #840). The views have
  no `Q` transition tables because the timing record measures no `Q` slew
  (`views/gen_liberty.py`). The `D` bus has a setup constraint for rising
  data and a hold constraint for falling data only; falling-data setup and
  rising-data hold are unmeasured.
- **Graders that can report a pass on incomplete evidence** (#836, #839,
  #841, #842). As filed: the Liberty OpenSTA check does not read the OpenROAD
  exit status, the minimum clock-pulse grader keeps the last of two rows for
  one corner, the shared corner key truncates a fractional temperature onto a
  ratified one, and the macro smoke grader counts returned rows without
  matching them to the 27 requested corners. Each issue reproduces its gap on
  a test double or a modified copy of a committed report; none claims a
  committed result is wrong.
- **Macro smoke record correction** (#843). The record says eight sampled
  words matched at each corner; the issue counts seven in the committed probe
  data and asks for an append-only superseding record.
- **Artifact store for new sim evidence** (#262, PR #264). New run output goes
  to the common artifact store; git keeps a manifest and a Markdown summary
  per run. Manifest-forward only, with no history rewrite. The pull request
  conflicts with `main` and is held; see "Blocked and waiting".

## Next

- **Re-base the T1 verdict of record on the assembled macro** (#946). The
  2026-12-22 operator ruling (`spec/t1-verdict-scope-decision.md`) moves
  items 2, 3, 4 and 11 from the 256 x 32 array core onto
  `layout/macro/sram_256x32.gds` and its reports. Done when the manifest
  grades 11/11 met under the pinned klt with a macro supply ERC cited, and
  `README.md` and `signoff/README.md` state the macro scope with its two
  disclosures. Whether #285 then closes as superseded, and whether the block
  kind stays `analog`, are open (see "Open direction questions").
- **Array LVS bound to a committed input** (#285). Done when `lvs-array.json`
  is `match` under klt 0.8.0 with an input hash equal to a committed file, and
  signoff items 4 and 11 verify that input. The macro LVS took seconds on its
  development revision (PR #771). Tagged klt v0.10.1 includes those changes.
  The route still needs validation on the array if #285 adopts that version.
  [klt release](https://github.com/2AMLogic/klayout-tools/releases/tag/v0.10.1) ·
  [Revision comparison](https://github.com/2AMLogic/klayout-tools/compare/2a47560fb31dd492f0821b326f25a843449c508e...v0.10.1)
- **Macro cell name** (#847). Recorded as `sram_256x32` by the 2026-12-21
  addendum to `spec/macro-interface-decision.md`: the GDS top cell, the LEF
  `MACRO`, the Verilog module and every Liberty `cell (...)`. No prefixed
  alias ships.
- **Far-cell write margin on the centre-fed wordline** (#848). All 27 corners
  at the PDK's high-end Poly2 sheet resistance, the pass criterion in
  `spec/wordline-rc-decision.md`. That record says running it needs separate
  authorization; the existing write-margin PASS used an ideal wordline.

## Later

- **Stretch goals in `spec/sram.md`:** a parameterized generator and a 1RW1R
  port. The spec puts the fixed 1RW macro first, and that macro now has
  LVS-clean GDS, LEF and Liberty; neither stretch goal has an issue.
- **Shuttle seat and measured silicon.** The last two steps of the README's
  ladder. The README says silicon measurements supersede the schematic-level
  characterization report after tape-out. No plan, issue or
  decision record for a seat exists in this repo.

## Blocked and waiting

| Item | Waiting on |
|---|---|
| #285 array LVS freshness | The inline LVS of the 49,152-device array exceeded 60 minutes on one core. Completing it under the required klt 0.8.0 needs a longer run. Using v0.10.1 instead requires approval to change #285's version criterion and a matching LVS report for the array. |
| #262 / PR #264 artifact store | the pull request conflicts with `main` and carries a critical-file hold (`package.json`, `.github/workflows/ci.yml`); it needs its conflicts fixed and a fresh review before the hold can lift (#323) |
| PR #827 Repo Skills bump | approved, held for touching protected files (#323) |
| #837 one renderer for the macro bench deck body | an operator decision: it would reverse the #394 clause that keeps `sim/macro-smoke/smoke.py` unedited |
| #848 far-cell write margin | the separate authorization `spec/wordline-rc-decision.md` requires before that collection runs |

## Not planned

- Competing with or reimplementing OpenRAM or the foundry `gf180mcu_fd_ip_sram`
  macros (README, "Why this block, stated honestly").
- A KB-scale path beyond the single 1 kB instance; options elsewhere are
  recorded in `spec/kb-scale-integration.md`.
- A post-layout read/hold SNM measurement through `klt pex`: recorded as
  structural in `sim/pex/README.md`, not as a tool gap.
- Relaxing the ratified spec to make a result pass (`CLAUDE.md`).

## Open direction questions

1. For #285, should we finish the longer array LVS run under the required
   klt 0.8.0, or should the operator or Curator authorize v0.10.1 so we can
   validate the macro LVS route against the committed array GDS?
2. Does #285 close as superseded once #946 re-bases the T1 verdict of record
   on the macro? The 2026-12-22 ruling (`spec/t1-verdict-scope-decision.md`)
   left it open; until the operator decides, #285 stands as question 1 has it.
3. Does the block kind stay `analog` with a hand-drawn periphery, or is
   `spec/block-kind-decision.md` amended? The same ruling left this open too.
4. With GDS, LEF and Liberty delivered, what is the goal after the macro
   verification and characterization work in "Now": a shuttle seat, one of the
   `spec/sram.md` stretch goals (parameterized generator, 1RW1R), or holding
   the block at T1 as a maintained canary?
5. Should the pex write-margin deck-mode parity receipt be extended from one
   corner to all 27, or is the one-corner receipt sufficient?
