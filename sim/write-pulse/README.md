# sim/write-pulse — the write pulse at the stated CLK bounds (issue #1006)

`spec/clock-pulse-bound-decision.md` states minimum `CLK` widths. The 2 ns
write margin applies at the row driver's input (`sim/wordline-rc`) or the cell
wordline (`sim/write-margin`), and `sim/clk-pattern` measures `wl_en`, upstream
of both. This bench measures the two downstream points.

It is the `sim/macro-smoke` reduced-array macro at the layout-derived bit-line
load. In each of the three write cycles (ops 1, 2 and 5; rows 41, 15 and 41) it
measures the pulse on `row_path`'s `ph5` / `ph1` net (the pulsing input of the
selected `rowdrv`; the other input is a static predecode) and on the wordline
`WL41` / `WL15`, at 10 %, 50 % and 90 % of VDD.

Two clocks are run at each of the 27 corners (54 corner-runs):

| Source | Clock |
|---|---|
| `liberty` | the (high, low) pair of the corner view's `min_pulse_width` |
| `high` | the corner's per-corner `CLK` high minimum, `CLK` low at 10 ns |

`check-klt` prints the KLT corner status alongside each verdict. Only a
`pass` solve can supply evidence. Any other or missing status is OPEN. For a
passing solve, missing Q samples are OPEN and a fully sampled word mismatch
is FAIL.

Each width uses the first rise and fall at that level between the write's
rising CLK edge (inclusive) and the next rising edge (exclusive). Both
crossings must exist in that window, with the rise first. Crossings are the
zero crossings of `v(node) - fraction*v(VDD)`, so they are interpolated on the
analog waveform. For each write and node, the 90 % interval must lie inside the
50 % interval, and that inside the 10 % one; otherwise the levels belong to
different pulses and that node has no valid width at any level. The printed
10/50/90 % widths are the shortest across all three writes at each node and
level. A dash means the set of writes lacks a valid width at that level.

With matching Q samples, a clock is PASS when all widths are valid and each
50 % driver-input width is at least 2 ns. A shorter width or missing pulse
evidence is OPEN. The 2 ns comparison uses the far-cell bench's ideal driver
input edge and ideal bit-line sources. The 10 % and 90 % widths describe the
delivered pulse shape. A direct margin measurement under that waveform would
also capture the effect of its slew.

```bash
python3 sim/write-pulse/writepulse.py gen-klt
PDK_ROOT=<pdk root> klt sim --batch-set sim/write-pulse/requests/wrpulse_*.json \
  --wait-for-capacity 600 -o <outdir> --format json
python3 sim/write-pulse/writepulse.py check-klt <outdir>/*/report.json
python3 scripts/store_artifacts.py write-pulse <record-id> <outdir> --skip-committed --note "..."
```

**No record yet**: the 27-corner collection has not run (issue #1006), so
every corner is OPEN. A record goes in `records/` (append-only). Offline
tests: `sim/lib/test_write_pulse.py`.
