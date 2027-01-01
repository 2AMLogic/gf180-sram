#!/usr/bin/env python3
"""Macro pin timing at the external pins of the 256 x 32 1RW SRAM (issue #559).

    timing.py gen-klt [--decks clkq_c20,...]     # bodies + requests
    timing.py check-klt <report.json> [...]      # grade one deck's report(s)
    timing.py record <report.json> [...]         # corner-indexed markdown tables
    timing.py followup <report.json> [...]       # requests for the corners a
                                                 # report did not collect

A deck may be given to `check-klt` / `record` as several reports (a campaign
and the follow-up that re-collected what the fleet lost): they grade as one
table, each corner read from the first report that has values for it, and the
record names the report that supplied every corner.

Three deck families, all on the macro top netlist with the same reduced array
and the same 20 fF per-bit-line stand-in as `sim/macro-smoke` (imported from
`smoke.py`, not copied):

`clkq_c<load>`  rising-edge CLK-to-Q. Two words of opposite data are written,
                then read alternately so every `Q` bit rises and falls. The
                `CLK` rising 50 % crossing and every `Q[b]` 50 % crossing are
                collected as `crossings` series (supply-relative level, so the
                threshold follows the corner's own VDD); each delay is
                `t(Q crossing) - t(CLK rising edge)` of the read's own cycle.
                `<load>` is the per-bit `Q` load in fF.

`clkq_slew_c<load>`
                 the `Q` transition times on that deck's circuit, stimulus
                 and load (issue #838). Every `Q[b]` crossing series is
                 collected at 10 %, 50 % and 90 % of the corner's own VDD; in
                 a timed read's window a bit's edge is one crossing of each
                 level, all in the read's direction and in time order, and its
                 transition is the elapsed time between the 10 % and 90 %
                 crossings (t90 - t10 for a rise, t10 - t90 for a fall).

`arc_<sig>`     setup / hold of one registered input, graded functionally.
                The input's transition is moved across the sampling `CLK`
                edge at a fixed grid of offsets and every offset's cycle is
                graded by what the macro did: a read must return the target
                word, a write must store the target word (read back next
                cycle). Two schedules per arc:
                  - setup sweep: the input arrives (transitions TO the value
                    the edge must capture) at `edge + off`;
                  - hold sweep: the input leaves (transitions AWAY from the
                    captured value) at `edge + off`.
                `arc_<sig>_<m>` (`m`: `r` read, `w` write) run one offset per
                trial for the single pins A, CEN, GWEN; `arc_d`, `arc_wen`
                use the 32 per-bit pins as 32 parallel trials (bit `i`
                transitions at grid point `i`). `arc_d_zero` is `arc_d`'s
                opposite data polarity (issue #840): the target word is set
                to all ones and read back first, the edge must capture zeros
                (setup: `D` falls; hold: `D` rises), and a captured bit reads
                back 0.

Offset convention: `off` is the input's 50 % crossing relative to the `CLK`
50 % crossing of the cycle's rising edge, in ns (negative = before the edge).
With the 0.1 ns linear ramp both 50 % points sit `TRISE/2` after the PWL
corner, so the PWL corner of an input transition is `edge + off`.

Grading is against the corner's own VDD through the shared rules in
`sim/lib/klt_bench.py`; an unmeasured sample is OPEN, never FAIL. Report
corners are joined to the ratified matrix through the same module's corner
index (#582): a corner the report carries more than once is OPEN as
`duplicate corner in report` and none of its copies is graded, so no verdict
or recorded bound depends on row order.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "macro-smoke"))
# Single owners, imported rather than copied (the sim/min-clock-pulse/pulse.py
# pattern): the request skeleton and the Q-word grading rule (#388), and the
# ratified 10/10 ns baseline's own OPS row shape, circuit body and constants.
from corner_matrix import corner_id, corner_ids, corners  # noqa: E402
from klt_bench import (  # noqa: E402
    base_request,
    corner_units,
    grade_ops_corner,
    grade_ops_words,
    index_corners,
    level,
    matrix_key_ids,
    measurement_values,
    ops_q_probes,
    pwl,
    report_label,
    word_row,
)
from record_markdown import (  # noqa: E402
    ARC_TITLE,
    CLKQ_HEAD,
    EXERCISED_SECTION,
    PULSE_REUSE_HEAD,
    PULSE_REUSE_SECTION,
    SLEW_HEAD,
    WRITE_ZERO,
    arc_columns,
)
from record_markdown import PULSE_RECORD as PULSE_RECORD_REL  # noqa: E402
from record_markdown import ROOT as REPO_ROOT, RecordError, pulse_result_rows  # noqa: E402
from smoke import (  # noqa: E402
    CLK_HIGH,
    M32,
    PERIOD,
    SAMPLE,
    SETUP,
    TRISE,
    edge,
    op_bits,
    render_body,
)

HERE = Path(__file__).resolve().parent
TB_DIR = HERE / "testbench"
REQ_DIR = HERE / "requests"
FOLLOWUP_DIR = REQ_DIR / "followup"  # requests limited to a report's uncollected corners
# one checked-in DUT netlist, the macro-smoke bench's; this bench keeps no copy
DUT_INCLUDE = ".include '../../macro-smoke/testbench/sram_256x32.noarray.spice'"

# The two words the macro-smoke bench populates (rows 41 and 15 of the array).
P_ADDR, T_ADDR = 0xA7, 0x3C
DATA_P, DATA_T = 0x00000000, 0xFFFFFFFF

# Timed read cycles of the CLK-to-Q deck (Q toggles on each).
CLKQ_READS = 5

# The Q transition decks (`clkq_slew_c<load>`, issue #838): the CLK-to-Q
# deck's circuit, read stimulus, input slew and load as they are, with every
# Q bit's crossing series collected at 10 %, 50 % and 90 % of the corner's own
# VDD. A transition time is the elapsed time between one bit's own 10 % and
# 90 % crossings; the 50 % series is collected beside them so a pair is one
# monotonic edge (10 %, 50 %, 90 % in time order for a rise, reversed for a
# fall) and the deck's own 50 % delays can be held against the delay deck's.
SLEW_LEVELS = (0.1, 0.5, 0.9)

# Setup/hold offset grid of the single-pin arcs (ns): 0 and +0.75. The
# sampling edge inside the macro is `clk_buf`, one inverter pair behind the
# pin, so the critical offsets sit on the late side of the external edge
# (the fine `arc_d` / `arc_wen` grids locate them to 0.1 ns). Two offsets per
# sweep keep these decks (one trial per offset, 2-4 cycles each) inside one
# fleet campaign at all 27 corners: setup is bracketed as "passes at 0, fails
# at +0.75" (`-0.75 < T_su <= 0`) or a sentinel, hold as "fails at 0, passes
# at +0.75" (`0 < T_h <= +0.75`) or a sentinel.
PIN_OFFSETS = (0.0, 0.75)
# `arc_d` / `arc_wen` fine grid: their 32 per-bit pins run 32 parallel trials
# at 0.1 ns steps over [-1.6, +1.5], bit i at grid point i.
BIT_OFFSETS = tuple(round(-1.6 + 0.1 * i, 2) for i in range(32))


# --- deck construction --------------------------------------------------------

class Deck:
    """A cycle list in smoke.py's OPS row shape, the late transitions and the
    trials the grader grades.

    `cycle()` records the inputs' nominal state at the edge; those values are
    driven from `edge - SETUP`. A `late` entry `(signal, off, value)` moves one
    input (`"CEN"`, `"GWEN"`, `"A"` as a whole address, or a named bit such as
    `"D3"`) to `value` at `edge + off` instead.

    `trial()` registers one swept offset: the Q sample of cycle `result` is
    the verdict (its OPS word for a single-pin arc, bit `i` at offset
    `bit_offs[i]` for a per-bit arc) and every cycle in `pre` must have
    returned its own OPS word first (the trial's precondition). `reads` is
    the level a captured bit of a per-bit arc reads back at: 1 where the
    trial writes ones over a word of zeros, 0 where it writes zeros over a
    word of ones.
    """

    def __init__(self, name: str):
        self.name = name
        self.ops: list[tuple] = []
        self.late: dict[int, list[tuple[str, float, int]]] = {}
        self.trials: list[dict] = []

    def cycle(self, label, cen, gwen, addr, d, wen, expect=None, late=None) -> int:
        self.ops.append((label, cen, gwen, addr, d, wen, expect))
        k = len(self.ops) - 1
        if late:
            self.late[k] = list(late)
        return k

    def trial(self, sig, mode, kind, cycle, result, off=None, pre=(), bit_offs=None, reads=1) -> None:
        """`cycle` carries the swept transition(s), `result` the Q sample."""
        assert (off is None) != (bit_offs is None), "one offset or a per-bit grid"
        assert reads in (0, 1) and (reads == 1 or bit_offs is not None), "only a per-bit arc reads a captured bit back as 0"
        self.trials.append(
            {
                "sig": sig,
                "mode": mode,
                "kind": kind,
                "off": off,
                "cycle": cycle,
                "result": result,
                "pre": list(pre),
                "bit_offs": bit_offs,
                "reads": reads,
            }
        )

    def init_words(self) -> None:
        """smoke.py's own opening: an idle cycle, then the two words written."""
        self.cycle("idle-init", 1, 1, 0x00, 0, M32)  # A=0x00 as in smoke.py: row 0 stays populated
        self.cycle(f"write {P_ADDR:#04x}", 0, 0, P_ADDR, DATA_P, 0)
        self.cycle(f"write {T_ADDR:#04x}", 0, 0, T_ADDR, DATA_T, 0)


def _read(dk, label, addr, expect, d=0, wen=M32, late=None) -> int:
    return dk.cycle(label, 0, 1, addr, d, wen, expect, late)


def _write(dk, label, addr, data, late=None) -> int:
    return dk.cycle(label, 0, 0, addr, data, 0, None, late)


def deck_clkq(load_ff: int, slew: bool = False) -> Deck:
    """The CLK-to-Q deck at a per-bit `Q` load, or (`slew`) the transition
    deck built on the same cycles: `levels` is the fractions of VDD each `Q`
    bit's crossing series is collected at. `timed` is the cycles of the
    timed reads, as the deck assigned them: the reads whose `Q` edges the
    graders time. The settling read before them is sampled, never timed."""
    dk = Deck(f"clkq_slew_c{load_ff}" if slew else f"clkq_c{load_ff}")
    dk.qload = load_ff
    dk.levels = SLEW_LEVELS if slew else (0.5,)
    dk.init_words()
    addrs = [P_ADDR, T_ADDR]
    _read(dk, "read P (untimed settle)", P_ADDR, DATA_P)
    dk.timed = []
    for i in range(CLKQ_READS):
        a = addrs[(i + 1) % 2]
        dk.timed.append(_read(dk, f"timed read {i}", a, DATA_T if a == T_ADDR else DATA_P))
    return dk


def timed_edges(dk: Deck) -> int:
    """The `Q` edges a CLK-to-Q deck times: one per bit of every timed read.
    The denominator of a graded corner and of an uncollected one, whatever
    part of the stimulus a report's CLK series bounds."""
    return len(dk.timed) * 32


def is_slew(name: str) -> bool:
    """Whether a deck name is a Q transition deck (`clkq_slew_c<load>`)."""
    return name.startswith("clkq_slew_")


def q_series(b: int, fraction: float) -> str:
    """The name of `Q[b]`'s crossing series at `fraction` of VDD: the delay
    decks' committed `q{b}_x` for 50 %, `q{b}_x10` / `q{b}_x90` beside it."""
    return f"q{b}_x" if fraction == 0.5 else f"q{b}_x{round(fraction * 100)}"


# The CLK crossing series of a CLK-to-Q deck: its name and fraction of VDD.
CLK_SERIES, CLK_FRACTION = "clk_x", 0.5


def q_probes(dk: Deck):
    """`(bit, series name, fraction of VDD)` of every Q crossing series of a
    CLK-to-Q deck, by bit and then by `dk.levels`. The request and the
    voltage admission of its report both read this."""
    for b in range(32):
        for fraction in dk.levels:
            yield b, q_series(b, fraction), fraction


def deck_arc_a(part: str) -> Deck:
    """A in read mode (GWEN=1: `r`) or write mode (GWEN=0: `w`).

    Read slot: a base read of P (Q = DATA_P, the miss outcome) precedes every
    trial; the trial reads T and passes only if T was captured (Q = DATA_T).
    Write slot: both words are restored to DATA_P, then the trial writes
    DATA_T to whichever address the edge captured; a read of T next cycle
    returns DATA_T only if the trial wrote it.
    """
    dk = Deck(f"arc_a_{part}")
    dk.init_words()
    if part == "w":
        for kind in ("setup", "hold"):
            for off in PIN_OFFSETS:
                _write(dk, "restore T", T_ADDR, DATA_P)
                _write(dk, "restore P", P_ADDR, DATA_P)
                if kind == "setup":
                    c = _write(dk, f"A wsetup {off:+.2f}", P_ADDR, DATA_T, late=[("A", off, T_ADDR)])
                else:
                    c = _write(dk, f"A whold {off:+.2f}", T_ADDR, DATA_T, late=[("A", off, P_ADDR)])
                k = _read(dk, "verify T", T_ADDR, DATA_T)
                dk.trial("A", "write", kind, c, k, off)
        return dk
    for kind in ("setup", "hold"):
        for off in PIN_OFFSETS:
            pre = _read(dk, "read P (base)", P_ADDR, DATA_P)
            if kind == "setup":
                k = _read(dk, f"A setup {off:+.2f}", P_ADDR, DATA_T, late=[("A", off, T_ADDR)])
            else:
                k = _read(dk, f"A hold {off:+.2f}", T_ADDR, DATA_T, late=[("A", off, P_ADDR)])
            dk.trial("A", "read", kind, k, k, off, pre=[pre])
    return dk


def deck_arc_cen(part: str) -> Deck:
    """CEN in read mode (CEN=0 at the edge: `r`) or write mode (`w`).

    Read setup trials need Q to hold the base word (a disabled cycle) and the
    CEN flop to hold 1, so an idle cycle sits between the base read and the
    trial. Write trials: T_ADDR is restored to all zeros, the trial writes
    all ones only if CEN was captured low, and a read of T_ADDR decides.
    """
    dk = Deck(f"arc_cen_{part}")
    dk.init_words()
    if part == "r":
        _read(dk, "read P (base)", P_ADDR, DATA_P)
        for off in PIN_OFFSETS:
            pre = dk.cycle("idle (CEN=1)", 1, 1, T_ADDR, 0, M32, DATA_P)
            k = dk.cycle(f"CEN setup {off:+.2f}", 1, 1, T_ADDR, 0, M32, DATA_T, late=[("CEN", off, 0)])
            dk.trial("CEN", "read", "setup", k, k, off, pre=[pre])
            _read(dk, "read P (base)", P_ADDR, DATA_P)
        for off in PIN_OFFSETS:
            pre = _read(dk, "read P (base)", P_ADDR, DATA_P)
            k = _read(dk, f"CEN hold {off:+.2f}", T_ADDR, DATA_T, late=[("CEN", off, 1)])
            dk.trial("CEN", "read", "hold", k, k, off, pre=[pre])
        return dk
    for off in PIN_OFFSETS:
        _write(dk, "restore T", T_ADDR, DATA_P)
        dk.cycle("idle (CEN=1)", 1, 0, T_ADDR, DATA_T, 0)
        c = dk.cycle(f"CEN wsetup {off:+.2f}", 1, 0, T_ADDR, DATA_T, 0, late=[("CEN", off, 0)])
        k = _read(dk, "verify T", T_ADDR, DATA_T)
        dk.trial("CEN", "write", "setup", c, k, off)
    for off in PIN_OFFSETS:
        _write(dk, "restore T", T_ADDR, DATA_P)
        c = _write(dk, f"CEN whold {off:+.2f}", T_ADDR, DATA_T, late=[("CEN", off, 1)])
        k = _read(dk, "verify T", T_ADDR, DATA_T)
        dk.trial("CEN", "write", "hold", c, k, off)
    return dk


def deck_arc_gwen(part: str) -> Deck:
    """GWEN in read mode (GWEN=1 at the edge: `r`) or write mode (`w`).

    A read-mode miss is a write of DATA_T into T_ADDR, which already holds
    DATA_T: the array state stays defined and Q keeps the base word. A write
    setup trial needs the GWEN flop to hold 1, so a read cycle primes it
    after every restore write.
    """
    dk = Deck(f"arc_gwen_{part}")
    dk.init_words()
    if part == "r":
        _read(dk, "read P (base)", P_ADDR, DATA_P)
        for off in PIN_OFFSETS:
            pre = dk.cycle("idle (CEN=1, GWEN=0)", 1, 0, T_ADDR, DATA_T, 0, DATA_P)
            k = dk.cycle(f"GWEN setup {off:+.2f}", 0, 0, T_ADDR, DATA_T, 0, DATA_T, late=[("GWEN", off, 1)])
            dk.trial("GWEN", "read", "setup", k, k, off, pre=[pre])
            _read(dk, "read P (base)", P_ADDR, DATA_P)
        for off in PIN_OFFSETS:
            pre = _read(dk, "read P (base)", P_ADDR, DATA_P)
            k = _read(dk, f"GWEN hold {off:+.2f}", T_ADDR, DATA_T, d=DATA_T, wen=0, late=[("GWEN", off, 0)])
            dk.trial("GWEN", "read", "hold", k, k, off, pre=[pre])
        return dk
    for off in PIN_OFFSETS:
        _write(dk, "restore T", T_ADDR, DATA_P)
        pre = _read(dk, "prime (GWEN=1)", T_ADDR, DATA_P, d=DATA_T, wen=0)
        c = dk.cycle(f"GWEN wsetup {off:+.2f}", 0, 1, T_ADDR, DATA_T, 0, late=[("GWEN", off, 0)])
        k = _read(dk, "verify T", T_ADDR, DATA_T)
        dk.trial("GWEN", "write", "setup", c, k, off, pre=[pre])
    for off in PIN_OFFSETS:
        _write(dk, "restore T", T_ADDR, DATA_P)
        c = _write(dk, f"GWEN whold {off:+.2f}", T_ADDR, DATA_T, late=[("GWEN", off, 1)])
        k = _read(dk, "verify T", T_ADDR, DATA_T)
        dk.trial("GWEN", "write", "hold", c, k, off)
    return dk


def deck_arc_d() -> Deck:
    """D in write mode, 32 parallel trials per sweep: bit i arrives at (setup)
    or leaves at (hold) grid point i. T_ADDR is restored to all zeros first;
    a read returns 1 on exactly the bits the edge captured."""
    dk = Deck("arc_d")
    dk.init_words()
    for kind in ("setup", "hold"):
        _write(dk, "restore T", T_ADDR, DATA_P)
        if kind == "setup":
            c = _write(dk, "D setup (per-bit)", T_ADDR, DATA_P, late=[(f"D{i}", off, 1) for i, off in enumerate(BIT_OFFSETS)])
        else:
            c = _write(dk, "D hold (per-bit)", T_ADDR, DATA_T, late=[(f"D{i}", off, 0) for i, off in enumerate(BIT_OFFSETS)])
        k = _read(dk, "verify T", T_ADDR, DATA_T)
        dk.trial("D", "write", kind, c, k, bit_offs=BIT_OFFSETS)
    return dk


def deck_arc_d_zero() -> Deck:
    """`arc_d`'s opposite data polarity (issue #840), on the same 32-point
    grid: the setup sweep moves a FALLING `D` across the edge, the hold sweep
    a RISING one, and the edge must capture 0 in both.

    Before each sweep T_ADDR is written all ones and read back: that read is
    the trial's precondition, so a word that did not hold ones makes the
    sweep OPEN instead of being read as 32 missed captures, and it leaves
    every `Q` bit at 1, the miss outcome. `D` stays at ones and `WEN` at 0
    through that read (`GWEN` alone makes it a read), so the `D` flops hold 1
    going into the trial. Setup: `D[i]` falls `1 -> 0` at grid point `i`;
    hold: `D` is at 0 from `edge - SETUP` and `D[i]` rises `0 -> 1` at grid
    point `i`. The read after the trial returns 0 on exactly the bits the
    edge captured: a missed capture rewrote the 1 the bit already held, so it
    cannot be mistaken for a successful write of 0.
    """
    dk = Deck("arc_d_zero")
    dk.init_words()
    for kind in ("setup", "hold"):
        _write(dk, "restore T (ones)", T_ADDR, DATA_T)
        pre = _read(dk, "read T (ones)", T_ADDR, DATA_T, d=DATA_T, wen=0)
        if kind == "setup":
            c = _write(dk, "D setup, falling (per-bit)", T_ADDR, DATA_T, late=[(f"D{i}", off, 0) for i, off in enumerate(BIT_OFFSETS)])
        else:
            c = _write(dk, "D hold, rising (per-bit)", T_ADDR, DATA_P, late=[(f"D{i}", off, 1) for i, off in enumerate(BIT_OFFSETS)])
        k = _read(dk, "verify T", T_ADDR, DATA_P)
        dk.trial("D", WRITE_ZERO, kind, c, k, bit_offs=BIT_OFFSETS, pre=[pre], reads=0)
    return dk


def deck_arc_wen() -> Deck:
    """WEN in write mode, 32 parallel trials per sweep (bit i, grid point i).

    The setup sweep needs the WEN flops to hold 1 (masked) before the trial,
    so a read cycle with WEN=1 primes them after every restore write.
    """
    dk = Deck("arc_wen")
    dk.init_words()
    _write(dk, "restore T", T_ADDR, DATA_P)
    pre = _read(dk, "prime (WEN=1)", T_ADDR, DATA_P)
    c = dk.cycle("WEN setup (per-bit)", 0, 0, T_ADDR, DATA_T, M32, late=[(f"WEN{i}", off, 0) for i, off in enumerate(BIT_OFFSETS)])
    k = _read(dk, "verify T", T_ADDR, DATA_T)
    dk.trial("WEN", "write", "setup", c, k, bit_offs=BIT_OFFSETS, pre=[pre])
    _write(dk, "restore T", T_ADDR, DATA_P)
    c = _write(dk, "WEN hold (per-bit)", T_ADDR, DATA_T, late=[(f"WEN{i}", off, 1) for i, off in enumerate(BIT_OFFSETS)])
    k = _read(dk, "verify T", T_ADDR, DATA_T)
    dk.trial("WEN", "write", "hold", c, k, bit_offs=BIT_OFFSETS)
    return dk


# Submission priority order: the record is written from whatever the fleet
# returned when the campaign is cut off, most valuable decks first.
DECKS = {
    "clkq_c20": lambda: deck_clkq(20),
    "arc_d": deck_arc_d,
    "arc_wen": deck_arc_wen,
    "arc_a_r": lambda: deck_arc_a("r"),
    "arc_a_w": lambda: deck_arc_a("w"),
    "arc_cen_r": lambda: deck_arc_cen("r"),
    "arc_gwen_r": lambda: deck_arc_gwen("r"),
    "arc_cen_w": lambda: deck_arc_cen("w"),
    "arc_gwen_w": lambda: deck_arc_gwen("w"),
    "clkq_c100": lambda: deck_clkq(100),
    "clkq_slew_c20": lambda: deck_clkq(20, slew=True),
    "clkq_slew_c100": lambda: deck_clkq(100, slew=True),
    "arc_d_zero": deck_arc_d_zero,
}
DECK_HEADER = {
    "clkq": "Rising-edge CLK-to-Q of the 256x32 macro (issue #559)",
    "arc": "Setup / hold of a registered macro input (issue #559)",
}
# A deck added after #559 names its own issue in its body's first line; every
# other deck keeps the family header its committed body was generated with.
DECK_ISSUE = {"arc_d_zero": "issue #840"}


# --- body and request ---------------------------------------------------------

def signals(dk: Deck) -> dict[str, list[tuple[float, int]]]:
    """Per-stimulus PWL breakpoints {signal: [(t_ns, 0/1), ...]}.

    The first cycle sets the levels at time zero. Each subsequent cycle
    drives its nominal state from `edge - SETUP`. A late entry in any cycle
    moves one input at `edge + off`. Repeated levels add no breakpoint.
    """
    nominal = op_bits(dk.ops)
    breakpoints = {sig: [(0.0, levels[0])] for sig, levels in nominal.items()}

    def drive(sig, time_ns, value):
        points = breakpoints[sig]
        if value != points[-1][1]:
            points.append((time_ns, value))

    for k in range(len(dk.ops)):
        cycle_edge = edge(k)
        for sig, levels in nominal.items():
            drive(sig, cycle_edge - SETUP, levels[k])
        for sig, off, value in dk.late.get(k, []):
            if sig == "A":
                for b in range(8):
                    drive(f"A{b}", cycle_edge + off, value >> b & 1)
            else:
                drive(sig, cycle_edge + off, value)
    return breakpoints


def gen_klt(dk: Deck) -> str:
    """klt sim circuit BODY: smoke.py's `render_body()` under this deck's
    banner and stimulus, on the rows its own cycles address."""
    kind = "clkq" if dk.name.startswith("clkq") else "arc"
    header = DECK_HEADER[kind]
    if dk.name in DECK_ISSUE:
        header = header.replace("issue #559", DECK_ISSUE[dk.name])
    banner = [
        f"* {header}, deck {dk.name} -- klt sim circuit BODY.",
        "* GENERATED by sim/macro-timing/timing.py gen-klt -- do not hand-edit.",
        "*",
    ]
    clkq = {}
    if kind == "clkq":
        banner += [
            f"* Two words of opposite data (A7=0x00000000, 3C=0xFFFFFFFF), then {CLKQ_READS} alternating",
            f"* reads; every Q bit rises and falls. Q load {dk.qload} fF per bit.",
        ]
        if is_slew(dk.name):
            banner += [
                "* The Q transition deck (issue #838): the same circuit as the CLK-to-Q deck, each Q",
                "* crossing series collected at 10 %, 50 % and 90 % of VDD.",
            ]
        # ideal buffers: the crossing series is read on a bracket-free alias
        clkq = {"q_load_ff": dk.qload, "tail": [f"BQ{b} Qn{b} 0 V='v(Q[{b}])'" for b in range(32)]}
    else:
        banner += [
            "* One trial per swept input offset (see the cycle labels); Q is sampled",
            f"* {SAMPLE:g} ns after each edge and graded by what the macro did.",
        ]
    banner += [
        "* Same reduced array (two populated rows, 20 fF bit-line stand-in) and the",
        "* same 0.1 ns linear input ramps as sim/macro-smoke.",
    ]
    stimulus = {s: pwl(bps, TRISE) for s, bps in signals(dk).items()}
    pulses = ((edge(i), CLK_HIGH) for i in range(len(dk.ops)))
    return render_body(banner, stimulus, pulses, dut_include=DUT_INCLUDE, ops=dk.ops, **clkq)


def vdd_fraction(signal: str, fraction: float, edge_kind: str = "either") -> dict:
    """A crossing series on one signal at `fraction` of the corner's own VDD
    (the supply-relative level, resolved per corner)."""
    return {
        "crossings": {
            "signal": f"v({signal})",
            "level": {"frac_of": "vvdd", "fraction": fraction},
            "edge": edge_kind,
        }
    }


def transient_stop_ns(dk: Deck) -> float:
    """The transient stop written to the request, in ns from time zero."""
    return edge(len(dk.ops) - 1) + PERIOD


def klt_request(dk: Deck, *, corners: dict | None = None) -> dict:
    """The `klt sim` request of one deck: the ratified 27-corner matrix by
    default, one FIND per sampled Q bit, and for the CLK-to-Q decks
    the CLK and Q crossing series the delays are read from -- a transition
    deck's Q series at every level of its `levels`."""
    tstop = transient_stop_ns(dk)
    meas = ops_q_probes(dk.ops, lambda i: edge(i) + SAMPLE)
    if dk.name.startswith("clkq"):
        meas.append({"name": CLK_SERIES, **vdd_fraction("CLK", CLK_FRACTION, "rise")})
        meas += [{"name": name, **vdd_fraction(f"Qn{b}", fraction)} for b, name, fraction in q_probes(dk)]
    return base_request(
        f"../testbench/tb_macro_timing_{dk.name}.klt.spice",
        f"0.02n {tstop:g}n",
        meas,
        corners=corners,
    )


def gen_all(names=None) -> list[Path]:
    """Write the named decks' bodies + requests. A pure function of this
    module, so re-running leaves `git status` clean (idempotency is pinned by the offline test)."""
    out_tb, out_req = TB_DIR, REQ_DIR
    out_tb.mkdir(parents=True, exist_ok=True)
    out_req.mkdir(parents=True, exist_ok=True)
    written = []
    for name in names or DECKS:
        dk = DECKS[name]()
        request = klt_request(dk)
        body = out_tb / Path(request["netlist"]).name
        body.write_text(gen_klt(dk))
        request_path = out_req / f"{dk.name}.json"
        request_path.write_text(json.dumps(request, indent=2) + "\n")
        written += [body, request_path]
    return written


# --- follow-up collection ------------------------------------------------------

def ran(corner) -> bool:
    """A report corner that produced at least one measurement value. A unit
    the fleet never returned (`lost_shard`: a refused launch, a lost job) is
    an `error` record without values; so is a job that died before ngspice."""
    return corner is not None and any(m.get("value") is not None for m in corner.get("measurements") or [])


def followup_request(dk: Deck, missing, out_dir: Path) -> dict | None:
    """Request the `missing` corner keys of `dk`, in the order given: the
    map `merged(..., missing_only=True)` leaves for the deck.
    Return None when every ratified corner is collected.

    `corners.units` runs each record exactly as given, so the batch holds
    only the missing deck/corner pairs (the deck's own request sweeps the
    Cartesian product of its corner axes) and a unit keeps the crossed
    form's `corner_id`, which is what the grader keys a corner by. Nothing
    else differs from the deck's request: same body, measurements, analysis
    and per-unit timeout. `netlist` is made relative to `out_dir`.
    """
    if not missing:
        return None
    req = klt_request(dk, corners=corner_units(missing))
    req["netlist"] = os.path.relpath(TB_DIR / Path(req["netlist"]).name, out_dir)
    return req


def write_followups(paths, out_dir=FOLLOWUP_DIR) -> list[Path]:
    """One `<out_dir>/<deck>.json` per deck that is missing corners, in deck
    priority order (`DECKS`) so `--batch-set` collects the most valuable
    decks first. Several reports of one deck merge as in `record`. A deck
    whose every corner is collected gets no request, and a stale one for a
    deck of this invocation is removed. A `*.json` for any other deck is left
    alone and refused up front, so the directory is exactly the open pairs
    of these reports or the call writes nothing."""
    decks = merged(paths, missing_only=True)
    unrelated = sorted(p.name for p in out_dir.glob("*.json") if p.stem not in decks) if out_dir.is_dir() else []
    if unrelated:
        raise SystemExit(
            f"{out_dir} holds requests this invocation does not cover ({', '.join(unrelated)}); a batch submit of "
            f"`{out_dir}/*.json` would run them too. Use an empty --out-dir (nothing was written or removed)."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name in [n for n in DECKS if n in decks]:
        dk, _, srcs, missing = decks[name]
        req = followup_request(dk, missing, out_dir)
        p = out_dir / f"{name}.json"
        if req is None:
            p.unlink(missing_ok=True)
            print(f"{name}: every corner collected in {', '.join(srcs)}")
            continue
        p.write_text(json.dumps(req, indent=2) + "\n")
        written.append(p)
        print(f"wrote {p} ({len(req['corners']['units'])} corners: {ids_text(missing.values())})")
    return written


# --- grading -------------------------------------------------------------------

PASS, FAIL, OPEN = "PASS", "FAIL", "OPEN"
_NS = 1e-9


def _crossing_series(measurement) -> tuple[list[float], list[str], bool]:
    """Return the report's own crossing times and edges, parallel and not to
    be modified, and whether KLT returned the full series."""
    xs = measurement.get("crossings") or {}
    times, edges = xs.get("times"), xs.get("edges")
    if not isinstance(times, list) or not isinstance(edges, list) or len(times) != len(edges):
        return [], [], False
    return times, edges, xs.get("truncated") is False


def _admitted_crossings(corner, dk) -> tuple[dict, list[str]]:
    """Index the last row for each requested CLK or Q name, even when that
    row lacks crossings. Exclude series with an invalid resolved voltage
    and return their diagnostics in threshold order."""
    thresholds = {name: fraction for _, name, fraction in q_probes(dk)}
    thresholds[CLK_SERIES] = CLK_FRACTION
    crossings = {m["name"]: m for m in corner.get("measurements") or [] if m["name"] in thresholds}
    invalid = []
    for name, fraction in thresholds.items():
        xs = crossings.get(name, {}).get("crossings")
        if not xs:
            continue
        expected = fraction * corner["supply_v"]["vvdd"]
        level = xs.get("level")
        if type(level) not in (int, float) or not math.isclose(level, expected):
            actual = f"{level:g} V" if type(level) in (int, float) else "missing or nonnumeric"
            invalid.append(f"{name} level {actual} (expected {expected:g} V)")
            del crossings[name]
    return crossings, invalid


def _read_windows(corner, dk, out) -> tuple[list[tuple[int, float, float, float]], float, dict]:
    """The timed reads' windows `(k, t0, t1, window_end)` from the CLK rising
    50 % series, with the transient stop `tstop` of the deck request: the
    read of cycle `k` (one of `dk.timed`) opens at `times_clk[k]` and ends at
    the next recorded rising edge, or for the last read of a complete series
    at the transient stop (`window_end` is the lesser of that edge and the
    stop). An unexpected edge count in a complete CLK series leaves the
    cycle numbering ambiguous; a truncated prefix can bound early reads,
    and a timed read it does not bound has no window. A series that bounds
    no read says why in `out["note"]`.

    Return the windows, stop and admitted crossing rows for both edge
    graders. Diagnostics for excluded series join `out["note"]`."""
    crossings, invalid = _admitted_crossings(corner, dk)
    clk_times, clk_edges, clk_complete = _crossing_series(crossings.get(CLK_SERIES, {}))
    times_clk = [t for t, direction in zip(clk_times, clk_edges) if direction == "rise"]
    next_edges = times_clk[1:]
    if clk_complete and len(times_clk) == len(dk.ops):
        next_edges.append(float("inf"))
    else:
        if clk_complete or len(times_clk) > len(dk.ops):
            next_edges = []
        out["note"] = f"{CLK_SERIES} has {len(times_clk)} recorded rising edges, need a complete series of {len(dk.ops)}"
        if not ran(corner):
            out["note"] = not_collected(corner)
    tstop = transient_stop_ns(dk) * _NS
    if invalid:
        out["note"] = "; ".join(filter(None, (out.get("note"), "invalid crossing levels: " + ", ".join(invalid))))
    windows = [(k, times_clk[k], next_edges[k], min(next_edges[k], tstop)) for k in dk.timed if k < len(next_edges)]
    return windows, tstop, crossings


def _window_hits(times, edges, complete, t0, t1, window_end, tstop) -> tuple[list[tuple[float, str]], bool]:
    """The `(time, edge)` crossings of one series (the parallel `times` and
    `edges` of `_crossing_series`) that belong to one read window, and whether
    the series covers that window. The one timestamp and coverage rule of
    both edge graders, so the CLK-to-Q delay and the Q transition of a read
    are timed on the same crossings.

    A hit is after the read's own CLK rise `t0` and before the next one `t1`,
    both exclusive, and no later than the transient stop `tstop`, which is
    inclusive where it precedes the next rise. Hits are in series order. A
    window is covered by a `complete` series, or by a prefix whose last
    timestamp reaches `window_end`. `window_end` bounds coverage, not
    selection: read through `window_end` alone, a crossing at the next CLK
    rise would be the read's. Coverage reads the full series, so that
    crossing can establish it while belonging to neither read."""
    hits = [(t, e) for t, e in zip(times, edges) if t0 < t < t1 and t <= tstop]
    return hits, complete or (bool(times) and times[-1] >= window_end)


def _finalize_edges(out: dict, proven: int) -> dict:
    """Close an edge grader's result: set `unmeasured`, the expected edges
    less the timed (`arcs`), the `proven` edge failures of the grader's own
    kind and the `missing` ones, and the final `status`. The one verdict
    rule of `grade_clkq` (which supplies its glitch count) and `grade_slew`
    (its ambiguity count): a proven failure -- a bad functional sample, a
    `proven` edge or a `missing` crossing -- is FAIL even when other
    evidence is unavailable; only then does missing evidence (an OPEN
    functional grade or an unmeasured edge) make the corner OPEN, and PASS
    needs every edge timed."""
    out["unmeasured"] = out["arcs_expected"] - out["arcs"] - proven - out["missing"]
    functional = out["functional"]
    if functional["words_bad"] or proven or out["missing"]:
        out["status"] = FAIL
    elif functional["status"] == OPEN or out["unmeasured"]:
        out["status"] = OPEN
    else:
        out["status"] = PASS
    return out


def _widen(span, x: float) -> tuple[float, float]:
    """The `(min, max)` span with `x` admitted; None is the empty span."""
    return (x, x) if span is None else (min(span[0], x), max(span[1], x))


def grade_clkq(corner, dk) -> dict:
    """Rising-edge CLK-to-Q of one corner, from the crossing series.

    Timed cycle `k` is the read whose expected word is `ops[k][6]`; every Q
    bit must cross 50 % of VDD in that word's direction inside the read's own
    cycle, up to the next measured CLK rise or the transient stop in the
    deck request (`_window_hits`, the crossing rule of both edge graders).
    `rise` / `fall` span the last crossing delays over every timed bit and
    read and `rise_first` / `fall_first` the first, each `(min, max)` in ns,
    or None with no timed edge in that direction.
    A returned CLK prefix bounds reads between its recorded edges. A Q
    prefix covers crossings through its last timestamp. Within a bounded
    read, a wrong-way crossing proves a glitch and a fully covered window
    without a crossing proves a missing arc. Other incomplete arcs are
    unmeasured. Every CLK and Q series is admitted against the resolved
    voltage klt reports for it (`_read_windows`): one at a missing or
    incorrect voltage cannot establish crossings at the requested threshold
    and leaves its arcs unmeasured, the diagnostic in `note`. Proven
    failures, including bad functional samples, take precedence over
    unmeasured evidence.
    """
    functional = grade_ops_corner(corner, dk.ops)
    out = {
        "functional": functional,
        "rise": None,
        "fall": None,
        "rise_first": None,
        "fall_first": None,
        "arcs_expected": timed_edges(dk),
        "arcs": 0,
        "multi": 0,
        "missing": 0,
        "glitches": [],
    }
    windows, tstop, crossings = _read_windows(corner, dk, out)
    q_mid = [_crossing_series(crossings.get(q_series(b, 0.5), {})) for b in range(32)]
    for k, t0, t1, window_end in windows:
        direction = "rise" if dk.ops[k][6] == DATA_T else "fall"
        for b, series in enumerate(q_mid):
            hits, covered = _window_hits(*series, t0, t1, window_end, tstop)
            if any(e != direction for _, e in hits):
                out["glitches"].append((k, b, [(e, round((t - t0) / _NS, 3)) for t, e in hits]))
            elif not covered:
                continue
            elif not hits:
                out["missing"] += 1
            else:
                out["arcs"] += 1
                out["multi"] += len(hits) > 1
                out[direction] = _widen(out[direction], (hits[-1][0] - t0) / _NS)
                first = direction + "_first"
                out[first] = _widen(out[first], (hits[0][0] - t0) / _NS)
    out["glitch"] = len(out["glitches"])
    return _finalize_edges(out, out["glitch"])


def grade_slew(corner, dk) -> dict:
    """The Q transition times of one corner, from the crossing series.

    The timed reads' windows, the admission of every CLK and Q series
    against its resolved voltage and the selection of a window's crossings
    (`_window_hits`) are `grade_clkq`'s. In a window a Q bit's edge is one
    crossing of each level of `dk.levels` (10 %, 50 % and 90 % of
    the corner's own VDD), in the read's direction and in strict time order --
    10 %, 50 %, 90 % for a rise, the reverse for a fall. The edge's
    transition is t90 - t10 for a rise and t10 - t90 for a fall. Its delay
    is the 50 % crossing after the CLK edge, both in ns. `rise` / `fall` span
    the paired transitions over every bit and read and `rise_delay` /
    `fall_delay` their delays, each `(min, max)`, or None with no paired edge
    in that direction. Within a bounded read a wrong-way crossing, a
    second crossing of a level or crossings out of order prove an
    `ambiguous` edge (`ambiguities` lists each with its crossings); a
    fully covered window without a crossing of some level proves a
    `missing` one; other incomplete series leave the edge `unmeasured`.
    Proven failures, including bad functional samples, take precedence over
    unmeasured evidence.
    """
    functional = grade_ops_corner(corner, dk.ops)
    out = {
        "functional": functional,
        "rise": None,
        "fall": None,
        "rise_delay": None,
        "fall_delay": None,
        "arcs_expected": timed_edges(dk),
        "arcs": 0,
        "missing": 0,
        "ambiguities": [],
    }
    windows, tstop, crossings = _read_windows(corner, dk, out)
    q_levels = [[_crossing_series(crossings.get(q_series(b, f), {})) for f in dk.levels] for b in range(32)]

    def ambiguous(k, b, t0, per_level):
        out["ambiguities"].append(
            (k, b, [(f, e, round((t - t0) / _NS, 3)) for f, (hits, _covered) in zip(dk.levels, per_level) for t, e in hits])
        )

    for k, t0, t1, window_end in windows:
        direction = "rise" if dk.ops[k][6] == DATA_T else "fall"
        for b in range(32):
            per_level = [_window_hits(*series, t0, t1, window_end, tstop) for series in q_levels[b]]
            if any(e != direction for hits, _covered in per_level for _, e in hits) or any(len(hits) > 1 for hits, _covered in per_level):
                ambiguous(k, b, t0, per_level)
                continue
            # An observed order violation is conclusive even if a series ends
            # early or a third threshold has no crossing in this window.
            times = [hits[0][0] for hits, _covered in per_level if hits]
            in_edge_order = times if direction == "rise" else times[::-1]
            if any(left >= right for left, right in zip(in_edge_order, in_edge_order[1:])):
                ambiguous(k, b, t0, per_level)
                continue
            if any(covered and not hits for hits, covered in per_level):
                out["missing"] += 1
                continue
            if not all(covered for _hits, covered in per_level):
                continue
            out["arcs"] += 1
            t10, t50, t90 = times
            out[direction] = _widen(out[direction], (t90 - t10 if direction == "rise" else t10 - t90) / _NS)
            delay = direction + "_delay"
            out[delay] = _widen(out[delay], (t50 - t0) / _NS)
    out["ambiguous"] = len(out["ambiguities"])
    return _finalize_edges(out, out["ambiguous"])


def grade_arc(corner, dk) -> dict:
    """Every trial of one arc deck at one corner: {(sig, mode, kind): {off: status}}.

    The corner's scalar samples are indexed once, by name, through the
    shared reader `klt_bench.measurement_values` (#906): a sample the report
    carries under a repeated name, or with a malformed or non-finite value,
    is unavailable whichever copy is last, so no verdict depends on row
    order. A trial's verdict is its result sample; a precondition sample
    that is not PASS makes the trial OPEN (the miss outcome it must be told
    apart from was not established), never FAIL. An unmeasured sample is
    OPEN. A per-bit trial grades bit `i` as the trial of offset `bit_offs[i]`
    from that bit's own sample: PASS iff it reads the level a captured bit
    reads back at (the trial's `reads`) and is defined -- strictly above
    0.8 x VDD for a trial that writes ones, strictly below 0.2 x VDD for one
    that writes zeros (a sample in the band 0.2..0.8 x VDD is undefined and
    fails either) -- never from the deck-wide undefined count.
    """
    vdd = corner["supply_v"]["vvdd"]
    vals = measurement_values(corner)

    def word_status(k):
        return grade_ops_words([word_row(vals, k, dk.ops[k][6], vdd)])["status"]

    maps, pre_bad = {}, 0
    for t in dk.trials:
        cells = maps.setdefault((t["sig"], t["mode"], t["kind"]), {})
        pre_ok = all(word_status(k) == PASS for k in t["pre"])
        pre_bad += not pre_ok
        if t["bit_offs"] is None:
            k = t["result"]
            cells[t["off"]] = word_status(k) if pre_ok else OPEN
            continue
        if not pre_ok:
            cells.update(dict.fromkeys(t["bit_offs"], OPEN))
            continue
        expected_level = "high" if t["reads"] else "low"
        for b, off in enumerate(t["bit_offs"]):
            v = vals.get(f"q{b}_op{t['result']}")
            if v is None:
                cells[off] = OPEN
            else:
                cells[off] = PASS if level(v, vdd) == expected_level else FAIL
    return {"maps": maps, "pre_bad": pre_bad}


def sweep_status(g: dict) -> str:
    """One corner's arc-deck status: PASS when every trial of every sweep was
    measured (its precondition held and its Q sample is defined), else OPEN.
    The FAIL entries a sweep finds are its result and live in the maps."""
    return OPEN if g["pre_bad"] or any(OPEN in m.values() for m in g["maps"].values()) else PASS


def fold(cells: dict, kind: str) -> dict:
    """Reduce one sweep's {off: status} to its bracket.

    Setup sweep (the input arrives at `off`): the latest passing arrival with
    every earlier arrival passing (`pass`) is the guaranteed setup; the next
    grid point (`fail`) is the first failure. Hold sweep (the input leaves at
    `off`): the earliest passing departure with every later departure passing
    is the guaranteed hold; the grid point below it is the last failure.
    Sentinels, never dropped: `floor` (every swept offset passes: the
    boundary lies beyond the grid's easy end), `ceiling` (every swept offset
    fails), `unresolved` (the easy-end offset fails but a later one passed or
    was not measured, so no ceiling is claimed) and OPEN (an unmeasured
    offset sits where the boundary would be read). A PASS or an unmeasured
    offset beyond the first failure is kept in `note`, not smoothed.
    """
    easy = iter(sorted(cells, reverse=kind != "setup"))
    star, first_bad = None, None
    for o in easy:
        if cells[o] == PASS:
            star = o
        else:
            first_bad = o
            break
    if first_bad is None:
        return {"kind": "floor", "pass": None, "fail": None, "note": ""}
    passes, opens = [], []
    for o in easy:  # resumes beyond the first nonpassing offset
        if cells[o] == PASS:
            passes.append(o)
        elif cells[o] == OPEN:
            opens.append(o)
    note = []
    if passes:
        note.append("non-monotonic: PASS at " + ", ".join(f"{o:+g}" for o in passes))
    if opens:
        note.append("unmeasured at " + ", ".join(f"{o:+g}" for o in opens))
    if star is None:
        if cells[first_bad] == OPEN:
            return {"kind": OPEN, "pass": None, "fail": None, "note": "; ".join(["first swept offset unmeasured"] + note)}
        if passes or opens:  # not every swept offset failed: no ceiling claim
            return {"kind": "unresolved", "pass": None, "fail": first_bad, "note": "; ".join(note)}
        return {"kind": "ceiling", "pass": None, "fail": first_bad, "note": ""}
    if cells[first_bad] == OPEN:
        return {"kind": OPEN, "pass": star, "fail": None, "note": "; ".join(["unmeasured at the next grid point"] + note)}
    return {"kind": "bracket", "pass": star, "fail": first_bad, "note": "; ".join(note)}


def _sz(x: float) -> str:
    """Signed 2-decimal text without a signed zero."""
    return f"{x:+.2f}" if round(x, 2) else "0.00"


def bracket_text(f: dict, kind: str) -> str:
    """One folded sweep as text, e.g. `-0.25 < T_su <= 0.00 ns` (the closed end
    is the measured pass bound: -pass for setup, pass for hold). A
    non-monotonic or unmeasured offset beyond the bracket rides along in
    square brackets."""
    if f["kind"] == "bracket":
        p, x = f["pass"], f["fail"]
        txt = f"{_sz(-x)} < T_su <= {_sz(-p)} ns" if kind == "setup" else f"{_sz(x)} < T_h <= {_sz(p)} ns"
        return f"{txt} [{f['note']}]" if f["note"] else txt
    if f["kind"] == "floor":
        return "passes at every swept offset (boundary beyond the grid)"
    if f["kind"] == "ceiling":
        return f"fails at every swept offset (from {f['fail']:+g} ns)"
    if f["kind"] == "unresolved":
        return f"fails at {f['fail']:+g} ns, not at every swept offset ({f['note']})"
    return f"OPEN ({f['note']})"


def map_text(cells: dict) -> str:
    return " ".join(f"{o:+g}:{s[0]}" for o, s in sorted(cells.items()))


DUPLICATE = "duplicate corner in report"


def duplicate_note(n: int) -> str:
    """The diagnostic of a corner the report carries `n` times, the same text
    in `check-klt` and in the record's tables."""
    return f"{DUPLICATE}, {n} rows"


DUPLICATE_KEY = "duplicate_rows"  # marks the stand-in for a corner a report carries repeatedly


def _selected_corner(rows: list[dict]) -> dict:
    """Keep a measured row for grading. For an uncollected corner, retain only
    the duplicate count or diagnostics so all-null measurements can be freed."""
    if len(rows) > 1:
        return {DUPLICATE_KEY: len(rows)}
    row = rows[0]
    if ran(row):
        return row
    return {key: row[key] for key in ("diagnostics", DUPLICATE_KEY) if key in row}


def not_collected(corner) -> str:
    """`not collected (<diagnostic codes>)` for a report corner that holds
    no values, `not collected` when no report carries the corner at all."""
    if corner is None:
        return "not collected"
    if DUPLICATE_KEY in corner:
        return duplicate_note(corner[DUPLICATE_KEY])
    codes = ", ".join(sorted({d.get("code", "?") for d in corner.get("diagnostics") or []}))
    return f"not collected ({codes})" if codes else "not collected"


def _merge_report(path, decks: dict, ids_by_key: dict, missing_only: bool) -> None:
    """Keep the decoded report and its corner index local to this call so
    unselected rows can be released before the next decode. A report passed
    as a dictionary has no path, so its source is named by its deck and its
    one-based place among that deck's reports. With `missing_only` the deck's
    fourth field starts as every ratified corner and loses each one a report
    measures, so no row outlives the call."""
    in_memory = isinstance(path, dict)
    rep = path if in_memory else json.loads(Path(path).read_text())
    m = re.search(r"tb_macro_timing_(\w+)\.klt\.spice", rep.get("netlist", {}).get("path", ""))
    if not m:
        raise ValueError(f"report is not a macro-timing deck: {rep.get('netlist')}")
    name = m.group(1)
    report_identity = (rep.get("environment") or {}).get("netlist_identity")
    if name not in decks:
        decks[name] = (DECKS[name](), report_identity, [], dict(ids_by_key) if missing_only else {})
    _, first_identity, srcs, picked = decks[name]
    src = f"in-memory {name} report {len(srcs) + 1}" if in_memory else str(path)
    if report_identity != first_identity:
        raise ValueError(
            f"{src} and {srcs[0]} are both `{name}` reports but declare different netlist identities "
            f"({report_identity} vs {first_identity}): they measured different circuits and cannot merge"
        )
    srcs.append(src)
    index = index_corners(rep["corners"])
    for key, cid in ids_by_key.items():
        rows = index.get(key)
        if not rows:
            continue
        if missing_only:
            # Here `picked` holds the keys still to retry: a measured row settles one.
            if key in picked and ran(_selected_corner(rows)):
                del picked[key]
            continue
        prev = picked.get(cid)
        # Keep the latest attempt until a report supplies a value.
        if prev is None or not ran(prev[1]):
            picked[cid] = (len(srcs) - 1, _selected_corner(rows))


def merged(paths, missing_only: bool = False) -> dict[str, tuple[Deck, str | None, list[str], dict]]:
    """The decks of `paths` in first-seen order as `{name: (dk, ident,
    srcs, picked)}`: the deck, the netlist identity its first report
    declares, the report paths in input order and, per ratified corner id,
    the report and corner it is read from (`picked[cid] == (report index,
    corner)`, an index into `srcs`). A report given as a decoded dictionary
    is listed as `in-memory <deck> report <n>`, `n` counting that deck's
    reports from one.

    Several reports of one deck -- a campaign and the follow-up that
    re-collected what the fleet lost -- grade as one table: a corner is read
    from the first report that has values for it, so a re-collected corner
    never duplicates its campaign row and a corner only the campaign carries
    keeps its verdict. A corner no report has values for keeps only the
    diagnostic from the last report that carries it.

    Reports of one deck must declare the same netlist identity; a mismatch
    raises `ValueError` before any corner is selected, so `followup`,
    `check-klt` and `record` all refuse to mix circuit revisions. Only the
    selected corner rows outlive a report: the deck is built once per deck
    name and a decoded report is dropped once its corners are selected.

    `missing_only=True` is what a follow-up needs and all it keeps: in place
    of `picked`, the ratified corners no report has values for, as
    `{corner key: corner id}` in matrix order. The same selection decides
    it, so a duplicated or valueless row leaves its corner missing. Every
    report is still read for the identity check and the source list, even
    once nothing is missing.
    """
    decks: dict[str, tuple[Deck, str | None, list[str], dict]] = {}
    ids_by_key = matrix_key_ids()
    for path in paths:
        _merge_report(path, decks, ids_by_key, missing_only)
    return decks


def _range_suffix(grade: dict, rise_min_key: str, fall_min_key: str, fallback: str) -> str:
    """Format both edge ranges and any diagnostic for a check-klt result line."""
    rise, fall = grade["rise"], grade["fall"]
    if not rise or not fall:
        return " " + grade.get("note", fallback)
    span = (
        f" rise[min {grade[rise_min_key][0]:.3f} .. max {rise[1]:.3f}]"
        f" fall[min {grade[fall_min_key][0]:.3f} .. max {fall[1]:.3f}] ns"
    )
    return f"{span} {grade['note']}" if grade.get("note") else span


def check_klt(reports) -> int:
    """Grade each deck's report(s); RESULT lines in the repo convention.
    Exit 1 on any FAIL, 2 if only OPEN rows remain, 0 if every corner passed."""
    fail = open_ = 0
    reports = [reports] if isinstance(reports, (str, Path, dict)) else list(reports)
    for name, (dk, _, srcs, picked) in merged(reports).items():
        deck_fail = deck_open = 0
        for cid in corner_ids():
            _, c = picked.get(cid, (None, None))
            if not ran(c):
                print(f"RESULT: {cid} {name} OPEN ({not_collected(c)})")
                deck_open += 1
                continue
            g = grade_deck(c, dk)
            st = g["status"]
            if is_slew(name):
                extra = _range_suffix(g, "rise", "fall", "no paired edges")
                print(
                    f"RESULT: {cid} {name} {st} (paired={g['arcs']}/{g['arcs_expected']}"
                    f" ambiguous={g['ambiguous']} missing={g['missing']}"
                    f" unmeasured={g['unmeasured']} words_bad={g['functional']['words_bad']}{extra})"
                )
                for k, b, xs in g["ambiguities"]:
                    crossings = ",".join(f"{f:.0%}{e}@{t:+.3f}ns" for f, e, t in xs)
                    print(f"RESULT: {cid} {name} ambiguous cycle={k} Q[{b}] crossings={crossings}")
            elif name.startswith("clkq"):
                extra = _range_suffix(g, "rise_first", "fall_first", "no timed arcs")
                print(
                    f"RESULT: {cid} {name} {st} (arcs={g['arcs']}/{g['arcs_expected']}"
                    f" multi_crossing={g['multi']} glitch={g['glitch']} missing={g['missing']}"
                    f" unmeasured={g['unmeasured']} words_bad={g['functional']['words_bad']}{extra})"
                )
                for k, b, xs in g["glitches"]:
                    print(f"RESULT: {cid} {name} glitch cycle={k} Q[{b}] crossings=" + ",".join(f"{e}@{t:+.3f}ns" for e, t in xs))
            else:
                for (sig, mode, kind), cells in g["maps"].items():
                    bracket = g["folded"][(sig, mode, kind)]
                    print(f"RESULT: {cid} {name} {sig}/{mode}/{kind} [{map_text(cells)}] -> {bracket_text(bracket, kind)}")
                print(f"RESULT: {cid} {name} {st} (precondition_misses={g['pre_bad']})")
            deck_fail += st == FAIL
            deck_open += st == OPEN
        fail += deck_fail > 0
        open_ += deck_open > 0
        print(
            f"RESULT: {name} = {'FAIL' if deck_fail else 'OPEN' if deck_open else 'PASS'}"
            f" over {len(corner_ids())} corners from {len(srcs)} report{'s' if len(srcs) != 1 else ''}"
        )
    return 1 if fail else 2 if open_ else 0


# --- record --------------------------------------------------------------------

def _mm(span):
    return f"{span[0]:.3f}..{span[1]:.3f}" if span else "n/a"


def _cell(first, last) -> str:
    """`min..max` over every bit and cycle of the last crossing, with the first
    crossing's span in front when it differs (a latch can cross twice)."""
    f, span = _mm(first), _mm(last)
    return span if f == span else f"{f} / {span}"


COVERAGE_HEAD = [
    "Each bracket below is a measurement of the pin transitions listed here and nothing wider; a",
    "bound is not a bus-wide or polarity-wide guarantee unless the row says it was measured.",
    "",
    "| Arc | Exercised transition | Not exercised (no measurement) |",
    "|---|---|---|",
]
# One row per arc family with the decks that measure it. A record prints the
# rows of the decks it grades, in this order: the two #559 collections grade
# every #559 family, so re-rendering their reports prints the four rows
# their records carry, and a record that adds a deck states that deck's row.
COVERAGE_ROWS = [
    (
        ("arc_a_r", "arc_a_w"),
        "| `A` (read, write) | the whole address moves `0xA7 <-> 0x3C` as a group; XOR `0x9B`, so only `A[0]`, `A[1]`, `A[3]`, `A[4]`, `A[7]` transition | `A[2]`, `A[5]`, `A[6]` never transition in these trials; single-bit address changes; other address pairs |",
    ),
    (
        ("arc_cen_r", "arc_cen_w", "arc_gwen_r", "arc_gwen_w"),
        "| `CEN`, `GWEN` | setup: arrives at the capturing level (`CEN` falls, `GWEN` read rises / write falls); hold: leaves it | the opposite polarity of each |",
    ),
    (
        ("arc_d",),
        "| `D` (write) | setup: `D[i]` rises `0 -> 1` at grid offset `i`; hold: `D[i]` falls `1 -> 0` at grid offset `i`; one offset per bit | `D` setup of a falling input, `D` hold of a rising input; one offset per bit, so a bit's offset and its bit position are confounded and bit-to-bit equivalence is not shown |",
    ),
    (
        ("arc_wen",),
        "| `WEN` (write) | setup: `WEN[i]` falls `1 -> 0` (enables the write) at grid offset `i`; hold: `WEN[i]` rises `0 -> 1` at grid offset `i`; one offset per bit | the opposite polarity of each; bit-to-bit equivalence as for `D` |",
    ),
    (
        ("arc_d_zero",),
        "| `D` (write, capturing 0) | setup: `D[i]` falls `1 -> 0` at grid offset `i`; hold: `D[i]` rises `0 -> 1` at grid offset `i`; the word holds all ones before each sweep (read back, the sweep's precondition) and a captured bit reads back 0; one offset per bit | `D` setup of a rising input and `D` hold of a falling input (the `D` (write) arc of `arc_d`); one offset per bit, so a bit's offset and its bit position are confounded and bit-to-bit equivalence is not shown |",
    ),
]


def coverage_lines(names) -> list[str]:
    """The exercised-patterns table of a record that grades the decks
    `names`: the header and the row of every arc family one of them measures."""
    return COVERAGE_HEAD + [row for decks, row in COVERAGE_ROWS if any(d in names for d in decks)] + [""]


def envelope_lines(arc_decks) -> list[str]:
    """Summarize each sweep from the folded rows in the per-corner tables.
    Only complete corners count. Clean brackets set the ranges and the
    remaining complete corners count as `other`."""

    def signed_span(span) -> str:
        return f"{_sz(span[0])} .. {_sz(span[1])}" if span else "n/a"

    rows = ["| Deck | Arc | Sweep | corners bracketed | closed end (ns) range | open end (ns) range | other (sentinel / OPEN / noted) |", "|---|---|---|---|---|---|---|"]
    for name, sweeps, corner_rows, _ in arc_decks:
        for key in sweeps:
            sign = -1 if key[2] == "setup" else 1
            closed = opened = None
            complete = bracketed = 0
            for g in corner_rows.values():
                if g is None or g["status"] != PASS:
                    continue
                complete += 1
                f = g["folded"][key]
                if f["kind"] == "bracket" and not f["note"]:
                    bracketed += 1
                    closed = _widen(closed, sign * f["pass"])
                    opened = _widen(opened, sign * f["fail"])
            rows.append(
                f"| `{name}` | {ARC_TITLE[key[:2]]} | {key[2]} | {bracketed} of {complete} complete"
                f" | {signed_span(closed)} | {signed_span(opened)} | {complete - bracketed} |"
            )
    return rows


def ids_text(cids) -> str:
    return ", ".join(f"`{c}`" for c in cids) if cids else "none"


def source_lines(decks, graded) -> list[str]:
    """Per deck, every report with the corners it supplies, then the corners
    no report has values for, grouped by the latest attempt's diagnostic. A
    deck whose every corner was collected says `none` in that column.
    `graded` is `record_markdown`'s rows; each entry's deck name looks up its
    reports in `decks`, and the output follows `graded` order. A corner named
    in its `errs` was not collected, for that diagnostic."""
    rows = ["| Deck | Report | Corners read from it | Not collected |", "|---|---|---|---|"]
    for name, _, corner_rows, errs in graded:
        _, _, srcs, picked = decks[name]
        got, lost = [[] for _ in srcs], {}
        for cid in corner_rows:
            (lost.setdefault(errs[cid], []) if cid in errs else got[picked[cid][0]]).append(cid)
        for src, cids in zip(srcs, got):
            rows.append(f"| `{name}` | `{src}` | {len(cids)}: {ids_text(cids)} | -- |")
        for why, cids in lost.items():
            rows.append(f"| `{name}` | -- | 0 | {len(cids)} {why}: {ids_text(cids)} |")
        if not lost:
            rows.append(f"| `{name}` | -- | 0 | none |")
    return rows


def grade_deck(corner, dk: Deck) -> dict:
    """One collected corner's grade for its deck family: the Q transitions of
    a transition deck, the CLK-to-Q delays of a delay deck, an arc deck's
    sweeps with their folded brackets."""
    if is_slew(dk.name):
        return grade_slew(corner, dk)
    if dk.name.startswith("clkq"):
        return grade_clkq(corner, dk)
    g = grade_arc(corner, dk)
    return dict(g, status=sweep_status(g), folded={key: fold(cells, key[2]) for key, cells in g["maps"].items()})


def _words(g: dict) -> str:
    f = g["functional"]
    return f"{f['status']} (bad={f['words_bad']}, undefined={f['undefined_bits']}, unmeasured={f['unmeasured_bits']})"


def _verdict(g: dict) -> str:
    return f"{g['status']} ({g['note']})" if g.get("note") else g["status"]


def slew_table(dk: Deck, rows: dict, errs: dict) -> list[str]:
    """One transition deck's per-corner table: the span of every paired
    edge's transition (elapsed time between 10 % and 90 %) and of the same
    edges' 50 % delays, the edge counts that keep a corner from a clean PASS, and the
    verdict. `min..max` runs over every paired bit and read; a corner with
    no paired edge prints `n/a` and its note."""
    n = timed_edges(dk)
    out = ["| " + " | ".join(SLEW_HEAD) + " |", "|" + "---|" * len(SLEW_HEAD)]
    for cid, g in rows.items():
        if g is None:
            out.append(f"| `{cid}` | {errs[cid]} | n/a | n/a | n/a | n/a | 0/{n} | 0 | n/a | n/a | OPEN |")
            continue
        out.append(
            f"| `{cid}` | {_words(g)} | {_mm(g['rise'])} | {_mm(g['fall'])} | {_mm(g['rise_delay'])} | {_mm(g['fall_delay'])}"
            f" | {g['arcs']}/{g['arcs_expected']} | {g['ambiguous']} | {g['missing']} | {g['unmeasured']} | {_verdict(g)} |"
        )
    return out + [""]


def record_markdown(paths, pulse_widths: bool = True) -> str:
    """The result tables of the graded reports, in record order (the 27-corner
    matrix order). The source of every corner, one CLK-to-Q table per load,
    one transition table per transition deck, one setup/hold table per arc
    deck, then every sweep's raw pass/fail map so nothing is smoothed.
    `grade_deck` derives the sweep status and folded brackets once per arc
    corner. The envelope and per-corner tables use those fields, and the
    raw-map table uses the same grade's maps.
    `pulse_widths=False` leaves out the reused `CLK` width table, for a
    record that adds arcs to an earlier one and does not restate it."""
    cids = corner_ids()
    decks = merged(paths)
    out, graded = [], []
    for name, (dk, _, _, picked) in decks.items():
        rows, errs = {}, {}
        for cid in cids:
            c = picked.get(cid, (None, None))[1]
            rows[cid] = grade_deck(c, dk) if ran(c) else None
            if rows[cid] is None:
                errs[cid] = not_collected(c)
        graded.append((name, dk, rows, errs))
    out.append("#### Sources (the report every corner is read from)\n")
    out.append("Several reports of one deck (a campaign and the follow-up that re-collected what it lost) grade as one table: each corner is read from the first report that has values for it. Not collected: no report has values for the corner; the diagnostic is the latest attempt's.\n")
    out += source_lines(decks, graded)
    out.append("")
    arc_decks = []
    for name, dk, rows, errs in graded:
        if is_slew(name):
            out.append(f"#### `{name}` -- Q load {dk.qload} fF per bit\n")
            out += slew_table(dk, rows, errs)
            continue
        if not name.startswith("clkq"):
            # The deck declares the sweeps even when no corner was collected.
            sweeps = list(dict.fromkeys((t["sig"], t["mode"], t["kind"]) for t in dk.trials))
            arc_decks.append((name, sweeps, rows, errs))
            continue
        out.append(f"#### `{name}` -- Q load {dk.qload} fF per bit\n")
        out.append("| " + " | ".join(CLKQ_HEAD) + " |")
        out.append("|" + "---|" * len(CLKQ_HEAD))
        for cid, g in rows.items():
            if g is None:
                out.append(f"| `{cid}` | {errs[cid]} | n/a | n/a | 0/{timed_edges(dk)} | 0 | 0 | n/a | n/a | OPEN |")
                continue
            out.append(
                f"| `{cid}` | {_words(g)} | {_cell(g['rise_first'], g['rise'])} | {_cell(g['fall_first'], g['fall'])}"
                f" | {g['arcs']}/{g['arcs_expected']} | {g['multi']} | {g['glitch']} | {g['missing']} | {g['unmeasured']} | {_verdict(g)} |"
            )
        out.append("")
    if all(is_slew(name) for name, *_ in graded):
        # A transition-only collection states nothing about the arcs or the
        # reused pulse widths; its record is its sources and its tables.
        return "\n".join(out)
    out.append(f"#### {EXERCISED_SECTION}\n")
    out += coverage_lines(decks)
    out.append("#### Measured envelope over the corners (derived from the graded rows below)\n")
    out.append("Closed end: `-pass` for setup (`T_su <=`), `pass` for hold (`T_h <=`); open end: the first failing grid point, same sign. Only complete corners (every trial measured) with a clean bracket are ranged.\n")
    out += envelope_lines(arc_decks)
    out.append("")
    for name, sweeps, rows, errs in arc_decks:
        arcs = list(dict.fromkeys(key[:2] for key in sweeps))
        out.append(f"#### `{name}`\n")
        out.append("`T_su` / `T_h` in ns against the `CLK` rising 50 % crossing; a bracket's closed end is the measured pass bound for the exercised pattern only (see the exercised-patterns section), a bracket note in square brackets is a non-monotonic or unmeasured offset, a sentinel is an explicit non-result. Sweep: `complete` when every trial was measured.\n")
        head = "| Corner | sweep | " + " | ".join(c for arc in arcs for c in arc_columns(*arc)) + " |"
        out.append(head)
        out.append("|---|---|" + "---|---|" * len(arcs))
        for cid in rows:
            if rows[cid] is None:
                row = decks[name][3].get(cid, (None, {}))[1]  # {}: no report carries the corner
                text = DUPLICATE if DUPLICATE_KEY in row else "not collected"
                out.append(f"| `{cid}` | {errs[cid]} | " + " | ".join([text] * (2 * len(arcs))) + " |")
                continue
            g = rows[cid]
            st = g["status"]
            how = "complete" if st == PASS else f"{st.lower()} (precondition misses {g['pre_bad']})"
            cells = []
            for sig, mode in arcs:
                for kind in ("setup", "hold"):
                    cells.append(bracket_text(g["folded"].get((sig, mode, kind)) or fold({}, kind), kind))
            out.append(f"| `{cid}` | {how} | " + " | ".join(cells) + " |")
        out.append("")
        out.append(f"Raw pass/fail maps of `{name}` (`offset:status`, P pass, F fail, O open/unmeasured):\n")
        out.append("| Corner | sweep | map |")
        out.append("|---|---|---|")
        for cid, g in rows.items():
            if g is None:
                continue
            for key, cells in g["maps"].items():
                out.append(f"| `{cid}` | {'/'.join(key)} | `{map_text(cells)}` |")
        out.append("")
    if pulse_widths:
        out.append(f"#### {PULSE_REUSE_SECTION}\n")
        out += pulse_width_table()
        out.append("")
    return "\n".join(out)


# The pulse sweep's record of reference: the one shared pin (#939), resolved
# against the repository root; the Liberty generator's default is the same path.
PULSE_RECORD = REPO_ROOT / PULSE_RECORD_REL
_PULSE_CODE_CELL = re.compile(r"`([^`]+)`")


def pulse_width_table(path: str | Path = PULSE_RECORD) -> list[str]:
    """The external CLK high/low limits of the ratified 27-corner functional
    pulse sweep (`sim/min-clock-pulse`), re-keyed to the `sim/` corner ids.
    Reused, not re-run: that sweep uses this bench's reduced array, 20 fF
    bit-line stand-ins, 20 fF `Q` load and 0.1 ns input ramps, at 2 ns
    resolution with a 4 ns floor.

    The rows are the record's `Result` table under its pulse header, read by
    the same lookup the Liberty generator uses (#772); a row anywhere else in
    the document is not the sweep's result. Which corners the table holds,
    what each is called here and in what order they print come from the
    ratified matrix (`corner_matrix`), never from the record (#585). The
    record labels a corner as `klt sim` reported it -- process, supply to the
    millivolt, temperature, `ff/2.970V/-40C`, spelled by `klt_bench.report_label`
    -- and each row's whole label is looked up among the labels the matrix
    owner expects. Exactly one row per expected label: a duplicate, a missing
    or an unexpected label is refused, so no bound can be filed under another
    corner or replace the corner's own row."""
    from corner_matrix import corner_id, corners

    corner_of = {report_label(p, v, t): corner_id(p, t, v) for p, t, v in corners()}
    rows = {}
    for label, hi, hmap, lo, lmap in pulse_result_rows(Path(path).read_text(), str(path)):
        m = _PULSE_CODE_CELL.fullmatch(label)
        if not m:
            raise RecordError(f"{path}: pulse corner cell is not a quoted label: {label!r}")
        for axis, width, sweep_map in (("high", hi, hmap), ("low", lo, lmap)):
            if not width:
                raise RecordError(f"{path}: {label}: empty {axis} width")
            quoted = _PULSE_CODE_CELL.fullmatch(sweep_map)
            if not quoted or not quoted.group(1).strip():
                raise RecordError(f"{path}: {label}: {axis} map must contain a nonempty backtick-delimited value")
        rows.setdefault(m.group(1), []).append((hi, hmap, lo, lmap))
    faults = [
        f"{what}: {labels}"
        for what, labels in (
            ("duplicate", sorted(k for k, r in rows.items() if len(r) > 1)),
            ("missing", [k for k in corner_of if k not in rows]),
            ("unexpected", sorted(k for k in rows if k not in corner_of)),
        )
        if labels
    ]
    if faults:
        raise ValueError(f"pulse rows in {path} do not match the ratified corner matrix ({'; '.join(faults)})")
    body = []
    for source, cid in corner_of.items():
        hi, hmap, lo, lmap = rows[source][0]
        body.append(f"| `{cid}` | {hi} | {hmap} | {lo} | {lmap} |")
    return ["| " + " | ".join(PULSE_REUSE_HEAD) + " |", "|" + "---|" * len(PULSE_REUSE_HEAD)] + body


def record(paths, pulse_widths: bool = True) -> int:
    print(record_markdown(paths, pulse_widths))
    return 0



if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    gk = sub.add_parser("gen-klt", help="write the decks' bodies + requests")
    gk.add_argument("--decks", help="comma-separated deck names (default: every deck)")
    ck = sub.add_parser("check-klt", help="grade one deck's klt sim reports (a campaign and its follow-ups grade as one)")
    ck.add_argument("reports", nargs="+")
    rc = sub.add_parser("record", help="corner-indexed markdown tables from graded reports")
    rc.add_argument("reports", nargs="+")
    rc.add_argument(
        "--no-pulse-widths",
        action="store_true",
        help="leave out the reused CLK high / low width table (a record that adds arcs to an earlier one does not restate it)",
    )
    fu = sub.add_parser("followup", help="write a request per deck holding only the corners its report did not collect")
    fu.add_argument("reports", nargs="+")
    fu.add_argument("-o", "--out-dir", default=str(FOLLOWUP_DIR), help=f"where the requests go (default: {FOLLOWUP_DIR})")
    a = ap.parse_args()
    if a.cmd == "gen-klt":
        for p in gen_all(a.decks.split(",") if a.decks else None):
            print(f"wrote {p}")
    elif a.cmd == "check-klt":
        sys.exit(check_klt(a.reports))
    elif a.cmd == "followup":
        write_followups(a.reports, Path(a.out_dir))
    else:
        sys.exit(record(a.reports, not a.no_pulse_widths))
