"""Synthetic SNM sweeps shared by the extractor and deck adapter tests.

Test-only: the inputs live here, the grading checks stay with each script.
"""
from __future__ import annotations

import math
from pathlib import Path

VDD = 3.3
STEP = 0.005


def vtc(vm: float, k: float, vdd: float = VDD, step: float = STEP) -> list[tuple[float, float]]:
    """A smooth, monotone-decreasing inverter VTC sampled like the real sweep.

    `f(x) = vdd / (1 + exp((x - vm)/k))` rails at `vdd` and 0, is centred on
    `vm`, and has small-signal gain `-vdd/(4k)` at its trip point -- so `k`
    is a direct, monotone knob on how much loop gain a cross-coupled pair
    built from this inverter has. A pair is bistable exactly while that gain
    exceeds 1, i.e. while `k < vdd/4`; sweeping `k` across `vdd/4` walks the
    cell through the saddle-node bifurcation the signed SNM has to be
    continuous across.

    Sampled on the same 0 -> vdd grid at the same 5 mV step the SNM
    testbenches' `.dc VIN 0 {VDDC} 0.005` uses, so the tests exercise the
    same discretisation the real data has.
    """
    n = int(round(vdd / step))
    pts = []
    for i in range(n + 1):
        x = i * step
        pts.append((x, vdd / (1.0 + math.exp((x - vm) / k))))
    return pts


def write_sweep(path: Path, pts) -> Path:
    """Write a two-column sweep file like ngspice's `wrdata` output."""
    path.write_text("".join(f"{x:.6f} {y:.6f}\n" for x, y in pts))
    return path
