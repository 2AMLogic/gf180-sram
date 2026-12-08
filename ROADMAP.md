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
- Reference sim records ran under the previous open_pdks pin; the pin moved to
  `f6eeac7` (#173) and the records have not been re-run under it (#272).

Most recent merged work: the standby-leakage bench (#310), report-relative
samples paths in yield reports (#160), `check_macro_pins.py` in CI (#304).

## Now

No open issue carries `loom:issue` today; every tracked item is blocked or held
(see "Blocked and waiting"). Items 2-4 below are startable and have no issue
yet; item 1 has since landed.

1. **Land the macro GDS, pin check and macro DRC, split from #247's LVS.**
   Landed on `main` 2026-11-14 (PR #334; #201 closed 2026-12-06):
   `layout/macro/sram_256x32.gds`, `layout/macro/check_pins.py` and
   `layout/reports/drc-macro.json` are committed. The macro LVS verdict
   followed on 2026-12-06: `layout/reports/lvs-macro.json` reports
   `status: match` (PR #558).
2. **Commit DRC and LVS reports for the 64 x 128 array.** `layout/verify.sh`
   steps 8 and 9 run them, but `layout/reports/` holds no report for the array
   the macro is actually built on. Done when `drc-array-64x128.json` and
   `lvs-array-64x128.json` exist with provenance and `layout/reports/README.md`
   lists them.
3. **Minimum clock pulse bench.** `spec/area-clock-pulse-power-decision.md`
   records this row as "not yet measured". Done when a `klt sim` request sweeps
   `CLK` high/low width on the macro-smoke netlist over the 27 corners and a
   record under `sim/` states the shortest passing width per corner.
4. **Dynamic power per access.** Same decision record, same status. Done when a
   27-corner `klt sim` record states supply charge per read and per write cycle
   on the macro-smoke netlist, with the reduced-array limit stated.

## Next

- **Macro LVS verdict** (#247, parent #206, tracker #201). Done when
  `layout/reports/lvs-macro.json` is a real verdict against
  `design/netlist/sram_256x32.spice`, and `layout/README.md` drops the
  "periphery not drawn" scope text. Blocked on
  [klayout-tools#5322](https://github.com/2AMLogic/klayout-tools/issues/5322)
  (open): the flat compare of about 53k devices gave no verdict in about 100
  minutes, and the hierarchical route has no working GDS-to-verdict form.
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
  identity library the adapter imports). Residue: the pex write-margin
  by-hand workflow's sweep step lost its launcher and is tracked for a
  deck-mode port (#437).
- **Re-qualify reference records under `f6eeac7`** (#272). Done when each of the
  five claims and three Monte Carlo families has a new record with a
  **Supersedes** line and `sim/signoff-summary.md` is regenerated. After #230.
- **Shared layout-generator helpers** (#252). Parked behind #247.

## Later

- **Liberty timing views** (#200, consumer request #197). Landed on `main`
  2026-12-07 (PR #589): 27 NLDM views under `views/liberty/`, one per
  ratified corner, generated by `views/gen_liberty.py` from the macro
  pin-timing records (`sim/macro-timing/`, #559) and the minimum clock-pulse
  record (#328); see `views/README.md`.
- **Macro and LEF name.** #197 records a consumer instantiating a prefixed
  name that appears nowhere in this tree. Which name ships needs a decision
  record in `spec/` before #199.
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
| #247, #206, #201 macro assembly and LVS | klayout-tools#5322 (open) |
| #285 array LVS freshness | an execution window longer than 60 minutes, or a cheaper extraction route in `klt` |
| #230 launcher retirement | operator authorization for one bounded parity run (`loom:operator`) |
| #272 record re-qualification | #230 |
| #262 / PR #264 artifact store for new evidence | PR is conflicting with `main` and held (`loom:operator`); no Judge verdict because CI did not execute on its head |
| #197 macro-interface consumer request | its LEF and Liberty asks landed with #199 (2026-12-06) and #200 (2026-12-07); the request itself is still open |
| #252 helper consolidation | #247 |

## Not planned

- Competing with or reimplementing OpenRAM or the foundry `gf180mcu_fd_ip_sram`
  macros (README, "Why this block, stated honestly").
- A KB-scale path beyond the single 1 kB instance; options elsewhere are
  recorded in `spec/kb-scale-integration.md`.
- A post-layout read/hold SNM measurement through `klt pex`: recorded as
  structural in `sim/pex/README.md`, not as a tool gap.
- Relaxing the ratified spec to make a result pass (`CLAUDE.md`).
