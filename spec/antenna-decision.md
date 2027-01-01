# Decision record: the macro LEF carries its pins' antenna areas

**Status**: Decided, 2026-12-26, by the Builder of #1059, which delegated the
choice. This is not an operator ruling. Corrected on 2027-01-01.
**Resolves**: #1059
**Leaves unchanged**: every value in `spec/sram.md`

## Decision

`views/sram_256x32.lef` states the gate and diffusion area on each signal pin's
net, measured on the committed GDS. Without them a router cannot see that `CLK`
and `Q[31:0]` reach thin-oxide gates inside the macro. The PDK's own SRAM and
9-track cell LEFs carry the same statements.

| Pins | `ANTENNAGATEAREA` (µm²) | `ANTENNADIFFAREA` (µm²) |
|---|---:|---:|
| `CLK` | 0.42 | none |
| `Q[31:0]` | 0.42 | 1.035 |
| `A`, `CEN`, `GWEN`, `D`, `WEN` (74 pins) | none | 1.035 |
| `VDD`, `VSS` | none | none |

`views/antenna.py` measures the areas and adds them to the LEF that klt writes.
`views/check_lef.py` checks each one against the GDS. klt 0.10.14 and later can
write antenna areas itself with `--antenna`. Whether to switch is #2430.

## What integrators must check

**Run the PDK's antenna deck on the merged GDS. A clean router result is not
enough.** The LEF does not describe the metal inside the macro, and the OpenROAD
release used here (26Q3-1510) ignores that metal even when a LEF states it.

The deck checks each metal layer as it is made, with only the layers below it
connected. The ratio is the net's side area on that layer (perimeter × 0.54 µm)
over its gate area plus twice its diffusion area, and must stay below 400. For
the standard cells' thick gates, diffusion counts 15 times instead of twice. The
macro alone gives:

| Net | Layer | Side area inside (µm²) | Gate (µm²) | Diffusion (µm²) | Ratio, limit 400 |
|---|---|---:|---:|---:|---:|
| `CLK` | Metal2 | 118.29 | 0.42 | 0 | 282 |
| `CLK` | Metal3 | 0 | 0.42 | 0 | 0 |
| `Q`, gate side | Metal2 | 26.78 | 0.42 | 1.035 | 11 |
| `Q`, pin side | Metal2 | 219.94 | none | none | set by the receiving gate |
| `Q`, whole net | Metal3 | 4.27 | 0.42 | 1.035 | 2 |

- **`CLK`**: the macro alone uses 70 % of the limit on Metal2. About 46 µm of
  Metal2 wire outside reaches it, unless Metal2 or a lower layer also connects
  the net to diffusion, such as the clock buffer's output.
- **`Q`**: the pin meets the macro's gate and diffusion only through Metal3.
  Until then its Metal2 is a 219.94 µm² antenna with nothing to discharge it. A
  receiving gate smaller than 0.55 µm² that is wired to the pin in Metal1 and
  Metal2 alone breaks the limit, however short the wire. A larger gate breaks
  it once that wire is long enough. In the 9-track library only the delay cells
  have inputs that small, at 0.396 µm². Go through Metal3 on the way to the
  gate, or add a diode next to it.
- **`CEN`, `A[5]`, `A[7]` and `A[1]`**: these pins also meet their diffusion
  only through Metal3, with 174, 160, 47 and 19 µm² of Metal2 before it. The
  same care applies if the net also feeds a gate: the first two are enough to
  break the limit at a delay cell's input.

The router does not warn about the `Q` case. For one `Q` pin wired in Metal2 to
a delay cell 19 µm away, the PDK's deck reports a violation at a ratio of 608.6.
OpenROAD reports 1.30 and no violation. A second `Q` pin wired through Metal3 to
a second delay cell passes the deck. The test layouts are in #2683.

OpenROAD also checks a net only where an input pin has gate area. It therefore
skips a `Q` net that reaches only a port or another macro's gateless input.

On the committed one-macro route, `views/route/antenna.tcl` reports no
violation. Its results are in `views/route/README.md`.

## Limits

- The table applies the deck's formula and connections to the macro's GDS. The
  deck itself was run on the macro with two test nets, not on a complete die.
- #1059 reports 38 antenna violations on a chip with eight of these macros. That
  result has not been reproduced here.
- The array-only LEF, `views/sram_256x32_array.lef`, has no antenna areas. It is
  not meant to be placed.

[Original record](https://github.com/2AMLogic/gf180-sram/blob/61964b3b1cb8e08535469f49795e17d484f22050/spec/antenna-decision.md),
with the alternatives considered and the measurement method. Its `Q` ratio of 99
and `CLK` Metal1 ratio of 58 are wrong: they count metal that is not yet
connected to the gate when the layer is made.
