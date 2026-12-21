# Roadmap

gf180-sram builds a 1 kB (256 x 32) 1RW SRAM macro on the gf180mcu open PDK to
find out what breaks when `klt` is pointed at a memory array, and to get it fixed
upstream.

**Status as of 2026-11-13, `main` @ `caedcec`**, tracker as read that day.
[`WORK_PLAN.md`](WORK_PLAN.md) is the machine-generated label view of the same.
**Deliverable status refreshed 2026-12-08** at `main` @ `59c7c76b`: the rows
and entries marked *landed* below are that day's reading; everything else is
still the November snapshot.

## Where it stands

Against the README's maturity ladder (bitcell question answered → spec ratified →
bitcell characterized → array assembled → DRC/LVS-clean → abstract and Liberty
views → shuttle seat → measured silicon):

| Step | State | Evidence |
|---|---|---|
| Bitcell question, spec | Done | `spec/bitcell-decision.md`, `spec/sram.md` |
| Bitcell characterized, 27 corners | Done, overall PASS | `sim/signoff-summary.md` |
| Array assembled, DRC/LVS-clean | Done for the 256 x 32 core | `layout/reports/drc-array.json`, `lvs-array.json` (`status: match`) |
| T1 checklist | 11/11 met, graded by `klt signoff` under klt 0.8.0 | `signoff/signoff-report.json`; grant record `spec/t1-grant-2026-10-02.md` |
| Macro interface and periphery architecture | Ratified | `spec/macro-interface-decision.md` (#198), `spec/periphery-architecture.md` (#202) |
| Periphery schematics and macro top netlist | Done | `design/netlist/sram_256x32.spice` (#203) |
| Periphery block layouts | Done, each DRC-clean and LVS `match` | row path (#204), column path (#205), `sram_ctrl` and `col_decode` (#246); reports under `layout/reports/` |
| Macro functional smoke | Done, 27 corners, reduced array | `sim/macro-smoke/` (#203, #217) |
| LEF abstract, array-core entry | Done for the array core | `views/sram_256x32_array.lef`, 322 pins all `drawn` |
| Macro GDS | Done, on `main` (#201; landed with PR #334, 2026-11-14) | `layout/macro/sram_256x32.gds`; `layout/reports/drc-macro.json` (`clean`); the macro LVS verdict `layout/reports/lvs-macro.json` (`match`, PR #558, 2026-12-06) |
| Macro LEF abstract | Done, on `main` (#199; landed with PR #560, 2026-12-06) | `views/sram_256x32.lef`, 109 pins, `klt socket-check` pass (`views/reports/sram_256x32.socket-check.json`) |
| Liberty timing views | Done, on `main` (#200; landed with PR #589, 2026-12-07) | `views/liberty/sram_256x32__<corner>.lib`, 27 of 27 ratified corners (`views/reports/sram_256x32.liberty-coverage.json`) |
| Shuttle seat, measured silicon | Not started | n/a |

Known soft spots in the T1 evidence, all disclosed in the repo:

- Item 4 (LVS) is graded `met` with `input_verified: null`: the array LVS input
  was a temporary extracted netlist, so no committed file is re-hashed (#285).
- Item 7 has no post-layout path for read SNM and hold SNM (`sim/pex/README.md`).

Most recent merged work: the standby-leakage bench (#310), report-relative
samples paths in yield reports (#160), `check_macro_pins.py` in CI (#304).

## Now

Nothing in this section is startable: all four items below have landed, the
last three on 2026-11-15 under issues that have since closed. No open issue
carries `loom:issue` as of 2026-12-08; for what is still waiting, see "Blocked
and waiting".

1. **Land the macro GDS, pin check and macro DRC, split from #247's LVS.**
   Landed on `main` 2026-11-14 (PR #334; #201 closed 2026-12-06):
   `layout/macro/sram_256x32.gds`, `layout/macro/check_pins.py` and
   `layout/reports/drc-macro.json` are committed. The macro LVS verdict
   followed on 2026-12-06: `layout/reports/lvs-macro.json` reports
   `status: match` (PR #558).
2. **Commit DRC and LVS reports for the 64 x 128 array.** Landed on `main`
   2026-11-15 (PR #363; #327 closed the same day):
   `layout/reports/drc-array-64x128.json` (`status: clean`) and
   `layout/reports/lvs-array-64x128.json` (`status: match`) are committed with
   provenance, beside `extract-array-64x128.json`, and
   `layout/reports/README.md` lists them. The LVS input is a scratch extract
   of the committed GDS, the gap #285 records for `lvs-array.json`.
3. **Minimum clock pulse bench.** Landed on `main` 2026-11-15 (PR #351; #328
   closed the same day):
   `sim/min-clock-pulse/records/20261115-010427-185a422.md` sweeps `CLK` high
   and low width over the 27 corners (9 pulse variants, 243 corner-runs) and
   states the shortest passing width per corner.
4. **Dynamic power per access.** Landed on `main` 2026-11-15 (PR #350; #329
   closed the same day): `sim/access-power/records/20261115-004604-9b64ab2.md`
   states supply charge and energy per read and per write cycle at 27 corners,
   with the reduced-array limit stated.

## Next

- **Macro LVS verdict** (#247; parent #206 and tracker #201 closed 2026-12-06).
  Landed on `main` 2026-12-06 (PR #558): `layout/reports/lvs-macro.json` is a
  real verdict against `design/netlist/sram_256x32.spice` (`status: match`,
  0 errors), and `layout/README.md` no longer carries the "periphery not
  drawn" scope text. A flat compare still reaches no verdict in about 100
  minutes; the landed verdict keeps the bitcell hierarchical on both sides
  (`layout/macro/lvs.sh`). Since issue #665 (2026-12-15) the compare runs on
  the committed GDS with klt's native net anchors
  (klayout-tools#9145/#9146/#9179/#9194), one extraction a verdict. Since
  issue #835 (2026-12-21) it runs on the released klt `0.10.1` pinned in
  `layout/macro/klt-version`, qualified on both controls first -- not the
  0.8.0 pin; before that release, a development commit (klayout-tools#9927).
  #247 stays open only for the operator's closure decision.
- **Array LVS bound to a committed input** (#285). Done when `lvs-array.json` is
  `match` under klt 0.8.0 with an input hash equal to a committed file, and
  signoff items 4 and 11 cite it. Blocked on run time: inline extraction over
  the 49,152-device array ran past 60 minutes on one core with no result.
- **Macro LEF abstract** (#199). Landed on `main` 2026-12-06 (PR #560):
  `views/sram_256x32.lef` carries the ratified 109 pins and passes
  `klt socket-check` (`views/README.md`).
- **Launcher retirement** (#230). Done at the 2026-11-17 cutover:
  `sim/lib/deck_adapter.py` + `parity_compare.py` are done, the parity
  receipts landed for the full 27-corner deterministic grid
  (`sim/deck-parity/20261115-full-grid.md`) and the full 9-corner MC matrix
  (`sim/deck-parity/20261116-mc-9corner.md`), the environment decision is
  `spec/environment-pin-decision.md`, and `run_corner_sweep.sh` and the
  Monte Carlo pool are removed (`run_mc_campaign.py` reduced to the
  identity library the adapter imports). The pex write-margin by-hand
  workflow's sweep step, which lost its launcher at the cutover, was ported
  to deck mode (#437, PR #442), and its one-corner parity receipt landed
  2026-12-21 (`sim/deck-parity/20261221-pex-write-margin.md`); the other 26
  corners of either leg have no deck-path receipt.
- **Re-qualify reference records under `f6eeac7`** (#272). Landed on `main`
  2026-11-17 (PR #446; #272 closed the same day): the five claims and three
  Monte Carlo families each carry a new record with a **Supersedes** line
  (`sim/*/records/20261117-*.md`, `sim/*/mc/records/20261117-*.md`), and
  `sim/signoff-summary.md` is regenerated from the five claim records.
- **Shared layout-generator helpers** (#252). Landed on `main` 2026-11-23 under
  duplicate #330 (PR #472, `layout/common.py`); #252 was closed 2026-12-06 as
  that duplicate, so the park behind #247 no longer applies.

## Later

- **Liberty timing views** (#200, consumer request #197). Landed on `main`
  2026-12-07 (PR #589): 27 NLDM views under `views/liberty/`, one per
  ratified corner, generated by `views/gen_liberty.py` from the macro
  pin-timing records (`sim/macro-timing/`, #559) and the minimum clock-pulse
  record (#328); see `views/README.md`.
- **Macro and LEF name.** #197 (closed as not planned 2026-12-08) records a
  consumer instantiating a prefixed name that appears nowhere in this tree.
  The LEF shipped as `sram_256x32` (`views/sram_256x32.lef`, #199) with no
  decision record: `spec/macro-interface-decision.md` still says the macro
  cell name is not decided, and no open issue tracks the question.
- **Retire the 256 x 32 array files?** `layout/README.md` leaves them until
  macro assembly; `layout/layout.signoff.json` (T1 item 2) binds the 256 x 32
  GDS, so what does the manifest bind once the macro is the layout of record?
- **Post-re-pin evidence re-read.** #285 records that all evidence is re-read
  once after #272 lands. Question: does that re-read grade the macro or the core?
- **Stretch goals in `spec/sram.md`:** parameterized generator, 1RW1R port.
  Not before the fixed 1RW macro has LVS-clean GDS, LEF and Liberty. Shuttle
  seat and measured silicon follow those; no plan is recorded in this repo.

## Blocked and waiting

| Item | Waiting on |
|---|---|
| #247 macro LVS | operator closure (`loom:operator`): the verdict landed with PR #558 (2026-12-06) and the issue was reopened the same day |
| #285 array LVS freshness | an execution window longer than 60 minutes, or a cheaper extraction route in `klt` |
| #262 / PR #264 artifact store for new evidence | PR is conflicting with `main` and held (`loom:operator`); no Judge verdict because CI did not execute on its head |

## Not planned

- Competing with or reimplementing OpenRAM or the foundry `gf180mcu_fd_ip_sram`
  macros (README, "Why this block, stated honestly").
- A KB-scale path beyond the single 1 kB instance; options elsewhere are
  recorded in `spec/kb-scale-integration.md`.
- A post-layout read/hold SNM measurement through `klt pex`: recorded as
  structural in `sim/pex/README.md`, not as a tool gap.
- Relaxing the ratified spec to make a result pass (`CLAUDE.md`).
