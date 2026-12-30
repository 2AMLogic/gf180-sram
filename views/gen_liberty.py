#!/usr/bin/env python3
"""Generate the Liberty timing views of the 256 x 32 1RW SRAM macro (issue #200).

    python3 views/gen_liberty.py [--out-dir DIR] [--timing-record PATH]
                                 [--pulse-record PATH] [--slew-record PATH]
                                 [--d-zero-record PATH]
                                 [--cap-record PATH] [--pair-record PATH]

writes, under ``DIR`` (default: this repository's ``views/``),
* ``liberty/sram_256x32__<corner>.lib`` -- one NLDM Liberty per shipped corner,
  named by the rule of ``spec/macro-interface-decision.md`` as
  ``liberty_corner.py`` states it (``<macro>__<process>_<temp>_<volt>``,
  e.g. ``sram_256x32__ff_n40C_2v97``);
* ``reports/sram_256x32.liberty-coverage.json`` -- every ratified corner as
  shipped or omitted with the record's own reason, the record row behind
  every number written, and for each shipped corner the tables it does not
  carry because their bracket was not measured there (``unmeasured``).

and removes a ``liberty/sram_256x32__*.lib`` it did not write this run, so a
corner that stops shipping never leaves a stale file behind. The output is
byte-deterministic: nothing in it depends on the time of day or on where the
checkout sits (``views/check_liberty.py --fresh`` regenerates and diffs).

Each ``--*-record`` flag selects the record its role is read from, and that
selected path is also the one the coverage report and every Liberty header
cite: relative to the repository root inside the checkout, absolute for a
scratch record outside it, so the checker follows the citations to the
records the generator actually read (issue #940).

## Why this reads the records and not the raw reports

Every number comes from the append-only evidence records: the timing record
``sim/macro-timing/records/20261207-161405-0f6deee1.md`` (issue #559), the
graded form of the ``klt sim`` reports, for the CLK-to-Q delays and the
setup / hold brackets; the transition record
``sim/macro-timing/records/20261221-161745-b8267667.md`` (issue #838) for the
``Q`` output transition times; and the CLK pulse-width sweep
``sim/min-clock-pulse/records/20261115-010427-185a422.md`` (issue #328) that
the timing record reuses, and from the record of the ``arc_d_zero`` deck
``sim/macro-timing/records/20261221-162319-8bb55827.md`` (issue #840: the
``D`` polarities the first two collections did not exercise). Re-grading the
raw reports is ``sim/macro-timing/timing.py``'s job, not a view generator's.
Each record is parsed defensively: a table whose shape is not the one relied
on, a corner that appears twice or not at all, a summary line that disagrees
with its own table, a pulse table that is not exactly the ratified matrix
(#585), a transition record whose circuit is not the timing record's, all fail
the run; nothing is dropped silently. The ``arc_d_zero`` record must also
state the DUT revision and reduced array of the timing record, so a bracket
measured on another circuit is never written beside the others. The header
names the bit-line load of the pulse widths (issue #1095) as the selected pulse
record states it (:func:`pulse_load`). Only when that record is, byte for byte,
the committed ``record_markdown.PULSE_RECORD`` (the 20 fF lumped stand-in) is
the same sweep at the layout-derived load --
``record_markdown.PULSE_RECORD_LAYOUT`` (issue #1010), whose ``Result`` rows
are that record's -- cited as a cross-check: not as their source, and not as
covering bit-line series resistance or the two minima applied together.

## The CLK widths are one pair, run together (issue #1104)

A timing tool reads a ``min_pulse_width`` group's two values as usable
together, and each per-phase minimum was swept with the other phase at 10 ns.
So the pair written is one recorded PASS with both phases applied
(:func:`choose_pair`): the corner's two minima where ``sim/clk-pattern``'s
record grades them PASS, else that record's 8 ns / 6 ns run where it passes,
else a point of the sweep at the layout-derived load. A pair the record grades
FAIL is never written. Only the clocks run are measured; that every wider
clock passes is what the attribute implies, not what was shown.

## Which corners ship

A corner ships only when every deck the #200 acceptance criteria need --
``clkq_c20`` and ``clkq_c100`` (clock-to-Q at the two measured ``Q`` loads),
the eight ``arc_*`` setup/hold decks and, since #838, the two transition decks
``clkq_slew_c20`` and ``clkq_slew_c100`` -- carries a *clean* PASS row for
it: a complete sweep whose bracket has no note, a CLK-to-Q row with every arc
timed and no glitch, a transition row with every edge paired and no ambiguous
or missing edge. Every other ratified corner is written to the coverage
report as omitted with the record's own text for each deck it lacks, so
nothing is back-filled.

The ``arc_d_zero`` deck is not one of those: it was measured after the views
first shipped, and a corner does not stop shipping for lacking it. A shipped
corner whose ``arc_d_zero`` row is a clean PASS carries that deck's two
tables beside ``arc_d``'s; any other shipped corner carries neither, and its
coverage entry lists both under ``unmeasured`` with the cells of its own row,
so a reader of the coverage report sees which brackets a file lacks and why.
The ``arc_d`` values are written from the timing record either way.

## Which end of a bracket is written

The record gives ``-0.40 < T_su <= -0.30 ns`` for a setup sweep and
``+0.30 < T_h <= +0.40 ns`` for a hold sweep. The closed end is the measured
pass bound and is the conservative choice for both: for setup the latest
arrival that passed (a larger ``T_su`` asks more of the input), for hold the
earliest departure that passed (a larger ``T_h`` asks more). The open end is
the first failing grid point and claims more than was measured. Clock-to-Q
is the last 50 % crossing delay, the slowest over every ``Q`` bit and timed
read (the record's own advice: take the last), at each measured load. A
``Q`` transition is the largest 10-90 % transition time, the slowest edge
over the same 32 bits and timed reads, at each measured load: the rule the
delay already uses (take the slowest), applied to the edge's own duration
rather than to its arrival -- the record pairs the 10 % and 90 % crossings
of one bit's own edge in one read, and the view takes the slowest of those
pairs. A per-phase minimum pulse width is the smallest swept width that
passed, which over-constrains the floor-limited corners and is marked as such
in the coverage report; the width written is that of the corner's pair above,
never smaller than the minimum.

## Table shape: what was measured, stated

One input slew (the bench's 0.1 ns linear ramp, 0 to 100 % of VDD, which is
0.08 ns at this library's 10-90 % thresholds) and two ``Q`` loads (20 and
100 fF per bit) were measured, so ``cell_rise`` / ``cell_fall`` /
``rise_transition`` / ``fall_transition`` are one-row, two-column tables and
every constraint is a scalar; the header says so. The transitions are
measured, not extrapolated: #838 collected every ``Q`` bit's 10 % and 90 %
crossing series on the CLK-to-Q deck's own circuit, stimulus and load, and
``rise_transition`` / ``fall_transition`` hold the record's own numbers at
10-90 % of VDD. Nothing else is extrapolated: no
``max_capacitance``, and no ``min_period``: the records support no minimum
period at any corner (issue #1027, ``spec/clock-pulse-bound-decision.md``,
"Clock period"), and no cycle time is ratified
(``spec/macro-interface-decision.md``).

## Input pin capacitance (issue #1014)

Every input pin and input bus carries ``rise_capacitance``,
``fall_capacitance`` and ``capacitance`` (the larger of the two), read from
the ``sim/pin-cap`` record: the simulated device load -- for a data pin with
``CLK`` low, where the pin also drives its flop's transparent latch node; for
``CLK`` the larger of its two input states -- plus the wire capacitance the
record extracted from the macro layout. A bus carries its largest bit.

## Which arcs, under which condition

Each ``timing()`` group carries the state the deck measured it under as its
``when``: ``A`` and ``CEN`` were measured separately in read mode (``GWEN``
high) and write mode (``GWEN`` low), ``D`` and ``WEN`` in write mode only,
``GWEN`` with ``CEN`` low. Only the transition a deck exercised gets a
constraint table -- ``CEN`` setup for its fall and hold for its rise, ``WEN``
setup for a fall and hold for a rise -- because the record lists the opposite
polarity as not exercised; a reader then reports no check for that polarity.
``D`` has two decks: ``arc_d`` gives setup for a rise and hold for a fall
(the edge captures 1), ``arc_d_zero`` setup for a fall and hold for a rise
(the edge captures 0), each table from its own deck's bracket. The records'
"Exercised patterns" rows are pinned here, so a deck that changes what it
exercises fails this generator instead of writing the wrong polarity.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import textwrap
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote_from_bytes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sim" / "lib"))
sys.path.insert(0, str(ROOT))

from corner_matrix import corners, corner_id, corner_ids  # noqa: E402
from design import check_macro_pins  # noqa: E402
from lef_syntax import LefError, parse_lef  # noqa: E402
from liberty_corner import (  # noqa: E402
    CornerTableError,
    corner_table,
    liberty_corner,
)
from record_markdown import (  # noqa: E402
    CLKQ_HEAD,
    EXERCISED_SECTION,
    PULSE_RECORD,
    PULSE_RECORD_LAYOUT,
    PULSE_REUSE_HEAD,
    PULSE_REUSE_SECTION,
    PULSE_SECTION,
    RecordError,
    SLEW_HEAD,
    pulse_result_rows,
    read_sections,
    table_rows,
)

MACRO = "sram_256x32"
# The records of reference (#939): every deck re-collected on the committed
# netlist in one campaign, each role in its own record as before -- the delay
# and setup/hold decks, the `Q` transition decks, `arc_d_zero` -- and the pulse
# record is the shared pin `record_markdown.PULSE_RECORD`, the same default the
# timing renderer reused its width table from.
TIMING_RECORD = "sim/macro-timing/records/20261222-123250-f385d44c.md"
SLEW_RECORD = "sim/macro-timing/records/20261222-143706-d6f81402.md"
INTERFACE_DECISION = "spec/macro-interface-decision.md"
LEF = "views/sram_256x32.lef"
LIB_SUBDIR = "liberty"
COVERAGE_REPORT = "reports/sram_256x32.liberty-coverage.json"
SCHEMA = "gf180-sram/liberty-coverage/2"
CLKQ_LOAD_PF = {"clkq_c20": "0.020", "clkq_c100": "0.100"}
# The transition decks (issue #838), in the delay decks' load order.
SLEW_DECKS = ("clkq_slew_c20", "clkq_slew_c100")
ARC_TITLE = {
    "arc_a_r": "A (read, GWEN=1)",
    "arc_a_w": "A (write, GWEN=0)",
    "arc_cen_r": "CEN (read)",
    "arc_cen_w": "CEN (write)",
    "arc_gwen_r": "GWEN (read)",
    "arc_gwen_w": "GWEN (write)",
    "arc_d": "D (write)",
    "arc_wen": "WEN (write, per-bit)",
}
TIMING_DECKS = tuple(CLKQ_LOAD_PF) + tuple(ARC_TITLE)
# The opposite data polarity of `arc_d` (issue #840): `D` setup of a falling
# input and `D` hold of a rising one. It keeps its own record, rendered from
# the same campaign's `arc_d_zero` report (#939), and is read from its own
# role (`--d-zero-record`). A corner ships without it; where its row is a
# clean PASS its two brackets are written beside `arc_d`'s, and where it is
# not the corner's coverage entry lists both tables as unmeasured with the
# row's own cells.
D_ZERO_RECORD = "sim/macro-timing/records/20261222-123920-f385d44c.md"
D_ZERO_DECK = "arc_d_zero"
# The CLK high / low pairs applied together at the layout-derived load (#1104).
PAIR_RECORD = "sim/clk-pattern/records/20261226-022308-4771ff4c.md"
PAIR_HEAD = [
    "Corner",
    "stated pair (high, low)",
    "variant",
    "verdict",
    "shortest `wl_en` (ns)",
    "`CLK` rise to `wl_en` rise (ns)",
]
# The one pair that record ran at every corner, and its per-variant row.
COMMON_PAIR = (8, 6)
COMMON_VARIANT = "`h08_l06_blload`"
HELD_NS = 10  # the other phase of each of the sweep's two 1-D sweeps
# Input pin capacitance (issue #1014): its own record and role.
CAP_RECORD = "sim/pin-cap/records/20261228-034142-6c814211.md"
CAP_PINS = ("A", "CEN", "GWEN", "D", "WEN")  # the data pins, the record's column order
CAP_LOW_SECTION = "Device load, CLK low (master latch transparent) (fF)"
CAP_CLK_SECTION = "Device load of `CLK` (fF)"
CAP_WIRE_SECTION = "Wire capacitance, from the macro layout (fF, nominal extraction, the same at every corner)"
CAP_SPREAD_SECTION = "Bit spread"
CAP_MAX_SPREAD_PCT = Decimal("1")  # a bus carries its largest bit
CAP_LOW_HEAD = ["Corner"] + [f"{p} {e}" for p in CAP_PINS for e in ("rise", "fall")]
CAP_CLK_HEAD = ["Corner", "rise, inputs 0", "fall, inputs 0", "rise, inputs 1", "fall, inputs 1"]
CAP_WIRE_HEAD = ["Pin", "bits", "smallest", "largest"]
D_ZERO_TITLE = "D (write, capturing 0)"
D_ZERO_EXERCISED = {
    "`D` (write, capturing 0)": (
        "setup: `D[i]` falls `1 -> 0`",
        "hold: `D[i]` rises `0 -> 1`",
        "a captured bit reads back 0",
    ),
}
SUMMARY_SECTION = "Decks and collection"
CONDITIONS_SECTION = (
    "Characterization conditions (what every number below is measured under)"
)
EXERCISED = {
    "`A` (read, write)": (
        "the whole address moves `0xA7 <-> 0x3C` as a group",
        "the whole address moves `0xA7 <-> 0x3C` as a group",
    ),
    "`CEN`, `GWEN`": (
        "`CEN` falls, `GWEN` read rises / write falls",
        "hold: leaves it",
    ),
    "`D` (write)": ("setup: `D[i]` rises `0 -> 1`", "hold: `D[i]` falls `1 -> 0`"),
    "`WEN` (write)": (
        "setup: `WEN[i]` falls `1 -> 0`",
        "hold: `WEN[i]` rises `0 -> 1`",
    ),
}
CONDITIONS = (
    "`CLK` 10 ns high / 10 ns low (the ratified operating point of `sim/macro-smoke`)",
    "0.1 ns linear ramps (0 to 100 %, about 0.08 ns 10-90 %) on `CLK` and on every input",
)
# The transition record must state the levels and the same-bit pairing.
# The second wording is retained for the append-only #838 record, whose
# falling values were always computed in reverse threshold order.
SLEW_THRESHOLDS = "10 %, 50 % and 90 % of each corner's own VDD"
SLEW_PAIRINGS = (
    "the elapsed time between one bit's own 10 % and 90 % crossings (t90 - t10 for a rise, t10 - t90 for a fall)",
    "the 90 % crossing of one bit's own edge minus that edge's 10 % crossing",
)
CONSTRAINT_ARCS = (
    (
        "A",
        "setup_rising",
        "!CEN & GWEN",
        (
            ("rise_constraint", "arc_a_r", "setup"),
            ("fall_constraint", "arc_a_r", "setup"),
        ),
    ),
    (
        "A",
        "hold_rising",
        "!CEN & GWEN",
        (
            ("rise_constraint", "arc_a_r", "hold"),
            ("fall_constraint", "arc_a_r", "hold"),
        ),
    ),
    (
        "A",
        "setup_rising",
        "!CEN & !GWEN",
        (
            ("rise_constraint", "arc_a_w", "setup"),
            ("fall_constraint", "arc_a_w", "setup"),
        ),
    ),
    (
        "A",
        "hold_rising",
        "!CEN & !GWEN",
        (
            ("rise_constraint", "arc_a_w", "hold"),
            ("fall_constraint", "arc_a_w", "hold"),
        ),
    ),
    ("CEN", "setup_rising", "GWEN", (("fall_constraint", "arc_cen_r", "setup"),)),
    ("CEN", "hold_rising", "GWEN", (("rise_constraint", "arc_cen_r", "hold"),)),
    ("CEN", "setup_rising", "!GWEN", (("fall_constraint", "arc_cen_w", "setup"),)),
    ("CEN", "hold_rising", "!GWEN", (("rise_constraint", "arc_cen_w", "hold"),)),
    (
        "GWEN",
        "setup_rising",
        "!CEN",
        (
            ("rise_constraint", "arc_gwen_r", "setup"),
            ("fall_constraint", "arc_gwen_w", "setup"),
        ),
    ),
    (
        "GWEN",
        "hold_rising",
        "!CEN",
        (
            ("fall_constraint", "arc_gwen_r", "hold"),
            ("rise_constraint", "arc_gwen_w", "hold"),
        ),
    ),
    (
        "D",
        "setup_rising",
        "!CEN & !GWEN",
        (
            ("rise_constraint", "arc_d", "setup"),
            ("fall_constraint", D_ZERO_DECK, "setup"),
        ),
    ),
    (
        "D",
        "hold_rising",
        "!CEN & !GWEN",
        (
            ("fall_constraint", "arc_d", "hold"),
            ("rise_constraint", D_ZERO_DECK, "hold"),
        ),
    ),
    ("WEN", "setup_rising", "!CEN & !GWEN", (("fall_constraint", "arc_wen", "setup"),)),
    ("WEN", "hold_rising", "!CEN & !GWEN", (("rise_constraint", "arc_wen", "hold"),)),
)
SIGNAL_PINS = ("A", "CEN", "GWEN", "CLK", "D", "WEN", "Q")
CLKQ_WHEN = "!CEN & GWEN"
INPUT_SLEW_NS = "0.080"


def interface_mapping(path: Path) -> dict[str, dict]:
    """The decision record's corner table by sim/ corner id: the one read,
    :func:`liberty_corner.corner_table`, whose failure is this generator's
    ``RecordError``."""
    try:
        return corner_table(path)
    except CornerTableError as exc:
        raise RecordError(str(exc)) from exc


def lef_area(path: Path) -> str:
    """``W x H`` of the ``MACRO sram_256x32`` ``SIZE`` in the macro LEF, in
    um^2, as Liberty's ``area``: a projection of :func:`lef_syntax.parse_lef`,
    the one reader of the delivered LEF, which the two LEF checks read
    through as well (issues #875, #901). A formatting change the reader
    accepts therefore reaches every Liberty view the way it reaches the
    checks. ``Decimal`` numbers keep the text the file wrote, so the area is
    the exact product to four places; ``skip_obs`` leaves the obstructions
    unread, none of which an area reads. Raises ``RecordError`` for a LEF the
    reader refuses, a file without one ``MACRO sram_256x32`` or a ``MACRO``
    without a ``SIZE``."""
    try:
        macros = parse_lef(path.read_text(), number=Decimal, skip_obs=True)
    except LefError as exc:
        raise RecordError(f"{path}: {exc}") from exc
    named = [macro for macro in macros if macro["name"] == MACRO]
    if len(named) != 1:
        raise RecordError(f"{path}: expected one MACRO {MACRO} in the LEF, found {len(named)}")
    if named[0]["size"] is None:
        raise RecordError(f"{path}: MACRO {MACRO} has no SIZE")
    width, height = named[0]["size"]
    return f"{width * height:.4f}"


def pin_widths() -> dict[str, int]:
    """``{bus: bit width}`` in the #198 order, from the single owner of the pin
    list (``design/check_macro_pins.py``), the list the LEF is checked against."""
    expected = check_macro_pins.expected()
    names = list(dict.fromkeys(name.split("[")[0] for name in expected))
    if names != list(SIGNAL_PINS) + ["VDD", "VSS"]:
        raise RecordError(
            f"design/check_macro_pins.py: the pin list is no longer {', '.join(SIGNAL_PINS)}, VDD, VSS: {names}"
        )
    widths = {}
    for name in expected:
        m = re.fullmatch(r"(\w+)\[(\d+)\]", name)
        if m:
            widths[m.group(1)] = max(widths.get(m.group(1), 0), int(m.group(2)) + 1)
    return widths


def index_rows(
    rows: list[list[str]], head: list[str], label: str
) -> dict[str, list[str]]:
    """{corner id: cells} of a per-corner table with header `head`; a corner
    twice, a corner that is not ratified, or a missing corner is an error. The
    ratified ids are built once per table and reused for every row's
    membership check and for the missing-row report, in matrix order (#603)."""
    if rows[0] != head:
        raise RecordError(f"{label}: header is {rows[0]}, expected {head}")
    ratified = corner_ids()
    out: dict[str, list[str]] = {}
    for row in rows[1:]:
        m = re.fullmatch(r"`([\w.-]+)`", row[0])
        if not m or m.group(1) not in ratified:
            raise RecordError(
                f"{label}: corner cell is not a ratified corner id: {row[0]!r}"
            )
        if m.group(1) in out:
            raise RecordError(f"{label}: corner {m.group(1)} appears twice")
        out[m.group(1)] = row
    missing = [c for c in ratified if c not in out]
    if missing:
        raise RecordError(f"{label}: no row for {', '.join(missing)}")
    return out


_SUMMARY_STATUS = re.compile(r"^pass (\d+)(?:, fail (\d+))?(?:, not collected (\d+))?$")


def parse_summary(section: str) -> dict[str, dict]:
    """The "Decks and collection" table as {deck: measured/total/pass/status}."""
    out: dict[str, dict] = {}
    for row in table_rows(section, SUMMARY_SECTION)[1:]:
        deck = row[0].strip("`")
        ratio = [i for i, c in enumerate(row) if re.fullmatch(r"\d+ / \d+", c)]
        status = (
            next(
                (
                    c
                    for c in row[ratio[-1] :]
                    if c.startswith("pass ") or c == "not run"
                ),
                None,
            )
            if ratio
            else None
        )
        if status is None:
            raise RecordError(
                f"{SUMMARY_SECTION}: cannot read the row of {deck}: {row}"
            )
        measured, total = map(int, row[ratio[-1]].split(" / "))
        m = _SUMMARY_STATUS.match(status)
        out[deck] = {
            "measured": measured,
            "total": total,
            "pass": int(m.group(1)) if m else 0,
            "status": status,
        }
    return out


def has_values(cell: str) -> bool:
    """Whether a row's status cell (``words`` for a clkq deck, ``sweep`` for an
    arc deck) carries a measurement rather than the grader's not-collected or
    duplicate placeholders."""
    return not cell.startswith(("not collected", "duplicate corner"))


def check_collection_counts(
    summary: dict[str, dict],
    deck: str,
    rows: dict[str, list[str]],
    *,
    passed: int | None = None,
    label: str = SUMMARY_SECTION,
) -> None:
    """Check a deck's total and measured rows, and its pass count when supplied."""
    entry = summary.get(deck)
    total = len(rows)
    measured = sum(has_values(row[1]) for row in rows.values())
    if (
        entry is None
        or entry["total"] != total
        or entry["measured"] != measured
        or (passed is not None and entry["pass"] != passed)
    ):
        passing = "" if passed is None else f", {passed} passing"
        raise RecordError(
            f"{label}: {deck} reads {entry}; its table has {total} rows, "
            f"{measured} with values{passing}"
        )


_CROSSING = re.compile(
    r"^(?P<f_lo>\d+\.\d+)\.\.(?P<f_hi>\d+\.\d+)(?: / (?P<l_lo>\d+\.\d+)\.\.(?P<l_hi>\d+\.\d+))?$"
)
_SLEW_SPAN = re.compile(r"(\d+\.\d+)\.\.(\d+\.\d+)")
_BRACKET = re.compile(
    r"^(?P<open>[+-]?\d+\.\d{2}) < T_(?P<kind>su|h) <= (?P<closed>[+-]?\d+\.\d{2}) ns(?: \[(?P<note>[^\]]*)\])?$"
)


def edge_result(
    row: list[str],
    head: list[str],
    reasons: list[str],
    endpoint: Callable[[str], str | None],
) -> dict:
    """A row's rise and fall cells (columns 2 and 3) as {rise, fall} (each {ns,
    record}), `ns` being what `endpoint` picks out of the cell, or {reasons}.
    An edge is only reported, the first unreadable one, when nothing earlier
    in the row already failed."""
    parsed = {}
    for edge, col in (("rise", 2), ("fall", 3)):
        text = row[col]
        ns = endpoint(text)
        if ns is not None:
            parsed[edge] = {"ns": f"{Decimal(ns):.3f}", "record": text}
        elif not reasons:
            reasons.append(f"{head[col]} {text}")
    return {"reasons": reasons} if reasons else parsed


def clkq_result(row: list[str]) -> dict:
    """One CLK-to-Q row as {rise, fall, multi} (each {ns, record}) or {reasons}:
    the row's own cells, each behind its column title, that keep it from being
    a clean PASS."""
    _, words, _, _, arcs, multi, glitch, missing, unmeasured, verdict = row
    reasons = []
    if verdict != "PASS":
        reasons.append(f"verdict {verdict}")
    if not words.startswith("PASS ("):
        reasons.append(f"words {words}")
    for title, value in (
        ("glitch arcs", glitch),
        ("missing arcs", missing),
        ("unmeasured arcs", unmeasured),
    ):
        if value != "0":
            reasons.append(f"{title} {value}")
    if not re.fullmatch(r"(\d+)/\1", arcs):
        reasons.append(f"arcs timed {arcs}")

    def endpoint(text: str) -> str | None:
        m = _CROSSING.match(text)
        return (m.group("l_hi") or m.group("f_hi")) if m else None

    result = edge_result(row, CLKQ_HEAD, reasons, endpoint)
    return result if "reasons" in result else {**result, "multi": int(multi)}


def slew_result(row: list[str]) -> dict:
    """One transition row as {rise, fall} (each {ns, record}) or {reasons}:
    the row's own cells, each behind its column title, that keep it from
    being a clean PASS. The `ns` written is the span's maximum, the slowest
    paired edge."""
    _, words, _, _, _, _, paired, ambiguous, missing, unmeasured, verdict = row
    reasons = []
    if verdict != "PASS":
        reasons.append(f"verdict {verdict}")
    if not words.startswith("PASS ("):
        reasons.append(f"words {words}")
    if paired != "160/160":  # Five timed reads of all 32 Q bits.
        reasons.append(f"edges paired {paired}")
    for title, value in (
        ("ambiguous edges", ambiguous),
        ("missing crossings", missing),
        ("unmeasured edges", unmeasured),
    ):
        if value != "0":
            reasons.append(f"{title} {value}")

    def endpoint(text: str) -> str | None:
        m = _SLEW_SPAN.fullmatch(text)
        return m.group(2) if m and Decimal(m.group(1)) <= Decimal(m.group(2)) else None

    return edge_result(row, SLEW_HEAD, reasons, endpoint)


def arc_title(deck: str) -> str:
    """The title a deck's two bracket columns carry in its record."""
    return D_ZERO_TITLE if deck == D_ZERO_DECK else ARC_TITLE[deck]


def arc_head(deck: str) -> list[str]:
    """The header of a setup/hold deck's per-corner table."""
    return ["Corner", "sweep", f"{arc_title(deck)}: T_su", f"{arc_title(deck)}: T_h"]


def bracket_cells(row: list[str], deck: str) -> tuple[list[str], dict[str, dict]]:
    """`([], {setup: {ns, record}, hold: {...}})` for a clean PASS row -- a
    complete sweep with two clean brackets -- else the row's own cells, each
    behind its column title, that keep it from being one."""
    _, sweep, su, hold = row
    if sweep != "complete":
        return [f"sweep {sweep}"], {}
    reasons, values = [], {}
    for kind, text in (("setup", su), ("hold", hold)):
        title = f"{arc_title(deck)}: T_{'su' if kind == 'setup' else 'h'}"
        m = _BRACKET.match(text)
        if (
            not m
            or m.group("kind") != ("su" if kind == "setup" else "h")
            or m.group("note")
        ):
            reasons.append(f"{title} {text}")
            continue
        if not Decimal(m.group("open")) < Decimal(m.group("closed")):
            raise RecordError(f"{deck} row {row[0]}: bracket is empty: {text}")
        values[kind] = {"ns": f"{Decimal(m.group('closed')):.2f}", "record": text}
    return reasons, values


def check_exercised(section: str, expected: dict[str, tuple] | None = None) -> None:
    """The record must still state the transitions the arc table assumes:
    exactly the rows of `expected` (the #559 record's four when none is
    given), each stating its pinned text."""
    expected = EXERCISED if expected is None else expected
    rows = table_rows(section, EXERCISED_SECTION)
    if rows[0] != ["Arc", "Exercised transition", "Not exercised (no measurement)"]:
        raise RecordError(f"{EXERCISED_SECTION}: header is {rows[0]}")
    seen = set()
    for arc, exercised, _not in rows[1:]:
        if arc not in expected:
            raise RecordError(f"{EXERCISED_SECTION}: unknown arc row {arc!r}")
        for text in expected[arc]:
            if text not in exercised:
                raise RecordError(
                    f"{EXERCISED_SECTION}: {arc} no longer states {text!r}: {exercised}"
                )
        seen.add(arc)
    if seen != set(expected):
        raise RecordError(
            f"{EXERCISED_SECTION}: rows for {', '.join(sorted(set(expected) - seen))} are missing"
        )


def check_conditions(section: str) -> None:
    stimulus = re.search(r"^- \*\*Stimulus\*\*: (.*)$", section, re.MULTILINE)
    clauses = stimulus.group(1).split("; ") if stimulus else []
    for index, text in enumerate(CONDITIONS):
        if index >= len(clauses) or clauses[index] != text:
            raise RecordError(f"{CONDITIONS_SECTION}: no longer states {text!r}")


def citation(record: Path) -> str:
    """How a record is named in the coverage report, the Liberty header and
    every diagnostic: relative to the repository root when it sits inside the
    checkout, so the committed views are portable, and by its absolute path
    when it is a scratch record outside it, so the checker can still follow
    it (issue #940)."""
    record = record.resolve()
    return str(record.relative_to(ROOT) if record.is_relative_to(ROOT) else record)


def resolve_records(
    timing: Path,
    pulse: Path,
    slew: Path,
    d_zero: Path | None,
    cap: Path | None = None,
    pair: Path | None = None,
) -> dict[str, Path]:
    """``{role: path}`` of the six characterization records a run reads, in
    the coverage report's order: the selected path of each -- the committed
    `arc_d_zero` record when none is given -- resolved once. Every record is
    read from the path here and cited by it (:func:`citation`), so no output
    names a record the run did not read (issue #940)."""
    return {
        "timing_record": timing.resolve(),
        "slew_record": slew.resolve(),
        "pulse_record": pulse.resolve(),
        "d_zero_record": (ROOT / D_ZERO_RECORD if d_zero is None else d_zero).resolve(),
        "cap_record": (ROOT / CAP_RECORD if cap is None else cap).resolve(),
        "pair_record": (ROOT / PAIR_RECORD if pair is None else pair).resolve(),
    }


_PULSE_CORNER = re.compile(
    r"^`(?P<process>\w+)/(?P<volt>\d+\.\d{3})V/(?P<temp>-?\d+)C`$"
)
_PULSE_MIN = re.compile(r"^(\d+) ns( \(grid floor\))?$")
_PULSE_MAP = re.compile(r"^(?:\d+:[PF] )*\d+:[PF]$")


def parse_pulse(path: Path, text: str | None = None) -> dict[str, dict]:
    """The pulse sweep's per-corner minimum CLK high/low widths, joined to the
    ratified matrix by numeric axes at millivolt precision (#585): the rows
    must be exactly the matrix, each once, each map monotonic and consistent
    with its stated minimum and floor marker. The matrix is materialized once
    per table as ``(process, temp, millivolts) -> corner id`` in matrix order,
    which resolves every row and orders the missing-row report (#603). The
    rows are the record's ``Result`` table under its pulse header
    (:func:`record_markdown.pulse_result_rows`), the ones the timing
    renderer's reuse table is held to. `text`, when given, is the record as
    already loaded, and `path` only names it."""
    label = citation(path)
    out: dict[str, dict] = {}
    corner_of = {
        (p, t, int(Decimal(v) * 1000)): corner_id(p, t, v) for p, t, v in corners()
    }
    for row in pulse_result_rows(path, label, text):
        where = f"{label}: {row[0]}"
        m = _PULSE_CORNER.match(row[0])
        if not m:
            raise RecordError(f"{where}: corner cell is not <process>/<volts>V/<temp>C")
        millivolt = int(Decimal(m.group("volt")) * 1000)
        cid = corner_of.get((m.group("process"), m.group("temp"), millivolt))
        if cid is None:
            raise RecordError(f"{where}: not on the ratified matrix")
        if cid in out:
            raise RecordError(f"{where}: duplicate pulse row")
        entry = {"record_corner": row[0].strip("`")}
        for axis, text, map_text in (
            ("high", row[1], row[2].strip("`")),
            ("low", row[3], row[4].strip("`")),
        ):
            mm = _PULSE_MIN.match(text)
            if not mm or not _PULSE_MAP.match(map_text):
                raise RecordError(
                    f"{where}: cannot read the {axis} width: {text!r} / {map_text!r}"
                )
            width = int(mm.group(1))
            verdicts = {
                int(w): s for w, s in (point.split(":") for point in map_text.split())
            }
            if width not in verdicts or any(
                (s == "P") != (w >= width) for w, s in verdicts.items()
            ):
                raise RecordError(
                    f"{where}: {axis} width {text!r} does not follow from its map {map_text!r}"
                )
            at_floor = mm.group(2) is not None
            if at_floor != (width == min(verdicts)):
                raise RecordError(
                    f"{where}: {axis} width {text!r} misstates the grid floor"
                )
            entry[axis] = {
                "ns": f"{Decimal(width):.2f}",
                "record": text,
                "map": map_text,
                "grid_floor": at_floor,
            }
        out[cid] = entry
    missing = [c for c in corner_of.values() if c not in out]
    if missing:
        raise RecordError(f"{label}: no pulse row for {', '.join(missing)}")
    return out


def parse_pairs(path: Path) -> dict[str, dict]:
    """``{corner id: {"stated": (high, low), "passed": bool, "common_passed":
    bool}}`` of the applied-together record: its per-corner table, plus the
    verdict of :data:`COMMON_PAIR` at every corner, which follows from the
    per-variant table only when that variant ran all corners and every one of
    its failures is a row of the per-corner table. Anything else fails."""
    label = citation(path)
    sections = read_sections(path.read_text(), path.name)
    if PULSE_SECTION not in sections:
        raise RecordError(f"{label}: no {PULSE_SECTION!r} section")
    section = sections[PULSE_SECTION]
    where = f"{label}: {PULSE_SECTION}"
    rows = table_rows(section, where)
    if rows[0] != PAIR_HEAD:
        raise RecordError(f"{where}: header is {rows[0]}, expected {PAIR_HEAD}")
    corner_of = {
        (p, t, int(Decimal(v) * 1000)): corner_id(p, t, v) for p, t, v in corners()
    }
    out: dict[str, dict] = {}
    common_fails = set()
    for row in rows[1:]:
        m = _PULSE_CORNER.match(row[0])
        stated = re.match(r"^(\d+) / (\d+) ns$", row[1])
        cid = m and corner_of.get(
            (m.group("process"), m.group("temp"), int(Decimal(m.group("volt")) * 1000))
        )
        if not cid or cid in out or not stated or row[3] not in ("**PASS**", "**FAIL**"):
            raise RecordError(f"{where}: cannot read the row {row}")
        pair = (int(stated.group(1)), int(stated.group(2)))
        passed = row[3] == "**PASS**"
        if pair == COMMON_PAIR and row[2] != COMMON_VARIANT:
            raise RecordError(
                f"{where}: a {COMMON_PAIR} row is not from {COMMON_VARIANT}: {row}"
            )
        out[cid] = {"stated": pair, "passed": passed}
        if pair == COMMON_PAIR and not passed:
            common_fails.add(cid)
    missing = [c for c in corner_of.values() if c not in out]
    if missing:
        raise RecordError(f"{where}: no pair row for {', '.join(missing)}")
    totals = [
        [c.strip() for c in line.strip()[1:-1].split("|")]
        for line in section.splitlines()
        if line.startswith(f"| {COMMON_VARIANT} |")
    ]
    n = len(out)
    want = [str(n), str(n - len(common_fails)), str(len(common_fails)), "0"]
    if len(totals) != 1 or totals[0][2:6] != want:
        raise RecordError(
            f"{where}: the {COMMON_VARIANT} row does not show which corners pass {COMMON_PAIR}"
        )
    for cid, entry in out.items():
        entry["common_passed"] = cid not in common_fails
    return out


def choose_pair(cid: str, pulse: dict, layout: dict, pairs: dict) -> dict:
    """The ``CLK`` (high, low) pair written for one corner (issue #1104), as
    ``{"basis", "high", "low"}``: one recorded PASS with both phases applied,
    neither width under the corner's per-phase minimum. In order: the two
    minima (`stated_pair`); :data:`COMMON_PAIR` (`common_pair`); the shortest
    point of the two sweeps, one phase held at :data:`HELD_NS`, that both the
    selected `pulse` row and the `layout`-load row pass (`sweep_point`)."""
    high, low = (int(Decimal(pulse[a]["ns"])) for a in ("high", "low"))
    row = pairs[cid]
    failed = set() if row["passed"] else {row["stated"]}
    if not row["common_passed"]:
        failed.add(COMMON_PAIR)

    def stated(basis: str, pair: tuple[int, int]) -> dict:
        return {"basis": basis, "high": f"{pair[0]:.2f}", "low": f"{pair[1]:.2f}"}

    if row["passed"] and row["stated"] == (high, low):
        return stated("stated_pair", (high, low))
    if row["common_passed"] and COMMON_PAIR[0] >= high and COMMON_PAIR[1] >= low:
        return stated("common_pair", COMMON_PAIR)

    def passes(axis: str, width: int) -> bool:
        return all(f"{width}:P" in r[axis]["map"].split() for r in (pulse, layout))

    points = [
        pair
        for pair, axis, width in (
            ((HELD_NS, low), "low", low),
            ((high, HELD_NS), "high", high),
        )
        if pair[0] >= high and pair[1] >= low and pair not in failed and passes(axis, width)
    ]
    if not points:
        raise RecordError(f"{cid}: no CLK pair recorded as passing applied together")
    return stated("sweep_point", min(points, key=sum))


# How a pulse record states the bit-line load it was swept at, in its own
# reduced-array bullet, and how the header names that load.
_PULSE_LOADS = (
    ("every bit line carries a 20 fF lumped stand-in", "the 20 fF lumped stand-in per bit line"),
    (
        "every bit line carries the layout-derived **lumped** load",
        "the layout-derived lumped load per bit line",
    ),
)


def pulse_load(path: Path, data: bytes) -> tuple[str, bool]:
    """``(load, cross_checked)`` of the selected pulse record (issue #1095),
    from `data`, the bytes its rows were read from (`path`, resolved, names
    it and is not opened again):
    the bit-line load its own text states, and whether the layout-load
    cross-check :data:`record_markdown.PULSE_RECORD_LAYOUT` applies to it.
    That comparison was made against :data:`record_markdown.PULSE_RECORD`
    only, so it applies to that record's bytes, under any name, and to no
    other. A record stating neither load, or both, fails the run."""
    text = data.decode()
    loads = [load for statement, load in _PULSE_LOADS if statement in text]
    if len(loads) != 1:
        raise RecordError(f"{citation(path)}: does not state exactly one known bit-line load")
    canonical = (ROOT / PULSE_RECORD).resolve()
    return loads[0], path == canonical or data == canonical.read_bytes()


def parse_pulse_reuse(section: str) -> dict[str, tuple[str, str, str, str]]:
    """The timing record's reused pulse table as {corner id: (high, high map, low, low map)}."""
    rows = table_rows(section, PULSE_REUSE_SECTION)
    return {
        cid: (r[1], r[2].strip("`"), r[3], r[4].strip("`"))
        for cid, r in index_rows(rows, PULSE_REUSE_HEAD, PULSE_REUSE_SECTION).items()
    }


_DECK_SECTION = re.compile(r"^`(clkq_(?:slew_)?c\d+|arc_\w+)`(?: -- Q load (\d+) fF per bit)?$")
_NETLIST = re.compile(r"DUT `(design/netlist/\S+)` at `([0-9a-f]+)`")
_CIRCUIT = re.compile(
    r"^- \*\*Circuit\*\*: the macro top netlist, periphery unmodified; "
    r"reduced array -- (rows \d+, \d+ and \d+ populated) "
    r"\((\d+) `bitcell_6t` each, [^\n]*?\), "
    r"a (\d+ fF) lumped stand-in per bit line for the other (\d+) rows, no wire RC\.",
    re.MULTILINE,
)


def record_provenance(text: str, sections: dict[str, str], label: str) -> dict:
    """``{dut, circuit}`` as a timing record states them: the DUT netlist with
    the revision it was taken at, and the reduced-array circuit line."""
    netlist, circuit = (
        _NETLIST.search(text),
        _CIRCUIT.search(sections[CONDITIONS_SECTION]),
    )
    if not netlist or not circuit:
        raise RecordError(
            f"{label}: the netlist provenance or the reduced-array circuit line "
            "stating no wire RC is not in the shape relied on"
        )
    return {
        "dut": f"{netlist.group(1)} at {netlist.group(2)}",
        "circuit": (
            f"{circuit.group(1)} ({circuit.group(2)} bitcell_6t each), a {circuit.group(3)} "
            f"stand-in per bit line for the other {circuit.group(4)} rows, no wire RC"
        ),
    }


def deck_tables(
    sections: dict[str, str], name: str, decks: tuple
) -> dict[str, dict[str, list[str]]]:
    """``{deck: {corner id: cells}}`` of every deck in `decks` that a
    record's `sections` hold: the deck's first table, indexed by ratified
    corner under the column titles its kind is read with -- ``CLKQ_HEAD`` for
    a CLK-to-Q delay deck, ``SLEW_HEAD`` for a transition deck,
    :func:`arc_head` for a setup/hold deck. A section of any other deck, such
    as the other kind's tables a source may also carry, is not read. Two
    sections naming one selected deck, and a CLK-to-Q heading of either
    family whose stated ``Q load`` is not the load its deck name ends in,
    fail the run; `name` prefixes each diagnostic. Which decks a source is
    asked for, and how its collection is graded, stay with the caller."""
    tables = {}
    for heading, body in sections.items():
        m = _DECK_SECTION.match(heading)
        if not m or m.group(1) not in decks:
            continue
        deck = m.group(1)
        if deck in tables:
            raise RecordError(f"{name}: deck {deck} has two sections")
        if deck in CLKQ_LOAD_PF or deck in SLEW_DECKS:
            if m.group(2) != deck.rsplit("_c", 1)[1]:
                raise RecordError(
                    f"{name}: section {heading!r} disagrees with its deck name"
                )
        head = (
            CLKQ_HEAD
            if deck in CLKQ_LOAD_PF
            else SLEW_HEAD
            if deck in SLEW_DECKS
            else arc_head(deck)
        )
        tables[deck] = index_rows(
            table_rows(body, f"{name}: {deck}"), head, f"{name}: {deck}"
        )
    return tables


def missing_decks(
    decks: tuple[str, ...], tables: dict, summary: dict[str, dict]
) -> dict[str, str]:
    """Explain each requested deck with no table, in deck order."""
    return {
        deck: f"no `{deck}` table in the record ({summary[deck]['status']})"
        if deck in summary
        else f"`{deck}` is not in the record"
        for deck in decks
        if deck not in tables
    }


def collect_d_zero(record: Path, provenance: dict) -> tuple[dict, dict]:
    """``(values, unmeasured)`` of the `arc_d_zero` record over the ratified
    matrix: `values[cid]` holds the two brackets of a corner whose row is a
    clean PASS, `unmeasured[cid]` the row's own cells for any other corner.

    Read as defensively as the #559 record: the summary line must count the
    corners the table has values for, the conditions and the exercised
    transitions must be the ones the arc table assumes, every ratified corner
    must have exactly one row, and the record must state the DUT and reduced
    array of `provenance` (the #559 record's) -- a bracket measured on
    another circuit is refused, not written beside the others. A row that is
    measured but not a clean PASS (an open or incomplete sweep, a sentinel
    bracket) is a corner without the two tables, never a refused record:
    the views it ships with predate this deck."""
    text = record.read_text()
    sections = read_sections(text, record.name)
    for name in (SUMMARY_SECTION, CONDITIONS_SECTION, EXERCISED_SECTION):
        if name not in sections:
            raise RecordError(f"{record.name}: no {name!r} section")
    summary = parse_summary(sections[SUMMARY_SECTION])
    check_conditions(sections[CONDITIONS_SECTION])
    check_exercised(sections[EXERCISED_SECTION], D_ZERO_EXERCISED)
    stated = record_provenance(text, sections, record.name)
    if stated != provenance:
        raise RecordError(
            f"{record.name}: measured on {stated}, not on the timing record's {provenance}"
        )
    heading = f"`{D_ZERO_DECK}`"
    if heading not in sections:
        raise RecordError(f"{record.name}: no {heading} section")
    label = f"{record.name}: {D_ZERO_DECK}"
    rows = index_rows(table_rows(sections[heading], label), arc_head(D_ZERO_DECK), label)
    check_collection_counts(
        summary, D_ZERO_DECK, rows, label=f"{record.name}: {SUMMARY_SECTION}"
    )
    values, unmeasured = {}, {}
    for cid, row in rows.items():
        reasons, cells = bracket_cells(row, D_ZERO_DECK)
        if reasons:
            unmeasured[cid] = " | ".join(reasons)
        else:
            values[cid] = cells
    return values, unmeasured


def collect_capacitance(record: Path) -> dict[str, list[dict]]:
    """``{corner id: entries}`` of the pin-capacitance record over the ratified
    matrix, one entry per input pin or bus: the device load and wire
    capacitance it was summed from (fF) and the three values written (pF)."""
    sections = read_sections(record.read_text(), record.name)

    def rows(name: str, head: list[str]) -> list[list[str]]:
        if name not in sections:
            raise RecordError(f"{record.name}: no {name!r} section")
        out = table_rows(sections[name], f"{record.name}: {name}")
        if out[0] != head:
            raise RecordError(f"{record.name}: {name}: header is {out[0]}, expected {head}")
        return out

    def femtofarads(cell: str) -> Decimal:
        if not re.fullmatch(r"\d+\.\d+", cell) or not Decimal(cell) > 0:
            raise RecordError(f"{record.name}: not a capacitance: {cell!r}")
        return Decimal(cell)

    spread = re.search(
        r"over the bits of any bus, window and corner: (\d+\.\d+)%",
        sections.get(CAP_SPREAD_SECTION, ""),
    )
    if not spread or Decimal(spread[1]) > CAP_MAX_SPREAD_PCT:
        raise RecordError(
            f"{record.name}: the bit spread is not stated or exceeds {CAP_MAX_SPREAD_PCT} %, "
            "so a bus's largest bit is not a usable bound"
        )
    wire = {r[0].strip("`"): femtofarads(r[3]) for r in rows(CAP_WIRE_SECTION, CAP_WIRE_HEAD)[1:]}
    if set(wire) != {*CAP_PINS, "CLK"}:
        raise RecordError(f"{record.name}: wire capacitance rows are {sorted(wire)}")
    low, clk = (
        index_rows(rows(name, head), head, f"{record.name}: {name}")
        for name, head in ((CAP_LOW_SECTION, CAP_LOW_HEAD), (CAP_CLK_SECTION, CAP_CLK_HEAD))
    )
    out = {}
    for cid in corner_ids():
        load = {
            pin: (femtofarads(low[cid][1 + 2 * i]), femtofarads(low[cid][2 + 2 * i]))
            for i, pin in enumerate(CAP_PINS)
        }
        load["CLK"] = tuple(
            max(femtofarads(clk[cid][i]), femtofarads(clk[cid][i + 2])) for i in (1, 2)
        )
        entries = []
        for pin in SIGNAL_PINS:
            if pin not in load:
                continue
            rise, fall = (f"{(v + wire[pin]) / 1000:.6f}" for v in load[pin])
            entries.append(
                {
                    "pin": pin,
                    "record_file": "cap_record",
                    "device_rise_ff": str(load[pin][0]),
                    "device_fall_ff": str(load[pin][1]),
                    "wire_ff": str(wire[pin]),
                    "rise_capacitance": rise,
                    "fall_capacitance": fall,
                    "capacitance": max(rise, fall, key=Decimal),
                }
            )
        out[cid] = entries
    return out


def collect_slew(
    slew: Path, want: dict, shared: tuple[dict[str, str], dict[str, dict]] | None = None
) -> tuple[dict, dict]:
    """``(tables, absent)`` of the transition record: `tables[deck]` is the
    corner-indexed transition table of each transition deck the record
    holds (``{corner id: cells}``), `absent[deck]` the text that names a
    deck it has no table for. The collection summary must agree with each
    table's measured corner count. The edge-grade verdicts in the table
    determine which corners ship independently of the collection status.
    The conditions must still state the clock, input ramps and thresholds
    the transition columns are read at, and its circuit must be the timing record's `want`
    (`dut` and `circuit`): the transitions are written onto the delay arc
    only because they were measured on the circuit the delays were.
    `shared` is the ``(sections, summary)`` the delay role already read and
    validated when both roles resolve to one record (#922): its required
    sections, stimulus, provenance and summary are not checked or parsed
    again. ``None``, the record is distinct and all of those are this role's
    own. Either way the transition thresholds, pairing and decks are checked
    here."""
    if shared is None:
        text = slew.read_text()
        sections = read_sections(text, slew.name)
        for name in (SUMMARY_SECTION, CONDITIONS_SECTION):
            if name not in sections:
                raise RecordError(f"{slew.name}: no {name!r} section")
        check_conditions(sections[CONDITIONS_SECTION])
    else:
        sections, summary = shared
    conditions = sections[CONDITIONS_SECTION]
    if SLEW_THRESHOLDS not in conditions:
        raise RecordError(f"{CONDITIONS_SECTION}: {slew.name} no longer states {SLEW_THRESHOLDS!r}")
    if not any(pairing in conditions for pairing in SLEW_PAIRINGS):
        raise RecordError(f"{CONDITIONS_SECTION}: {slew.name} no longer states the transition pairing: {SLEW_PAIRINGS}")
    if shared is None:
        got = record_provenance(text, sections, slew.name)
        if got != want:
            raise RecordError(
                f"{slew.name}: states the circuit {got['dut']}, {got['circuit']}; the timing record's is {want['dut']}, {want['circuit']}"
            )
        summary = parse_summary(sections[SUMMARY_SECTION])
    tables = deck_tables(sections, slew.name, SLEW_DECKS)
    for deck, rows in tables.items():
        # The summary's PASS count grades klt sim collection. A collected
        # series can still contain missing or ambiguous threshold crossings.
        check_collection_counts(summary, deck, rows)
    return tables, missing_decks(SLEW_DECKS, tables, summary)


def collect(
    timing: Path, pulse: Path, slew: Path, pulse_text: str | None = None
) -> tuple[dict, dict, dict]:
    """``(provenance, values, missing)`` over the ratified matrix:
    `values[cid]` holds every number of a corner each required deck covers
    with a clean PASS row, `missing[cid]` the record's own text for each deck
    any other corner lacks. Each role still resolves its own record, but one
    both resolve to is read and split once: the transition role takes its
    decks from the delay role's sections and validated summary, so a scratch
    record replaced between two reads cannot give the two roles different
    contents (#922).
    `pulse_text`, when given, is `pulse` as the caller already loaded it."""
    text = timing.read_text()
    sections = read_sections(text, timing.name)
    for name in (
        SUMMARY_SECTION,
        CONDITIONS_SECTION,
        EXERCISED_SECTION,
        PULSE_REUSE_SECTION,
    ):
        if name not in sections:
            raise RecordError(f"{timing.name}: no {name!r} section")
    summary = parse_summary(sections[SUMMARY_SECTION])
    check_conditions(sections[CONDITIONS_SECTION])
    check_exercised(sections[EXERCISED_SECTION])
    widths = parse_pulse(pulse, pulse_text)
    for cid, got in parse_pulse_reuse(sections[PULSE_REUSE_SECTION]).items():
        want = (
            widths[cid]["high"]["record"],
            widths[cid]["high"]["map"],
            widths[cid]["low"]["record"],
            widths[cid]["low"]["map"],
        )
        if got != want:
            raise RecordError(
                f"{timing.name}: reused pulse row {cid} {got} differs from {citation(pulse)} {want}"
            )
    provenance = record_provenance(text, sections, timing.name)
    shared = (sections, summary) if timing.resolve() == slew.resolve() else None
    slew_tables, slew_absent = collect_slew(slew, provenance, shared)
    tables = deck_tables(sections, timing.name, TIMING_DECKS)
    for deck, rows in tables.items():
        passed = (
            sum(r[9] == "PASS" for r in rows.values())
            if deck in CLKQ_LOAD_PF
            else sum(r[1] == "complete" for r in rows.values())
        )
        check_collection_counts(summary, deck, rows, passed=passed)
    absent = missing_decks(TIMING_DECKS, tables, summary)
    absent.update(slew_absent)
    values, missing = {}, {}
    for process, temp, vdd in corners():
        cid = corner_id(process, temp, vdd)
        entry: dict = {"pulse": widths[cid]}
        lack = {d: [why] for d, why in absent.items()}
        for deck in CLKQ_LOAD_PF:
            if deck in tables:
                result = clkq_result(tables[deck][cid])
                if "reasons" in result:
                    lack[deck] = result["reasons"]
                else:
                    entry[deck] = result
        for deck in ARC_TITLE:
            if deck in tables:
                reasons, cells = bracket_cells(tables[deck][cid], deck)
                if reasons:
                    lack[deck] = reasons
                else:
                    entry[deck] = cells
        for deck in SLEW_DECKS:
            if deck in slew_tables:
                result = slew_result(slew_tables[deck][cid])
                if "reasons" in result:
                    lack[deck] = result["reasons"]
                else:
                    entry[deck] = result
        if lack:
            missing[cid] = {d: " | ".join(why) for d, why in lack.items()}
        else:
            values[cid] = entry
    return provenance, values, missing


def number(text: str) -> str:
    """A Liberty number without a leading plus or trailing zeros (`+0.75` and
    `3.30` read `0.75` and `3.3`); the record's own precision is otherwise kept."""
    d = Decimal(text)
    return f"{d:f}" if d == d.to_integral() else f"{d.normalize():f}"


def corner_tables(entry: dict) -> list[dict]:
    """Every table of one corner's cell as a flat, ordered list of entries
    {pin, timing_type, when, table, values, record, record_file, deck}: the
    shape the cell is written from and the coverage report records. `values`,
    `record` and `deck` are parallel lists -- `values[i]` is written for
    `deck[i]` from the record text `record[i]` of `record_file`."""
    out = [
        {
            "pin": "Q",
            "timing_type": "rising_edge",
            "when": CLKQ_WHEN,
            "table": table,
            "template": "clk_to_q",
            "index_1": [INPUT_SLEW_NS],
            "index_2": list(CLKQ_LOAD_PF.values()),
            "record_file": "timing_record",
            "deck": list(CLKQ_LOAD_PF),
            "multi_crossing_arcs": [entry[d]["multi"] for d in CLKQ_LOAD_PF],
            "values": [entry[d][edge]["ns"] for d in CLKQ_LOAD_PF],
            "record": [entry[d][edge]["record"] for d in CLKQ_LOAD_PF],
        }
        for table, edge in (("cell_rise", "rise"), ("cell_fall", "fall"))
    ]
    out += [
        {
            "pin": "Q",
            "timing_type": "rising_edge",
            "when": CLKQ_WHEN,
            "table": table,
            "template": "clk_to_q",
            "index_1": [INPUT_SLEW_NS],
            "index_2": list(CLKQ_LOAD_PF.values()),
            "record_file": "slew_record",
            "deck": list(SLEW_DECKS),
            "values": [entry[d][edge]["ns"] for d in SLEW_DECKS],
            "record": [entry[d][edge]["record"] for d in SLEW_DECKS],
        }
        for table, edge in (("rise_transition", "rise"), ("fall_transition", "fall"))
    ]
    for pin, timing_type, when, arcs in CONSTRAINT_ARCS:
        for table, deck, kind in arcs:
            if deck == D_ZERO_DECK and deck not in entry:
                continue  # listed by `unmeasured_tables`, never back-filled
            out.append(
                {
                    "pin": pin,
                    "timing_type": timing_type,
                    "when": when,
                    "table": table,
                    "template": "scalar",
                    "record_file": "d_zero_record"
                    if deck == D_ZERO_DECK
                    else "timing_record",
                    "deck": [deck],
                    "sweep": [kind],
                    "values": [entry[deck][kind]["ns"]],
                    "record": [entry[deck][kind]["record"]],
                }
            )
    out.extend(
        {
            "pin": "CLK",
            "timing_type": "min_pulse_width",
            "when": None,
            "table": table,
            "template": "scalar",
            "record_file": "pulse_record",
            "deck": [axis],
            "record_corner": [entry["pulse"]["record_corner"]],
            "map": [entry["pulse"][axis]["map"]],
            "grid_floor": [entry["pulse"][axis]["grid_floor"]],
            "values": [entry["pair"][axis]],
            "record": [entry["pulse"][axis]["record"]],
            "pair": entry["pair"],
        }
        for table, axis in (("rise_constraint", "high"), ("fall_constraint", "low"))
    )
    return out


def unmeasured_tables(reason: str | None) -> list[dict]:
    """The `arc_d_zero` tables a corner does not carry, each with `reason`,
    the cells of the corner's own row that keep it from a clean PASS; `[]`
    for a corner whose row is one (`reason` is None)."""
    if reason is None:
        return []
    return [
        {
            "pin": pin,
            "timing_type": timing_type,
            "when": when,
            "table": table,
            "record_file": "d_zero_record",
            "deck": deck,
            "sweep": kind,
            "reason": reason,
        }
        for pin, timing_type, when, arcs in CONSTRAINT_ARCS
        for table, deck, kind in arcs
        if deck == D_ZERO_DECK
    ]


def header_lines(
    entry: dict,
    provenance: dict,
    sources: dict,
    load: tuple[str, bool],
    d_zero: bool = False,
) -> list[str]:
    """The leading comment block: where every number comes from, under what
    conditions it was measured, what is and is not written, and how to use it.
    `entry` is the shipped coverage entry the file is written from: its
    `corner_id`, `liberty_corner`, `nom_voltage_v` and `logic_library_partner`
    name the corner here by the fields the filename and the library group are
    written from (#1078). `sources` is the coverage report's own citation of
    each record, so the header names the records the run read (issue #940).
    `load` is :func:`pulse_load` of the pulse record the run read.
    `d_zero` says whether this corner carries the `arc_d_zero` brackets: the
    `D` polarities a reader gets a check for are stated as the file has them."""
    # Percent-encode filesystem bytes for the ASCII comment. The raw paths
    # in the coverage report remain usable for opening the records.
    citations = {
        role: quote_from_bytes(os.fsencode(path)) for role, path in sources.items()
    }
    vdd = entry["nom_voltage_v"]
    pulse_load_name, cross_checked = load
    layout_record = quote_from_bytes(os.fsencode(PULSE_RECORD_LAYOUT))
    clk = next(t for t in entry["tables"] if t["timing_type"] == "min_pulse_width")
    high, low = (number(clk["pair"][a]) for a in ("high", "low"))
    minima = {
        t["deck"][0]: t["record"][0].split()[0]
        for t in entry["tables"]
        if t["timing_type"] == "min_pulse_width"
    }
    if clk["pair"]["basis"] == "stated_pair":
        basis = (
            "It is this corner's two per-phase minima, graded PASS applied together by "
            f"{citations['pair_record']}."
        )
    else:
        basis = (
            f"It is not this corner's two per-phase minima ({minima['high']} ns high / {minima['low']} ns low): "
            f"{citations['pair_record']} does not grade them PASS applied together. "
        )
        if clk["pair"]["basis"] == "common_pair":
            basis += "It is that record's 8 ns / 6 ns run, which passes at this corner."
        else:
            if cross_checked:
                sweep = "the layout-load sweep record named above"
            elif citations["pulse_record"] == layout_record:
                sweep = "the pulse record cited above"
            else:
                sweep = layout_record
            basis += (
                "That record's 8 ns / 6 ns run is not usable here either, so it is a point of the sweep at the "
                f"layout-derived load, one phase held at {HELD_NS} ns, graded PASS in {sweep}."
            )
    pair_paragraph = (
        f"CLK widths are one pair (issue #1104): {high} ns high and {low} ns low. A timing tool reads them as "
        "usable together, so they are widths recorded passing with both applied at the layout-derived "
        f"bit-line load. {basis} Only the clocks actually run are measured: min_pulse_width implies that "
        "every wider clock passes, and that is not shown. See spec/clock-pulse-bound-decision.md."
    )
    load_paragraph = (
        f"Bit-line load of the per-phase CLK minima (issue #1095): they come from the sweep at {pulse_load_name} "
        "for the rows the bench leaves unpopulated, the pulse record cited above."
    )
    if cross_checked:
        load_paragraph += (
            " A cross-check, not their source: the same sweep at the layout-derived bit-line load, "
            f"{quote_from_bytes(os.fsencode(PULSE_RECORD_LAYOUT))} (issue #1010), reproduced every per-phase "
            "row of that record at all 27 corners. That cross-check models no bit-line series resistance and "
            "swept each phase alone, so it does not cover the two minima applied together."
        )
    d_use = (
        "D carries both polarities: its setup is checked for a rise and for a fall into the edge, its hold "
        "for a fall and for a rise out of it. Only the polarity a deck exercised carries a constraint "
        "elsewhere, so a reader reports no check for a CEN rise (setup) or fall (hold) or a WEN rise (setup) "
        "or fall (hold)"
        if d_zero
        else "Only the polarity each deck exercised carries a constraint, "
        "so a reader reports no check for a CEN rise (setup) or fall (hold), a D fall (setup) or rise (hold), "
        "or a WEN rise (setup) or fall (hold) -- the D fall (setup) and rise (hold) brackets of "
        f"{citations['d_zero_record']} are not a clean measurement at this corner and are listed as unmeasured in the "
        "coverage report"
    )
    paragraphs = [
        f"Liberty timing view: {MACRO}, corner {entry['liberty_corner']} (gf180-sram issue #200). "
        f"sim/ corner id {entry['corner_id']}, supply {vdd} V. "
        f"Logic-library partner: {entry['logic_library_partner']}.",
        "Source of every number (append-only evidence; nothing is re-simulated or extrapolated here): "
        f"{citations['timing_record']} (issue #559: the macro top netlist, {provenance['dut']}, with a reduced array -- "
        f"{provenance['circuit']} -- at schematic level with nominal devices); "
        f"{citations['slew_record']} (issue #838: the Q transition times, on that netlist, array and read stimulus); "
        f"{citations['pulse_record']} (issue #328: the external CLK high/low widths, swept at "
        f"{pulse_load_name}: the source of the per-phase CLK minima); "
        f"{citations['pair_record']} (issue #1006: CLK high/low pairs applied together at the layout-derived "
        "load: which pair is written as min_pulse_width); "
        f"{citations['d_zero_record']} (issue #840: D setup of a falling input and D hold of a rising input, on the same "
        "netlist, reduced array, load, slew and offset grid); "
        f"{INTERFACE_DECISION} (pin widths, polarity, corner name); "
        f"views/{COVERAGE_REPORT} (the record row behind each value).",
        "Characterization conditions (the records' own): CLK 10 ns high / 10 ns low, 0.1 ns linear input ramps "
        "(0.08 ns at this library's 10-90 % slew thresholds), delays at 50 % of VDD, transitions at 10 % and "
        "90 % of VDD, Q load 20 fF and 100 fF per bit, ideal input sources.",
        "What is written, and which end of each bracket: cell_rise / cell_fall -- CLK 50 % rising crossing to "
        "the LAST Q 50 % crossing, the slowest of all 32 bits and timed reads, at each measured load (index_2) "
        "and at the one input slew (index_1); rise_transition / fall_transition -- the LARGEST 10-90 % "
        "transition time of Q, the slowest edge of all 32 bits and timed reads (the elapsed time between each "
        "bit's own crossings: t90 - t10 for a rise, t10 - t90 for a fall), at each measured load and the one "
        "input slew; setup_rising -- the "
        "closed end of T_su, the latest passing "
        "arrival (the capture edge is the macro's buffered clock, so these values are NEGATIVE); hold_rising -- "
        "the closed end of T_h, the earliest passing departure; min_pulse_width -- rise_constraint is the CLK "
        "high width and fall_constraint the low width of one pair run together (below), not each the "
        "smallest; the per-phase minima are on a 2 ns grid with a 4 ns floor.",
        "Input pin capacitance (issue #1014): rise_capacitance / fall_capacitance are the device load measured "
        "at this corner as the pin current integrated over a full swing divided by VDD (data pins with CLK low, "
        "the larger of the two CLK levels; CLK the larger of its input states), PLUS the wire capacitance "
        "extracted from the macro layout (INCLUDED; lumped ground plus coupling, nominal interconnect, the same "
        f"at every corner, no wire resistance); capacitance is the larger of the two; a bus carries its largest "
        f"bit. Record: {citations['cap_record']}.",
        load_paragraph,
        pair_paragraph,
        "Clock period (issue #1027): no min_period is written, because the records support no minimum "
        "period. Demonstrated, not a minimum: 10 ns high / 10 ns low (20 ns), passing at all 27 corners at "
        "the layout-derived bit-line load. See spec/clock-pulse-bound-decision.md.",
        "Not in this file because it was not measured: max_capacitance, any "
        "power, and dependence on slew or load beyond the points above. The address trials "
        "moved A[0], A[1], A[3], A[4], A[7] as a group and each D / WEN bit supplied one grid offset, so "
        "bit-to-bit equivalence is not shown.",
        "Use: CEN and GWEN select the arc by `when`; set_case_analysis 0 CEN and set_case_analysis 1 GWEN "
        f"(read) or 0 GWEN (write) resolves them. {d_use}; a GWEN rise is checked against the read bracket "
        "and a GWEN fall against the write bracket.",
    ]
    out: list[str] = []
    for paragraph in paragraphs:
        out += textwrap.wrap(
            paragraph, width=76, break_long_words=False, break_on_hyphens=False
        ) + [""]
    return out[:-1]


def render_timing(
    pin: str, timing_type: str, when: str | None, groups: list[dict], indent: str
) -> list[str]:
    out = [
        f"{indent}timing () {{",
        f'{indent}  related_pin : "CLK";',
        f"{indent}  timing_type : {timing_type};",
    ]
    if pin == "Q":
        out += [f"{indent}  timing_sense : non_unate;"]
    if when is not None:
        out += [f'{indent}  when : "{when}";']
    for g in groups:
        if g["template"] == "scalar":
            out += [
                f"{indent}  {g['table']} (scalar) {{",
                f'{indent}    values ("{g["values"][0]}");',
                f"{indent}  }}",
            ]
        else:
            out += [
                f"{indent}  {g['table']} ({g['template']}) {{",
                f'{indent}    index_1 ("{", ".join(g["index_1"])}");',
                f'{indent}    index_2 ("{", ".join(g["index_2"])}");',
                f'{indent}    values ("{", ".join(g["values"])}");',
                f"{indent}  }}",
            ]
    out += [f"{indent}}}"]
    return out


def render_liberty(
    entry: dict,
    area: str,
    provenance: dict,
    widths: dict[str, int],
    sources: dict,
    load: tuple[str, bool],
) -> str:
    """The Liberty text of one shipped coverage entry: the library and its
    operating conditions are named by the entry's `liberty_corner` at the
    entry's own `nom_temperature_c` and `nom_voltage_v`, the tables are its
    `tables`, and the header is :func:`header_lines` of the same entry, so
    the file states the corner its coverage entry does (#1078)."""
    corner = entry["liberty_corner"]
    temp, vdd = entry["nom_temperature_c"], entry["nom_voltage_v"]
    tables = entry["tables"]
    out = (
        ["/*"]
        + [
            f" * {line}" if line else " *"
            for line in header_lines(
                entry,
                provenance,
                sources,
                load,
                any(D_ZERO_DECK in t["deck"] for t in tables),
            )
        ]
        + [" */"]
    )
    out += [
        f"library ({MACRO}__{corner}) {{",
        "  delay_model : table_lookup;",
        '  time_unit : "1ns";',
        '  voltage_unit : "1V";',
        "  capacitive_load_unit (1, pf);",
        "  nom_process : 1;",
        f"  nom_temperature : {temp};",
        f"  nom_voltage : {number(vdd)};",
        "  slew_derate_from_library : 1.000;",
        "  slew_lower_threshold_pct_fall : 10.000;",
        "  slew_upper_threshold_pct_fall : 90.000;",
        "  slew_lower_threshold_pct_rise : 10.000;",
        "  slew_upper_threshold_pct_rise : 90.000;",
        "  input_threshold_pct_fall : 50.000;",
        "  input_threshold_pct_rise : 50.000;",
        "  output_threshold_pct_fall : 50.000;",
        "  output_threshold_pct_rise : 50.000;",
        f"  operating_conditions ({corner}) {{",
        "    process : 1;",
        f"    temperature : {temp};",
        f"    voltage : {number(vdd)};",
        '    tree_type : "balanced_tree";',
        "  }",
        f"  default_operating_conditions : {corner};",
    ]
    for pg, volts in (("VDD", number(vdd)), ("VSS", "0")):
        out += [f"  voltage_map ({pg}, {volts});"]
    out += [
        "  lu_table_template (clk_to_q) {",
        "    variable_1 : input_net_transition;",
        "    variable_2 : total_output_net_capacitance;",
        "  }",
    ]
    for bus_type, bus in (("A_BUS", "A"), ("DATA_BUS", "D")):
        out += [
            f"  type ({bus_type}) {{",
            "    base_type : array;",
            "    data_type : bit;",
            f"    bit_width : {widths[bus]};",
            f"    bit_from : {widths[bus] - 1};",
            "    bit_to : 0;",
            "    downto : true;",
            "  }",
        ]
    out += [
        f"  cell ({MACRO}) {{",
        "    interface_timing : true;",
        f"    area : {area};",
    ]
    timing_by_pin: dict[str, dict[tuple[str, str | None], list[dict]]] = {}
    for table in tables:
        groups = timing_by_pin.setdefault(table["pin"], {})
        groups.setdefault((table["timing_type"], table["when"]), []).append(table)
    capacitance_by_pin: dict[str, list[dict]] = {}
    for cap in entry["pin_capacitance"]:
        capacitance_by_pin.setdefault(cap["pin"], []).append(cap)

    for name in SIGNAL_PINS:
        if name not in widths:
            out += [f"    pin ({name}) {{", "      direction : input;"]
            if name == "CLK":
                out += ["      clock : true;"]
        else:
            out += [
                f"    bus ({name}) {{",
                f"      bus_type : {'A_BUS' if name == 'A' else 'DATA_BUS'};",
                f"      direction : {'output' if name == 'Q' else 'input'};",
            ]
        for cap in capacitance_by_pin.get(name, []):
            out += [
                f"      {attr} : {cap[attr]};"
                for attr in ("capacitance", "rise_capacitance", "fall_capacitance")
            ]
        for (timing_type, when), group in timing_by_pin.get(name, {}).items():
            out += render_timing(name, timing_type, when, group, "      ")
        out += ["    }"]
    for pg, kind in (("VDD", "primary_power"), ("VSS", "primary_ground")):
        out += [
            f"    pg_pin ({pg}) {{",
            f"      voltage_name : {pg};",
            f"      pg_type : {kind};",
            "    }",
        ]
    out += ["  }", "}"]
    return "\n".join(out) + "\n"


def coverage_report(
    provenance: dict,
    tables: dict[str, list[dict]],
    missing: dict,
    interface: dict,
    area: str,
    records: dict[str, str],
    unmeasured: dict[str, str],
    capacitance: dict[str, list[dict]],
) -> dict:
    """The coverage report: every ratified corner in matrix order, shipped
    with the tables its Liberty file is rendered from (`tables`, keyed by
    corner id) at the `file` path it is written to -- `generate_views` walks
    these entries -- or omitted with the record's own `missing` text. Every
    shipped corner states its `unmeasured` tables: the `arc_d_zero` brackets
    it does not carry, each with the cells of its own row (`unmeasured`, by
    corner id), and an empty list where both are written. `records` cites
    the six characterization records the run read, ``{role: citation}``
    (:func:`citation`); beside the interface decision and the LEF they are
    the report's `sources`, the one set of citations the Liberty header is
    written from."""
    shipped, omitted = [], []
    for process, temp, vdd in corners():
        cid = corner_id(process, temp, vdd)
        base = {
            "corner_id": cid,
            "liberty_corner": liberty_corner(cid),
            "process": process,
            "nom_temperature_c": int(temp),
            "nom_voltage_v": vdd,
            "logic_library_partner": interface[cid]["partner"],
        }
        if cid in missing:
            omitted.append({**base, "missing": missing[cid]})
        else:
            shipped.append(
                {
                    **base,
                    "file": f"{LIB_SUBDIR}/{MACRO}__{base['liberty_corner']}.lib",
                    "tables": tables[cid],
                    "unmeasured": unmeasured_tables(unmeasured.get(cid)),
                    "pin_capacitance": capacitance[cid],
                }
            )
    report = {
        "schema": SCHEMA,
        "macro": MACRO,
        "generator": "views/gen_liberty.py",
        "sources": {
            **records,
            "interface_decision": INTERFACE_DECISION,
            "lef": LEF,
        },
        "characterization": {
            "dut": provenance["dut"],
            "circuit": provenance["circuit"],
            "input_slew_ns": {
                "index": INPUT_SLEW_NS,
                "bench": "0.1 ns linear ramp, 0 to 100 % of VDD",
            },
            "q_loads_pf": list(CLKQ_LOAD_PF.values()),
            "delay_threshold": "50 % of the corner's own VDD on CLK and on every Q bit",
            "transition_threshold": "10 % and 90 % of the corner's own VDD, the same Q bit's own edge in one read",
            "clk": "10 ns high / 10 ns low",
            "written_end": {
                "setup": "closed end of T_su (latest passing arrival)",
                "hold": "closed end of T_h (earliest passing departure)",
                "clk_to_q": "last 50 % crossing, slowest bit and read",
                "transition": "largest 10-90 % transition, slowest bit and read",
                "pulse": "a CLK high/low pair recorded passing with both applied (each tables[].pair.basis)",
            },
        },
        "cell": {"name": MACRO, "area_um2": area, "area_source": f"{LEF} SIZE"},
        "ratified_corners": len(corner_ids()),
        "shipped_count": len(shipped),
        "omitted_count": len(omitted),
        "shipped": shipped,
        "omitted": omitted,
    }
    return report


def generate_views(
    out_dir: Path,
    timing: Path,
    pulse: Path,
    slew: Path,
    interface_path: Path,
    lef_path: Path,
    d_zero: Path | None = None,
    cap: Path | None = None,
    pair: Path | None = None,
) -> tuple[list[Path], str]:
    """Write `liberty/` and the coverage report under `out_dir`: the paths
    written and the summary line the CLI prints, whose counts are the report's
    own, never read back from the file. The coverage report is built first, in
    memory: each shipped corner's tables are built once into its entry, and
    that entry is what its Liberty file is written from -- its `file` path,
    its `tables`, and the corner name, nominal temperature and voltage and
    partner its header and library group state -- so the report never names a
    file the run did not write and no file states a corner its entry does
    not (#1078). `d_zero` is the `arc_d_zero` record (the committed one when
    not given): a shipped corner takes its two brackets from a clean PASS row
    there and is listed as not carrying them otherwise. The six
    characterization records are resolved once (:func:`resolve_records`):
    each is read from that path and cited by it, and the coverage report's
    `sources` is the one set of citations every Liberty header is written
    from (issue #940). The pulse sweep is loaded once (#1128): its widths,
    the header's load statement and the cross-check's eligibility all come
    from those bytes. When the layout-load sweep is that same resolved path,
    the layout role reuses the rows already parsed."""
    interface = interface_mapping(interface_path)
    records = resolve_records(timing, pulse, slew, d_zero, cap, pair)
    sources = {role: citation(record) for role, record in records.items()}
    pulse_data = records["pulse_record"].read_bytes()
    pulse_text = pulse_data.decode()
    provenance, values, missing = collect(
        records["timing_record"],
        records["pulse_record"],
        records["slew_record"],
        pulse_text,
    )
    zero_values, zero_unmeasured = collect_d_zero(
        records["d_zero_record"], provenance
    )
    for cid, entry in values.items():
        if cid in zero_values:
            entry[D_ZERO_DECK] = zero_values[cid]
    pairs = parse_pairs(records["pair_record"])
    layout_record = (ROOT / PULSE_RECORD_LAYOUT).resolve()
    layout = (
        None if records["pulse_record"] == layout_record else parse_pulse(layout_record)
    )
    for cid, entry in values.items():
        row = entry["pulse"] if layout is None else layout[cid]
        entry["pair"] = choose_pair(cid, entry["pulse"], row, pairs)
    widths = pin_widths()
    if widths != {"A": 8, "D": 32, "WEN": 32, "Q": 32}:
        raise RecordError(
            f"design/check_macro_pins.py: bus widths are no longer A 8, D/WEN/Q 32: {widths}"
        )
    area = lef_area(lef_path)
    per_corner = {cid: corner_tables(entry) for cid, entry in values.items()}
    capacitance = collect_capacitance(records["cap_record"])
    coverage = coverage_report(
        provenance, per_corner, missing, interface, area, sources, zero_unmeasured, capacitance
    )
    load = pulse_load(records["pulse_record"], pulse_data)
    lib_dir = out_dir / LIB_SUBDIR
    lib_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for entry in coverage["shipped"]:
        path = out_dir / entry["file"]
        path.write_text(
            render_liberty(entry, area, provenance, widths, coverage["sources"], load)
        )
        written.append(path)
    for stale in lib_dir.glob(f"{MACRO}__*.lib"):
        if stale not in written:
            stale.unlink()
    report = out_dir / COVERAGE_REPORT
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(coverage, indent=2) + "\n")
    summary = (
        f"wrote {len(written)} Liberty views under {lib_dir}: "
        f"{coverage['shipped_count']} shipped, {coverage['omitted_count']} omitted"
    )
    return written + [report], summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=HERE,
        help="where to write liberty/ and reports/ (default: views/)",
    )
    ap.add_argument(
        "--timing-record",
        type=Path,
        default=ROOT / TIMING_RECORD,
        help="the sim/macro-timing record to read",
    )
    ap.add_argument(
        "--pulse-record",
        type=Path,
        default=ROOT / PULSE_RECORD,
        help="the sim/min-clock-pulse record to read",
    )
    ap.add_argument(
        "--slew-record",
        type=Path,
        default=ROOT / SLEW_RECORD,
        help="the sim/macro-timing transition record to read",
    )
    ap.add_argument(
        "--d-zero-record",
        type=Path,
        default=ROOT / D_ZERO_RECORD,
        help="the sim/macro-timing record of the arc_d_zero deck to read",
    )
    ap.add_argument(
        "--cap-record",
        type=Path,
        default=ROOT / CAP_RECORD,
        help="the sim/pin-cap record to read",
    )
    ap.add_argument(
        "--pair-record",
        type=Path,
        default=ROOT / PAIR_RECORD,
        help="the sim/clk-pattern record of CLK pairs applied together",
    )
    ap.add_argument(
        "--interface-decision",
        type=Path,
        default=ROOT / INTERFACE_DECISION,
        help="the record that maps corner ids to Liberty corner names",
    )
    ap.add_argument(
        "--lef",
        type=Path,
        default=ROOT / LEF,
        help="the macro LEF whose SIZE becomes the cell's area",
    )
    a = ap.parse_args(argv)
    try:
        _written, summary = generate_views(
            a.out_dir,
            a.timing_record,
            a.pulse_record,
            a.slew_record,
            a.interface_decision,
            a.lef,
            a.d_zero_record,
            a.cap_record,
            a.pair_record,
        )
    except (RecordError, OSError, KeyError, ValueError) as exc:
        print(f"FAIL: {type(exc).__name__}: {exc}")
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
