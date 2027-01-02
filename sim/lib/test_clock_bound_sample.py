#!/usr/bin/env python3
"""Section 1 of spec/clock-pulse-bound-decision.md compares the `Q` sample of
the `CLK` high sweep with the Liberty `CLK`-to-`Q` delay (#2707). These tests
re-derive the counts it states from the committed sweep record, deck and views.

Run: python3 sim/lib/test_clock_bound_sample.py   (or via `npm run test`)
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))
sys.path.insert(0, str(LIB.parent / "min-clock-pulse"))

import pulse  # noqa: E402
import smoke  # noqa: E402
from record_markdown import PULSE_RECORD_LAYOUT, pulse_result_rows  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
# The first value of each table: the delay at the 20 fF `Q` load the sweep also uses.
CLKQ_20FF = re.compile(
    r'cell_(?:rise|fall) \(clk_to_q\) \{\s*index_1 \("[^"]+"\);\s*index_2 \("0\.020, [^"]+"\);\s*values \("([\d.]+),')


def sample_after_crossing(high: float) -> float:
    """ns from the rising `CLK` 50 % crossing to the `Q` sample of a `high` ns
    sweep point. SAMPLE counts from the start of the ramp; the Liberty delay
    counts from the crossing, half a ramp later."""
    return pulse.derived(high, pulse.CLK_LOW_HELD)["SAMPLE"] - smoke.TRISE / 2


class QSampleComparisonTest(unittest.TestCase):
    def test_q_is_sampled_from_the_start_of_the_rising_ramp(self):
        deck = (pulse.TB_DIR / "tb_min_clk_h04_l10_blload.klt.spice").read_text()
        clk = next(line for line in deck.splitlines() if line.startswith("V1CLK"))
        probes = {float(re.search(r"AT=([\d.]+)n$", m["spice"])[1])
                  for m in pulse.klt_request(4.0, 10.0, "layout")["measurements"]}
        self.assertEqual(len(probes), 7)  # one per sampled word
        for at in probes:
            start = at - pulse.derived(4.0, 10.0)["SAMPLE"]
            self.assertIn(f" {start:g}n 0 {start + smoke.TRISE:g}n 1 ", clk)

    def test_section_1_states_what_the_views_and_the_sweep_give(self):
        record = (REPO / PULSE_RECORD_LAYOUT).read_text()
        maps = {row[0].strip("`"): row[2] for row in pulse_result_rows(record, PULSE_RECORD_LAYOUT)}
        views = sorted((REPO / "views" / "liberty").glob("*.lib"))
        self.assertEqual((len(maps), len(views)), (27, 27))
        failing, passing = [], []
        for view in views:
            process, temp, vdd = view.stem.split("__")[1].split("_")
            corner = f"{process}/{float(vdd.replace('v', '.')):.3f}V/{int(temp[:-1].replace('n', '-'))}C"
            delays = [float(d) for d in CLKQ_20FF.findall(view.read_text())]
            self.assertEqual(len(delays), 2, view.name)
            for high, verdict in re.findall(r"(\d+):([PF])", maps[corner]):
                # Each side takes the edge that argues against the sentence.
                if verdict == "F":
                    failing.append(sample_after_crossing(float(high)) - min(delays))
                else:
                    passing.append(sample_after_crossing(float(high)) - max(delays))
        before = [margin for margin in failing if margin >= 0]
        page = (REPO / "spec" / "clock-pulse-bound-decision.md").read_text()
        page = " ".join(page.split("**A high width that failed", 1)[1].split("\n\n", 1)[0].split())
        self.assertIn(
            f"A 4 ns high is therefore sampled {sample_after_crossing(4):.2f} ns after the rising 50 % crossing, "
            f"and a 6 ns high {sample_after_crossing(6):.2f} ns after it.", page)
        self.assertIn(
            f"`Q` crosses 50 % after the sample at {len(failing) - len(before)} of the {len(failing)} failing "
            f"points, and less than 0.05 ns before it at the other {len(before)}.", page)
        self.assertLess(max(before), 0.05)
        self.assertIn("At every passing point it crosses at least 0.2 ns before the sample.", page)
        self.assertGreaterEqual(min(passing), 0.2)
        self.assertEqual(len(failing) + len(passing), 27 * len(pulse.CLK_HIGH_GRID))


if __name__ == "__main__":
    unittest.main()
