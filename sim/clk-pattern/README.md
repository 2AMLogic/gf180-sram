# sim/clk-pattern — clock shapes at the stated CLK bound (issue #1006)

The decision record `spec/clock-pulse-bound-decision.md` states a minimum
`CLK` high and low width an integrator may apply. `sim/min-clock-pulse`
measured each width on its own, with the other phase held at 10 ns. This
directory runs the clock shapes that sweep does not cover, on the same
reduced-array macro bench (its `OPS`, `reduced_array()` and 20 fF bit-line
stand-in, imported through `sim/min-clock-pulse/pulse.py`): the two widths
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
| `h08_l06` | uniform, 8 ns / 6 ns | all 27 | the one bound for every corner, and the stated pair at `ss/2.970V/125C` |
| `phase` | 10/10 ns, with one altered phase on four cycles | all 27 | one 8 ns high (op 2), one 6 ns low (after op 3), one 100 ns low with the clock stopped low (after op 4) and one 100 ns high (op 6), each between normal cycles |
| `idle` | 10/10 ns, with five `CEN`-high cycles altered | all 27 | a 0.5 ns and a 1 ns high, a 10 ns high after a 1 ns low, no edge at all, and a 3 ns high, each with `CEN` high, between an active read and two active reads |

The stated pairs are the Result table of
`sim/min-clock-pulse/records/20261222-123251-f385d44c.md` (2 ns grid, 4 ns
floor); `sim/lib/test_clk_pattern.py` re-derives them from that table, so
the membership cannot drift from the record. A pair variant's request names
its corners through `corners.units`; `h08_l06` is also the one bound, so its
request carries all 27.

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

The bit lines carry the 20 fF stand-in, not the layout-derived load
(`sim/pex/bitline-load/`), so no result here shows a width at that load.

## Grading

`check-klt <report>...` grades each report per corner with the shared OPS
walker (`klt_bench.grade_ops_corner`, the `sim/min-clock-pulse` rule): a bit
is defined within 20 % of a rail, a corner passes only if every sampled word
matches and no bit is undefined, and a corner `klt sim` did not measure is
OPEN, never FAIL. On a pair variant the wordline pulse is graded too: a
`wl_en` width under 2 ns is FAIL, and a passing corner missing a width is OPEN.
`idle` is graded against its own ops table. A report that
repeats a `corner_id` is refused (exit 1, no RESULT line), as in `pulse.py`.

`fold-pairs <report>...` takes the pair reports and prints one `PAIR:` line
per ratified corner: the pair the min-clock-pulse record states, and the
verdict and shortest `wl_en` width of the variant that pair names. A corner
is read only from that exact variant's report; a corner it does not carry is
MISSING, never inferred from a wider pair. Exit 0 when all 27 pass, 2 when
any is OPEN or MISSING, 1 on any FAIL or a structural error.

## Files and re-run

| File | What |
|---|---|
| `pattern.py` | `gen-klt`: bodies + requests + the DUT copy; `check-klt`, `fold-pairs` |
| `testbench/tb_clkpat_<tag>.klt.spice` | one body per variant (generated) |
| `testbench/sram_256x32.noarray.spice` | byte-for-byte copy of `sim/macro-smoke/testbench/`'s stripped DUT |
| `requests/clkpat_<tag>.json` | one request per variant (generated) |
| [`../lib/test_clk_pattern.py`](../lib/test_clk_pattern.py) | offline tests (`npm test`) |
| `records/` | append-only summary record |
| `manifests/artifacts/clk-pattern-<record-id>.*` | the raw run output is in the artifact store, not git ([manifests/README.md](../../manifests/README.md)) |

```bash
python3 sim/clk-pattern/pattern.py gen-klt
PDK_ROOT=<pdk root> klt sim --batch-set sim/clk-pattern/requests/clkpat_*.json \
  --wait-for-capacity 600 -o <outdir> --format json
python3 sim/clk-pattern/pattern.py check-klt <outdir>/*/report.json
python3 sim/clk-pattern/pattern.py fold-pairs <outdir>/clkpat_h*/report.json
python3 scripts/store_artifacts.py clk-pattern <record-id> <outdir> --skip-committed --note "..."
```

A request with fewer corners than its variants' full set is valid for
`check-klt`; a single-corner debug probe is a copy of a request with each
axis reduced to one point, run with `klt sim <copy> --backend local`.
