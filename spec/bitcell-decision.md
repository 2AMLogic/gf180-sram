# Decision to draw a custom 6T bitcell

**Decided 2026-08-05** in #1. The comparison was repeated on 2027-01-01 with
[`gf180mcuD`](pdk-variant-decision.md) at the [pinned revision](../sim/lib/pdk_pin.txt).

## Decision

Draw a custom 6T bitcell and array. The gf180mcu PDK supplies its bitcell
only inside four fixed-size SRAM macros.

## Why

We use this SRAM to find gaps in `klt`. Starting with a single cell tests
array generation, hierarchical LVS of the whole macro and generation of
LEF and Liberty views. Integrating a finished macro skips those steps.

If you just need SRAM on gf180mcu, start with the foundry macros.
[The integration note](kb-scale-integration.md) compares them with this one.

## What the foundry ships

`gf180mcu_fd_ip_sram` (Apache-2.0) holds four macros, 64×8, 128×8, 256×8 and
512×8. Each has GDS, LEF, Liberty, CDL, SPICE, Verilog and Magic views.
`klt pdk macros --pdk gf180mcuD` lists the library.

Each macro has one synchronous read/write port with `A`, `D[7:0]`, `Q[7:0]`,
`CLK`, `CEN`, `GWEN`, `WEN[7:0]`, `VDD` and `VSS`. The [write mask](macro-interface-decision.md)
is active low. Each `WEN[i]` controls one data bit, `D[i]`. The 15 Liberty
corners per macro cover the 1.8 V, 3.3 V and 5 V supply domains.

### Bitcell comparison

| | Foundry `018SRAM_cell1` | This repo's `bitcell_6t` |
|---|---|---|
| Transistors | 5 V | 3.3 V |
| Access, W / L | 0.60 / 0.77 µm | 0.24 / 0.28 µm |
| Pull-down, W / L | 0.95 / 0.60 µm | 0.36 / 0.28 µm |
| Pull-up, W / L | 0.60 / 0.60 µm | 0.22 / 0.28 µm |
| Pitch in the array | 3.00 × 4.50 µm | 4.46 × 5.40 µm |
| Area per bit | 13.5 µm² | 24.1 µm² |

At these pitches [our cell](../layout/README.md#area-measured-against-the-foundrys-own-bitcell)
takes about **1.8 times** the foundry cell's area. This comparison excludes
strap columns. The foundry mirrors adjacent rows so cells can overlap and
uses the [relaxed rules](../layout/reports/sram-rule-survey.md) inside the
PDK's `SramCore` marker. Our cell uses plain translation and generic rules.

### Checking the sizes and pitch

```bash
sram=~/.ciel/gf180mcuD/libs.ref/gf180mcu_fd_ip_sram
sed -n '82,120p' "$sram/cdl/gf180mcu_fd_ip_sram__sram64x8m8wm1.cdl" | cut -c1-72
```

In the 64×8 macro's CDL netlist, `018SRAM_cell1` is empty. Its `N=8` comment
does not count transistors. `018SRAM_cell1_2x` lists the access and pull-down
transistors for two vertically stacked cells. The pull-ups appear higher in
the hierarchy, in `ICV_4`.

The `$T=` offsets show a horizontal step of 3,000 nm in `ICV_3` and a vertical
step of 9,000 nm in `ICV_4`. Two rows per pair give a row pitch of 4,500 nm.

## OpenRAM

OpenRAM's [setup guide](https://github.com/VLSIDA/OpenRAM/blob/stable/docs/source/basic_setup.md#gf180-setup)
lists experimental gf180mcu ROM generation and no support for gf180mcu SRAM.

## Consequence for spec

- A custom array lets us choose the [256 × 32 organization](sram.md).
- Use the foundry Liberty corners and bitcell for comparison. Cite the
  sources and do not copy the cell.
- The first port target is 1RW, like the foundry macros. 1RW1R is a stretch goal.

The [original survey](https://github.com/2AMLogic/gf180-sram/blob/610f1477/spec/bitcell-decision.md)
preserves the August commands and output.
