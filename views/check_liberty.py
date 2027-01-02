#!/usr/bin/env python3
"""Check the Liberty timing views of the 256 x 32 1RW SRAM macro (issue #200).

``views/liberty/*.lib`` and ``views/reports/sram_256x32.liberty-coverage.json``
are written by ``views/gen_liberty.py``. This checker does not import the
generator (it shares only ``views/liberty_corner.py``, the corner naming
rule and the reader of the decision record's corner table,
``views/record_flags.py``, the spelling of the six record flags, and
``views/check_liberty_sta.py``, the tables each view must carry): it reads the
delivered Liberty back with its own parser of the Liberty grammar and fails on

* a file that is not ASCII, does not parse, or states one attribute twice
  in a group (the library's ``voltage_map`` once per supply);
* a ``library`` whose name is not its file stem and the corner the decision
  record's table maps it to, or whose ``nom_temperature`` / ``nom_voltage`` /
  operating conditions are not that corner's;
* a cell that is not ``sram_256x32``, or whose pins and bus bits are not
  exactly ``design/check_macro_pins.py``'s ``expected()`` (the list the LEF
  is held to) with the behavioural model's directions;
* a ``lu_table_template`` that does not state the input slew as
  ``variable_1`` and the output load as ``variable_2`` (issue #2719): each
  declaration is read by attribute name, so the two lines may come in
  either order, and the axes under each other's number, a ``variable_3``
  in any statement form, a faulty declaration ahead of a sound one of the
  same name or a declaration without a name all fail;
* a ``timing()`` group whose ``related_pin`` is missing or differs from
  ``CLK`` (issue #2718). Every arc of the macro is timed from its clock,
  including the read arc on ``Q``;
* a ``timing()`` group with no table, two tables of one kind, a table whose
  values are not numbers or whose shape disagrees with its template, or an
  attribute this checker does not know;
* a required timing table the file lacks (issue #2677): every table in the
  OpenSTA checker's ``REQUIRED_TABLES`` -- clock-to-Q delay and transition on
  ``Q``, setup and hold on ``A`` / ``D`` / ``CEN`` / ``GWEN`` / ``WEN``, and
  the minimum ``CLK`` pulse width -- each under its own pin, timing type,
  ``when`` and edge, so a read-mode table cannot stand in for a missing
  write-mode one;
* a timing table outside that set and the two optional ``arc_d_zero`` tables
  (issue #2718). For example, a write leaves ``Q`` unchanged, so a write-mode
  table on ``Q`` fails even if the coverage report lists it too;
* a value the coverage report does not trace to a record row. Every table in
  the file must be one entry of the report (same pin, type, ``when`` and
  table, each index axis and the numbers). The cited cell must belong to that
  corner's row and, for a CLK-to-Q table, to the load deck and edge column
  of its own record -- the timing record's for a delay, the transition
  record's for a transition -- and, for a setup or hold table, to the one
  deck that measured its pin, mode and edge (issue #2686): the entry does
  not choose it, so another pin's bracket is refused even where the numbers
  agree. Its conservative end -- the closed end of a
  bracket, the last crossing, the largest transition, the smallest width
  that passed -- must give the number in the file, and the row must be a
  clean PASS by this checker's own reading of it;
* two ``CLK`` widths not recorded passing together, or graded FAIL, at the
  view's own corner (issues #1104, #2626): both ``min_pulse_width`` tables
  must cite one pulse row, that corner's own by its process, temperature and
  supply, and the pair is read from the pulse and pair rows under that label
  and no other corner's. The pair is every ``min_pulse_width`` table of the
  entry, and they must be ``CLK``'s two unconditional ones alone,
  ``rise_constraint`` from the high axis and ``fall_constraint`` from the
  low (#2710): a width under another pin or a condition is refused, never
  read as the ``CLK`` width of its edge, so a copy of a passing width hides
  no failed pair. A pair row is the verdict of the run its own widths
  name and of no other (#2681): a row whose ``variant`` is not the tag of
  those widths at the layout-derived load, for any pair and either verdict,
  fails the read of the record;
* an input pin or bus that does not carry the three capacitances the
  ``sim/pin-cap`` record gives it at the view's corner, or an output that
  carries one (issue #1014). The record states each load once (#2712): a
  pin with two rows in its wire table, or a corner with two rows in either
  device-load table, fails the read of the record, whichever row is last;
* coverage that is not the ratified matrix, each corner exactly once, shipped
  with a file or omitted for a reason that quotes the cells of its own row;
* a shipped corner that does not account for the two ``arc_d_zero`` tables
  (``D`` setup of a falling input, ``D`` hold of a rising one, issue #840):
  each is written and traced to a clean PASS row of that record, or listed as
  ``unmeasured`` with cells of the corner's own row there -- a table in
  neither or in both, a listing whose row is a clean PASS, and a reason the
  row does not carry all fail;
* with ``--fresh``, a file that differs byte for byte from what the generator
  writes now (it is run twice, so the output is checked deterministic too).
  Each delivered file is read once per invocation: the bytes the report and
  the Liberty texts are parsed from are the ones compared.

Which record each role is read from follows one rule for validation and
regeneration alike: a record flag overrides that role, and a role none is
given for follows the coverage report's own citation of it -- relative to the
repository root, or an absolute path for a scratch record -- for all six
records, so the selected input and the cited input cannot diverge. The rule
is applied once per invocation: the coverage report is parsed once, and
validation and both regenerations of a ``--fresh`` run read the one selection.

Needs only the standard library, so it runs in CI (``npm run test:liberty``).

    python3 views/check_liberty.py [--out-dir DIR] [--timing-record PATH]
                                   [--pulse-record PATH] [--slew-record PATH]
                                   [--d-zero-record PATH]
                                   [--cap-record PATH] [--pair-record PATH]
                                   [--fresh]
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sim" / "lib"))
sys.path.insert(0, str(ROOT))

from check_liberty_sta import REQUIRED_TABLES  # noqa: E402
from corner_matrix import corner_ids  # noqa: E402
from design import check_macro_pins  # noqa: E402
from liberty_corner import (  # noqa: E402
    CornerNameError,
    CornerTableError,
    corner_parts,
    corner_table,
)
from record_flags import add_record_arguments, record_flag, record_kwargs  # noqa: E402

MACRO = "sram_256x32"
LIB_SUBDIR = "liberty"
COVERAGE_REPORT = "reports/sram_256x32.liberty-coverage.json"
SCHEMA = "gf180-sram/liberty-coverage/2"
GENERATOR = HERE / "gen_liberty.py"
MODEL = ROOT / "views" / "sram_256x32.v"
DECISION = ROOT / "spec" / "macro-interface-decision.md"
TIMING_ATTRS = ("related_pin", "timing_type", "timing_sense", "when")
# The axes of a two-axis table, by the number of the attribute that states
# each (issue #2719): `index_1` is the input slew and `index_2` the output
# load because the template says so under these names, on whichever line.
TEMPLATE_VARIABLES = [
    "variable_1 : input_net_transition",
    "variable_2 : total_output_net_capacitance",
]
# Input pin capacitance (issue #1014): every input pin and bus must carry all
# three, each equal to what the sim/pin-cap record gives; no output may.
CAP_ATTRS = ("capacitance", "rise_capacitance", "fall_capacitance")
PIN_ATTRS = ("direction", "bus_type", "timing", "clock", *CAP_ATTRS)
CAP_LOW_SECTION = "Device load, CLK low (master latch transparent) (fF)"
CAP_CLK_SECTION = "Device load of `CLK` (fF)"
CAP_WIRE_SECTION = "Wire capacitance, from the macro layout (fF, nominal extraction, the same at every corner)"
# The record's three tables those values are read from, each by its row
# label: one row per label, or the record is not read (#2712).
CAP_SECTIONS = (CAP_LOW_SECTION, CAP_CLK_SECTION, CAP_WIRE_SECTION)
CLKQ_HEAD = [
    "Corner",
    "words",
    "CLK-to-Q rise (ns)",
    "CLK-to-Q fall (ns)",
    "arcs timed",
    "multi-crossing arcs",
    "glitch arcs",
    "missing arcs",
    "unmeasured arcs",
    "verdict",
]
CLKQ_COLUMNS = {"cell_rise": 2, "cell_fall": 3}
SLEW_HEAD = [
    "Corner",
    "words",
    "Q rise transition (ns)",
    "Q fall transition (ns)",
    "50 % delay rise (ns)",
    "50 % delay fall (ns)",
    "edges paired",
    "ambiguous edges",
    "missing crossings",
    "unmeasured edges",
    "verdict",
]
SLEW_COLUMNS = {"rise_transition": 2, "fall_transition": 3}
# Measured Q loads in column order, independent of the generator.
Q_LOADS_FF = (20, 100)
Q_LOADS_PF = tuple(Decimal(ff) / 1000 for ff in Q_LOADS_FF)
CLKQ_DECKS = tuple(f"clkq_c{ff}" for ff in Q_LOADS_FF)
SLEW_DECKS = tuple(f"clkq_slew_c{ff}" for ff in Q_LOADS_FF)
# A Q table is a delay of the timing record or a transition of the
# transition record, and is read from that record's own edge column.
Q_TABLE_SOURCES = {
    table: (role, column)
    for role, columns in (("timing_record", CLKQ_COLUMNS), ("slew_record", SLEW_COLUMNS))
    for table, column in columns.items()
}
PULSE_HEAD = [
    "Corner",
    "min CLK high (ns)",
    "high-axis map",
    "min CLK low (ns)",
    "low-axis map",
]
PULSE_SECTION = "Result"
# The record of CLK high/low pairs applied together (issue #1104): the columns
# read, how a row's `variant` cell names the run of its own (high, low) clock
# at the layout-derived load (#2681: every row is held to it), the one pair
# the record ran at every corner and, from that pair, that variant's totals
# row.
PAIR_HEAD = ["Corner", "stated pair (high, low)", "variant", "verdict"]
PAIR_VARIANT = "`h{:02}_l{:02}_blload`"
COMMON_PAIR = (Decimal(8), Decimal(6))
COMMON_VARIANT = PAIR_VARIANT.format(*COMMON_PAIR)
_COMMON_TOTALS = re.compile(
    rf"^\| {re.escape(COMMON_VARIANT)} \| {COMMON_PAIR[0]} / {COMMON_PAIR[1]} ns"
    r" \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|",
    re.M,
)
HELD_NS = Decimal(10)  # the other phase of each of the pulse sweep's two sweeps
# A view's `min_pulse_width` tables, all of them (#2710): the pin, its `when`,
# the edge and the pulse-sweep axis the width is read on, rise then fall. The
# pulse record's two axes are `CLK`'s high and low width and no other pin's,
# and a view states them unconditionally, so a width under another pin or a
# condition is no second reading of the pair and may not stand beside it.
CLK_WIDTHS = [
    ("CLK", None, "rise_constraint", ["high"]),
    ("CLK", None, "fall_constraint", ["low"]),
]
# The tables a shipped corner may lack (issue #840): the `arc_d_zero` record's
# two brackets, `D` setup of a falling input and `D` hold of a rising one.
# Each is in the corner's `tables`, traced to a clean PASS row of that record,
# or in its `unmeasured` list with the cells of its own row -- never in
# neither, so a bracket that was not measured stays stated.
D_ZERO_DECK = "arc_d_zero"
# The sweep a scalar constraint is written from and that sweep's bracket in
# its deck's four-cell row (corner, sweep status, `T_su`, `T_h`), by the
# timing type the table was matched to the file on (#2636). The citation's
# own `sweep` must agree with it; it never chooses the cell.
ARC_CELLS = {"setup_rising": ("setup", 2), "hold_rising": ("hold", 3)}
# The deck every setup and hold table is measured by (#2686): for a pin, a
# timing type and the `when` of the mode its deck ran in, each edge that deck
# exercised and the deck, in the order a view writes the groups and each
# group its tables. It is this checker's own statement -- the generator keeps
# its own -- and a table's citation never chooses the deck: the value trace
# requires this one, so the bracket of another pin or mode cannot stand in a
# table, even one whose number it happens to share. A setup or hold table
# that is no entry here was measured by no deck.
# `scripts/ci/test_gen_liberty.py` holds a generated view's groups and edge
# order to it.
CONSTRAINT_DECKS = {
    ("A", "setup_rising", "!CEN & GWEN"): {"rise_constraint": "arc_a_r", "fall_constraint": "arc_a_r"},
    ("A", "hold_rising", "!CEN & GWEN"): {"rise_constraint": "arc_a_r", "fall_constraint": "arc_a_r"},
    ("A", "setup_rising", "!CEN & !GWEN"): {"rise_constraint": "arc_a_w", "fall_constraint": "arc_a_w"},
    ("A", "hold_rising", "!CEN & !GWEN"): {"rise_constraint": "arc_a_w", "fall_constraint": "arc_a_w"},
    ("CEN", "setup_rising", "GWEN"): {"fall_constraint": "arc_cen_r"},
    ("CEN", "hold_rising", "GWEN"): {"rise_constraint": "arc_cen_r"},
    ("CEN", "setup_rising", "!GWEN"): {"fall_constraint": "arc_cen_w"},
    ("CEN", "hold_rising", "!GWEN"): {"rise_constraint": "arc_cen_w"},
    ("GWEN", "setup_rising", "!CEN"): {"rise_constraint": "arc_gwen_r", "fall_constraint": "arc_gwen_w"},
    ("GWEN", "hold_rising", "!CEN"): {"fall_constraint": "arc_gwen_r", "rise_constraint": "arc_gwen_w"},
    ("D", "setup_rising", "!CEN & !GWEN"): {"rise_constraint": "arc_d", "fall_constraint": D_ZERO_DECK},
    ("D", "hold_rising", "!CEN & !GWEN"): {"fall_constraint": "arc_d", "rise_constraint": D_ZERO_DECK},
    ("WEN", "setup_rising", "!CEN & !GWEN"): {"fall_constraint": "arc_wen"},
    ("WEN", "hold_rising", "!CEN & !GWEN"): {"rise_constraint": "arc_wen"},
}
# The two `arc_d_zero` tables and the sweep each is written from: the
# mapping's own entries for that deck, so the optional tables and the decks
# required of the written ones are one statement.
D_ZERO_TABLES = {
    (*group, table): ARC_CELLS[group[1]][0]
    for group, edges in CONSTRAINT_DECKS.items()
    for table, deck in edges.items()
    if deck == D_ZERO_DECK
}


class LibertyError(ValueError):
    """The text is not a Liberty file of the shape this checker reads."""


# Every character is in a match, so the scan passes over none: what is
# neither skipped nor a word -- punctuation, or a quote no string starts at
# (issue #2689) -- is a one-character token for the grammar to accept or
# refuse.
_TOKEN = re.compile(
    r"(?P<skip>\s+|\\[ \t]*\r?\n|/\*.*?\*/|//[^\n]*)"
    r'|(?P<word>"(?:[^"\\\n]|\\.)*"|[^\s(){};:,"\\/]+|[/\\])'
    r"|.",
    re.S,
)
_ESCAPE = re.compile(r"\\(.)", re.S)


class Group:
    """One Liberty group: its name, its optional argument, its simple
    attributes (``name : value ;``), its complex ones (``name (args) ;``) and
    its subgroups, each in file order."""

    def __init__(self, name: str, arg: str | None):
        self.name, self.arg, self.attrs, self.calls, self.groups = name, arg, [], [], []

    def attr(self, name: str) -> str | None:
        return next((v for n, v in self.attrs if n == name), None)

    def sub(self, *names: str) -> list["Group"]:
        return [g for g in self.groups if g.name in names]

    def call(self, name: str) -> list[str]:
        """The arguments of a complex attribute: one string for ``index_1 ("0.02,
        0.1")``, one per row for a table's multi-line ``values``."""
        return next((a for n, a in self.calls if n == name), [])

    def names(self) -> list[str]:
        return [n for n, _ in self.attrs] + [n for n, _ in self.calls]


def parse_liberty(text: str, label: str) -> list[Group]:
    """The top-level groups of a Liberty file; anything the grammar below
    does not cover is an error, never skipped. Accepted: ``/* */`` and ``//``
    comments, backslash line continuations, simple and complex attributes
    (the semicolon after a complex attribute may be omitted, as vendor
    libraries do after a table's values) and named groups with one argument.
    A quoted string with an escaped line feed is a token, but no name or
    value, and neither is a quote no string starts at."""
    matches = (m for m in _TOKEN.finditer(text) if m.lastgroup != "skip")
    # The token looked at is the match itself: its text is ``[0]``. Past the
    # last one it is this empty list, so that looking into it there raises
    # ``IndexError``.
    eof: list = []
    current = next(matches, eof)
    if not current:
        raise LibertyError(f"{label}: no Liberty statements")

    def line(pos: int) -> str:
        return f"{label} line {text.count(chr(10), 0, pos) + 1}"

    def take(expected: str | None = None) -> re.Match:
        nonlocal current
        if not current:
            raise LibertyError(f"{label}: unexpected end of file")
        tok = current
        if expected is not None and tok[0] != expected:
            raise LibertyError(
                f"{line(tok.start())}: expected {expected!r}, found {tok[0]!r}"
            )
        current = next(matches, eof)
        return tok

    def word() -> tuple[str, int]:
        tok = take()
        if tok.lastgroup != "word" or "\n" in tok[0]:
            raise LibertyError(
                f"{line(tok.start())}: expected a name or value, found {tok[0]!r}"
            )
        return tok[0], tok.start()

    def unquote(tok: str) -> str:
        """A quoted string without its quotes and with its escapes read
        (`\"` a quote, `\\` a backslash); a bare word as it is."""
        return _ESCAPE.sub(r"\1", tok[1:-1]) if tok.startswith('"') else tok

    def args() -> list[str]:
        out = []
        while current[0] != ")":
            out.append(unquote(word()[0]))
            if current[0] != ",":
                break
            take(",")
        return out

    def one_arg(name: str, pos: int, vals: list[str]) -> str | None:
        """A group's argument: the one value ``vals`` may hold, or an error
        naming the line of the group's name."""
        if len(vals) > 1:
            raise LibertyError(
                f"{line(pos)}: {name} takes at most one argument, found {vals}"
            )
        return vals[0] if vals else None

    def body(g: Group) -> Group:
        """The statements of a group: ``name : value ;``, ``name (args) ;`` or
        a subgroup, until the closing brace."""
        while True:
            if not current:
                raise LibertyError(f"{label}: unexpected end of file inside {g.name!r}")
            if current[0] == "}":
                take()
                return g
            (name, pos), tok = word(), take()[0]
            if tok == ":":
                value = word()[0]
                take(";")
                g.attrs.append((unquote(name), unquote(value)))
            elif tok == "(":
                vals = args()
                take(")")
                if current[0] == "{":
                    take("{")
                    g.groups.append(
                        body(Group(unquote(name), one_arg(name, pos, vals)))
                    )
                    continue
                if current[0] == ";":
                    take()
                g.calls.append((unquote(name), vals))
            else:
                raise LibertyError(
                    f"{line(pos)}: expected ':' or '(' after {name!r}, found {tok!r}"
                )

    def group() -> Group:
        name, pos = word()
        tok = take()[0]
        arg = None
        if tok == "(":
            arg = one_arg(name, pos, args())
            take(")")
            tok = take()[0]
        if tok != "{":
            raise LibertyError(
                f"{line(pos)}: expected '{{' after {name!r}, found {tok!r}"
            )
        return body(Group(unquote(name), arg))

    out = []
    while current:
        out.append(group())
    return out


class ParsedView:
    """One delivered view. Both checks see the same groups or parser failure."""

    def __init__(self, text: str, label: str):
        self.is_ascii = text.isascii()
        self._result: list[Group] | tuple[type[Exception], str]
        try:
            self._result = parse_liberty(text, label)
        except (LibertyError, IndexError) as exc:
            # Keep the diagnostic without retaining the parser's frames and tokens.
            self._result = type(exc), str(exc)

    @property
    def groups(self) -> list[Group]:
        if isinstance(self._result, tuple):
            error, message = self._result
            raise error(message)
        return self._result


def shown(values: list[Decimal]) -> str:
    """A number list for a message, as plain numbers: `[-0.50, 0.75]`."""
    return "[" + ", ".join(str(v) for v in values) + "]"


def shown_axes(axes: tuple[list[Decimal], list[Decimal]]) -> str:
    """A table's two index axes for a message: `[0.080] x [0.020, 0.100]`."""
    return " x ".join(shown(a) for a in axes)


def shown_group(g: Group) -> str:
    """A group for a message, as the grammar writes it: `pin (CLK)`,
    `timing ()`."""
    return f"{g.name} ({g.arg})" if g.arg is not None else f"{g.name} ()"


def numbers(text: str) -> list[Decimal]:
    """The numbers of a ``values`` / ``index`` string, or an error."""
    try:
        out = [Decimal(t.strip()) for t in text.split(",")]
    except InvalidOperation:
        raise LibertyError(f"not a number list: {text!r}") from None
    if not out or any(not t.is_finite() for t in out):
        raise LibertyError(f"not a number list: {text!r}")
    return out


def expected_pins() -> tuple[list[str], dict[str, str]]:
    """``(every pin bit, {pin bit: liberty direction})`` from the single owner
    of the pin list and from the behavioural model the LEF is checked against."""
    directions = {
        pin: {"INPUT": "input", "OUTPUT": "output", "INOUT": "inout"}[d]
        for pin, d in check_macro_pins.verilog_port_directions(str(MODEL)).items()
    }
    return check_macro_pins.expected(), directions


def spec_corners() -> dict[str, tuple[str, str]]:
    """``{Liberty corner: (sim/ corner id, volts)}``: the decision record's
    corner table by Liberty name, a projection of the one read
    (:func:`liberty_corner.corner_table`) whose failure is this checker's
    ``LibertyError``."""
    try:
        return {
            row["liberty"]: (sim, row["volt"])
            for sim, row in corner_table(DECISION).items()
        }
    except CornerTableError as exc:
        raise LibertyError(str(exc)) from exc


_HEADING = re.compile(r"^ {0,3}(#{1,4})([ \t].*|$)")
_NS_SPAN = r"(\d+\.\d+)\.\.(\d+\.\d+)"
_BRACKET = re.compile(r"^([+-]?\d+\.\d{2}) < T_(su|h) <= ([+-]?\d+\.\d{2}) ns$")
_CROSSING = re.compile(rf"^{_NS_SPAN}(?: / {_NS_SPAN})?$")  # one or two spans
_SLEW_SPAN = re.compile(_NS_SPAN)  # one span, matched whole
_WIDTH = re.compile(r"^(\d+) ns( \(grid floor\))?$")
# What a Q row's verdict reads besides its verdict, words and two edge cells:
# the edge count, which must be every Q edge of the five timed reads of 32
# bits (160 of either kind), and the fault columns, each at 0.
ALL_Q_EDGES = "160/160"
Q_ROW_COLUMNS = {tuple(CLKQ_HEAD): (4, 6, 7, 8), tuple(SLEW_HEAD): (6, 7, 8, 9)}


def record_tables(text: str) -> RecordTables:
    """``{section heading: {"head": columns, "rows": {label: cells}}}`` over the
    first markdown table of every ``###``/``####`` section of a record (the
    per-corner table; the raw pass/fail maps that follow an arc table are not
    read). One table is active at a time: every heading ends it -- a ``###`` /
    ``####`` heading opens the next, a ``#`` / ``##`` heading opens none, so
    the lines after it belong to no section -- and a line that is not a
    table row ends it once its header is read. A table keeps the last row of
    a label, but the three of :data:`CAP_SECTIONS` may state a label once,
    bare or in backticks: a second row there would be the load of that pin,
    or of that corner, in place of the first, so it fails the read in either
    order and whatever it states (#2712)."""
    out = RecordTables()
    table = None
    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            table = None
            if len(m.group(1)) < 3:
                continue
            quoted = re.match(r"`([^`]+)`", m.group(2).strip())
            name = quoted.group(1) if quoted else m.group(2).strip()
            table = out[name] = {"head": None, "rows": {}}
        elif table is None:
            continue
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip()[1:-1].split("|")]
            if table["head"] is None:
                table["head"] = cells
            elif not all(re.fullmatch(r":?-+:?", c) for c in cells):
                label = cells[0].strip("`")
                if name in CAP_SECTIONS and label in table["rows"]:
                    raise LibertyError(f"{name}: row {label} appears twice")
                table["rows"][label] = cells
        elif table["head"] is not None:
            table = None
    return out


def q_spans(cell: str, *, delay: bool) -> list[tuple[Decimal, Decimal]] | None:
    """The ordered ``min..max`` spans of a Q cell: a CLK-to-Q cell's one or
    two (``delay``, the last crossing's in back) or a transition cell's one;
    ``None`` for a cell of another shape, or one whose minimum is above its
    maximum."""
    m = (_CROSSING if delay else _SLEW_SPAN).fullmatch(cell)
    if not m:
        return None
    ends = [g for g in m.groups() if g is not None]
    spans = [
        (Decimal(lo), Decimal(hi))
        for lo, hi in zip(ends[0::2], ends[1::2], strict=True)
    ]
    return None if any(lo > hi for lo, hi in spans) else spans


def conservative(record: str, *, transition: bool = False) -> Decimal:
    """The number a view may write for a record cell: the closed end of a
    bracket, the largest end of a Q cell's last ordered span (the one, for a
    transition), the width the pulse table states."""
    if transition:
        spans = q_spans(record, delay=False)
        if spans is None:
            raise LibertyError(f"not an ordered transition span: {record!r}")
        return spans[-1][1]
    m = _BRACKET.match(record)
    if m:
        return Decimal(m.group(3))
    spans = q_spans(record, delay=True)
    if spans is not None:
        return spans[-1][1]
    m = _WIDTH.match(record)
    if m:
        return Decimal(m.group(1))
    raise LibertyError(f"not a record cell this checker can read: {record!r}")


def clean_bracket(kind: str, cell: str) -> bool:
    m = _BRACKET.fullmatch(cell)
    return bool(m) and m.group(2) == kind and Decimal(m.group(1)) < Decimal(m.group(3))


def row_is_clean(table: dict, row: list[str]) -> bool:
    """Whether a per-corner row is a clean PASS by this checker's own reading:
    a CLK-to-Q or transition row with every edge timed, no fault, verdict
    PASS and two ordered edge spans -- a CLK-to-Q cell may cross twice, a
    transition cell may not; an arc row with a complete sweep and two clean
    brackets. Per parsed record, :meth:`RecordTables.is_clean` answers this
    once for each section and corner."""
    head = table["head"]
    columns = Q_ROW_COLUMNS.get(tuple(head))
    if columns is not None:
        timed, *faults = columns
        delay = head == CLKQ_HEAD
        return (
            len(row) == len(head)
            and row[-1] == "PASS"
            and row[1].startswith("PASS (")
            and row[timed] == ALL_Q_EDGES
            and all(row[col] == "0" for col in faults)
            and q_spans(row[2], delay=delay) is not None
            and q_spans(row[3], delay=delay) is not None
        )
    return (
        len(row) == 4
        and row[1] == "complete"
        and clean_bracket("su", row[2])
        and clean_bracket("h", row[3])
    )


class RecordTables(dict[str, dict]):
    """The tables of one parsed record. A timing row's clean-PASS verdict is
    read once per section and corner and shared by every check that asks for it,
    the coverage pass and the value trace alike; the verdicts belong to this
    parse, so another record or a fixture override starts empty."""

    def __init__(self) -> None:
        super().__init__()
        self._clean: dict[tuple[str, str], bool] = {}

    def is_clean(self, section: str, cid: str) -> bool:
        """:func:`row_is_clean` on this record's `section` table's row for
        `cid`, evaluated on the first ask."""
        key = (section, cid)
        clean = self._clean.get(key)
        if clean is None:
            table = self[section]
            clean = self._clean[key] = bool(row_is_clean(table, table["rows"][cid]))
        return clean


def deck_row(
    records: dict[str, dict], deck: str, cid: str
) -> tuple[dict | None, list[str] | None]:
    """``(deck table, the corner's row)`` from the selected record."""
    table = records.get(deck)
    return (table, table["rows"].get(cid)) if table else (None, None)


def pulse_row(tables: dict[str, dict], label: str) -> list[str] | None:
    """The corner's row from the pulse record's ``Result`` table, if the
    table has the expected pulse header and the row has one cell per column."""
    table = tables.get(PULSE_SECTION)
    if table is None or table["head"] != PULSE_HEAD:
        return None
    row = table["rows"].get(label)
    return row if row is not None and len(row) == len(PULSE_HEAD) else None


class Pairs(NamedTuple):
    """Per-corner CLK pairs and verdicts, and whether the common variant's
    totals agree with the failures recorded for :data:`COMMON_PAIR`."""

    rows: dict[str, tuple[tuple[Decimal, ...], str]]
    common_totals_match: bool


def pair_record(path: Path) -> Pairs:
    """This checker's own reading of the record of CLK pairs. A row's
    verdict is the verdict of the run its `variant` cell names, so that cell
    must be the tag of the row's own widths (:data:`PAIR_VARIANT`) whichever
    pair the row states and whatever the verdict (#2681): a PASS of another
    clock, or of the other bit-line load's deck, is not read as this pair's."""
    text = path.read_text()
    table = record_tables(text).get(PULSE_SECTION)
    if table is None or (table["head"] or [])[: len(PAIR_HEAD)] != PAIR_HEAD:
        raise LibertyError(f"{path.name}: no table of CLK pairs under {PULSE_SECTION!r}")
    rows = {}
    for label, cells in table["rows"].items():
        m = re.fullmatch(r"(\d+) / (\d+) ns", cells[1])
        if not m or cells[3] not in ("**PASS**", "**FAIL**"):
            raise LibertyError(f"{path.name}: cannot read the CLK pair row {cells}")
        pair = (Decimal(m.group(1)), Decimal(m.group(2)))
        variant = PAIR_VARIANT.format(*pair)
        if cells[2] != variant:
            raise LibertyError(
                f"{path.name}: a row stating {cells[1]} is not from {variant}: {cells}"
            )
        rows[label] = (pair, cells[3].strip("*"))
    failures = sum(pair == COMMON_PAIR and verdict == "FAIL" for pair, verdict in rows.values())
    totals = [tuple(map(int, t)) for t in _COMMON_TOTALS.findall(text)]
    return Pairs(rows, totals == [(len(rows), len(rows) - failures, failures, 0)])


_ROW_LABEL = re.compile(r"(?P<process>\w+)/(?P<vdd>\d+(?:\.\d+)?)V/(?P<temp>-?\d+)C")


def cites_corner(label: object, cid: object) -> bool:
    """Whether `label`, the first cell of a pulse or pair row
    (``tt/2.970V/25C``), names the ``sim/`` corner `cid` (``tt_25c_2.97v``):
    the process and the temperature as the id writes them, and the supply by
    its number, since a record writes it to the millivolt and the id does
    not. A label that is no ``<process>/<volts>V/<temp>C``, and a `cid` that
    is no corner id, name no corner."""
    m = _ROW_LABEL.fullmatch(label) if isinstance(label, str) else None
    if m is None:
        return False
    try:
        process, temp, vdd = corner_parts(cid)
        same_supply = Decimal(m["vdd"]) == Decimal(vdd)
    except (TypeError, CornerNameError, InvalidOperation):
        return False
    return same_supply and (m["process"], m["temp"]) == (process, temp)


def check_pair(entry: dict, pulse: dict[str, dict], pairs: Pairs) -> list[str]:
    """The two ``CLK`` widths of one shipped corner were recorded passing
    together and were not graded FAIL (issue #1104) at that corner (#2626).
    The corner is the entry's own and is chosen nowhere else: both tables
    must cite one row, and that row must name `corner_id`'s process,
    temperature and supply. The label they cite is then the one the pulse row
    and the pair row are read under, so a record that spells the corner its
    own way (``tt/02.970V/25C``) is still read by its own spelling. Two
    tables that cite two rows, or one row of another corner, are refused
    here: each citation can trace to a row the pulse record does hold, so
    :func:`check_traced` alone would pass them.

    The pair is the entry's ``min_pulse_width`` tables themselves, every one
    of them and in either order, and they must be :data:`CLK_WIDTHS` and
    nothing more (#2710). No table is looked up by its edge alone: a width
    under another pin or under a condition is an entry of its own, so it is
    refused here and never read in place of the ``CLK`` width of that edge,
    which is how a copy of a passing width once hid a pair graded FAIL."""
    cid = entry["corner_id"]
    widths = sorted(
        (t for t in entry["tables"] if t["timing_type"] == "min_pulse_width"),
        key=lambda t: t["table"] != "rise_constraint",
    )
    if [(t["pin"], t["when"], t["table"], t["deck"]) for t in widths] != CLK_WIDTHS:
        carried = ", ".join(
            f"{t['table']} of {t['pin']} ({t['when']!r}) from {t['deck']}" for t in widths
        )
        return [
            f"{cid}: the min_pulse_width tables must be the two CLK widths alone, an unconditional "
            f"rise_constraint from ['high'] and fall_constraint from ['low'], but are: {carried or 'none'}"
        ]
    (high, label), (low, low_label) = (
        (Decimal(t["values"][0]), t["record_corner"][0]) for t in widths
    )
    if label != low_label or not cites_corner(label, cid):
        return [
            f"{cid}: the CLK widths must both cite this corner's own pulse row, "
            f"but cite {label!r} (high) and {low_label!r} (low)"
        ]
    row = pulse_row(pulse, label)
    if row is None:
        return []  # `check_traced` reports the missing pulse row
    if label not in pairs.rows:
        return [f"{cid}: the CLK pair record has no row {label!r}"]
    shown_pair = f"{high} ns high / {low} ns low"
    stated, verdict = pairs.rows[label]
    if verdict == "FAIL" and stated == (high, low):
        return [f"{cid}: states the CLK pair {shown_pair}, which the pair record grades FAIL"]

    def swept(axis: str, width: Decimal) -> bool:
        return f"{int(width)}:P" in pulse_axis(row, axis)[1].split() and width == int(width)

    if (
        (verdict == "PASS" and stated == (high, low))
        or (pairs.common_totals_match and COMMON_PAIR == (high, low))
        or (high == HELD_NS and swept("low", low))
        or (low == HELD_NS and swept("high", high))
    ):
        return []
    return [f"{cid}: states the CLK pair {shown_pair}, which no record shows passing together"]


def repeated_attributes(root: Group) -> list[str]:
    """Report repeated attributes with their group path, visiting each group
    before its children in file order. Simple and complex attributes of one
    name collide. Library ``voltage_map`` calls are keyed by supply."""
    stack: list[Group] = []
    out: list[str] = []

    def visit(g: Group) -> None:
        stack.append(g)
        counts = Counter(key for key, _ in g.attrs)
        for key, args in g.calls:
            if g.name == "library" and key == "voltage_map":
                key = f"voltage_map ({args[0]})" if args else "voltage_map ()"
            counts[key] += 1

        path = None
        for key, count in counts.items():
            if count > 1:
                if path is None:
                    path = " / ".join(map(shown_group, stack))
                out.append(f"{path} repeats {key}")
        for sub in g.groups:
            visit(sub)
        stack.pop()

    visit(root)
    return out


def check_lib(
    view: ParsedView,
    path: Path,
    entry: dict,
    area: str,
    spec: dict[str, tuple[str, str]],
    pins: list[str],
    directions: dict[str, str],
) -> list[str]:
    """Every way one Liberty file fails its coverage entry; [] when it passes."""
    label = path.name
    where = f"{label} ({entry['corner_id']})"
    errors = []
    if not view.is_ascii:
        errors.append(f"{label}: not ASCII (a comment carries a non-ASCII character)")
    try:
        top = view.groups
    except LibertyError as exc:
        return errors + [f"{label}: {exc}"]
    if len(top) != 1 or top[0].name != "library":
        return errors + [
            f"{label}: expected one library group, found {[g.name for g in top]}"
        ]
    lib = top[0]
    errors += [f"{where}: {e}" for e in repeated_attributes(lib)]
    try:
        sim, volts = spec[entry["liberty_corner"]]
        _process, temp, vdd = corner_parts(entry["corner_id"])
    except (KeyError, TypeError, CornerNameError):
        return errors + [
            f"{where}: the coverage entry does not name a corner of the decision record's table"
        ]
    if lib.arg != path.stem or lib.arg != f"{MACRO}__{entry['liberty_corner']}":
        errors.append(
            f"{where}: library name {lib.arg!r} is not the file stem, {MACRO}__{entry['liberty_corner']}"
        )
    if sim != entry["corner_id"] or Decimal(volts) != Decimal(vdd):
        errors.append(
            f"{where}: the decision record maps {entry['liberty_corner']} to {sim} at {volts} V"
        )

    def nums(value: str | None) -> list[Decimal] | None:
        try:
            return numbers(value) if value is not None else None
        except LibertyError:
            return None

    units = {n: v for n, v in lib.attrs}
    for name, want in (
        ("delay_model", "table_lookup"),
        ("time_unit", "1ns"),
        ("voltage_unit", "1V"),
        ("slew_derate_from_library", "1.000"),
        ("slew_lower_threshold_pct_rise", "10.000"),
        ("slew_upper_threshold_pct_rise", "90.000"),
        ("slew_lower_threshold_pct_fall", "10.000"),
        ("slew_upper_threshold_pct_fall", "90.000"),
        ("input_threshold_pct_rise", "50.000"),
        ("input_threshold_pct_fall", "50.000"),
        ("output_threshold_pct_rise", "50.000"),
        ("output_threshold_pct_fall", "50.000"),
    ):
        if units.get(name) != want:
            errors.append(f"{where}: {name} is {units.get(name)!r}, expected {want!r}")
    if ("capacitive_load_unit", ["1", "pf"]) not in lib.calls:
        errors.append(f"{where}: capacitive_load_unit is not (1, pf)")
    for name, want in (
        ("nom_temperature", Decimal(temp)),
        ("nom_voltage", Decimal(vdd)),
        ("nom_process", Decimal(1)),
    ):
        if nums(units.get(name)) != [want]:
            errors.append(f"{where}: {name} is {units.get(name)!r}, expected {want}")
    op = lib.sub("operating_conditions")
    for g in op:
        if nums(g.attr("temperature")) != [Decimal(temp)] or nums(
            g.attr("voltage")
        ) != [Decimal(vdd)]:
            errors.append(
                f"{where}: operating_conditions {g.arg!r} is not {temp} C and {vdd} V"
            )
    if (
        len(op) != 1
        or op[0].arg != entry["liberty_corner"]
        or units.get("default_operating_conditions") != entry["liberty_corner"]
    ):
        errors.append(
            f"{where}: the operating conditions are not one group named {entry['liberty_corner']}, the default"
        )
    volt = {a[0]: a[1] for n, a in lib.calls if n == "voltage_map" and len(a) == 2}
    if nums(volt.get("VDD")) != [Decimal(vdd)] or nums(volt.get("VSS")) != [Decimal(0)]:
        errors.append(
            f"{where}: voltage_map is {volt}, expected VDD {vdd} V and VSS 0 V"
        )
    templates = set()
    for t in lib.sub("lu_table_template"):
        # A table cannot name an unnamed template: `()` is no reference.
        if t.arg and t.arg.strip():
            templates.add(t.arg)
        else:
            errors.append(f"{where}: a lu_table_template has no name")
        # Every `variable_*` statement, as the grammar writes it: an axis in
        # the form of a complex attribute or a group is not one of the two.
        variables = [
            *(f"{n} : {v}" for n, v in t.attrs if n.startswith("variable_")),
            *(f"{n} ({', '.join(a)})" for n, a in t.calls if n.startswith("variable_")),
            *(shown_group(g) for g in t.groups if g.name.startswith("variable_")),
        ]
        if sorted(variables) != TEMPLATE_VARIABLES:
            errors.append(
                f"{where}: lu_table_template {t.arg} states {variables}, expected {TEMPLATE_VARIABLES}"
            )
    cells = lib.sub("cell")
    if len(cells) != 1 or cells[0].arg != MACRO:
        return errors + [
            f"{where}: expected one cell named {MACRO}, found {[c.arg for c in cells]}"
        ]
    cell = cells[0]
    if cell.attr("interface_timing") not in ("true", "TRUE", "1"):
        errors.append(
            f"{where}: cell interface_timing is {cell.attr('interface_timing')!r}, expected true"
        )
    if nums(cell.attr("area")) != [Decimal(area)]:
        errors.append(
            f"{where}: cell area is {cell.attr('area')!r}, the coverage report says {area}"
        )
    types = {t.arg: {n: v for n, v in t.attrs} for t in lib.sub("type")}
    owners: dict[str, Group] = {}
    bits: list[str] = []
    for g in cell.groups:
        if g.name not in ("pin", "bus", "pg_pin"):
            errors.append(f"{where}: unexpected group {g.name} in the cell")
            continue
        if g.arg in owners:
            return errors + [
                f"{where}: {g.arg!r} is declared twice in the cell, as "
                f"{shown_group(owners[g.arg])} and {shown_group(g)}"
            ]
        owners[g.arg] = g
        if g.name == "pin":
            owner_bits = [g.arg]
        elif g.name == "bus":
            t = types.get(g.attr("bus_type"), {})
            try:
                lo, hi, width = (
                    int(t["bit_to"]),
                    int(t["bit_from"]),
                    int(t["bit_width"]),
                )
                owner_bits = [f"{g.arg}[{b}]" for b in range(lo, hi + 1)]
            except (KeyError, ValueError):
                width, owner_bits = 0, []
            if (
                not owner_bits
                or width != len(owner_bits)
                or t.get("base_type") != "array"
                or t.get("downto") != "true"
            ):
                errors.append(
                    f"{where}: bus {g.arg} has no array bus_type with downto and a bit range"
                )
        else:
            owner_bits = [g.arg]
        bits += owner_bits
        direction = "inout" if g.name == "pg_pin" else g.attr("direction")
        if (
            owner_bits
            and owner_bits[0] in directions
            and direction != directions[owner_bits[0]]
        ):
            errors.append(
                f"{where}: {g.arg} direction {direction!r}, the model's is {directions[owner_bits[0]]!r}"
            )
        allowed = ("voltage_name", "pg_type") if g.name == "pg_pin" else PIN_ATTRS
        if set(g.names()) - set(allowed):
            errors.append(
                f"{where}: {g.arg} carries {g.names()}, expected names among {allowed}"
            )
    if sorted(bits) != sorted(pins):
        errors.append(
            f"{where}: pins differ from the ratified interface: missing {sorted(set(pins) - set(bits))[:6]}, extra {sorted(set(bits) - set(pins))[:6]}"
        )
    if "CLK" not in owners or owners["CLK"].attr("clock") not in (
        "true",
        "TRUE",
        "1",
    ):
        errors.append(f"{where}: CLK is not declared clock : true")
    found: dict[tuple, dict] = {}
    for name, g in owners.items():
        for t in g.sub("timing"):
            names = t.names()
            if set(names) - set(TIMING_ATTRS):
                errors.append(
                    f"{where}: {name} timing() attributes {names} are unknown"
                )
            kind, related, when, sense = (
                t.attr("timing_type"),
                t.attr("related_pin"),
                t.attr("when"),
                t.attr("timing_sense"),
            )
            # Every arc is timed from the clock (#2718): a pin the cell
            # declares is not enough.
            if related != "CLK":
                errors.append(
                    f"{where}: {name} {kind} related_pin {related!r} is not CLK"
                )
            if sense is not None and (kind != "rising_edge" or sense != "non_unate"):
                errors.append(
                    f"{where}: {name} {kind} timing_sense {sense!r} is not allowed"
                )
            tables = t.groups
            if not tables or len({s.name for s in tables}) != len(tables):
                errors.append(
                    f"{where}: {name} {kind} timing carries tables {[s.name for s in tables]}"
                )
                continue
            for s in tables:
                if s.groups or set(s.names()) != (
                    {"values"}
                    if s.arg == "scalar"
                    else {"values", "index_1", "index_2"}
                ):
                    errors.append(
                        f"{where}: {s.name} ({s.arg}) carries {s.names()}, which is not its shape"
                    )
                    continue
                try:
                    vals = numbers(", ".join(s.call("values")))
                    if s.arg == "scalar":
                        shape = len(vals) == 1
                        index = ([], [])
                    else:
                        index = tuple(
                            numbers(", ".join(s.call(a)))
                            for a in ("index_1", "index_2")
                        )
                        i1, i2 = index
                        shape = (
                            s.arg in templates
                            and len(vals) == len(i1) * len(i2) > 0
                        )
                except LibertyError as exc:
                    errors.append(f"{where}: {s.name} ({s.arg}): {exc}")
                    continue
                if not shape:
                    errors.append(
                        f"{where}: {s.name} ({s.arg}) values {s.call('values')} do not fit {s.arg}"
                    )
                    continue
                key = (name, kind, when, s.name)
                if key in found:
                    errors.append(f"{where}: {name} {kind} timing repeats {s.name}")
                found[key] = {"values": vals, "index": index}
    for key in sorted(REQUIRED_TABLES - found.keys()):
        errors.append(
            f"{where}: {key[3]} of {key[0]} {key[1]} ({key[2]!r}) is a required timing table and is not in the file"
        )
    want = {
        (t["pin"], t["timing_type"], t["when"], t["table"]): t for t in entry["tables"]
    }
    for key in sorted(set(found) | set(want), key=str):
        if key not in found:
            errors.append(
                f"{where}: {key[3]} of {key[0]} {key[1]} ({key[2]!r}) is in the coverage report but not in the file"
            )
        elif key not in want:
            errors.append(
                f"{where}: {key[3]} of {key[0]} {key[1]} ({key[2]!r}) is in the file but not in the coverage report"
            )
        elif key not in REQUIRED_TABLES and key not in D_ZERO_TABLES:
            # The two outputs agreeing on a table does not make it one the
            # macro has (#2718): the keys are the whole statement of which
            # timing types, conditions and table names a view may carry.
            errors.append(
                f"{where}: {key[3]} of {key[0]} {key[1]} ({key[2]!r}) is in the file and the coverage report, "
                "but no deck measured that table"
            )
        else:
            t = want[key]
            raw_axes = (t.get("index_1", []), t.get("index_2", []))
            if not all(isinstance(axis, list) for axis in raw_axes):
                errors.append(
                    f"{where}: coverage entry {key} requires JSON arrays for index_1 and index_2"
                )
                continue
            try:
                expected = [Decimal(v) for v in t["values"]]
                axes = tuple([Decimal(v) for v in axis] for axis in raw_axes)
            except (KeyError, InvalidOperation, TypeError):
                errors.append(f"{where}: coverage entry {key} has no numeric values")
                continue
            if found[key]["values"] != expected:
                errors.append(
                    f"{where}: {key[3]} of {key[0]} {key[1]} ({key[2]!r}) reads {shown(found[key]['values'])}, "
                    f"the coverage report says {shown(expected)}"
                )
            if found[key]["index"] != axes:
                errors.append(
                    f"{where}: {key[3]} of {key[0]} {key[1]} is indexed {shown_axes(found[key]['index'])}, "
                    f"the coverage report says {shown_axes(axes)}"
                )
    return errors


_PULSE_MAP = re.compile(r"^(?:\d+:[PF] )*\d+:[PF]$")


def pulse_axis(row: list[str], axis: str) -> tuple[str, str]:
    """``(width cell, map cell)`` of a pulse row's high or low axis."""
    i = 1 if axis == "high" else 3
    return row[i], row[i + 1].strip("`")


def pulse_axis_is_clean(width_cell: str, map_text: str) -> bool:
    """Whether a pulse row's axis states a width its own pass/fail map bears
    out: the smallest width the map records passing is the stated one, no
    recorded failure lies at or above it, and the grid-floor marker is there
    exactly when the map records no failure. Every recorded verdict is read
    on its own (#2639): a map recording both a PASS and a FAIL at one width
    is not clean whichever comes last."""
    m = _WIDTH.fullmatch(width_cell)
    if not m or not _PULSE_MAP.fullmatch(map_text):
        return False
    width = int(m.group(1))
    points = [point.split(":") for point in map_text.split()]
    passed = [int(w) for w, s in points if s == "P"]
    failed = [int(w) for w, s in points if s == "F"]
    return (
        bool(passed)
        and min(passed) == width
        and all(w < width for w in failed)
        and (m.group(2) is not None) == (not failed)
    )


def check_traced(
    entry: dict,
    timing: RecordTables,
    pulse: dict[str, dict],
    slew: RecordTables,
    d_zero: RecordTables,
) -> list[str]:
    """Every value of one shipped corner's coverage entry is the conservative
    end of a cell in that corner's own row of the record it cites, and that
    row is a clean PASS (a CLK-to-Q, transition or setup/hold row) or a
    self-consistent pulse axis by this checker's own reading. A setup or
    hold table cites the one deck of its own pin, mode and edge
    (:data:`CONSTRAINT_DECKS`, #2686) -- the citation does not choose it, so
    another pin's clean bracket is refused whatever it reads -- in the record
    that deck is in: an `arc_d_zero` table the `d_zero` record and no other
    table that one. Deck and record are each required once per table, before
    any value is read. The table names its own sweep and cites that sweep's
    cell of the row (:data:`ARC_CELLS`), so a setup bracket cannot stand in a
    hold table or a hold bracket in a setup one."""
    cid, errors = entry["corner_id"], []
    deck_records = {"timing_record": timing, "slew_record": slew, "d_zero_record": d_zero}
    for t in entry["tables"]:
        n = len(t["values"])
        if not (n and len(t["record"]) == len(t["deck"]) == n):
            errors.append(
                f"{cid}: {t['pin']} {t['table']} coverage entry has unequal values / record / deck lists"
            )
            continue
        record_file = t["record_file"]
        q_record, clkq_column = Q_TABLE_SOURCES.get(t["table"], (None, None))
        transition = q_record == "slew_record"
        if q_record is not None:
            if record_file != q_record:
                errors.append(
                    f"{cid}: {t['pin']} {t['table']} requires "
                    f"{q_record} for {'the Q transition' if transition else 'CLK-to-Q'}, "
                    f"got {record_file!r}"
                )
                continue
            decks = SLEW_DECKS if transition else CLKQ_DECKS
            try:
                loads = tuple(Decimal(str(load)) for load in t["index_2"])
            except (KeyError, TypeError, InvalidOperation):
                loads = ()
            if loads != Q_LOADS_PF or tuple(t["deck"]) != decks:
                required = " and ".join(
                    f"{deck} at {load:.3f} pF"
                    for deck, load in zip(decks, Q_LOADS_PF, strict=True)
                )
                errors.append(
                    f"{cid}: Q {t['table']} requires {required}, "
                    f"got {t['deck']} at {t.get('index_2')}"
                )
                continue
        elif t["timing_type"] in ARC_CELLS:
            sweep, column = ARC_CELLS[t["timing_type"]]
            source = CONSTRAINT_DECKS.get(
                (t["pin"], t["timing_type"], t["when"]), {}
            ).get(t["table"])
            if source is None:
                errors.append(
                    f"{cid}: {t['pin']} {t['table']} is a {t['timing_type']} table ({t['when']!r}) "
                    f"that no deck measured, cited to {t['deck']}"
                )
                continue
            if t["deck"] != [source]:
                errors.append(
                    f"{cid}: {t['pin']} {t['table']} requires {source} for {t['timing_type']} "
                    f"({t['when']!r}), got {t['deck']}"
                )
                continue
            if record_file != ("d_zero_record" if source == D_ZERO_DECK else "timing_record"):
                errors.append(
                    f"{cid}: {t['pin']} {t['table']} cites {source} in {record_file}, which is not the record of that deck"
                )
                continue
            if t.get("sweep") != [sweep]:
                errors.append(
                    f"{cid}: {t['pin']} {t['table']} requires the {sweep} sweep for {t['timing_type']}, "
                    f"got {t.get('sweep')}"
                )
        elif record_file in deck_records:
            errors.append(
                f"{cid}: {t['pin']} {t['table']} cites {record_file} for {t['timing_type']}, "
                "which is neither a setup nor a hold check"
            )
            continue
        for i, (value, record, deck) in enumerate(
            zip(t["values"], t["record"], t["deck"], strict=True)
        ):
            paired = record_file == "pulse_record"
            if record_file == "pulse_record":
                row = pulse_row(pulse, t["record_corner"][i])
                if row is None:
                    errors.append(
                        f"{cid}: {t['pin']} {t['table']} cites the pulse row {t['record_corner'][i]!r}, which the pulse record does not have"
                    )
                    continue
                width_cell, map_text = pulse_axis(row, deck)
                if record != width_cell or t.get("map", [None] * n)[i] != map_text:
                    errors.append(
                        f"{cid}: {t['pin']} {t['table']} cites {record!r} on the {deck} axis, which is not that cell of pulse row {row}"
                    )
                if not pulse_axis_is_clean(width_cell, map_text):
                    errors.append(
                        f"{cid}: {t['pin']} {t['table']} is written from a pulse axis whose width does not follow from its map: {row}"
                    )
            elif record_file in deck_records:
                deck_record = deck_records[record_file]
                table, row = deck_row(deck_record, deck, cid)
                if row is None:
                    which = "transition record" if record_file == "slew_record" else record_file.replace("_", " ")
                    errors.append(
                        f"{cid}: {t['pin']} {t['table']} cites {deck}, which has no row for this corner in the {which}"
                    )
                    continue
                if clkq_column is not None:
                    head = SLEW_HEAD if transition else CLKQ_HEAD
                    if table["head"] != head or len(row) != len(head):
                        errors.append(
                            f"{cid}: {t['pin']} {t['table']} requires a {deck} row "
                            "with the expected CLK-to-Q columns"
                        )
                        continue
                    if record != row[clkq_column]:
                        errors.append(
                            f"{cid}: {t['pin']} {t['table']} cites {record!r}, "
                            f"but the {head[clkq_column]} column of {deck} contains {row[clkq_column]!r}"
                        )
                        continue
                elif len(row) != 4 or record != row[column]:
                    # The row's clean-PASS verdict below already holds both
                    # brackets to their markers and bounds.
                    errors.append(
                        f"{cid}: {t['pin']} {t['table']} is a {sweep} arc written from {record!r}"
                        if record in row
                        else f"{cid}: {t['pin']} {t['table']} cites {record!r}, which is not one cell of its {deck} row"
                    )
                    continue
                if not deck_record.is_clean(deck, cid):
                    errors.append(
                        f"{cid}: {t['pin']} {t['table']} is written from a row that is not a clean PASS: {row[1:]}"
                    )
            else:
                errors.append(
                    f"{cid}: {t['pin']} {t['table']} cites {record_file!r}, which is no record"
                )
                continue
            try:
                expected = conservative(record, transition=transition)
                # A CLK width is one of a pair (#1104): never under the
                # per-phase minimum here, and held to the pair record by
                # `check_pair`.
                if paired:
                    if Decimal(value) < expected:
                        errors.append(
                            f"{cid}: {t['pin']} {t['table']} writes {value}, under the minimum {record!r}"
                        )
                elif expected != Decimal(value):
                    errors.append(
                        f"{cid}: {t['pin']} {t['table']} writes {value}, but the conservative end of {record!r} is {expected}"
                    )
            except (LibertyError, InvalidOperation) as exc:
                errors.append(f"{cid}: {t['pin']} {t['table']}: {exc}")
    return errors


def check_omitted(entry: dict, timing: RecordTables, slew: RecordTables) -> list[str]:
    """An omitted corner names, for each deck it lacks, cells of its own row
    (each behind its column title) -- and each deck's row is indeed not a
    clean PASS, or the deck has no table in its designated record."""
    cid, errors = entry["corner_id"], []
    missing = entry.get("missing")
    if not isinstance(missing, dict) or not missing:
        return [f"{cid}: omitted without a reason"]
    for deck, reason in missing.items():
        parts = reason.split(" | ") if isinstance(reason, str) else []
        records = slew if deck in SLEW_DECKS else timing
        table, row = deck_row(records, deck, cid)
        if table is None:
            summary_row = (
                records.get("Decks and collection", {}).get("rows", {}).get(deck)
            )
            expected = f"`{deck}` is not in the record"
            if summary_row is not None:
                status = next(
                    (
                        cell for cell in summary_row
                        if cell.startswith("pass ") or cell == "not run"
                    ),
                    None,
                )
                expected = f"no `{deck}` table in the record ({status})" if status else None
            if not isinstance(reason, str) or reason != expected:
                errors.append(
                    f"{cid}: omitted for {deck} as absent, but the reason is {reason!r}"
                )
            continue
        if row is None:
            errors.append(f"{cid}: omitted for {deck}, which has no row for it")
            continue
        for part in row_cells_quoted(parts, table, row):
            errors.append(
                f"{cid}: omitted for {deck} with {part!r}, which is not a cell of its own row {row}"
            )
        if not parts:
            errors.append(f"{cid}: omitted for {deck} without a reason")
        elif records.is_clean(deck, cid):
            errors.append(
                f"{cid}: omitted for {deck} although its row is a clean PASS: {row}"
            )
    return errors


def row_cells_quoted(parts: list[str], table: dict, row: list[str]) -> list[str]:
    """The parts of a reason (cells joined by `` | ``, each behind its column
    title, the longest one it starts with) that are not a cell of `row`. Both
    reason checks, an omitted corner and an unmeasured table, match here;
    each splits its own reason and names an empty one its own way (#885)."""
    head, bad = table["head"], []
    for part in parts:
        matches = (i for i, t in enumerate(head) if part.startswith(t + " "))
        index = max(matches, key=lambda i: len(head[i]), default=None)
        if (
            index is None
            or len(row) != len(head)
            or row[index] != part[len(head[index]) + 1 :]
        ):
            bad.append(part)
    return bad


def check_unmeasured(entry: dict, d_zero: RecordTables) -> list[str]:
    """A shipped corner accounts for each `arc_d_zero` table exactly once:
    written (then :func:`check_traced` holds it to that deck, its sweep and a
    clean PASS row, as it does every setup and hold table) or listed in
    `unmeasured` with cells of the corner's own row of that deck, a row that
    is indeed not a clean PASS. The two tables stand or fall together, as
    the row does."""
    cid, errors = entry["corner_id"], []
    listed = entry.get("unmeasured")
    if not isinstance(listed, list):
        return [f"{cid}: shipped without an `unmeasured` list (the {D_ZERO_DECK} tables it does not carry)"]
    written = {
        (t["pin"], t["timing_type"], t["when"], t["table"]) for t in entry["tables"]
    } & D_ZERO_TABLES.keys()
    stated: dict[tuple, dict] = {}
    for item in listed:
        key = (
            tuple(item.get(k) for k in ("pin", "timing_type", "when", "table"))
            if isinstance(item, dict)
            else None
        )
        if key not in D_ZERO_TABLES or key in stated:
            errors.append(
                f"{cid}: `unmeasured` lists {key}, which is not one {D_ZERO_DECK} table, once"
            )
            continue
        stated[key] = item
        if (item.get("deck"), item.get("sweep"), item.get("record_file")) != (
            D_ZERO_DECK,
            D_ZERO_TABLES[key],
            "d_zero_record",
        ):
            errors.append(
                f"{cid}: `unmeasured` {key[3]} of {key[0]} {key[1]} does not name the {D_ZERO_TABLES[key]} sweep of {D_ZERO_DECK} in d_zero_record"
            )
    for key in D_ZERO_TABLES:
        if (key in written) == (key in stated):
            errors.append(
                f"{cid}: {key[3]} of {key[0]} {key[1]} is "
                + (
                    "both written and listed as unmeasured"
                    if key in written
                    else f"neither written nor listed as unmeasured: the {D_ZERO_DECK} bracket is unaccounted for"
                )
            )
    table, row = deck_row(d_zero, D_ZERO_DECK, cid)
    if row is None:
        return errors + [
            f"{cid}: the d zero record has no {D_ZERO_DECK} row for this corner"
        ]
    clean = d_zero.is_clean(D_ZERO_DECK, cid)
    if clean and stated:
        errors.append(
            f"{cid}: {D_ZERO_DECK} is listed as unmeasured although its row is a clean PASS: {row[1:]}"
        )
    for key, item in stated.items():
        reason = item.get("reason")
        parts = reason.split(" | ") if isinstance(reason, str) and reason else []
        bad = row_cells_quoted(parts, table, row) if parts else ["<no reason>"]
        if bad:
            errors.append(
                f"{cid}: `unmeasured` {key[3]} of {key[0]} {key[1]} gives {bad}, which is not a cell of its own row {row[1:]}"
            )
    return errors


def cap_columns(tables: dict[str, dict]) -> dict[str, dict[str, dict[str, str]]]:
    """``{section: {row label: {column title: cell}}}`` of the pin-capacitance
    record's three tables, the cells still text. A table the record lacks is
    left out, for :func:`cap_values` to miss pin by pin."""
    return {
        section: {label: dict(zip(tables[section]["head"], row)) for label, row in tables[section]["rows"].items()}
        for section in CAP_SECTIONS
        if section in tables
    }


def cap_values(columns: dict[str, dict], pin: str, cid: str) -> dict[str, Decimal]:
    """The three values (pF) the sim/pin-cap record gives `pin` at `cid`,
    read by column title from :func:`cap_columns`: the CLK-low load of a data pin, the larger of the
    two input states for CLK, plus the pin's largest wire capacitance."""
    section = CAP_CLK_SECTION if pin == "CLK" else CAP_LOW_SECTION
    row = columns[section][cid]
    extra = Decimal(columns[CAP_WIRE_SECTION][pin]["largest"])
    out = {}
    for edge in ("rise", "fall"):
        titles = [f"{edge}, inputs 0", f"{edge}, inputs 1"] if pin == "CLK" else [f"{pin} {edge}"]
        load = max(Decimal(row[t]) for t in titles)
        out[f"{edge}_capacitance"] = ((load + extra) / 1000).quantize(Decimal("0.000001"))
    out["capacitance"] = max(out.values())
    return out


def check_capacitance(view: ParsedView, path: Path, entry: dict, columns: dict[str, dict]) -> list[str]:
    """Every input pin and bus of one Liberty file carries the record's three
    capacitances, the coverage entry states the same ones, and no other pin
    carries any (issue #1014)."""
    cid = entry["corner_id"]
    where = f"{path.name} ({cid})"
    try:
        cell = view.groups[0].sub("cell")[0]
    except (LibertyError, IndexError) as exc:
        return [f"{where}: pin capacitances not checked, the file does not parse: {exc}"]
    errors = []
    stated = {c["pin"]: c for c in entry.get("pin_capacitance", [])}
    inputs = set()
    for g in cell.groups:
        if g.name not in ("pin", "bus"):
            continue
        if g.attr("direction") != "input":
            errors += [
                f"{where}: {g.arg} is not an input and carries {a}" for a in CAP_ATTRS if g.attr(a) is not None
            ]
            continue
        inputs.add(g.arg)
        try:
            want = cap_values(columns, g.arg, cid)
        except (KeyError, ArithmeticError):
            errors.append(f"{where}: the pin-capacitance record has no value for {g.arg}")
            continue
        for attr in CAP_ATTRS:
            got = g.attr(attr)
            if got is None:
                errors.append(f"{where}: input {g.arg} has no {attr}")
                continue
            if not re.fullmatch(r"\d+\.\d+", got) or Decimal(got) != want[attr]:
                errors.append(f"{where}: {g.arg} {attr} is {got}, the record gives {want[attr]}")
            listed = stated.get(g.arg, {})
            if listed.get(attr) != got or listed.get("record_file") != "cap_record":
                errors.append(f"{where}: {g.arg} {attr} is not traced to cap_record in the coverage report")
    if set(stated) != inputs:
        errors.append(
            f"{where}: the coverage report traces capacitance for {sorted(stated)}, the inputs are {sorted(inputs)}"
        )
    return errors


def check_coverage(report: dict, lib_dir: Path, timing: RecordTables, slew: RecordTables) -> list[str]:
    """The report is the ratified matrix split once each into shipped corners
    with a file and omitted corners with their rows' own text."""
    errors = []
    if (
        report.get("schema") != SCHEMA
        or report.get("macro") != MACRO
        or report.get("generator") != "views/gen_liberty.py"
    ):
        errors.append(
            f"coverage report is not {SCHEMA} for {MACRO} by views/gen_liberty.py"
        )
    shipped = [s.get("corner_id") for s in report.get("shipped", [])]
    omitted = [o.get("corner_id") for o in report.get("omitted", [])]
    ratified = corner_ids()
    if sorted(shipped + omitted) != sorted(ratified):
        errors.append("coverage is not every ratified corner exactly once")
    if (
        report.get("ratified_corners"),
        report.get("shipped_count"),
        report.get("omitted_count"),
    ) != (len(ratified), len(shipped), len(omitted)):
        errors.append("coverage counts disagree with its lists")
    files = sorted(p.name for p in lib_dir.glob("*.lib"))
    want = sorted(Path(s.get("file", "")).name for s in report.get("shipped", []))
    if files != want:
        errors.append(
            f"liberty/ holds {len(files)} files, the coverage report ships {len(want)}: {sorted(set(files) ^ set(want))[:6]} differ"
        )
    for o in report.get("omitted", []):
        errors += check_omitted(o, timing, slew)
    decks = [
        (records, heading, table)
        for records, transition in ((timing, False), (slew, True))
        for heading, table in records.items()
        if (heading in SLEW_DECKS) == transition
        and heading != D_ZERO_DECK
        and table["head"]
        and table["head"][0] == "Corner"
        and ("words" in table["head"] or "sweep" in table["head"])
    ]
    for s in report.get("shipped", []):
        cid = s.get("corner_id")
        if not s.get("tables"):
            errors.append(f"{cid}: shipped with no tables")
        for records, heading, table in decks:
            row = table["rows"].get(cid)
            if row is not None and not records.is_clean(heading, cid):
                errors.append(
                    f"{cid}: shipped although its {heading} row is not a clean PASS: {row[1:]}"
                )
    return errors


class DeliveredFiles(dict[Path, bytes]):
    """The delivered files under one out-dir, each opened once per
    invocation: the coverage report and every Liberty text are parsed from
    the bytes kept here, and ``--fresh`` compares those same bytes with a
    regeneration, so a file replaced in between is compared as it was
    validated. The bytes belong to one invocation: another out-dir, or a
    standalone call of a check, starts empty."""

    def raw(self, path: Path) -> bytes:
        """The file's bytes, read on the first ask."""
        hit = self.get(path)
        if hit is None:
            hit = self[path] = path.read_bytes()
        return hit

    def text(self, path: Path) -> str:
        """:meth:`Path.read_text`'s text of the file: its bytes decoded in
        the locale's encoding, every line ending read as a newline."""
        return io.TextIOWrapper(
            io.BytesIO(self.raw(path)), encoding=io.text_encoding(None)
        ).read()


class Selection(NamedTuple):
    """One invocation's reading of the coverage report under an out-dir and
    the record it selected for each of the six roles, by the key the report
    cites the role under. `report` is the parsed report, or `None` beside
    `unread`, the reason it could not be read. `records` holds every role's
    record, or -- beside `unselected`, the reason a role without an override
    has no citation to follow -- the overrides alone, `None` for every other
    role."""

    report: object
    unread: Exception | None
    records: dict[str, Path | None]
    unselected: Exception | None


def select_records(
    out_dir: Path,
    delivered: DeliveredFiles,
    timing: Path | None = None,
    pulse: Path | None = None,
    slew: Path | None = None,
    d_zero: Path | None = None,
    cap: Path | None = None,
    pair: Path | None = None,
) -> Selection:
    """Parse the coverage report under `out_dir` and select the record each
    role is read from, once per invocation, for validation and regeneration
    alike (issues #940, #964). A role's explicit override wins; every other
    role follows the report's own citation of it, rooted at the repository
    when relative and as written when absolute (a scratch record). The roles
    are selected together: when one without an override has no citation to
    follow, none is taken from the report."""
    overrides = {
        "timing_record": timing,
        "pulse_record": pulse,
        "slew_record": slew,
        "d_zero_record": d_zero,
        "cap_record": cap,
        "pair_record": pair,
    }
    report = unread = unselected = None
    try:
        report = json.loads(delivered.text(out_dir / COVERAGE_REPORT))
    except (OSError, ValueError) as exc:
        unread = exc
    records = overrides
    try:
        records = {
            role: override or ROOT / report["sources"][role]
            for role, override in overrides.items()
        }
    except (KeyError, TypeError) as exc:
        unselected = exc
    return Selection(report, unread, records, unselected)


def validate_selected(
    out_dir: Path, delivered: DeliveredFiles, selection: Selection
) -> tuple[list[str], str | None]:
    """Every failure of the views under `out_dir` and, when there is none, the
    PASS line the CLI prints -- both from the one coverage report the checks
    read, its counts never read back from the file. `[]` when they pass;
    beside any error the line is `None`. `selection` is that parsed report and
    the record selected for each role. The Liberty texts are read through
    `delivered`, the per-invocation byte store that
    :func:`check_fresh_selected` compares from too. Each record is parsed once
    per call: a path two roles resolve to -- one record cited as both the
    delay and the transition source -- is read once for both, each role still
    taking its own decks from that parse."""
    report_path = out_dir / COVERAGE_REPORT
    if selection.unread is not None:
        return [f"{report_path}: {selection.unread}"], None
    report = selection.report
    sources = report.get("sources", {})
    if not isinstance(sources, dict) or not set(selection.records) <= set(sources):
        return [
            f"{report_path}: names no timing_record, slew_record, pulse_record, d_zero_record, cap_record and pair_record"
        ], None
    errors = []
    parsed: dict[Path, RecordTables] = {}

    def parse(path: Path) -> RecordTables:
        """:func:`record_tables` of `path`, parsed on the first ask: two roles
        that resolve to one path read the one parse and its one set of row
        verdicts."""
        if path not in parsed:
            try:
                parsed[path] = record_tables(path.read_text())
            except LibertyError as exc:
                raise LibertyError(f"{path.name}: {exc}") from None
        return parsed[path]

    try:
        spec, (pins, directions) = spec_corners(), expected_pins()
        if selection.unselected is not None:
            raise selection.unselected
        timing_tables = parse(selection.records["timing_record"])
        pulse_tables = parse(selection.records["pulse_record"])
        slew_tables = parse(selection.records["slew_record"])
        d_zero_tables = parse(selection.records["d_zero_record"])
        cap_cells = cap_columns(parse(selection.records["cap_record"]))
        pairs = pair_record(selection.records["pair_record"])
    except (LibertyError, KeyError, OSError, SystemExit, TypeError) as exc:
        return [f"cannot read the ratified interface or the records: {exc}"], None
    area = str(report.get("cell", {}).get("area_um2", ""))
    errors += check_coverage(report, out_dir / LIB_SUBDIR, timing_tables, slew_tables)
    for entry in report.get("shipped", []):
        path = out_dir / str(entry.get("file", ""))
        try:
            text = delivered.text(path)
        except OSError as exc:
            errors.append(f"{entry.get('corner_id')}: {exc}")
            continue
        try:
            view = ParsedView(text, path.name)
            errors += check_lib(view, path, entry, area, spec, pins, directions)
            errors += check_traced(entry, timing_tables, pulse_tables, slew_tables, d_zero_tables)
            errors += check_unmeasured(entry, d_zero_tables)
            errors += check_capacitance(view, path, entry, cap_cells)
            errors += check_pair(entry, pulse_tables, pairs)
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            errors.append(
                f"{path.name}: coverage entry cannot be read: {type(exc).__name__}: {exc}"
            )
    if errors:
        return errors, None
    return [], (
        f"PASS: {report['shipped_count']} Liberty views parse, carry the 109-pin interface, their corner's own "
        f"operating conditions and every required timing check, and trace every value to a clean PASS row of "
        f"their record; {report['omitted_count']} corner(s) omitted with the record's own text"
    )


def check_fresh_selected(
    out_dir: Path, delivered: DeliveredFiles, selection: Selection
) -> list[str]:
    """Regenerate twice into scratch directories and compare byte for byte
    with the delivered files under `out_dir` -- every file directly in its
    `liberty/` and its coverage report, the paths the generator writes, so a
    backup kept elsewhere under `out_dir` is not one of them -- each read once
    per invocation through `delivered`: the committed views are what the
    generator writes now, and what it writes is deterministic. Both generator
    runs are given the record `selection` holds for each role, under the flag
    that is the role's own words, so they read the records validation read: a
    role's explicit override wins, and every other role follows the report's
    own citation, for all six alike (issue #940), and the selected input and
    the cited input cannot diverge. A role it selected none for -- no
    override, and a missing or malformed report -- is left to the generator's
    default, and the byte comparison fails on that report."""
    with (
        tempfile.TemporaryDirectory() as first,
        tempfile.TemporaryDirectory() as second,
    ):
        inventories = []
        for td in (first, second):
            cmd = [sys.executable, str(GENERATOR), "--out-dir", td]
            for role, record in selection.records.items():
                if record is not None:
                    cmd += [record_flag(role), str(record)]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                return [
                    f"the generator failed: {proc.stdout.strip()} {proc.stderr.strip()}"
                ]
            inventories.append(
                {str(p.relative_to(td)) for p in Path(td).rglob("*") if p.is_file()}
            )
        generated, repeated = inventories
        committed = {
            str(p.relative_to(out_dir))
            for p in [*(out_dir / LIB_SUBDIR).glob("*"), out_dir / COVERAGE_REPORT]
            if p.is_file()
        }
        deterministic = True
        errors = []
        # One path at a time, so only that path's scratch bytes are held.
        # `None` is an absent path, which a zero-byte file (`b""`) is not.
        for name in sorted(generated | repeated | committed):
            fresh = Path(first, name).read_bytes() if name in generated else None
            again = Path(second, name).read_bytes() if name in repeated else None
            shipped = delivered.raw(out_dir / name) if name in committed else None
            if fresh != again:
                deterministic = False
            if shipped == fresh:
                continue
            if shipped is None:
                errors.append(f"{name} is generated but not under {out_dir}")
            elif fresh is None:
                errors.append(f"{name} is under {out_dir} but no longer generated")
            else:
                errors.append(f"{name} differs from a fresh regeneration")
    if not deterministic:
        errors.insert(0, "the generator is not deterministic: two runs differ")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=HERE,
        help="the directory holding liberty/ and reports/ (default: views/)",
    )
    add_record_arguments(
        ap,
        {
            "timing_record": "read this timing record instead of the one the coverage report cites",
            "pulse_record": "read this pulse record instead of the one the coverage report cites",
            "slew_record": "read this transition record instead of the one the coverage report cites",
            "d_zero_record": "read this arc_d_zero record instead of the one the coverage report cites",
            "cap_record": "read this pin-capacitance record instead of the one the coverage report cites",
            "pair_record": "read this CLK pair record instead of the one the coverage report cites",
        },
    )
    ap.add_argument(
        "--fresh",
        action="store_true",
        help="also regenerate (twice) and compare byte for byte",
    )
    a = ap.parse_args(argv)
    delivered = DeliveredFiles()
    selection = select_records(a.out_dir, delivered, **record_kwargs(a))
    errors, summary = validate_selected(a.out_dir, delivered, selection)
    if a.fresh:
        errors += check_fresh_selected(a.out_dir, delivered, selection)
    for error in errors:
        print(f"FAIL: {error}")
    if errors:
        print(f"FAIL: {len(errors)} Liberty view check(s) failed")
        return 1
    print(summary + ("; a regeneration is byte-identical" if a.fresh else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
