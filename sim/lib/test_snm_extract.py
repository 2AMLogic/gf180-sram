#!/usr/bin/env python3
"""Unit tests for sim/lib/snm_extract.py's butterfly-curve SNM extraction.

These are pure-Python tests over *analytic* voltage-transfer curves -- no
ngspice, no PDK, so they run anywhere `npm run test` runs (CI included),
unlike the testbenches themselves. What they pin down is the extraction
*mathematics*, which is where this repo's SNM numbers actually come from:

  * the self-composed (symmetric, one-sweep) method used for the
    deterministic 27-corner claim,
  * the two-curve `--pair` method used for the Monte Carlo mismatch claim
    (issue #26), including that inter-inverter asymmetry *reduces* the
    reported margin -- the entire reason the MC campaign runs the fixture
    twice per trial instead of self-composing one draw,
  * the signed continuation past zero: a monostable draw must come back as a
    negative number so a yield campaign can count it as a failure, rather
    than as an error that every statistic silently drops,
  * the CLI contract around that math, in both the single-file and `--pair`
    modes: unsorted sweeps are sorted before scoring, the result labels
    and the too-short/usage diagnostics and exit codes, an unreadable file
    escaping as an OSError, and `prepare_sweeps` -- the one sweep
    preparation the deck adapter (sim/lib/deck_adapter.py) shares.

Run: python3 sim/lib/test_snm_extract.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import math
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import snm_extract  # noqa: E402
from snm_fixtures import VDD, vtc, write_sweep  # noqa: E402


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_interp_repeated_coordinates() -> None:
    pts = [(0.0, 8.0), (0.0, 7.0), (1.0, 5.0), (1.0, 4.0), (2.0, 2.0), (2.0, 1.0)]
    for x, expected in [(-1.0, 8.0), (0.0, 8.0), (0.5, 6.0), (1.0, 4.0),
                        (1.5, 3.0), (2.0, 1.0), (3.0, 1.0)]:
        actual = snm_extract.interp(pts, x)
        check(actual == expected, f"interp({x}) gave {actual}, expected {expected}")


def test_interp_nan_uses_first_interval() -> None:
    pts = [(0.0, 4.0), (0.0, 3.0), (1.0, 2.0), (2.0, 1.0)]
    check(snm_extract.interp(pts, math.nan) == 4.0, "zero-width first interval should return its first y")
    check(math.isnan(snm_extract.interp(pts[1:], math.nan)), "nonzero first interval should interpolate to NaN")
    check(snm_extract.interp(pts[:1], math.nan) == 4.0, "singleton curve should return its only y")


def test_symmetric_pair_has_positive_snm() -> None:
    """A high-gain symmetric pair is bistable, and both lobes are equal."""
    curve = vtc(VDD / 2, 0.15)
    lo, hi = snm_extract.snm(curve)
    check(lo > 0 and hi > 0, f"expected two positive lobes, got {lo}, {hi}")
    check(abs(lo - hi) < 1e-3, f"a symmetric pair's lobes should match, got {lo} vs {hi}")
    # Sanity bound: the inscribed square cannot exceed half the supply.
    check(lo < VDD / 2, f"SNM {lo} exceeds the VDD/2 ceiling")


def test_pair_mode_defaults_to_self_composition() -> None:
    """`snm(c)` and `snm(c, c)` are the same computation, not two paths."""
    curve = vtc(VDD / 2, 0.15)
    check(snm_extract.snm(curve) == snm_extract.snm(curve, curve),
          "explicit self-pairing disagreed with the single-curve default")


def test_asymmetry_reduces_the_margin() -> None:
    """Inter-inverter mismatch must *degrade* the reported margin.

    This is the claim sim/lib/run_mc_campaign.py's `snm-pair` mode rests on:
    self-composing a single mismatched draw asks "what if both inverters
    shifted together", which is not the failure mode. Offsetting the two
    trip points in opposite directions -- exactly what independent per-
    instance Vt draws do -- must shrink the minimum lobe.
    """
    matched = vtc(VDD / 2, 0.15)
    lo_matched, hi_matched = snm_extract.snm(matched)
    baseline = min(lo_matched, hi_matched)

    previous = baseline
    for offset in (0.05, 0.10, 0.20):
        left = vtc(VDD / 2 - offset, 0.15)
        right = vtc(VDD / 2 + offset, 0.15)
        lo, hi = snm_extract.snm(left, right)
        worst = min(lo, hi)
        check(worst < previous,
              f"offset {offset} V did not reduce the margin ({worst} vs {previous})")
        previous = worst
    check(previous < baseline,
          "asymmetry left the margin no worse than the matched pair")


def test_monostable_pair_reports_a_negative_margin() -> None:
    """A low-gain pair does not latch: the margin must be negative, not an error.

    Gain at the trip point is VDD/(4k); k = 1.0 puts it at 0.825 < 1, so no
    cross-coupled pair built from this inverter can hold a state.
    """
    curve = vtc(VDD / 2, 1.0)
    lo, hi = snm_extract.snm(curve)
    check(lo < 0 and hi < 0,
          f"a monostable pair must report a negative margin, got {lo}, {hi}")


def test_signed_margin_is_continuous_through_the_bifurcation() -> None:
    """Walking k across VDD/4 must walk the reported margin across zero.

    The point of the signed continuation is that it does not jump: a draw
    just inside the bistable region reports a small positive margin, a draw
    just outside reports a small negative one, and the two meet at zero. A
    discontinuity here would mean the negative branch is a sentinel rather
    than a measurement.
    """
    critical = VDD / 4  # gain = 1 exactly
    margins = []
    for k in (critical * 0.90, critical * 0.98, critical * 1.02, critical * 1.10):
        lo, hi = snm_extract.snm(vtc(VDD / 2, k))
        margins.append(min(lo, hi))

    check(margins[0] > 0 and margins[1] > 0,
          f"below the critical gain the margin must stay positive, got {margins[:2]}")
    check(margins[2] < 0 and margins[3] < 0,
          f"above the critical gain the margin must go negative, got {margins[2:]}")
    check(margins[0] > margins[1] > margins[2] > margins[3],
          f"the signed margin must decrease monotonically through the bifurcation, got {margins}")
    check(abs(margins[1]) < 0.25 and abs(margins[2]) < 0.25,
          f"the margin should pass *through* zero, not jump across it, got {margins[1:3]}")


def largest_square(vm1: float, k1: float, vm2: float, k2: float, lobe: str,
                   vdd: float = VDD) -> float:
    """Brute-force side of the largest axis-aligned square in one butterfly lobe.

    Independent of snm_extract: curve A is y = f1(x), curve B is the mirror of
    curve 2 about y = x, i.e. y = f2^-1(x), both analytic. In the low lobe A
    lies above B, so a square [a, a+s] x [b, b+s] fits iff b >= B(a) (B falls,
    so its worst point is the left edge) and b + s <= A(a+s) (A falls, so its
    worst point is the right edge): feasible iff A(a+s) - B(a) >= s. That
    left side minus s falls in s, so the best s for each `a` is a bisection
    root; the answer is the maximum over a fine grid of `a`. The high lobe
    swaps the roles of A and B.
    """
    def fwd(x: float, vm: float, k: float) -> float:
        return vdd / (1.0 + math.exp((x - vm) / k))

    def inv(x: float, vm: float, k: float) -> float:
        y = min(max(x, 1e-12), vdd - 1e-12)
        return vm + k * math.log((vdd - y) / y)

    def upper(x: float) -> float:
        return fwd(x, vm1, k1) if lobe == "low" else inv(x, vm2, k2)

    def lower(x: float) -> float:
        return inv(x, vm2, k2) if lobe == "low" else fwd(x, vm1, k1)

    best = 0.0
    n = 3000
    for i in range(n + 1):
        a = vdd * i / n
        lo, hi = 0.0, vdd - a
        for _ in range(50):
            s = (lo + hi) / 2
            if upper(a + s) - lower(a) >= s:
                lo = s
            else:
                hi = s
        best = max(best, lo)
    return best


def test_steep_vtc_matches_brute_force_square() -> None:
    """SNM is the inscribed square's side, not the vertical gap between curves.

    The vertical gap at fixed x over-reads wherever the VTC is steep; the
    side is the gap along y = x divided by sqrt(2). Compare against an
    independent brute-force largest-square search, for a steep and a gentle
    symmetric VTC and for an asymmetric pair.
    """
    cases = [
        (VDD / 2, 0.05, VDD / 2, 0.05),
        (VDD / 2, 0.15, VDD / 2, 0.15),
        (VDD / 2 - 0.10, 0.08, VDD / 2 + 0.10, 0.08),
    ]
    for vm1, k1, vm2, k2 in cases:
        lo, hi = snm_extract.snm(vtc(vm1, k1), vtc(vm2, k2))
        want_lo = largest_square(vm1, k1, vm2, k2, "low")
        want_hi = largest_square(vm1, k1, vm2, k2, "high")
        check(abs(lo - want_lo) < 0.01 and abs(hi - want_hi) < 0.01,
              f"vm=({vm1},{vm2}) k=({k1},{k2}): got ({lo:.4f}, {hi:.4f}), "
              f"brute-force square ({want_lo:.4f}, {want_hi:.4f})")


def test_steep_symmetric_curve_has_equal_lobes() -> None:
    """A self-composed (mirror-symmetric) curve must give equal lobes at any steepness."""
    for k in (0.03, 0.05, 0.08):
        lo, hi = snm_extract.snm(vtc(VDD / 2, k))
        check(abs(lo - hi) < 1e-3, f"k={k}: lobes should match, got {lo} vs {hi}")


def snm_extract_with_crossings(pts, crossings):
    """`snm()` with the lobe boundaries forced to `crossings`."""
    original = snm_extract.find_crossings
    snm_extract.find_crossings = lambda *_: crossings
    try:
        return snm_extract.snm(pts)
    finally:
        snm_extract.find_crossings = original


def test_shared_midpoint_sample_counts_toward_both_lobes() -> None:
    """The lobe intervals are closed, so a sample at x_mid belongs to both.

    A real metastable crossing has a near-zero gap, so the crossings are
    substituted here to put x_mid on the sample that supplies the maximum.
    """
    pts = vtc(VDD / 2, 0.15)
    peak = snm_extract.snm(pts)[0]
    at_peak = [
        x for x, _ in pts
        if x < VDD / 2 and snm_extract_with_crossings(pts, [0.0, x, x])[1] == peak
    ]
    check(bool(at_peak), "no sample reproduces the low-lobe maximum")
    lo, hi = snm_extract_with_crossings(pts, [at_peak[0], at_peak[0], at_peak[0]])
    check(lo == peak and hi == peak, f"shared sample: got ({lo}, {hi}), want {peak} in both")


def test_read_xy_skips_comments_and_short_rows() -> None:
    """`wrdata` output is parsed leniently but never silently reordered."""
    with tempfile.TemporaryDirectory() as td:
        target = Path(td) / "sweep.txt"
        target.write_text("* comment\n# another\n0.0 3.3\nbroken\n0.5 3.2\n\n1.0 1.5\n")
        pts = snm_extract.read_xy(str(target))
    check(pts == [(0.0, 3.3), (0.5, 3.2), (1.0, 1.5)], f"unexpected parse: {pts}")


def _cli(argv: list[str]):
    """Run the CLI in-process: (exit code, escaped exception, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    saved, sys.argv = sys.argv, ["snm_extract.py", *argv]
    code = exc = None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = snm_extract.main()
    except OSError as caught:
        exc = caught
    finally:
        sys.argv = saved
    return code, exc, out.getvalue(), err.getvalue()


def _expected_lines(label: str, lo: float, hi: float) -> str:
    margin = min(lo, hi)
    return (f"RESULT: {label}_lobe_low_v = {lo:.6f}\n"
            f"RESULT: {label}_lobe_high_v = {hi:.6f}\n"
            f"RESULT: {label}_v = {margin:.6f}\n")


def test_cli_grades_unsorted_single_and_paired_sweeps() -> None:
    """Both CLI modes accept sweeps written in reverse order: each file is
    sorted by input voltage before scoring, and the three labelled lines
    are exactly what `snm()` reports over the sorted curves."""
    label = "read_snm"
    single, mate = vtc(VDD / 2, 0.15), vtc(VDD / 2 + 0.10, 0.15)
    with tempfile.TemporaryDirectory() as td:
        rev = write_sweep(Path(td) / "single_rev.txt", list(reversed(single)))
        code, exc, out, err = _cli([str(rev), label])
        check(code == 0 and exc is None and err == "", f"single: code={code} exc={exc!r} err={err!r}")
        check(out == _expected_lines(label, *snm_extract.snm(single)), f"single output: {out!r}")

        left = write_sweep(Path(td) / "left.txt", list(reversed(single)))
        right = write_sweep(Path(td) / "right.txt", list(reversed(mate)))
        code, exc, out, err = _cli(["--pair", str(left), str(right), label])
        check(code == 0 and exc is None and err == "", f"pair: code={code} exc={exc!r} err={err!r}")
        lo, hi = snm_extract.snm(single, mate)
        check(out == _expected_lines(label, lo, hi), f"pair output: {out!r}")
        check(abs(lo - hi) > 1e-3, f"the asymmetric pair should have unequal lobes, got {lo}, {hi}")


def test_cli_pair_reports_a_signed_monostable_margin() -> None:
    """A paired draw that does not latch is a negative margin and exit 0,
    the same signed result the single-curve mode reports -- not an error."""
    label = "hold_snm"
    curve = vtc(VDD / 2, 1.0)
    with tempfile.TemporaryDirectory() as td:
        left = write_sweep(Path(td) / "left.txt", curve)
        right = write_sweep(Path(td) / "right.txt", list(reversed(curve)))
        code, exc, out, err = _cli(["--pair", str(left), str(right), label])
        check(code == 0 and exc is None and err == "", f"code={code} exc={exc!r} err={err!r}")
        lo, hi = snm_extract.snm(curve, curve)
        check(lo < 0 and hi < 0 and out == _expected_lines(label, lo, hi), f"monostable output: {out!r}")
        code, exc, single_out, err = _cli([str(right), label])
        check(code == 0 and exc is None and err == "" and single_out == out,
              f"single-curve mode: code={code} exc={exc!r} out={single_out!r} err={err!r}")


def test_cli_short_sweep_is_a_result_error() -> None:
    """A sweep with fewer than five points is a RESULT-ERROR on stderr and
    exit 1, naming the file -- both files of a pair, joined by `or`."""
    label = "read_snm"
    curve = vtc(VDD / 2, 0.15)
    with tempfile.TemporaryDirectory() as td:
        good = write_sweep(Path(td) / "good.txt", curve)
        short = write_sweep(Path(td) / "short.txt", curve[:4])
        code, exc, out, err = _cli([str(short), label])
        check(code == 1 and exc is None and out == "", f"single: code={code} exc={exc!r} out={out!r}")
        check(err == f"RESULT-ERROR: {label} -- fewer than 5 data points in {short}\n", f"single stderr: {err!r}")

        code, exc, out, err = _cli(["--pair", str(good), str(short), label])
        check(code == 1 and exc is None and out == "", f"pair: code={code} exc={exc!r} out={out!r}")
        check(err == f"RESULT-ERROR: {label} -- fewer than 5 data points in {good} or {short}\n",
              f"pair stderr: {err!r}")


def test_cli_nan_sweep_coordinate_is_a_result_error() -> None:
    """A NaN input voltage is refused: the axis cannot be ordered, and the
    rows below otherwise grade as a positive margin."""
    label = "read_snm"
    rows = [(0.0, 2.8), (0.4, 2.8), (0.8, 2.4), (1.2, 2.4), (1.6, 0.0),
            (math.nan, 0.0), (2.4, 0.0), (2.8, 0.0)]
    with tempfile.TemporaryDirectory() as td:
        good = write_sweep(Path(td) / "good.txt", vtc(VDD / 2, 0.15))
        bad = write_sweep(Path(td) / "nan.txt", rows)
        expected = f"RESULT-ERROR: {label} -- NaN input voltage in {bad}\n"
        for args in ([str(bad), label], ["--pair", str(good), str(bad), label]):
            code, exc, out, err = _cli(args)
            check(code == 1 and exc is None and out == "", f"{args}: code={code} exc={exc!r} out={out!r}")
            check(err == expected, f"{args} stderr: {err!r}")


def test_cli_missing_file_escapes_as_oserror() -> None:
    """An unreadable sweep is not a RESULT-ERROR on the CLI: it escapes
    `main()` as the OSError itself (a traceback, exit status 1), in
    either mode -- the deck adapter is the caller that converts it."""
    with tempfile.TemporaryDirectory() as td:
        good = write_sweep(Path(td) / "good.txt", vtc(VDD / 2, 0.15))
        missing = Path(td) / "missing.txt"
        for name, argv in (("single", [str(missing), "read_snm"]),
                           ("pair", ["--pair", str(good), str(missing), "read_snm"])):
            code, exc, out, err = _cli(argv)
            check(code is None and isinstance(exc, FileNotFoundError) and out == "" and err == "",
                  f"{name}: code={code} exc={exc!r} out={out!r} err={err!r}")


def test_cli_usage_errors_exit_2() -> None:
    """Argument handling stays in the CLI: a malformed invocation prints
    the usage and exits 2 without reading any sweep."""
    for argv in ([], ["--pair", "left.txt", "label"], ["only-a-file"]):
        code, exc, out, err = _cli(argv)
        check(code == 2 and exc is None and out == "" and err.startswith("usage: snm_extract.py"),
              f"{argv}: code={code} exc={exc!r} out={out!r} err={err!r}")


def test_prepare_sweeps_sorts_and_gates_every_curve() -> None:
    """The one sweep preparation the CLI and the deck adapter share:
    curves come back sorted ascending by input voltage and in path order
    (from `str` or `Path` paths), five points are enough, fewer raise the
    ValueError carrying the diagnostic, and an unreadable file raises
    OSError for the caller to handle."""
    curve = vtc(VDD / 2, 0.15)
    with tempfile.TemporaryDirectory() as td:
        fwd = write_sweep(Path(td) / "fwd.txt", curve)
        rev = write_sweep(Path(td) / "rev.txt", list(reversed(curve)))
        other = write_sweep(Path(td) / "other.txt", list(reversed(vtc(VDD / 2 + 0.10, 0.15))))
        prepared = snm_extract.prepare_sweeps([rev, other])
        xs = [x for x, _ in prepared[0]]
        check(xs == sorted(xs) and len(xs) == len(curve) and xs[0] == 0.0 and abs(xs[-1] - VDD) < 1e-9,
              f"curve not sorted over the sweep: {xs[:3]}...{xs[-2:]}")
        check(prepared[0] == snm_extract.prepare_sweeps([fwd])[0], "sorting must restore the forward order")
        check(prepared[0] == snm_extract.prepare_sweeps([str(rev)])[0], "a str path must grade like a Path")
        check(prepared[1] == snm_extract.prepare_sweeps([other])[0], "curves must come back in path order")
        check(prepared[0] != prepared[1], "two different sweeps graded identically")

        five = write_sweep(Path(td) / "five.txt", curve[:5])
        check(len(snm_extract.prepare_sweeps([five])[0]) == 5, "five points must be accepted")

        short = write_sweep(Path(td) / "short.txt", curve[:4])
        try:
            snm_extract.prepare_sweeps([rev, short])
        except ValueError as exc:
            check(str(exc) == f"fewer than 5 data points in {rev} or {short}", f"diagnostic: {exc!r}")
        else:
            check(False, "a too-short curve must raise ValueError")
        try:
            snm_extract.prepare_sweeps([str(short)])
        except ValueError as exc:
            check(str(exc) == f"fewer than 5 data points in {short}", f"single-file diagnostic: {exc!r}")
        else:
            check(False, "a too-short single curve must raise ValueError")

        try:
            snm_extract.prepare_sweeps([rev, Path(td) / "missing.txt"])
        except OSError:
            pass
        else:
            check(False, "an unreadable file must raise OSError")


def test_prepare_sweeps_accepts_direntry() -> None:
    """A PathLike object's display string need not be its filesystem path."""
    curve = vtc(VDD / 2, 0.15)
    with tempfile.TemporaryDirectory() as td:
        sweep = write_sweep(Path(td) / "sweep.txt", list(reversed(curve)))
        with os.scandir(td) as entries:
            entry = next(entries)
        try:
            prepared = snm_extract.prepare_sweeps([entry])
        except FileNotFoundError as exc:
            raise AssertionError(f"could not read the sweep via its DirEntry: {exc}") from exc
        check(prepared == snm_extract.prepare_sweeps([sweep]), "DirEntry and Path gave different sweeps")


TESTS = [
    test_interp_repeated_coordinates,
    test_interp_nan_uses_first_interval,
    test_symmetric_pair_has_positive_snm,
    test_pair_mode_defaults_to_self_composition,
    test_asymmetry_reduces_the_margin,
    test_monostable_pair_reports_a_negative_margin,
    test_signed_margin_is_continuous_through_the_bifurcation,
    test_steep_vtc_matches_brute_force_square,
    test_steep_symmetric_curve_has_equal_lobes,
    test_shared_midpoint_sample_counts_toward_both_lobes,
    test_read_xy_skips_comments_and_short_rows,
    test_prepare_sweeps_sorts_and_gates_every_curve,
    test_prepare_sweeps_accepts_direntry,
    test_cli_grades_unsorted_single_and_paired_sweeps,
    test_cli_pair_reports_a_signed_monostable_margin,
    test_cli_short_sweep_is_a_result_error,
    test_cli_nan_sweep_coordinate_is_a_result_error,
    test_cli_missing_file_escapes_as_oserror,
    test_cli_usage_errors_exit_2,
]


def main() -> int:
    failures = 0
    for test in TESTS:
        try:
            test()
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {test.__name__}: {exc}")
        else:
            print(f"ok   {test.__name__}")
    if failures:
        print(f"\n{failures} of {len(TESTS)} snm_extract tests failed")
        return 1
    print(f"\nall {len(TESTS)} snm_extract tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
