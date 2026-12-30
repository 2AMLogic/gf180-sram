# sim/clk-pattern — clock shapes at the stated CLK bound (issue #1006)

The decision record `spec/clock-pulse-bound-decision.md` states a minimum
`CLK` high and low width an integrator may apply. `sim/min-clock-pulse`
measured each width on its own, with the other phase held at 10 ns. This
directory runs the clock shapes that sweep does not cover, on the same
reduced-array macro bench as `sim/macro-smoke` (its `OPS` and
`reduced_array()`, imported through `sim/min-clock-pulse/pulse.py`, at the
20 fF bit-line stand-in or at the layout-derived load): the two widths
applied together, one altered phase between normal cycles, and a runt `CLK`
pulse on a `CEN`-high cycle. Functional pass/fail plus the internal `wl_en`
pulse width (graded on the pair variants against 2 ns, see "Grading"); **no
`CLK` width threshold, no cycle-time claim**, and nothing here edits a ratified
row.

## Variants

| Variant | Clock | Corners | What it shows |
|---|---|---|---|
| `h06_l04` | uniform, `CLK` 6 ns high / 4 ns low | the 20 corners whose stated minimum pair it is | the stated pair applied together |
| `h04_l04` | uniform, 4 ns / 4 ns | the 2 corners (`ff/3.300V/-40C`, `ff/3.630V/-40C`) | as above, both at the sweep's 4 ns floor |
| `h08_l04` | uniform, 8 ns / 4 ns | the 4 corners (`tt/2.970V/125C`, `ss/2.970V/25C`, `ss/3.300V/125C`, `ss/3.630V/125C`) | as above |
| `h08_l06` | uniform, 8 ns / 6 ns | all 27 | the largest of each stated minimum, tested at every corner (at the layout-derived load: 26 PASS, FAIL at `ss/2.970V/125C`, so not an all-corner bound), and the stated pair at `ss/2.970V/125C` |
| `phase` | 10/10 ns, with one altered phase on four cycles | all 27 | one 8 ns high (op 2), one 6 ns low (after op 3), one 100 ns low with the clock stopped low (after op 4) and one 100 ns high (op 6), each between normal cycles |
| `idle` | 10/10 ns, with five `CEN`-high cycles altered | all 27 | a 0.5 ns and a 1 ns high, a 10 ns high after a 1 ns low, no edge at all, and a 3 ns high, each with `CEN` high, between an active read and two active reads |

The stated pairs are the Result table of each load's own min-clock-pulse
record (`pattern.PULSE_RECORDS`: `sim/min-clock-pulse/records/20261222-123251-f385d44c.md`
at the 20 fF stand-in, `sim/min-clock-pulse/records/20261226-022307-4771ff4c.md` at
the layout-derived load; 2 ns grid, 4 ns floor); `sim/lib/test_clk_pattern.py`
re-derives them from those tables, so the membership cannot drift from the
records. A pair variant's request names its corners through `corners.units`;
`h08_l06` is also tested at every corner, so its request carries all 27.

## Bit-line load

`gen-klt` writes the six variants with the 20 fF bit-line stand-in.
`gen-klt --load layout` (issue #1010) writes the four pair variants with the
layout-derived load of `sim/pex/bitline-load/bitline-load.json` instead, as
`tb_clkpat_<tag>_blload.klt.spice` and `requests/clkpat_<tag>_blload.json`:
the same decks `pulse.py gen-klt --load layout` sweeps, under this bench's
clock and probes (pinned by `sim/lib/test_clk_pattern.py`). `phase` and
`idle` are not generated at that load. A body names the load file and its
sha256; bit-line series resistance is not modelled.

In `idle` the five idle cycles keep the inputs of the smoke bench's own idle
cycle (`CEN` = 1, `GWEN` = 0, `A` = `0xA7`, `D` = 0, `WEN` = 0): if a runt
pulse left the registered enable stuck, the macro would write zeros over
`0xFFFFBEEF`, and the two reads that follow would fail.

## Wordline pulse

Every pair variant measures, in every active cycle, the width of the macro's
own `wl_en` pulse at VDD/2 (`wlen_<op>`) and the `CLK` rise to its rise
(`clk_to_wlen_<op>`), through two B-source comparators on `CLK` and
`xdut.wl_en` written after the `Q` loads. `wl_en` is `p AND delayed(p) AND
en_q`, and `p` falls when the buffered clock falls, so a shorter `CLK` high
can shorten the wordline pulse; the decision record compares the shortest of
these widths with the 2 ns the ratified write margin is measured against.

The pair variants were collected at the layout-derived load
([`records/20261226-022308-4771ff4c.md`](records/20261226-022308-4771ff4c.md)): **18 of 27
corners pass with the pair the layout-load sweep states for them and 9
fail**, each on word mismatch with a `wl_en` pulse of 3.0 ns or more, while
each phase alone passes at every one of those 9 corners. The
[per-read diagnosis](pair-failures.md) gives the sampled Q words and undefined
bits at each failing corner and compares the failing and passing clocks. At
the 20 fF stand-in the pair variants were never collected (PR #1009's submission was
refused for capacity; four single-corner probes are stored), so whether the
same pairs fail there is not known.

## Grading

`check-klt <report>...` grades each report per corner with the shared OPS
walker (`klt_bench.ops_words` rolled up by `grade_ops_words`, the
`sim/min-clock-pulse` rule, over the one probe index per corner that the
`wl_en` widths are also read from): a bit
is defined within 20 % of a rail, a corner passes only if every sampled word
matches and no bit is undefined, and a corner `klt sim` did not measure is
OPEN, never FAIL. On a pair variant the wordline pulse is graded too: a
`wl_en` width under 2 ns is FAIL, and a passing corner missing a width is OPEN.
`idle` is graded against its own ops table. A report that
repeats a `corner_id` is refused (exit 1, no RESULT line), as in `pulse.py`.
A report's load is its deck's `_blload` suffix, and RESULT lines name the
variant with it (`h06_l04_blload`).

`fold-pairs <report>...` takes the pair reports of one load and prints one
`PAIR:` line per ratified corner: the pair that load's min-clock-pulse record
states, and the verdict and shortest `wl_en` width of the variant that pair
names. A corner is read only from that exact variant's report; a corner it
does not carry is MISSING, never inferred from a wider pair, and a corner
the record states no width for (a sentinel) is UNSTATED, never given a pair.
Reports of both loads together are refused. Exit 0 when all 27 pass, 2 when
any is OPEN, MISSING or UNSTATED, 1 on any FAIL or a structural error.

## Files and re-run

| File | What |
|---|---|
| `pattern.py` | `gen-klt [--load 20ff\|layout]` writes bodies and requests. `check-klt` and `fold-pairs` grade reports. |
| `testbench/tb_clkpat_<tag>.klt.spice` | one body per variant at the 20 fF stand-in (generated) |
| `testbench/tb_clkpat_<pair>_blload.klt.spice`, `requests/clkpat_<pair>_blload.json` | the four pair variants at the layout-derived load (generated) |
| [`../macro-smoke/testbench/sram_256x32.noarray.spice`](../macro-smoke/testbench/sram_256x32.noarray.spice) | shared array-stripped macro DUT included by every clock-pattern body |
| `requests/clkpat_<tag>.json` | one request per variant (generated) |
| [`../lib/test_clk_pattern.py`](../lib/test_clk_pattern.py) | offline tests (`npm test`) |
| `records/` | append-only summary record |
| `manifests/artifacts/clk-pattern-<record-id>.*` | the raw run output is in the artifact store, not git ([manifests/README.md](../../manifests/README.md)) |

## Records

The earlier runs used a bench-local DUT. To replay the 20 fF probes, use
the single-corner requests from the [probe manifest](../../manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.manifest.json)
with the decks from `f0e4c5e5`. For the layout-load collection,
the manifest names the run's base commit `4771ff4c`. The four decks and
requests as run were first committed with the record in `76a2b8fc`.

| Record | Result |
|---|---|
| [`records/20261226-022308-4771ff4c.md`](records/20261226-022308-4771ff4c.md) | the four pair variants at the layout-derived bit-line load (issue #1010), 53 corner-runs over 27 corners. With their own pairs, 18 corners PASS and 9 FAIL on word mismatch. The shortest active-cycle `wl_en` pulse per corner ranges from 2.46 to 4.84 ns across those 27 runs, above the 2 ns write-margin pulse. The 8 ns high / 6 ns low run passes at 26 of 27 corners and fails at `ss/2.970V/125C`. The stand-in's pair variants and the `phase` / `idle` shapes have no 27-corner record |

```bash
python3 sim/clk-pattern/pattern.py gen-klt            # the 20 fF decks
python3 sim/clk-pattern/pattern.py gen-klt --load layout   # the _blload pair decks

# One load per run: its own request selection and output directory.
# Layout-derived load (the four pair variants):
PDK_ROOT=<pdk root> klt sim --batch-set sim/clk-pattern/requests/clkpat_h??_l??_blload.json \
  --wait-for-capacity 600 -o <outdir-layout> --format json
python3 sim/clk-pattern/pattern.py check-klt <outdir-layout>/*/report.json
python3 sim/clk-pattern/pattern.py fold-pairs <outdir-layout>/clkpat_h??_l??_blload/report.json
python3 scripts/store_artifacts.py clk-pattern <record-id> <outdir-layout> --skip-committed --note "..."

# 20 fF stand-in (the four pair variants, `phase` and `idle`):
PDK_ROOT=<pdk root> klt sim --batch-set sim/clk-pattern/requests/clkpat_h??_l??.json \
  sim/clk-pattern/requests/clkpat_{phase,idle}.json \
  --wait-for-capacity 600 -o <outdir-20ff> --format json
python3 sim/clk-pattern/pattern.py check-klt <outdir-20ff>/*/report.json
python3 sim/clk-pattern/pattern.py fold-pairs <outdir-20ff>/clkpat_h??_l??/report.json
python3 scripts/store_artifacts.py clk-pattern <record-id-20ff> <outdir-20ff> --skip-committed --note "..."
```

A request with fewer corners than its variants' full set is valid for
`check-klt`; a single-corner debug probe is a copy of a request with each
axis reduced to one point, run with `klt sim <copy> --backend local`.
