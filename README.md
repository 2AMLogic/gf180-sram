# gf180-sram

An SRAM macro on the [gf180mcu](https://github.com/google/gf180mcu-pdk) open
PDK, built and verified by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools).

## Current state

| | State | Evidence |
|---|---|---|
| Tier | **Bronze (T1, simulation-validated)**, granted by the operator on 2026-10-02. The graded report reads 11/11 items met on the assembled macro | [Grant](spec/t1-grant-2026-10-02.md) · [graded report, item by item](signoff/README.md) |
| Macro layout | `layout/macro/sram_256x32.gds`: curated-deck DRC clean, LVS `match`, supply ERC clean | [DRC](layout/reports/drc-macro.json) · [LVS](layout/reports/lvs-macro.json) · [ERC](layout/reports/erc-macro-supply.json) · [what each rests on](layout/README.md) |
| Bitcell | Read SNM, hold SNM and write margin positive at all 27 corners | [Corner signoff](sim/signoff-summary.md) |
| Views | LEF abstract of the 109-pin macro, 27 Liberty files (one per corner) and a functional Verilog model | [Views and their checks](views/README.md) |

Read the 11/11 with these five disclosures:

- **Read and hold SNM have no post-layout result.** No extraction path exists
  for them ([`sim/pex/README.md`](sim/pex/README.md)). Access time and write
  margin do have one.
- **The macro LVS keeps the bitcell hierarchical.** The 8,192 bitcells are
  black boxes in the macro compare; their 49,152 transistors are compared
  once, by `layout/reports/lvs-bitcell.json`.
- **The macro LVS reference hash is a scratch stub's.** `lvs-macro.json`
  hashes a scratch copy of `design/netlist/sram_256x32.spice` with
  `.subckt bitcell_6t` replaced by a pin-only stub, not the committed
  netlist (the report's `_note` names the committed netlist's sha256). The
  layout hash is the committed GDS's own.
- **The macro DRC is the curated deck, with its unmodeled rules disclosed.**
  `drc-macro.json` is `status: clean` having checked 51 rules, with 744
  unmodeled; the PDK's native deck on the same bytes reports 8 violations,
  all die-level density minimums on a macro that carries no fill (issue
  #861).
- **The grader pin is not every mint's klt.** The T1 pin is `klt` 0.8.0; the
  macro LVS was minted by the released 0.10.1 and the macro DRC by a
  development build. The pinned release grades the four re-based items `met`
  with their inputs verified, so the pin did not move.

The 256 x 32 array core (`layout/sram_256x32/sram_256x32_array.gds`) is an
earlier tiling that the macro does not contain. Its reports stay committed as
dated evidence.

**For an integrator: the macro ships without fill, and global density closure
is yours.** The PDK's own DRC deck reports eight die-wide density minimums on
the macro ([native-deck report](layout/reports/drc-native-macro.json)); they
are kept visible, not waived, and the completed die needs native-deck density
evidence before tape-out. The macro declares no fill blockage, so a
chip-level fill run does not stay out of its footprint unless you make it.
[`spec/density-fill-decision.md`](spec/density-fill-decision.md) states what
that obliges, the fill area available inside the footprint per layer, and
what is and is not known about fill's effect on the macro.

**For an integrator: the demonstrated clock is 10 ns high and 10 ns low (a
20 ns period), passing at all 27 corners** at the layout-derived bit-line load
([record](sim/macro-smoke/records/20261222-033529-7051582.md); the clock is
set by its [testbench](sim/macro-smoke/testbench/tb_macro_write_read_blload.klt.spice)
and [`smoke.py`](sim/macro-smoke/smoke.py)). It is not the minimum period;
none has been established, and the Liberty views state no `min_period`. That
run is a schematic netlist with a reduced array (rows 0, 15 and 41 populated),
one data pattern sequence at two addresses, nominal devices, no bit-line
series resistance, `Q` sampled 9 ns after the edge, inputs changing 6 ns before
it, and 0.1 ns ramps. See the
[decision record](spec/clock-pulse-bound-decision.md#clock-period).

**For an integrator: the Liberty delays may be too short.** `CLK`-to-`Q`, `Q`
transition, setup and hold were simulated with 20 fF on each bit line in place
of the 61 rows the reduced array leaves out. The layout puts
[up to 51.6 fF of wire](sim/pex/bitline-load/README.md) on a bit line, plus
those rows' device junctions. Issue #1013 tracks the re-measurement.

**Built agent-native.** Every specification, decision record, testbench, and
line of documentation here is produced by AI agents working from a ratified
spec and an append-only evidence trail — not human-authored work that agents
merely assisted with. Verification is the product: every claim traces to a
recorded result. Where the agents hit friction with the open-source tooling —
most often [klayout-tools](https://github.com/2AMLogic/klayout-tools) — that
friction is filed as a public issue against the tool itself, so the fix
benefits everyone using gf180mcu, not just this repo.

## Why this block, stated honestly

This is the first **memory macro** in the program. Every sibling canary is a
flat analog or digital block, so array generation, macro-level LVS, abstract
and Liberty view generation, and the bitcell-to-array hierarchy are all tool
surface that has never been exercised here.

That is the reason it exists, and it is worth being plain that this block is
**not** selected for demand. [OpenRAM](https://openram.org) already generates
free SRAM macros for sky130, and gf180mcu itself ships a free, foundry-
hardened SRAM macro (`gf180mcu_fd_ip_sram`) outside of OpenRAM — see
[`spec/bitcell-decision.md`](spec/bitcell-decision.md) for the evidence.
OpenRAM does not currently generate gf180mcu SRAM macros (its gf180mcu
support is experimental ROM generation only). This repo is not trying to
out-compete either of those; it is trying to find out what breaks when the
tools are pointed at a memory array, and to fix it.

Where OpenRAM's output is a useful reference or a useful comparison, use it
and say so. Do not reimplement it.

## Target specification

The target spec is ratified: [`spec/sram.md`](spec/sram.md). It fixes
organization (1 kB, 256 × 32, single instance — a parameterized generator is
a stretch goal), ports (1RW target, 1RW1R stretch), deliverables (GDS, LEF
abstract, Liberty timing — all generated by this repo's own flow), and what
"functional across PVT" means for this macro (read/write/hold margins,
recorded per corner, over a 27-corner process × temperature × voltage set).
The bitcell question behind it is resolved separately in
[`spec/bitcell-decision.md`](spec/bitcell-decision.md): gf180mcu's 6T
bitcell (`018SRAM_cell1`) exists only embedded inside four fixed-depth
foundry-hardened `gf180mcu_fd_ip_sram` macros, not as a standalone, tileable
primitive, so this repo draws a custom bitcell and array rather than
integrating that hardened macro.

Maturity ladder: bitcell question answered → spec ratified → bitcell
characterized → array assembled → DRC/LVS-clean → abstract and Liberty views
generated and checked → shuttle seat → measured silicon. Every step up to the
views is done. **A shuttle seat and measured silicon remain.**

## Macro ceiling, and where this block sits relative to it

gf180mcu's open PDK ships exactly **four** hardened SRAM macros
(`gf180mcu_fd_ip_sram`, see `spec/bitcell-decision.md`), all fixed-depth,
×8-bit only: `64×8`, `128×8`, `256×8`, and `512×8`. The largest single
instance is **`512×8` = 4,096 bits = 512 bytes = 0.5 KB** — that is the PDK's
own macro ceiling, measured directly from its shipped `LEF` (`SIZE` field),
not estimated.

**This repo is not a wrapper or tiler over those four macros, and it is not
a KB-scale replacement for them.** Per `spec/bitcell-decision.md` this repo
draws a **new, custom 6T bitcell and array** from scratch, and its ratified
target (`spec/sram.md`) is a single fixed 256 × 32 (1 kB) instance — built to
exercise array generation, macro-level LVS, and abstract/Liberty
*generation* tooling, not to serve as a general-purpose KB-scale IP product.
A parameterized generator that could grow past 1 kB is only a stretch goal,
not built yet.

An integrator who needs more than ~1 kB (an 8–32 KB MCU-class want, say) has
no path from this repo today. [`spec/kb-scale-integration.md`](spec/kb-scale-integration.md)
records the options that do exist in the wider gf180mcu ecosystem — tiling
the foundry `512×8` macros, DFFRAM (standard-cell RAM, gf180mcu target
configured but not yet signoff-clean), and OpenRAM (no gf180mcu SRAM support
at all) — with measured/derived area and timing figures, evidence tiers
labelled, and the bank-select/mux cost flagged as not yet modeled. It also
notes, in one sentence, that the open kit has no dense NVM macro (an
`efuse_cell` primitive only) — code storage for an MCU-class chip on this
kit is an architecture decision, not a part the PDK provides.

## Spec at a glance

The ratified source is [`spec/sram.md`](spec/sram.md); this table only
summarizes it.

| Item | Target |
|---|---|
| Organization | 1 kB, 256 words × 32 bits, single fixed instance (a parameterized generator is a stretch goal) |
| Ports | 1RW synchronous single port (1RW1R is a stretch goal); pin interface in `spec/macro-interface-decision.md` |
| Deliverables | GDS, LEF abstract, Liberty timing |
| Corner set | 27 corners: process `ff`/`tt`/`ss` × temperature -40/25/125 °C × supply 2.97/3.30/3.63 V |
| Measured per corner | read SNM, hold SNM, write margin, read/write access time |
| Signoff | DRC and LVS clean on the full array, and a recorded, strictly positive read SNM, hold SNM and write margin at all 27 corners |

## Reproducing every result

Each result class has one documented entry point. Prerequisites (ngspice, the
pinned PDK revision, a released `klt`) are stated in the linked section.

| Result | How to reproduce | Documented in |
|---|---|---|
| Schematics and netlists | Macro, periphery and 64 x 128 array: `design/regen_periphery.sh`. Bitcell and 256 x 32 array core: `design/generate_array.py`, then batch netlisting | [`design/README.md`](design/README.md) |
| PVT corner simulations | `sim/lib/deck_adapter.py build` + `klt sim --batch-set` (batch fleet; single-point probes `--backend local`) | [`sim/README.md`](sim/README.md) § "Cold-start invocation" |
| Monte Carlo / yield | `sim/lib/deck_adapter.py mc-build` + `klt sim` + `mc-reduce` | [`sim/README.md`](sim/README.md) § "Running a campaign" |
| Layout, DRC, LVS, extraction | `./layout/verify.sh` (`--quick` for a subset) | [`layout/README.md`](layout/README.md) § "Reproducing and re-checking" |
| Fill-area estimate inside the macro footprint | `uv run --with klayout==0.30.12 python3 layout/reports/fill_area.py --output layout/reports/fill-area-macro.json` (read-only on the committed GDS; no PDK) | [`layout/reports/README.md`](layout/reports/README.md) § "Fill area inside the macro footprint"; [`spec/density-fill-decision.md`](spec/density-fill-decision.md) |
| LEF abstract | `./views/verify.sh` | [`views/README.md`](views/README.md) § "Reproducing and re-checking" |
| Liberty timing views | `python3 views/gen_liberty.py` + `python3 views/check_liberty.py --fresh` (no PDK; CI runs the check as `npm run test:liberty`) | [`views/README.md`](views/README.md) § "Reproducing and re-checking" |
| Behavioural Verilog model for RTL simulation | `./views/check_model.sh` checks the macro pins and runs the self-checking Icarus bench | [`views/README.md`](views/README.md#the-behavioural-verilog-model-sram_256x32v-issue-468) |
| Characterization report | `python3 measurements/generate_report.py > measurements/characterization-report.md` | [`measurements/README.md`](measurements/README.md) |
| Signoff tier verdict | `./signoff/regenerate.sh` | [`signoff/README.md`](signoff/README.md) |

## Repo layout

```
spec/          ratified spec + decision records
design/        bitcell and periphery schematics
sim/           testbenches + PVT corner results (ngspice)
layout/        GDS + DRC/LVS reports (klayout-tools driven)
views/         macro and array-core LEF abstracts, the macro's 27 Liberty
                timing views (liberty/), its behavioural Verilog model, and a
                one-macro place-and-route wrapper check (route/)
measurements/  aggregated characterization report (schematic-level today;
               silicon measurements supersede it after tape-out)
signoff/       block manifest + committed `klt signoff` tier report — the
               graded T1 verdict of record, with the vendored
               checklist definition and its pinning/regeneration docs
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
