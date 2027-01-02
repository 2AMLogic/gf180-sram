#!/usr/bin/env python3
"""Tests for views/gen_liberty.py and views/check_liberty.py (issue #200).

Both run on the committed records (no PDK, no klt, no ngspice): the generator
reads ``sim/macro-timing/records/20261222-123250-f385d44c.md`` (the delay
and setup/hold decks of the #939 re-collection), the transition record
``sim/macro-timing/records/20261222-143706-d6f81402.md``,
``sim/min-clock-pulse/records/20261222-123251-f385d44c.md`` and the ``arc_d_zero`` record
``sim/macro-timing/records/20261222-123920-f385d44c.md``
into a scratch directory, and every test but the first changes one thing in a
record, a generated Liberty file or the coverage report and asserts the one
rule that must catch it:

* the generator writes all 27 corners from the committed records, writes the
  same bytes twice, and writes the conservative end of each bracket, the last
  CLK-to-Q crossing and the smallest passing pulse width;
* each shipped corner's tables are built once, in matrix order, and its
  Liberty file and the coverage report are both written from that one list;
* each distinct header paragraph is wrapped once per generation (#2518);
* the Liberty files are written at the coverage report's own paths: the output
  loop has no filename template of its own, so the report never names a file
  the run did not write, and a corner that stops shipping leaves no stale
  file (#709); each file's corner metadata is its coverage entry's own too,
  so a partner changed in the report after it is built is the partner the
  file's comment names (#1078);
* the corner matrix is materialized once per record table -- one ordered id
  list per timing table, one numeric-axes lookup per pulse table -- and never
  once per row (#603);
* only the polarity a deck exercised gets a constraint, and each ``when``
  selects the mode its deck measured;
* ``D`` carries a falling setup and a rising hold table only from a clean
  PASS row of the ``arc_d_zero`` record (issue #840): a corner whose row is
  not collected or open still ships, without the two tables and with both
  listed as ``unmeasured`` with the cells of its own row, every other table
  unchanged; a record of another DUT revision, reduced array, exercised
  transition or shape fails the run; and the checker rejects a table that is
  neither written nor listed, one that is both, a listing its row
  contradicts, a reason the row does not carry and a table cited to the
  record of another deck;
* a corner lacking a clean PASS row for one deck is omitted with the cells of
  its own row, never dropped and never back-filled; the first timing record
  (no 100 fF deck, 73 not-collected rows) ships nothing and says why, and so
  does a transition record whose deck ran with an ambiguous edge or not at
  all;
* the ``Q`` transitions (issue #838) are the transition record's own numbers,
  the largest paired edge of each corner's row at each load, cited to that
  record -- which must state the timing record's circuit and the levels the
  columns are read at -- and never to a delay cell;
* a record whose shape changed -- a duplicated or missing corner, a renamed
  column, a summary that disagrees with its table, an empty bracket, a deck
  that no longer exercises the pinned transition, a missing provenance line --
  fails the run rather than feeding a wrong number;
* the pulse table must be exactly the ratified matrix (#585): a duplicated
  row, an off-grid supply, a missing row, a minimum its own map contradicts
  and a misstated floor marker each fail, and the timing record's reused copy
  must agree with the pulse record;
* every header states the records' linear input ramp and, as its slew at the
  library's 10-90 % thresholds, 0.8 of that ramp; all four ``Q`` tables of
  the file are indexed at that slew and the coverage report describes the
  same ramp and index (#2410);
* every header states the bit-line load of the ``min_pulse_width`` values
  (issue #1095): the sweep at the 20 fF lumped stand-in per bit line is
  their source, cited by its record, and the same sweep at the layout-derived
  load -- ``record_markdown.PULSE_RECORD_LAYOUT``, the one pin, whose
  ``Result`` rows are held equal to that record's -- is cited once, after it,
  as a cross-check that reproduced every per-phase row and that models no
  bit-line series resistance and swept each phase alone, never as the source.
  The load follows the selected record: a renamed copy of the default keeps
  both statements, the layout-load record selected as the source is named at
  its own load with no cross-check against itself, a changed record claims no
  cross-check, and a record that states no load fails the run;
* the checker reads the pulse record's ``Result`` table, the section the
  generator reads, and only under the pulse header: the same intact table
  under another heading supplies no citation (#731);
* the checker reads a view's ``CLK`` pair at that view's own corner (#2626):
  the two tables must cite one pulse row whose process, temperature and
  supply are the corner's, so a pair graded FAIL there is refused although
  the row of a corner where it passed holds the same cells, whichever table
  cites it, and no shipped width may cite another corner's row; a supply a
  record spells its own way is still read under that spelling;
* the checker reads that pair from the entry's ``min_pulse_width`` tables as
  a list, in either order, and requires them to be ``CLK``'s two
  unconditional tables alone, each from its own axis (#2710): a generator
  that writes a failed low width on ``CLK`` and the passing one it displaced
  under ``CEN`` has its view refused, as is each of the nine failed pairs
  with its displaced widths copied to ``GWEN`` and ``CEN`` before or after
  ``CLK``'s tables, and a missing, repeated, conditional or other pin's
  table and a width cited to the other axis each are;
* both readers take a pair row's verdict only from the run its own widths
  name (#2681): the ``variant`` cell is the tag of those widths at the
  layout-derived load, for each of the four pairs and for either verdict, so
  each of the 27 rows is refused under each other pair variant and without
  the load suffix, and a corner's failed minima are neither written nor
  accepted on the tag and the PASS of the 8 / 6 ns run;
* the generator and the timing renderer take the pulse record's rows from
  one reader, ``sim/lib/record_markdown.py``: the table under another
  heading supplies none to either (#772), and the record's table headers and
  section titles are that module's objects in both, never a copy on either
  side (#1052);
* the cell ``area`` is the delivered LEF's ``SIZE`` read through the one LEF
  reader, ``views/lef_syntax.py`` (issue #901): the real ``--lef`` option
  writes the same 28 files, byte for byte, from a copy whose ``SIZE`` is
  wrapped across lines and commented, and a LEF without a ``SIZE``, with a
  malformed one, with an unclosed ``MACRO`` or with another cell's ``MACRO``
  fails the run in the generator's own error path;
* the checker, which reads the Liberty back with its own parser, rejects a
  file that does not parse, is not ASCII, states an attribute twice in one
  group (one rule from the library down to each table, a diagnostic naming
  the group and the attribute; the library's two supply maps are two
  attributes), carries the wrong library name, corner, operating
  conditions, pins, directions, ``when``, timing type, table shape or a
  repeated table, or declares a pin, bus or pg_pin of one name twice (#2674);
  a table template that does not state the slew as ``variable_1`` and the
  load as ``variable_2``, read by attribute name in every declaration, so
  the two lines pass in either order and the axes under each other's number
  do not, nor a third axis in any statement form or a template without a
  name (#2719); a value that differs from the coverage
  report, is in one but not the other, or is not the conservative end of a
  clean PASS row the record actually holds; a table whose two index axes are
  not the coverage report's, each axis to its own; a coverage report that is
  not the ratified matrix, ships a file it does not have, omits a corner for
  text its row does not carry or ships one whose row is not clean; and a
  committed view that differs from a fresh regeneration;
* the checker times every group from ``CLK`` and holds the tables a view and
  its coverage agree on to the keys of the OpenSTA checks (#2718): each
  ``timing()`` group of the nominal view is refused under each other name the
  cell declares as its ``related_pin``, each ``Q`` table stated in write mode
  as well is refused at every shipped corner, and a generator that times
  ``Q`` from ``CEN`` at the slow corner, or writes the ``Q`` arc in both
  modes, has each fault named by a whole validation and nothing else said;
* the checker takes a setup or hold table's sweep and its cell of the row
  from the table's own timing type (#2636): the opposite table's sweep, cell
  and number, written to file and coverage alike, is rejected at every such
  table of every shipped corner, and the value trace reads no bracket beyond
  the two of each row's verdict;
* the checker requires of every setup and hold table the deck of its own
  pin, mode and edge (#2686), from a mapping of its own that a generated
  view's groups, edge order and cited decks are held to: each other deck's
  clean bracket of the same sweep, cited truthfully in file and coverage
  alike, is rejected at every such table of every shipped corner whatever it
  reads, and a generator that exchanges the write-mode ``CEN`` and ``WEN``
  sources has all four tables named;
* the freshness check compares what the generator writes -- the files
  directly in ``liberty/`` and the coverage report -- so a backup kept
  elsewhere under the out-dir never fails it, while an extra file in
  ``liberty/`` still does (#736);
* the freshness check holds its two regenerations to each other, path by
  path: a second run that writes other bytes at one path, or one file more
  -- an empty file, which is not an absent one -- fails as not deterministic
  although every delivered file is what the first run wrote (#2640);
* each CLI builds its summary from the coverage report it wrote or validated:
  the generator never reads the text back and the checker reads it once, so a
  report replaced in between is never what the counts come from (#670);
* fresh mode opens each delivered file once per invocation: the coverage
  report and the Liberty texts are parsed from the bytes compared with the
  regeneration, so a view whose clean bytes are put back after its parse
  still fails that comparison (#716);
* the checker parses each record once per validation: one cited as both the
  delay and the transition source is read once for the two roles, each still
  taking its own decks from that one parse, and each distinct source once
  (#908);
* the generator reads each selected record once per run: one cited as both
  the delay and the transition source is read and split once, the transition
  role taking its decks from the delay role's text, and each distinct source
  once (#922);
* the six characterization records are resolved once per run and cited as
  they were selected (issue #940): a renamed copy of each, the
  ``arc_d_zero`` one of a scratch record, is named in the coverage report and
  every Liberty header by the path the generator read and nowhere by the
  committed record's, inside the checkout relative to the repository root and
  outside it absolute, and the checker's ``--fresh`` run on the out-dir alone
  follows those citations for all six roles, an explicit record flag still
  winning over the citation;
* the checker parses the delivered coverage report and selects the six
  records once per invocation (issue #964): validation parses the records
  both regenerations of a ``--fresh`` run are given, the roles are selected
  together -- an override first, then the report's citation, and none from
  the report when a role without an override has no citation to follow --
  and one invocation running both checks keeps each one's diagnostic of a
  missing report;
* the generator reads the selected decks of both records through one reader
  (#913): ``collect()`` asks it once per source, for that source's own decks;
  two distinct headings naming one selected deck fail with the
  duplicate-deck diagnostic in either record, and a transition deck's
  heading states the load its deck name ends in, as a delay deck's must;
* the Liberty corner naming rule and the reader of the decision record's
  corner table have one owner, ``views/liberty_corner.py``: both commands
  read them from there and neither keeps a copy of its own, both projections
  of the one read return the rule's name, supply and partner text for every
  corner, and each, and each CLI, rejects a row whose Liberty name or
  voltage column leaves the rule and a table with an extra, duplicated or
  partner-less row; the checker still reports a coverage entry whose corner
  id is not a corner (#690, #714); one read of the table asks the ratified
  matrix once for the axes under each id and takes no id apart (#2344);
* the pin-capacitance record states each load once (#2712): a pin with two
  rows in the wire table -- the second after or before the first, identical
  to it, or the name without its backticks -- fails the generator before it
  creates its output and fails the checker's own read by the pin's name, and
  so does a corner with two rows in either device-load table; the six wire
  rows are read the same in all 720 orders, and a table the views are not
  read from still repeats its labels;
* the parser also reads the foundry ``gf180mcu_fd_ip_sram`` Liberty files
  (when the PDK is installed), with their tabs, comments, ``memory()``
  groups, omitted semicolons and multi-row values;
* OpenSTA (``views/check_liberty_sta.py``, when ``openroad`` and the PDK are
  installed) reads a view, lists the arcs and values of its coverage entry,
  and refuses a changed number, a changed ``Q`` transition (the slew OpenSTA
  propagates to the output port is read against the table) or a pin missing
  from the Liberty but present in the LEF; at a corner that lists the
  ``arc_d_zero`` tables as unmeasured it lists no arc for them.

Run: python3 scripts/ci/test_gen_liberty.py   (or via `npm run test`)
"""

from __future__ import annotations

import copy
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
# `tt_25c_3.30v`'s CLK-to-Q cells at 20 fF, and what its view and the slowest
# corner's state at both loads.
TT_C20_RISE, TT_C20_FALL = deck_cells(TIMING, "clkq_c20", TT)[RISE : FALL + 1]
TT_RISE = q_values(TIMING, gl.CLKQ_LOAD_PF, TT, RISE)
TT_FALL = q_values(TIMING, gl.CLKQ_LOAD_PF, TT, FALL)
SLOW_RISE = q_values(TIMING, gl.CLKQ_LOAD_PF, SLOW, RISE)
TT_CELL_RISE = values(TT_RISE)
# The same table one picosecond later at the 100 fF load: a value no record
# holds, for the "edited view" cases.
TT_RISE_EDITED = [TT_RISE[0], str(Decimal(TT_RISE[1]) + Decimal("0.001"))]
TT_CELL_RISE_EDITED = values(TT_RISE_EDITED)
FOUNDRY_LIBS = Path.home() / ".ciel/gf180mcuD/libs.ref/gf180mcu_fd_ip_sram/lib"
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
def delivered_opens(
    out: Path, swapped: tuple[Path, bytes] | None = None
) -> Iterator[list[Path]]:
    """While the block runs, every file under `out` opened through
    ``read_text`` or ``read_bytes``; `swapped` as in :func:`read_opens`."""
    with read_opens(lambda p: p.is_relative_to(out), swapped) as opens:
        yield opens


@contextmanager
def coverage_reads(out: Path) -> Iterator[list[Path]]:
    """While the block runs, every open of the coverage report delivered
    under `out` (a regeneration's own scratch copy is not it)."""
    with read_opens(lambda p: p == out / gl.COVERAGE_REPORT) as reads:
        yield reads


@contextmanager
def coverage_parses(report: dict) -> Iterator[list[dict]]:
    """While the block runs, one entry per ``json.loads`` in this process
    whose result is `report`, a delivered coverage report: the checker's own
    parses of it (a regeneration runs in its own process and reads nothing
    delivered)."""
    parses: list[dict] = []
    loads = json.loads

    def parsed(*args, **kwargs):
        result = loads(*args, **kwargs)
        if result == report:
            parses.append(result)
        return result

    with mock.patch.object(json, "loads", parsed):
        yield parses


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


def parsed_records(*paths: Path) -> tuple[cl.RecordTables, ...]:
    """A new parse of each record in `paths`; given none, of the four
    committed records in the argument order of `cl.check_traced`, so a test
    that traces several entries binds the tuple once and passes it starred.
    A test parses the records it checks against and no others: each parse
    carries its own row verdicts (`cl.RecordTables`), and no test shares
    them with another."""
    return tuple(
        cl.record_tables(path.read_text())
        for path in paths or (TIMING, PULSE, SLEW, D_ZERO)
    )


def validate(out: Path, *records: Path | None, **overrides: Path | None):
    """The checker's diagnostics and PASS line for the views under `out`, from
    one invocation's selection; the records are `select_records`' own
    arguments."""
    delivered = cl.DeliveredFiles()
    selection = cl.select_records(out, delivered, *records, **overrides)
    return cl.validate_selected(out, delivered, selection)


def fresh(out: Path, *records: Path | None, **overrides: Path | None) -> list[str]:
    """The checker's `--fresh` comparison alone, with `validate`'s arguments."""
    delivered = cl.DeliveredFiles()
    selection = cl.select_records(out, delivered, *records, **overrides)
    return cl.check_fresh_selected(out, delivered, selection)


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
    return validate(out, timing, pulse, d_zero=d_zero, slew=slew)[0]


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


# `tt_25c_3.30v`'s `arc_d` and `arc_d_zero` rows and what its view states
# from them, read from the records so the `D` fixtures follow a re-measurement
# instead of pinning one collection's numbers (#2468): `arc_d` gives the
# rising setup and the falling hold, `arc_d_zero` the falling setup and the
# rising hold. Each table states the closed end of its own bracket -- the four
# are read one by one, since nothing holds two of them equal -- and the rising
# setup's open end is the number an edited view states in its place.
TT_D = deck_cells(TIMING, "arc_d", TT)
TT_D_ZERO = deck_cells(D_ZERO, "arc_d_zero", TT)
D_RISE_SETUP_OPEN, D_RISE_SETUP = bracket_ends(TT_D[SETUP])
D_FALL_HOLD = bracket_ends(TT_D[HOLD])[1]
D_FALL_SETUP = bracket_ends(TT_D_ZERO[SETUP])[1]
D_RISE_HOLD = bracket_ends(TT_D_ZERO[HOLD])[1]
D_BLOCK, A_BLOCK = ("    bus (D)", "    bus (WEN)"), ("    bus (A)", "    pin (CEN)")
CLK_BLOCK = ("    pin (CLK)", "    bus (D)")
WEN_BLOCK = ("    bus (WEN)", "    bus (Q)")
CEN_BLOCK = ("    pin (CEN)", "    pin (GWEN)")
Q_BLOCK = ("    bus (Q)", "    pg_pin (VDD)")
VDD_BLOCK = ("    pg_pin (VDD)", "    pg_pin (VSS)")
SLEW_AXIS, LOAD_AXIS = "input_net_transition", "total_output_net_capacitance"


def template(*variables: tuple[str, str], name: str = "clk_to_q") -> str:
    """One `lu_table_template` group stating `variables` in the order given."""
    lines = "".join(f"    {n} : {v};\n" for n, v in variables)
    return f"  lu_table_template ({name}) {{\n{lines}  }}\n"


def stated(*variables: tuple[str, str]) -> str:
    """The attributes of a template as the checker's diagnostic quotes them."""
    return str([f"{n} : {v}" for n, v in variables])


# The template every view carries, and the same axes under each other's
# number (#2719).
AXES = (("variable_1", SLEW_AXIS), ("variable_2", LOAD_AXIS))
AXES_EXCHANGED = (("variable_2", SLEW_AXIS), ("variable_1", LOAD_AXIS))
TEMPLATE = template(*AXES)
D_HOLD = 'timing_type : hold_rising;\n        when : "!CEN & !GWEN";\n        fall_constraint'
WEN_HOLD = 'timing_type : hold_rising;\n        when : "!CEN & !GWEN";\n        rise_constraint'
# `CEN`'s write-mode setup group whole (#2677): the one `setup_rising` group
# of the file under `!GWEN`, carrying one table.
CEN_WRITE_SETUP = (
    '      timing () {\n        related_pin : "CLK";\n        timing_type : setup_rising;\n'
    '        when : "!GWEN";\n        fall_constraint (scalar) {\n          values ("0.00");\n'
    "        }\n      }\n"
)
# One `timing()` group of a generated file.
TIMING_GROUP = re.compile(r"      timing \(\) \{\n.*?\n      \}\n", re.S)
# `WEN` hold with the polarity no deck exercised added in front of its own
# (a value no table of the file has, so the text is not `D`'s hold group).
WEN_HOLD_ADDED = WEN_HOLD.replace(
    "rise_constraint",
    'fall_constraint (scalar) {\n          values ("9.99");\n        }\n        rise_constraint',
)


def d_setup_end(ns: str) -> str:
    """The end of `D`'s rising setup table stating `ns`, where its falling
    one begins: the one place in the `D` block where a `fall_constraint`
    follows a table, so the text selects that table whatever the other three
    state."""
    return values([ns]) + ";\n        }\n        fall_constraint (scalar) {"


D_SETUP_END = d_setup_end(D_RISE_SETUP)
TWICE = D_SETUP_END.replace(
    "}",
    "}\n        rise_constraint (scalar) {\n          " + values([D_RISE_SETUP]) + ";\n        }",
)
D_HOLD_GROUP = (
    '      timing () {\n        related_pin : "CLK";\n        '
    + D_HOLD
    + " (scalar) {\n          "
    + values([D_FALL_HOLD])
    + ";\n        }\n        rise_constraint (scalar) {\n          "
    + values([D_RISE_HOLD])
    + ";\n        }\n      }\n"
)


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


A_READ_SETUP = 'when : "!CEN & GWEN";\n        rise_constraint (scalar) {\n          values ("0.00");\n        }\n        fall_constraint (scalar) {\n          values ("0.00");'
A_VALUES_TWICE = A_READ_SETUP.replace(
    'rise_constraint (scalar) {\n          values ("0.00");',
    'rise_constraint (scalar) {\n          values ("0.00");\n          values ("999");',
)
# The PASS line the checker's CLI prints, by shipped and omitted counts, and
# what `--fresh` appends to it.
PASS_LINE = (
    "PASS: {0} Liberty views parse, carry the 109-pin interface, their corner's own operating "
    "conditions and every required timing check, and trace every value to a clean PASS row of "
    "their record; {1} corner(s) omitted with the record's own text\n"
)
FRESH = "; a regeneration is byte-identical\n"


def view_pair(text: str) -> tuple[int, int]:
    """The ``CLK`` (high, low) widths one Liberty text states."""
    clk = text[text.index("    pin (CLK)") : text.index("    bus (D)")]
    return tuple(
        int(Decimal(re.search(table + r' \(scalar\) \{\s*values \("([\d.]+)"\)', clk).group(1)))
        for table in ("rise_constraint", "fall_constraint")
    )


def clk_widths_refused(cid: str, *carried: str) -> str:
    """The pair check's refusal of an entry whose `min_pulse_width` tables
    are not the two `CLK` widths alone (#2710), naming each table the entry
    does carry -- `carried`, rise tables first and each edge's in the
    entry's own order."""
    return (
        f"{cid}: the min_pulse_width tables must be the two CLK widths alone, an unconditional "
        "rise_constraint from ['high'] and fall_constraint from ['low'], but are: "
        + (", ".join(carried) or "none")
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

    def test_the_checker_refuses_a_pair_graded_fail_or_never_run(self):
        out = self.gen()
        report = coverage(out)
        pulse = cl.record_tables(PULSE.read_text())
        pairs = cl.pair_record(PAIR)

        def checked(cid: str, high: str, low: str) -> list[str]:
            entry = copy.deepcopy(next(s for s in report["shipped"] if s["corner_id"] == cid))
            for t in entry["tables"]:
                if t["pin"] == "CLK":
                    t["values"] = [high if t["table"] == "rise_constraint" else low]
            return cl.check_pair(entry, pulse, pairs)

        stated = f"{SLOW}: states the CLK pair "
        self.assertEqual(checked(SLOW, "10.00", "6.00"), [])
        self.assertEqual(checked(SLOW, "8.00", "10.00"), [])
        for high, low in (("8.00", "6.00"),):
            self.assertEqual(
                checked(SLOW, high, low),
                [stated + "8.00 ns high / 6.00 ns low, which the pair record grades FAIL"],
            )
        self.assertEqual(
            checked(SLOW, "12.00", "8.00"),
            [stated + "12.00 ns high / 8.00 ns low, which no record shows passing together"],
        )
        self.assertIn("grades FAIL", checked("tt_25c_2.97v", "6.00", "4.00")[0])

    def test_a_failing_pair_is_not_accepted_on_another_corner_s_row(self):
        """The pair is read at the view's own corner (#2626). `tt_25c_2.97v`
        fails 6 / 4 ns and `tt_25c_3.30v` passes it, and the two pulse rows
        hold the same cells, so a citation moved to the 3.30 V row still
        traces: the trace passes every case here and the pair check alone
        refuses it, with the rise table moved, the fall table, or both. The
        same holds end to end, on views that state the failing pair."""
        out = self.gen()
        report = coverage(out)
        records = parsed_records()
        pulse, pairs = records[1], cl.pair_record(PAIR)
        cid, own, other = "tt_25c_2.97v", "tt/2.970V/25C", "tt/3.300V/25C"
        self.assertEqual(pulse["Result"]["rows"][own][1:], pulse["Result"]["rows"][other][1:])
        self.assertEqual(
            [pairs.rows[own], pairs.rows[other]], [((6, 4), "FAIL"), ((6, 4), "PASS")]
        )

        def stating_6_4(report: dict, *moved: str) -> dict:
            """`cid`'s entry in `report`, stating 6 / 4 ns with the `moved`
            tables citing the 3.30 V row."""
            entry = next(s for s in report["shipped"] if s["corner_id"] == cid)
            for t in entry["tables"]:
                if t["pin"] == "CLK":
                    self.assertEqual(t["record_corner"], [own])
                    t["values"] = ["6.00" if t["table"] == "rise_constraint" else "4.00"]
                    t["pair"] = {"basis": "stated_pair", "high": "6.00", "low": "4.00"}
                    if t["table"] in moved:
                        t["record_corner"] = [other]
            return entry

        cases = {
            (): f"{cid}: states the CLK pair 6.00 ns high / 4.00 ns low, which the pair record grades FAIL",
            **{
                moved: (
                    f"{cid}: the CLK widths must both cite this corner's own pulse row, "
                    f"but cite {high!r} (high) and {low!r} (low)"
                )
                for moved, high, low in (
                    (("rise_constraint",), other, own),
                    (("fall_constraint",), own, other),
                    (("rise_constraint", "fall_constraint"), other, other),
                )
            },
        }
        lib = out / next(s["file"] for s in report["shipped"] if s["corner_id"] == cid)
        text = lib.read_text()
        stated = [
            f'{table} (scalar) {{\n          values ("{width}");'
            for table, width in (("rise_constraint", "8.00"), ("fall_constraint", "6.00"))
        ]
        clk = text.index("    pin (CLK)")
        for table in stated:
            self.assertEqual(text.count(table, clk), 1, table)
        lib.write_text(
            text[:clk]
            + text[clk:]
            .replace(stated[0], stated[0].replace("8.00", "6.00"))
            .replace(stated[1], stated[1].replace("6.00", "4.00"))
        )
        self.assertEqual(view_pair(lib.read_text()), (6, 4))
        for moved, refused in cases.items():
            with self.subTest(moved=moved):
                edited = copy.deepcopy(report)
                entry = stating_6_4(edited, *moved)
                self.assertEqual(cl.check_traced(entry, *records), [])
                self.assertEqual(cl.check_pair(entry, pulse, pairs), [refused])
                (out / gl.COVERAGE_REPORT).write_text(json.dumps(edited, indent=2) + "\n")
                self.assertEqual(validate(out), ([refused], None))

    def test_no_shipped_width_may_cite_another_corner(self):
        """With the shipped widths kept and only the cited corner changed,
        every one of the 27 x 26 x 3 substitutions -- each other corner's
        row, cited by the rise table, the fall table or both -- is refused,
        although the pulse record holds every row cited and many hold the
        very cells the entry quotes, which the trace therefore passes
        (#2626). An entry citing its own row in both tables is not."""
        report = coverage(self.gen())
        records = parsed_records()
        pulse, pairs = records[1], cl.pair_record(PAIR)
        label = {
            s["corner_id"]: t["record_corner"][0]
            for s in report["shipped"]
            for t in s["tables"]
            if t["pin"] == "CLK"
        }
        self.assertEqual(len(set(label.values())), 27)
        substitutions, traced = 0, 0
        for entry in report["shipped"]:
            cid = entry["corner_id"]
            own = label[cid]
            clk = {t["table"]: t for t in entry["tables"] if t["pin"] == "CLK"}
            self.assertEqual(cl.check_pair(entry, pulse, pairs), [])
            for other in label.values():
                if other == own:
                    continue
                for high, low in ((other, own), (own, other), (other, other)):
                    cited = {
                        "corner_id": cid,
                        "tables": [
                            {**clk["rise_constraint"], "record_corner": [high]},
                            {**clk["fall_constraint"], "record_corner": [low]},
                        ],
                    }
                    substitutions += 1
                    traced += not cl.check_traced(cited, *records)
                    self.assertEqual(
                        cl.check_pair(cited, pulse, pairs),
                        [
                            f"{cid}: the CLK widths must both cite this corner's own pulse row, "
                            f"but cite {high!r} (high) and {low!r} (low)"
                        ],
                    )
        self.assertEqual(substitutions, 27 * 26 * 3)
        # The trace cannot be what refuses them: it passes most.
        self.assertGreater(traced, substitutions // 2)

    def test_a_width_under_another_pin_cannot_hide_a_failed_pair(self):
        """`tt_125c_2.97v` fails 8 / 4 ns and ships 8 / 6 ns. A generator that
        writes the failed 4 ns low on `CLK` and keeps the 6 ns it displaced
        as a `min_pulse_width` table of `CEN` writes a view and a report that
        agree and trace. The pair check used to index the widths by edge
        alone, so `CEN`'s 6 ns stood as the low width of the pair and the
        failed clock passed (#2710). That generator run is made here and its
        view refused. At each of the nine corners whose minima fail together,
        the failed pair on `CLK` with the displaced high width copied to
        `GWEN` and the low one to `CEN` is refused the same, listed before
        `CLK`'s tables or after them, although the trace passes every case;
        and without the copies the pair is graded FAIL, so no listing of them
        is what the verdict depends on."""
        cid, lib = "tt_125c_2.97v", "sram_256x32__tt_125C_2v97.lib"
        failed = graded_fail()
        self.assertEqual(failed[lib], {(8, 4)})
        build = gl.coverage_report

        def hidden(*args, **kwargs) -> dict:
            """The generator's report with `cid` stating the failed 4 ns low
            on `CLK` and the shipped 6 ns low under `CEN`, after it."""
            report = build(*args, **kwargs)
            tables = next(s for s in report["shipped"] if s["corner_id"] == cid)["tables"]
            low = tables[-1]
            self.assertEqual(st.table_key(low), ("CLK", "min_pulse_width", None, "fall_constraint"))
            self.assertEqual(low["values"], ["6.00"])
            tables.append(dict(low, pin="CEN"))
            low["values"] = ["4.00"]
            return report

        with mock.patch.object(gl, "coverage_report", side_effect=hidden):
            out = self.gen(name="hidden")
        self.assertEqual(view_pair((out / gl.LIB_SUBDIR / lib).read_text()), (8, 4))
        self.assertEqual(
            validate(out),
            (
                [
                    f"{lib} ({cid}): fall_constraint of CEN min_pulse_width (None) is in the file "
                    "and the coverage report, but no deck measured that table",
                    clk_widths_refused(
                        cid,
                        "rise_constraint of CLK (None) from ['high']",
                        "fall_constraint of CLK (None) from ['low']",
                        "fall_constraint of CEN (None) from ['low']",
                    ),
                ],
                None,
            ),
        )

        report = coverage(self.gen())
        records = parsed_records()
        pulse, pairs = records[1], cl.pair_record(PAIR)
        rise, fall = (
            "{0} of {{0}} (None) from ['{1}']".format(table, axis)
            for table, axis in (("rise_constraint", "high"), ("fall_constraint", "low"))
        )
        hiding = 0
        for entry in report["shipped"]:
            name = Path(entry["file"]).name
            if not failed[name]:
                continue
            ((high, low),) = failed[name]
            stating = copy.deepcopy(entry)
            clk = [t for t in stating["tables"] if t["pin"] == "CLK"]
            self.assertEqual([t["deck"] for t in clk], [["high"], ["low"]])
            copies = [
                dict(copy.deepcopy(t), pin=pin) for t, pin in zip(clk, ("GWEN", "CEN"), strict=True)
            ]
            for t, width in zip(clk, (high, low), strict=True):
                t["values"] = [f"{width}.00"]
            with self.subTest(corner=entry["corner_id"]):
                self.assertEqual(
                    cl.check_pair(stating, pulse, pairs),
                    [
                        f"{entry['corner_id']}: states the CLK pair {high}.00 ns high / {low}.00 ns low, "
                        "which the pair record grades FAIL"
                    ],
                )
                for tables, carried in (
                    (copies + stating["tables"], ("GWEN", "CLK", "CEN", "CLK")),
                    (stating["tables"] + copies, ("CLK", "GWEN", "CLK", "CEN")),
                ):
                    hidden_by = {**stating, "tables": tables}
                    self.assertEqual(cl.check_traced(hidden_by, *records), [])
                    self.assertEqual(
                        cl.check_pair(hidden_by, pulse, pairs),
                        [
                            clk_widths_refused(
                                entry["corner_id"],
                                *(
                                    text.format(pin)
                                    for text, pin in zip((rise, rise, fall, fall), carried, strict=True)
                                ),
                            )
                        ],
                    )
                    hiding += 1
        self.assertEqual(hiding, 9 * 2)

    def test_the_pair_is_the_two_clk_tables_alone_in_either_order(self):
        """The pair check reads every `min_pulse_width` table of an entry as
        a list (#2710): `CLK`'s unconditional `rise_constraint` from the high
        axis and `fall_constraint` from the low one, and nothing else. Listed
        fall first, every shipped entry passes as it does rise first, and a
        pair graded FAIL is graded FAIL. A table missing, one more -- a
        repeated one, one under a condition, one of another pin -- and a
        width cited to the other axis are each refused with every table the
        entry does carry named, whatever the widths are."""
        report = coverage(self.gen())
        pulse, pairs = cl.record_tables(PULSE.read_text()), cl.pair_record(PAIR)

        def named(table: dict) -> str:
            return f"{table['table']} of {table['pin']} ({table['when']!r}) from {table['deck']}"

        def checked(entry: dict, *widths: dict) -> list[str]:
            """The pair check of `entry` with `widths`, in that order, as its
            only `min_pulse_width` tables, after every other table it has."""
            rest = [t for t in entry["tables"] if t["timing_type"] != "min_pulse_width"]
            self.assertEqual(len(rest), len(entry["tables"]) - 2)
            return cl.check_pair({**entry, "tables": [*rest, *widths]}, pulse, pairs)

        shapes = 0
        for entry in report["shipped"]:
            cid = entry["corner_id"]
            rise, fall = (t for t in entry["tables"] if t["timing_type"] == "min_pulse_width")
            self.assertEqual(
                [st.table_key(t) + (t["deck"],) for t in (rise, fall)],
                [
                    ("CLK", "min_pulse_width", None, "rise_constraint", ["high"]),
                    ("CLK", "min_pulse_width", None, "fall_constraint", ["low"]),
                ],
            )
            with self.subTest(corner=cid):
                self.assertEqual(checked(entry, rise, fall), [])
                self.assertEqual(checked(entry, fall, rise), [])
                self.assertEqual(
                    cl.check_pair({**entry, "tables": entry["tables"][::-1]}, pulse, pairs), []
                )
                for widths, carried in (
                    # a width missing
                    ((), ()),
                    ((rise,), (rise,)),
                    ((fall,), (fall,)),
                    # one entry more: repeated, conditional, of another pin
                    ((rise, fall, rise), (rise, rise, fall)),
                    ((rise, fall, fall), (rise, fall, fall)),
                    *(
                        ((rise, fall, extra), carried)
                        for more in ({"when": "!CEN"}, {"pin": "CEN"}, {"pin": "GWEN"})
                        for extra, carried in (
                            ({**rise, **more}, (rise, {**rise, **more}, fall)),
                            ({**fall, **more}, (rise, fall, {**fall, **more})),
                        )
                    ),
                    # the two tables, but not CLK's unconditional ones
                    *(
                        (moved, moved)
                        for more in ({"when": "!CEN"}, {"pin": "CEN"})
                        for moved in (
                            ({**rise, **more}, fall),
                            (rise, {**fall, **more}),
                            ({**rise, **more}, {**fall, **more}),
                        )
                    ),
                    # a width cited to the other axis, or to both
                    *(
                        (moved, moved)
                        for moved in (
                            ({**rise, "deck": ["low"]}, fall),
                            (rise, {**fall, "deck": ["high"]}),
                            ({**rise, "deck": ["low"]}, {**fall, "deck": ["high"]}),
                            ({**rise, "deck": ["high", "low"]}, fall),
                        )
                    ),
                    # two tables of one edge
                    (
                        (rise, {**fall, "table": "rise_constraint"}),
                        (rise, {**fall, "table": "rise_constraint"}),
                    ),
                ):
                    want = [clk_widths_refused(cid, *map(named, carried))]
                    self.assertEqual(checked(entry, *widths), want)
                    shapes += 1
        self.assertEqual(shapes, 22 * 27)

        # Order has no bearing on the verdict of the pair itself either.
        cid = "tt_25c_2.97v"
        entry = copy.deepcopy(next(s for s in report["shipped"] if s["corner_id"] == cid))
        for t in entry["tables"]:
            if t["pin"] == "CLK":
                t["values"] = ["6.00" if t["table"] == "rise_constraint" else "4.00"]
        graded = [f"{cid}: states the CLK pair 6.00 ns high / 4.00 ns low, which the pair record grades FAIL"]
        self.assertEqual(cl.check_pair(entry, pulse, pairs), graded)
        entry["tables"].reverse()
        self.assertEqual(cl.check_pair(entry, pulse, pairs), graded)

    def test_a_citation_names_its_corner_by_axes_and_is_read_by_its_own_label(self):
        """A row label names a corner by its process and temperature as the
        corner id writes them and by its supply as a number, so a record may
        spell a supply its own way (`02.970V`): the generator joins such a
        row to the matrix by millivolts (#585) and cites it as spelled, and
        the checker looks both rows up under that spelling, passing when the
        pulse and the pair record agree on it. A pair record that lacks the
        row as cited, and a pulse record that does, keep their own
        diagnostics (#2626)."""
        cid, own, respelled = "tt_25c_2.97v", "tt/2.970V/25C", "tt/02.970V/25C"
        for label, cited in (
            (own, True),
            (respelled, True),
            ("tt/2.97V/25C", True),
            ("tt/2.9701V/25C", False),
            ("tt/3.300V/25C", False),
            ("ss/2.970V/25C", False),
            ("tt/2.970V/125C", False),
            ("tt/2.970V/-25C", False),
            ("tt/2.970V/025C", False),
            ("tt/2.970V/25C ", False),
            ("tt/2.9.70V/25C", False),
            (cid, False),
            ("zz/9.999V/0C", False),
            ("", False),
            (None, False),
            (7, False),
        ):
            with self.subTest(label=label):
                self.assertIs(cl.cites_corner(label, cid), cited)
        self.assertTrue(cl.cites_corner("ff/3.630V/-40C", "ff_-40c_3.63v"))
        for bad in ("zz", "tt_25c", "tt_25c_2.9.7v", None, 7):
            with self.subTest(corner_id=bad):
                self.assertFalse(cl.cites_corner(own, bad))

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
        errors, passed = validate(out)
        self.assertEqual(errors, [])
        self.assertIn("PASS: 27 Liberty views", passed)
        # The committed pair record has the corner's row under its own label.
        self.assertEqual(
            validate(out, pair=PAIR),
            ([f"{cid}: the CLK pair record has no row {respelled!r}"], None),
        )
        # The committed pulse record does too: the trace reports both
        # citations, and the pair check adds nothing to them.
        self.assertEqual(
            validate(out, None, PULSE),
            (
                [
                    f"{cid}: CLK {table} cites the pulse row {respelled!r}, "
                    "which the pulse record does not have"
                    for table in ("rise_constraint", "fall_constraint")
                ],
                None,
            ),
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
        self.assertIn("6.00 ns high / 4.00 ns low, which the pair record grades FAIL", said)

    def test_a_pair_record_that_hides_a_failure_is_refused(self):
        """8 / 6 ns is read at a corner only while every one of that run's
        failures is a row of the per-corner table."""
        record = self.rewritten(
            PAIR, [("| 8 / 6 ns | 27 | 26 | 1 | 0 |", "| 8 / 6 ns | 27 | 25 | 2 | 0 |")]
        )
        with self.assertRaisesRegex(gl.RecordError, "does not show which corners pass"):
            gl.parse_pairs(record)
        # A second read would see the committed totals and hide the discrepancy.
        with read_opens(lambda p: p == record, (record, PAIR.read_bytes())) as reads:
            pairs = cl.pair_record(record)
        self.assertFalse(pairs.common_totals_match)
        self.assertEqual(reads, [record])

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
                    with self.assertRaisesRegex(cl.LibertyError, want):
                        cl.pair_record(record)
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
        self.assertIn(f"cannot read the ratified interface or the records: {record.name}: {refusal}", said)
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
                self.assertEqual(fresh(out, TIMING, record), [])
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
            self.assertEqual(fresh(out, TIMING, PULSE), [])
        (flags, first), (flags_again, second) = real

        def replayed(again: dict[str, bytes] = second) -> list[str]:
            with regenerations(first, again) as runs:
                errors = fresh(out, TIMING, PULSE)
            self.assertEqual(runs, [(flags, first), (flags_again, again)])
            return errors

        name = f"{gl.LIB_SUBDIR}/sram_256x32__tt_025C_3v30.lib"
        lib = out / name
        clean = lib.read_bytes()
        self.assertEqual(clean.count(TT_CELL_RISE.encode()), 1)
        edited = clean.replace(TT_CELL_RISE.encode(), TT_CELL_RISE_EDITED.encode())
        for differs, again in (
            ("bytes", {**second, name: edited}),
            ("inventory", {**second, f"{gl.LIB_SUBDIR}/empty.lib": b""}),
        ):
            with self.subTest(second_run=differs):
                self.assertEqual(
                    replayed(again),
                    ["the generator is not deterministic: two runs differ"],
                )
        lib.write_bytes(edited)
        self.assertEqual(
            replayed(),
            ["liberty/sram_256x32__tt_025C_3v30.lib differs from a fresh regeneration"],
        )
        lib.write_bytes(clean)
        coverage = (out / gl.COVERAGE_REPORT).read_bytes()
        (out / gl.COVERAGE_REPORT).unlink()
        self.assertEqual(
            fresh(out, TIMING, PULSE),
            [
                "reports/sram_256x32.liberty-coverage.json is generated but not under "
                + str(out)
            ],
        )
        # One invocation running both checks keeps each one's diagnostic of
        # the missing report: validation's read failure, then the generated
        # file the regeneration finds no delivered copy of (#964).
        missing = out / gl.COVERAGE_REPORT
        self.assertEqual(
            cli(cl, "--out-dir", out, "--fresh"),
            (
                1,
                f"FAIL: {missing}: [Errno 2] No such file or directory: '{missing}'\n"
                f"FAIL: {gl.COVERAGE_REPORT} is generated but not under {out}\n"
                "FAIL: 2 Liberty view check(s) failed\n",
            ),
        )
        (out / gl.COVERAGE_REPORT).write_bytes(coverage)
        for backup in (
            "backups/sram_256x32.liberty-coverage.json",
            f"backups/{gl.LIB_SUBDIR}/old.lib",
        ):
            with self.subTest(backup=backup):
                stale = out / backup
                stale.parent.mkdir(parents=True, exist_ok=True)
                stale.write_text("stale\n")
                self.assertEqual(replayed(), [])
        (out / gl.LIB_SUBDIR / "old.lib").write_text("stale\n")
        self.assertEqual(
            replayed(),
            ["liberty/old.lib is under " + str(out) + " but no longer generated"],
        )

    def test_fresh_mode_reads_each_delivered_file_once(self):
        """`--fresh` opens each delivered file once per invocation: the
        coverage report and every Liberty text are parsed from the bytes the
        comparison with the regeneration uses, so a view edited before the
        run still fails that comparison when its clean bytes are put back
        before a second open (#716). The coverage JSON is parsed once per
        invocation as well, and the records it cites are selected once
        (#964): validation parses the six records both regenerations are
        given, and the two regenerations write the same bytes."""
        lib = f"{gl.LIB_SUBDIR}/sram_256x32__tt_025C_3v30.lib"
        records = {
            "--timing-record": str(TIMING),
            "--pulse-record": str(PULSE),
            "--slew-record": str(SLEW),
            "--d-zero-record": str(D_ZERO),
            "--cap-record": str(CAP),
            "--pair-record": str(PAIR),
        }
        for edited in (False, True):
            with self.subTest(edited=edited):
                out = self.gen(name=f"fresh-{edited}")
                generated, report = files_under(out), coverage(out)
                clean = generated[lib]
                want = (0, PASS_LINE.format(27, 0).rstrip("\n") + FRESH)
                if edited:
                    (out / lib).write_bytes(clean + b"\n")
                    want = (
                        1,
                        f"FAIL: {lib} differs from a fresh regeneration\n"
                        "FAIL: 1 Liberty view check(s) failed\n",
                    )
                with (
                    delivered_opens(
                        out, (out / lib, clean) if edited else None
                    ) as opens,
                    coverage_parses(report) as parses,
                    regenerations() as runs,
                    mock.patch.object(
                        cl, "record_tables", wraps=cl.record_tables
                    ) as validated,
                ):
                    rc, said = cli(cl, "--out-dir", out, "--fresh")
                self.assertEqual(
                    sorted(opens), sorted(p for p in out.rglob("*") if p.is_file())
                )
                self.assertEqual((rc, said), want)
                self.assertEqual(len(parses), 1)
                self.assertEqual(
                    [c.args[0] for c in validated.call_args_list],
                    [Path(p).read_text() for p in records.values()],
                )
                self.assertEqual(runs, [(records, generated)] * 2)

    def test_the_six_records_are_selected_together(self):
        """One selection serves both checks (#964): a role's override wins,
        every other role follows the report's citation -- rooted at the
        checkout when relative, as written when absolute -- and when a role
        without an override has no citation to follow, or the report cannot
        be read, none is taken from the report: the overrides stand alone,
        and validation says which of the three it met."""
        out, scratch = self.tmp / "selected", self.tmp / "scratch.md"
        report = out / gl.COVERAGE_REPORT
        report.parent.mkdir(parents=True)
        sources = {
            "timing_record": gl.TIMING_RECORD,
            "pulse_record": str(scratch),
            "slew_record": gl.SLEW_RECORD,
            "d_zero_record": gl.D_ZERO_RECORD,
            "cap_record": gl.CAP_RECORD,
            "pair_record": gl.PAIR_RECORD,
        }

        def selected(**overrides: Path) -> cl.Selection:
            report.write_text(json.dumps({"sources": sources}))
            return cl.select_records(out, cl.DeliveredFiles(), **overrides)

        self.assertEqual(
            selected(slew=D_ZERO),
            cl.Selection(
                {"sources": sources},
                None,
                {
                    "timing_record": TIMING,
                    "pulse_record": scratch,
                    "slew_record": D_ZERO,
                    "d_zero_record": D_ZERO,
                    "cap_record": CAP,
                    "pair_record": PAIR,
                },
                None,
            ),
        )
        alone = {
            "timing_record": None,
            "pulse_record": None,
            "slew_record": D_ZERO,
            "d_zero_record": None,
            "cap_record": None,
            "pair_record": None,
        }
        cases = (
            (
                ...,
                KeyError,
                f"{report}: names no timing_record, slew_record, pulse_record, d_zero_record, cap_record and pair_record",
            ),
            (
                5,
                TypeError,
                "cannot read the ratified interface or the records: unsupported operand "
                f"type(s) for /: '{type(ROOT).__name__}' and 'int'",
            ),
        )
        for uncited, reason, diagnostic in cases:
            with self.subTest(uncited=uncited):
                kept = sources.pop("pulse_record")
                if uncited is not ...:
                    sources["pulse_record"] = uncited
                selection = selected(slew=D_ZERO)
                self.assertEqual(selection.records, alone)
                self.assertIsInstance(selection.unselected, reason)
                self.assertIsNone(selection.unread)
                self.assertEqual(
                    validate(out, slew=D_ZERO), ([diagnostic], None)
                )
                # The role's own override makes its citation unnecessary.
                selection = selected(pulse=PULSE)
                self.assertEqual(
                    selection.records,
                    {
                        "timing_record": TIMING,
                        "pulse_record": PULSE,
                        "slew_record": SLEW,
                        "d_zero_record": D_ZERO,
                        "cap_record": CAP,
                        "pair_record": PAIR,
                    },
                )
                self.assertIsNone(selection.unselected)
                sources["pulse_record"] = kept
        report.unlink()
        selection = cl.select_records(out, cl.DeliveredFiles(), slew=D_ZERO)
        self.assertEqual(selection.records, alone)
        self.assertIsNone(selection.report)
        self.assertIsInstance(selection.unread, FileNotFoundError)
        self.assertEqual(
            validate(out, slew=D_ZERO),
            ([f"{report}: {selection.unread}"], None),
        )

    def test_values_are_the_conservative_end_of_the_record(self):
        out = self.gen()
        text = (out / gl.LIB_SUBDIR / "sram_256x32__tt_025C_3v30.lib").read_text()
        self.assertIn(TT_CELL_RISE + ";", text)
        self.assertIn(values(TT_FALL) + ";", text)
        d = text[text.index("    bus (D)") : text.index("    bus (WEN)")]
        self.assertEqual(d.count("values ("), 4)
        self.assertIn(
            f'when : "!CEN & !GWEN";\n        rise_constraint (scalar) {{\n          values ("{D_RISE_SETUP}");\n        }}\n'
            f'        fall_constraint (scalar) {{\n          values ("{D_FALL_SETUP}");',
            d,
        )
        self.assertIn(
            f'when : "!CEN & !GWEN";\n        fall_constraint (scalar) {{\n          values ("{D_FALL_HOLD}");\n        }}\n'
            f'        rise_constraint (scalar) {{\n          values ("{D_RISE_HOLD}");',
            d,
        )
        clk = text[text.index("    pin (CLK)") : text.index("    bus (D)")]
        self.assertIn('rise_constraint (scalar) {\n          values ("6.00");', clk)
        self.assertIn('fall_constraint (scalar) {\n          values ("4.00");', clk)
        slow = (out / gl.LIB_SUBDIR / "sram_256x32__ss_125C_2v97.lib").read_text()
        self.assertIn('rise_constraint (scalar) {\n          values ("10.00");', slow)
        self.assertIn('fall_constraint (scalar) {\n          values ("6.00");', slow)
        self.assertIn(values(SLOW_RISE) + ";", slow)
        a = slow[slow.index("    bus (A)") : slow.index("    pin (CEN)")]
        self.assertEqual(a.count('when : "!CEN & GWEN";'), 2)
        self.assertEqual(a.count('when : "!CEN & !GWEN";'), 2)
        self.assertEqual(a.count('values ("0.75");'), 4)
        for lib in (out / gl.LIB_SUBDIR).glob("*.lib"):
            self.assertTrue(lib.read_text().isascii(), lib.name)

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

    def test_transition_tables_are_the_slowest_edge_of_the_transition_record(self):
        """`rise_transition` / `fall_transition` are the transition record's
        own numbers: each value is the largest paired transition of its
        corner's row at that load, cited to that very cell, that deck and the
        transition record -- never to a delay cell, and the Liberty file
        carries them on the read-mode Q arc at the delay tables' indexes."""
        out = self.gen()
        record = cl.record_tables(SLEW.read_text())
        report = coverage(out)
        self.assertEqual(report["characterization"]["transition_threshold"], "10 % and 90 % of the corner's own VDD, the same Q bit's own edge in one read")
        self.assertEqual(report["characterization"]["written_end"]["transition"], "largest 10-90 % transition, slowest bit and read")
        for entry in report["shipped"]:
            cid = entry["corner_id"]
            text = (out / entry["file"]).read_text()
            q = text[text.index("    bus (Q)") : text.index("    pg_pin (VDD)")]
            self.assertEqual(q.count("timing () {"), 1, cid)
            for table, column in cl.SLEW_COLUMNS.items():
                t = next(t for t in entry["tables"] if t["table"] == table)
                self.assertEqual(
                    (t["pin"], t["timing_type"], t["when"], t["record_file"], t["deck"], t["index_1"], t["index_2"]),
                    ("Q", "rising_edge", gl.CLKQ_WHEN, "slew_record", list(gl.SLEW_DECKS), [gl.INPUT_SLEW_NS], list(gl.CLKQ_LOAD_PF.values())),
                    (cid, table),
                )
                self.assertEqual(len(t["values"]), 2)
                for value, cell, deck in zip(t["values"], t["record"], t["deck"], strict=True):
                    row = record[deck]["rows"][cid]
                    self.assertEqual(cell, row[column], (cid, table, deck))
                    lo, hi = cell.split("..")
                    self.assertLessEqual(Decimal(lo), Decimal(hi))
                    self.assertEqual(Decimal(value), Decimal(hi), (cid, table, deck))
                self.assertIn(f'{table} (clk_to_q) {{\n          index_1 ("0.080");\n          index_2 ("0.020, 0.100");\n          values ("' + ", ".join(t["values"]) + '");', q)
                self.assertNotIn(f"{table} (scalar)", q)
        tt = (out / gl.LIB_SUBDIR / "sram_256x32__tt_025C_3v30.lib").read_text()
        for table, column in (("rise_transition", RISE), ("fall_transition", FALL)):
            self.assertIn(f'{table} (clk_to_q) {{\n          index_1 ("0.080");\n          index_2 ("0.020, 0.100");\n          ' + values(q_values(SLEW, gl.SLEW_DECKS, TT, column)) + ";", tt)
        self.assertNotIn("zero slew", tt)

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
                        self.assertEqual(validate(out, **{role: mutated})[0], [])
                        errors = validate(ROOT / "views", **{role: mutated})[0]
                        self.assertTrue(any(f"{cid}: shipped although its {deck} row is not a clean PASS" in e for e in errors), errors)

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
                            self.assertEqual(validate(out, **{role: mutated})[0], [])
                            errors = validate(ROOT / "views", **{role: mutated})[0]
                            self.assertTrue(any(f"{cid}: shipped although its {deck} row is not a clean PASS" in e for e in errors), errors)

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
        head = "| " + " | ".join(cl.SLEW_HEAD) + " |"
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
                errors = fresh(ROOT / "views", TIMING, PULSE, slew=mutated)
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

        def checked(out: Path, *records: Path) -> tuple[int, str]:
            """``(exit status, stdout)`` of the checker's `--fresh` run on `out`,
            which parsed exactly `records`, once each and in this order."""
            with mock.patch.object(
                cl, "record_tables", wraps=cl.record_tables
            ) as parsed:
                result = cli(cl, "--out-dir", out, "--fresh")
            self.assertEqual(
                [c.args[0] for c in parsed.call_args_list],
                [p.read_text() for p in (*records, CAP, PAIR)],
            )
            return result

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
            checked(out, mixed, PULSE, D_ZERO),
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
            checked(out, bad_slew, PULSE, bad_delay, D_ZERO),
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
            checked(out, bad_delay, PULSE, bad_slew, D_ZERO),
            (0, PASS_LINE.format(23, 4).rstrip("\n") + FRESH),
        )

        # An arc may exist in both records; its trace still names the
        # source designated for setup/hold.
        entry = copy.deepcopy(report["shipped"][0])
        constraint = next(t for t in entry["tables"] if t["deck"] == ["arc_d"])
        constraint["record_file"] = "slew_record"
        errors = cl.check_traced(
            entry, cl.record_tables(bad_delay.read_text()), cl.record_tables(PULSE.read_text()),
            cl.record_tables(bad_slew.read_text()), cl.record_tables(D_ZERO.read_text()),
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("cites arc_d in slew_record, which is not the record of that deck", errors[0])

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
                other_reason = next(r for _, r in cases if r != reason)
                omitted = report["omitted"][0]
                omitted["missing"]["clkq_slew_c100"] = other_reason
                self.assertEqual(
                    cl.check_omitted(omitted, cl.record_tables(TIMING.read_text()), cl.record_tables(mutated.read_text())),
                    [f"{omitted['corner_id']}: omitted for clkq_slew_c100 as absent, but the reason is {other_reason!r}"],
                )
        self.assert_fails(TIMING, PULSE, "no longer states", "10 %, 50 % and 90 % of each corner's own VDD", slew=TIMING)

    def test_constraint_sources_name_the_pin_they_constrain(self):
        """A swapped CEN/WEN source can still trace to a clean bracket (#2366).
        Read the measured pin directly from each source column."""
        timing = cl.record_tables(TIMING.read_text())
        d_zero = cl.record_tables(D_ZERO.read_text())
        for pin, kind, when, arcs in gl.CONSTRAINT_ARCS:
            for table, deck in arcs:
                record = d_zero if deck == gl.D_ZERO_DECK else timing
                column = record[deck]["head"][2 if kind == "setup" else 3]
                with self.subTest(deck=deck, kind=kind, when=when, table=table):
                    self.assertEqual(column.split()[0], pin)

    def test_only_the_exercised_polarity_carries_a_constraint(self):
        out = self.gen()
        lib = cl.parse_liberty(
            (out / gl.LIB_SUBDIR / "sram_256x32__tt_025C_3v30.lib").read_text(), "tt"
        )[0]
        cell = lib.sub("cell")[0]
        groups = {
            g.arg: {
                (t.attr("timing_type"), t.attr("when")): [s.name for s in t.groups]
                for t in g.sub("timing")
            }
            for g in cell.groups
            if g.name in ("pin", "bus")
        }
        # `A`, `CEN`, `GWEN`, `D` and `WEN` are held to the checker's own
        # mapping (#2686), the one its value trace requires of every
        # citation: the view carries the mapping's setup and hold groups and
        # no other, in the mapping's order, each with its edges in theirs,
        # and the coverage entry cites for each edge the deck mapped to it.
        self.assertEqual(
            [
                ((pin, kind, when), edges)
                for pin, timings in groups.items()
                for (kind, when), edges in timings.items()
                if kind in cl.ARC_CELLS
            ],
            [(group, list(edges)) for group, edges in cl.CONSTRAINT_DECKS.items()],
        )
        cited: dict[tuple, dict[str, str]] = {}
        entry = next(s for s in coverage(out)["shipped"] if s["corner_id"] == TT)
        for t in entry["tables"]:
            if t["timing_type"] in cl.ARC_CELLS:
                (deck,) = t["deck"]
                cited.setdefault((t["pin"], t["timing_type"], t["when"]), {})[t["table"]] = deck
        self.assertEqual(
            [(group, list(edges.items())) for group, edges in cited.items()],
            [(group, list(edges.items())) for group, edges in cl.CONSTRAINT_DECKS.items()],
        )
        # The OpenSTA reader names the same tables (#2677): the setup and
        # hold tables it holds a coverage entry to are the mapping's, and
        # the two it allows only where measured are the `arc_d_zero` ones,
        # so an arc added to one list and not the other fails here.
        self.assertEqual(
            {key for key in st.REQUIRED_TABLES | st.D_ZERO if key[1] in cl.ARC_CELLS},
            {(*group, table) for group, edges in cl.CONSTRAINT_DECKS.items() for table in edges},
        )
        self.assertEqual(st.D_ZERO, set(cl.D_ZERO_TABLES))
        self.assertFalse(st.REQUIRED_TABLES & st.D_ZERO)
        self.assertEqual(
            groups["Q"],
            {
                ("rising_edge", "!CEN & GWEN"): [
                    "cell_rise",
                    "cell_fall",
                    "rise_transition",
                    "fall_transition",
                ]
            },
        )
        self.assertEqual(
            groups["CLK"],
            {("min_pulse_width", None): ["rise_constraint", "fall_constraint"]},
        )
        self.assertEqual(cell.attr("area"), AREA)
        self.assertEqual(lib.attr("nom_voltage"), "3.3")
        self.assertEqual(lib.attr("nom_temperature"), "25")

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

    def test_d_zero_brackets_are_written_from_their_own_record(self):
        """Every corner whose `arc_d_zero` row is a clean PASS carries the
        deck's two tables -- `D` setup of a fall, `D` hold of a rise -- each
        the closed end of that row's cell, cited to that record, and lists
        nothing as unmeasured (issue #840)."""
        report = coverage(self.gen())
        d_zero = cl.record_tables(D_ZERO.read_text())
        for entry in report["shipped"]:
            cid = entry["corner_id"]
            with self.subTest(cid):
                row = d_zero[gl.D_ZERO_DECK]["rows"][cid]
                self.assertEqual(row[1], "complete", row)
                self.assertEqual(entry["unmeasured"], [])
                self.assertEqual(
                    [
                        (
                            t["pin"],
                            t["timing_type"],
                            t["when"],
                            t["table"],
                            t["record_file"],
                            t["sweep"],
                            t["record"],
                        )
                        for t in d_zero_tables(entry)
                    ],
                    [
                        (
                            "D",
                            "setup_rising",
                            "!CEN & !GWEN",
                            "fall_constraint",
                            "d_zero_record",
                            ["setup"],
                            [row[2]],
                        ),
                        (
                            "D",
                            "hold_rising",
                            "!CEN & !GWEN",
                            "rise_constraint",
                            "d_zero_record",
                            ["hold"],
                            [row[3]],
                        ),
                    ],
                )
                for t, cell in zip(d_zero_tables(entry), row[2:]):
                    self.assertEqual(t["values"], [str(cl.conservative(cell))])
        entry = next(
            e for e in report["shipped"] if e["corner_id"] == "tt_25c_3.30v"
        )
        self.assertEqual(
            [t["values"] for t in d_zero_tables(entry)],
            [[D_FALL_SETUP], [D_RISE_HOLD]],
        )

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
                selected = cl.select_records(
                    out, cl.DeliveredFiles(), TIMING, PULSE, d_zero=mutated
                )
                cited = cl.select_records(out, cl.DeliveredFiles())
                self.assertEqual(selected.records, cited.records)
                self.assertEqual(
                    cli(cl, "--out-dir", out, "--fresh"),
                    (0, PASS_LINE.format(27, 0).rstrip("\n") + FRESH),
                )
                # Against the committed record, selected explicitly over the
                # citation the report carries and whose row for this corner is
                # a clean PASS, the same views are a bracket left out.
                self.assertIn(
                    f"{cid}: arc_d_zero is listed as unmeasured although its row is a clean PASS: "
                    f"{deck_cells(D_ZERO, 'arc_d_zero', cid)[1:]}",
                    diagnostics(out, TIMING, PULSE, D_ZERO),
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
                        (
                            f"{cid}: arc_d_zero is listed as unmeasured although its row is a clean PASS: "
                            f"{deck_cells(D_ZERO, 'arc_d_zero', cid)[1:]}"
                        ),
                        "is not a cell of its own row",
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
                cell = cl.parse_liberty(text, entry["file"])[0].sub("cell")[0]
                self.assertEqual(cell.attr("area"), report["cell"]["area_um2"])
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
                self.assertEqual(
                    cl.record_tables(record.read_text())["arc_d_zero"]["rows"][TT][1:],
                    checked[1:],
                )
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
        shape. The checker keeps its own two table headers (#731): a wrong
        read must not be able to agree with itself."""
        for name in (
            "CLKQ_HEAD",
            "SLEW_HEAD",
            "PULSE_REUSE_HEAD",
            "PULSE_REUSE_SECTION",
            "EXERCISED_SECTION",
        ):
            self.assertIs(getattr(gl, name), getattr(rm, name), name)
        self.assertIsNot(cl.CLKQ_HEAD, gl.CLKQ_HEAD)
        self.assertIsNot(cl.SLEW_HEAD, gl.SLEW_HEAD)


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
            cl.spec_corners(),
            {name: (cid, vdd) for cid, (name, vdd) in want.items()},
        )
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
        with mock.patch.object(cl, "DECISION", table):
            with self.assertRaisesRegex(cl.LibertyError, word) as checker:
                cl.spec_corners()
        for raised in (generator, checker):
            self.assertEqual(str(raised.exception), str(shared.exception))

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
                    f"FAIL: cannot read the ratified interface or the records: "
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


class GeneratedViews(Scratch):
    """Generate one baseline per class and give each test a writable copy."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._baseline_tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._baseline_tmp.cleanup)
        cls.baseline = Path(cls._baseline_tmp.name) / "out"
        rc, said = cli(gl, *generator_args(cls.baseline, TIMING, PULSE, SLEW))
        if rc != 0:
            raise AssertionError(f"the baseline generator failed: {said.strip()}")

    def setUp(self):
        super().setUp()
        self.out = self.tmp / "out"
        shutil.copytree(self.baseline, self.out)
        self.report = coverage(self.out)
        self.entry = next(s for s in self.report["shipped"] if s["corner_id"] == TT)
        self.path = self.out / self.entry["file"]
        self.text = self.path.read_text()


class CheckerTest(GeneratedViews):
    def setUp(self):
        super().setUp()
        self.spec, (self.pins, self.directions) = cl.spec_corners(), cl.expected_pins()

    def errors_for(self, text: str, entry: dict | None = None) -> list[str]:
        entry = entry or self.entry
        path = self.out / entry["file"]
        view = cl.ParsedView(text, path.name)
        return cl.check_lib(view, path, entry, AREA, self.spec, self.pins, self.directions)

    def block(self, start: str, end: str) -> str:
        return self.text[self.text.index(start) : self.text.index(end)]

    def test_generated_views_pass_with_one_parse_per_shipped_entry(self):
        timing, pulse, slew, d_zero = parsed_records()
        self.assertEqual(self.errors_for(self.text), [])
        self.assertEqual(
            cl.check_traced(self.entry, timing, pulse, slew, d_zero), []
        )
        self.assertEqual(cl.check_unmeasured(self.entry, d_zero), [])
        with mock.patch.object(cl, "parse_liberty", wraps=cl.parse_liberty) as parse:
            self.assertEqual(diagnostics(self.out, TIMING, PULSE), [])
        self.assertCountEqual(
            [call.args[1] for call in parse.call_args_list],
            [Path(entry["file"]).name for entry in self.report["shipped"]],
        )

    def test_a_view_without_its_transition_tables_is_rejected(self):
        """A view that drops a `Q` transition table, states it as a scalar or
        changes its number fails the read: the transition is a required table
        of the read-mode `Q` arc, held to the coverage report like any other.
        A copy of the table quoted in a leading comment is not the table: the
        faults are laid into `bus (Q)`, where the rule reads them."""
        q = ("    bus (Q)", "    pg_pin (VDD)")
        rise = q_values(SLEW, gl.SLEW_DECKS, TT, RISE)
        edited = [str(Decimal(rise[0]) + Decimal("0.001")), rise[1]]
        group = (
            '        rise_transition (clk_to_q) {\n'
            '          index_1 ("0.080");\n'
            '          index_2 ("0.020, 0.100");\n'
            f"          {values(rise)};\n"
            '        }\n'
        )
        self.text = "/* quoted for illustration:\n" + group + "*/\n" + self.text
        fault = self.fault
        fault(
            "missing",
            group,
            "",
            "rise_transition of Q rising_edge ('!CEN & GWEN') is a required timing table and is not in the file",
            "rise_transition of Q rising_edge ('!CEN & GWEN') is in the coverage report but not in the file",
            block=q,
        )
        fault(
            "scalar",
            group,
            group.replace("(clk_to_q)", "(scalar)"),
            "rise_transition (scalar) carries",
            block=q,
        )
        fault(
            "changed",
            group,
            group.replace(values(rise), values(edited)),
            f"rise_transition of Q rising_edge ('!CEN & GWEN') reads [{', '.join(edited)}], "
            f"the coverage report says [{', '.join(rise)}]",
            block=q,
        )
        self.assertIn("Not in this file because it was not measured: max_capacitance", self.text)
        self.assertNotIn("rise_transition/fall_transition", self.text)

    def pin_block(self, text: str, pin: str) -> tuple[int, int]:
        """Where `pin`'s `pin` or `bus` group lies in a generated file: from
        its opening line to the end of its last `timing()` group."""
        head = next(h for h in (f"    pin ({pin}) {{", f"    bus ({pin}) {{") if h in text)
        start = text.index(head)
        return start, text.index("\n    }", start) + 1

    def without_table(self, text: str, key: tuple) -> str:
        """The file without the table `key` names: cut from the one
        `timing()` group of its pin that states its type and condition, that
        group too when the table was its only one."""
        pin, kind, when, table = key
        start, end = self.pin_block(text, pin)
        cut = [0]

        def edit(m: re.Match) -> str:
            group = m.group(0)
            states = (
                "when :" not in group if when is None else f'when : "{when}";' in group
            )
            if f"timing_type : {kind};" not in group or not states:
                return group
            found = re.search(rf"        {table} \([^)]*\) \{{[^{{}}]*\}}\n", group)
            if not found:
                return group
            cut[0] += 1
            left = group.replace(found.group(0), "", 1)
            return left if re.search(r"        \w+ \([^)]*\) \{", left) else ""

        block = TIMING_GROUP.sub(edit, text[start:end])
        self.assertEqual(cut[0], 1, key)
        return text[:start] + block + text[end:]

    def required_error(self, key: tuple) -> str:
        return (
            f"{self.path.name} ({TT}): {key[3]} of {key[0]} {key[1]} ({key[2]!r}) is a required "
            "timing table and is not in the file"
        )

    def test_the_required_tables_are_the_opensta_checks_own(self):
        """#2677: the tables a view must carry are the set
        ``views/check_liberty_sta.py`` holds each coverage entry to -- one
        set, bound by the checker, not a list of its own -- and every
        committed view carries those 26 and no other but the two of
        `arc_d_zero`."""
        self.assertIs(cl.REQUIRED_TABLES, st.REQUIRED_TABLES)
        self.assertEqual(len(st.REQUIRED_TABLES), 26)
        for entry in coverage(ROOT / "views")["shipped"]:
            tables = {st.table_key(t) for t in entry["tables"]}
            self.assertEqual(tables - st.D_ZERO, st.REQUIRED_TABLES, entry["corner_id"])

    def test_a_table_missing_from_the_view_and_its_coverage_together_is_rejected(self):
        """#2677: write-mode `CEN` setup dropped from the view and from its
        coverage entry together, read-mode setup kept. The presence check
        grouped tables by pin and timing type, so the read table satisfied
        the requirement for the write one and both outputs agreed on the
        omission. The one diagnostic now names the pin, the type, the
        condition and the edge."""
        key = ("CEN", "setup_rising", "!GWEN", "fall_constraint")
        entry = copy.deepcopy(self.entry)
        self.assertEqual(sum(st.table_key(t) == key for t in entry["tables"]), 1)
        entry["tables"] = [t for t in entry["tables"] if st.table_key(t) != key]
        text = self.in_block(CEN_BLOCK, CEN_WRITE_SETUP, "")
        self.assertIn('when : "GWEN";\n        fall_constraint', text)
        self.assertEqual(self.errors_for(text, entry), [self.required_error(key)])

    def test_every_required_table_is_required_by_its_own_key(self):
        """Each of the 26 tables the OpenSTA checker requires, dropped from the
        view and from its coverage entry together, is refused by name and by
        nothing else: a pin's other tables, under another mode or edge,
        cannot stand in for it."""
        for key in sorted(cl.REQUIRED_TABLES):
            with self.subTest(key=key):
                entry = copy.deepcopy(self.entry)
                self.assertEqual(sum(st.table_key(t) == key for t in entry["tables"]), 1)
                entry["tables"] = [t for t in entry["tables"] if st.table_key(t) != key]
                errors = self.errors_for(self.without_table(self.text, key), entry)
                self.assertEqual(errors, [self.required_error(key)])

    def restated(self, text: str, entry: dict, key: tuple, new: tuple) -> tuple[str, dict]:
        """Copy a table under a new key in both the view and its coverage.
        Keep the numbers, axes and citation, and render the extra timing
        group under the pin named by the new key."""
        pin, kind, when, name = new
        source = next(t for t in entry["tables"] if st.table_key(t) == key)
        added = dict(source, pin=pin, timing_type=kind, when=when, table=name)
        group = "\n".join(gl.render_timing(pin, kind, when, [added])) + "\n"
        _start, end = self.pin_block(text, pin)
        return text[:end] + group + text[end:], {**entry, "tables": [*entry["tables"], added]}

    def no_deck_error(self, entry: dict, key: tuple) -> str:
        return (
            f"{Path(entry['file']).name} ({entry['corner_id']}): {key[3]} of {key[0]} {key[1]} "
            f"({key[2]!r}) is in the file and the coverage report, but no deck measured that table"
        )

    def test_no_timing_group_accepts_a_related_pin_other_than_clk(self):
        """#2718: every arc of the macro is timed from `CLK`, so each
        `timing()` group of the nominal view, given each other name the cell
        declares as its `related_pin`, is refused by name and by nothing
        else. The checker used to accept any declared pin, so `Q` timed from
        `CEN` passed: that fault, made in a generator run at the slow corner
        -- one line of one file, every other line of the run's output the
        clean run's, the coverage report's among them -- is the one
        diagnostic of a whole validation. A name that is no pin, two names
        and no `related_pin` at all are refused the same way."""
        owner = re.compile(r"^    (?:pin|bus|pg_pin) \((\w+)\) \{$", re.M)
        related = re.compile(r'        related_pin : "CLK";\n        timing_type : (\w+);\n')
        others = [name for name in owner.findall(self.text) if name != "CLK"]
        self.assertCountEqual(others, ["A", "CEN", "GWEN", "D", "WEN", "Q", "VDD", "VSS"])
        groups = list(related.finditer(self.text))
        measured = cl.REQUIRED_TABLES | cl.D_ZERO_TABLES.keys()
        self.assertEqual(len(groups), len({key[:3] for key in measured}))
        rejected = 0
        for group in groups:
            pin = owner.findall(self.text, 0, group.start())[-1]
            for other in others:
                text = (
                    self.text[: group.start()]
                    + group.group(0).replace('"CLK"', f'"{other}"', 1)
                    + self.text[group.end() :]
                )
                rejected += self.errors_for(text) == [
                    f"{self.path.name} ({TT}): {pin} {group.group(1)} related_pin {other!r} is not CLK"
                ]
        self.assertEqual(rejected, len(groups) * len(others))
        q = related.search(self.text, self.text.index(Q_BLOCK[0]))
        self.assertEqual(q.group(1), "rising_edge")
        for stated, read in (
            ('        related_pin : "CLKK";\n', "'CLKK'"),
            ('        related_pin : "CLK CEN";\n', "'CLK CEN'"),
            ('        related_pin : "A[0]";\n', "'A[0]'"),
            ("", "None"),
        ):
            with self.subTest(related_pin=read):
                line = '        related_pin : "CLK";\n'
                text = self.text[: q.start()] + stated + self.text[q.start() + len(line) :]
                self.assertEqual(
                    self.errors_for(text),
                    [f"{self.path.name} ({TT}): Q rising_edge related_pin {read} is not CLK"],
                )

        render_liberty, render_timing = gl.render_liberty, gl.render_timing

        def q_from_cen(pin: str, *args) -> list[str]:
            lines = render_timing(pin, *args)
            if pin == "Q":
                self.assertEqual(lines[1], '        related_pin : "CLK";')
                lines[1] = '        related_pin : "CEN";'
            return lines

        def slow_q_from_cen(entry: dict, *args) -> str:
            if entry["corner_id"] != SLOW:
                return render_liberty(entry, *args)
            with mock.patch.object(gl, "render_timing", side_effect=q_from_cen):
                return render_liberty(entry, *args)

        with mock.patch.object(gl, "render_liberty", side_effect=slow_q_from_cen):
            out = self.gen(name="q-from-cen")
        slow = next(s for s in self.report["shipped"] if s["corner_id"] == SLOW)
        files = sorted(p.relative_to(self.out) for p in self.out.rglob("*") if p.is_file())
        self.assertEqual(files, sorted(p.relative_to(out) for p in out.rglob("*") if p.is_file()))
        changed = [
            (file.name, clean, faulted)
            for file in files
            for clean, faulted in zip(
                (self.out / file).read_text().splitlines(),
                (out / file).read_text().splitlines(),
                strict=True,
            )
            if clean != faulted
        ]
        self.assertEqual(
            changed,
            [
                (
                    Path(slow["file"]).name,
                    '        related_pin : "CLK";',
                    '        related_pin : "CEN";',
                )
            ],
        )
        self.assertEqual(
            diagnostics(out, TIMING, PULSE),
            [f"{Path(slow['file']).name} ({SLOW}): Q rising_edge related_pin 'CEN' is not CLK"],
        )

    def test_no_shipped_view_accepts_a_q_table_in_write_mode(self):
        """#2718: a write leaves `Q` unchanged
        (`spec/macro-interface-decision.md`), so `Q` has its four tables in
        read mode and none in write mode. Each of the four, at every shipped
        corner, stated once more under `!CEN & !GWEN` with the read arc's own
        numbers and citation -- in the file and in its coverage entry alike
        -- is refused by name and by nothing else. The checker used to hold
        a table the two outputs agreed on to nothing but the record row it
        cited, so a generator that wrote the `Q` arc in both modes passed:
        that run, here, has each of its added tables named at every corner,
        and nothing else said of it."""
        write = "!CEN & !GWEN"
        q_tables = [key for key in sorted(cl.REQUIRED_TABLES) if key[0] == "Q"]
        self.assertEqual(
            [(kind, when) for _pin, kind, when, _table in q_tables],
            [("rising_edge", gl.CLKQ_WHEN)] * 4,
        )
        self.assertNotEqual(write, gl.CLKQ_WHEN)
        added = rejected = 0
        for entry in self.report["shipped"]:
            text = (self.out / entry["file"]).read_text()
            for key in q_tables:
                new = (*key[:2], write, key[3])
                added += 1
                rejected += self.errors_for(*self.restated(text, entry, key, new)) == [
                    self.no_deck_error(entry, new)
                ]
        self.assertEqual((added, rejected), (4 * len(gl.corner_ids()),) * 2)

        build = gl.corner_tables

        def in_both_modes(values: dict) -> list[dict]:
            tables = build(values)
            return tables + [dict(t, when=write) for t in tables if t["pin"] == "Q"]

        with mock.patch.object(gl, "corner_tables", side_effect=in_both_modes):
            out = self.gen(name="q-in-write-mode")
        report = coverage(out)
        for entry in report["shipped"]:
            q = (out / entry["file"]).read_text()
            q = q[slice(*self.pin_block(q, "Q"))]
            self.assertEqual(
                (q.count("timing () {"), q.count(f'when : "{write}";')), (2, 1), entry["corner_id"]
            )
        self.assertEqual(
            diagnostics(out, TIMING, PULSE),
            [
                self.no_deck_error(entry, (*key[:2], write, key[3]))
                for entry in report["shipped"]
                for key in q_tables
            ],
        )

    def test_a_table_the_view_and_its_coverage_agree_on_must_be_a_measured_one(self):
        """#2718: the tables a view may carry are the keys of the OpenSTA
        checks -- the 26 required ones and the two of `arc_d_zero` -- and no
        list of timing types, table names or `when` spellings beside them: a
        table under any other key, stated in the file and in its coverage
        entry alike, is refused for that key alone, whichever part of it is
        the one no deck measured."""
        self.assertEqual(len(cl.REQUIRED_TABLES | cl.D_ZERO_TABLES.keys()), 28)
        for name, key, new in (
            (
                "a clock pulse width on another pin",
                ("CLK", "min_pulse_width", None, "fall_constraint"),
                ("CEN", "min_pulse_width", None, "fall_constraint"),
            ),
            (
                "a timing type no check has",
                ("CEN", "hold_rising", "GWEN", "rise_constraint"),
                ("CEN", "recovery_rising", "GWEN", "rise_constraint"),
            ),
            (
                "a table name no check reads",
                ("Q", "rising_edge", gl.CLKQ_WHEN, "cell_rise"),
                ("Q", "rising_edge", gl.CLKQ_WHEN, "retaining_rise"),
            ),
            (
                "the polarity no deck exercised",
                ("WEN", "hold_rising", "!CEN & !GWEN", "rise_constraint"),
                ("WEN", "hold_rising", "!CEN & !GWEN", "fall_constraint"),
            ),
            (
                "a condition that names no pin",
                ("D", "hold_rising", "!CEN & !GWEN", "fall_constraint"),
                ("D", "hold_rising", "!CEN & !WEN[0]", "fall_constraint"),
            ),
            (
                "a condition that is no expression",
                ("A", "setup_rising", "!CEN & GWEN", "rise_constraint"),
                ("A", "setup_rising", "!CEN &", "rise_constraint"),
            ),
            (
                "a read-mode arc of a write-only pin",
                ("D", "setup_rising", "!CEN & !GWEN", "rise_constraint"),
                ("D", "setup_rising", "!CEN & GWEN", "rise_constraint"),
            ),
            (
                "a condition on the pulse width",
                ("CLK", "min_pulse_width", None, "rise_constraint"),
                ("CLK", "min_pulse_width", "!CEN", "rise_constraint"),
            ),
            (
                "no condition on a mode's arc",
                ("CEN", "setup_rising", "GWEN", "fall_constraint"),
                ("CEN", "setup_rising", None, "fall_constraint"),
            ),
        ):
            with self.subTest(name):
                self.assertIn(key, cl.REQUIRED_TABLES)
                text, entry = self.restated(self.text, self.entry, key, new)
                self.assertEqual(
                    self.errors_for(text, entry), [self.no_deck_error(entry, new)]
                )

    def test_transition_values_come_from_the_transition_record(self):
        """A `Q` transition is traced to the transition record's own row, by
        the checker's own reading: a table cited from the timing record, a
        value below the cited cell's largest end, a delay deck's row cited in
        a transition's place and a transition row that is not a clean PASS
        each fail."""
        timing, pulse, slew, d_zero = parsed_records()
        cid = self.entry["corner_id"]
        rise = next(t for t in self.entry["tables"] if t["table"] == "rise_transition")
        row = slew["clkq_slew_c20"]["rows"][cid]
        self.assertEqual(
            (rise["record_file"], rise["deck"], rise["record"][0]),
            ("slew_record", ["clkq_slew_c20", "clkq_slew_c100"], row[cl.SLEW_COLUMNS["rise_transition"]]),
        )
        self.assertNotIn("clkq_slew_c20", timing)

        def traced(entry, tables=None):
            return cl.check_traced(entry, timing, pulse, tables or slew, d_zero)

        wrong = copy.deepcopy(self.entry)
        next(t for t in wrong["tables"] if t["table"] == "rise_transition")["record_file"] = "timing_record"
        self.assertEqual(traced(wrong), [f"{cid}: Q rise_transition requires slew_record for the Q transition, got 'timing_record'"])
        low = copy.deepcopy(self.entry)
        t = next(t for t in low["tables"] if t["table"] == "rise_transition")
        t["values"][0] = str(Decimal(t["values"][0]) - Decimal("0.001"))
        cell = t["record"][0]
        self.assertEqual(len(traced(low)), 1)
        self.assertTrue(traced(low)[0].startswith(f"{cid}: Q rise_transition writes {t['values'][0]}, but the conservative end of '{cell}' is "), traced(low))
        other = copy.deepcopy(self.entry)
        t = next(t for t in other["tables"] if t["table"] == "rise_transition")
        t["deck"][0], t["record"][0], t["values"][0] = "clkq_c20", TT_C20_RISE, TT_RISE[0]
        self.assertEqual(traced(other), [f"{cid}: Q rise_transition requires clkq_slew_c20 at 0.020 pF and clkq_slew_c100 at 0.100 pF, got {t['deck']} at {t['index_2']}"])
        text = "| " + " | ".join(row) + " |"
        broken = self.rewritten(SLEW, [(text, text.replace("| 160/160 | 0 | 0 | 0 | PASS |", "| 157/160 | 3 | 0 | 0 | FAIL |"))], ("#### `clkq_slew_c20`", "#### `clkq_slew_c100`"))
        tables = cl.record_tables(broken.read_text())
        errors = traced(self.entry, tables)
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(e.startswith(f"{cid}: Q {table} is written from a row that is not a clean PASS: ") for e, table in zip(errors, ["rise_transition", "fall_transition"])), errors)
        self.assertTrue(any(f"{cid}: shipped although its clkq_slew_c20 row is not a clean PASS" in e for e in cl.check_coverage(self.report, self.out / gl.LIB_SUBDIR, timing, tables)))
        self.assertEqual(cl.check_coverage(self.report, self.out / gl.LIB_SUBDIR, timing, slew), [])

    def test_malformed_transition_spans_cannot_be_traced(self):
        timing, pulse, d_zero = parsed_records(TIMING, PULSE, D_ZERO)
        cid = self.entry["corner_id"]
        for table, column in cl.SLEW_COLUMNS.items():
            for i, deck in enumerate(gl.SLEW_DECKS):
                for malformed in ("0.577..0.277", "0.577..0.677 / 0.177..0.277"):
                    with self.subTest(table=table, deck=deck, malformed=malformed):
                        entry = copy.deepcopy(self.entry)
                        t = next(t for t in entry["tables"] if t["table"] == table)
                        old_values = ", ".join(t["values"])
                        t["record"][i], t["values"][i] = malformed, "0.277"
                        # The coverage and Liberty agree with the bogus record,
                        # including the endpoint the old delay parser selected.
                        start = self.text.index(f"{table} (clk_to_q)")
                        text = self.text[:start] + self.text[start:].replace(old_values, ", ".join(t["values"]), 1)
                        self.assertEqual(self.errors_for(text, entry), [])
                        tables = cl.record_tables(SLEW.read_text())
                        tables[deck]["rows"][cid][column] = malformed
                        errors = cl.check_traced(entry, timing, pulse, tables, d_zero)
                        self.assertIn(f"{cid}: Q {table}: not an ordered transition span: {malformed!r}", errors)
                        errors = cl.check_coverage(self.report, self.out / gl.LIB_SUBDIR, timing, tables)
                        self.assertTrue(any(f"{cid}: shipped although its {deck} row is not a clean PASS" in e for e in errors), errors)

    def test_malformed_delay_spans_cannot_be_traced(self):
        """A delay cell whose minimum is above its maximum -- alone, or in
        either span of a twice-crossed cell -- is no more readable than a
        malformed transition: the view's own parse and the Liberty agree with
        the bogus record on the right endpoint it states, but the trace
        cannot read the cell and the row is not a clean PASS (#2685)."""
        pulse, slew, d_zero = parsed_records(PULSE, SLEW, D_ZERO)
        cid = self.entry["corner_id"]
        for table, column in cl.CLKQ_COLUMNS.items():
            for i, deck in enumerate(gl.CLKQ_LOAD_PF):
                cell = next(t for t in self.entry["tables"] if t["table"] == table)["record"][i]
                hi = cell.rsplit("..", 1)[1]
                inverted = f"{hi}..0.001"
                for malformed in (inverted, f"{inverted} / {cell}", f"{cell} / {inverted}"):
                    with self.subTest(table=table, deck=deck, malformed=malformed):
                        entry = copy.deepcopy(self.entry)
                        t = next(t for t in entry["tables"] if t["table"] == table)
                        old_values = ", ".join(t["values"])
                        t["record"][i], t["values"][i] = malformed, "0.001"
                        start = self.text.index(f"{table} (clk_to_q)")
                        text = self.text[:start] + self.text[start:].replace(old_values, ", ".join(t["values"]), 1)
                        self.assertEqual(self.errors_for(text, entry), [])
                        timing = cl.record_tables(TIMING.read_text())
                        timing[deck]["rows"][cid][column] = malformed
                        errors = cl.check_traced(entry, timing, pulse, slew, d_zero)
                        self.assertIn(
                            f"{cid}: Q {table}: not a record cell this checker can read: {malformed!r}",
                            errors,
                        )
                        self.assertTrue(all(e.startswith(cid) for e in errors), errors)
                        errors = cl.check_coverage(self.report, self.out / gl.LIB_SUBDIR, timing, slew)
                        self.assertTrue(any(f"{cid}: shipped although its {deck} row is not a clean PASS" in e for e in errors), errors)

    def test_q_record_decks_must_match_the_load_axis(self):
        records = parsed_records()
        for table, prefix in (
            ("cell_rise", "clkq_c"),
            ("cell_fall", "clkq_c"),
            ("rise_transition", "clkq_slew_c"),
            ("fall_transition", "clkq_slew_c"),
        ):
            for swap_axis in (False, True):
                with self.subTest(table=table, swap_axis=swap_axis):
                    entry = copy.deepcopy(self.entry)
                    t = next(t for t in entry["tables"] if t["table"] == table)
                    # Keep the file and coverage in agreement. Only the
                    # independent check against the measured loads can fail.
                    fields = ("index_2",) if swap_axis else ("values", "record", "deck")
                    old = ", ".join(t[fields[0]])
                    for field in fields:
                        t[field].reverse()
                    start = self.text.index(f"{table} (clk_to_q)")
                    text = self.text[:start] + self.text[start:].replace(old, ", ".join(t[fields[0]]), 1)
                    self.assertEqual(self.errors_for(text, entry), [])
                    self.assertEqual(
                        cl.check_traced(entry, *records),
                        [
                            f"{TT}: Q {table} requires {prefix}20 at 0.020 pF and "
                            f"{prefix}100 at 0.100 pF, got {t['deck']} at {t['index_2']}"
                        ],
                    )

    def test_each_d_zero_table_is_written_or_listed_as_unmeasured(self):
        """A shipped corner accounts for the two `arc_d_zero` tables exactly
        once each: written and traced to that record, or listed as unmeasured
        with cells of its own row there. A table in neither place -- the
        silent way to lose a bracket -- fails, as does one in both, a listing
        the row contradicts, a reason the row does not carry, and a table
        cited to the record of another deck (issue #840)."""

        def unmeasured(entry: dict, d_zero: Path = D_ZERO) -> list[str]:
            return cl.check_unmeasured(entry, cl.record_tables(d_zero.read_text()))

        fall, rise = d_zero_tables(self.entry)
        dropped = copy.deepcopy(self.entry)
        dropped["tables"].remove(fall)
        self.assertEqual(
            unmeasured(dropped),
            [
                "tt_25c_3.30v: fall_constraint of D setup_rising is neither written nor listed as unmeasured: "
                "the arc_d_zero bracket is unaccounted for"
            ],
        )
        report = copy.deepcopy(self.report)
        entry = next(s for s in report["shipped"] if s["corner_id"] == "tt_25c_3.30v")
        entry["tables"] = [t for t in entry["tables"] if t not in (fall, rise)]
        # Each of the two is the last table of its `D` timing group, and is
        # taken out of the `D` block alone: the same table with the same
        # number under another pin stays in the file.
        d = without = self.block(*D_BLOCK)
        for t in (fall, rise):
            last = f'        {t["table"]} (scalar) {{\n          {values(t["values"])};\n        }}\n      }}'
            self.assertEqual(without.count(last), 1, last)
            without = without.replace(last, "      }")
        text = self.text.replace(d, without)
        self.assertEqual(self.errors_for(text, entry), [])
        self.path.write_text(text)
        (self.out / gl.COVERAGE_REPORT).write_text(json.dumps(report))
        self.assertEqual(
            diagnostics(self.out, TIMING, PULSE),
            [
                f"tt_25c_3.30v: {table} of D {kind} is neither written nor listed as unmeasured: "
                "the arc_d_zero bracket is unaccounted for"
                for table, kind in (
                    ("fall_constraint", "setup_rising"),
                    ("rise_constraint", "hold_rising"),
                )
            ],
        )
        listed = [
            {
                "pin": "D",
                "timing_type": t["timing_type"],
                "when": t["when"],
                "table": t["table"],
                "record_file": "d_zero_record",
                "deck": "arc_d_zero",
                "sweep": t["sweep"][0],
                "reason": "sweep not collected (lost_shard)",
            }
            for t in (fall, rise)
        ]
        clean = TT_D_ZERO[1:]
        self.assertEqual(
            unmeasured({**self.entry, "unmeasured": listed}),
            [
                "tt_25c_3.30v: fall_constraint of D setup_rising is both written and listed as unmeasured",
                "tt_25c_3.30v: rise_constraint of D hold_rising is both written and listed as unmeasured",
                f"tt_25c_3.30v: arc_d_zero is listed as unmeasured although its row is a clean PASS: {clean}",
            ]
            + [
                f"tt_25c_3.30v: `unmeasured` {table} of D {kind} gives ['sweep not collected (lost_shard)'], "
                f"which is not a cell of its own row {clean}"
                for table, kind in (
                    ("fall_constraint", "setup_rising"),
                    ("rise_constraint", "hold_rising"),
                )
            ],
        )
        not_collected = self.d_zero_without("tt_25c_3.30v")
        lost = ["not collected (lost_shard)", "not collected", "not collected"]
        self.assertEqual(unmeasured({**entry, "unmeasured": listed}, not_collected), [])
        self.assertEqual(
            unmeasured(
                {**entry, "unmeasured": [{**listed[0], "reason": "sweep complete"}, listed[1]]},
                not_collected,
            ),
            [
                "tt_25c_3.30v: `unmeasured` fall_constraint of D setup_rising gives ['sweep complete'], "
                f"which is not a cell of its own row {lost}"
            ],
        )
        self.assertEqual(
            unmeasured({**entry, "unmeasured": [{**listed[0], "reason": ""}, listed[1]]}, not_collected),
            [
                "tt_25c_3.30v: `unmeasured` fall_constraint of D setup_rising gives ['<no reason>'], "
                f"which is not a cell of its own row {lost}"
            ],
        )
        self.assertEqual(
            unmeasured({**entry, "unmeasured": [listed[0], listed[0]]}, not_collected),
            [
                "tt_25c_3.30v: `unmeasured` lists ('D', 'setup_rising', '!CEN & !GWEN', 'fall_constraint'), "
                "which is not one arc_d_zero table, once",
                "tt_25c_3.30v: rise_constraint of D hold_rising is neither written nor listed as unmeasured: "
                "the arc_d_zero bracket is unaccounted for",
            ],
        )
        self.assertEqual(
            unmeasured({**entry, "unmeasured": [{**listed[0], "deck": "arc_d"}, listed[1]]}, not_collected),
            [
                "tt_25c_3.30v: `unmeasured` fall_constraint of D setup_rising does not name the setup sweep "
                "of arc_d_zero in d_zero_record"
            ],
        )
        without = {k: v for k, v in self.entry.items() if k != "unmeasured"}
        self.assertEqual(
            unmeasured(without),
            [
                "tt_25c_3.30v: shipped without an `unmeasured` list (the arc_d_zero tables it does not carry)"
            ],
        )
        # A table cites the record its deck is in, and no other.
        records = parsed_records()
        moved = copy.deepcopy(self.entry)
        d_zero_tables(moved)[0]["record_file"] = "timing_record"
        next(
            t for t in moved["tables"] if t["pin"] == "D" and t["deck"] == ["arc_d"]
        )["record_file"] = "d_zero_record"
        self.assertEqual(
            cl.check_traced(moved, *records),
            [
                "tt_25c_3.30v: D rise_constraint cites arc_d in d_zero_record, which is not the record of that deck",
                "tt_25c_3.30v: D fall_constraint cites arc_d_zero in timing_record, which is not the record of that deck",
            ],
        )
        wrong = copy.deepcopy(self.entry)
        d_zero_tables(wrong)[0]["values"] = ["-9.99"]
        self.assertEqual(
            cl.check_traced(wrong, *records),
            [
                f"tt_25c_3.30v: D fall_constraint writes -9.99, but the conservative end of {fall['record'][0]!r} "
                f"is {D_FALL_SETUP}"
            ],
        )

    def test_pass_line_comes_from_the_validated_report(self):
        """`validate_selected` pairs an empty diagnostic list with the PASS line
        built from the one coverage report the checks read: the CLI prints it
        with that report's counts, on the committed records or on a fixture
        with an omitted corner, and reads no second copy for them. The 27
        shipped corners are this test's own copy of the class baseline; only
        the fixture is generated here. The line's `--fresh` suffix is checked
        in `GeneratorTest.test_fresh_mode_reads_each_delivered_file_once`."""
        omitted = self.single_omission()
        for timing, out, counts in (
            (TIMING, self.out, (27, 0)),
            (omitted, self.gen(omitted, name="summary-26"), (26, 1)),
        ):
            with self.subTest(timing.name):
                self.assertEqual(
                    validate(out, timing, PULSE),
                    ([], PASS_LINE.format(*counts).rstrip("\n")),
                )
                with coverage_reads(out) as reads:
                    rc, said = cli(
                        cl,
                        "--out-dir",
                        out,
                        "--timing-record",
                        timing,
                        "--pulse-record",
                        PULSE,
                    )
                self.assertEqual(
                    (rc, said, len(reads)), (0, PASS_LINE.format(*counts), 1)
                )

    def test_no_pass_line_beside_a_diagnostic(self):
        """A failed check and every early return pair their diagnostics with
        no PASS line; the CLI prints the diagnostics alone."""
        lib, report = self.path, self.out / gl.COVERAGE_REPORT
        kept = report.read_text()
        self.assertEqual(self.text.count(TT_CELL_RISE), 1)
        lib.write_text(self.text.replace(TT_CELL_RISE, TT_CELL_RISE_EDITED))
        error = (
            "sram_256x32__tt_025C_3v30.lib (tt_25c_3.30v): cell_rise of Q rising_edge "
            f"('!CEN & GWEN') reads [{', '.join(TT_RISE_EDITED)}], the coverage report says [{', '.join(TT_RISE)}]"
        )
        self.assertEqual(validate(self.out, TIMING, PULSE), ([error], None))
        with coverage_reads(self.out) as reads:
            rc, said = cli(
                cl,
                "--out-dir",
                self.out,
                "--timing-record",
                TIMING,
                "--pulse-record",
                PULSE,
            )
        self.assertEqual(
            (rc, said, len(reads)),
            (1, f"FAIL: {error}\nFAIL: 1 Liberty view check(s) failed\n", 1),
        )
        report.write_text("{")
        cases = [validate(self.out, TIMING, PULSE)]
        report.write_text(kept.replace('"timing_record":', '"no_record":'))
        cases.append(validate(self.out, TIMING, PULSE))
        report.write_text(kept)
        cases.append(validate(self.out, self.tmp / "absent.md", PULSE))
        cases.append(validate(self.tmp / "absent"))
        self.assertEqual([summary for _errors, summary in cases], [None] * 4)
        self.assertTrue(all(errors for errors, _summary in cases), cases)

    def in_block(self, block: tuple[str, str], old: str, new: str) -> str:
        """The file with `old` replaced by `new` once, inside one pin/bus block."""
        text = self.block(*block)
        self.assertEqual(text.count(old), 1, old)
        return self.text.replace(text, text.replace(old, new, 1))

    def fault(
        self,
        name: str,
        old: str,
        new: str,
        *messages: str,
        block: tuple[str, str] | None = None,
    ) -> None:
        """Check one malformed view, once: the nominal file with `old`
        replaced by `new` at its only occurrence -- in the whole file, or
        inside one pin/bus `block`. The checker must reject it with at most
        six diagnostics, and each of `messages` must be part of one of them."""
        with self.subTest(name):
            if block:
                text = self.in_block(block, old, new)
            else:
                self.assertEqual(self.text.count(old), 1, old)
                text = self.text.replace(old, new, 1)
            errors = self.errors_for(text)
            self.assertTrue(errors, "the checker accepted the fault")
            self.assertLessEqual(len(errors), 6, errors)
            for message in messages:
                self.assertTrue(any(message in e for e in errors), (message, errors))

    def test_each_fault_is_caught_with_a_readable_report(self):
        """Faults that need only be rejected, in at most six diagnostics.
        Those whose diagnostic is also pinned are declared once, in
        `test_each_rule_names_itself`, and held to the same bound there."""
        fault = self.fault
        fault("missing semicolon", "nom_temperature : 25;", "nom_temperature : 25")
        fault(
            "unclosed group",
            "      pg_type : primary_ground;\n    }\n  }\n}",
            "      pg_type : primary_ground;\n  }\n}",
        )
        fault("non-ascii", "supply 3.30 V.", "supply 3.30 V \u2212 text.")
        fault(
            "library name",
            "library (sram_256x32__tt_025C_3v30) {",
            "library (sram_256x32__tt_025C_3v63) {",
        )
        fault("nom_temperature", "nom_temperature : 25;", "nom_temperature : 125;")
        fault("voltage map", "voltage_map (VDD, 3.3);", "voltage_map (VDD, 0);")
        fault(
            "slew threshold",
            "slew_upper_threshold_pct_rise : 90.000;",
            "slew_upper_threshold_pct_rise : 50.000;",
        )
        fault(
            "extra pin",
            "    pg_pin (VDD) {",
            "    pin (FOO) {\n      direction : input;\n    }\n    pg_pin (VDD) {",
        )
        fault(
            "wrong direction",
            "      bus_type : DATA_BUS;\n      direction : output;",
            "      bus_type : DATA_BUS;\n      direction : input;",
        )
        fault(
            "unknown timing type",
            'timing_type : hold_rising;\n        when : "GWEN";',
            'timing_type : recovery_rising;\n        when : "GWEN";',
        )
        fault("missing D hold type, when and table name", D_HOLD, "", block=D_BLOCK)
        fault(
            "related pin missing",
            'related_pin : "CLK";\n        timing_type : min_pulse_width;',
            'related_pin : "CLKK";\n        timing_type : min_pulse_width;',
        )
        fault(
            "missing boundary between D setup tables",
            D_SETUP_END,
            "",
            block=D_BLOCK,
        )
        fault(
            "not a number",
            A_READ_SETUP,
            A_READ_SETUP.replace(
                'fall_constraint (scalar) {\n          values ("0.00");',
                'fall_constraint (scalar) {\n          values ("n/a");',
            ),
        )
        fault(
            "table shape",
            'index_2 ("0.020, 0.100");\n          ' + TT_CELL_RISE + ";",
            'index_2 ("0.020, 0.100");\n          ' + values(TT_RISE[:1]) + ";",
        )
        fault(
            "unknown attribute",
            "      clock : true;",
            "      clock : true;\n      capacitance : 0.01;",
        )
        fault(
            "missing WEN hold type, when and table name",
            WEN_HOLD,
            "",
            block=WEN_BLOCK,
        )
        fault(
            "missing clock pulse width",
            "        timing_type : min_pulse_width;\n",
            "",
            block=CLK_BLOCK,
        )
        fault(
            "timing_sense on a check",
            'timing_type : setup_rising;\n        when : "!CEN & GWEN";',
            'timing_type : setup_rising;\n        timing_sense : positive_unate;\n        when : "!CEN & GWEN";',
        )

    def test_each_rule_names_itself(self):
        """Faults whose diagnostic is pinned, each declared and checked once.
        Besides being rejected in at most six diagnostics, one of them
        states the rule the view broke."""
        fault = self.fault
        fault(
            "nom_voltage",
            "nom_voltage : 3.3;",
            "nom_voltage : 3.6;",
            "nom_voltage is '3.6', expected 3.30",
        )
        fault(
            "clock not declared",
            "      clock : true;\n",
            "",
            "CLK is not declared clock",
        )
        fault(
            "operating conditions",
            "    temperature : 25;",
            "    temperature : 125;",
            "operating_conditions 'tt_025C_3v30' is not 25 C and 3.30 V",
        )
        fault(
            "area",
            f"area : {AREA};",
            "area : 1;",
            f"cell area is '1', the coverage report says {AREA}",
        )
        fault(
            "when names no pin",
            D_HOLD,
            D_HOLD.replace("!GWEN", "!WEN[0]"),
            "fall_constraint of D hold_rising ('!CEN & !WEN[0]') is in the file but not in the coverage report",
            "fall_constraint of D hold_rising ('!CEN & !GWEN') is a required timing table and is not in the file",
            block=D_BLOCK,
        )
        fault(
            "a condition on the pulse width",
            "        timing_type : min_pulse_width;\n",
            '        timing_type : min_pulse_width;\n        when : "!CEN";\n',
            "rise_constraint of CLK min_pulse_width ('!CEN') is in the file but not in the coverage report",
            "rise_constraint of CLK min_pulse_width (None) is a required timing table and is not in the file",
            block=CLK_BLOCK,
        )
        fault(
            "related pin is another declared pin",
            'related_pin : "CLK";\n        timing_type : min_pulse_width;',
            'related_pin : "CEN";\n        timing_type : min_pulse_width;',
            "CLK min_pulse_width related_pin 'CEN' is not CLK",
        )
        fault(
            "repeated table",
            D_SETUP_END,
            TWICE,
            "D setup_rising timing carries tables ['rise_constraint', 'rise_constraint', 'fall_constraint']",
            block=D_BLOCK,
        )
        fault(
            "repeated timing group",
            D_HOLD_GROUP,
            D_HOLD_GROUP * 2,
            "D hold_rising timing repeats fall_constraint",
            block=D_BLOCK,
        )
        fault(
            "missing D hold timing group",
            D_HOLD_GROUP,
            "",
            "fall_constraint of D hold_rising ('!CEN & !GWEN') is a required timing table and is not in the file",
            block=D_BLOCK,
        )
        fault(
            "missing bus",
            self.block(*WEN_BLOCK),
            "",
            "pins differ from the ratified interface: missing ['WEN[0]'",
            "fall_constraint of WEN setup_rising ('!CEN & !GWEN') is a required timing table and is not in the file",
            "rise_constraint of WEN hold_rising ('!CEN & !GWEN') is a required timing table and is not in the file",
        )
        fault(
            "unexercised polarity added",
            WEN_HOLD,
            WEN_HOLD_ADDED,
            "fall_constraint of WEN hold_rising ('!CEN & !GWEN') is in the file but not in the coverage report",
            block=WEN_BLOCK,
        )

    def test_a_name_declared_twice_is_rejected_whichever_comes_last(self):
        """A `pin`, `bus` or `pg_pin` of a name an earlier declaration of any
        of the three kinds holds is refused by name, whichever comes last and
        whatever the two state (#2674): the later one used to stand in for
        the first, so an edited `Q` bus in front of the real one passed, and
        so did two identical copies."""
        fault = self.fault
        q, clk, vdd = (self.block(*block) for block in (Q_BLOCK, CLK_BLOCK, VDD_BLOCK))
        edited = q.replace(TT_CELL_RISE, TT_CELL_RISE_EDITED)
        self.assertNotEqual(edited, q)
        declared = "'{}' is declared twice in the cell, as {} and {}"
        fault(
            "Q bus twice, the edited copy first",
            q,
            edited + q,
            declared.format("Q", "bus (Q)", "bus (Q)"),
        )
        fault(
            "Q bus twice, the edited copy last",
            q,
            q + edited,
            declared.format("Q", "bus (Q)", "bus (Q)"),
        )
        fault(
            "Q bus twice, identical",
            q,
            q + q,
            declared.format("Q", "bus (Q)", "bus (Q)"),
        )
        fault(
            "a scalar Q beside the bus",
            q,
            q + '    pin (Q) {\n      direction : output;\n    }\n',
            declared.format("Q", "bus (Q)", "pin (Q)"),
        )
        fault(
            "CLK twice",
            clk,
            clk * 2,
            declared.format("CLK", "pin (CLK)", "pin (CLK)"),
        )
        fault(
            "VDD twice",
            vdd,
            vdd * 2,
            declared.format("VDD", "pg_pin (VDD)", "pg_pin (VDD)"),
        )

    def test_a_template_is_read_by_attribute_name_in_either_line_order(self):
        """A table's `index_1` is the input slew and its `index_2` the output
        load because the template states them as `variable_1` and
        `variable_2` (#2719). The two are read by attribute name, so the
        lines pass in either order -- OpenSTA reads both orders alike, and
        the checker used to refuse the second -- and so does a template of
        another name that its tables follow. A table must still name a
        template the library declares."""
        self.assertEqual(self.text.count(TEMPLATE), 1)
        reordered = template(*reversed(AXES))
        renamed = self.text.replace("(clk_to_q)", "(q_by_load)")
        self.assertEqual(renamed.count("(q_by_load)"), 5)  # it and its four tables
        accepted = {
            "as generated": self.text,
            "the two lines in the other order": self.text.replace(TEMPLATE, reordered),
            "renamed with its tables": renamed,
            "renamed and in the other order": renamed.replace(
                template(*AXES, name="q_by_load"),
                template(*reversed(AXES), name="q_by_load"),
            ),
            "a second template no table names": self.text.replace(
                TEMPLATE, TEMPLATE + template(*reversed(AXES), name="spare")
            ),
        }
        self.assertEqual(len(set(accepted.values())), len(accepted))  # five files
        for name, text in accepted.items():
            with self.subTest(name):
                self.assertEqual(self.errors_for(text), [])
        self.fault(
            "a table of a template the library does not declare",
            "cell_rise (clk_to_q)",
            "cell_rise (q_by_load)",
            f"cell_rise (q_by_load) values ['{', '.join(TT_RISE)}'] do not fit q_by_load",
            block=Q_BLOCK,
        )
        with self.subTest("the template renamed without its tables"):
            errors = self.errors_for(
                self.text.replace(TEMPLATE, template(*AXES, name="q_by_load"))
            )
            self.assertEqual(
                sorted(
                    e.split(": ", 1)[1].split(" (")[0]
                    for e in errors
                    if e.endswith("do not fit clk_to_q")
                ),
                ["cell_fall", "cell_rise", "fall_transition", "rise_transition"],
            )

    def test_a_template_with_an_axis_under_another_number_is_rejected(self):
        """The two axes under each other's number -- the one slew is then
        read as the only load, and OpenSTA reports one `Q` delay at 20 and
        at 100 fF -- passed while the checker compared the values in line
        order and dropped their names (#2719), and so did the load as
        `variable_3`. Each is refused, with a missing, repeated, extra or
        misnamed axis, in one diagnostic quoting the attributes as stated.
        Every declaration is read: a faulty template is refused ahead of a
        sound one of its own name, which used to stand in for it, as well as
        behind it, and under a name no table follows."""
        where = f"{self.path.name} ({self.entry['corner_id']})"

        def refused(*variables: tuple[str, str], name: str = "clk_to_q") -> str:
            return (
                f"{where}: lu_table_template {name} states {stated(*variables)}, "
                "expected ['variable_1 : input_net_transition', "
                "'variable_2 : total_output_net_capacitance']"
            )

        v1, v2, v3 = "variable_1", "variable_2", "variable_3"
        for name, variables in {
            "the two numbers exchanged": AXES_EXCHANGED,
            "the two values exchanged": ((v1, LOAD_AXIS), (v2, SLEW_AXIS)),
            "the load as variable_3": ((v1, SLEW_AXIS), (v3, LOAD_AXIS)),
            "the slew as variable_0": (("variable_0", SLEW_AXIS), (v2, LOAD_AXIS)),
            "both one number up": ((v2, SLEW_AXIS), (v3, LOAD_AXIS)),
            "no number": (("variable_", SLEW_AXIS), (v2, LOAD_AXIS)),
            "the slew alone": ((v1, SLEW_AXIS),),
            "the load alone": ((v2, LOAD_AXIS),),
            "no axis": (),
            "a third axis": (*AXES, (v3, LOAD_AXIS)),
            "the load on both": ((v1, LOAD_AXIS), (v2, LOAD_AXIS)),
            "another slew": ((v1, "input_transition_time"), (v2, LOAD_AXIS)),
            "another load": ((v1, SLEW_AXIS), (v2, "total_output_net_capacitances")),
        }.items():
            with self.subTest(name):
                self.assertEqual(
                    self.errors_for(self.text.replace(TEMPLATE, template(*variables))),
                    [refused(*variables)],
                )
        faulty = template(*AXES_EXCHANGED)
        spare = template(*AXES_EXCHANGED, name="spare")
        named = refused(*AXES_EXCHANGED)
        named_spare = refused(*AXES_EXCHANGED, name="spare")
        for name, new, expected in (
            ("ahead of a sound one of its name", faulty + TEMPLATE, [named]),
            ("behind a sound one of its name", TEMPLATE + faulty, [named]),
            ("on both sides of a sound one", faulty + TEMPLATE + faulty, [named] * 2),
            ("ahead, under a name no table follows", spare + TEMPLATE, [named_spare]),
            ("behind, under a name no table follows", TEMPLATE + spare, [named_spare]),
        ):
            with self.subTest(name):
                self.assertEqual(
                    self.errors_for(self.text.replace(TEMPLATE, new)), expected
                )
        # An axis is a simple attribute. One in either other form the grammar
        # has is refused beside the two sound ones, whose count and names it
        # leaves alone, and does not stand in for one of them.
        slew, load = (f"{n} : {v}" for n, v in AXES)
        for name, old, new, expected in (
            ("a third axis as a complex attribute", "  }\n",
             f"    variable_3 ({SLEW_AXIS});\n  }}\n",
             [slew, load, f"variable_3 ({SLEW_AXIS})"]),
            ("a third axis of two values", "  }\n",
             f"    variable_3 ({SLEW_AXIS}, {LOAD_AXIS});\n  }}\n",
             [slew, load, f"variable_3 ({SLEW_AXIS}, {LOAD_AXIS})"]),
            ("a third axis as a group", "  }\n",
             f"    variable_3 ({SLEW_AXIS}) {{ }}\n  }}\n",
             [slew, load, f"variable_3 ({SLEW_AXIS})"]),
            ("the load as a complex attribute", f"{load};",
             f"variable_2 ({LOAD_AXIS});", [slew, f"variable_2 ({LOAD_AXIS})"]),
        ):  # fmt: skip
            with self.subTest(name):
                self.assertEqual(TEMPLATE.count(old), 1)
                self.assertEqual(
                    self.errors_for(
                        self.text.replace(TEMPLATE, TEMPLATE.replace(old, new))
                    ),
                    [
                        f"{where}: lu_table_template clk_to_q states {expected}, expected {[slew, load]}"
                    ],
                )
        with self.subTest("its own index_1 and index_2"):  # complex, and no axis
            own = '    index_1 ("0.080");\n    index_2 ("0.020, 0.100");\n  }\n'
            self.assertEqual(
                self.errors_for(
                    self.text.replace(TEMPLATE, TEMPLATE.replace("  }\n", own))
                ),
                [],
            )
        # A later line does not stand in for an earlier one of its name: the
        # load first stated as `variable_1` is refused by this rule too, not
        # only as a repeated attribute.
        for first in (LOAD_AXIS, SLEW_AXIS):
            twice = ((v1, first), *AXES)
            with self.subTest("variable_1 twice", first=first):
                self.assertCountEqual(
                    self.errors_for(self.text.replace(TEMPLATE, template(*twice))),
                    [
                        f"{where}: library ({self.path.stem}) / lu_table_template (clk_to_q) repeats variable_1",
                        refused(*twice),
                    ],
                )

    def test_a_template_without_a_name_is_rejected(self):
        """An unnamed template and a table that names none are both `()`, and
        matched each other (#2719). The declaration is refused, and is no
        template its tables can fit, blank names included."""
        self.assertEqual(self.text.count("(clk_to_q)"), 5)  # it and its four tables
        tables = ["cell_fall", "cell_rise", "fall_transition", "rise_transition"]
        unnamed = "a lu_table_template has no name"
        for arg in ("()", '("")', '(" ")'):
            with self.subTest(arg):
                errors = [
                    e.split("): ", 1)[1]
                    for e in self.errors_for(self.text.replace("(clk_to_q)", arg))
                ]
                self.assertEqual(errors.count(unnamed), 1)
                self.assertEqual(
                    sorted(e.split(" (")[0] for e in errors if " do not fit " in e),
                    tables,
                )
            with self.subTest(arg, beside="a sound one"):
                spare = TEMPLATE.replace("(clk_to_q)", arg)
                errors = self.errors_for(self.text.replace(TEMPLATE, TEMPLATE + spare))
                self.assertEqual([e.split("): ", 1)[1] for e in errors], [unnamed])

    def repeated(self, text: str) -> list[str]:
        return cl.repeated_attributes(cl.parse_liberty(text, "t")[0])

    def test_only_groups_with_repeated_attributes_format_their_path_once(self):
        text = """library (test) {
            pin (CLK) { direction : input; }
            pin (Q) {
                direction : output;
                direction : output;
                capacitance : 1;
                capacitance : 2;
            }
        }"""
        lib, = cl.parse_liberty(text, "t")
        with mock.patch.object(cl, "shown_group", wraps=cl.shown_group) as shown:
            self.assertEqual(
                cl.repeated_attributes(lib),
                [
                    "library (test) / pin (Q) repeats direction",
                    "library (test) / pin (Q) repeats capacitance",
                ],
            )
        self.assertEqual(shown.call_args_list, [mock.call(lib), mock.call(lib.groups[1])])

    def test_repeated_attributes_follow_first_seen_key_order_within_a_group(self):
        text = """library (test) {
            voltage_map (VDD, 3.3);
            nom_voltage : 3.3;
            voltage_map (VSS, 0);
            voltage_map (VSS, 0);
            voltage_map (VDD, 3.3);
            nom_voltage : 3.3;
        }"""
        # Groups store simple attributes first, then calls in their own file order.
        self.assertEqual(
            self.repeated(text),
            [
                "library (test) repeats nom_voltage",
                "library (test) repeats voltage_map (VDD)",
                "library (test) repeats voltage_map (VSS)",
            ],
        )

    def test_an_attribute_stated_twice_in_one_group_is_rejected_once(self):
        """One rule reads every group, the library down to a table: each
        attribute a group states twice is one diagnostic naming the groups
        from the library down and the attribute, in file order -- in the
        groups a local check used to read (a pin, a timing group) and in
        those none did (the library, an operating condition, a template, a
        type, a table). The library's two supply maps are two attributes,
        and the rule alone rejects each conflicting attribute of #711."""
        lib = "library (sram_256x32__tt_025C_3v30)"
        cell = f"{lib} / cell (sram_256x32)"
        where = f"{self.path.name} ({self.entry['corner_id']})"
        index = 'cell_rise (clk_to_q) {\n          index_1 ("0.080");'
        twice_pin = self.in_block(
            D_BLOCK,
            "      direction : input;",
            "      direction : input;\n      direction : input;",
        )
        twice_timing = self.in_block(
            D_BLOCK,
            D_HOLD_GROUP,
            D_HOLD_GROUP.replace(
                'related_pin : "CLK";',
                'related_pin : "CLK";\n        related_pin : "CLK";',
            ),
        )
        cases = {
            "library, thrice": (
                self.text.replace(
                    "nom_voltage : 3.3;",
                    "nom_voltage : 9;\n  nom_voltage : 9;\n  nom_voltage : 3.3;",
                ),
                f"{lib} repeats nom_voltage",
            ),
            "operating condition": (
                self.text.replace(
                    "    temperature : 25;",
                    "    temperature : 125;\n    temperature : 25;",
                ),
                f"{lib} / operating_conditions (tt_025C_3v30) repeats temperature",
            ),
            "template": (
                self.text.replace(
                    "    variable_1 : input_net_transition;",
                    "    variable_1 : total_output_net_capacitance;\n"
                    "    variable_1 : input_net_transition;",
                ),
                f"{lib} / lu_table_template (clk_to_q) repeats variable_1",
            ),
            "type": (
                self.text.replace(
                    "    bit_width : 32;", "    bit_width : 8;\n    bit_width : 32;"
                ),
                f"{lib} / type (DATA_BUS) repeats bit_width",
            ),
            "pin": (twice_pin, f"{cell} / bus (D) repeats direction"),
            "timing group": (
                twice_timing,
                f"{cell} / bus (D) / timing () repeats related_pin",
            ),
            "table": (
                self.in_block(
                    Q_BLOCK,
                    index,
                    index.replace(
                        'index_1 ("0.080");',
                        'index_1 ("0.080");\n          index_1 ("0.080");',
                    ),
                ),
                f"{cell} / bus (Q) / timing () / cell_rise (clk_to_q) repeats index_1",
            ),
            "simple and complex of one name": (
                self.text.replace(
                    "  capacitive_load_unit (1, pf);",
                    "  capacitive_load_unit (1, pf);\n  capacitive_load_unit : 1;",
                ),
                f"{lib} repeats capacitive_load_unit",
            ),
            "two maps naming no supply": (
                self.text.replace(
                    "  voltage_map (VSS, 0);",
                    "  voltage_map ();\n  voltage_map ();\n  voltage_map (VSS, 0);",
                ),
                f"{lib} repeats voltage_map ()",
            ),
        }
        self.assertIn("  voltage_map (VDD, 3.3);\n  voltage_map (VSS, 0);", self.text)
        self.assertEqual(self.repeated(self.text), [])
        a_table = f"{cell} / bus (A) / timing () / rise_constraint (scalar)"
        issues = {}
        for name, old, new, message in (
            (
                "nom_voltage",
                "nom_voltage : 3.3;",
                "nom_voltage : 9;\n  nom_voltage : 3.3;",
                f"{lib} repeats nom_voltage",
            ),
            ("values", A_READ_SETUP, A_VALUES_TWICE, f"{a_table} repeats values"),
            (
                "VDD map",
                "voltage_map (VDD, 3.3);",
                "voltage_map (VDD, 9);\n  voltage_map (VDD, 3.3);",
                f"{lib} repeats voltage_map (VDD)",
            ),
        ):
            self.assertEqual(self.text.count(old), 1, old)
            issues[name] = (self.text.replace(old, new), message)
        vdd_twice = issues["VDD map"][0]
        for name, (text, message) in (cases | issues).items():
            with self.subTest(name):
                self.assertEqual(self.repeated(text), [message])
                errors = self.errors_for(text)
                self.assertIn(f"{where}: {message}", errors)
                if name in issues:
                    self.assertEqual(errors, [f"{where}: {message}"])
        self.assertEqual(
            self.repeated(vdd_twice.replace(A_READ_SETUP, A_VALUES_TWICE)),
            [f"{lib} repeats voltage_map (VDD)", f"{a_table} repeats values"],
        )

    def test_coverage_axes_must_be_json_arrays(self):
        rise = next(t for t in self.entry["tables"] if t["table"] == "cell_rise")
        for field in ("index_1", "index_2"):
            # Iterating this object would yield exactly the expected coordinates.
            malformed = dict.fromkeys(rise[field], "invalid")
            with self.subTest(field), mock.patch.dict(rise, {field: malformed}):
                self.assertEqual(
                    self.errors_for(self.text),
                    [
                        "sram_256x32__tt_025C_3v30.lib (tt_25c_3.30v): coverage entry "
                        "('Q', 'rising_edge', '!CEN & GWEN', 'cell_rise') "
                        "requires JSON arrays for index_1 and index_2"
                    ],
                )

    def test_a_coverage_entry_that_is_no_corner_is_reported_as_such(self):
        """A shipped entry whose corner id is not a corner of the decision
        record's table is reported in one line, before anything else in the
        file is read (#690)."""
        for bad in ("zz", "tt_25c", "tt_25c_3.30x", None, 7):
            with self.subTest(bad):
                self.assertEqual(
                    self.errors_for(self.text, {**self.entry, "corner_id": bad}),
                    [
                        (
                            f"{self.path.name} ({bad}): the coverage entry does not name "
                            "a corner of the decision record's table"
                        )
                    ],
                )

    def test_values_must_match_the_coverage_report_and_the_record(self):
        setup, hold = TT_D[SETUP:]
        changed = self.in_block(D_BLOCK, D_SETUP_END, d_setup_end(D_RISE_SETUP_OPEN))
        errors = self.errors_for(changed)
        self.assertTrue(
            any(
                f"rise_constraint of D setup_rising ('!CEN & !GWEN') reads [{D_RISE_SETUP_OPEN}], "
                f"the coverage report says [{D_RISE_SETUP}]"
                in e
                for e in errors
            ),
            errors,
        )
        intact, moved = "[0.080] x [0.020, 0.100]", "[0.080, 0.020] x [0.100]"
        rule = "sram_256x32__tt_025C_3v30.lib (tt_25c_3.30v): cell_rise of Q rising_edge is indexed "
        moved_file = self.text.replace(
            'index_1 ("0.080");\n          index_2 ("0.020, 0.100");',
            'index_1 ("0.080, 0.020");\n          index_2 ("0.100");',
            1,
        )
        self.assertEqual(
            self.errors_for(moved_file),
            [rule + f"{moved}, the coverage report says {intact}"],
        )
        report = copy.deepcopy(self.report)
        entry = next(s for s in report["shipped"] if s["corner_id"] == "tt_25c_3.30v")
        rise = next(
            t for t in entry["tables"] if t["pin"] == "Q" and t["table"] == "cell_rise"
        )
        rise["index_1"], rise["index_2"] = ["0.080", "0.020"], ["0.100"]
        self.assertEqual(
            self.errors_for(self.text, entry),
            [rule + f"{intact}, the coverage report says {moved}"],
        )
        rise["index_1"], rise["index_2"] = ["0.080"], ["0.020", "0.100"]
        table = next(
            t
            for t in entry["tables"]
            if t["pin"] == "D" and t["table"] == "rise_constraint"
        )
        table["values"] = [D_RISE_SETUP_OPEN]
        self.assertEqual(self.errors_for(changed, entry), [])
        records = parsed_records()
        self.assertEqual(
            cl.check_traced(entry, *records),
            [
                f"tt_25c_3.30v: D rise_constraint writes {D_RISE_SETUP_OPEN}, "
                f"but the conservative end of {setup!r} is {D_RISE_SETUP}"
            ],
        )
        # A cell the row does not hold: the setup bracket after its own, which
        # opens where that one closes.
        opened, closed = Decimal(D_RISE_SETUP_OPEN), Decimal(D_RISE_SETUP)
        later = f"{closed:+.2f} < T_su <= {closed + closed - opened:+.2f} ns"
        table["values"], table["record"] = [D_RISE_SETUP], [later]
        self.assertEqual(
            cl.check_traced(entry, *records),
            [
                f"tt_25c_3.30v: D rise_constraint cites {later!r}, which is not one cell of its arc_d row"
            ],
        )
        # The row's own hold cell, with the number a view would state for it.
        table["values"], table["record"] = [D_FALL_HOLD], [hold]
        self.assertEqual(
            cl.check_traced(entry, *records),
            [
                f"tt_25c_3.30v: D rise_constraint is a setup arc written from {hold!r}"
            ],
        )
        # Another deck, in the record or not: the table's own deck is
        # required before any row is read (#2686).
        for deck in ("arc_a_r", "arc_zz"):
            with self.subTest(deck=deck):
                table["deck"] = [deck]
                self.assertEqual(
                    cl.check_traced(entry, *records),
                    [
                        "tt_25c_3.30v: D rise_constraint requires arc_d for setup_rising ('!CEN & !GWEN'), "
                        f"got ['{deck}']"
                    ],
                )
        # Its own deck, read from a record that holds no row of it for this
        # corner: neither `arc_d` table has a cell to cite.
        table["deck"] = ["arc_d"]
        without = parsed_records()
        del without[0]["arc_d"]["rows"][TT]
        self.assertEqual(
            cl.check_traced(entry, *without),
            [
                f"tt_25c_3.30v: D {edge} cites arc_d, which has no row for this corner in the timing record"
                for edge in ("rise_constraint", "fall_constraint")
            ],
        )
        slow = copy.deepcopy(
            next(s for s in self.report["shipped"] if s["corner_id"] == "ss_125c_2.97v")
        )
        self.assertEqual(cl.check_traced(slow, *records), [])
        slow["tables"][-1]["record_corner"] = ["ff/2.970V/-40C"]
        self.assertEqual(
            cl.check_traced(slow, *records),
            [
                "ss_125c_2.97v: CLK fall_constraint cites '6 ns' on the low axis, which is not that cell of pulse row "
                "['`ff/2.970V/-40C`', '6 ns', '`4:F 6:P 8:P 10:P 12:P 14:P`', '4 ns (grid floor)', '`4:P 6:P 8:P 10:P`']"
            ],
        )
        slow["tables"][-1]["record_corner"] = ["zz/9.999V/0C"]
        self.assertEqual(
            cl.check_traced(slow, *records),
            [
                "ss_125c_2.97v: CLK fall_constraint cites the pulse row 'zz/9.999V/0C', which the pulse record does not have"
            ],
        )
        slow = copy.deepcopy(
            next(s for s in self.report["shipped"] if s["corner_id"] == "ss_125c_2.97v")
        )
        slow["tables"][-1]["record"] = ["4 ns (grid floor)"]
        self.assertEqual(
            cl.check_traced(slow, *records),
            [
                "ss_125c_2.97v: CLK fall_constraint cites '4 ns (grid floor)' on the low axis, which is not that cell of pulse row "
                "['`ss/2.970V/125C`', '8 ns', '`4:F 6:F 8:P 10:P 12:P 14:P`', '6 ns', '`4:F 6:P 8:P 10:P`']",
            ],
        )
        bad_map = self.rewritten(
            PULSE,
            [
                (
                    "| `ss/2.970V/125C` | 8 ns | `4:F 6:F 8:P 10:P 12:P 14:P` | 6 ns | `4:F 6:P 8:P 10:P` |",
                    "| `ss/2.970V/125C` | 8 ns | `4:F 6:F 8:P 10:P 12:P 14:P` | 6 ns | `4:P 6:P 8:P 10:P` |",
                )
            ],
        )
        self.assert_fails(TIMING, bad_map, "does not follow from its map")
        errors = [
            e
            for e in diagnostics(self.out, TIMING, bad_map)
            if "whose width does not follow" in e
        ]
        self.assertEqual(
            errors,
            [
                "ss_125c_2.97v: CLK fall_constraint is written from a pulse axis whose width does not follow from its map: "
                "['`ss/2.970V/125C`', '8 ns', '`4:F 6:F 8:P 10:P 12:P 14:P`', '6 ns', '`4:P 6:P 8:P 10:P`']"
            ],
        )
        high, low = "`4:F 6:F 8:P 10:P 12:P 14:P`", "`4:F 6:P 8:P 10:P`"
        pulse_row = "| `ss/2.970V/125C` | 8 ns | {0} | 6 ns | {1} |"
        reuse_row = "| `ss_125c_2.97v` | 8 ns | {0} | 6 ns | {1} |"
        for name, maps, deck in (
            ("low axis, FAIL first", (high, "`4:F 6:F 6:P 8:P 10:P`"), "fall_constraint"),
            ("low axis, PASS first", (high, "`4:F 6:P 6:F 8:P 10:P`"), "fall_constraint"),
            (
                "high axis, PASS first",
                ("`4:F 6:P 6:F 8:P 10:P 12:P 14:P`", low),
                "rise_constraint",
            ),
            (
                "high axis, FAIL first",
                ("`4:F 6:F 6:P 8:P 10:P 12:P 14:P`", low),
                "rise_constraint",
            ),
        ):
            with self.subTest(name):
                pulse = self.rewritten(
                    PULSE, [(pulse_row.format(high, low), pulse_row.format(*maps))]
                )
                timing = self.rewritten(
                    TIMING, [(reuse_row.format(high, low), reuse_row.format(*maps))]
                )
                self.assert_fails(timing, pulse, "does not follow from its map")
                self.assertEqual(
                    [
                        e
                        for e in diagnostics(self.out, timing, pulse)
                        if "whose width does not follow" in e
                    ],
                    [
                        "ss_125c_2.97v: CLK "
                        f"{deck} is written from a pulse axis whose width does not follow from its map: "
                        f"['`ss/2.970V/125C`', '8 ns', '{maps[0]}', '6 ns', '{maps[1]}']"
                    ],
                )

    def test_pulse_values_come_from_the_record_s_result_table(self):
        """The checker reads the pulse record's ``Result`` table -- the
        section the generator reads -- and only under the pulse header: the
        same intact table under another heading, a ``Result`` table without
        the header, or the table left past a ``#`` / ``##`` heading that ends
        the ``Result`` section, supplies no row, so every pulse citation of
        every shipped view fails (#731, #882)."""
        missing = [
            f"FAIL: {s['corner_id']}: {t['pin']} {t['table']} cites the pulse row "
            f"{t['record_corner'][0]!r}, which the pulse record does not have"
            for s in self.report["shipped"]
            for t in s["tables"]
            if t["record_file"] == "pulse_record"
        ]
        self.assertEqual(len(missing), 54)
        self.assertEqual(diagnostics(self.out, TIMING, PULSE), [])
        head = (
            "| Corner | min CLK high (ns) | high-axis map | "
            "min CLK low (ns) | low-axis map |"
        )
        for name, (old, new) in {
            "result table under another heading": ("### Result", "### Appendix"),
            "level-one heading before the result table": (
                head,
                f"# Appendix\n\n{head}",
            ),
            "level-two heading before the result table": (
                head,
                f"## Appendix\n\n{head}",
            ),
            "indented heading before the result table": (
                head,
                f"  ## Appendix\n\n{head}",
            ),
            "three-space indent before the heading": (
                head,
                f"   ## Appendix\n\n{head}",
            ),
            "tab after the heading marker": (head, f"#\tAppendix\n\n{head}"),
            "bare heading marker": (head, f"##\n\n{head}"),
            "result table without the pulse header": (
                head,
                head.replace("min CLK high (ns)", "minimum CLK high (ns)"),
            ),
        }.items():
            with self.subTest(name):
                record = self.rewritten(PULSE, [(old, new)])
                rc, said = cli(cl, "--out-dir", self.out, "--pulse-record", record)
                self.assertEqual(
                    (rc, said.splitlines()),
                    (1, [*missing, "FAIL: 54 Liberty view check(s) failed"]),
                )

    def test_clkq_citations_follow_their_edge_even_when_both_measurements_match(self):
        rise, fall = TT_C20_RISE, TT_C20_FALL
        self.assertNotEqual(rise, fall)
        equal = self.rewritten(
            TIMING, [(f"| {rise} | {fall} |", f"| {fall} | {fall} |")]
        )
        out = self.gen(equal)
        with self.subTest("rise table cites the fall column"):
            error = (
                f"tt_25c_3.30v: Q cell_rise cites {fall!r}, "
                f"but the CLK-to-Q rise (ns) column of clkq_c20 contains {rise!r}"
            )
            self.assertEqual(diagnostics(out, TIMING, PULSE), [error])
        with self.subTest("both columns contain the same measurement"):
            self.assertEqual(diagnostics(out, equal, PULSE), [])

    def test_clkq_tables_reject_valid_pulse_citations(self):
        pulse = next(
            t
            for t in self.entry["tables"]
            if t["pin"] == "CLK" and t["deck"] == ["high"]
        )
        q_block = self.block("    bus (Q)", "    pg_pin (VDD)")
        changed = q_block
        expected = []
        for name in ("cell_rise", "cell_fall"):
            table = next(
                t
                for t in self.entry["tables"]
                if t["pin"] == "Q" and t["table"] == name
            )
            old_values = ", ".join(table["values"])
            count = len(table["values"])
            table.update(
                record_file=pulse["record_file"],
                **{
                    field: pulse[field] * count
                    for field in ("values", "record", "deck", "record_corner", "map")
                },
            )
            pulse_values = ", ".join(table["values"])
            changed = changed.replace(
                f'values ("{old_values}")', f'values ("{pulse_values}")'
            )
            expected.append(
                f"tt_25c_3.30v: Q {name} requires timing_record for CLK-to-Q, got 'pulse_record'"
            )

        self.path.write_text(self.text.replace(q_block, changed))
        (self.out / gl.COVERAGE_REPORT).write_text(json.dumps(self.report))
        self.assertEqual(diagnostics(self.out, TIMING, PULSE), expected)

    def test_clkq_trace_requires_the_expected_header_and_row_width(self):
        for name, old, new in (
            (
                "swapped column titles",
                "CLK-to-Q rise (ns) | CLK-to-Q fall (ns)",
                "CLK-to-Q fall (ns) | CLK-to-Q rise (ns)",
            ),
            ("short row", f"{TT_C20_RISE} | {TT_C20_FALL} |", f"{TT_C20_RISE} |"),
        ):
            with self.subTest(name):
                timing = self.rewritten(
                    TIMING, [(old, new)], ("#### `clkq_c20`", "#### `clkq_c100`")
                )
                self.assertIn(
                    "tt_25c_3.30v: Q cell_rise requires a clkq_c20 row "
                    "with the expected CLK-to-Q columns",
                    diagnostics(self.out, timing, PULSE),
                )

    def open_sweep(self, cid: str) -> tuple[Path, list[str]]:
        """The timing record with `cid`'s `arc_d` sweep open where `complete`
        stood, and that row's cells after the corner id: its two brackets as
        the record measured them, behind a status that is not a clean PASS."""
        setup, hold = deck_cells(TIMING, "arc_d", cid)[SETUP:]
        opened = "open (precondition misses 1)"
        mutated = self.rewritten(
            TIMING,
            [(f"| `{cid}` | complete | {setup} |", f"| `{cid}` | {opened} | {setup} |")],
            (ARC_D, ARC_WEN),
        )
        return mutated, [opened, setup, hold]

    def test_shipped_corner_whose_record_row_is_not_clean(self):
        cid = "ff_25c_3.63v"
        mutated, cells = self.open_sweep(cid)
        errors = diagnostics(self.out, mutated, PULSE)
        self.assertIn(
            f"{cid}: shipped although its arc_d row is not a clean PASS: {cells}",
            errors,
        )
        self.assertTrue(all(e.startswith(cid) for e in errors), errors)

    def test_each_timing_row_s_verdict_is_read_once(self):
        """The coverage pass and the value trace share one clean-PASS verdict
        per timing section and corner of the parsed record: the classifier runs
        once per row of the record, never once more per traced value, and a
        record parsed anew -- a fixture override, or another parse of the same
        file -- is read afresh (#680)."""
        rows = (len(gl.TIMING_DECKS + gl.SLEW_DECKS) + len([gl.D_ZERO_DECK])) * len(gl.corner_ids())
        classifier, asked = cl.row_is_clean, []

        def counted(table: dict, row: list[str]) -> bool:
            asked.append((id(table), row[0]))
            return classifier(table, row)

        mutated, _cells = self.open_sweep("ff_25c_3.63v")
        with mock.patch.object(cl, "row_is_clean", counted):
            for timing in (TIMING, mutated):
                with self.subTest(timing.name):
                    asked.clear()
                    diagnostics(self.out, timing, PULSE)
                    self.assertEqual((len(asked), len(set(asked))), (rows, rows))
            asked.clear()
            first, second = cl.record_tables(TIMING.read_text()), cl.record_tables(TIMING.read_text())
            self.assertTrue(first.is_clean("arc_d", "tt_25c_3.30v"))
            self.assertTrue(first.is_clean("arc_d", "tt_25c_3.30v"))
            self.assertEqual(len(asked), 1)
            self.assertTrue(second.is_clean("arc_d", "tt_25c_3.30v"))
            self.assertEqual(len(asked), 2)

    def test_a_setup_or_hold_table_cites_its_own_sweep_s_cell(self):
        """A constraint table takes its sweep and its cell of the row from
        its own timing type, never from what its citation says of itself
        (#2636). The `WEN` setup citation copied into `WEN` hold -- sweep,
        cell and number -- with the file stating that number too, so that
        file and coverage agree, is rejected by the value trace; so is each
        half of the copy alone, a sweep that is absent or misspelled, and a
        table of another timing type cited to a setup/hold row."""
        setup, hold = wen_cells(TT)[SETUP:]
        setup_ns, hold_ns = bracket_ends(setup)[1], bracket_ends(hold)[1]
        self.assertNotEqual(setup_ns, hold_ns)
        records = parsed_records()

        def wen_tables() -> tuple[dict, dict, dict]:
            """A copy of the nominal entry, its `WEN` setup and hold tables."""
            entry = copy.deepcopy(self.entry)
            by_type = {
                t["timing_type"]: t for t in entry["tables"] if t["pin"] == "WEN"
            }
            self.assertEqual(sorted(by_type), ["hold_rising", "setup_rising"])
            return entry, by_type["setup_rising"], by_type["hold_rising"]

        entry, source, target = wen_tables()
        self.assertEqual(
            (target["sweep"], target["record"], target["values"]),
            (["hold"], [hold], [hold_ns]),
        )
        for field in ("sweep", "record", "values"):
            target[field] = list(source[field])
        stated = WEN_HOLD + " (scalar) {\n          "
        changed = self.in_block(
            WEN_BLOCK, stated + values([hold_ns]), stated + values([setup_ns])
        )
        self.assertEqual(self.errors_for(changed, entry), [])
        wrong_sweep = (
            "tt_25c_3.30v: WEN rise_constraint requires the hold sweep for hold_rising, got {}"
        )
        wrong_cell = f"tt_25c_3.30v: WEN rise_constraint is a hold arc written from {setup!r}"
        self.assertEqual(
            cl.check_traced(entry, *records),
            [wrong_sweep.format(["setup"]), wrong_cell],
        )
        # The cell and its number alone, behind the sweep the table requires.
        target["sweep"] = ["hold"]
        self.assertEqual(cl.check_traced(entry, *records), [wrong_cell])
        # The sweep alone, beside the table's own cell and number.
        for sweep in (["setup"], ["hodl"], [], ["hold", "hold"], "hold", None):
            with self.subTest(sweep=sweep):
                entry, _source, target = wen_tables()
                target["sweep"] = sweep
                self.assertEqual(
                    cl.check_traced(entry, *records), [wrong_sweep.format(sweep)]
                )
        entry, _source, target = wen_tables()
        del target["sweep"]
        self.assertEqual(cl.check_traced(entry, *records), [wrong_sweep.format(None)])
        # The other direction: the hold citation in the setup table.
        entry, target, source = wen_tables()
        for field in ("sweep", "record", "values"):
            target[field] = list(source[field])
        self.assertEqual(
            cl.check_traced(entry, *records),
            [
                "tt_25c_3.30v: WEN fall_constraint requires the setup sweep for setup_rising, got ['hold']",
                f"tt_25c_3.30v: WEN fall_constraint is a setup arc written from {hold!r}",
            ],
        )
        # A deck that is no setup/hold deck is not the table's own (#2686).
        entry, target, _hold = wen_tables()
        target["deck"], target["record"] = ["clkq_c20"], [TT_C20_RISE]
        self.assertEqual(
            cl.check_traced(entry, *records),
            [
                "tt_25c_3.30v: WEN fall_constraint requires arc_wen for setup_rising ('!CEN & !GWEN'), "
                "got ['clkq_c20']"
            ],
        )
        # A row of no setup/hold deck, filed under the table's own deck, has
        # no cell for either sweep: the setup table cites a cell of it, the
        # intact hold table one it does not hold.
        target["deck"] = ["arc_wen"]
        misfiled = parsed_records()
        misfiled[0]["arc_wen"]["rows"][TT] = misfiled[0]["clkq_c20"]["rows"][TT]
        self.assertEqual(
            cl.check_traced(entry, *misfiled),
            [
                f"tt_25c_3.30v: WEN fall_constraint is a setup arc written from {TT_C20_RISE!r}",
                f"tt_25c_3.30v: WEN rise_constraint cites {hold!r}, which is not one cell of its arc_wen row",
            ],
        )
        # A setup or hold table under a mode or edge no deck ran has no deck
        # to cite, whichever it names.
        for field, value in (("when", "GWEN"), ("table", "rise_constraint")):
            with self.subTest(unmeasured=field):
                entry, target, _hold = wen_tables()
                target[field] = value
                self.assertEqual(
                    cl.check_traced(entry, *records),
                    [
                        f"tt_25c_3.30v: WEN {target['table']} is a setup_rising table ({target['when']!r}) "
                        "that no deck measured, cited to ['arc_wen']"
                    ],
                )
        # A timing type with neither sweep has no cell in a setup/hold row.
        entry, _source, target = wen_tables()
        for timing_type in ("min_pulse_width", "rising_edge"):
            with self.subTest(timing_type):
                target["timing_type"] = timing_type
                self.assertEqual(
                    cl.check_traced(entry, *records),
                    [
                        f"tt_25c_3.30v: WEN rise_constraint cites timing_record for {timing_type}, "
                        "which is neither a setup nor a hold check"
                    ],
                )

    def test_no_shipped_table_accepts_the_opposite_sweep_s_citation(self):
        """Every setup and hold table of every shipped corner, one at a time,
        given the sweep, cell and number of the opposite table of its own
        deck -- the same row of the record -- is rejected by the value trace
        for the sweep it names and for the cell it cites; every entry as
        shipped passes. The trace reads no bracket of its own: the two of
        each row are read once, for the row's verdict (#2636)."""
        opposite = {"setup_rising": "hold_rising", "hold_rising": "setup_rising"}
        corners = len(gl.corner_ids())
        records = parsed_records()
        with mock.patch.object(cl, "clean_bracket", wraps=cl.clean_bracket) as read:
            for entry in self.report["shipped"]:
                self.assertEqual(cl.check_traced(entry, *records), [], entry["corner_id"])
        tables = sum(len(arcs) for _pin, _kind, _when, arcs in gl.CONSTRAINT_ARCS)
        swaps = rejected = 0
        for entry in self.report["shipped"]:
            for i, table in enumerate(entry["tables"]):
                if table["timing_type"] not in opposite:
                    continue
                donor = next(
                    t
                    for t in entry["tables"]
                    if t["deck"] == table["deck"]
                    and t["timing_type"] == opposite[table["timing_type"]]
                )
                swapped = {
                    **entry,
                    "tables": [
                        {**t, **{k: donor[k] for k in ("sweep", "record", "values")}}
                        if j == i
                        else t
                        for j, t in enumerate(entry["tables"])
                    ],
                }
                (own,), (cell,) = table["sweep"], donor["record"]
                where = f"{entry['corner_id']}: {table['pin']} {table['table']}"
                swaps += 1
                rejected += cl.check_traced(swapped, *records) == [
                    f"{where} requires the {own} sweep for {table['timing_type']}, got {donor['sweep']}",
                    f"{where} is a {own} arc written from {cell!r}",
                ]
        self.assertEqual((swaps, rejected), (tables * corners,) * 2)
        self.assertEqual(read.call_count, 2 * len(gl.ARC_HEADS) * corners)

    def test_no_shipped_table_accepts_another_deck_s_citation(self):
        """Every setup and hold table of every shipped corner, one at a time,
        given a true citation of each other deck -- that deck's record, its
        clean PASS row for the corner, its bracket of the table's own sweep
        and the number a view writes for it -- is rejected by the value trace
        for the deck alone (#2686): every table, each other deck, every
        corner, among them brackets that read as the table's own does and
        brackets that would relax it. The trace used to follow the deck a
        citation named, so a generator that exchanged two pins' sources wrote
        a file and a report that agreed and passed. That exchange, of the
        write-mode `CEN` and the `WEN` sources at the slow corner, is made in
        a generator run here, and the checker names each of the four tables."""
        timing, pulse, slew, d_zero = parsed_records()
        decks = {deck for edges in cl.CONSTRAINT_DECKS.values() for deck in edges.values()}
        tables = sum(len(edges) for edges in cl.CONSTRAINT_DECKS.values())
        substitutions = rejected = coincide = relaxed = 0
        for entry in self.report["shipped"]:
            for i, table in enumerate(entry["tables"]):
                if table["timing_type"] not in cl.ARC_CELLS:
                    continue
                (own,) = table["deck"]
                for other in sorted(decks - {own}):
                    donor = next(
                        t
                        for t in entry["tables"]
                        if t["deck"] == [other] and t["timing_type"] == table["timing_type"]
                    )
                    moved = {
                        **entry,
                        "tables": [
                            {**t, **{k: donor[k] for k in ("deck", "record_file", "record", "values")}}
                            if j == i
                            else t
                            for j, t in enumerate(entry["tables"])
                        ],
                    }
                    substitutions += 1
                    coincide += donor["record"] == table["record"]
                    relaxed += Decimal(donor["values"][0]) < Decimal(table["values"][0])
                    rejected += cl.check_traced(
                        moved, timing, pulse, slew, d_zero
                    ) + cl.check_unmeasured(moved, d_zero) == [
                        f"{entry['corner_id']}: {table['pin']} {table['table']} requires {own} for "
                        f"{table['timing_type']} ({table['when']!r}), got ['{other}']"
                    ]
        self.assertEqual(
            (substitutions, rejected),
            (tables * (len(decks) - 1) * len(gl.corner_ids()),) * 2,
        )
        self.assertGreater(coincide, 0)
        self.assertGreater(relaxed, 0)

        build = gl.coverage_report

        def exchanged(*args, **kwargs) -> dict:
            """The generator's report with the slow corner's `arc_cen_w` and
            `arc_wen` sources exchanged, which its view is then written from."""
            report = build(*args, **kwargs)
            entry = next(s for s in report["shipped"] if s["corner_id"] == SLOW)
            by_deck = {(t["deck"][0], t["timing_type"]): t for t in entry["tables"]}
            for kind in cl.ARC_CELLS:
                cen, wen = by_deck["arc_cen_w", kind], by_deck["arc_wen", kind]
                self.assertNotEqual(cen["values"], wen["values"])
                for field in ("deck", "record", "values"):
                    cen[field], wen[field] = wen[field], cen[field]
            return report

        with mock.patch.object(gl, "coverage_report", side_effect=exchanged):
            out = self.gen(name="exchanged")
        slow = next(s for s in self.report["shipped"] if s["corner_id"] == SLOW)
        self.assertNotEqual(
            (out / slow["file"]).read_text(), (self.out / slow["file"]).read_text()
        )
        self.assertEqual(
            diagnostics(out, TIMING, PULSE),
            [
                f"{SLOW}: {pin} {table} requires {deck} for {kind} ({when!r}), got ['{got}']"
                for pin, deck, when, got in (
                    ("CEN", "arc_cen_w", "!GWEN", "arc_wen"),
                    ("WEN", "arc_wen", "!CEN & !GWEN", "arc_cen_w"),
                )
                for kind, table in (
                    ("setup_rising", "fall_constraint"),
                    ("hold_rising", "rise_constraint"),
                )
            ],
        )

    def test_coverage_faults(self):
        timing, slew = parsed_records(TIMING, SLEW)

        def check(report: dict) -> list[str]:
            return cl.check_coverage(report, self.out / gl.LIB_SUBDIR, timing, slew)

        self.assertEqual(check(self.report), [])
        report = copy.deepcopy(self.report)
        first = report["shipped"].pop(0)
        # The omitted corner's own `arc_d` row, as the diagnostics quote it.
        row = deck_cells(TIMING, "arc_d", first["corner_id"])
        report["omitted"].append(
            {
                **first,
                "missing": {
                    "arc_d": f"sweep complete | D (write): T_su {row[SETUP]}"
                },
            }
        )

        errors = check(report)
        self.assertEqual(
            [e for e in errors if "omitted" in e],
            [
                f"{first['corner_id']}: omitted for arc_d although its row is a clean PASS: {row}"
            ],
            errors,
        )
        report["omitted"][-1]["missing"] = {
            "arc_d": "sweep complete | D (write): T_su invented"
        }
        self.assertEqual(
            [e for e in check(report) if "omitted" in e],
            [
                f"{first['corner_id']}: omitted for arc_d with 'D (write): T_su invented', which is not a cell of its own row {row}",
                f"{first['corner_id']}: omitted for arc_d although its row is a clean PASS: {row}",
            ],
        )
        report["omitted"][-1]["missing"] = {"arc_q": "sweep complete"}
        self.assertEqual(
            [e for e in check(report) if "omitted" in e],
            [
                f"{first['corner_id']}: omitted for arc_q as absent, but the reason is 'sweep complete'"
            ],
        )
        report["omitted"][-1]["missing"] = {"arc_d": "sweep complete"}
        self.assertEqual(
            [e for e in check(report) if "omitted" in e],
            [
                f"{first['corner_id']}: omitted for arc_d although its row is a clean PASS: {row}"
            ],
        )
        report["shipped"].insert(0, copy.deepcopy(report["shipped"][0]))
        errors = check(report)
        self.assertIn("coverage is not every ratified corner exactly once", errors)
        self.assertTrue(
            any(
                "liberty/ holds 27 files, the coverage report ships 27" in e
                for e in errors
            ),
            errors,
        )
        # The full validator must preserve every coverage error in order.
        (self.out / gl.COVERAGE_REPORT).write_text(json.dumps(report, indent=2) + "\n")
        self.assertEqual(diagnostics(self.out, TIMING, PULSE), errors)

        report = copy.deepcopy(self.report)
        gone = report["shipped"].pop(0)
        (self.out / gone["file"]).unlink()
        report["omitted"].append({k: v for k, v in gone.items() if k != "tables"})
        errors = check(report)
        self.assertTrue(any("omitted without a reason" in e for e in errors), errors)
        (self.out / gl.LIB_SUBDIR / "sram_256x32__zz_000C_0v00.lib").write_text(
            self.text
        )
        self.assertTrue(
            any(
                "liberty/ holds 27 files, the coverage report ships 26" in e
                for e in check(report)
            )
        )

    def test_omitted_and_unmeasured_reasons_are_matched_by_one_loop(self):
        """Before #885 the checker matched a reason's parts against its row
        twice: inline for an omitted corner, in `row_cells_quoted` for an
        unmeasured table. Both now go through that one loop and keep their own
        diagnostics: a part under no column title, or with a cell the row does
        not carry, is reported in each path with the caller's message; a part
        under two column titles is read under the longer one, and none is a
        cell of a row narrower than its head; and an empty reason is one
        invalid part for an omitted corner but `<no reason>` for an unmeasured
        table."""
        cid, deck = "tt_25c_3.30v", cl.D_ZERO_DECK
        row = [
            f"`{cid}`",
            "open",
            "-0.40 < T_su <= -0.30 ns",
            "+0.30 < T_h <= +0.40 ns",
        ]
        setup, hold = row[2:]
        tables = cl.RecordTables()
        tables[deck] = {
            "head": ["Corner", "sweep", "D", "D (write)"],
            "rows": {cid: row},
        }
        keys = list(cl.D_ZERO_TABLES)

        def omitted(reason: object) -> list[str]:
            return cl.check_omitted({"corner_id": cid, "missing": {deck: reason}}, tables, cl.RecordTables())

        def unmeasured(reason: object) -> list[str]:
            return cl.check_unmeasured(
                {
                    "corner_id": cid,
                    "tables": [],
                    "unmeasured": [
                        {
                            "pin": k[0],
                            "timing_type": k[1],
                            "when": k[2],
                            "table": k[3],
                            "record_file": "d_zero_record",
                            "deck": deck,
                            "sweep": cl.D_ZERO_TABLES[k],
                            "reason": reason,
                        }
                        for k in keys
                    ],
                },
                tables,
            )

        def omitted_errors(bad: list[str]) -> list[str]:
            return [
                f"{cid}: omitted for {deck} with {part!r}, which is not a cell of its own row {row}"
                for part in bad
            ]

        def unmeasured_errors(gives: list[str]) -> list[str]:
            return [] if not gives else [
                f"{cid}: `unmeasured` {k[3]} of {k[0]} {k[1]} gives {gives}, "
                f"which is not a cell of its own row {row[1:]}"
                for k in keys
            ]

        for name, reason, bad in (
            ("an empty reason", "", [""]),
            ("a part under no column title", "invented: open", ["invented: open"]),
            ("a cell the row does not carry", "sweep complete", ["sweep complete"]),
            ("the longer of two titles it is under", f"D (write) {hold}", []),
            ("the shorter title alone", f"D {setup}", []),
            ("its own cells", f"sweep open | D {setup} | D (write) {hold}", []),
        ):
            with self.subTest(name):
                self.assertEqual(omitted(reason), omitted_errors(bad))
                self.assertEqual(
                    unmeasured(reason),
                    unmeasured_errors(bad if reason else ["<no reason>"]),
                )
        self.assertEqual(omitted(None), [f"{cid}: omitted for {deck} without a reason"])
        self.assertEqual(unmeasured(None), unmeasured_errors(["<no reason>"]))
        row.pop()
        for part in ("sweep open", f"D (write) {hold}"):
            with self.subTest("a row narrower than its head", part=part):
                self.assertEqual(omitted(part), omitted_errors([part]))
                self.assertEqual(unmeasured(part), unmeasured_errors([part]))

    def test_parser_reads_vendor_liberty(self):
        text = '/* c */ library (l /* in */ ) {\n  // line\n  a : "x\\"y";\n  cap (1, pf);\n  lu (t) {\n    values ( \\\n      "1, 2", \\\n      "3, 4" )\n  }\n  g (n) { b : 1.5; }\n}\n'
        lib = cl.parse_liberty(text, "t")[0]
        self.assertEqual((lib.name, lib.arg), ("library", "l"))
        self.assertEqual(lib.attrs, [("a", 'x"y')])
        self.assertEqual(lib.calls, [("cap", ["1", "pf"])])
        self.assertEqual(
            [(g.name, g.arg) for g in lib.groups], [("lu", "t"), ("g", "n")]
        )
        self.assertEqual(lib.groups[0].calls, [("values", ["1, 2", "3, 4"])])
        self.assertEqual(lib.groups[1].attrs, [("b", "1.5")])
        self.assertEqual(
            cl.numbers(", ".join(lib.groups[0].call("values"))), [1, 2, 3, 4]
        )
        self.assertEqual(
            cl.parse_liberty("library (l) { g (a) { v (1, 2) } }", "t")[0]
            .groups[0]
            .calls,
            [("v", ["1", "2"])],
        )
        self.assertEqual(
            cl.parse_liberty("library (l) {\r\n  a\\ \r\n  : 1;\r\n}", "t")[0].attrs,
            [("a", "1")],
        )
        for bad in (
            "library (l) { a : 1 }",
            "library (l) { a 1; }",
            "library l { }",
            "library (l) { g (a, b) { } }",
            "",
            "library (l) { a : ; }",
            "library (l) { a : 1; } }",
            "library (l) { g (a; }",
            "library (l) { a : 1; # x }",
            'library (l) { a : "x; }',
            'library (l) { a : x"; }',
            'library (l) { a : 1; } "',
        ):
            with self.subTest(bad), self.assertRaises(cl.LibertyError):
                cl.parse_liberty(bad, "t")
        # A quote no string starts at is a token the grammar refuses where it
        # stands, never a character the scan steps over (issue #2689).
        for bad, message in (
            ('library (l) {\n  a : "x;\n}', "t line 2: expected a name or value, found '\"'"),
            ('library (l) {\n  a : x";\n}', "t line 2: expected ';', found '\"'"),
            ('library (l) {\n  v ("1, 2);\n}', "t line 2: expected a name or value, found '\"'"),
            ('library (l) {\n  v (1, 2");\n}', "t line 2: expected ')', found '\"'"),
            ('library (l") { }', "t line 1: expected ')', found '\"'"),
            ('library (l) { a : 1; }\n"', "t line 2: expected a name or value, found '\"'"),
            ('library (l) { a : 1; }\n"\n', "t line 2: expected a name or value, found '\"'"),
        ):
            with self.subTest(bad):
                with self.assertRaisesRegex(cl.LibertyError, f"^{re.escape(message)}$"):
                    cl.parse_liberty(bad, "t")
        with self.assertRaisesRegex(
            cl.LibertyError,
            r"t line 2: g takes at most one argument, found \['a', 'b'\]",
        ):
            cl.parse_liberty("library (l) {\n  g (a, b) { }\n}", "t")
        with self.assertRaisesRegex(
            cl.LibertyError,
            r"t line 2: expected a name or value, found '\"x\\\\\\ny\"'",
        ):
            cl.parse_liberty('library (l) {\n  a : "x\\\ny";\n}', "t")
        with self.assertRaisesRegex(cl.LibertyError, "not a number list: '1, x'"):
            cl.numbers("1, x")

    def test_parser_end_of_file_after_a_token(self):
        # Looking past the last token is an IndexError; taking past it is a
        # LibertyError. Both reach the checks through ParsedView.
        for cut in (
            "library (",
            "library (l",
            "library (l) { cap (",
            "library (l) { cap (1",
            "library (l) { cap (1,",
            "library (l) { cap (1, pf)",
        ):
            with self.subTest(cut):
                with self.assertRaisesRegex(IndexError, "^list index out of range$"):
                    cl.parse_liberty(cut, "t")
        for cut, message in (
            ("library (l)", "t: unexpected end of file"),
            ("library (l) { cap (1, pf);", "t: unexpected end of file inside 'library'"),
        ):
            with self.subTest(cut):
                with self.assertRaisesRegex(cl.LibertyError, f"^{message}$"):
                    cl.parse_liberty(cut, "t")

    def test_a_related_pin_that_lost_a_quote_fails_the_view(self):
        """A `related_pin` written without either of its quotes is not read as
        the bare word `CLK` (issue #2689): the parser names the first such
        line, and validation of the out-dir fails on that view alone."""
        stated = '        related_pin : "CLK";\n'
        name = self.path.name
        self.assertEqual(self.text.count(stated), 16)
        self.assertEqual(validate(self.out)[0], [])
        for case, written, found in (
            ("no closing quote", '"CLK;', "expected a name or value, found '\"'"),
            ("no opening quote", 'CLK";', "expected ';', found '\"'"),
        ):
            for count in (1, 16):
                with self.subTest(case, statements=count):
                    text = self.text.replace(
                        stated, f"        related_pin : {written}\n", count
                    )
                    line = text[: text.index(written)].count("\n") + 1
                    syntax = f"{name} line {line}: {found}"
                    with self.assertRaisesRegex(
                        cl.LibertyError, f"^{re.escape(syntax)}$"
                    ):
                        cl.parse_liberty(text, name)
                    self.path.write_text(text)
                    self.assertEqual(
                        validate(self.out),
                        (
                            [
                                f"{name}: {syntax}",
                                f"{name} ({TT}): pin capacitances not checked, "
                                f"the file does not parse: {syntax}",
                            ],
                            None,
                        ),
                    )

    def test_the_scan_passes_over_no_character(self):
        """Every character of a text is in one token match, in order, so the
        grammar is shown all that is not white space, a comment or a line
        continuation. A quote inside a comment is the comment's; one that no
        string starts at is a token of its own, and no word."""
        text = (
            'a "b\\"c" /* " */ // "\n'  # a string with an escaped quote, two comments
            '"x\n'  # no string starts here: the line ends first
            "\\\n"  # a line continuation
            '"d\\\ne" \\ / (){};:, # µ y"'  # an escaped line feed; a quote at the end
        )
        matches = list(cl._TOKEN.finditer(text))
        self.assertEqual("".join(m[0] for m in matches), text)
        self.assertEqual(
            [(m[0], m.lastgroup) for m in matches if m.lastgroup != "skip"],
            [
                ("a", "word"),
                ('"b\\"c"', "word"),
                ('"', None),
                ("x", "word"),
                ('"d\\\ne"', "word"),
                ("\\", "word"),
                ("/", "word"),
                *((c, None) for c in "(){};:,"),
                ("#", "word"),
                ("µ", "word"),
                ("y", "word"),
                ('"', None),
            ],
        )

    @unittest.skipUnless(FOUNDRY_LIBS.is_dir(), "the gf180mcu PDK is not installed")
    def test_parser_reads_the_foundry_sram_liberty(self):
        libs = sorted(FOUNDRY_LIBS.glob("*.lib"))
        self.assertEqual(len(libs), 60)
        for path in libs:
            top = cl.parse_liberty(path.read_text(), path.name)
            self.assertEqual([g.name for g in top], ["library"], path.name)
            self.assertEqual(top[0].arg, path.stem)
            cells = top[0].sub("cell")
            self.assertEqual(len(cells), 1, path.name)
            q = next(b for b in cells[0].groups if b.name == "bus" and b.arg == "Q")
            rise = next(
                s for t in q.sub("timing") for s in t.groups if s.name == "cell_rise"
            )
            self.assertEqual(
                len(cl.numbers(", ".join(rise.call("values")))), 49, path.name
            )


class CapacitanceTest(GeneratedViews):
    """Input pin capacitance (issue #1014): the checker's negative controls,
    through its full validation of a generated out-dir."""

    def setUp(self):
        super().setUp()
        self.values = {c["pin"]: c for c in self.entry["pin_capacitance"]}

    def failures(self, old: str, new: str) -> list[str]:
        self.assertIn(old, self.text)
        self.path.write_text(self.text.replace(old, new, 1))
        errors, summary = validate(self.out)
        self.assertIsNone(summary)
        return errors

    def test_every_input_carries_the_three_values(self):
        self.assertEqual(sorted(self.values), ["A", "CEN", "CLK", "D", "GWEN", "WEN"])
        for attr in cl.CAP_ATTRS:
            self.assertEqual(self.text.count(f"      {attr} : "), 6)
        self.assertEqual(validate(self.out)[0], [])

    def test_a_missing_value_fails(self):
        for attr in cl.CAP_ATTRS:
            line = f"      {attr} : {self.values['CEN'][attr]};\n"
            block = self.text[self.text.index("    pin (CEN)") :]
            errors = self.failures(block, block.replace(line, "", 1))
            self.assertTrue(any(f"input CEN has no {attr}" in e for e in errors), errors)

    def test_a_value_that_differs_from_the_record_fails(self):
        block = self.text[self.text.index("    bus (D)") :]
        value = self.values["D"]["fall_capacitance"]
        line = f"      fall_capacitance : {value};"
        wrong = f"      fall_capacitance : {Decimal(value) + Decimal('0.000001')};"
        errors = self.failures(block, block.replace(line, wrong, 1))
        self.assertTrue(any("D fall_capacitance is" in e and "the record gives" in e for e in errors), errors)

    def test_generator_and_checker_name_the_same_record_sections(self):
        for name in ("CAP_LOW_SECTION", "CAP_CLK_SECTION", "CAP_WIRE_SECTION"):
            self.assertEqual(getattr(gl, name), getattr(cl, name), name)

    def test_a_file_that_does_not_parse_is_not_passed_silently(self):
        view = cl.ParsedView("library (", self.path.name)
        errors = cl.check_capacitance(view, self.path, {"corner_id": "tt_25c_3.30v"}, {})
        self.assertTrue(any("pin capacitances not checked" in e for e in errors), errors)

    def test_unusable_cell_diagnostics_in_validation_order(self):
        name = self.path.name
        where = f"{name} (tt_25c_3.30v)"
        cap = f"{where}: pin capacitances not checked, the file does not parse"
        syntax = f"{name}: unexpected end of file inside 'library'"
        for text, expected in (
            ("/* µ */ library (x) {", [
                f"{name}: not ASCII (a comment carries a non-ASCII character)",
                f"{name}: {syntax}",
                f"{cap}: {syntax}",
            ]),
            (self.text.replace(f"cell ({cl.MACRO})", "other (x)"), [
                f"{where}: expected one cell named {cl.MACRO}, found []",
                f"{cap}: list index out of range",
            ]),
        ):
            with self.subTest(expected=expected):
                self.path.write_text(text)
                self.assertEqual(validate(self.out), (expected, None))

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

    def test_a_pin_with_two_wire_rows_is_refused_by_both_readers(self):
        """A second wire row of a pin is not that pin's load (#2712). Before,
        both readers kept the last row of a name, so a second `CLK` row after
        the first wrote its 1.080 fF in place of 10.802 fF into all 27 views,
        which then passed the checker, and the same row before the first
        changed nothing. Each of the six pins is refused by both, by name,
        whichever row comes last, whether or not the two agree and whether or
        not both are spelled alike -- and the generator creates no output."""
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
                    self.assertEqual(
                        validate(self.out, cap=path),
                        (
                            [
                                "cannot read the ratified interface or the records: "
                                f"{path.name}: {cl.CAP_WIRE_SECTION}: row {pin} appears twice"
                            ],
                            None,
                        ),
                    )

    def test_a_corner_with_two_device_rows_is_refused_by_both_readers(self):
        """The same rule over the two per-corner tables the loads are summed
        from: a second row of a corner, after or before the first, is refused
        by both readers at each of the 54 rows (#2712). The generator already
        refused it; the checker kept the last."""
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
                    with self.assertRaisesRegex(
                        cl.LibertyError,
                        f"^{re.escape(f'{section}: row {cid} appears twice')}$",
                    ):
                        cl.record_tables(path.read_text())

    def test_the_wire_rows_are_read_the_same_in_any_order(self):
        """One row per pin is the whole requirement: all 720 orders of the
        six wire rows give both readers the committed record's loads, with
        the names in backticks as the record writes them or bare (#2712)."""
        before, rows, after = self.cap_table(gl.CAP_WIRE_SECTION)
        collected = gl.collect_capacitance(CAP)
        columns = cl.cap_columns(cl.record_tables(CAP.read_text()))
        self.assertEqual(sorted(columns[cl.CAP_WIRE_SECTION]), sorted((*gl.CAP_PINS, "CLK")))
        orders = list(itertools.permutations(rows))
        self.assertEqual(len(orders), 720)
        for n, order in enumerate(orders):
            # Every order as written, and every other one with bare names.
            stated = [row.replace("`", "") for row in order] if n % 2 else list(order)
            path = self.cap_record(before, stated, after)
            self.assertEqual(gl.collect_capacitance(path), collected, stated)
            got = cl.cap_columns(cl.record_tables(path.read_text()))
            self.assertEqual(
                {pin: row["largest"] for pin, row in got[cl.CAP_WIRE_SECTION].items()},
                {pin: row["largest"] for pin, row in columns[cl.CAP_WIRE_SECTION].items()},
                stated,
            )
            self.assertEqual(
                [got[s] for s in (cl.CAP_LOW_SECTION, cl.CAP_CLK_SECTION)],
                [columns[s] for s in (cl.CAP_LOW_SECTION, cl.CAP_CLK_SECTION)],
            )

    def test_a_wire_table_that_is_not_the_six_pins_is_refused(self):
        """The generator's other refusals of the wire table, now the shared
        row reader's: a renamed column, a pin that is not an input of the
        macro and a pin with no row each fail the run by name."""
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

    def test_a_table_no_load_is_read_from_may_repeat_its_labels(self):
        """Only the three tables the loads are read from hold a label to one
        row (#2712). The committed record's own array-content table states
        `CLK` on several rows, and its `CLK`-high tables are in no view: the
        checker still keeps the last row of a label there, and a corner
        stated twice in one changes what neither reader collects."""
        section = "Array content and simultaneous switching (`tt_25c_3.30v`, fF)"
        _, rows, _ = self.cap_table(section)
        stated = [[cell.strip() for cell in row.strip()[1:-1].split("|")] for row in rows]
        last = {cells[0].strip("`"): cells for cells in stated}
        self.assertGreater(sum(cells[0] == "`CLK`" for cells in stated), 1)
        self.assertEqual(cl.record_tables(CAP.read_text())[section]["rows"], last)
        held = "Device load, CLK high, held 0 (fF)"
        self.assertNotIn(held, cl.CAP_SECTIONS)
        before, rows, after = self.cap_table(held)
        cells = rows[0].split(" | ")
        path = self.cap_record(
            before, rows + [" | ".join([cells[0], "9.999", *cells[2:]])], after
        )
        self.assertEqual(gl.collect_capacitance(path), gl.collect_capacitance(CAP))
        tables = cl.record_tables(path.read_text())
        self.assertEqual(tables[held]["rows"][gl.corner_ids()[0]][1], "9.999")
        self.assertEqual(
            cl.cap_columns(tables), cl.cap_columns(cl.record_tables(CAP.read_text()))
        )

    def test_an_output_with_a_capacitance_fails(self):
        errors = self.failures("      direction : output;\n", "      direction : output;\n      capacitance : 0.001000;\n")
        self.assertTrue(any("Q is not an input" in e for e in errors), errors)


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
