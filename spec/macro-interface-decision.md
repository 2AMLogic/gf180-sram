# Decision record: macro interface details and Liberty corner naming

**Status**: Proposed for ratification via PR approval (2AMLogic/2am#357 standing
policy — the operator's PR approval is the ratification act)
**Resolves**: #198, items 3 and 4 of #197 (consumer request from
`gf180-riscv-soc`)
**Amends**: nothing. `spec/sram.md` § "Ports" ratified the pin *names* and the
foundry pin interface as the comparison point; this record fixes the widths,
polarity, `WEN` semantics, and read latency it left open, and names the
Liberty corners. No ratified item (256 × 32, the 27-corner set, the signoff
thresholds) changes.

## Why this is decided here

`spec/sram.md` § "Ports" lists `A`, `CEN`, `CLK`, `D`, `Q`, `GWEN`, `WEN` "matching
`gf180mcu_fd_ip_sram`" but no widths, polarity, `WEN` semantics, read latency,
or Liberty corner names. This record fixes them for the LEF, the Liberty
views and consumers of the macro.

## Comparison point and how it was read

The comparison point is `gf180mcu_fd_ip_sram__sram256x8m8wm1` (256 × 8, the
nearest foundry depth), under `libs.ref/gf180mcu_fd_ip_sram/` in the
`gf180mcuD` PDK. The foundry SRAM facts and logic-library corners first
read at `open_pdks` `c6d73a3` were unchanged when checked on 2027-01-01 at
the [repository pin](../sim/lib/pdk_pin.txt), `f6eeac7`.

- `verilog/gf180mcu_fd_ip_sram__sram256x8m8wm1.v` — the behavioral model. It
  is the only place polarity, mask semantics, and latency are stated
  operationally; the LEF carries pins only, the Liberty carries timing arcs.
- `lef/...sram256x8m8wm1.lef` — pin names and directions.
- `lib/...sram256x8m8wm1__tt_025C_3v30.lib` — bus types, `when` conditions on
  the `CLK → Q` arc, units (`time_unit : 1ns`).

Foundry facts used below (all from the Verilog model unless stated):

| Fact | Evidence in the model |
|---|---|
| `CEN` active low | `cen_flag = cen_fell & !CEN` |
| `GWEN` low = write, high = read | `write_flag = ... & !GWEN & !(&WEN)`; `read_flag = ... & GWEN` |
| `WEN[i]` active low, one bit per data bit | `we = ~WEN`; `cd4 = D & we`; `cd2 = mem[A] & WEN` — all bitwise on the 8-bit word |
| `A`, `D`, `Q`, `WEN` are all `[7:0]` for an 8-bit, 256-word macro | port declarations; Liberty `A_BUS`/`Q_BUS` `bit_width : 8` |
| Read data appears after the rising edge of `CLK` and is held | `always @(posedge clk_dly) ... qo_reg = mem[marked_a]` (registered `Q`); `Q` is not changed by a write |
| Write and read both sample on the rising edge of `CLK` | setup/hold arcs in the Liberty are all `setup_rising`/`hold_rising` against `CLK` |
| The model is not operational until `CEN` has been seen to fall once | `cen_fell` / "CEN is not reset, memory is not operational" |

## Decisions (256 × 32)

| # | Item | Choice | vs. foundry |
|---|---|---|---|
| 1 | `A` width | `A[7:0]` (256 words) | Follows — `A[7:0]` on `sram256x8m8wm1` as well; depth is what sets it |
| 2 | `D` width | `D[31:0]` | Follows the convention, widened ×4 (foundry word is 8) |
| 3 | `Q` width | `Q[31:0]` | As `D` |
| 4 | `WEN` width / semantics | `WEN[31:0]`, **per-bit** write mask; `WEN[i]` gates `D[i]` → bit `i` of the word | Follows — the foundry `WEN` width equals its word width and is applied bitwise, so the same rule at 32 bits gives `WEN[31:0]` |
| 5 | `CEN` polarity | active low | Follows |
| 6 | `GWEN` polarity | active low write (`GWEN` = 1 is a read) | Follows |
| 7 | `WEN` polarity | active low (`WEN[i]` = 0 writes bit `i`) | Follows |
| 8 | Read latency | **1 `CLK` cycle**: address sampled on a rising edge, `Q` valid after that same edge (clock-to-`Q`), held until the next read | Follows |
| 9 | Bit ordering | `[N-1:0]` descending, `WEN[i]` ↔ `D[i]` ↔ `Q[i]` | Follows (Liberty `downto : true`) |

Pins `VDD` and `VSS` (`INOUT`) are unchanged from `spec/sram.md`.

### Behavior the record fixes

- **Read**: `CEN` = 0, `GWEN` = 1 at a rising `CLK` edge. `Q` takes the word at
  `A` and holds it. `WEN` is ignored.
- **Write**: `CEN` = 0, `GWEN` = 0 at a rising `CLK` edge. Bit `i` of the word
  at `A` takes `D[i]` if `WEN[i]` = 0; bits with `WEN[i]` = 1 are unchanged.
  `WEN` all ones with `GWEN` = 0 is a no-op write.
- **`Q` across writes and idle cycles**: `Q` holds the last read value. A
  write does not drive write-through data onto `Q`. `Q` is undefined before
  the first read.
- **`CEN` at reset**: the foundry model does not operate until it has seen `CEN`
  fall once. This record adopts the same consumer-side requirement
  (hold `CEN` = 1 during reset, then assert) as an interface rule, not a
  measured property; it costs the consumer nothing and avoids promising
  power-up behavior this repo has no evidence for.

### Why per-bit `WEN` and not per-byte

Per-byte (`WEN[3:0]`) is the likelier consumer want for a RISC-V data port,
so this was weighed rather than defaulted. Per-bit was chosen because:

1. It follows the foundry model. `spec/bitcell-decision.md` describes
   `WEN[7:0]` as "per-byte-lane write enable". The foundry word is one
   byte, and the model applies all eight mask bits independently in
   `D & we` and `mem[A] & WEN`.
2. It matches the write mechanism measured. `sim/write-margin/` drives one
   cell's bit-line pair against its wordline; the natural implementation is a
   per-column write driver, whose enable is a per-bit signal. A per-byte mask
   is a gating of eight of those and adds no capability.
3. Per-bit is a strict superset. A consumer that wants byte strobes ties
   `WEN[8k+7:8k]` together outside the macro at zero cost; the reverse
   (recovering per-bit from per-byte) is impossible. The cost of per-bit is 32
   `WEN` pins in place of 4, a pin-count and LEF-pin cost only.

The foundry convention and the write mechanism determine this choice
without a separate operator ruling. If the 28 extra pins prevent
integration, open an issue here. A change to the mask width would need a
new decision record.

**Consequence for evidence.** A masked column on an asserted row sees its
bit lines precharged with the wordline high — a read-like disturb of that cell,
not a write. That condition is covered by read SNM
(`sim/read-snm/`), not by write margin. `sim/write-margin/`'s testbench models
only the written column and does not claim anything about masked columns, so
no existing record is invalidated.

## What has been measured

**Function.** The [macro smoke test](../sim/macro-smoke/records/20261222-033529-7051582.md)
returned all seven expected words at all 27 corners. The five reads
completed in one cycle each, including the read after a masked write.
`Q` held its previous value during the masked write and an idle cycle.
The [testbench](../sim/macro-smoke/bl_load.py) used a reduced array with
the layout-derived bit-line load and a [10 ns high, 10 ns low clock](../sim/macro-smoke/smoke.py).

**Timing.** All 27 [Liberty views](../views/README.md) carry measured
`CLK`-to-`Q` delays and input setup and hold constraints. The
[timing simulations](../sim/macro-timing/README.md) used a 20 fF stand-in
per bit line, below the layout-derived load (#1013). For both `CEN` and
`WEN`, the views lack setup checks on rising inputs and hold checks on
falling inputs (#1015).

**Clock widths.** Each view's `min_pulse_width` tables give a pair of
`CLK` high and low widths that passed together at the layout-derived load.
The [clock and setup/hold decision](clock-pulse-bound-decision.md) explains
which clocks were tested and which constraints apply. The minimum period
is unknown, and the tests do not establish that every wider clock works.

Neither record ratifies a cycle time, `CLK`-to-`Q` delay, setup or hold target.

## Liberty corner names

### Rule

Follow the foundry file-naming convention so a consumer's corner-selection
script treats this macro and `gf180mcu_fd_ip_sram` the same:

```
<macro>__<process>_<temp>_<volt>      e.g.  <macro>__tt_025C_3v30
```

- `<process>`: `ff`, `tt`, `ss`.
- `<temp>`: `n40C`, `025C`, `125C` (foundry zero-padding and `n` for negative).
- `<volt>`: the supply to two decimals with `v` as the decimal point: `2v97`,
  `3v30`, `3v63`.
- Liberty `library(...)` name equals the file stem; `nom_process`,
  `nom_temperature`, `nom_voltage` carry the corner's own values.

The `sim/` corner id (`ff_-40c_2.97v`) is a separate, already-used evidence
label and does not change. The table below maps the two so a Liberty corner
is traceable to its `sim/` record row.

The `<macro>` in this rule is [`sram_256x32`](#macro-cell-name).

### The 27 corners and the logic-library voltage offset

The comparison uses `nom_voltage` from each Liberty file in the
`gf180mcu_fd_sc_mcu7t5v0` and `gf180mcu_fd_sc_mcu9t5v0` libraries.
Both libraries expose the same 15 corners, three rails (1.8 V, 3.3 V, 5 V
domains), and only these five at the 3.3 V domain:

| Logic-library corner | `nom_voltage` |
|---|---|
| `ss_n40C_3v00`, `ss_125C_3v00` | 3.00 V |
| `tt_025C_3v30` | 3.30 V |
| `ff_n40C_3v60`, `ff_125C_3v60` | 3.60 V |

The consumer's report (ss 3.00 V, ff 3.60 V, tt 25 C / 3.30 V) is confirmed,
with the addition that the `ss` and `ff` rows exist at both −40 C and 125 C.
This macro's corner set (`spec/sram.md`, ±10 % about 3.3 V) is **not** the
logic libraries' set: the macro crosses all three process points with all
three voltages, whereas the logic libraries tie each process point to one
voltage. The offset at the matching corners is ±30 mV (`ss` 2.97 vs 3.00 V:
−30 mV; `ff` 3.63 vs 3.60 V: +30 mV; `tt` 0 mV). 5 of the 27 macro corners
have a logic-library partner at the same process and temperature; the other 22
have none and are macro-only evidence. A consumer doing STA with the logic
libraries should pair on the 5, and should not mix a macro corner with a logic
corner of a different process or temperature.

| `sim/` corner id | Liberty corner | V | Logic-library partner (offset) |
|---|---|---|---|
| `ff_-40c_2.97v` | `ff_n40C_2v97` | 2.97 | none |
| `ff_-40c_3.30v` | `ff_n40C_3v30` | 3.30 | none |
| `ff_-40c_3.63v` | `ff_n40C_3v63` | 3.63 | `ff_n40C_3v60` (+30 mV) |
| `ff_25c_2.97v` | `ff_025C_2v97` | 2.97 | none |
| `ff_25c_3.30v` | `ff_025C_3v30` | 3.30 | none |
| `ff_25c_3.63v` | `ff_025C_3v63` | 3.63 | none |
| `ff_125c_2.97v` | `ff_125C_2v97` | 2.97 | none |
| `ff_125c_3.30v` | `ff_125C_3v30` | 3.30 | none |
| `ff_125c_3.63v` | `ff_125C_3v63` | 3.63 | `ff_125C_3v60` (+30 mV) |
| `tt_-40c_2.97v` | `tt_n40C_2v97` | 2.97 | none |
| `tt_-40c_3.30v` | `tt_n40C_3v30` | 3.30 | none |
| `tt_-40c_3.63v` | `tt_n40C_3v63` | 3.63 | none |
| `tt_25c_2.97v` | `tt_025C_2v97` | 2.97 | none |
| `tt_25c_3.30v` | `tt_025C_3v30` | 3.30 | `tt_025C_3v30` (0 mV) |
| `tt_25c_3.63v` | `tt_025C_3v63` | 3.63 | none |
| `tt_125c_2.97v` | `tt_125C_2v97` | 2.97 | none |
| `tt_125c_3.30v` | `tt_125C_3v30` | 3.30 | none |
| `tt_125c_3.63v` | `tt_125C_3v63` | 3.63 | none |
| `ss_-40c_2.97v` | `ss_n40C_2v97` | 2.97 | `ss_n40C_3v00` (−30 mV) |
| `ss_-40c_3.30v` | `ss_n40C_3v30` | 3.30 | none |
| `ss_-40c_3.63v` | `ss_n40C_3v63` | 3.63 | none |
| `ss_25c_2.97v` | `ss_025C_2v97` | 2.97 | none |
| `ss_25c_3.30v` | `ss_025C_3v30` | 3.30 | none |
| `ss_25c_3.63v` | `ss_025C_3v63` | 3.63 | none |
| `ss_125c_2.97v` | `ss_125C_2v97` | 2.97 | `ss_125C_3v00` (−30 mV) |
| `ss_125c_3.30v` | `ss_125C_3v30` | 3.30 | none |
| `ss_125c_3.63v` | `ss_125C_3v63` | 3.63 | none |

Nothing here relaxes the corner set: all 27 stay required for signoff
(`spec/sram.md` § "Signoff definition"). The partner column only tells a
consumer which corners can be paired with logic-library timing.

## Macro cell name

The GDS top cell, LEF `MACRO`, Verilog module and Liberty `cell (...)` all
use **`sram_256x32`** (#847, PR #880, 2026-12-21). The Liberty `library (...)`
name includes the corner, for example `sram_256x32__tt_025C_3v30`.

This repository ships no prefixed alias. Consumers using another name,
such as `gf180_sram_256x32`, map it to `sram_256x32` on their side.
Adopting one consumer's prefix would change the GDS, LEF, Verilog model,
all 27 Liberty files and their reports. Shipping both names would double
the views to generate and verify.

## References

- [SRAM specification](sram.md) — ports and corner set.
- [Bitcell decision](bitcell-decision.md) — foundry pin list. The per-bit
  mask discussion above corrects its "per-byte-lane" description of `WEN`.
- [Write pulse width](write-pulse-width-decision.md) — no independent timing target.
- [Behavioural Verilog model](../views/sram_256x32.v) — implements this interface.
