# Memories larger than one macro: options on gf180mcu

**Kind**: integration guidance, not a spec change. Updated in place.
**First recorded**: 2026-08-17 (#73). **Last checked**: 2027-01-01.

This repo ships one fixed 1 KB macro, and the largest foundry macro is 0.5 KB.
A larger memory has to be tiled from one of them. This repo has not built,
placed or timed a tiled memory.

## Options

| | Foundry `gf180mcu_fd_ip_sram__sram512x8m8wm1` | This repo's `sram_256x32` | DFFRAM `256 × 32` |
|---|---|---|---|
| Capacity | 0.5 KB | 1 KB | 1 KB |
| Ports | 1RW, 8 bits | 1RW, 32 bits | 1RW1R, 32 bits |
| Size | 431.86 × 484.88 µm | 676.53 × 611.625 µm | not stated |
| Area | 0.2094 mm² | 0.4138 mm² | 2.3154 mm² |
| Area per bit | 51.1 µm² | 50.5 µm² | 282.6 µm² |
| State | Ships in the PDK with Liberty views at 15 corners | Bronze (T1): validated in simulation, no silicon | Experimental |

**Use the foundry macro by default.** At `tt_025C_3v30` its `CLK`-to-`Q` rise
delay is 6.92 to 8.13 ns. The three shallower macros are little faster and take
more area per bit:

| Foundry macro | Size (µm) | Area | Area per bit | `CLK`-to-`Q` rise delay |
|---|---|---|---|---|
| `64×8` | 431.86 × 232.88 | 0.1006 mm² | 196.4 µm² | 6.17 to 7.36 ns |
| `128×8` | 431.86 × 268.88 | 0.1161 mm² | 113.4 µm² | 6.29 to 7.48 ns |
| `256×8` | 431.86 × 340.88 | 0.1472 mm² | 71.9 µm² | 6.50 to 7.71 ns |
| `512×8` | 431.86 × 484.88 | 0.2094 mm² | 51.1 µm² | 6.92 to 8.13 ns |

**Use `sram_256x32` when you need a 32-bit port.** One macro gives you 1 KB behind
that port in 0.41 mm². Four foundry `256×8` macros do the same in 0.59 mm². First
read the limits listed for integrators in the [README](../README.md#current-state):
its Liberty delays may be too short, and it ships without fill.
`gf180-jpeg-codec` uses
[three of them](https://github.com/2AMLogic/gf180-jpeg-codec/blob/main/spec/decision-records/0004-sram-source.md).

**DFFRAM is not ready on this PDK.** It builds memory from standard cells. Its
authors [report](https://github.com/AUCOHL/DFFRAM/blob/78b4cd6ccb1c247713b4bc20a6cc18962142e934/benchmarks/gf180/README.md)
that the routed `256 × 32` passes routing DRC, Magic DRC and cell-level LVS. It
misses setup by 12.8 ns at a 16.5 ns clock (typical, 5 V) and exceeds the antenna
limit by up to 5.7 times. The area above is theirs. Nothing was rebuilt here.

**OpenRAM does not generate gf180mcu SRAM.** Its gf180mcu support is
experimental and covers ROM only
([setup page](https://github.com/VLSIDA/OpenRAM/blob/stable/docs/source/basic_setup.md)).

## Footprint of a tiled memory

| Capacity | Foundry `512×8` | This repo's `sram_256x32` |
|---|---|---|
| 8 KB | 16 macros, 3.35 mm² | 8 macros, 3.31 mm² |
| 16 KB | 32 macros, 6.70 mm² | 16 macros, 6.62 mm² |
| 32 KB | 64 macros, 13.40 mm² | 32 macros, 13.24 mm² |

These are sums of macro footprints, so they are lower bounds. Nobody has
measured the area or delay of the parts that tiling adds:

- **Bank decode.** The high address bits drive one active-low `CEN` per bank.
- **Output mux.** Neither macro can release `Q`: it always drives, and an idle
  bank of `sram_256x32` holds its last read value. Select the bank with the
  registered address of the last read. Do not join the `Q` pins on a shared bus.
- **Routing channels, supply straps and fill** between the macros.

## Non-volatile memory

The open kit has only a bare eFuse cell, with no ROM or OTP macro. Code storage
for a microcontroller is therefore an architecture decision, such as external
flash or a boot ROM someone has to design.

## Sources

Macro sizes are the `SIZE` lines of `views/sram_256x32.lef` and of the foundry
LEFs at the pinned PDK revision (`sim/lib/pdk_pin.txt`). To read the latter:

```bash
source sim/lib/pdk_env.sh
grep SIZE "$GF180_VARIANT_DIR"/libs.ref/gf180mcu_fd_ip_sram/lef/*.lef
```

The foundry delays are the `cell_rise` tables in `lib/*__tt_025C_3v30.lib`, in
the same library.
