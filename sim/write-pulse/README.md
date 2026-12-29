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

`check-klt` is FAIL on a word mismatch. Otherwise it is OPEN if a width is
missing, a pulse does not start inside its own cycle, or the 50 % driver-input
width is under 2 ns. Otherwise it is PASS.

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
