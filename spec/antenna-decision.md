# Decision record: the macro LEF carries its pins' antenna areas, measured on the GDS

**Status**: Decided -- option 1 of issue #1059's "Decision for the Builder",
which delegated the choice to the Builder. Not an operator ruling. Filed
here per `CLAUDE.md`'s "spec changes go through `spec/` with a decision
record" and ratified into the tree via PR approval.
**Resolves**: #1059
**Changes**: `views/sram_256x32.lef` gains 139 statements on its 107 signal
pins (33 `ANTENNAGATEAREA`, 106 `ANTENNADIFFAREA`); the abstract is produced
in two steps instead of one (`klt lef-abstract`, then
`views/antenna.py`), and `views/check_lef.py` and `views/verify.sh` check the
second. `views/route/` is re-run against the new LEF: its DEF and DRC report
are byte-identical to the run of record before this change. No geometry, no
Liberty view and no ratified value in `spec/sram.md` changes.
**Read at**: `origin/main` @ `17348de0`, 2026-12-26; the macro GDS at sha256
`ac091fa9c7211ec88c437dda35237fb6898ee71948b0f85f221e1a5c4a27c5fe`; the PDK
at the pin, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
(`sim/lib/pdk_pin.txt`); `klt lef-abstract` at 0.10.1 (`views/klt-lef-version`)
and 0.10.13.dev on the host, neither with an antenna option
(2AMLogic/klayout-tools#11330); OpenROAD 26Q3-1510 (`views/route/`).

## Question

A router's antenna check learns the thin-oxide gates a hard macro puts on a
net only from two statements on the macro's pins, `ANTENNAGATEAREA` (the
gate area on the pin's net inside the macro) and `ANTENNADIFFAREA` (the
diffusion area on it, which the rule counts as a discharge path). The
delivered `views/sram_256x32.lef` had neither, because `klt lef-abstract`
writes none: a router placing this macro saw no gate on any of its 107
signal nets, and a net whose metal reaches the macro's `CLK` gate, or the
latch gate behind a `Q` output, was graded on the driving cell's diffusion
alone. The PDK's own antenna deck, which reads the geometry, sees those
gates: issue #1059 reports that on a routed SoC with eight of these macros
it flags 38 nets at ratios 402 to 1333 against a limit of 400 while
OpenROAD reports none (a record in 2AMLogic/gf180-riscv-soc that neither the
curation nor this Builder could read).

Should the macro's LEF carry the antenna areas of its pins, or should the
check be left to the integrator as a geometry-level deck on the merged GDS?

## Answer

**Option 1: the macro LEF carries the antenna areas, derived from the
committed GDS.** `views/antenna.py` measures each pin's net on
`layout/macro/sram_256x32.gds` and adds the statements to the signal pins;
`views/verify.sh` compares the committed LEF with that two-step output byte
for byte, and `views/check_lef.py` holds each statement to a fresh
measurement. What a router reads is then what the deck acts on, and the
router can repair -- a diode, a layer change -- what it can see.

The reasons:

* The macro is a delivered hard macro and its LEF is a ratified deliverable
  (`spec/sram.md`). A view that makes 33 of its nets look gate-less is
  wrong about the macro, not merely incomplete.
* The PDK's own SRAM LEFs and its 9-track cells carry the same two
  statements, in the same form; the macro's follows the precedent rather
  than inventing one.
* klayout-tools#11330 may or may not add the statements to `klt
  lef-abstract`. Until it does, the repo step is small, deterministic and
  checked; when it does, `views/verify.sh` fails on the difference and the
  step is removed (see "When klt writes the statements").
* Option 2, documenting the check as the integrator's, was declined: it
  leaves the router unable to see or repair these nets, and the record
  would have explained a limitation instead of removing one.

### Declined: emitting the macro's internal metal

The metal each of these nets draws inside the macro is **not** stated in the
LEF, so a router's ratio leaves it out and is optimistic by that share.
This record states why and how far (the acceptance criterion of #1059 asks
for one or the other).

* gf180mcu's rule is a side-area rule: `ANT.16_i_ANT.n` is the metal's
  perimeter times its thickness over the gate area plus twice the diffusion
  area (`antenna.rb`'s `antenna_check_gf180mcu`, `mf = 2`), and the tech LEF
  states it as `ANTENNASIDEAREARATIO 400` with `ANTENNAGATEPLUSDIFF 2`. The
  statement that carries metal of that kind is
  `ANTENNAPARTIALMETALSIDEAREA value LAYER layer`, one per layer; the
  issue's example, `ANTENNAPARTIALMETALAREA`, states an area, which this
  rule does not read.
* The OpenROAD this repo routes with (26Q3-1510) reads neither. Its checker
  takes only `ANTENNAGATEAREA` and `ANTENNADIFFAREA` from a macro pin
  (`gateArea` and `diffArea` in its `AntennaChecker.cc`; no `partial` area
  is read there), so a partial-side-area statement would change nothing in
  `views/route/` and could not be exercised by any check this repo runs.
  OpenROAD's current `master` does read `ANTENNAPARTIALMETALSIDEAREA`, by
  layer, and adds it to the side area of the wire attached to the pin.
* Writing a statement because a newer router would use it, with no way to
  show its effect here, would be a claim without a testbench. The numbers an
  integrator needs are below instead, and the deck that accounts for them is
  named.

**The measured share, on the committed GDS** (`views/antenna.py --json`,
side area = perimeter x 0.54 um, the thickness of Metal1 to Metal3 in the
9-track tech LEF):

| Pin(s) | Gate area (um^2) | Diffusion area (um^2) | Metal2 inside | Metal1 inside | Poly2 inside |
|---|---|---|---|---|---|
| `CLK` | 0.420 | 0 | 38.09 um^2, side 118.29 | 7.59 um^2, side 24.17 | 2.10 um^2, side 8.36 |
| `Q[31:0]` | 0.420 | 1.035 | 79.59 um^2, side 246.73 | 1.84 um^2, side 6.80 | 1.92 um^2, side 7.66 |

Against the pin's own gate and diffusion areas alone, the macro's internal
metal is a ratio of 118.29 / 0.42 = 282 at Metal2 and 24.17 / 0.42 = 58 at
Metal1 for `CLK`, and 246.73 / (0.42 + 2 x 1.035) = 99 at Metal2 for `Q`,
before any wire outside the macro. The deck computes over the whole net in
the die -- this metal, the external wire, and every gate and diffusion on
the net -- so its ratio for a `CLK` net is the router's plus
118.29 / (0.42 + 2 x the diffusion area the rest of the net adds): 282 when
the net has no other diffusion, 83 when its driver adds 0.5 um^2 of it.
**The geometry-level deck on the merged GDS stays the integrator's check
for the nets that reach `CLK` and `Q[*]`**; `views/route/README.md` says so,
and a router's zero is not that check.

## What is measured, and how

`views/antenna.py` follows the PDK's antenna deck
(`libs.tech/klayout/tech/drc/rule_decks/antenna.rb`) and its layer classes
(`generic_layers.rb`), so that the number a router reads is the number the
deck's `ANT.16_i_*` rules act on:

* **Net.** What the deck's `connect` calls join: Poly2 to the gate electrode
  and to Contact, Contact to each diffusion class and to the N-tap, the
  N-tap to Nwell, Contact to Metal1 and each metal to the next through its
  via; shapes of one layer that touch are one net. The pin's net is the one
  under the pin's GDS label.
* **Gate area** (`ANTENNAGATEAREA`): the net's thin gate, `nom_gate` = Poly2
  and Comp less Dualgate. The macro draws no Dualgate; a GDS that does is
  refused, as is one drawing the resistor marker, deep N-well or the
  natural-Vt marker, rather than measured through a class this module does
  not model.
* **Diffusion area** (`ANTENNADIFFAREA`): the deck's `darea` -- n+ diffusion
  outside Poly2 and outside Nwell, p+ diffusion outside Poly2 and inside
  Nwell, and Nwell on the net.

Measured on the committed GDS (109 labels; 107 signals and the two
supplies):

| Pins | Count | Gate area (um^2) | Diffusion area (um^2) | What is on the net |
|---|---|---|---|---|
| `CLK` | 1 | 0.420 | -- | one inverter's gates in `sram_ctrl` (p 0.28, n 0.14), reached through Poly2, Contact, Metal1 and Metal2 |
| `Q[31:0]` | 32 | 0.420 | 1.035 | in each `io_slice`, the latch node: the driving inverter's drains (n 0.345, p 0.690) and the other inverter's gates (p 0.28, n 0.14) |
| `A[7:0]`, `CEN`, `GWEN`, `D[31:0]`, `WEN[31:0]` | 74 | -- | 1.035 | the output of the first buffer in the block (n 0.345, p 0.690) |
| `VDD`, `VSS` | 2 | -- | -- | supplies: no statement, as in the PDK's own SRAM LEF |

This reproduces the table of issue #1059, which corrected the original
report's assumption that input pins carry gate area and output pins
diffusion: of the inputs only `CLK` reaches a gate directly, and every `Q`
net carries both. A signal pin with neither area gets no statement, and
`views/check_lef.py` requires exactly the statements the GDS backs: a
missing one, one the GDS does not back, a value off by more than 0.00005
um^2, a `LAYER` qualifier, a second statement and any statement on a supply
pin each fail.

## What the router does with them

Read from OpenROAD 26Q3-1510's `check_antennas` on the committed
`views/route/sram_256x32_wrap.def`, once with the LEF as committed before
this record and once after (`views/route/antenna.tcl`; the run of record's
own antenna count is unchanged at 0):

* **`CLK`.** The net `clknet_1_0__leaf_clk_i`, a clock buffer's output to
  the macro's `CLK`, was not checked before: the router found no gate on it.
  After, the net is checked through `u_sram/CLK`: a partial side ratio of
  35.77 on Metal2 and 0.46 on Metal3 against the limit of 400.
* **`Q`.** The net `q_m[0]`, the macro's `Q[0]` to a flop's `D`, was
  checked before on the flop's gate alone (Metal3 partial side ratio
  154.18); after, the macro's gate and diffusion areas join the denominator
  and the ratio is 7.79.
* **A limit of this router, stated.** OpenROAD reports an antenna violation
  against an `INPUT` pin that carries gate area, and no other; `Q[*]` are
  `OUTPUT`, so the macro's `Q` areas count only on a net that has such a
  gate elsewhere, as the wrapper's do. A `Q` net that drives only a port or
  another macro is still not checked by this router, with or without the
  statements, while the deck checks it. The integrator's deck covers that
  case too.

## What this record does not change

* **The array core's abstract**, `views/sram_256x32_array.lef`. It is a
  core-only view of `WL*`, `BL*` and `BLB*` that no integrator places
  (`views/README.md`, "Scope"), and it stays without antenna statements.
* **The geometry.** The GDS, its DRC and LVS reports, the socket
  descriptors and the Liberty views are untouched; the Liberty cell area,
  read from the LEF's `SIZE`, is the same statement as before.
* **The route.** `views/route/run.sh` was re-run against the new LEF: the
  DEF and the DRC report it wrote are byte-identical to the previous run of
  record, and only the per-run invocation ids, the LEF's sha256 in
  `sram_256x32_wrap.run.json` and this host's wall times differ.
* **Any ratified value** in `spec/sram.md`.

## Not shown

* The SoC record of issue #1059 -- 38 flagged nets, ratios 402 to 1333 -- was
  not re-read; neither the curation nor this Builder could open it, and
  nothing here confirms or reproduces those numbers.
* The deck's ratio on a die that places this macro: no SoC GDS was run. The
  internal-metal ratios above are this macro's share, measured on its own
  GDS, not a die's verdict.
* `ANTENNAPARTIALMETALSIDEAREA` in a router that reads it: not exercised
  here; its effect is read from OpenROAD's `master` source, not measured.

## When klt writes the statements

If klayout-tools#11330 lands, `klt lef-abstract` writes the statements
itself and `views/antenna.py`'s `add_to_lef` refuses a text that already
carries an `ANTENNA` statement. `views/verify.sh` step 3 then fails until
the step is removed: the LEF is regenerated from klt alone and
`views/check_lef.py --controls` still holds every value to the GDS, so the
checker outlives the generator step.
