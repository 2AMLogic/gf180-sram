#!/usr/bin/env python3
"""Tests for views/gen_liberty.py (issue #200), on the committed records.

Most change one thing in a record and assert what the generator writes, omits
or refuses. What a correct view holds is tested by ``npm run test:liberty``,
which rebuilds every view from the records, and ``test_check_liberty.py``.

Run: python3 scripts/ci/test_gen_liberty.py   (or via `npm run test`)
"""

from __future__ import annotations

import io
import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager, redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT / "views"))

import check_liberty as cl  # noqa: E402
import check_liberty_sta as st  # noqa: E402
import gen_liberty as gl  # noqa: E402
import lef_syntax  # noqa: E402
import liberty_corner as lc  # noqa: E402
import record_markdown as rm  # noqa: E402
from record_flags import RECORD_ROLES, record_flag  # noqa: E402

TIMING = ROOT / gl.TIMING_RECORD
FIRST_TIMING = ROOT / "sim/macro-timing/records/20261207-002231-6b85c777.md"
PULSE = ROOT / gl.PULSE_RECORD
PULSE_LAYOUT = ROOT / gl.PULSE_RECORD_LAYOUT
SLEW = ROOT / gl.SLEW_RECORD
D_ZERO = ROOT / gl.D_ZERO_RECORD
CAP = ROOT / gl.CAP_RECORD
PAIR = ROOT / gl.PAIR_RECORD
# The DUT revision the records of reference state ("DUT
# `design/netlist/sram_256x32.spice` at `<rev>`"), read from the timing
# record so the "another DUT revision" cases follow a refresh of the records
# (#939) instead of pinning the pre-fix netlist's revision.
DUT_REV = re.search(r"sram_256x32\.spice` at `([0-9a-f]+)`", TIMING.read_text()).group(1)
# The linear input ramp the records of reference state in their stimulus
# clause ("0.1 ns linear ramps (0 to 100 %, ..."), read from the timing record
# so the views' slew figures are held to the ramp that was measured and not to
# a copy of the generator's constant (#2410).
RAMP_NS = Decimal(re.search(r"(\S+) ns linear ramps \(0 to 100 %", TIMING.read_text()).group(1))
# The first timing record is of the netlist before #869's fix, so the
# companions it is generated with are the transition, pulse and `arc_d_zero`
# records of that same revision (the records of reference until #939): the
# generator refuses companions that state another circuit.
FIRST_SLEW = ROOT / "sim/macro-timing/records/20261221-161745-b8267667.md"
FIRST_PULSE = ROOT / "sim/min-clock-pulse/records/20261115-010427-185a422.md"
FIRST_D_ZERO = ROOT / "sim/macro-timing/records/20261221-162319-8bb55827.md"


def deck_line(record: Path, deck: str, cid: str) -> str:
    """`cid`'s row in `deck`'s per-corner table of a record, as the record
    writes the line -- found in the record's own text, through neither the
    generator's reader nor the checker's, so an expectation built from it
    stays an independent reading that follows a refresh of the records (#939)
    instead of pinning one collection's numbers.

    The table is the one under the deck's own heading, and ends at the next
    heading or at the raw pass/fail maps that follow an arc table, whose rows
    begin with the same corner ids. The deck must have one heading and the
    corner one row there: a missing row is refused, never answered from the
    next load's table or from a raw map, and so is a repeated one, which has
    no one line to read or to edit (#2559)."""
    headings, inside, rows = 0, False, []
    for line in record.read_text().splitlines():
        if line.startswith(f"#### `{deck}`"):
            headings, inside = headings + 1, True
        elif re.match(r"#+ |Raw pass/fail maps of ", line):
            inside = False
        elif inside and line.startswith(f"| `{cid}` |"):
            rows.append(line)
    if headings != 1 or len(rows) != 1:
        raise AssertionError(
            f"{record.name}: `{deck}` has {headings} heading(s) and {len(rows)} "
            f"per-corner row(s) for {cid} where one of each was expected"
        )
    return rows[0]


def deck_cells(record: Path, deck: str, cid: str) -> list[str]:
    """The cells of `cid`'s row in `deck`'s per-corner table of a record:
    `deck_line`'s line, split."""
    row = deck_line(record, deck, cid)
    return [cell.strip() for cell in row.strip().strip("|").split("|")]


# The headings a record's per-deck summary table stands between.
SUMMARY = ("### Decks and collection", "### Characterization conditions")


def summary_rows(record: Path) -> dict[str, str]:
    """The lines of a record's "Decks and collection" table by the deck each
    names, as the record writes them and in its order -- split, like
    `deck_cells`, from the record's own text, through neither the generator's
    reader nor the checker's. A fixture that changes a deck's counts or
    status takes the line it replaces from here and keeps the change itself
    literal, so no test pins the elapsed minutes that end the line: no reader
    uses them and every refresh of the records moves them (#2374). A deck
    named by two rows has no one line to edit, and is refused."""
    text = record.read_text()
    start = text.index(SUMMARY[0])
    rows: dict[str, str] = {}
    for line in text[start : text.index(SUMMARY[1], start)].splitlines():
        named = re.match(r"\| `([^`]+)` \|", line)
        if not named:
            continue
        if named[1] in rows:
            raise AssertionError(f"{record.name}: two summary rows name `{named[1]}`")
        rows[named[1]] = line
    return rows


def q_values(record: Path, decks, cid: str, column: int) -> list[str]:
    """What a view states for `cid` from one column of a record's CLK-to-Q or
    transition decks, one value per load: the largest end of each cell. A
    transition cell is one span. A CLK-to-Q cell whose bits crossed twice
    prints the first crossing's span in front of the last crossing's, and the
    view states the last crossing's (`views/README.md`)."""
    return [deck_cells(record, deck, cid)[column].rsplit("..", 1)[1] for deck in decks]


def values(numbers: list[str]) -> str:
    """One Liberty `values` attribute, without its semicolon."""
    return 'values ("' + ", ".join(numbers) + '")'


# In a CLK-to-Q or transition row the rise is the third cell and the fall
# the fourth, after the corner id and the `klt sim` status.
RISE, FALL = 2, 3
TT, SLOW = "tt_25c_3.30v", "ss_125c_2.97v"
# What `tt_25c_3.30v`'s view states for the falling CLK-to-Q delay at both
# loads.
TT_FALL = q_values(TIMING, gl.CLKQ_LOAD_PF, TT, FALL)
try:
    HAS_STA = bool(shutil.which("openroad")) and st.tech_lef().is_file()
except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
    HAS_STA = False

# views/sram_256x32.lef's SIZE 676.530 BY 611.625 um: the macro's 3.6 um margin
# inside its left and right edges included (issue #867).
AREA = "413782.6612"


def generator_args(
    out: Path, timing: Path, pulse: Path, slew: Path, d_zero: Path | None = None
) -> list[str]:
    """The generator's arguments for one run into `out`; `d_zero` overrides
    the committed `arc_d_zero` record, which the generator reads when none is
    given. `Scratch.gen`, `Scratch.assert_fails` and the checker tests'
    baseline pass them to `main` in process, through `cli`: the generator is
    imported already, and an interpreter of its own per mutated record would
    only import it again (#2407). The tests that run the script itself still
    start one, and so does every `--fresh` regeneration but those the
    freshness test answers with the two runs of its clean check (#2640)."""
    return (
        [
            "--out-dir",
            str(out),
            "--timing-record",
            str(timing),
            "--pulse-record",
            str(pulse),
            "--slew-record",
            str(slew),
        ]
        + ([] if d_zero is None else ["--d-zero-record", str(d_zero)])
    )


def cli(module, *argv) -> tuple[int, str]:
    """``(exit status, stdout)`` of one in-process run of a CLI's ``main``."""
    said = io.StringIO()
    with redirect_stdout(said):
        rc = module.main([str(a) for a in argv])
    return rc, said.getvalue()


def decoded_header(text: str) -> str:
    """Unwrap the Liberty header and decode its percent-encoded citations."""
    lines = text[: text.index(" */")].splitlines()[1:]
    return unquote(" ".join(line[3:] for line in lines))


@contextmanager
def read_opens(
    select: Callable[[Path], bool], swapped: tuple[Path, bytes] | None = None
) -> Iterator[list[Path]]:
    """While the block runs, the paths `select` accepts among the files
    opened through ``read_text`` or ``read_bytes``, in order. `swapped` is
    ``(path, clean bytes)``: the path has the clean bytes written back just
    before its second open, so a checker that opens it again finds them and
    one that keeps its first read does not."""
    opens: list[Path] = []
    read_text, read_bytes = Path.read_text, Path.read_bytes

    def opened(self: Path, read, *args, **kwargs):
        if swapped is not None and self == swapped[0] and opens.count(self) == 1:
            swapped[0].write_bytes(swapped[1])
        if select(self):
            opens.append(self)
        return read(self, *args, **kwargs)

    with (
        mock.patch.object(
            Path, "read_text", lambda self, *a, **k: opened(self, read_text, *a, **k)
        ),
        mock.patch.object(
            Path, "read_bytes", lambda self, *a, **k: opened(self, read_bytes, *a, **k)
        ),
    ):
        yield opens


@contextmanager
def coverage_reads(out: Path) -> Iterator[list[Path]]:
    """While the block runs, every open of the coverage report delivered
    under `out` (a regeneration's own scratch copy is not it)."""
    with read_opens(lambda p: p == out / gl.COVERAGE_REPORT) as reads:
        yield reads


@contextmanager
def regenerations(
    *replayed: dict[str, bytes],
) -> Iterator[list[tuple[dict[str, str], dict[str, bytes]]]]:
    """While the block runs, one entry per generator subprocess the checker
    ran: the record each flag gave it, and the bytes it wrote by their path
    under its scratch out-dir. Given `replayed`, the outputs of earlier runs,
    no generator starts: each launch in turn finds the next of them written
    under its scratch out-dir instead, and a launch past the last fails."""
    runs: list[tuple[dict[str, str], dict[str, bytes]]] = []
    run = subprocess.run

    def ran(cmd, *args, **kwargs):
        if cmd[1] != str(cl.GENERATOR):
            return run(cmd, *args, **kwargs)
        flags = dict(zip(cmd[2::2], cmd[3::2], strict=True))
        scratch = Path(flags.pop("--out-dir"))
        if not replayed:
            proc = run(cmd, *args, **kwargs)
        else:
            for name, written in replayed[len(runs)].items():
                (scratch / name).parent.mkdir(parents=True, exist_ok=True)
                (scratch / name).write_bytes(written)
            proc = subprocess.CompletedProcess(cmd, 0, "", "")
        runs.append((flags, files_under(scratch)))
        return proc

    with mock.patch.object(subprocess, "run", ran):
        yield runs


def files_under(directory: Path) -> dict[str, bytes]:
    """The bytes of every file under `directory`, by its path inside it."""
    return {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


class Scratch(unittest.TestCase):
    """A scratch directory, and `rewritten`: a copy of a record with edits
    applied once each (within one deck's section when asked), written into
    the scratch directory -- never beside the append-only record itself."""

    def setUp(self):
        # Scratch records exercise absolute citations. Tests for relative
        # citations create their own directory inside ROOT.
        parent = Path(tempfile.gettempdir()).resolve()
        self._tmp = tempfile.TemporaryDirectory(
            dir=ROOT.parent if parent.is_relative_to(ROOT) else parent
        )
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.n = 0

    def rewritten(
        self,
        src: Path,
        edits: list[tuple[str, str]],
        section: tuple[str, str] | None = None,
    ) -> Path:
        text = src.read_text()
        a, b = (
            (text.index(section[0]), text.index(section[1]))
            if section
            else (0, len(text))
        )
        body = text[a:b]
        for old, new in edits:
            if body.count(old) != 1:
                raise AssertionError(
                    f"{src.name}: {old!r} occurs {body.count(old)} times where one was expected"
                )
            if old == new:
                raise AssertionError(f"{src.name}: the edit of {old!r} changes nothing")
            body = body.replace(old, new, 1)
        self.n += 1
        dest = self.tmp / f"mutated-{self.n}-{src.name}"
        dest.write_text(text[:a] + body + text[b:])
        return dest

    def gen(
        self,
        timing: Path = TIMING,
        pulse: Path = PULSE,
        slew: Path = SLEW,
        name: str = "out",
        d_zero: Path | None = None,
    ) -> Path:
        out = self.tmp / name
        rc, said = cli(gl, *generator_args(out, timing, pulse, slew, d_zero))
        self.assertEqual(rc, 0, said)
        return out

    def assert_fails(
        self,
        timing: Path,
        pulse: Path,
        *words: str,
        slew: Path = SLEW,
        d_zero: Path | None = None,
    ) -> None:
        self.n += 1
        out = self.tmp / f"must-fail-{self.n}"
        rc, said = cli(gl, *generator_args(out, timing, pulse, slew, d_zero))
        self.assertEqual(rc, 1, said)
        for word in words:
            self.assertIn(word, said)
        self.assertFalse(out.exists())

    def d_zero_without(
        self, cid: str = "ss_25c_3.30v", sweep: str | None = None
    ) -> Path:
        """The committed `arc_d_zero` record with `cid`'s sweep not collected
        and the summary agreeing or, given `sweep`, still measured with that
        status where `complete` stood: either way the row is not a clean
        PASS, so the corner ships without the deck's two tables."""
        row = deck_line(D_ZERO, "arc_d_zero", cid)
        if sweep is not None:
            return self.rewritten(
                D_ZERO, [(row, row.replace("| complete |", f"| {sweep} |"))], ARC_D_ZERO
            )
        mutated = self.rewritten(
            D_ZERO,
            [
                (
                    row,
                    f"| `{cid}` | not collected (lost_shard) | not collected | not collected |",
                )
            ],
            ARC_D_ZERO,
        )
        return self.rewritten(
            mutated,
            [("| 27 / 27 | pass 27 |", "| 26 / 27 | pass 26, not collected 1 |")],
        )

    def single_omission(self) -> Path:
        """The committed record with `ss_25c_3.30v`'s `arc_wen` sweep not
        collected and the summary agreeing: 26 corners ship, that one is
        omitted with the cells of its own row."""
        cid = "ss_25c_3.30v"
        mutated = self.rewritten(
            TIMING,
            [
                (
                    row_text(wen_cells(cid)),
                    f"| `{cid}` | not collected (lost_shard) | not collected | not collected |",
                ),
            ],
            WEN_TABLE,
        )
        summary = summary_rows(TIMING)["arc_wen"]
        return self.rewritten(
            mutated,
            [
                (
                    summary,
                    summary.replace(
                        "27 / 27 | pass 27", "26 / 27 | pass 26, not collected 1"
                    ),
                )
            ],
        )


def coverage(out: Path) -> dict:
    return json.loads((out / gl.COVERAGE_REPORT).read_text())


RECORDS = {role: ROOT / getattr(gl, role.upper()) for role in RECORD_ROLES}


def check(out: Path, *flags: str, **records: Path | None) -> list[str]:
    """The checker's FAIL lines for the views under `out`."""
    given = [a for role, path in records.items() if path for a in (record_flag(f"{role}_record"), path)]
    rc, said = cli(cl, "--out-dir", out, *flags, *given)
    failed = [line.removeprefix("FAIL: ") for line in said.splitlines() if line.startswith("FAIL: ")]
    assert bool(rc) == bool(failed), said
    return failed


def diagnostics(
    out: Path,
    timing: Path,
    pulse: Path,
    d_zero: Path | None = None,
    slew: Path | None = None,
) -> list[str]:
    """The checker's diagnostics for the views under `out`, without the PASS
    line a clean run pairs with them; `d_zero` and `slew` override the
    `arc_d_zero` and transition records the coverage report names."""
    return check(out, timing=timing, pulse=pulse, d_zero=d_zero, slew=slew)


ARC_D, ARC_WEN = "#### `arc_d`", "#### `arc_wen`"
# The timing record's `arc_wen` per-corner table, from the deck's heading to
# its raw maps: where a fixture that changes one corner's row looks for it.
WEN_TABLE = (ARC_WEN, "Raw pass/fail maps of `arc_wen`")
# The `arc_d_zero` record's per-corner table (issue #840).
ARC_D_ZERO = ("#### `arc_d_zero`", "Raw pass/fail maps of `arc_d_zero`")
# In a setup/hold row the setup bracket is the third cell and the hold
# bracket the fourth, after the corner id and the sweep status.
SETUP, HOLD = 2, 3


def bracket_ends(cell: str) -> tuple[str, str]:
    """The open and the closed end of a clean setup or hold bracket cell, each
    as a view states a number: the record's two decimals without its plus
    sign. (`setup_ends` keeps the record's own text, for a fixture that
    rewrites a row.)"""
    ends = re.fullmatch(r"\+?(-?\d+\.\d\d) < T_(?:su|h) <= \+?(-?\d+\.\d\d) ns", cell)
    if not ends:
        raise AssertionError(f"{cell!r} is not a clean setup or hold bracket")
    return ends[1], ends[2]


# `tt_25c_3.30v`'s `arc_d_zero` row, read from the record so the `D` fixtures
# follow a re-measurement instead of pinning one collection's numbers (#2468).
TT_D_ZERO = deck_cells(D_ZERO, "arc_d_zero", TT)
D_BLOCK = ("    bus (D)", "    bus (WEN)")
CLK_BLOCK = ("    pin (CLK)", "    bus (D)")
WEN_BLOCK = ("    bus (WEN)", "    bus (Q)")


def row_text(cells: list[str]) -> str:
    """One table row of a record, as the records write it from `cells`."""
    return "| " + " | ".join(cells) + " |"


def d_zero_section_as(heading: str) -> str:
    """The committed `arc_d_zero` section -- heading, note and per-corner
    table, up to its raw maps -- under `heading`, with `TT`'s sweep and
    brackets replaced by `SLOW`'s: a second table that conflicts with the
    deck's own at one corner, whatever the records measure (#2589)."""
    text = D_ZERO.read_text()
    section = text[text.index(ARC_D_ZERO[0]) : text.index(ARC_D_ZERO[1])]
    slow = deck_cells(D_ZERO, "arc_d_zero", SLOW)
    if slow[SETUP] == TT_D_ZERO[SETUP]:
        raise AssertionError(f"{TT} and {SLOW} have one arc_d_zero setup bracket")
    row = deck_line(D_ZERO, "arc_d_zero", TT)
    if section.count(row) != 1 or section.count(ARC_D_ZERO[0]) != 1:
        raise AssertionError(f"{D_ZERO.name}: the arc_d_zero section is not the one relied on")
    return section.replace(ARC_D_ZERO[0], heading).replace(
        row, row_text([f"`{TT}`", *slow[1:]])
    )


def wen_cells(cid: str, record: Path = TIMING) -> list[str]:
    """The cells of `cid`'s row in the `arc_wen` table of a timing record --
    the committed one when none is given -- for a fixture that puts one fault
    into that row. They are read through `deck_cells`, so a refresh of the
    record (#1013) moves the fixture with its brackets: a copied row stopped
    matching before its fault was applied (#2442). The sweep must be
    complete, so that the fault is the row's only one."""
    cells = deck_cells(record, "arc_wen", cid)
    if cells[1] != "complete":
        raise AssertionError(
            f"{record.name}: the arc_wen sweep of {cid} is {cells[1]!r}, not complete"
        )
    return cells


def setup_ends(cell: str) -> tuple[str, str]:
    """The open and the closed end of a clean setup bracket cell, each as the
    record writes it."""
    ends = re.fullmatch(r"(\S+) < T_su <= (\S+) ns", cell)
    if not ends:
        raise AssertionError(f"{cell!r} is not a clean setup bracket")
    return ends[1], ends[2]


def d_zero_tables(entry: dict) -> list[dict]:
    """The tables of one coverage entry written from the `arc_d_zero` deck."""
    return [t for t in entry["tables"] if gl.D_ZERO_DECK in t["deck"]]


# The PASS line the checker's CLI prints, by shipped and omitted counts, and
# what `--fresh` appends to it.
PASS_LINE = (
    "PASS: {0} Liberty views and their coverage report hold what the records give; {1} corner(s) omitted\n"
)
FRESH = "; a regeneration is byte-identical\n"


def view_pair(text: str) -> tuple[int, int]:
    """The ``CLK`` (high, low) widths one Liberty text states."""
    clk = text[text.index("    pin (CLK)") : text.index("    bus (D)")]
    return tuple(
        int(Decimal(re.search(table + r' \(scalar\) \{\s*values \("([\d.]+)"\)', clk).group(1)))
        for table in ("rise_constraint", "fall_constraint")
    )


def graded_fail() -> dict[str, set[tuple[int, int]]]:
    """``{view file name: pairs graded FAIL there}``, split from the pair
    record's own text through neither reader: the failing rows of its
    per-corner table."""
    out: dict[str, set[tuple[int, int]]] = {}
    for line in PAIR.read_text().splitlines():
        m = re.match(r"\| `(\w+)/([\d.]+)V/(-?\d+)C` \| (\d+) / (\d+) ns \|", line)
        if not m:
            continue
        process, volt, temp, high, low = m.groups()
        cid = next(
            corner_id
            for p, t, v in gl.corners()
            if (p, t, Decimal(v)) == (process, temp, Decimal(volt))
            for corner_id in [gl.corner_id(p, t, v)]
        )
        name = f"sram_256x32__{gl.liberty_corner(cid)}.lib"
        out[name] = {(int(high), int(low))} if "**FAIL**" in line else set()
    return out


class SummaryRowsTest(Scratch):
    """`summary_rows`, which the fixtures take a record's summary lines from
    (#2374)."""

    def test_the_rows_are_the_record_s_lines_by_deck_and_a_deck_named_twice_is_refused(self):
        """The rows are the whole table under "Decks and collection", line
        for line and in the record's order, each under the one deck it names.
        A second row for a deck is refused, not chosen between: `rewritten`
        would find the first exactly once and edit it, and leave the other
        standing."""
        for record in (TIMING, SLEW, D_ZERO, FIRST_TIMING):
            with self.subTest(record.name):
                rows = summary_rows(record)
                self.assertIn("|\n" + "\n".join(rows.values()) + "\n\n", record.read_text())
                for deck, row in rows.items():
                    self.assertTrue(row.startswith(f"| `{deck}` | "), row)
        row = summary_rows(SLEW)["clkq_slew_c20"]
        again = row.replace("27 / 27 | pass 27", "26 / 27 | pass 26, not collected 1")
        twice = self.rewritten(SLEW, [(row + "\n", row + "\n" + again + "\n")])
        with self.assertRaisesRegex(AssertionError, "two summary rows name `clkq_slew_c20`"):
            summary_rows(twice)


class DeckLineTest(Scratch):
    """`deck_line`, the one lookup the fixtures take a per-corner row from,
    and `deck_cells`, its cells (#2559)."""

    def test_the_line_is_the_one_row_of_its_deck_s_table_and_a_missing_or_repeated_row_is_refused(self):
        """The lines of the ratified corners are, in matrix order, the whole
        body of the first table under their deck's heading, for every deck
        the fixtures read, and each rejoins from its cells, so a fixture may
        edit either form. A row taken out of the first of a record's tables,
        or standing there twice (verbatim, or with another last cell), is
        refused by record, deck and corner, while the text below the table
        still has a row for that corner: the next load's, or the deck's raw
        maps, which a search to the end of the record answered from. So
        `q_values` states no delay for a load whose row is gone, and a deck
        the record has no table of, or two of, is refused too."""
        for record, decks in (
            (TIMING, gl.TIMING_DECKS),
            (SLEW, gl.SLEW_DECKS),
            (FIRST_SLEW, gl.SLEW_DECKS),
            (D_ZERO, (gl.D_ZERO_DECK,)),
        ):
            for deck in decks:
                with self.subTest(record=record.name, deck=deck):
                    lines = [deck_line(record, deck, cid) for cid in gl.corner_ids()]
                    under = record.read_text().split(f"#### `{deck}`", 1)[1]
                    body = under.split("\n|---", 1)[1].split("\n\n", 1)[0]
                    self.assertEqual(lines, body.splitlines()[1:])
                    self.assertEqual(
                        lines,
                        [row_text(deck_cells(record, deck, cid)) for cid in gl.corner_ids()],
                    )
        for record, deck, end in (
            (TIMING, "clkq_c20", "#### `clkq_c100`"),
            (SLEW, "clkq_slew_c20", "#### `clkq_slew_c100`"),
            (TIMING, "arc_d", "Raw pass/fail maps of `arc_d`"),
            (D_ZERO, "arc_d_zero", ARC_D_ZERO[1]),
        ):
            row = deck_line(record, deck, TT)
            other = row_text([*deck_cells(record, deck, TT)[:-1], "n/a"])
            for fault, instead, count in (
                ("removed", "", 0),
                ("twice", row + "\n" + row + "\n", 2),
                ("twice, with another last cell", row + "\n" + other + "\n", 2),
            ):
                with self.subTest(record=record.name, deck=deck, fault=fault):
                    bad = self.rewritten(
                        record, [(row + "\n", instead)], (f"#### `{deck}`", end)
                    )
                    self.assertIn(f"\n| `{TT}` | ", bad.read_text().split(end, 1)[1])
                    refused = re.escape(
                        f"{bad.name}: `{deck}` has 1 heading(s) and {count} "
                        f"per-corner row(s) for {TT} where one of each was expected"
                    )
                    for read in (deck_line, deck_cells):
                        with self.assertRaisesRegex(AssertionError, refused):
                            read(bad, deck, TT)
                    self.assertEqual(deck_line(bad, deck, SLOW), deck_line(record, deck, SLOW))
        without = self.rewritten(TIMING, [(deck_line(TIMING, "clkq_c20", TT) + "\n", "")])
        with self.assertRaisesRegex(
            AssertionError, re.escape("`clkq_c20` has 1 heading(s) and 0 per-corner row(s)")
        ):
            q_values(without, gl.CLKQ_LOAD_PF, TT, RISE)
        with self.assertRaisesRegex(
            AssertionError, re.escape(f"{SLEW.name}: `clkq_c20` has 0 heading(s) and 0 per-corner row(s)")
        ):
            deck_line(SLEW, "clkq_c20", TT)
        twice = self.rewritten(SLEW, [("#### `clkq_slew_c100`", "#### `clkq_slew_c20`")])
        with self.assertRaisesRegex(
            AssertionError, re.escape(f"{twice.name}: `clkq_slew_c20` has 2 heading(s) and 2 per-corner row(s)")
        ):
            deck_line(twice, "clkq_slew_c20", TT)


class WenCellsTest(Scratch):
    """`wen_cells` and `setup_ends`, which the fixtures that put one fault
    into an `arc_wen` row take that row and its setup bracket from (#2442)."""

    def test_the_cells_are_the_record_s_row_and_a_row_already_at_fault_is_refused(self):
        """The cells rejoin to a line the record's `arc_wen` table has once,
        and the setup cell is its two ends around the sweep's marker. A sweep
        that is not complete and a setup cell that is not a clean bracket are
        refused, not edited: the fixture's fault would not be the row's only
        one."""
        table = TIMING.read_text()
        table = table[table.index(WEN_TABLE[0]) : table.index(WEN_TABLE[1])]
        for cid in ("ff_-40c_2.97v", "ss_25c_3.30v"):
            with self.subTest(cid):
                cells = wen_cells(cid)
                self.assertEqual(table.count(row_text(cells) + "\n"), 1)
                self.assertEqual(" < T_su <= ".join(setup_ends(cells[2])) + " ns", cells[2])
        with self.assertRaisesRegex(
            AssertionError,
            r"the arc_wen sweep of ss_25c_3\.30v is 'not collected \(lost_shard\)', not complete",
        ):
            wen_cells("ss_25c_3.30v", self.single_omission())
        for cell in (
            "not collected",
            "-0.40 < T_h <= -0.30 ns",
            "-0.40 < T_su <= -0.30 ns [unmeasured at +0.4]",
        ):
            with self.subTest(cell), self.assertRaisesRegex(
                AssertionError, "is not a clean setup bracket"
            ):
                setup_ends(cell)


class ClkPairTest(Scratch):
    """The two ``CLK`` widths of a view are read by a timing tool as usable
    together (issue #1104)."""

    def test_no_shipped_view_states_a_pair_graded_fail(self):
        failed = graded_fail()
        self.assertEqual(len(failed), 27)
        self.assertEqual(sum(bool(f) for f in failed.values()), 9)
        for name, pairs in failed.items():
            with self.subTest(corner=name):
                self.assertNotIn(view_pair((ROOT / "views/liberty" / name).read_text()), pairs)

    def test_each_corner_states_a_pair_recorded_passing(self):
        """The corner's two minima where they pass together, else 8 / 6 ns,
        and 10 / 6 ns at the one corner where that fails too."""
        out = self.gen()
        failed = graded_fail()
        for entry in coverage(out)["shipped"]:
            name = Path(entry["file"]).name
            clk = [t for t in entry["tables"] if t["pin"] == "CLK"]
            minima = tuple(int(t["record"][0].split()[0]) for t in clk)
            basis, want = "stated_pair", minima
            if failed[name]:
                basis, want = "common_pair", (8, 6)
            if entry["corner_id"] == SLOW:
                basis, want = "sweep_point", (10, 6)
            with self.subTest(corner=name):
                self.assertEqual(clk[0]["pair"]["basis"], basis)
                self.assertEqual(view_pair((out / entry["file"]).read_text()), want)

    def test_a_supply_a_record_spells_its_own_way_is_cited_as_spelled(self):
        """A row label names a corner by its process and temperature as the
        corner id writes them and by its supply as a number, so a record may
        spell a supply its own way (`02.970V`): the generator joins such a
        row to the matrix by millivolts (#585) and cites it as spelled, and
        the checker reads the row under that spelling (#2626). Against the
        committed pulse record, the citation is not that record's label."""
        cid, own, respelled = "tt_25c_2.97v", "tt/2.970V/25C", "tt/02.970V/25C"
        row = f"| `{own}` |"
        pulse_as, pair_as = (
            self.rewritten(record, [(row, f"| `{respelled}` |")]) for record in (PULSE, PAIR)
        )
        out = self.tmp / "respelled"
        rc, said = cli(gl, "--out-dir", out, "--pulse-record", pulse_as, "--pair-record", pair_as)
        self.assertEqual(rc, 0, said)
        entry = next(s for s in coverage(out)["shipped"] if s["corner_id"] == cid)
        self.assertEqual(
            [t["record_corner"] for t in entry["tables"] if t["pin"] == "CLK"],
            [[respelled], [respelled]],
        )
        self.assertEqual(view_pair((out / entry["file"]).read_text()), (8, 6))
        self.assertEqual(check(out), [])
        self.assertEqual(
            check(out, pulse=PULSE),
            [
                f"{cid}.tables[{at}].record_corner[0] is {respelled}, the records give {own}"
                for at, t in enumerate(entry["tables"])
                if t["pin"] == "CLK"
            ],
        )

    def test_a_pair_that_newly_fails_is_no_longer_written(self):
        """A superseding record that fails a corner's minima moves that view
        to 8 / 6 ns, and the views written from the old one are refused."""
        old = self.gen()
        record = self.rewritten(
            PAIR,
            [
                (
                    "| `tt/3.300V/25C` | 6 / 4 ns | `h06_l04_blload` | **PASS** |",
                    "| `tt/3.300V/25C` | 6 / 4 ns | `h06_l04_blload` | **FAIL** |",
                )
            ],
        )
        out = self.tmp / "superseded"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "views/gen_liberty.py"), "--out-dir", str(out), "--pair-record", str(record)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(view_pair((out / gl.LIB_SUBDIR / "sram_256x32__tt_025C_3v30.lib").read_text()), (8, 6))
        rc, said = cli(cl, "--out-dir", old, "--pair-record", record)
        self.assertEqual(rc, 1)
        self.assertIn("are not recorded passing together at tt_25c_3.30v", said)

    def test_a_pair_record_that_hides_a_failure_is_refused(self):
        """8 / 6 ns is read at a corner only while every one of that run's
        failures is a row of the per-corner table."""
        record = self.rewritten(
            PAIR, [("| 8 / 6 ns | 27 | 26 | 1 | 0 |", "| 8 / 6 ns | 27 | 25 | 2 | 0 |")]
        )
        with self.assertRaisesRegex(gl.RecordError, "does not show which corners pass"):
            gl.parse_pairs(record)
        self.assertFalse(cl.Expected({**RECORDS, "pair_record": record}).common)

    def test_a_pair_row_from_another_variant_is_refused(self):
        """A row's verdict is the verdict of the run its variant cell names,
        so the cell must be the tag of the row's own widths at the
        layout-derived load, whichever of the four pairs the row states and
        whether it passed or failed (#2681). With only that cell changed,
        each reader refuses each of the 27 rows under each of the other
        three pair variants and under its own tag without the load suffix,
        which names the 20 fF stand-in's deck. The rows and the tags are the
        record's own, split from its text through neither reader."""
        rows = re.findall(
            r"^(\| `[^`]+` \| (\d+ / \d+ ns) \| )`(h\d+_l\d+)_blload`( \| \*\*(PASS|FAIL)\*\* \|)",
            PAIR.read_text(),
            re.MULTILINE,
        )
        tags = sorted({tag for _, _, tag, _, _ in rows})
        self.assertEqual((len(rows), len(tags)), (27, 4))
        self.assertEqual({verdict for *_, verdict in rows}, {"PASS", "FAIL"})
        refused = 0
        for before, clock, own, after, _verdict in rows:
            want = re.escape(f"a row stating {clock} is not from `{own}_blload`")
            for named in [f"{tag}_blload" for tag in tags if tag != own] + [own]:
                record = self.rewritten(
                    PAIR, [(f"{before}`{own}_blload`{after}", f"{before}`{named}`{after}")]
                )
                with self.subTest(row=before, variant=named):
                    with self.assertRaisesRegex(gl.RecordError, want):
                        gl.parse_pairs(record)
                    refused += 1
        self.assertEqual(refused, 27 * 3 + 27)

    def test_a_failed_pair_is_not_passed_on_the_tag_of_the_run_that_passed(self):
        """`tt_25c_2.97v` fails its 6 / 4 ns minima and passes the 8 / 6 ns
        run, so its view states 8 / 6 ns. A record that keeps the corner's
        6 / 4 ns widths but carries the 8 / 6 ns run's tag and a PASS would
        have the failed clock written as this corner's pair (#2681): the
        generator writes nothing from it, and the checker does not read the
        views against it."""
        old = self.gen()
        view = old / gl.LIB_SUBDIR / "sram_256x32__tt_025C_2v97.lib"
        self.assertEqual(view_pair(view.read_text()), (8, 6))
        record = self.rewritten(
            PAIR,
            [
                (
                    "| `tt/2.970V/25C` | 6 / 4 ns | `h06_l04_blload` | **FAIL** |",
                    "| `tt/2.970V/25C` | 6 / 4 ns | `h08_l06_blload` | **PASS** |",
                )
            ],
        )
        refusal = "a row stating 6 / 4 ns is not from `h06_l04_blload`"
        out = self.tmp / "wrong-clock"
        rc, said = cli(gl, "--out-dir", out, "--pair-record", record)
        self.assertEqual(rc, 1, said)
        self.assertIn(refusal, said)
        self.assertFalse(out.exists())
        rc, said = cli(cl, "--out-dir", old, "--pair-record", record)
        self.assertEqual(rc, 1, said)
        self.assertIn("is not graded by its own run", said)
        self.assertNotIn("PASS:", said)

    def test_a_sweep_point_graded_fail_is_not_written(self):
        """A point of the sweep is passed over at a corner whose own stated
        pair it is, once the pair record grades that pair FAIL there."""

        def row(high: int, low: int) -> dict:
            return {
                axis: {
                    "minimum_ns": width,
                    "map": " ".join(f"{w}:{'P' if w >= width else 'F'}" for w in (4, 6, 8, 10)),
                }
                for axis, width in (("high", high), ("low", low))
            }

        def chosen(passed: bool, layout: dict) -> dict:
            pairs = {"c": {"stated": (10, 6), "passed": passed, "common_passed": True}}
            return gl.choose_pair("c", row(10, 6), layout, pairs)

        self.assertEqual(
            chosen(True, row(10, 6)), {"basis": "stated_pair", "high": "10.00", "low": "6.00"}
        )
        self.assertEqual(
            chosen(False, row(10, 6)), {"basis": "sweep_point", "high": "10.00", "low": "10.00"}
        )
        # The layout-load sweep fails 10 ns high, so no other point is left.
        with self.assertRaisesRegex(gl.RecordError, "^c: no CLK pair recorded as passing"):
            chosen(False, row(12, 6))


class GeneratorTest(Scratch):
    def test_committed_records_ship_every_corner_and_the_checker_passes(self):
        out = self.gen()
        report = coverage(out)
        names = sorted(p.name for p in (out / gl.LIB_SUBDIR).glob("*.lib"))
        self.assertEqual(
            names,
            sorted(f"sram_256x32__{gl.liberty_corner(c)}.lib" for c in gl.corner_ids()),
        )
        self.assertEqual(
            (
                report["shipped_count"],
                report["omitted_count"],
                report["ratified_corners"],
            ),
            (27, 0, 27),
        )
        self.assertEqual(diagnostics(out, TIMING, PULSE), [])
        # One ramp is behind every slew figure (#2410). The index of the Q
        # tables, as each coverage entry lists it for its own file:
        q_slews = {
            Path(entry["file"]).name: [
                Decimal(i) for t in entry["tables"] if t["template"] == "clk_to_q" for i in t["index_1"]
            ]
            for entry in report["shipped"]
        }
        for name in names:
            header = decoded_header((out / gl.LIB_SUBDIR / name).read_text(encoding="ascii"))
            self.assertIn("CLK widths are one pair (issue #1104)", header, name)
            self.assertIn("every wider clock passes, and that is not shown.", header, name)
            self.assertIn("spec/clock-pulse-bound-decision.md", header, name)
            # The header states the records' ramp, the slew it gives for it is
            # the 10 % to 90 % interval of that linear ramp (0.8 of it), and
            # all four Q tables are indexed at that slew.
            stated = re.search(
                r"(\S+) ns linear input ramps \((\S+) ns at this library's 10-90 % slew thresholds\)", header
            )
            self.assertIsNotNone(stated, name)
            ramp, slew = (Decimal(number) for number in stated.groups())
            self.assertEqual(ramp, RAMP_NS, name)
            self.assertEqual(slew, RAMP_NS * Decimal("0.8"), name)
            self.assertEqual(q_slews[name], [slew] * 4, name)
        # The report describes that ramp and that index once for all corners.
        self.assertEqual(
            report["characterization"]["input_slew_ns"],
            {"index": gl.INPUT_SLEW_NS, "bench": f"{RAMP_NS} ns linear ramp, 0 to 100 % of VDD"},
        )
        self.assertEqual(Decimal(gl.INPUT_SLEW_NS), RAMP_NS * Decimal("0.8"))
        self.assertEqual(
            report["sources"],
            {
                "timing_record": gl.TIMING_RECORD,
                "slew_record": gl.SLEW_RECORD,
                "pulse_record": gl.PULSE_RECORD,
                "d_zero_record": gl.D_ZERO_RECORD,
                "cap_record": gl.CAP_RECORD,
                "pair_record": gl.PAIR_RECORD,
                "interface_decision": gl.INTERFACE_DECISION,
                "lef": gl.LEF,
            },
        )

    def test_each_distinct_header_paragraph_is_wrapped_once_per_run(self):
        def wrapped() -> list[str]:
            wrapper = gl.textwrap.TextWrapper
            with mock.patch.object(
                wrapper, "wrap", autospec=True, side_effect=wrapper.wrap
            ) as wrap:
                self.gen()
            return [call.args[1] for call in wrap.call_args_list]

        first = wrapped()
        self.assertTrue(first)
        self.assertEqual(len(first), len(set(first)))
        self.assertCountEqual(wrapped(), first)

    def test_every_header_states_the_load_of_the_pulse_widths(self):
        """Each header says which bit-line load the ``min_pulse_width`` values
        were swept at and which load the cross-check ran at (issue #1095):
        the sweep at the 20 fF lumped stand-in per bit line, cited by its
        record, is their source; the same sweep at the layout-derived load,
        cited once and after it by ``record_markdown.PULSE_RECORD_LAYOUT`` --
        the one pin, not a copy -- reproduced every per-phase row and is named
        a cross-check, never the source, and one that models no bit-line
        series resistance and swept each phase alone. The claim is held to the
        two records: their ``Result`` rows are the same, so a source record
        refreshed past the cross-check fails here until the header follows."""
        self.assertIs(gl.PULSE_RECORD_LAYOUT, rm.PULSE_RECORD_LAYOUT)
        self.assertEqual(
            gl.pulse_result_rows(PULSE.read_text(), "pulse"),
            gl.pulse_result_rows(PULSE_LAYOUT.read_text(), "layout"),
        )
        out = self.gen()
        names = sorted((out / gl.LIB_SUBDIR).glob("*.lib"))
        self.assertEqual(len(names), 27)
        for path in names:
            header = decoded_header(path.read_text(encoding="ascii"))
            with self.subTest(corner=path.name):
                self.assertIn(
                    f"{gl.PULSE_RECORD} (issue #328: the external CLK high/low widths, swept at "
                    "the 20 fF lumped stand-in per bit line: the source of the "
                    "per-phase CLK minima);",
                    header,
                )
                self.assertIn(
                    "A cross-check, not their source: the same sweep at the layout-derived "
                    f"bit-line load, {gl.PULSE_RECORD_LAYOUT} (issue #1010), reproduced every "
                    "per-phase row of that record at all 27 corners. That cross-check models "
                    "no bit-line series resistance and swept each phase alone, so it does not "
                    "cover the two minima applied together.",
                    header,
                )
                self.assertEqual(header.count(gl.PULSE_RECORD_LAYOUT), 1)
                self.assertLess(header.index(gl.PULSE_RECORD), header.index(gl.PULSE_RECORD_LAYOUT))

    def test_no_view_states_a_minimum_period(self):
        """The records support no minimum period (issue #1027): no view
        carries ``min_period`` or a ``minimum_period`` timing type, and each
        header says so and names the demonstrated clock as not a minimum."""
        out = self.gen()
        names = sorted((out / gl.LIB_SUBDIR).glob("*.lib"))
        self.assertEqual(len(names), 27)
        for path in names:
            text = path.read_text(encoding="ascii")
            body = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
            with self.subTest(corner=path.name):
                self.assertNotRegex(body, r"min_period|minimum_period")
                header = decoded_header(text)
                self.assertIn("no min_period is written, because the records support no minimum period", header)
                self.assertIn("Demonstrated, not a minimum: 10 ns high / 10 ns low (20 ns)", header)

    def test_the_load_statement_follows_the_selected_pulse_record(self):
        """``--pulse-record`` moves the header's bit-line load with it: the
        layout-load record is a source at its own load, never at 20 fF and
        never cross-checked against itself (the generate and the fresh check
        both accept it); the cross-check follows the default record's bytes
        under any name, not a changed record; a record that states no load is
        refused."""
        stand_in = "the 20 fF lumped stand-in per bit line"
        layout = "the layout-derived lumped load per bit line"
        renamed = self.tmp / "renamed.md"
        renamed.write_bytes(PULSE.read_bytes())
        changed = self.rewritten(PULSE, [("Functional only:", "Functional checks only:")])
        for record, load, cross_checked in (
            (PULSE_LAYOUT, layout, False),
            (renamed, stand_in, True),
            (changed, stand_in, False),
        ):
            with self.subTest(record=record.name):
                out = self.gen(pulse=record)
                self.assertEqual(check(out, "--fresh", timing=TIMING, pulse=record), [])
                cited = gl.citation(record)
                names = sorted((out / gl.LIB_SUBDIR).glob("*.lib"))
                self.assertEqual(len(names), 27)
                for path in names:
                    header = decoded_header(path.read_text(encoding="ascii"))
                    self.assertIn(
                        f"{cited} (issue #328: the external CLK high/low widths, swept at "
                        f"{load}: the source of the per-phase CLK minima);",
                        header,
                    )
                    self.assertIn(f"they come from the sweep at {load} for", header)
                    self.assertEqual("A cross-check, not their source" in header, cross_checked)
                    if record == PULSE_LAYOUT:
                        self.assertNotIn(stand_in, header)
                        self.assertEqual(header.count(cited), 1)

        unstated = self.rewritten(PULSE, [("20 fF lumped stand-in", "lumped stand-in")])
        said = subprocess.run(
            [
                sys.executable,
                str(ROOT / "views/gen_liberty.py"),
                *generator_args(self.tmp / "unstated", TIMING, unstated, SLEW),
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(said.returncode, 0)
        self.assertIn("does not state exactly one known bit-line load", said.stdout + said.stderr)

    def test_the_selected_pulse_record_is_read_once(self):
        """Widths, load statement and cross-check eligibility come from one
        read of the selected record (issue #1128), which also serves the
        layout role when the selection resolves to that record. The canonical
        record is opened once: as the selection, or to compare an override."""
        copy = self.tmp / "copy.md"
        copy.write_bytes(PULSE.read_bytes())
        changed = self.rewritten(PULSE, [("Functional only:", "Functional checks only:")])
        link = self.tmp / "link.md"
        link.symlink_to(PULSE_LAYOUT)
        canonical, layout = PULSE.resolve(), PULSE_LAYOUT.resolve()
        for record in (PULSE, copy, changed, link):
            watched = {record.resolve(), canonical, layout}
            with self.subTest(record=record.name):
                with read_opens(lambda p: p.resolve() in watched) as opens:
                    gl.generate_views(
                        self.tmp / "out", TIMING, record, SLEW,
                        ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF,
                    )
                self.assertCountEqual([p.resolve() for p in opens], watched)

    def test_the_layout_rows_are_reused_only_from_the_selected_path(self):
        """The layout-load sweep is parsed once when the selection resolves to
        it; any other path, a byte-equal copy included, is parsed beside it."""
        link = self.tmp / "link.md"
        link.symlink_to(PULSE_LAYOUT)
        copy = self.tmp / "copy.md"
        copy.write_bytes(PULSE_LAYOUT.read_bytes())
        layout = PULSE_LAYOUT.resolve()
        for record, paths in (
            (PULSE_LAYOUT, [layout]),
            (link, [layout]),
            (PULSE, [PULSE.resolve(), layout]),
            (copy, [copy.resolve(), layout]),
        ):
            with self.subTest(record=record.name):
                with mock.patch.object(gl, "parse_pulse", wraps=gl.parse_pulse) as parse:
                    gl.generate_views(
                        self.tmp / "out", TIMING, record, SLEW,
                        ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF,
                    )
                self.assertEqual([c.args[0] for c in parse.call_args_list], paths)

    def test_a_replaced_pulse_record_cannot_split_widths_from_load(self):
        """A record replaced after it is first opened, by one that differs
        only in its load statement, does not relabel the rows already read."""
        record = (self.tmp / "replaced.md").resolve()
        record.write_bytes(PULSE.read_bytes())
        (stand_in, stand_in_name), (layout, _) = gl._PULSE_LOADS
        replacement = self.rewritten(PULSE, [(stand_in, layout)]).read_bytes()
        out = self.tmp / "out"
        with read_opens(lambda p: p == record, (record, replacement)):
            gl.generate_views(
                out, TIMING, record, SLEW, ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF
            )
        names = sorted((out / gl.LIB_SUBDIR).glob("*.lib"))
        self.assertEqual(len(names), 27)
        for path in names:
            header = decoded_header(path.read_text(encoding="ascii"))
            self.assertIn(f"they come from the sweep at {stand_in_name} for", header)
            self.assertIn("A cross-check, not their source", header)

    def test_output_is_deterministic_and_fresh(self):
        """The freshness check passes on the generator's own output and
        names each thing that differs: two runs that disagree, a delivered
        view edited, a report missing, a file in `liberty/` no longer
        generated -- and never a backup elsewhere under the out-dir.

        The generator starts twice per distinct record selection: the clean
        check's two runs, and the two of each missing-report call. Every
        other check selects the clean check's six records, so its two
        launches are answered with those two runs' bytes, written into its
        own scratch directories under the same six flags, and it compares
        them with its own read of the delivered files. Two runs that
        disagree are that pair with the second changed -- 1 ps in one view,
        or one empty file more -- and the delivered files left as the first
        wrote them, so the one diagnostic is the disagreement (#2640)."""
        out = self.gen()
        with regenerations() as real:
            self.assertEqual(check(out, "--fresh"), [])
        (flags, first), (flags_again, second) = real

        def replayed(again: dict[str, bytes] = second) -> list[str]:
            with regenerations(first, again) as runs:
                errors = check(out, "--fresh")
            self.assertEqual(runs, [(flags, first), (flags_again, again)])
            return errors

        name = f"{gl.LIB_SUBDIR}/sram_256x32__tt_025C_3v30.lib"
        edited = (out / name).read_bytes().replace(b"10-90 %", b"20-80 %", 1)
        self.assertNotEqual(edited, first[name])
        for again in ({**second, name: edited}, {**second, f"{gl.LIB_SUBDIR}/empty.lib": b""}):
            self.assertEqual(replayed(again), ["the generator is not deterministic: two runs differ"])
        (out / name).write_bytes(edited)
        self.assertEqual(replayed(), [f"{name} differs from a fresh regeneration"])
        (out / name).write_bytes(first[name])
        (out / "backups").mkdir()
        (out / "backups/old.lib").write_text("stale\n")
        self.assertEqual(replayed(), [])
        (out / gl.LIB_SUBDIR / "old.txt").write_text("stale\n")
        self.assertEqual(replayed(), [f"{gl.LIB_SUBDIR}/old.txt differs from a fresh regeneration"])

    def test_a_twice_crossed_clkq_cell_states_its_last_crossing(self):
        """A bit that crosses 50 % twice makes the record print the first
        crossing's span in front of the last crossing's, each with its own
        largest end. The generator writes the last crossing's, the checker
        traces it, and this suite's own reading of the record (`q_values`) is
        that same number at both loads -- neither the first crossing's end nor
        the text between the two spans."""
        twice = {
            "clkq_c20": ("4.000..4.000 / 4.000..4.020", "4.020"),
            "clkq_c100": ("4.500..4.500 / 4.500..4.530", "4.530"),
        }
        self.assertEqual(list(twice), list(gl.CLKQ_LOAD_PF))
        multi = rm.CLKQ_HEAD.index("multi-crossing arcs")
        edits = []
        for deck, (cell, _last) in twice.items():
            cells = deck_cells(TIMING, deck, TT)
            row = "| " + " | ".join(cells) + " |"
            cells[RISE], cells[multi] = cell, "1"
            edits.append((row, "| " + " | ".join(cells) + " |"))
        record = self.rewritten(TIMING, edits)
        cited = [cell for cell, _last in twice.values()]
        stated = [last for _cell, last in twice.values()]
        self.assertEqual(q_values(record, gl.CLKQ_LOAD_PF, TT, RISE), stated)
        self.assertEqual(q_values(record, gl.CLKQ_LOAD_PF, TT, FALL), TT_FALL)
        out = self.gen(record)
        tt = next(e for e in coverage(out)["shipped"] if e["corner_id"] == TT)
        rise = next(t for t in tt["tables"] if t["table"] == "cell_rise")
        self.assertEqual(
            (rise["record"], rise["values"], rise["multi_crossing_arcs"]),
            (cited, stated, [1, 1]),
        )
        self.assertIn(values(stated) + ";", (out / tt["file"]).read_text())
        self.assertEqual(diagnostics(out, record, PULSE), [])

    def test_transition_override_is_cited_in_both_artifacts(self):
        """A changed measured value must trace to the selected record, even
        when the checker receives only the output directory."""
        cells = deck_cells(SLEW, "clkq_slew_c20", TT)
        row = "| " + " | ".join(cells) + " |"
        lo, hi = cells[RISE].split("..")
        cells[RISE] = f"{lo}..{Decimal(hi) + Decimal('0.023')}"
        mutated = self.rewritten(
            SLEW,
            [(row, "| " + " | ".join(cells) + " |")],
            ("#### `clkq_slew_c20`", "#### `clkq_slew_c100`"),
        )
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            local = Path(directory) / "transition-record.md"
            shutil.copyfile(mutated, local)
            for record, citation in (
                (mutated, str(mutated.resolve())),
                (local, local.relative_to(ROOT).as_posix()),
            ):
                with self.subTest(record=record):
                    out = self.gen(slew=record)
                    report = coverage(out)
                    self.assertEqual(report["sources"]["slew_record"], citation)
                    for entry in report["shipped"]:
                        header = decoded_header((out / entry["file"]).read_text(encoding="ascii"))
                        self.assertIn(citation, header)
                        self.assertNotIn(gl.SLEW_RECORD, header)
                    tt = next(e for e in report["shipped"] if e["corner_id"] == TT)
                    rise = next(t for t in tt["tables"] if t["table"] == "rise_transition")
                    expected = q_values(record, gl.SLEW_DECKS, TT, RISE)
                    self.assertEqual(rise["values"], expected)
                    self.assertIn(values(expected) + ";", (out / tt["file"]).read_text())
                    self.assertEqual(cli(cl, "--out-dir", out), (0, PASS_LINE.format(27, 0)))
                    self.assertEqual(
                        cli(cl, "--out-dir", out, "--fresh"),
                        (0, PASS_LINE.format(27, 0).rstrip("\n") + FRESH),
                    )

    def test_a_corner_with_bad_edges_is_omitted_with_its_own_cells(self):
        """Collection can pass even when the grader finds bad edges. Keep the
        collection summary intact and require coverage of the actual grade."""
        cid = "ff_-40c_2.97v"
        text = deck_line(SLEW, "clkq_slew_c20", cid)
        clean = "| 160/160 | 0 | 0 | 0 | PASS |"
        self.assertTrue(text.endswith(clean), text)
        decks = ("#### `clkq_slew_c20`", "#### `clkq_slew_c100`")
        cases = (
            ("| 159/160 | 1 | 0 | 0 | FAIL |", "edges paired 159/160 | ambiguous edges 1"),
            ("| 158/160 | 0 | 2 | 0 | FAIL |", "edges paired 158/160 | missing crossings 2"),
        )
        for broken, reason in cases:
            with self.subTest(reason=reason):
                mutated = self.rewritten(SLEW, [(text, text.replace(clean, broken))], decks)
                out = self.gen(slew=mutated)
                report = coverage(out)
                self.assertEqual((report["shipped_count"], report["omitted_count"]), (26, 1))
                omitted, = report["omitted"]
                self.assertEqual(omitted["corner_id"], cid)
                self.assertEqual(omitted["missing"], {"clkq_slew_c20": f"verdict FAIL | {reason}"})
                self.assertFalse((out / gl.LIB_SUBDIR / f"sram_256x32__{gl.liberty_corner(cid)}.lib").exists())
                self.assertEqual(diagnostics(out, TIMING, PULSE, slew=mutated), [])

    def test_short_edge_counts_omit_the_corner_even_if_its_verdict_is_pass(self):
        """A `Q` row whose count is equal but short -- `159/159`, `0/0` --
        is not a clean PASS in either record: the delay decks time the same
        five reads of 32 bits as the transition decks, so `arcs timed` is
        held to `160/160` as `edges paired` is. At both loads the corner is
        omitted with its count, the checker passes that omission, and on the
        committed views, where the corner ships, it fails on its own reading
        of the row."""
        cid = "ss_25c_3.30v"
        for record, decks, role, title in (
            (SLEW, gl.SLEW_DECKS, "slew", "edges paired"),
            (TIMING, tuple(gl.CLKQ_LOAD_PF), "timing", "arcs timed"),
        ):
            for deck in decks:
                text = deck_line(record, deck, cid)
                for count in ("159/159", "0/0"):
                    with self.subTest(deck=deck, count=count):
                        mutated = self.rewritten(record, [(text, text.replace("160/160", count))])
                        out = self.gen(**{role: mutated})
                        report = coverage(out)
                        self.assertEqual((report["shipped_count"], report["omitted_count"]), (26, 1))
                        omitted, = report["omitted"]
                        self.assertEqual(omitted["corner_id"], cid)
                        self.assertEqual(omitted["missing"], {deck: f"{title} {count}"})
                        self.assertEqual(check(out, **{role: mutated}), [])
                        errors = check(ROOT / "views", **{role: mutated})
                        self.assertTrue(any("the clean corners are" in e for e in errors), errors)

    def test_malformed_q_spans_omit_the_corner(self):
        """A `Q` cell that is not an ordered span keeps its corner from
        shipping, with the cell behind its column title: a transition's whose
        minimum is above its maximum or that carries two spans, and a
        delay's whose minimum is above its maximum in either of the spans it
        may state. At both loads the checker passes the omission and, on the
        committed views where the corner ships, fails the row as not clean."""
        cid = "tt_25c_3.30v"
        for record, decks, head, role in (
            (SLEW, gl.SLEW_DECKS, gl.SLEW_HEAD, "slew"),
            (TIMING, tuple(gl.CLKQ_LOAD_PF), gl.CLKQ_HEAD, "timing"),
        ):
            for deck in decks:
                row = deck_cells(record, deck, cid)
                text = row_text(row)
                for column in (RISE, FALL):
                    cell = row[column]
                    hi = cell.rsplit("..", 1)[1]
                    inverted = f"{hi}..0.001"
                    for malformed in (
                        ("0.577..0.277", "0.577..0.677 / 0.177..0.277")
                        if record is SLEW
                        else (inverted, f"{inverted} / {cell}", f"{cell} / {inverted}")
                    ):
                        with self.subTest(deck=deck, column=column, malformed=malformed):
                            cells = row.copy()
                            cells[column] = malformed
                            mutated = self.rewritten(record, [(text, row_text(cells))])
                            out = self.gen(**{role: mutated})
                            report = coverage(out)
                            self.assertEqual((report["shipped_count"], report["omitted_count"]), (26, 1))
                            omitted, = report["omitted"]
                            self.assertEqual(omitted["corner_id"], cid)
                            self.assertEqual(omitted["missing"], {deck: f"{head[column]} {malformed}"})
                            self.assertEqual(check(out, **{role: mutated}), [])
                            errors = check(ROOT / "views", **{role: mutated})
                            self.assertTrue(any("the clean corners are" in e for e in errors), errors)

    def test_a_transition_record_of_another_circuit_fails_the_run(self):
        """The transitions are written onto the delay arc only because they
        were measured on the delay record's circuit: a transition record that
        states another DUT, or no longer states the levels and the pairing
        the transition columns are read by, fails the generator."""
        self.assert_fails(TIMING, PULSE, "states the circuit", "design/netlist/sram_256x32.spice at 00000000", slew=self.rewritten(SLEW, [(f"at `{DUT_REV}`", "at `00000000`")]))
        self.assert_fails(
            TIMING,
            PULSE,
            "no longer states",
            "10 %, 50 % and 90 % of each corner's own VDD",
            slew=self.rewritten(SLEW, [("10 %, 50 % and 90 % of each corner's own VDD", "10 %, 50 % and 90 % of VDD")]),
        )
        self.assert_fails(
            TIMING,
            PULSE,
            "no longer states",
            "the 90 % crossing of one bit's own edge minus that edge's 10 % crossing",
            slew=self.rewritten(SLEW, [("the 90 % crossing of one bit's own edge minus that edge's 10 % crossing", "a 20-80 % transition")]),
        )
        summary = summary_rows(SLEW)["clkq_slew_c20"]
        self.assert_fails(
            TIMING,
            PULSE,
            "clkq_slew_c20 reads",
            "27 rows, 27 with values",
            slew=self.rewritten(SLEW, [(summary, summary.replace("27 / 27 | pass 27", "26 / 27 | pass 26, not collected 1"))]),
        )
        head = "| " + " | ".join(gl.SLEW_HEAD) + " |"
        self.assert_fails(
            TIMING,
            PULSE,
            "header is",
            slew=self.rewritten(SLEW, [(head, head.replace("Q rise transition (ns)", "Q rise slew (ns)"))], ("#### `clkq_slew_c20`", "#### `clkq_slew_c100`")),
        )

    def test_transition_record_preserves_reduced_array_population(self):
        for old, new, expected in (
            ("128 `bitcell_6t` each", "64 `bitcell_6t` each", "64 bitcell_6t each"),
            ("other 61 rows", "other 29 rows", "other 29 rows"),
        ):
            with self.subTest(new=new):
                mutated = self.rewritten(SLEW, [(old, new)])
                self.assert_fails(
                    TIMING, PULSE, "states the circuit", expected, slew=mutated
                )
                errors = check(ROOT / "views", "--fresh", slew=mutated)
                self.assertTrue(any("states the circuit" in e for e in errors), errors)

    def test_mixed_records_read_each_deck_from_its_selected_source(self):
        """One collection may contain both delay and transition tables.
        Each source may also carry older measurements of the other kind.
        The generator reads a record both roles select once, and each distinct
        source once (#922), and validates and parses the common fields once
        per source; a shared record still has to pass the transition checks.
        The checker parses it once, and each distinct
        source once (#908)."""

        def generated(timing: Path, slew: Path) -> Path:
            """The out-dir of one in-process generator run on `timing` and
            `slew`, which read each of the two selected sources once, in that
            order, and split each once: a record both roles select is read
            and split once for the two. The common fields are parsed,
            checked and extracted once per source, plus once for the
            `arc_d_zero` record."""
            sources = [timing] if timing == slew else [timing, slew]
            out = self.tmp / "out"
            with (
                read_opens(lambda p: p in sources) as read,
                mock.patch.object(gl, "read_sections", wraps=gl.read_sections) as split,
                mock.patch.object(gl, "parse_summary", wraps=gl.parse_summary) as summaries,
                mock.patch.object(gl, "check_conditions", wraps=gl.check_conditions) as stimuli,
                mock.patch.object(gl, "record_provenance", wraps=gl.record_provenance) as circuits,
            ):
                gl.generate_views(
                    out, timing, PULSE, slew, ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF
                )
            self.assertEqual(read, sources)
            for operation in (summaries, stimuli, circuits):
                self.assertEqual(operation.call_count, len(sources) + 1, operation)
            self.assertEqual(
                [c.args[1] for c in split.call_args_list],
                [s.name for s in sources] + [D_ZERO.name, PAIR.name, CAP.name],
            )
            return out

        def checked(out: Path) -> tuple[int, str]:
            return cli(cl, "--out-dir", out, "--fresh")

        timing, slew = TIMING.read_text(), SLEW.read_text()
        summary = summary_rows(SLEW)
        transition = next(
            line for line in slew.splitlines() if line.startswith("- **Transition**")
        )
        slew_tables = slew[
            slew.index("#### `clkq_slew_c20`"):slew.index("### Collection note")
        ]
        mixed = self.tmp / "mixed.md"
        mixed.write_text(
            timing.replace(
                "\n\nCorners measured per deck",
                "\n"
                + "\n".join(summary[deck] for deck in summary if deck in gl.SLEW_DECKS)
                + "\n\nCorners measured per deck",
            )
            .replace("- **Loads**", transition + "\n- **Loads**")
            .replace("#### Exercised patterns", slew_tables + "#### Exercised patterns")
        )
        baseline = coverage(self.gen(name="baseline"))
        out = generated(mixed, mixed)
        report = coverage(out)
        self.assertEqual(report["shipped"], baseline["shipped"])
        self.assertEqual(report["sources"]["timing_record"], str(mixed))
        self.assertEqual(report["sources"]["slew_record"], str(mixed))
        self.assertEqual(
            checked(out),
            (0, PASS_LINE.format(27, 0).rstrip("\n") + FRESH),
        )

        # Reusing the timing role's summary skips none of the transition
        # role's own checks on a record both roles select.
        count = summary["clkq_slew_c20"]
        for old, new, expected in (
            (gl.SLEW_THRESHOLDS, "20 % and 80 % of VDD", "no longer states \"10 %"),
            (
                next(p for p in gl.SLEW_PAIRINGS if p in transition),
                "an unstated pairing",
                "no longer states the transition pairing",
            ),
            (
                count,
                count.replace("27 / 27 | pass 27", "26 / 27 | pass 26, not collected 1"),
                "27 rows, 27 with values",
            ),
        ):
            with self.subTest(shared=expected):
                bad = self.rewritten(mixed, [(old, new)])
                self.assert_fails(bad, PULSE, expected, slew=bad)

        # The timing record holds a bad slew row; the slew record holds the
        # campaign's incomplete 20 fF delay table. Neither is authoritative
        # for those decks when the other record is selected.
        cid = "ff_-40c_2.97v"
        row = deck_line(SLEW, "clkq_slew_c20", cid)
        bad_slew = self.rewritten(mixed, [(row, row.replace("160/160", "159/160"))])
        old_timing = FIRST_TIMING.read_text()
        old_delay = old_timing[
            old_timing.index("#### `clkq_c20`"):old_timing.index("#### Exercised patterns")
        ]
        complete_delay = timing[
            timing.index("#### `clkq_c20`"):timing.index("#### `clkq_c100`")
        ]
        delay_summary = summary_rows(TIMING)["clkq_c20"]
        incomplete_summary = delay_summary.replace(
            "27 / 27 | pass 27", "24 / 27 | pass 24, not collected 3"
        )
        bad_delay = self.rewritten(
            mixed, [(complete_delay, old_delay), (delay_summary, incomplete_summary)]
        )
        out = generated(bad_slew, bad_delay)
        report = coverage(out)
        self.assertEqual(report["shipped"], baseline["shipped"])
        self.assertEqual(
            checked(out),
            (0, PASS_LINE.format(27, 0).rstrip("\n") + FRESH),
        )

        # Switching which mixed record supplies each kind makes the same
        # four short rows authoritative. Coverage and its checker must
        # follow the selected record in omissions too.
        out = generated(bad_delay, bad_slew)
        report = coverage(out)
        self.assertEqual((report["shipped_count"], report["omitted_count"]), (23, 4))
        omitted = {e["corner_id"]: e["missing"] for e in report["omitted"]}
        self.assertEqual(omitted[cid], {"clkq_slew_c20": "edges paired 159/160"})
        self.assertEqual(set(omitted) - {cid}, {"tt_-40c_3.63v", "tt_25c_3.63v", "tt_125c_3.63v"})
        self.assertTrue(all("clkq_c20" in missing for c, missing in omitted.items() if c != cid))
        self.assertEqual(
            checked(out),
            (0, PASS_LINE.format(23, 4).rstrip("\n") + FRESH),
        )

        # A missing table cannot be supplied by the other selected record.
        timing_without = self.rewritten(
            mixed, [("#### `clkq_c100`", "#### `clkq_c999`")]
        )
        slew_without = self.rewritten(
            mixed, [("#### `clkq_slew_c100`", "#### `clkq_slew_c999`")]
        )
        out = self.gen(timing=timing_without, slew=slew_without)
        report = coverage(out)
        self.assertEqual((report["shipped_count"], report["omitted_count"]), (0, 27))
        for entry in report["omitted"]:
            self.assertEqual(entry["missing"], {
                "clkq_c100": "no `clkq_c100` table in the record (pass 27)",
                "clkq_slew_c100": "no `clkq_slew_c100` table in the record (pass 27)",
            })
        self.assertEqual(
            cli(cl, "--out-dir", out, "--fresh"),
            (0, PASS_LINE.format(0, 27).rstrip("\n") + FRESH),
        )

    def test_transition_record_with_incompatible_conditions_is_refused(self):
        cases = (
            ("0.1 ns linear ramps", "0.5 ns linear ramps", "0.1 ns linear ramps"),
            ("0.1 ns linear ramps", "10.1 ns linear ramps", "0.1 ns linear ramps"),
            ("about 0.08 ns 10-90 %", "about 0.40 ns 10-90 %", "0.08 ns 10-90 %"),
            ("`CLK` 10 ns high / 10 ns low", "`CLK` 8 ns high / 12 ns low", "10 ns high / 10 ns low"),
            ("no wire RC.", "with extracted wire RC.", "no wire RC"),
        )
        for old, new, expected in cases:
            with self.subTest(new=new):
                mutated = self.rewritten(SLEW, [(old, new)])
                self.assert_fails(TIMING, PULSE, expected, slew=mutated)

    def test_the_transition_record_can_state_both_polarities(self):
        """Corrected wording is accepted alongside the append-only record."""
        corrected = self.rewritten(SLEW, [(
            "the 90 % crossing of one bit's own edge minus that edge's 10 % crossing",
            "the elapsed time between one bit's own 10 % and 90 % crossings (t90 - t10 for a rise, t10 - t90 for a fall)",
        )])
        out = self.gen(slew=corrected)
        expected = coverage(self.gen(name="original"))
        expected["sources"]["slew_record"] = str(corrected.resolve())
        self.assertEqual(coverage(out), expected)
        self.assertEqual(diagnostics(out, TIMING, PULSE, slew=corrected), [])

    def test_a_transition_deck_without_a_table_omits_every_corner_and_says_so(self):
        """A transition record that ran one of its decks and not the other
        ships nothing: every corner is omitted for the deck that has no
        table, with the record's own summary status, and the checker accepts
        the omission. The timing record given as the transition record is no
        transition record at all: it states no transition thresholds."""
        text = SLEW.read_text()
        a, b = text.index("#### `clkq_slew_c100`"), text.index("### Collection note")
        self.n += 1
        cut = self.tmp / f"mutated-{self.n}-{SLEW.name}"
        cut.write_text(text[:a] + text[b:])
        summary = summary_rows(SLEW)["clkq_slew_c100"]
        cases = (
            (re.sub(r"27 / 27 \| pass 27 \| \d+ \|$", "0 / 27 | not run | 0 |", summary), "no `clkq_slew_c100` table in the record (not run)"),
            ("", "`clkq_slew_c100` is not in the record"),
        )
        for summary_row, reason in cases:
            with self.subTest(reason=reason):
                mutated = self.rewritten(cut, [(summary + "\n", summary_row + "\n" if summary_row else "")])
                out = self.gen(slew=mutated)
                report = coverage(out)
                self.assertEqual((report["shipped_count"], report["omitted_count"]), (0, 27))
                self.assertEqual(len(list((out / gl.LIB_SUBDIR).glob("*.lib"))), 0)
                for entry in report["omitted"]:
                    self.assertEqual(entry["missing"], {"clkq_slew_c100": reason})
                self.assertEqual(diagnostics(out, TIMING, PULSE, slew=mutated), [])
        self.assert_fails(TIMING, PULSE, "no longer states", "10 %, 50 % and 90 % of each corner's own VDD", slew=TIMING)

    def test_corner_without_a_clean_row_is_omitted_with_its_own_cells(self):
        cid = "ss_25c_3.30v"
        mutated = self.single_omission()
        out = self.gen(mutated)
        report = coverage(out)
        self.assertEqual((report["shipped_count"], report["omitted_count"]), (26, 1))
        self.assertEqual([o["corner_id"] for o in report["omitted"]], [cid])
        self.assertEqual(
            report["omitted"][0]["missing"],
            {"arc_wen": "sweep not collected (lost_shard)"},
        )
        self.assertFalse(
            (out / gl.LIB_SUBDIR / "sram_256x32__ss_025C_3v30.lib").exists()
        )
        self.assertEqual(diagnostics(out, mutated, PULSE), [])

    def test_corner_without_a_clean_d_zero_row_ships_without_its_tables(self):
        """A corner whose `arc_d_zero` row is not a clean PASS -- not
        collected, or measured with an open sweep -- still ships: its file
        carries no falling-`D` setup and no rising-`D` hold table, its header
        says so, and its coverage entry lists both as unmeasured with the
        cells of its own row. Nothing else moves: every other table of that
        corner and every other corner's entry are what the committed record
        gives (issue #840). The header and the report cite the scratch record
        the run read (#940), so the checker follows them to it."""
        cid = "ss_25c_3.30v"
        baseline = coverage(self.gen(name="baseline"))
        cases = {
            "not collected": (
                self.d_zero_without(cid),
                "sweep not collected (lost_shard)",
            ),
            "open sweep": (
                self.d_zero_without(cid, "open (precondition misses 1)"),
                "sweep open (precondition misses 1)",
            ),
        }
        for name, (mutated, reason) in cases.items():
            with self.subTest(name):
                out = self.gen(d_zero=mutated, name=name.replace(" ", "-"))
                report = coverage(out)
                self.assertEqual(
                    (report["shipped_count"], report["omitted_count"]), (27, 0)
                )
                entry = next(e for e in report["shipped"] if e["corner_id"] == cid)
                self.assertEqual(
                    entry["unmeasured"],
                    [
                        {
                            "pin": "D",
                            "timing_type": timing_type,
                            "when": "!CEN & !GWEN",
                            "table": table,
                            "record_file": "d_zero_record",
                            "deck": "arc_d_zero",
                            "sweep": sweep,
                            "reason": reason,
                        }
                        for timing_type, table, sweep in (
                            ("setup_rising", "fall_constraint", "setup"),
                            ("hold_rising", "rise_constraint", "hold"),
                        )
                    ],
                )
                self.assertEqual(d_zero_tables(entry), [])
                was = {e["corner_id"]: e for e in baseline["shipped"]}
                self.assertEqual(
                    entry["tables"],
                    [t for t in was[cid]["tables"] if t not in d_zero_tables(was[cid])],
                )
                self.assertEqual(
                    [e for e in report["shipped"] if e["corner_id"] != cid],
                    [e for e in baseline["shipped"] if e["corner_id"] != cid],
                )
                text = (out / entry["file"]).read_text()
                d = text[text.index("    bus (D)") : text.index("    bus (WEN)")]
                self.assertEqual(
                    (d.count("rise_constraint"), d.count("fall_constraint")), (1, 1)
                )
                header = decoded_header(text)
                self.assertIn(
                    "a D fall (setup) or rise (hold), or a WEN rise (setup) or fall (hold) -- the D fall (setup) "
                    f"and rise (hold) brackets of {mutated.resolve()} are not a clean measurement at this corner "
                    "and are listed as unmeasured in the coverage report",
                    header,
                )
                self.assertNotIn("D carries both polarities", header)
                self.assertEqual(report["sources"]["d_zero_record"], str(mutated.resolve()))
                self.assertEqual(
                    cli(cl, "--out-dir", out, "--fresh"),
                    (0, PASS_LINE.format(27, 0).rstrip("\n") + FRESH),
                )
                # Against the committed record, selected explicitly over the
                # citation the report carries and whose row for this corner is
                # a clean PASS, the same views are a bracket left out.
                errors = diagnostics(out, TIMING, PULSE, D_ZERO)
                self.assertIn(
                    f"{entry['liberty_corner']}: the view differs from the records", errors
                )
                self.assertTrue(
                    any(
                        e.startswith(f"{cid}.unmeasured is ")
                        and e.endswith(", the records give []")
                        for e in errors
                    ),
                    errors,
                )

    def test_selected_records_are_cited_in_both_artifacts(self):
        """The report retains all six non-ASCII record paths for --fresh.
        Each Liberty header cites the same paths in reversible ASCII,
        including the pair record where the header explains the pair it
        states and the supplemental D citation for an unmeasured corner, and
        no view still names the committed record a selected one replaced.
        An explicit D override still takes precedence over the report.
        """
        cid = "ss_25c_3.30v"
        scratch = self.d_zero_without(cid, "open (precondition misses 1)")
        # By record role: the committed record, which no view names once
        # another is selected; the name the selected copy is given, where a
        # literal percent escape must also survive decoding; and the header
        # text around its citation, from the space before the path, so that a
        # longer path ending in the expected one is not taken for it.
        cited = {
            "timing_record": (gl.TIMING_RECORD, "délai.md", " {} (issue #559: "),
            "pulse_record": (gl.PULSE_RECORD, "pulsé%20.md", " {} (issue #328: "),
            "slew_record": (gl.SLEW_RECORD, "montée.md", " {} (issue #838: "),
            "d_zero_record": (gl.D_ZERO_RECORD, "données.md", " {} (issue #840: "),
            "cap_record": (gl.CAP_RECORD, "capacité.md", "largest bit. Record: {}."),
            "pair_record": (gl.PAIR_RECORD, "appariés.md", " {} (issue #1006: "),
        }
        self.assertCountEqual(cited, RECORD_ROLES)
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            for parent in (self.tmp, Path(directory)):
                with self.subTest(parent=parent):
                    selected = {
                        role: parent / filename for role, (_, filename, _) in cited.items()
                    }
                    for role, path in selected.items():
                        # Every role reads a copy of its committed record but
                        # `arc_d_zero`, whose copy leaves `cid`'s sweep open.
                        shutil.copyfile(
                            scratch if role == "d_zero_record" else ROOT / cited[role][0], path
                        )
                    # Each is cited as it was selected: absolute outside the
                    # checkout, relative to its root inside it.
                    expected = {
                        role: str(path if parent == self.tmp else path.relative_to(ROOT))
                        for role, path in selected.items()
                    }
                    out = self.tmp / "out"
                    rc, said = cli(
                        gl,
                        "--out-dir",
                        out,
                        *(
                            arg
                            for role, path in selected.items()
                            for arg in (record_flag(role), path)
                        ),
                    )
                    self.assertEqual(rc, 0, said)
                    report = coverage(out)
                    self.assertEqual(
                        (report["shipped_count"], report["omitted_count"]), (27, 0)
                    )
                    self.assertEqual(
                        {role: report["sources"][role] for role in cited}, expected
                    )
                    entry = next(e for e in report["shipped"] if e["corner_id"] == cid)
                    self.assertEqual(d_zero_tables(entry), [])
                    self.assertEqual(len(entry["unmeasured"]), 2)
                    for e in report["shipped"]:
                        text = (out / e["file"]).read_text(encoding="ascii")
                        header = decoded_header(text)
                        for role, (default, _, around) in cited.items():
                            self.assertIn(around.format(expected[role]), header)
                            self.assertNotIn(default, text)
                        # The pair record is cited once more, where the header
                        # explains the pair it states: as grading the corner's
                        # two minima PASS together, or as not doing so.
                        self.assertEqual(
                            sum(
                                around.format(expected["pair_record"]) in header
                                for around in (
                                    "graded PASS applied together by {}.",
                                    "low): {} does not grade them PASS applied together.",
                                )
                            ),
                            1,
                            header,
                        )
                        if e["corner_id"] == cid:
                            self.assertIn(
                                f"and rise (hold) brackets of {expected['d_zero_record']} "
                                "are not a clean measurement at this corner and are listed as "
                                "unmeasured in the coverage report",
                                header,
                            )
                    self.assertEqual(
                        cli(cl, "--out-dir", out, "--fresh"),
                        (0, PASS_LINE.format(27, 0).rstrip("\n") + FRESH),
                    )
                    rc, said = cli(
                        cl, "--out-dir", out, "--fresh", "--d-zero-record", D_ZERO
                    )
                    self.assertEqual(rc, 1)
                    for word in (
                        f"{gl.LIB_SUBDIR}/sram_256x32__ss_025C_3v30.lib differs from a fresh regeneration",
                        f"{gl.COVERAGE_REPORT} differs from a fresh regeneration",
                    ):
                        self.assertIn(word, said)

    def test_d_zero_record_of_another_shape_or_circuit_is_refused(self):
        """The `arc_d_zero` record is read as defensively as the timing
        record: one measured on another DUT revision or reduced array, one
        that no longer states the transitions its tables are written for, a
        summary that miscounts its table, a missing or duplicated corner, a
        renamed column, a missing table and a table whose heading is not the
        bare deck name each fail the run, writing nothing (issue #840)."""
        cid = "tt_25c_3.30v"
        row = deck_line(D_ZERO, "arc_d_zero", cid)
        cases = {
            "another DUT revision": (
                [(f"`design/netlist/sram_256x32.spice` at `{DUT_REV}`", "`design/netlist/sram_256x32.spice` at `0badc0de`")],
                None,
                ("measured on", "0badc0de", "not on the timing record's"),
            ),
            "another reduced array": (
                [("rows 0, 15 and 41 populated", "rows 0 and 41 populated")],
                None,
                ("RecordError",),
            ),
            "setup transition no longer stated": (
                [("setup: `D[i]` falls `1 -> 0`", "setup: `D[i]` rises `0 -> 1`")],
                None,
                ("no longer states 'setup: `D[i]` falls `1 -> 0`'",),
            ),
            "captured level no longer stated": (
                [("a captured bit reads back 0", "a captured bit reads back 1")],
                None,
                ("no longer states 'a captured bit reads back 0'",),
            ),
            "summary miscounts the table": (
                [("| 27 / 27 | pass 27 |", "| 26 / 27 | pass 26, not collected 1 |")],
                None,
                ("arc_d_zero reads", "its table has 27 rows, 27 with values"),
            ),
            "corner missing": ([(row + "\n", "")], ARC_D_ZERO, (cid,)),
            "corner twice": ([(row + "\n", row + "\n" + row + "\n")], ARC_D_ZERO, (cid,)),
            "column renamed": (
                [("D (write, capturing 0): T_su", "D (write): T_su")],
                ARC_D_ZERO,
                ("arc_d_zero",),
            ),
            "table missing": (
                [("#### `arc_d_zero`", "#### `arc_d_none`")],
                None,
                ("no `arc_d_zero` section",),
            ),
            # The shared reader would take this heading for the deck's; the
            # record must still carry the bare one the writer emits (#2589).
            "table under a load-qualified heading alone": (
                [("#### `arc_d_zero`\n", "#### `arc_d_zero` -- Q load 20 fF per bit\n")],
                None,
                ("no `arc_d_zero` section",),
            ),
        }
        for name, (edits, section, words) in cases.items():
            with self.subTest(name):
                self.assert_fails(
                    TIMING,
                    PULSE,
                    "FAIL",
                    *words,
                    d_zero=self.rewritten(D_ZERO, edits, section),
                )

    def test_each_shipped_corner_s_tables_are_built_once(self):
        def built_for(timing: Path) -> int:
            self.n += 1
            out = self.tmp / f"counted-{self.n}"
            with mock.patch.object(
                gl, "corner_tables", wraps=gl.corner_tables
            ) as built:
                gl.generate_views(
                    out, timing, PULSE, SLEW, ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF
                )
            self.assertEqual(diagnostics(out, timing, PULSE), [])
            return built.call_count

        self.assertEqual(built_for(TIMING), len(gl.corner_ids()))
        self.assertEqual(built_for(self.single_omission()), len(gl.corner_ids()) - 1)

    def test_summary_comes_from_the_report_written(self):
        """The CLI's summary names the counts of the coverage report the run
        wrote: the text is never read back for them, on the committed records
        or on a fixture with an omitted corner."""
        for timing, counts in ((TIMING, (27, 0)), (self.single_omission(), (26, 1))):
            with self.subTest(timing.name):
                out = self.tmp / f"summary-{counts[0]}"
                with coverage_reads(out) as reads:
                    rc, said = cli(
                        gl,
                        "--out-dir",
                        out,
                        "--timing-record",
                        timing,
                        "--pulse-record",
                        PULSE,
                    )
                self.assertEqual(reads, [])
                self.assertEqual(
                    (rc, said),
                    (
                        0,
                        f"wrote {counts[0]} Liberty views under {out / gl.LIB_SUBDIR}: "
                        f"{counts[0]} shipped, {counts[1]} omitted\n",
                    ),
                )

    def test_generate_views_returns_the_written_paths_and_summary(self):
        """`generate_views` is one run's written paths and summary line: every
        shipped corner's Liberty file, then the coverage report, and the
        counts the CLI prints."""
        out = self.tmp / "out"
        written, summary = gl.generate_views(
            out, TIMING, PULSE, SLEW, ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF
        )
        self.assertEqual(
            written,
            [
                out / gl.LIB_SUBDIR / f"sram_256x32__{gl.liberty_corner(c)}.lib"
                for c in gl.corner_ids()
            ]
            + [out / gl.COVERAGE_REPORT],
        )
        self.assertEqual(
            summary,
            f"wrote 27 Liberty views under {out / gl.LIB_SUBDIR}: 27 shipped, 0 omitted",
        )

    def test_liberty_files_follow_the_coverage_report(self):
        """Change the report after construction. Each view must follow its
        reported path and corner metadata, and every view must use the shared
        cell area, DUT and circuit."""
        built = gl.coverage_report
        partner = "`tt_025C_3v50` (+20 mV)"

        def changed_report(*args) -> dict:
            report = built(*args)
            report["cell"]["area_um2"] = "777.1234"
            report["characterization"]["dut"] = "test_dut.spice"
            report["characterization"]["circuit"] = "test_array"
            for entry in report["shipped"]:
                name = entry["liberty_corner"]
                entry["file"] = f"{gl.LIB_SUBDIR}/{gl.MACRO}_{name}.lib"
                if entry["corner_id"] == TT:
                    entry["logic_library_partner"] = partner
            return report

        out = self.tmp / "renamed"
        with mock.patch.object(gl, "coverage_report", changed_report):
            written, _summary = gl.generate_views(
                out, TIMING, PULSE, SLEW, ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF
            )
        renamed_to = [
            f"{gl.LIB_SUBDIR}/{gl.MACRO}_{gl.liberty_corner(c)}.lib"
            for c in gl.corner_ids()
        ]
        report = coverage(out)
        self.assertEqual([e["file"] for e in report["shipped"]], renamed_to)
        self.assertEqual(
            written,
            [out / f for f in renamed_to] + [out / gl.COVERAGE_REPORT],
        )
        self.assertEqual(
            sorted(
                p.relative_to(out).as_posix()
                for p in (out / gl.LIB_SUBDIR).glob("*.lib")
            ),
            sorted(renamed_to),
        )
        self.assertEqual(
            [e["logic_library_partner"] for e in report["shipped"] if e["corner_id"] == TT],
            [partner],
        )
        for entry in report["shipped"]:
            with self.subTest(corner=entry["corner_id"]):
                text = (out / entry["file"]).read_text()
                self.assertIn(f"area : {report['cell']['area_um2']};", text)
                header = decoded_header(text)
                self.assertIn(
                    f"the macro top netlist, {report['characterization']['dut']}, "
                    f"with a reduced array -- {report['characterization']['circuit']} --",
                    header,
                )
                self.assertIn(
                    f"Liberty timing view: {gl.MACRO}, corner {entry['liberty_corner']} "
                    f"(gf180-sram issue #200). sim/ corner id {entry['corner_id']}, "
                    f"supply {entry['nom_voltage_v']} V. "
                    f"Logic-library partner: {entry['logic_library_partner']}.",
                    header,
                )

    def test_a_corner_without_capacitance_fails_before_any_view_is_written(self):
        """A shipped corner absent from the collected capacitance map is not
        rendered with no input capacitance: the report build raises for that
        corner, before the output directory is touched (#1228)."""
        collected = gl.collect_capacitance

        def without_tt(record: Path) -> dict:
            values = collected(record)
            del values[TT]
            return values

        out = self.tmp / "no_cap"
        with mock.patch.object(gl, "collect_capacitance", without_tt):
            with self.assertRaisesRegex(KeyError, TT):
                gl.generate_views(
                    out, TIMING, PULSE, SLEW, ROOT / gl.INTERFACE_DECISION, ROOT / gl.LEF
                )
        self.assertFalse(out.exists())

    def test_a_wide_or_unstated_bit_spread_is_refused(self):
        text = CAP.read_text()
        stated = re.search(r"window and corner: \d+\.\d+%", text)[0]
        for bad in ("window and corner: 5.00%", "window and corner: unknown"):
            path = self.tmp / "cap.md"
            path.write_text(text.replace(stated, bad))
            with self.assertRaisesRegex(gl.RecordError, "bit spread"):
                gl.collect_capacitance(path)

    def cap_table(self, section: str) -> tuple[str, list[str], str]:
        """``(text before, data rows, text after)`` of the committed record
        around the table of `section`: a fixture changes the rows and joins
        the three back."""
        text = CAP.read_text()
        body = text.index("|\n", text.index("|---", text.index(f"### {section}\n"))) + 2
        end = text.index("\n\n", body) + 1
        return text[:body], text[body:end].splitlines(), text[end:]

    def cap_record(self, before: str, rows: list[str], after: str) -> Path:
        path = self.tmp / "cap.md"
        path.write_text(before + "".join(row + "\n" for row in rows) + after)
        return path

    def test_a_pin_with_two_wire_rows_is_refused(self):
        """A second wire row of a pin is not that pin's load (#2712). Before,
        the generator kept the last row of a name, so a second `CLK` row
        after the first wrote its 1.080 fF in place of 10.802 fF into all 27
        views, and the same row before the first changed nothing. Each of the
        six pins is refused by name, whichever row comes last, whether or not
        the two agree and whether or not both are spelled alike -- and the
        generator creates no output. (The checker's refusal of a repeated row
        is tested in ``test_check_liberty.py``.)"""
        before, rows, after = self.cap_table(gl.CAP_WIRE_SECTION)
        self.assertEqual(
            [row.split(" | ")[0] for row in rows],
            [f"| `{pin}`" for pin in (*gl.CAP_PINS, "CLK")],
        )
        for at, row in enumerate(rows):
            pin, bits, _, _ = (cell.strip("`") for cell in row.strip("| ").split(" | "))
            other = f"| `{pin}` | {bits} | 1.080 | 1.080 |"
            self.assertNotEqual(other, row)
            for case, stated in (
                ("another load, after", rows[: at + 1] + [other] + rows[at + 1 :]),
                ("another load, before", rows[:at] + [other] + rows[at:]),
                ("the same load", rows[:at] + [row] + rows[at:]),
                ("the same load, bare name", rows + [row.replace("`", "")]),
            ):
                with self.subTest(pin=pin, case=case):
                    self.assertEqual(len(stated), 7)
                    path = self.cap_record(before, stated, after)
                    out = self.tmp / "refused"
                    self.assertEqual(
                        cli(gl, "--out-dir", out, "--cap-record", path),
                        (
                            1,
                            f"FAIL: RecordError: {path.name}: {gl.CAP_WIRE_SECTION}: "
                            f"pin {pin} appears twice\n",
                        ),
                    )
                    self.assertFalse(out.exists())

    def test_a_corner_with_two_device_rows_is_refused(self):
        """The same rule over the two per-corner tables the loads are summed
        from: a second row of a corner, after or before the first, is refused
        at each of the 54 rows (#2712)."""
        for section in (gl.CAP_LOW_SECTION, gl.CAP_CLK_SECTION):
            before, rows, after = self.cap_table(section)
            self.assertEqual(
                [row.split(" | ")[0] for row in rows],
                [f"| `{cid}`" for cid in gl.corner_ids()],
            )
            for at, (cid, row) in enumerate(zip(gl.corner_ids(), rows, strict=True)):
                cells = row.split(" | ")
                other = " | ".join([cells[0], "9.999", *cells[2:]])
                self.assertNotEqual(other, row)
                for stated in (
                    rows[: at + 1] + [other] + rows[at + 1 :],
                    rows[:at] + [other] + rows[at:],
                ):
                    path = self.cap_record(before, stated, after)
                    with self.assertRaisesRegex(
                        gl.RecordError,
                        f"^{re.escape(f'{path.name}: {section}: corner {cid} appears twice')}$",
                    ):
                        gl.collect_capacitance(path)

    def test_the_wire_rows_are_read_the_same_in_any_order(self):
        """One row per pin is the whole requirement: all 720 orders of the
        six wire rows give the committed record's loads, with the names in
        backticks as the record writes them or bare (#2712)."""
        before, rows, after = self.cap_table(gl.CAP_WIRE_SECTION)
        collected = gl.collect_capacitance(CAP)
        orders = list(itertools.permutations(rows))
        self.assertEqual(len(orders), 720)
        for n, order in enumerate(orders):
            # Every order as written, and every other one with bare names.
            stated = [row.replace("`", "") for row in order] if n % 2 else list(order)
            path = self.cap_record(before, stated, after)
            self.assertEqual(gl.collect_capacitance(path), collected, stated)

    def test_a_wire_table_that_is_not_the_six_pins_is_refused(self):
        """The generator's other refusals of the wire table, through the
        reader its per-corner tables share: a renamed column, a pin that is
        not an input of the macro and a pin with no row each fail the run by
        name."""
        before, rows, after = self.cap_table(gl.CAP_WIRE_SECTION)
        label = f"cap.md: {gl.CAP_WIRE_SECTION}"
        head = "| Pin | bits | smallest | largest |"
        self.assertTrue(before.endswith(head + "\n|---|---|---|---|\n"), before[-80:])
        for case, text, message in (
            (
                "renamed column",
                (before.replace(head, head.replace("largest", "max")), rows, after),
                f"{label}: header is ['Pin', 'bits', 'smallest', 'max'], "
                "expected ['Pin', 'bits', 'smallest', 'largest']",
            ),
            (
                "unknown pin",
                (before, rows + ["| `Q` | 32 | 1.000 | 1.000 |"], after),
                f"{label}: pin cell is not one of A, CEN, GWEN, D, WEN, CLK: '`Q`'",
            ),
            (
                "missing pins",
                (before, rows[1:-1], after),
                f"{label}: no row for A, CLK",
            ),
        ):
            with self.subTest(case):
                path = self.cap_record(*text)
                with self.assertRaisesRegex(gl.RecordError, f"^{re.escape(message)}$"):
                    gl.collect_capacitance(path)

    def test_a_corner_that_stops_shipping_leaves_no_stale_file(self):
        """A run into a directory an earlier run filled removes every Liberty
        file it did not write this time: 27 shipped, then 26, then none."""
        out = self.gen()
        lib_dir = out / gl.LIB_SUBDIR
        self.assertEqual(len(list(lib_dir.glob("*.lib"))), 27)
        self.gen(self.single_omission(), name="out")
        self.assertEqual(
            sorted(p.name for p in lib_dir.glob("*.lib")),
            sorted(
                f"sram_256x32__{gl.liberty_corner(c)}.lib"
                for c in gl.corner_ids()
                if c != "ss_25c_3.30v"
            ),
        )
        no_deck = self.rewritten(
            TIMING,
            [
                (
                    "#### `clkq_c100` -- Q load 100 fF per bit",
                    "#### `clkq_c999` -- Q load 999 fF per bit",
                )
            ],
        )
        self.gen(no_deck, name="out")
        self.assertEqual(list(lib_dir.glob("*.lib")), [])
        report = coverage(out)
        self.assertEqual((report["shipped_count"], report["omitted_count"]), (0, 27))

    def test_citation_and_collection_use_resolved_paths_directly(self):
        with mock.patch.object(
            Path, "resolve", side_effect=AssertionError("record already resolved")
        ):
            self.assertEqual(gl.citation(TIMING), gl.TIMING_RECORD)
            gl.collect(TIMING, PULSE, SLEW, PULSE.read_text())

    def test_the_corner_matrix_is_built_once_per_table(self):
        """`collect()` materializes the matrix once per table it reads -- one
        numeric-axes lookup for the pulse record, one ordered id list per
        timing table -- and once more to walk the corners, never once per
        row (#603)."""
        with mock.patch.object(
            gl, "corners", wraps=gl.corners
        ) as axes, mock.patch.object(
            gl, "corner_ids", wraps=gl.corner_ids
        ) as ids:
            gl.collect(TIMING, PULSE, SLEW, PULSE.read_text())
        self.assertEqual(axes.call_count, 2)
        self.assertEqual(ids.call_count, 1 + len(gl.TIMING_DECKS + gl.SLEW_DECKS))

    def test_each_source_s_decks_are_read_by_one_reader(self):
        """`collect()` reads each source's selected decks through one reader
        (#913): once per source, under that source's own name, for its own
        decks -- the delay and constraint decks of the timing record, the
        transition decks of the transition record -- whichever of the other
        kind's tables a source also carries."""
        with mock.patch.object(gl, "deck_tables", wraps=gl.deck_tables) as read:
            gl.collect(TIMING, PULSE, SLEW, PULSE.read_text())
        self.assertEqual(
            [(c.args[1], c.args[2]) for c in read.call_args_list],
            [(SLEW.name, gl.SLEW_DECKS), (TIMING.name, gl.TIMING_DECKS)],
        )

    def test_the_d_zero_deck_is_read_by_the_same_reader(self):
        """`collect_d_zero()` reads its deck through the reader `collect()`
        uses (#2589): once, under the record's own name, for `arc_d_zero`
        alone -- so a section of another deck in that record, here a
        conflicting copy of the table under `arc_d`'s heading, is not read
        and changes nothing collected."""
        provenance = gl.collect(TIMING, PULSE, SLEW, PULSE.read_text())[0]
        with mock.patch.object(gl, "deck_tables", wraps=gl.deck_tables) as read:
            collected = gl.collect_d_zero(D_ZERO, provenance)
        self.assertEqual(
            [(c.args[1], c.args[2]) for c in read.call_args_list],
            [(D_ZERO.name, (gl.D_ZERO_DECK,))],
        )
        self.assertEqual(sorted(collected[0]), sorted(gl.corner_ids()))
        for at in ARC_D_ZERO:
            with self.subTest(before=at):
                other = self.rewritten(D_ZERO, [(at, d_zero_section_as(ARC_D) + at)])
                self.assertEqual(gl.collect_d_zero(other, provenance), collected)

    def test_a_noted_bracket_is_not_a_clean_pass(self):
        cid = "ff_25c_3.63v"
        setup = deck_cells(TIMING, "arc_d", cid)[SETUP]
        mutated = self.rewritten(
            TIMING,
            [
                (
                    f"| `{cid}` | complete | {setup} |",
                    f"| `{cid}` | complete | {setup} [unmeasured at +0.4] |",
                )
            ],
            (ARC_D, ARC_WEN),
        )
        out = self.gen(mutated)
        report = coverage(out)
        self.assertEqual([o["corner_id"] for o in report["omitted"]], [cid])
        self.assertEqual(
            report["omitted"][0]["missing"],
            {"arc_d": f"D (write): T_su {setup} [unmeasured at +0.4]"},
        )
        self.assertEqual(diagnostics(out, mutated, PULSE), [])

    def test_a_deck_without_a_table_omits_every_corner_and_says_so(self):
        mutated = self.rewritten(
            TIMING,
            [
                (
                    "#### `clkq_c100` -- Q load 100 fF per bit",
                    "#### `clkq_c999` -- Q load 999 fF per bit",
                )
            ],
        )
        out = self.gen(mutated)
        report = coverage(out)
        self.assertEqual((report["shipped_count"], report["omitted_count"]), (0, 27))
        self.assertEqual(
            report["omitted"][0]["missing"],
            {"clkq_c100": "no `clkq_c100` table in the record (pass 27)"},
        )
        self.assertEqual(list((out / gl.LIB_SUBDIR).glob("*.lib")), [])
        self.assertEqual(diagnostics(out, mutated, PULSE), [])

    def test_first_record_ships_nothing_and_names_every_missing_deck(self):
        out = self.gen(FIRST_TIMING, FIRST_PULSE, FIRST_SLEW, d_zero=FIRST_D_ZERO)
        report = coverage(out)
        self.assertEqual((report["shipped_count"], report["omitted_count"]), (0, 27))
        by = {o["corner_id"]: o["missing"] for o in report["omitted"]}
        self.assertEqual(
            by["ff_-40c_2.97v"],
            {"clkq_c100": "no `clkq_c100` table in the record (not run)"},
        )
        self.assertEqual(
            set(by["tt_-40c_3.30v"]), {"clkq_c100", "arc_d", "arc_wen", "arc_gwen_r"}
        )
        self.assertEqual(
            by["tt_-40c_3.30v"]["arc_d"], "sweep not collected (lost_shard)"
        )
        self.assertEqual(diagnostics(out, FIRST_TIMING, FIRST_PULSE), [])

    def test_absent_decks_precede_failed_rows_in_coverage(self):
        # The first timing record lacks clkq_c100 and has failed delay and
        # bracket rows at this corner. Also remove a slew deck and fail the other.
        cid = "tt_-40c_3.63v"
        row = "| " + " | ".join(deck_cells(FIRST_SLEW, "clkq_slew_c20", cid)) + " |"
        slew = self.rewritten(FIRST_SLEW, [
            ("#### `clkq_slew_c100`", "#### `clkq_slew_c999`"),
            (row, row.replace("160/160", "159/160")),
        ])
        out = self.gen(FIRST_TIMING, FIRST_PULSE, slew, d_zero=FIRST_D_ZERO)
        entry = next(e for e in coverage(out)["omitted"] if e["corner_id"] == cid)
        self.assertEqual(list(entry["missing"].items()), [
            ("clkq_c100", "no `clkq_c100` table in the record (not run)"),
            ("clkq_slew_c100", "no `clkq_slew_c100` table in the record (pass 27)"),
            ("clkq_c20", "verdict OPEN | words not collected (lost_shard) | "
                         "missing arcs n/a | unmeasured arcs n/a | arcs timed 0/160"),
            ("arc_gwen_r", "sweep not collected (lost_shard)"),
            ("clkq_slew_c20", "edges paired 159/160"),
        ])

    def test_a_record_whose_shape_changed_fails_the_run(self):
        cid = "ff_-40c_2.97v"
        corner, sweep, setup, hold = wen_cells(cid)
        row = row_text([corner, sweep, setup, hold])
        open_end, _ = setup_ends(setup)
        summary = summary_rows(TIMING)["arc_wen"]
        cases = {
            "duplicated corner": (
                [(row, row + "\n" + row)],
                WEN_TABLE,
                "appears twice",
            ),
            "missing corner": (
                [(row + "\n", "")],
                WEN_TABLE,
                f"no row for {cid}",
            ),
            "renamed column": (
                [
                    (
                        "| Corner | sweep | WEN (write, per-bit): T_su |",
                        "| Corner | sweep | WEN (write, per-bit): setup |",
                    )
                ],
                WEN_TABLE,
                "header is",
            ),
            "off-matrix corner": (
                [(row, row_text(["`ff_25c_3.99v`", sweep, setup, hold]))],
                WEN_TABLE,
                "not a ratified corner id",
            ),
            "summary disagrees": (
                [(summary, summary.replace("pass 27", "pass 26"))],
                None,
                "its table has 27 rows, 27 with values, 27 passing",
            ),
            "empty bracket": (
                [
                    (
                        row,
                        row_text(
                            [corner, sweep, f"{open_end} < T_su <= {open_end} ns", hold]
                        ),
                    )
                ],
                WEN_TABLE,
                "bracket is empty",
            ),
            "deck exercises another polarity": (
                [("setup: `D[i]` rises `0 -> 1`", "setup: `D[i]` falls `1 -> 0`")],
                None,
                "no longer states",
            ),
            "exercised row renamed": (
                [("| `D` (write) | setup:", "| `Dx` (write) | setup:")],
                None,
                "unknown arc row",
            ),
            "provenance line changed": (
                [
                    (
                        f"`design/netlist/sram_256x32.spice` at `{DUT_REV}`",
                        f"`design/netlist/sram_256x32.spice` at {DUT_REV}",
                    )
                ],
                None,
                "netlist provenance",
            ),
            "conditions changed": (
                [("0.1 ns linear ramps", "0.2 ns linear ramps")],
                None,
                "no longer states",
            ),
            "cell count changed": (
                [(row, row + " extra |")],
                WEN_TABLE,
                "cells, header has",
            ),
            "deck section twice": (
                [
                    (
                        "#### Exercised patterns (what each setup / hold bracket covers)",
                        "#### `arc_d`",
                    )
                ],
                None,
                "appears twice",
            ),
            "deck heading disagrees": (
                [
                    (
                        "#### `clkq_c20` -- Q load 20 fF per bit",
                        "#### `clkq_c20` -- Q load 40 fF per bit",
                    )
                ],
                None,
                "disagrees with its deck name",
            ),
        }
        for name, (edits, section, word) in cases.items():
            with self.subTest(name):
                self.assert_fails(self.rewritten(TIMING, edits, section), PULSE, word)

    def test_two_sections_naming_one_selected_deck_fail_as_a_duplicate(self):
        """Two distinct headings naming one selected deck -- not the repeated
        heading `read_sections` refuses ("deck section twice" above) -- fail
        with the duplicate-deck diagnostic in each record, even where the
        second heading also states another load (#913).

        The `arc_d_zero` record is the third such record (#2589), and fails
        whether the second section stands before or after the deck's own.
        The generator used to read the bare heading and ignore the other,
        while the independent check keeps the last table under the deck's
        name: the two orders give that check different rows for one corner,
        so the same two tables passed `--fresh` in one order and failed it
        in the other."""
        c100 = "#### `clkq_c100` -- Q load 100 fF per bit"
        s100 = "#### `clkq_slew_c100` -- Q load 100 fF per bit"
        timing = self.rewritten(
            TIMING, [(c100, "#### `clkq_c20` -- Q load 40 fF per bit\n\n" + c100)]
        )
        slew = self.rewritten(
            SLEW, [(s100, "#### `clkq_slew_c20` -- Q load 40 fF per bit\n\n" + s100)]
        )
        self.assert_fails(timing, PULSE, f"{TIMING.name}: deck clkq_c20 has two sections")
        self.assert_fails(
            TIMING, PULSE, f"{SLEW.name}: deck clkq_slew_c20 has two sections", slew=slew
        )
        second = d_zero_section_as(ARC_D_ZERO[0] + " -- Q load 20 fF per bit")
        own, other = TT_D_ZERO, deck_cells(D_ZERO, "arc_d_zero", SLOW)
        for name, at, checked in (
            ("second section last", ARC_D_ZERO[1], other),
            ("second section first", ARC_D_ZERO[0], own),
        ):
            with self.subTest(name):
                record = self.rewritten(D_ZERO, [(at, second + at)])
                self.assert_fails(
                    TIMING,
                    PULSE,
                    "FAIL",
                    f"{D_ZERO.name}: deck arc_d_zero has two sections",
                    d_zero=record,
                )

    def test_a_transition_deck_heading_must_state_its_own_load(self):
        """The load a CLK-to-Q heading states is read from the final `_c` of
        its deck name for the transition decks as for the delay decks (#913);
        the delay family is the "deck heading disagrees" case of the shape
        test."""
        mutated = self.rewritten(
            SLEW,
            [
                (
                    "#### `clkq_slew_c20` -- Q load 20 fF per bit",
                    "#### `clkq_slew_c20` -- Q load 40 fF per bit",
                )
            ],
        )
        self.assert_fails(
            TIMING,
            PULSE,
            f"{SLEW.name}: section '`clkq_slew_c20` -- Q load 40 fF per bit' disagrees with its deck name",
            slew=mutated,
        )

    def test_a_bracket_of_the_other_sweep_is_not_a_clean_pass(self):
        cid = "ff_-40c_2.97v"
        corner, sweep, setup, hold = wen_cells(cid)
        open_end, closed_end = setup_ends(setup)
        # The setup cell with `T_su` alone changed: the hold sweep's marker
        # between the setup bracket's own two ends.
        other = f"{open_end} < T_h <= {closed_end} ns"
        mutated = self.rewritten(
            TIMING,
            [
                (
                    row_text([corner, sweep, setup, hold]),
                    row_text([corner, sweep, other, hold]),
                )
            ],
            WEN_TABLE,
        )
        report = coverage(self.gen(mutated))
        self.assertEqual([o["corner_id"] for o in report["omitted"]], [cid])
        self.assertEqual(
            report["omitted"][0]["missing"],
            {"arc_wen": f"WEN (write, per-bit): T_su {other}"},
        )
        self.assertEqual(diagnostics(self.tmp / "out", mutated, PULSE), [])

    def test_pulse_table_must_be_exactly_the_ratified_matrix(self):
        row = "| `ff/2.970V/-40C` | 6 ns | `4:F 6:P 8:P 10:P 12:P 14:P` | 4 ns (grid floor) | `4:P 6:P 8:P 10:P` |"
        cases = {
            "duplicated row": ([(row, row + "\n" + row)], "duplicate pulse row"),
            "off-grid supply": (
                [(row, row.replace("`ff/2.970V/-40C`", "`ff/2.976V/-40C`"))],
                "not on the ratified matrix",
            ),
            "wrong process axis": (
                [(row, row.replace("`ff/2.970V/-40C`", "`ff/2.970V/-40F`"))],
                "corner cell is not",
            ),
            "missing row": ([(row + "\n", "")], "no pulse row for ff_-40c_2.97v"),
            "minimum contradicts map": (
                [(row, row.replace("| 6 ns |", "| 4 ns |"))],
                "does not follow from its map",
            ),
            "non-monotonic map": (
                [
                    (
                        row,
                        row.replace(
                            "`4:F 6:P 8:P 10:P 12:P 14:P`",
                            "`4:F 6:P 8:F 10:P 12:P 14:P`",
                        ),
                    )
                ],
                "does not follow from its map",
            ),
            "high axis records FAIL then PASS at 6 ns": (
                [(row, row.replace("`4:F 6:P 8:P", "`4:F 6:F 6:P 8:P"))],
                "does not follow from its map",
            ),
            "high axis records PASS then FAIL at 6 ns": (
                [(row, row.replace("`4:F 6:P 8:P", "`4:F 6:P 6:F 8:P"))],
                "does not follow from its map",
            ),
            "low axis records FAIL then PASS at 4 ns": (
                [(row, row.replace("`4:P 6:P 8:P", "`4:F 4:P 6:P 8:P"))],
                "does not follow from its map",
            ),
            "low axis records PASS then FAIL at 4 ns": (
                [(row, row.replace("`4:P 6:P 8:P", "`4:P 4:F 6:P 8:P"))],
                "does not follow from its map",
            ),
            # The sweep states this minimum and notes the 4 ns pass; the two
            # benches that share the map check read the row (#2701).
            "pass recorded below the minimum": (
                [(row, row.replace("| 6 ns | `4:F 6:P 8:P", "| 8 ns | `4:P 6:F 8:P"))],
                "high width '8 ns' does not follow from its map",
            ),
            "floor marker misstated": (
                [(row, row.replace("4 ns (grid floor)", "4 ns"))],
                "misstates the grid floor",
            ),
            "width then other text": (
                [(row, row.replace("| 6 ns |", "| 6 ns (OPEN) |"))],
                "cannot read the high width: '6 ns (OPEN)'",
            ),
            "renamed column": (
                [
                    (
                        "| Corner | min CLK high (ns) | high-axis map |",
                        "| Corner | min CLK high | high-axis map |",
                    )
                ],
                "header is",
            ),
        }
        for name, (edits, word) in cases.items():
            with self.subTest(name):
                self.assert_fails(TIMING, self.rewritten(PULSE, edits), word)

    def test_reused_pulse_table_must_agree_with_the_pulse_record(self):
        row = "| `ss_125c_2.97v` | 8 ns | `4:F 6:F 8:P 10:P 12:P 14:P` | 6 ns | `4:F 6:P 8:P 10:P` |"
        self.assert_fails(
            self.rewritten(TIMING, [(row, row.replace("| 8 ns |", "| 6 ns |"))]),
            PULSE,
            "reused pulse row ss_125c_2.97v",
        )

    def test_pulse_rows_come_only_from_the_result_section(self):
        """The generator and the timing renderer read the pulse sweep's rows
        through one reader (#772): with ``Result`` renamed, every row sits
        under another heading and supplies none."""
        self.assert_fails(
            TIMING, self.rewritten(PULSE, [("### Result", "### Appendix")]), "no 'Result' section"
        )

    def test_higher_level_heading_ends_pulse_result(self):
        header = "| Corner | min CLK high (ns) |"
        for heading in ("# Appendix", "## Appendix"):
            with self.subTest(heading=heading):
                pulse = self.rewritten(PULSE, [(header, f"{heading}\n\n{header}")])
                self.assert_fails(TIMING, pulse, "Result: no markdown table")

    def test_record_headings_are_the_shared_ones(self):
        """The record's table headers and section titles have one owner,
        ``sim/lib/record_markdown.py`` (#1052): the generator holds the very
        objects the timing renderer heads its tables and sections with, so a
        column renamed on one side cannot leave the other reading the old
        shape."""
        for name in (
            "CLKQ_HEAD",
            "SLEW_HEAD",
            "PULSE_REUSE_HEAD",
            "PULSE_REUSE_SECTION",
            "EXERCISED_SECTION",
        ):
            self.assertIs(getattr(gl, name), getattr(rm, name), name)


class CornerNameTest(Scratch):
    """The Liberty corner naming rule and the reader of the decision record's
    corner table have one owner, ``views/liberty_corner.py`` (#690, #714):
    both commands read them from there, both projections of the one read
    return the rule's name and supply for every corner with the partner text
    as the generator writes it, and each rejects a row that leaves the rule
    or a table that is not the ratified matrix, in its own error class."""

    ROW = "| `tt_25c_3.30v` | `tt_025C_3v30` | 3.30 |"
    TABLE_ROW = ROW + " `tt_025C_3v30` (0 mV) |"
    NOT_THE_MATRIX = (
        (
            "extra row",
            TABLE_ROW + "\n| `tt_25c_3.31v` | `tt_025C_3v31` | 3.31 | none |",
            "row tt_25c_3.31v is not a corner of the ratified matrix",
        ),
        ("partner cell cut", ROW, "row tt_25c_3.30v is not a four-column row"),
        ("partner cell blank", ROW + " |", "row tt_25c_3.30v is not a four-column row"),
        (
            "partner shifted into a fifth column",
            TABLE_ROW.replace("3.30 | ", "3.30 | | "),
            "row tt_25c_3.30v is not a four-column row",
        ),
        ("duplicate row", TABLE_ROW + "\n" + TABLE_ROW, "row tt_25c_3.30v appears twice"),
        (
            "padded duplicate",
            TABLE_ROW + "\n" + TABLE_ROW.replace("| `tt", "|  `tt", 1),
            "row tt_25c_3.30v appears twice",
        ),
        (
            "unrecognized id",
            TABLE_ROW + "\n" + TABLE_ROW.replace("tt_25c_3.30v", "typo"),
            "row typo is not a corner of the ratified matrix",
        ),
    )

    def test_both_commands_read_the_one_naming_rule(self):
        self.assertIs(gl.liberty_corner, lc.liberty_corner)
        self.assertIs(cl.corner_table, lc.corner_table)
        self.assertEqual(lc.corner_parts("tt_-40c_3.30v"), ("tt", "-40", "3.30"))
        self.assertEqual(lc.liberty_corner("tt_-40c_3.30v"), "tt_n40C_3v30")
        with self.assertRaises(lc.CornerNameError):
            lc.corner_parts("tt_25c_3.30x")
        for module in (gl, cl):
            self.assertFalse(
                hasattr(module, "LIB_TEMP") or hasattr(module, "_CORNER_PARTS"),
                module.__name__,
            )

    def test_both_readers_return_the_rule_for_every_corner(self):
        want = {
            cid: (lc.liberty_corner(cid), lc.corner_parts(cid)[2])
            for cid in gl.corner_ids()
        }
        table = lc.corner_table(ROOT / gl.INTERFACE_DECISION)
        self.assertEqual(
            {cid: (row["liberty"], row["volt"]) for cid, row in table.items()}, want
        )
        self.assertEqual(gl.interface_mapping(ROOT / gl.INTERFACE_DECISION), table)
        self.assertEqual(
            {cid: row["partner"] for cid, row in table.items() if row["partner"] != "none"},
            {
                "ff_-40c_3.63v": "`ff_n40C_3v60` (+30 mV)",
                "ff_125c_3.63v": "`ff_125C_3v60` (+30 mV)",
                "tt_25c_3.30v": "`tt_025C_3v30` (0 mV)",
                "ss_-40c_2.97v": "`ss_n40C_3v00` (-30 mV)",
                "ss_125c_2.97v": "`ss_125C_3v00` (-30 mV)",
            },
        )

    def test_the_table_read_takes_each_row_s_axes_from_the_matrix(self):
        """Accepting a row's id as a corner of the ratified matrix settles its
        process, temperature and supply: the matrix owner holds the three
        under that id. One read asks it once for that lookup and takes no
        id apart again, and every row still carries the naming rule's name
        and the matrix's own supply text (#2344)."""
        with mock.patch.object(
            lc, "corner_axes", wraps=lc.corner_axes
        ) as matrix, mock.patch.object(
            lc, "corner_parts", wraps=lc.corner_parts
        ) as parsed:
            table = lc.corner_table(ROOT / gl.INTERFACE_DECISION)
        self.assertEqual(matrix.call_count, 1)
        parsed.assert_not_called()
        self.assertEqual(
            {cid: (row["liberty"], row["volt"]) for cid, row in table.items()},
            {
                cid: (f"{process}_{lc.LIB_TEMP[temp]}_{vdd.replace('.', 'v')}", vdd)
                for cid, (process, temp, vdd) in lc.corner_axes().items()
            },
        )

    def assert_table_rejected(self, table: Path, word: str) -> None:
        """The shared reader rejects `table` naming `word`, and each command's
        projection carries the same message in its own error class."""
        with self.assertRaisesRegex(lc.CornerTableError, word) as shared:
            lc.corner_table(table)
        with self.assertRaisesRegex(gl.RecordError, word) as generator:
            gl.interface_mapping(table)
        self.assertEqual(str(generator.exception), str(shared.exception))

    def test_each_reader_rejects_a_row_that_leaves_the_rule(self):
        for name, row in (
            ("temperature token", self.ROW.replace("tt_025C_3v30", "tt_25C_3v30")),
            ("voltage column", self.ROW.replace("| 3.30 |", "| 3.63 |")),
        ):
            with self.subTest(name):
                self.assert_table_rejected(
                    self.rewritten(ROOT / gl.INTERFACE_DECISION, [(self.ROW, row)]),
                    "row tt_25c_3.30v names",
                )

    def test_corner_table_accepts_markdown_cell_padding(self):
        spec = ROOT / gl.INTERFACE_DECISION
        padded = self.TABLE_ROW.replace("| ", "|   ").replace(" |", "   |")
        table = self.rewritten(spec, [(self.TABLE_ROW, padded)])
        self.assertEqual(lc.corner_table(table), lc.corner_table(spec))

    def test_row_in_another_table_cannot_supply_a_missing_corner(self):
        other_row = "| `tt_025C_3v30` | 3.30 V |"
        table = self.rewritten(
            ROOT / gl.INTERFACE_DECISION,
            [(self.TABLE_ROW + "\n", ""), (other_row, other_row + "\n" + self.TABLE_ROW)],
        )
        self.assert_table_rejected(table, "no corner-table row for tt_25c_3.30v")

    def test_the_shared_reader_rejects_a_table_that_is_not_the_matrix(self):
        """Before #714 the generator took an extra row and a duplicate, and
        the checker took a row with no partner cell: two grammars, two
        matrix checks. One read validates every row against the ratified matrix."""
        for name, row, word in self.NOT_THE_MATRIX:
            with self.subTest(name):
                self.assert_table_rejected(
                    self.rewritten(ROOT / gl.INTERFACE_DECISION, [(self.TABLE_ROW, row)]),
                    word,
                )

    def test_each_cli_fails_on_a_table_that_is_not_the_matrix(self):
        """The generator CLI shipped all 27 views over a 28-row table. Now
        each malformed table fails the run before a view is written, and the
        checker CLI reports it as the interface it cannot read."""
        out = self.gen()
        for name, row, word in self.NOT_THE_MATRIX:
            with self.subTest(name):
                table = self.rewritten(
                    ROOT / gl.INTERFACE_DECISION, [(self.TABLE_ROW, row)]
                )
                target = self.tmp / f"must-fail-{self.n}"
                rc, said = cli(
                    gl, "--out-dir", target, "--interface-decision", table
                )
                self.assertEqual(rc, 1, said)
                self.assertIn(f"FAIL: RecordError: {table.name}: {word}", said)
                self.assertFalse(target.exists())
                with mock.patch.object(cl, "DECISION", table):
                    rc, said = cli(cl, "--out-dir", out)
                self.assertEqual(rc, 1, said)
                self.assertIn(
                    f"{table.name}: {word}",
                    said,
                )


class LefAreaTest(Scratch):
    """The cell ``area`` is the delivered LEF's ``SIZE``, read through the one
    LEF reader, ``views/lef_syntax.py`` (issue #901), as the two LEF checks
    read the abstract (#875): the generator keeps a projection of that read,
    so a formatting change the reader accepts cannot fail every view, and a
    LEF no area can be taken from fails the run in its own error path."""

    SIZE = "  SIZE 676.5300 BY 611.6250 ;"
    NOT_AN_AREA = (
        ("no SIZE", [(SIZE + "\n", "")], "MACRO sram_256x32 has no SIZE"),
        (
            "SIZE not 'SIZE w BY h'",
            [(SIZE, "  SIZE 676.5300 611.6250 ;")],
            "cannot read 'SIZE 676.5300 611.6250 ;'",
        ),
        (
            "unclosed MACRO",
            [("END sram_256x32\n", "")],
            "unclosed block at the end of the file",
        ),
        (
            "another cell's MACRO",
            [
                ("MACRO sram_256x32\n", "MACRO sram_256x32_array\n"),
                ("END sram_256x32\n", "END sram_256x32_array\n"),
            ],
            "expected one MACRO sram_256x32 in the LEF, found 0",
        ),
    )

    def test_the_area_is_a_projection_of_the_shared_reader(self):
        self.assertIs(gl.parse_lef, lef_syntax.parse_lef)
        self.assertIs(gl.LefError, lef_syntax.LefError)
        with mock.patch.object(gl, "parse_lef", wraps=lef_syntax.parse_lef) as parse:
            self.assertEqual(gl.lef_area(ROOT / gl.LEF), AREA)
        # Decimal keeps the text the file wrote, so the area is the exact
        # product; skip_obs leaves every obstruction unread
        self.assertEqual(parse.call_count, 1)
        self.assertEqual(parse.call_args.kwargs, {"number": Decimal, "skip_obs": True})

    def test_a_size_wrapped_across_lines_and_commented_writes_the_same_views(self):
        """The real ``--lef`` option: a copy of the committed LEF whose only
        change is a ``SIZE`` split over two lines with a comment on the first
        writes the same 27 views and coverage report, byte for byte."""
        committed, wrapped = self.tmp / "committed", self.tmp / "wrapped"
        for out, lef in (
            (committed, ROOT / gl.LEF),
            (
                wrapped,
                self.rewritten(
                    ROOT / gl.LEF, [(self.SIZE, "  SIZE 676.5300 # width\n    BY 611.6250 ;")]
                ),
            ),
        ):
            rc, said = cli(gl, "--out-dir", out, "--lef", lef)
            self.assertEqual(rc, 0, said)
        written = sorted(
            p.relative_to(committed).as_posix() for p in committed.rglob("*") if p.is_file()
        )
        self.assertEqual(len(written), 1 + len(gl.corner_ids()))
        self.assertEqual(
            written,
            sorted(p.relative_to(wrapped).as_posix() for p in wrapped.rglob("*") if p.is_file()),
        )
        for rel in written:
            self.assertEqual((wrapped / rel).read_bytes(), (committed / rel).read_bytes(), rel)
        self.assertEqual(
            coverage(wrapped)["cell"],
            {"name": gl.MACRO, "area_um2": AREA, "area_source": f"{gl.LEF} SIZE"},
        )

    def test_a_lef_no_area_can_be_read_from_fails_the_run(self):
        """Each fails through ``RecordError``, the generator's own failure,
        naming the LEF and the reason, before a view is written. A regex over
        the first 200 lines took the last three as an area."""
        target = self.tmp / "must-fail"
        for name, edits, word in self.NOT_AN_AREA:
            with self.subTest(name):
                lef = self.rewritten(ROOT / gl.LEF, edits)
                rc, said = cli(gl, "--out-dir", target, "--lef", lef)
                self.assertEqual(rc, 1, said)
                self.assertIn(f"FAIL: RecordError: {lef}: {word}", said)
                self.assertFalse(target.exists())


@unittest.skipUnless(HAS_STA, "openroad or the PDK's tech LEF is not available")
class OpenStaTest(Scratch):
    def sta(self, out: Path, report: dict) -> tuple[int, str]:
        path = out / "one.json"
        path.write_text(json.dumps(report))
        said = io.StringIO()
        # The checker hands OpenROAD each view by its resolved path, and the
        # Docker `openroad` wrapper mounts $TMPDIR only under the name it is
        # given. A symlinked TMPDIR is therefore passed on by its physical
        # name, which puts the scratch views and the checker's own script
        # both inside the container.
        tmp = str(Path(tempfile.gettempdir()).resolve())
        with (
            mock.patch.dict("os.environ", TMPDIR=tmp),
            mock.patch.object(tempfile, "tempdir", tmp),
            redirect_stdout(said),
        ):
            rc = st.main(
                ["--lib-dir", str(out / gl.LIB_SUBDIR), "--coverage", str(path)]
            )
        return rc, said.getvalue()

    def slow_view(self, out: Path) -> tuple[dict, Path]:
        """The coverage report under `out` cut to `ss_125c_2.97v`, and that
        corner's view: each test below reads one view in one OpenROAD session."""
        report = coverage(out)
        report["shipped"] = [s for s in report["shipped"] if s["corner_id"] == SLOW]
        return report, out / gl.LIB_SUBDIR / "sram_256x32__ss_125C_2v97.lib"

    def test_opensta_reads_the_view_and_uses_its_numbers(self):
        out = self.gen()
        rc, said = self.sta(out, self.slow_view(out)[0])
        self.assertEqual((rc, said.count("PASS: ss_125C_2v97")), (0, 1), said)
        # 394 arcs and slews at each of the two loads: every bit of every bus.
        self.assertEqual(said.splitlines()[-1], "PASS: 0 of 1 views failed; compared 788 values with OpenSTA")

    def test_each_changed_number_fails_its_own_check(self):
        """A `Q` slew, the `CLK` high width and the rising-`D` hold of
        `arc_d_zero` (issue #840), the slew alone and then all three edited
        in one view: OpenSTA lists each edited number, and nothing else
        differs."""
        out = self.gen()
        report, lib = self.slow_view(out)
        text = lib.read_text()
        rise = q_values(SLEW, gl.SLEW_DECKS, SLOW, RISE)
        hold = bracket_ends(deck_cells(D_ZERO, "arc_d_zero", SLOW)[HOLD])[1]
        later = str(Decimal(hold) + Decimal("0.10"))
        rising_hold = "rise_constraint (scalar) {\n          "
        edited = []
        for pin, old, new in (
            (("    bus (Q)", "\n  }\n"), values(rise), values(["0.500", rise[1]])),
            (CLK_BLOCK, values(["10.00"]), values(["6.00"])),
            (D_BLOCK, rising_hold + values([hold]), rising_hold + values([later])),
        ):
            start = text.index(pin[0])
            block = text[start : text.index(pin[1], start)]
            self.assertEqual(block.count(old), 1, old)
            text = text.replace(block, block.replace(old, new))
            edited.append(text)
        # With the slew alone edited, it is the first line: OpenSTA lists the
        # slew it propagates to each of the 32 output ports at that load.
        lib.write_text(edited[0])
        rc, said = self.sta(out, report)
        self.assertEqual(
            (rc, said.splitlines()[1], said.splitlines()[21]),
            (
                1,
                f"  CLK -> Q[0] slew ^ at 0.020 pF: OpenSTA has 0.5000, the report {Decimal(rise[0]):.4f}",
                f"  and {32 - 20} more",
            ),
            said,
        )
        lib.write_text(text)
        rc, said = self.sta(out, report)
        self.assertEqual(rc, 1, said)
        # The width is listed at both loads, the hold on 32 bits at both and
        # the slew on 32 bits at one. The checker prints the first 20.
        lines = said.splitlines()
        self.assertEqual(
            lines[1:3],
            [
                "  CLK -> CLK width ^ -> v at 0.020 pF: OpenSTA has 6.0000, the report 10.0000",
                "  CLK -> D[0] hold !CEN*!GWEN ^ -> ^ at 0.020 pF: "
                f"OpenSTA has {Decimal(later):.4f}, the report {Decimal(hold):.4f}",
            ],
        )
        self.assertEqual(lines[21], f"  and {2 + 64 + 32 - 20} more")

    def test_opensta_reports_no_check_where_the_d_zero_tables_are_unmeasured(self):
        """At a corner whose `arc_d_zero` row is not a clean PASS the view
        carries neither table, and OpenSTA reports no check for those two
        edges (issue #840). `check_liberty.py` holds the coverage entry to
        listing both as unmeasured."""
        out = self.gen(d_zero=self.d_zero_without(SLOW))
        report = self.slow_view(out)[0]
        (entry,) = report["shipped"]
        self.assertEqual((len(entry["unmeasured"]), d_zero_tables(entry)), (2, []))
        rc, said = self.sta(out, report)
        self.assertEqual((rc, said.count("PASS: ss_125C_2v97")), (0, 1), said)

    def test_a_missing_pin_fails_the_read(self):
        out = self.gen()
        report, lib = self.slow_view(out)
        text = lib.read_text()
        wen = text[text.index(WEN_BLOCK[0]) : text.index(WEN_BLOCK[1])]
        lib.write_text(text.replace(wen, ""))
        rc, said = self.sta(out, report)
        self.assertEqual(rc, 1, said)
        self.assertIn(
            "  [WARNING ORD-2001] LEF macro sram_256x32 pin WEN[0] missing from liberty cell.",
            said,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
