# Decision record: area, minimum clock pulse and power are recorded rows with no pass threshold

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy — the operator's PR approval is the ratification act; see
"Ratification mechanism" below)
**Resolves**: #293 ("spec: no area, min-clock-pulse or power rows in spec/sram.md")
**Amends**: `spec/sram.md` § "Characterization" (additive — a new "Recorded
quantities" subsection; no existing row changes)

## Current figures

Update this table when a figure changes. Last checked 2027-01-01. The sections
after it are the original decision. Its table gives the status on 2026-10-29,
so "not yet measured" there describes that date.

| Quantity | Figure | Source |
|---|---|---|
| Bitcell area | 24.08 µm² (4.46 × 5.40 µm) | `layout/bitcell/sram_bitcell_6t.gds` at `c9faa825` |
| Macro area | 0.4138 mm² (676.53 × 611.625 µm), periphery included | `layout/macro/sram_256x32.gds` at `70515821`, and `SIZE` in `views/sram_256x32.lef` |
| Area per bit | 50.5 µm² | The macro area divided by 8,192 bits |
| Minimum clock pulse | `CLK` high 4, 6 or 8 ns and low 4 or 6 ns, depending on the corner. Each holds with the other phase at 10 ns. Applied together at the layout-derived bit-line load, a corner's two minima fail at 9 of 27 corners | [`clock-pulse-bound-decision.md`](clock-pulse-bound-decision.md) gives the widths per corner and the pairs that pass together |
| Energy per access | Write 166.1 to 288.7 pJ and read 159.1 to 282.7 pJ over the 27 corners. At `tt/3.300V/25C`, 214.2 and 212.9 pJ | [`20261222-033529-7051582`](../sim/access-power/records/20261222-033529-7051582.md) |
| Leakage | **Not yet measured for the macro.** One bitcell draws 1.62 nA from `VDD` at the worst corner (`ff/3.630V/125C`) and 0.13 nA at `tt/3.300V/125C` | [`20261106-181600-e891f1c`](../sim/bitcell-leakage/records/20261106-181600-e891f1c.md) |

**Energy** is simulated on the schematic with a reduced array and 20 fF on each
bit line, for one data pattern. It includes charging 20 fF on each `Q` pin. It
is not a power figure for the delivered macro.

**Leakage** leaves out the periphery and the current a cell draws from its bit
lines. At -40 °C, and at 25 °C for `tt` and `ss`, the result is the simulator's
numerical floor (about 10 pA), not device leakage.

The Liberty views carry neither energy nor leakage.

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
