# spec

Ratified spec and decision records for this block.

- [`bitcell-decision.md`](bitcell-decision.md) — resolves #1: gf180mcu ships
  a foundry 6T bitcell (`018SRAM_cell1`), but only embedded in four
  fixed-depth `gf180mcu_fd_ip_sram` hardened macros, not as a standalone
  primitive. Decides this repo draws a custom bitcell/array rather than
  integrating the hardened macro, with rationale.
- [`sram.md`](sram.md) — resolves #2: ratifies the target macro spec
  (organization, ports, deliverables, characterization) that was left as a
  DRAFT table in `README.md`, building on the bitcell decision above.
- [`corner-count-correction.md`](corner-count-correction.md) — resolves #53:
  corrects `sram.md`'s "Corner set" arithmetic (`3 × 3 × 3` is 27, not 9).
  A label-only correction — the ratified corner set, the Signoff definition,
  and every committed record are unchanged.
- [`kb-scale-integration.md`](kb-scale-integration.md) — resolves #73:
  informational (not a change to the ratified spec). States the PDK's
  fixed-macro ceiling (`512×8` = 0.5 KB, measured from the shipped LEF),
  what this repo's own custom macro does and does not offer above it, and a
  KB-scale integrator's path (tiled foundry macros vs. DFFRAM vs. OpenRAM,
  with area/timing evidence tiers labelled and the mux/bank-select cost
  flagged as unmeasured). Also notes the open kit's lack of dense NVM.
- [`block-kind-decision.md`](block-kind-decision.md) — resolves #19:
  ratifies this block's T1 evidence-tier kind (per
  `klayout-tools/docs/design-evidence-tiers.md`'s "Block kind" requirement)
  as `analog`, scoped to everything currently ratified (the custom
  bitcell/array and the xschem + ngspice PVT characterization approach); does
  not pre-commit any future periphery to a kind. `sram.md` gains a pointer
  to this record; no existing ratified value changes.
- [`statistical-treatment-decision.md`](statistical-treatment-decision.md) —
  resolves #20: ratifies read SNM, hold SNM, and write margin as statistical
  (mismatch-driven) spec rows requiring Monte Carlo evidence per
  klayout-tools' `docs/design-evidence-tiers.md` item 6, combined with —
  never replacing — the ratified 27-corner deterministic matrix. Additive
  only to `sram.md`'s Characterization section. Cites the three Monte Carlo
  / `klt yield` records PR #58 already committed (`sim/read-snm/mc/`,
  `sim/hold-snm/mc/`, `sim/write-margin/mc/`) as satisfying evidence, and
  explicitly defers ratifying a numeric `target_yield` bar as a named
  follow-up.
- [`pdk-variant-decision.md`](pdk-variant-decision.md) — resolves #86: pins
  `gf180mcuD` (not `gf180mcuC`) as the PDK variant this repo cites and
  builds against, per the fleet-wide `gf180-tmds-tx#9` DR-0006 ruling.
  Citation-only correction — with direct evidence (byte-identical SPICE
  models, no Metal4/Metal5 use in this repo's layout, a variant-agnostic
  `klt` curated DRC/LVS deck) that none of this repo's read/write margin,
  access-time, or Monte Carlo yield figures are sensitive to the C-vs-D
  metal-stack delta, so no `sim/` or `layout/` evidence is re-run.
- [`target-yield-decision.md`](target-yield-decision.md) — resolves #90:
  ratifies **no** numeric `target_yield` bar for read SNM, hold SNM, and
  write margin — the sub-question `statistical-treatment-decision.md`
  explicitly deferred. Cpk / sigma-to-spec / the exact Clopper-Pearson
  empirical-yield lower bound (each with its own confidence interval) remain
  the standing requirement instead of a pass/fail number, because the
  existing 200-sample-per-corner campaigns cannot resolve an 8192-bit
  array's per-bit yield to the confidence a numeric bar would imply, and no
  citable external precedent exists to ground one. Additive only to
  `sram.md`'s Characterization section; no `sim/` evidence is re-run.
- [`write-pulse-width-decision.md`](write-pulse-width-decision.md) —
  resolves #7: ratifies that write margin is measured against a fixed,
  stated **2 ns** write-pulse width, with **no** independent macro timing
  target — this repo ratifies no clock period/cycle-time/frequency target
  anywhere else for that phrase to reference. The existing testbench
  (`sim/write-margin/testbench/tb_write_margin.spice`) already trials over
  exactly that 2 ns window, ~23x the worst measured write access time
  (85 ps at `ss_125c_2.97v`), so no re-run of any committed write-margin
  evidence is required. Amends only the write-margin bullet in `sram.md`'s
  Characterization section.
- [`t1-checklist-reread-2026-08-22.md`](t1-checklist-reread-2026-08-22.md) —
  resolves #100: the second T1/bronze checklist re-read (after #13), all ten
  items PASS (three with a disclosed, tracked hole; one with a fully
  investigated structural limitation) — a large swing from #13's 0/10 now
  that design, layout, and sim evidence all exist. Live-re-verifies item 4
  (array-level LVS) against an upstream `klt lvs` fix that landed after this
  repo's evidence was last recorded, and decomposes the still-open holes
  into issues #108–#110 (item 3's hole was already tracked as #103).
  Superseded as the verdict of record by the mechanical `klt signoff`
  manifest in `signoff/` (this hand-read predates the checklist's eleventh
  item and is retained as the dated audit snapshot only) — see
  [`signoff/README.md`](../signoff/README.md).
  Informational only — no ratified spec value changes.
- [`periphery-architecture.md`](periphery-architecture.md) — resolves #202:
  fixes the periphery architecture (4:1 column mux, 64 x 128 physical array,
  predecode + pitch-matched wordline drivers, per-I/O sense amp and write
  driver, self-timed access pulse), the macro floorplan, and the pin
  placement for the #198-ratified 1RW pins, each row cited against the
  foundry `gf180mcu_fd_ip_sram` macro and OpenRAM (which has no gf180mcu SRAM
  periphery). 4:1 is held conditional on an unmeasured far-end wordline RC
  gate, with fallbacks named. No ratified item changes; no timing ratified.
- [`wordline-rc-decision.md`](wordline-rc-decision.md) — resolves the
  "Wordline RC gate" `periphery-architecture.md` assigned to #204: the
  left-fed 128-cell wordline does not meet the drafting agent's G1 criterion at
  `ss_125c_2.97v` (far end reaches 1.92 V of 2.97 V on a 2.0 ns pulse; a write
  on the actual 5.88 ns pulse was not shown to fail), a centre decoder or 2:1
  row meets it on the same bench. Proposed, not ratified: records the centre-fed 4:1 as the
  operator's preferred candidate (2026-10-19), with its cost and its unresolved
  write-waveform margin concern, and a later validation matrix. One corner, a
  Builder-stated criterion, no timing qualified, no ratified value changed.
- [`area-clock-pulse-power-decision.md`](area-clock-pulse-power-decision.md) —
  resolves #293: carries bitcell/per-bit/macro area, minimum clock pulse and
  power as "recorded, no pass threshold" rows. Array-core area is derived from
  the LEF/GDS (24.08 µm² bitcell, 24.16 µm²/bit core, no periphery); macro
  area, minimum pulse and power are "not yet measured". Proposed, not
  ratified; no existing row, corner or Signoff threshold changes.
- [`environment-pin-decision.md`](environment-pin-decision.md) — resolves
  #389: records the operator ruling (2026-11-17) that future sim campaigns,
  deterministic and Monte Carlo, standardize on the pinned `hs a` ngspice
  environment (options `b` unpinned and `c` per-record-family declined). The
  2026-08 deterministic records are unchanged; the 2026-09-21 MC sample-sets
  are kept append-only, annotated unpinned by
  [`sim/deck-parity/20261117-mc-unpinned-environment-annotation.md`](../sim/deck-parity/20261117-mc-unpinned-environment-annotation.md),
  and re-qualified under the pin via #272. Evidence: PR #386's receipt
  `sim/deck-parity/20261116-mc-9corner.md`. No `sim/` evidence is edited.
- [`t1-verdict-scope-decision.md`](t1-verdict-scope-decision.md) —
  resolves #858: records the operator ruling (rjwalters, 2026-12-22,
  `/fleet:decide` round `20261222-r47`, option `a`) that the T1 verdict of
  record (`signoff/block-manifest.json`) is re-based on the assembled macro,
  `layout/macro/sram_256x32.gds`, not the 256 x 32 array core that the
  2026-10-02 grant was scoped to. Names the layout items 2, 3, 4 and 11 are
  to bind and the two disclosures the re-based claim carries: the
  hierarchical-bitcell macro LVS with a scratch-stub reference hash, and the
  curated DRC deck with its unmodeled rules disclosed beside the native
  deck's 8 density findings. The re-base itself is #946's; nothing under
  `signoff/` changes with the record. Whether #285 closes as superseded, and
  whether the block kind stays `analog`, are recorded as open for the
  operator.
- [`density-fill-decision.md`](density-fill-decision.md) —
  resolves #861: records that global density closure belongs to chip
  integration (option `chip-level`), **auto-selected under `--yolo`
  (confidence 85 %) and not an operator ruling** (attended `/fleet:decide`
  round `20261222-r47`), and how to reverse it. The macro ships without fill
  and keeps `layout/reports/drc-native-macro.json` with its eight die-wide
  density violations visible. States the integrator's obligations (close
  density at the die; native-deck density evidence for the completed die
  before tape-out), the fill area available inside the macro footprint per
  layer as a geometric estimate
  ([`layout/reports/fill-area-macro.json`](../layout/reports/fill-area-macro.json),
  measured by `layout/reports/fill_area.py` and bound to the GDS's sha256),
  and the macro's fill restrictions, separating what is established (no fill,
  no blockage, no keep-out; the Liberty views carry no fill effect) from what
  is not (fill's effect on timing and margins; the foundry's requirements).
  No geometry, view, committed report or ratified value changes.
- [`antenna-decision.md`](antenna-decision.md) —
  resolves #1059: decides that the macro's LEF carries its pins' antenna
  areas (`ANTENNAGATEAREA`, `ANTENNADIFFAREA`) rather than leaving the
  check to the integrator as a geometry-level deck. `klt lef-abstract`
  writes neither (klayout-tools#11330), so the abstract is produced in two
  steps — `klt lef-abstract`, then `views/antenna.py`, which measures each
  pin's net on the committed GDS the way the PDK's antenna deck does — and
  `views/verify.sh` and `views/check_lef.py` hold the statements to the GDS
  with negative controls. Records what is measured (a 0.42 um² gate on
  `CLK` and each `Q`, a 1.035 um² diffusion on every signal pin but `CLK`),
  what OpenROAD does with it on the committed route, and what is not
  stated: the metal inside the macro, so a router's ratio is optimistic by
  that share, and the deck on the merged GDS stays the integrator's check
  for the nets that reach `CLK` and `Q[*]`. A Builder's decision under the
  issue's delegation, not an operator ruling. The array core's abstract is
  out of scope and unchanged. No geometry, Liberty view or ratified value
  changes.
- [`clock-pulse-bound-decision.md`](clock-pulse-bound-decision.md) —
  for #1006, amended for #1010 and #1104: states, for the macro as
  delivered, the `CLK` high and low widths shown per corner (the
  `sim/min-clock-pulse` records at the 20 fF stand-in and at the
  layout-derived bit-line load) as a bound **each phase alone, the other at
  10 ns**; the two minimums applied together fail at 9 of 27 corners at the
  layout-derived load (`sim/clk-pattern`), so the pair is not a bound there
  and 8 ns / 6 ns is no one bound for every corner. Since Amendment
  2026-12-29 the Liberty `min_pulse_width` tables carry one pair per corner
  recorded passing with both phases applied, not the per-phase minima at
  those 9 corners; that every wider clock passes is not shown. The
  `wl_en` pulse at the stated pairs is at least 2 ns at every corner. At the
  two offered clocks per corner the far cell is written with at least 1.188 V
  of headroom for nominal devices (`sim/write-pulse`). Under device mismatch
  on the far cell, every measured draw at `ss/2.970V/25C` is written at both
  clocks (200 of 200 and 200 of 200). At `ss/2.970V/125C` and `tt/3.300V/25C`
  partial samples are measured and all of them are written (168 and 184 of
  200 requested at `ss/2.970V/125C`, 40 and 24 of 200 at `tt/3.300V/25C`).
  The draws not yet measured at those two corners are
  OPEN. The cause of the nine failures is not established. States that the Liberty `setup_rising` / `hold_rising` arcs
  are the input timing bound, with the unconstrained polarities and
  measurement limits listed. The timing views are not signoff-usable for the
  four unconstrained polarities. For #1027 it states a demonstrated 20 ns
  clock period at all 27 corners, and why the records support no minimum
  period, so the views state no `min_period`. A `CEN`-high edge on its own, a single altered
  phase between normal cycles and any pair but the four run are each named as
  not shown, as are bit-line series resistance and the stand-in's pairs;
  `sim/clk-pattern/` is the bench that closes the clock-shape items. The
  minimum-pulse row stays *recorded, no pass threshold*; no ratified value
  changes.
