# Read mismatches at the nine failing layout-load CLK corners

At nine of the 27 corners, each minimum CLK width passes with the other phase
held at 10 ns. With both minima applied together, all five sampled **reads**
fail at those nine corners. Both **hold** samples pass.
Five corners return a fully defined word at every sample. At the other four,
the bits that must change between successive read values are mid-rail at the
sample. One sample per bit per op cannot establish when the read completed.
This diagnosis uses the [combined-pair record](records/20261226-022308-4771ff4c.md)
and the [single-phase sweep](../min-clock-pulse/records/20261226-022307-4771ff4c.md).

## What Q read

Op numbers are zero-based. In order, the five reads access A7, 3C, A7 after
the masked write, the 3C neighbour, and A7 after idle. Op 5 (masked write to
A7) and op 8 (idle) both sample the expected held word `12345678` with all
32 bits defined in every row. Ops 0–2 have no expected Q. The addresses, write
mask and expected words come from [the smoke bench's OPS](../macro-smoke/smoke.py).

The words below are hexadecimal Q[31:0], using the grader's `got` convention
(1 above VDD/2). **Apply the X masks in the second table** to recover the
logic value at each bit. A set mask bit is undefined even if `got` agrees with
the expected word there. The grader defines low below 0.2 VDD and high above
0.8 VDD, with both endpoints in the undefined band. All 224 requested Q
voltages were measured in each row. [Grader](../lib/klt_bench.py)

| Corner | Variant | Op 3 | Op 4 | Op 6 | Op 7 | Op 9 | Total undefined bits |
|---|---|---|---|---|---|---|---:|
| Expected | | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | FFFFBEEF | 0 |
| ff/2.970V/125C | h06_l04_blload | FFFFFFFF | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | 0 |
| tt/2.970V/25C | h06_l04_blload | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | FFFFBEEF | 101 |
| tt/3.300V/125C | h06_l04_blload | FFFFFFFF | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | 0 |
| tt/3.630V/125C | h06_l04_blload | FFFFFFFF | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | 85 |
| ss/2.970V/-40C | h06_l04_blload | FFFFFFFF | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | 0 |
| ss/3.300V/25C | h06_l04_blload | FFFFFFFF | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | 0 |
| tt/2.970V/125C | h08_l04_blload | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | FFFFBEEF | 85 |
| ss/3.300V/125C | h08_l04_blload | 00000000 | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | 0 |
| ss/2.970V/125C | h08_l06_blload | FFFFFFFF | DEADBEEF | 12345678 | FFFFBEEF | 12345678 | 85 |

| Total undefined bits in row | Op 3 X mask | Op 4 X mask | Op 6 X mask | Op 7 X mask | Op 9 X mask |
|---:|---|---|---|---|---|
| 0 | 00000000 | 00000000 | 00000000 | 00000000 | 00000000 |
| 85 | 21524110 | CC99E897 | EDCBE897 | EDCBE897 | EDCBE897 |
| 101 | DEADBEEF | CC99E897 | EDCBE897 | EDCBE897 | EDCBE897 |

At the five fully defined corners, op 3 is the first expected read. From op 4
on, every sample equals the *previous* op's expected Q, including the holds.
In particular, the expected 3C word is present by the hold samples after
reads 4 and 7. The reports give no crossing time between those samples.
At the four partly defined corners, op 4's X mask is exactly
`DEADBEEF XOR 12345678`. Ops 6, 7 and 9 have the mask
`12345678 XOR FFFFBEEF`. At those ops all bits common to the two words are
already correct. In particular, the five thresholded words at tt/2.970V/25C
all look correct until the X masks are applied.

## What the timing distinguishes

**Shown.** The nine FAIL verdicts come from the five bad words per corner.
Every active-cycle `wl_en` width meets the 2 ns check, with per-corner minima
of 3.00–4.84 ns. This rules out a missing Q probe and a sub-2 ns global
`wl_en` as explanations for these verdicts. That pulse is upstream of the
selected cell and the output register. Its width leaves the pulse delivered
to the selected wordline unmeasured. [Clock-pulse decision, section 3](../../spec/clock-pulse-bound-decision.md#3-the-wordline-pulse-at-the-minimum-high-width)

The [requests](requests/) sample Q at `min(high, 10) - 1` ns from the start
of the rising ramp. For each read, adding its own `clk_to_wlen_opN` and
`wlen_opN` locates the **fall of wl_en** relative to the CLK midpoint. At
6 ns high the sum spans 4.08–5.60 ns on passing stated pairs and 5.76–6.38 ns
on failing ones (5 ns sample). At 8 ns high the ranges are 6.80–6.90 and
7.04–8.40 ns (7 ns sample). Both 4/4 ns corners pass with a 3 ns sample and
a later `wl_en` fall at 3.56–3.84 ns. These sums measure a control edge.
The reports contain no Q arrival-time measurement.

Holding high at 8 ns gives a comparison at the *same* 7 ns sample. Changing
low from 4 to 6 ns turns both tt/2.970V/125C and ss/3.300V/125C from FAIL
to PASS. On read 4 the measured CLK-to-`wl_en` rise moves from 4.04 to
2.14 ns and from 4.50 to 2.50 ns respectively. The low phase also sets how
early the bench changes inputs (3 versus 5 ns before the rising ramp).
The comparison establishes a launch-time shift but leaves its origin open.
[Bench schedule](pattern.py)

At 8/6 ns, eight of the nine corners pass and ss/2.970V/125C still fails.
All four reports use the same layout-derived bit-line load. The stored 20 fF
probes cover only tt/3.300V/25C, so the effect of changing the load at any
of the nine corners is open. [20 fF probe summary](../../manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.summary.md)

| Possible cause | Evidence status | Observation that would confirm it for a failing read | Observation that would rule it out for that read |
|---|---|---|---|
| Q sampled before a correct read settles | Not shown | Q is old or mid-rail at the original sample, then settles to the expected rails within the same cycle before the next access. | Q stays wrong through the next access boundary despite time after the sample. |
| Short low phase leaves the control delay chain recovering | Not shown | At fixed high width and input setup, the delayed-clock node `dn` recovers late, delaying `p`, `wl_en` and capture. Lengthening low restores their order relative to the Q sample. | `dn` is ready before the edge and the first delay arises downstream of a normally timed `p` and `wl_en`. |
| Insufficient input setup captures the previous address or operation | Not shown | The registered address or enables select the previous access. Moving only the stimulus earlier at the same clock pair restores the intended selection and read. | The intended registered inputs, row and column are selected on time on the failing access. |
| A write fails to store the intended bit | Not shown | With correct address, data and mask, the addressed cell still holds the wrong bit at the end of the write and at its next read. | The intended cell holds the expected bit through that read, including retained bits of the masked write. |
| Bit lines fail to precharge or develop the correct differential before sensing | Not shown | With the correct cell stored and selected, the bit-line pair starts unbalanced or develops the wrong or insufficient differential at `s_en`, and the sense latch resolves incorrectly. | The pair precharges, develops the intended polarity and resolves to the correct levels in time for capture. |
| Output register misses the sense result | Not shown | The muxed sense node `mbl` resolves correctly, but `q_clk` is absent or mistimed and the output register retains the previous bit. | The register captures the correct stable `mbl` on its intended `q_clk` edge. |

A separately authorized run could distinguish these cases using the two
8/4 ns failures above (one partly defined, one fully defined) and their
passing 8/6 ns controls. Keep the load, OPS and original sample. Trace Q
through the next rising edge and, for a changing bit, trace its cell, selected
wordline and BL/BLB, muxed sense nodes, `s_en` and `q_clk` alongside the
registered inputs, `clk_buf`, `dn`, `p` and `wl_en`. If launch is late, vary low
with input setup fixed, then vary setup with the clock fixed. These traces
would distinguish the causes in
the [simulated DUT](../macro-smoke/testbench/sram_256x32.noarray.spice). The published pair
verdicts stand at their original sample points.

## Repeat the extraction

From the repository root on a worker with artifact-store access, fetch the
four reports using the [run manifest](../../manifests/artifacts/clk-pattern-20261226-022308-4771ff4c.manifest.json).
The [run summary](../../manifests/artifacts/clk-pattern-20261226-022308-4771ff4c.summary.md)
also pins the four committed requests as run. Each fetch verifies the report
bytes against the manifest.

| Pair variant | Report SHA-256 |
|---|---|
| h04_l04_blload | `df181826c21962ef74ddbaf97fcc9fcc5327ad95e4ce83b0800b870110682729` |
| h06_l04_blload | `95e469c0a681be1917b09e222734991f19cc12edd398b1bd97b25b5018e6490c` |
| h08_l04_blload | `f91f029492c3d994ad7240b39f48077a554a986bd10fb81bcba60b7b5d4f1dee` |
| h08_l06_blload | `48514f23353a72965b5fa5c10afcdbac26a0a58b6ca9c6ecaabcfe99d513ef58` |

```sh
run=20261226-022308-4771ff4c
manifest="manifests/artifacts/clk-pattern-$run.manifest.json"
reports=$(mktemp -d)
for pair in h04_l04 h06_l04 h08_l04 h08_l06; do
    name="clk-pattern/$run/clkpat_${pair}_blload/klt-sim-report.json"
    klt artifact get "$manifest#$name" -o "$reports/$pair.json" || exit 1
done
```

In the same shell, print each bad op as `op=got/X-mask`. Select the corner's
stated pair so the 27-corner 8/6 ns control contributes only its own stated
corner. The separate `pattern.py fold-pairs` grader on these four files
returns 1 for the nine FAILs, with 18 PASS and zero OPEN or missing.

```sh
PYTHONPATH=sim/clk-pattern python3 - "$reports"/*.json <<'PY'
import sys
from pattern import OPS, PAIRS, parse_report, recorded_pairs
from klt_bench import level, measurement_values, ops_words

stated = recorded_pairs("layout")
for path in sys.argv[1:]:
    pair, load, report = parse_report(path)
    assert load == "layout"
    for corner in report["corners"]:
        cid = corner["corner_id"]
        if PAIRS[pair] != stated[cid]:
            continue
        values = measurement_values(corner)
        vdd = corner["supply_v"]["vvdd"]
        bad = []
        for word in ops_words(corner, OPS, values):
            assert word["unmeasured_bits"] == 0
            if word["bad"]:
                op = word["op"]
                mask = sum(1 << b for b in range(32)
                           if level(values[f"q{b}_op{op}"], vdd) == "mid")
                bad.append(f"{op}={word['got']:08X}/{mask:08X}")
        if bad:
            print(cid, pair + "_blload", *bad)
PY
```
