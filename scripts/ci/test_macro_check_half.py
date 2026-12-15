#!/usr/bin/env python3
"""Tests for the macro's half-array comparison, ``check_half_against_committed``
(issue #796).

``layout/macro/generate.py`` assembles each macro from a 64 x 64 half built by
the array generator and, before wiring anything, asserts the half is columns
0..63 of the committed 64 x 128 array, layer by layer: the reference is clipped
to the half's window and, on every drawing layer, the symmetric difference of
the two sides must be empty. Issue #796 dropped the explicit merges of both
sides before that XOR: KLayout's ``^`` compares each side as the union of its
polygons, so the verdict depends on coverage alone -- not on how either side
is decomposed or whether its polygons overlap. Pinned here on a fixture small
enough to read, with no PDK and no klt (skipped when klayout is absent):

* the fixture -- the reference as abutting boxes, a strap wider than the
  window, a shape beyond the window and two label layers; the half as
  touching child instances with overlapping and exact duplicates and the
  strap's part inside the window as strips -- passes, and passes again with
  the decompositions swapped;
* an uncovered shape added to the half, a shape missing from it, or a
  reference layer the half does not draw once it covers the window, fails
  naming that layer -- the first differing one in drawing order;
* the reference is compared only inside the window, the half whole;
* label layers are neither compared nor counted;
* on seeded random fixtures the check gives the merged comparison's own
  verdict -- an exact copy of it with the two merges kept -- on every case,
  reaching passes and a failure on every layer;
* the committed 64 x 128 array passes on 11 layers against the half the
  generator builds, and an uncovered 5 nm square added to that half on 34/0,
  then on 42/0, fails naming the layer.

Loading ``layout/macro/generate.py`` needs ``klayout``, which it imports at
module level; without it every test here is skipped. Run it under the
generators' interpreter so nothing is skipped:

    uv run --with klayout python3 scripts/ci/test_macro_check_half.py

Run: python3 scripts/ci/test_macro_check_half.py   (or via `npm test`)
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import random
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

GENERATOR = "layout/macro/generate.py"


def differs(lp: tuple[int, int]) -> str:
    return f"half array differs from the committed 64x128 array on {lp}"


if HAS_KLAYOUT:
    import klayout.db as kdb  # noqa: E402

    gen = common.load_module("_sram_macro_check_half_test", GENERATOR)

    REF_TOP, HALF_TOP = "sram_64x128_array", "sram_64x64_half"
    WIN_RIGHT = gen.nm(gen.PB + gen.AW)                # the window's right edge, dbu
    PASSES = "half array == committed 64x128 columns 0..63 on {} layers\n"

    def layout_of(top_name: str, drawing: dict, texts: dict | None = None) -> tuple[kdb.Layout, kdb.Cell]:
        """A dbu-1-nm layout whose top cell ``top_name`` carries ``drawing``, a
        map {(layer, datatype): [(cell, box, offsets), ...]}: ``box`` is a dbu
        rectangle placed at each displacement of ``offsets``, in the top cell
        when ``cell`` is "top", otherwise in a child cell of that name (one
        instance per displacement). ``texts`` maps a layer to the texts its
        top cell carries at the origin."""
        ly = kdb.Layout()
        ly.dbu = 0.001
        top = ly.create_cell(top_name)
        children: dict[str, kdb.Cell] = {}
        for (layer, datatype), entries in drawing.items():
            li = ly.layer(layer, datatype)
            for cell, box, offsets in entries:
                if cell == "top":
                    for dx, dy in offsets:
                        top.shapes(li).insert(kdb.Trans(dx, dy) * kdb.Box(*box))
                    continue
                if cell not in children:
                    children[cell] = ly.create_cell(cell)
                children[cell].shapes(li).insert(kdb.Box(*box))
                for dx, dy in offsets:
                    top.insert(kdb.CellInstArray(children[cell].cell_index(), kdb.Trans(dx, dy)))
        for (layer, datatype), strings in (texts or {}).items():
            for s in strings:
                top.shapes(ly.layer(layer, datatype)).insert(kdb.Text(s, kdb.Trans()))
        return ly, top

    def merged_check(path: str, ly: kdb.Layout, half: kdb.Cell) -> None:
        """``check_half_against_committed`` as it was before issue #796: the
        same window, layer traversal and XOR, with both sides merged first."""
        ref = kdb.Layout()
        ref.read(path)
        rtop = ref.cell(REF_TOP)
        win = kdb.Box(0, -10000, gen.nm(gen.PB + gen.AW), gen.nm(gen.H_ARR) + 10000)
        n = 0
        for lp in sorted({(i.layer, i.datatype) for i in ref.layer_infos()}):
            if lp[1] == 10:
                continue
            ri = ref.find_layer(*lp)
            hi = ly.find_layer(*lp)
            r = kdb.Region(rtop.begin_shapes_rec_touching(ri, win)) & kdb.Region(win)
            h = kdb.Region(half.begin_shapes_rec(hi)) if hi is not None else kdb.Region()
            r.merge()
            h.merge()
            if not (r ^ h).is_empty():
                raise SystemExit(differs(lp))
            n += 1
        print(PASSES.format(n), end="")

    def verdict(fn, *args) -> tuple[str, str]:
        """``fn(*args)``'s verdict: its pass line, or the message it exits with."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                fn(*args)
            except SystemExit as e:
                return "fail", str(e.code)
        return "pass", out.getvalue()

    def generated_half() -> tuple[kdb.Layout, kdb.Cell]:
        """The half as ``build()`` makes it: a dbu-1-nm layout holding ``import_half``'s cell."""
        ly = kdb.Layout()
        ly.dbu = 0.001
        return ly, gen.import_half(ly)

    # The fixture, in dbu. The reference: 30/0 in a child instance, 34/0 as two
    # abutting boxes, a 42/0 strap wider than the window on both sides, and
    # two label layers. The half carries no text (import_half strips it).
    AT = [(0, 0)]
    TILE = (0, 0, 2000, 2000)
    SQUARE = (10000, 10000, 10005, 10005)                     # uncovered, inside the window
    OUTSIDE = ("top", (WIN_RIGHT + 1000, 1000, WIN_RIGHT + 2000, 2000), AT)    # wholly beyond the window
    STRAP = ("top", (-1000, 340000, WIN_RIGHT + 1000, 344000), AT)
    REF = {
        (30, 0): [("child", (0, 0, 8000, 1000), [(1000, 1000)])],
        (34, 0): [("top", (1000, 1000, 5000, 3000), AT), ("top", (5000, 1000, 7000, 3000), AT)],
        (42, 0): [STRAP],
    }
    REF_TEXTS = {(34, 10): ["BL", "BLB"], (42, 10): ["VSS"]}
    # The same coverage: 30/0 in the top cell, 34/0 as three touching instances
    # of one child plus an overlapping duplicate placed twice, the strap's part
    # inside the window as two strips.
    HALF = {
        (30, 0): [("top", (1000, 1000, 9000, 2000), AT)],
        (34, 0): [("tile", TILE, [(1000, 1000), (3000, 1000), (5000, 1000)]),
                  ("top", (1000, 1000, 5000, 3000), AT + AT)],
        (42, 0): [("top", (0, 340000, 200000, 344000), AT), ("top", (200000, 340000, WIN_RIGHT, 344000), AT)],
    }
    LAYERS = ((30, 0), (34, 0), (36, 0), (42, 0))

    def uncovered_cell(rng: random.Random, boxes: list[tuple[int, int, int, int]]) -> tuple[int, int]:
        """The lower-left corner of a 5 nm square on a 500 dbu grid cell that
        no box of ``boxes`` covers, clipped to the window as the reference is."""
        cells = [(i * 500 + 100, j * 500 + 100) for i in range(40) for j in range(40)]
        rng.shuffle(cells)
        return next((x, y) for x, y in cells
                    if not any(xa <= x and x + 5 <= min(xb, WIN_RIGHT) and ya <= y and y + 5 <= yb
                               for xa, ya, xb, yb in boxes))

    def seeded_pair(rng: random.Random) -> tuple[dict, dict]:
        """A random reference -- zero to three boxes per layer on a 500 dbu
        grid, a quarter of them straddling the window's right edge -- and a
        half that redraws each box as touching strips, with exact and
        overlapping duplicates. Every other case carries one defect: an
        uncovered 5 nm square in the half, a strip dropped from it, or a
        reference-only box."""
        ref, half, boxes = {}, {}, {}
        for lp in LAYERS:
            ref[lp], half[lp], boxes[lp] = [], [], []
            for _ in range(rng.randint(0, 3)):
                xa, ya = rng.randrange(0, 40) * 500, rng.randrange(0, 40) * 500
                xb, yb = xa + rng.randint(1, 6) * 500, ya + rng.randint(1, 6) * 500
                if rng.random() < 0.25:
                    xa, xb = WIN_RIGHT - rng.randint(1, 6) * 500, WIN_RIGHT + 1000
                ref[lp].append(("top", (xa, ya, xb, yb), AT))
                xb = min(xb, WIN_RIGHT)
                boxes[lp].append((xa, ya, xb, yb))
                strips = [("top", (x, ya, min(x + 500, xb), yb), AT) for x in range(xa, xb, 500)]
                if rng.random() < 0.5:
                    strips.append(("top", (xa, ya, xb, yb), AT))
                half[lp] += strips
            half[lp] += [s for s in half[lp] if rng.random() < 0.3]
        if rng.random() < 0.5:
            kinds = ["extra", "reference_only"] + (["dropped"] if any(half.values()) else [])
            kind = rng.choice(kinds)
            lp = rng.choice([x for x in LAYERS if half[x]] if kind == "dropped" else LAYERS)
            if kind == "extra":
                x, y = uncovered_cell(rng, boxes[lp])
                half[lp].append(("top", (x, y, x + 5, y + 5), AT))
            elif kind == "dropped":
                half[lp].pop(rng.randrange(len(half[lp])))
            else:
                x, y = uncovered_cell(rng, boxes[lp])
                ref[lp].append(("top", (x, y, x + 500, y + 500), AT))
        return ref, half


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (layout/macro/generate.py imports it)")
class CheckHalf(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.gds = str(Path(self._tmp.name) / "array64.gds")

    def tearDown(self):
        self._tmp.cleanup()

    def run_check(self, ref: dict, half: dict) -> tuple[str, str]:
        """The check's verdict on a half ``half`` against a reference ``ref``
        written to disk as the committed array."""
        layout_of(REF_TOP, ref, REF_TEXTS)[0].write(self.gds)
        ly, cell = layout_of(HALF_TOP, half)
        with mock.patch.object(gen, "ARRAY64_GDS", self.gds):
            return verdict(gen.check_half_against_committed, ly, cell)

    def test_the_fixture_passes_counting_drawing_layers_only(self):
        # the two label layers of the reference are not among the three counted
        self.assertEqual(self.run_check(REF, HALF), ("pass", PASSES.format(3)))

    def test_the_verdict_does_not_depend_on_how_a_side_is_decomposed(self):
        swapped = ({**REF, (34, 0): HALF[(34, 0)]}, {**HALF, (34, 0): REF[(34, 0)]})
        self.assertEqual(self.run_check(*swapped), ("pass", PASSES.format(3)))

    def test_an_uncovered_shape_in_the_half_fails_naming_its_layer(self):
        extra = {**HALF, (34, 0): HALF[(34, 0)] + [("top", SQUARE, AT)]}
        self.assertEqual(self.run_check(REF, extra), ("fail", differs((34, 0))))

    def test_a_shape_missing_from_the_half_fails_naming_its_layer(self):
        tile, duplicate = HALF[(34, 0)]
        short = {**HALF, (34, 0): [(*tile[:2], tile[2][:2]), duplicate]}
        self.assertEqual(self.run_check(REF, short), ("fail", differs((34, 0))))

    def test_the_first_differing_layer_in_drawing_order_is_named(self):
        # the layers visited are the reference's, so it carries 36/0 too
        ref = {**REF, (36, 0): [OUTSIDE]}
        for differing, named in (((34, 0), (42, 0)), (34, 0)), (((36, 0), (42, 0)), (36, 0)):
            with self.subTest(differing=differing):
                half = {**HALF, **{lp: HALF.get(lp, []) + [("top", SQUARE, AT)] for lp in differing}}
                self.assertEqual(self.run_check(ref, half), ("fail", differs(named)))

    def test_the_reference_is_compared_only_inside_the_window(self):
        # 42/0's strap crosses both edges in the fixture; a shape wholly beyond
        # the right edge and the part of a shape beyond it do not count either.
        straddling = ("top", (WIN_RIGHT - 1000, 1000, WIN_RIGHT + 1000, 2000), AT)
        ref = {**REF, (30, 0): [straddling, OUTSIDE], (36, 0): [OUTSIDE]}
        half = {**HALF, (30, 0): [("top", (WIN_RIGHT - 1000, 1000, WIN_RIGHT, 2000), AT)]}
        self.assertEqual(self.run_check(ref, half), ("pass", PASSES.format(4)))

    def test_the_half_is_compared_whole(self):
        beyond = {**HALF, (30, 0): HALF[(30, 0)] + [OUTSIDE]}
        self.assertEqual(self.run_check(REF, beyond), ("fail", differs((30, 0))))

    def test_a_layer_the_half_does_not_draw_passes_while_uncovered(self):
        self.assertEqual(self.run_check({**REF, (36, 0): [OUTSIDE]}, HALF), ("pass", PASSES.format(4)))

    def test_a_layer_the_half_does_not_draw_fails_once_it_covers_the_window(self):
        self.assertEqual(self.run_check({**REF, (36, 0): [("top", SQUARE, AT)]}, HALF),
                         ("fail", differs((36, 0))))

    def test_matches_the_merged_comparison_on_seeded_random_fixtures(self):
        rng = random.Random(796)
        seen = Counter()
        with mock.patch.object(gen, "ARRAY64_GDS", self.gds):
            for case in range(300):
                ref, half = seeded_pair(rng)
                layout_of(REF_TOP, ref, REF_TEXTS)[0].write(self.gds)
                ly, cell = layout_of(HALF_TOP, half)
                with self.subTest(case=case):
                    mine = verdict(gen.check_half_against_committed, ly, cell)
                    self.assertEqual(mine, verdict(merged_check, self.gds, ly, cell))
                seen[mine] += 1
        # the fixtures must reach both verdicts, and a failure on every layer
        self.assertGreater(sum(count for (kind, _), count in seen.items() if kind == "pass"), 0)
        for lp in LAYERS:
            self.assertGreater(seen[("fail", differs(lp))], 0, lp)

    def test_the_committed_array_passes_against_the_generated_half(self):
        ly, half = generated_half()
        self.assertEqual(verdict(gen.check_half_against_committed, ly, half), ("pass", PASSES.format(11)))

    def test_an_uncovered_square_in_the_generated_half_fails_naming_its_layer(self):
        for lp in ((34, 0), (42, 0)):
            with self.subTest(layer=lp):
                ly, half = generated_half()
                half.shapes(ly.find_layer(*lp)).insert(kdb.Box(0, 0, 5, 5))
                self.assertEqual(verdict(gen.check_half_against_committed, ly, half), ("fail", differs(lp)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
