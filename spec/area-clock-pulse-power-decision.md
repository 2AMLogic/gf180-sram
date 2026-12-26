# Decision record: area, minimum clock pulse and power are recorded rows with no pass threshold

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy — the operator's PR approval is the ratification act; see
"Ratification mechanism" below)
**Resolves**: #293 ("spec: no area, min-clock-pulse or power rows in spec/sram.md")
**Amends**: `spec/sram.md` § "Characterization" (additive — a new "Recorded
quantities" subsection; no existing row changes)

## Question

`spec/sram.md` ratifies read SNM, hold SNM, write margin and access time across
27 corners, but carries no row for **area** (macro, per bit, bitcell),
**minimum clock pulse**, or **power** (leakage, dynamic per access). Hold SNM
is the only retention statement. Without a stated form, any such figure that
later appears (LEF/Liberty views, comparisons against `gf180mcu_fd_ip_sram` or
OpenRAM) has no agreed status: a reader cannot tell a target from a
measurement from an omission. The sibling port `sg13g2-sram` raised the same
omission (2AMLogic/sg13g2-sram#74, as reported in #293; that tracker was not
read for this record).

## Answer

**All five quantities are carried in `spec/sram.md` as *recorded, no pass
threshold*.** Each is stated with a source, or explicitly as "not yet
measured". None is a Signoff criterion and no numeric target is ratified.

| Quantity | Form | Status as of `68654da` (2026-10-29) |
|---|---|---|
| Bitcell area | recorded, no pass threshold | 4.46 × 5.40 µm = **24.08 µm²** (`klt stats` bbox of `layout/bitcell/sram_bitcell_6t.gds`; `layout/README.md` § "Area" reports 24.1 µm²) |
| Per-bit area | recorded, no pass threshold | **24.16 µm²/bit**, storage-array core only (143.15 × 1382.4 µm = 197,890.6 µm² over 8192 bits), from the 256 × 32 tiling (`views/sram_256x32_array.lef` / `layout/sram_256x32/`). The floorplanned 64 × 128 array (`layout/sram_64x128/sram_64x128_array.gds`, 571.31 × 345.60 µm, 24.10 µm²/bit) also exists; both are core-only |
| Macro area | recorded, no pass threshold | **not yet measured** for the full 1RW macro. The only LEF, `views/sram_256x32_array.lef` (`SIZE 143.1500 BY 1382.4000`, ≈ 0.198 mm²), is the storage-array core with no periphery (322 core pins — 256 `WL`, 32 `BL`, 32 `BLB`, `VDD`, `VSS` — and no periphery; `views/README.md` § "Scope"), so it is not the macro's area. This repo's macro interface is 109 pins (107 signals + `VDD`/`VSS`; `spec/periphery-architecture.md` § pin placement, `spec/macro-interface-decision.md`) |
| Minimum clock pulse | recorded, no pass threshold | **not yet measured** — shortest `CLK` high/low width at which the macro still completes a correct read/write, per corner. No minimum-pulse testbench exists; the one demonstrated operating point is `CLK` 10 ns high / 10 ns low, passing at 27 corners (`sim/macro-smoke`), which is not a minimum-pulse measurement |
| Power (leakage; dynamic per access) | recorded, no pass threshold | **not yet measured** — per corner. No power testbench exists |

Area figures above are arithmetic on the cited bbox/`SIZE` values (not
re-derived from the GDS by this record). Per-bit area includes no periphery,
so it is a lower bound on any macro-level area/bit.

### Evidence and reasoning

1. **A layout and LEF exist, so array-core area is derivable today; the
   macro's is not.** Quoting the core figure as "the macro area" would
   mislead, since `periphery-architecture.md` places decode, column mux, sense
   amps and write drivers around it. The record therefore separates the three
   area rows and marks macro area unmeasured instead of guessing.
2. **No measured basis exists for a numeric threshold.** There is no
   minimum-pulse or power testbench in `sim/`, and no ratified clock period
   or interface timing (`spec/write-pulse-width-decision.md`). Ratifying a
   number now would invent a target, which CLAUDE.md forbids ("agents do not
   relax the ratified spec" cuts equally against inventing a bar). This is the
   same reasoning as `spec/write-pulse-width-decision.md` and
   `spec/target-yield-decision.md`.
3. **Leaving the omission unrecorded is the defect being fixed.** A stated
   "recorded, no pass threshold" form lets later figures be attached to rows
   with a known status.
4. **Comparison, not targets.** Foundry rows in
   `ratification/market-key/comps/sram.md` (e.g. `sram256x8m8wm1`, 71.9 µm²/bit,
   whole macro incl. periphery) and OpenRAM output (per CLAUDE.md) are
   references to cite. They are not copied in as thresholds, and the
   array-core-only per-bit figure above is not like-for-like with them.

## What this record changes

`spec/sram.md` gains a "Recorded quantities (no pass threshold)" subsection
under "Characterization" listing the five rows above, and a References entry
for this record.

## What this record does not change

- The Signoff definition, the 27-corner set, or any existing row (read SNM,
  hold SNM, write margin, access time) — untouched.
- Any `sim/` evidence; no simulation was run or needed.
- Any numeric area, clock-pulse or power target — none is ratified. A later
  record may ratify one once a measured basis exists.
- The sibling repository.

Out of scope: writing minimum-pulse or power testbenches (to be filed
separately if wanted).

## Ratification mechanism

Per 2AMLogic/2am#357 (2026-08-19 operator ruling), ratification-via-PR is
standing policy for this repository: the operator's approval of the PR is the
ratification act. This record is proposed, and does not claim ratification
itself.

## References

- `spec/sram.md` § "Characterization" — amended additively.
- `spec/write-pulse-width-decision.md`, `spec/target-yield-decision.md` — the
  "recorded, no number" precedent followed here.
- `views/sram_256x32_array.lef`, `layout/bitcell/sram_bitcell_6t.gds`,
  `layout/README.md` § "Area" and § "Tool / PDK versions" — area sources
  (`views/sram_256x32_array.lef` last changed at `2408c71`; `layout/bitcell/sram_bitcell_6t.gds` last changed at `c9faa82`, 2026-08-22; both unchanged through `68654da`, where the figures were read).
- `spec/periphery-architecture.md` — the periphery absent from the LEF core.
- `ratification/market-key/comps/sram.md` — foundry comparison rows.

## Addendum 2026-12-24 — the minimum clock pulse is measured (issue #1006)

The table above carries the minimum clock pulse as "not yet measured", as of
its own date (`68654da`). `sim/min-clock-pulse` has measured it since, on the
current netlist in `records/20261222-123251-f385d44c.md`, and
`spec/clock-pulse-bound-decision.md` states which `CLK` widths that sweep
showed, at its 20 fF bit-line stand-in only; none is a bound at the
layout-derived load. The dated table is left as written. The row's form
does not change: still recorded, no pass threshold, no Signoff criterion.

## Addendum 2026-12-26 — the minimum clock pulse at the layout-derived load (issue #1010)

The addendum above is superseded in reading on one point: the sweep has since
been run at the layout-derived bit-line load too
(`sim/min-clock-pulse/records/20261226-022307-4771ff4c.md`), and no row of its table
moved against the stand-in's. `spec/clock-pulse-bound-decision.md` now offers
each phase's minimum as a bound alone, the other phase at 10 ns, at that load;
the two applied together fail at 9 of 27 corners there
(`sim/clk-pattern/records/20261226-022308-4771ff4c.md`) and are not a bound at those
corners. Both addenda are left as written. The row's form still does not
change: recorded, no pass threshold, no Signoff criterion.
