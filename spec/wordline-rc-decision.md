# Decision record: drive each wordline from the centre

**Status**: Ratified. The operator [ruled for it](https://github.com/2AMLogic/gf180-sram/pull/228#issuecomment-6305444417)
on 2026-10-20 Pacific, set the pass criterion below in the same ruling, and merged PR #228.
**Resolves**: the "Wordline RC gate" of `spec/periphery-architecture.md` (#204)
**Supersedes**: the left-edge row decoder of that record. That is rows 1 and 4 of its
"Decisions" table, its "Floorplan" and "Consequences of 4:1" sections, and the fallback
list of its "Wordline RC gate" section. Each now points here.
**Leaves unchanged**: the 4:1 column mux, the 256 × 32 logical organization, the external
interface, every ratified number in `spec/sram.md` and
`spec/macro-interface-decision.md`, the 2 ns write-pulse floor, and the leaf cells
(`and3`, `and4`, `rowdrv`)

## Decision

Option A of the four considered: keep 4:1, split the 64 × 128 array into two 64-column
halves, and put the row decoder and wordline drivers between them. One `rowdrv` per row
feeds both halves from the centre. The left half is mirrored, so each half's landing-pad
strip faces the decoder. The 32 column slices split 16 + 16, one group under each half.
`layout/macro/` is built this way.

## Why

`spec/periphery-architecture.md` put the decoder on the left edge, on condition that the
far end of the 571 µm Poly2 wordline kept up with the 2 ns write pulse. It does not. A
real `rowdrv` drives each extracted row at `ss_125c_2.97v`
([record](../sim/wordline-rc/records/20261018-124149-8d5a317.md)):

| Row | Far end reaches 50 % | Far end reaches 90 % | Far-end peak on a 2.0 ns pulse | Time above 90 % on a 2.0 ns pulse | The same, Poly2 R x1.5 |
|---|---|---|---|---|---|
| Left-fed, 128 cells (4:1) | 1.57 ns | 3.92 ns | 1.92 V (65 % of VDD) | never | never |
| **A. Centre-fed, two 64-cell halves (4:1)** | 0.69 ns | 1.46 ns | 2.90 V | 0.79 ns | 0.38 ns |
| B. Left-fed, 64 cells (2:1) | 0.57 ns | 1.23 ns | 2.94 V | 1.00 ns | 0.59 ns |

The 90 % crossings are read on a 5.88 ns pulse, the `wl_en` width the control block made
at this corner on 2026-10-18 (`sim/macro-smoke/records/20261018-082301-37ba562.md`). The
128-cell row never reaches 90 % on the 2 ns pulse.

This ranks the three rows on one bench at one corner. It qualifies none of them, and it
does not show that a left-fed macro fails a write: on the 5.88 ns pulse the left-fed far
end stays above 90 % for 2.38 ns. 1.5x is an assumed sensitivity, not a PDK bound.

## Options not taken

- **B. 2:1, 128 rows × 64 columns, left-fed.** It has the most wordline margin. It also
  halves the slice pitch to 8.92 µm, so the sense amp, write driver, mux and flops would
  need redrawing. The decoder becomes 7 → 128 and the bit lines double to 691 µm.
- **C. Left-fed 4:1 with a metal strap.** Strap taps do not fit the bitcell without an
  extra column, and `Metal1` already carries the bit lines. Not simulated: no strapped
  layout exists.
- **D. Left-fed 4:1 as it was.** It leaves the 2 ns floor unmet at the far cell.

## Pass criterion

Operator ruling, 2026-10-20: *the wordline pulse at the far cell must meet
the write-margin requirement at all 27 corners, evaluated with the PDK's high-end Poly2
sheet resistance (15 ohm/sq) rather than the 1.5x factor.*

The write-margin requirement is the one already ratified, not a new number. It is
`spec/sram.md` "Write margin": the write trip voltage that flips the cell within the fixed
2 ns pulse of `spec/write-pulse-width-decision.md`, with positive margin at every corner.
`sim/signoff-summary.md` grades it PASS only if the recorded value is strictly above 0 V.

15 ohm/sq is `resist (allpolynonres)/active 15000` in the PDK's
`libs.tech/magic/gf180mcuD.tech`. The nominal value there, which the extractor uses, is
7300 (7.3 ohm/sq).

Reviewer note, 2026-10-20: the extractor counts the gate stubs in its squares, so the
extracted 21.97 kohm of the 128-cell row is 1.37x a plain 571 × 0.26 µm stripe at
7.3 ohm/sq. The x1.5 case (32.9 kohm) therefore happens to equal that plain stripe at
15 ohm/sq, and a row scaled to 15 ohm/sq is 1.37x a plain stripe at 15 ohm/sq. The
extracted resistors carry no temperature coefficient.

## Later validation matrix

State on 2027-01-01. The numbering is the original proposal's, which the records cite.
Evidence is appended as new records. Existing records are not edited.

| # | Check | State |
|---|---|---|
| 1 | All 27 corners at 15 ohm/sq, on the 2 ns floor and on each corner's own `wl_en` width | Done: [`20261222-102543-e0cb0aa8`](../sim/wordline-rc/records/20261222-102543-e0cb0aa8.md). `farcell.py` staged it. The second pulse runs from 2.46 ns at `ff_-40c_3.63v` to 5.84 ns at `ss_125c_2.97v`. `gen.py` hard-codes 5.88 ns for every corner and was not used |
| 2 | Real predecoder slew and row-driver loading, in place of an ideal pulse into one `rowdrv` | Done at schematic level: [`20270101-060539-30e244e5`](../sim/write-pulse/records/20270101-060539-30e244e5.md). The macro's schematic decoder, which has no wire RC, produces the selected row driver's input waveforms. A `rowdrv` fed by copies of them drives the extracted row at 15 ohm/sq. All 54 rows pass (27 corners × the two clocks offered at each), with at least 1.188 V of low-line headroom. Nominal devices only |
| 3 | Each bench drives the right node and says which | Done: both benches above drive the pad-end node of each half, which is where the driver lands (see "Which node the bench drives") |
| 4 | Write margin at the far cell with the extracted wordline waveform at 15 ohm/sq (the pass criterion) | **PASS at 27 of 27 corners** in the record of row 1. The lowest write trip voltage on the 2 ns pulse is 1.530 V, at `ss_125c_2.97v`. That bench leaves the cell's VSS floating, as the write-margin bench of its day did, so 1.530 V is not a grounded-cell value. It has not been re-run grounded (`sim/README.md`). The bench of row 2 grounds its test cells, but it measures headroom under the delivered pulse, not the trip voltage on the 2 ns pulse |
| 5 | Integrated read and control timing, with wire RC in the `s_en` path | **Not run.** No read simulation of the macro includes the wordline's RC. The read-side figure in the first record adds numbers from three benches at one corner. It is not a simulated read |
| 6 | DRC, LVS, connectivity and abutment of the rearranged layout | Done on the assembled macro: [curated DRC](../layout/reports/drc-macro.json) is clean, and [LVS](../layout/reports/lvs-macro.json) reports `status: match` with 0 errors. The [PDK's own deck](../layout/reports/drc-native-macro.json) reports eight die-level density minimums and no geometry violation. `spec/density-fill-decision.md` leaves density to the chip integrator |

## Which node the bench drives

`klt extract --distributed-rc` puts a net's pin in the middle of its RC ladder (the 129th
of 256 gates), so driving the extracted pin feeds the row from its centre. The first
left-fed run did that and wrongly passed. The benches therefore drive the pad-end node
through the `.ported.spice` copies in `sim/wordline-rc/dut/`. The frozen
`.extracted.spice` files beside them keep the pin as extracted, so a diff of the two shows
the change. For the centre-fed row, the pad end of each half is the shared centre. Any new
record must say which node it drives and which topology that node stands for. klt now
documents the convention (2AMLogic/klayout-tools#3937).

## References

- `spec/periphery-architecture.md`: the "Wordline RC gate" this record resolves.
- `spec/write-pulse-width-decision.md`: the 2 ns floor.
- `sim/wordline-rc/`: the benches, extracted rows, requests and records.
- `sim/write-pulse/`: the delivered-drive bench of row 2.
- `spec/clock-pulse-bound-decision.md`: what the far-cell result does and does not show
  about the write at the offered clocks.
- PR #228 and the git history of this file: the proposal as the operator ratified it,
  with its caveats and the assembly notes for #204 and #206.
