#!/usr/bin/env python3
"""Macro pin timing at the external pins of the 256 x 32 1RW SRAM (issue #559).

    timing.py gen-klt [--decks clkq_c20,...]     # bodies + requests + DUT copy,
                                                 # at both bit-line loads
    timing.py check-klt <report.json> [...]      # grade one deck's report(s)
    timing.py record <report.json> [...]         # corner-indexed markdown tables
    timing.py followup <report.json> [...]       # requests for the corners a
                                                 # report did not collect

A deck may be given to `check-klt` / `record` as several reports (a campaign
and the follow-up that re-collected what the fleet lost): they grade as one
table, each corner read from the first report that has values for it, and the
record names the report that supplied every corner.

Three deck families, all on the macro top netlist with the same reduced array
and a per-bit-line stand-in for the unpopulated rows. Every deck exists at two
stand-ins, both imported, not copied: `standin_20ff` of `smoke.py` (the files
without a suffix) and the layout-derived `standin_layout()` of `bl_load.py`
(issue #1013; `<deck>_blload`, built from
`sim/pex/bitline-load/bitline-load.json`):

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
import hashlib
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
    corners_block,
    grade_ops_corner,
    index_corners,
    level,
    matrix_keys,
    measurement_values,
    q_probes,
    read_word,
    report_label,
)
from record_markdown import PULSE_RECORD as PULSE_RECORD_REL  # noqa: E402
from record_markdown import ROOT as REPO_ROOT, RecordError, pulse_result_rows  # noqa: E402
from bl_load import LOAD_JSON, LOAD_REL, load_doc, standin_layout  # noqa: E402
from smoke import FIRST_EDGE, M32, TRISE, render_body  # noqa: E402

HERE = Path(__file__).resolve().parent
TB_DIR = HERE / "testbench"
REQ_DIR = HERE / "requests"
FOLLOWUP_DIR = REQ_DIR / "followup"  # requests limited to a report's uncollected corners
DUT_COPY = "sram_256x32.noarray.spice"  # copied from sim/macro-smoke/testbench/
# File-name suffix of a deck built at the layout-derived bit-line load (#1013).
# The deck keeps its name, so a record's tables are headed the same at either
# load; the body, request and report carry the suffix, and reports of the two
# loads never merge into one table.
LOAD_SUFFIX = "_blload"

PERIOD = 20.0  # ns, the ratified 10/10 ns operating point of sim/macro-smoke
CLK_HIGH = 10.0
SETUP = 6.0  # ns before the edge: every non-trial input transition
SAMPLE = 9.0  # ns after the edge: every Q sample (smoke.py's own probe time)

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


def edge(i: int) -> float:
    return FIRST_EDGE + PERIOD * i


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
        self.layout_load = False  # True: the layout-derived bit-line stand-in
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

    def init_words(self, p_data=DATA_P, t_data=DATA_T) -> None:
        """smoke.py's own opening: an idle cycle, then the two words written."""
        self.cycle("idle-init", 1, 1, 0x00, 0, M32)  # A=0x00 as in smoke.py: row 0 stays populated
        self.cycle(f"write {P_ADDR:#04x}", 0, 0, P_ADDR, p_data, 0)
        self.cycle(f"write {T_ADDR:#04x}", 0, 0, T_ADDR, t_data, 0)


def _read(dk, label, addr, expect, d=0, wen=M32, late=None) -> int:
    return dk.cycle(label, 0, 1, addr, d, wen, expect, late)


def _write(dk, label, addr, data, late=None) -> int:
    return dk.cycle(label, 0, 0, addr, data, 0, None, late)


def deck_clkq(load_ff: int, slew: bool = False) -> Deck:
    """The CLK-to-Q deck at a per-bit `Q` load, or (`slew`) the transition
    deck built on the same cycles: `levels` is the fractions of VDD each `Q`
    bit's crossing series is collected at."""
    dk = Deck(f"clkq_slew_c{load_ff}" if slew else f"clkq_c{load_ff}")
    dk.qload = load_ff
    dk.levels = SLEW_LEVELS if slew else (0.5,)
    dk.init_words()
    addrs = [P_ADDR, T_ADDR]
    _read(dk, "read P (untimed settle)", P_ADDR, DATA_P)
    for i in range(CLKQ_READS):
        a = addrs[(i + 1) % 2]
        _read(dk, f"timed read {i}", a, DATA_T if a == T_ADDR else DATA_P)
    return dk


def is_slew(name: str) -> bool:
    """Whether a deck name is a Q transition deck (`clkq_slew_c<load>`)."""
    return name.startswith("clkq_slew_")


def q_series(b: int, fraction: float) -> str:
    """The name of `Q[b]`'s crossing series at `fraction` of VDD: the delay
    decks' committed `q{b}_x` for 50 %, `q{b}_x10` / `q{b}_x90` beside it."""
    return f"q{b}_x" if fraction == 0.5 else f"q{b}_x{round(fraction * 100)}"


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


WRITE_ZERO = "write-zero"  # the mode of `arc_d_zero`'s sweeps: D in write mode, the edge captures 0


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


def at_layout_load(dk: Deck) -> Deck:
    """`dk` with the layout-derived bit-line stand-in instead of 20 fF."""
    dk.layout_load = True
    return dk


def stem(dk: Deck) -> str:
    """The name of `dk`'s body and request files."""
    return dk.name + (LOAD_SUFFIX if dk.layout_load else "")


# --- body and request ---------------------------------------------------------

def signals(dk: Deck) -> dict[str, list[tuple[float, int]]]:
    """Per-stimulus PWL breakpoints {signal: [(t_ns, 0/1), ...]}.

    Every cycle drives its nominal state from `edge - SETUP`; a late entry
    moves one input to its value at `edge + off`. A breakpoint equal to the
    value already held is dropped, so a late transition always lands.
    """
    first = dk.ops[0]
    init = {"CEN": first[1], "GWEN": first[2]}
    for b in range(8):
        init[f"A{b}"] = first[3] >> b & 1
    for b in range(32):
        init[f"D{b}"] = first[4] >> b & 1
        init[f"WEN{b}"] = first[5] >> b & 1

    def nominal(op):
        yield "CEN", op[1]
        yield "GWEN", op[2]
        for b in range(8):
            yield f"A{b}", op[3] >> b & 1
        for b in range(32):
            yield f"D{b}", op[4] >> b & 1
            yield f"WEN{b}", op[5] >> b & 1

    ev = {s: [] for s in init}
    cur = dict(init)
    for k, op in enumerate(dk.ops):
        for s, v in nominal(op):
            if v != cur[s]:
                ev[s].append((edge(k) - SETUP, v))
                cur[s] = v
        for sig, off, value in dk.late.get(k, []):
            targets = [(f"A{b}", value >> b & 1) for b in range(8)] if sig == "A" else [(sig, value)]
            for s, v in targets:
                if v != cur[s]:
                    ev[s].append((edge(k) + off, v))
                    cur[s] = v
    return {s: [(0.0, init[s])] + e for s, e in ev.items()}


def pwl(bps: list[tuple[float, int]]) -> str:
    pts = []
    cur = bps[0][1]
    pts.append(f"0 {cur}")
    for t, v in bps[1:]:
        if v != cur:
            pts.append(f"{t:g}n {cur}")
            pts.append(f"{t + TRISE:g}n {v}")
            cur = v
    return "PWL(" + " ".join(pts) + ")"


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
    standin = {}
    if dk.layout_load:
        load = load_doc()
        banner += [
            "* Same reduced array (two populated rows) and the same 0.1 ns linear input ramps as",
            "* sim/macro-smoke. Bit-line stand-in for the replaced rows: layout-derived (issue #1013),",
            f"* from {LOAD_REL}",
            f"* (sha256 {hashlib.sha256(LOAD_JSON.read_bytes()).hexdigest()}):",
            f"* {load['wire']['deck_ff']} fF of wire capacitance per bit line plus one off access device per",
            "* replaced row. No bit-line series resistance.",
        ]
        standin = {"standin": standin_layout(load)}
    else:
        banner += [
            "* Same reduced array (two populated rows, 20 fF bit-line stand-in) and the",
            "* same 0.1 ns linear input ramps as sim/macro-smoke.",
        ]
    stimulus = {s: pwl(bps) for s, bps in signals(dk).items()}
    return render_body(banner, stimulus, [edge(i) for i in range(len(dk.ops))], CLK_HIGH, ops=dk.ops, **standin, **clkq)


def half_vdd(signal: str, edge_kind: str = "either") -> dict:
    """A 50 %-of-the-corner's-own-VDD crossing series on one signal."""
    return vdd_fraction(signal, 0.5, edge_kind)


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


def klt_request(dk: Deck) -> dict:
    """The `klt sim` request of one deck: the ratified 27-corner matrix (the
    shared skeleton), one FIND per sampled Q bit, and for the CLK-to-Q decks
    the CLK and Q crossing series the delays are read from -- a transition
    deck's Q series at every level of its `levels`."""
    tstop = transient_stop_ns(dk)
    meas = q_probes((f"op{i}", edge(i) + SAMPLE) for i, o in enumerate(dk.ops) if o[6] is not None)
    if dk.name.startswith("clkq"):
        meas.append({"name": "clk_x", **half_vdd("CLK", "rise")})
        for b in range(32):
            for fraction in dk.levels:
                meas.append({"name": q_series(b, fraction), **vdd_fraction(f"Qn{b}", fraction)})
    return base_request(f"../testbench/tb_macro_timing_{stem(dk)}.klt.spice", f"0.02n {tstop:g}n", meas)


def gen_all(names=None) -> list[Path]:
    """Write the named decks' bodies + requests, plus the DUT copy. A pure
    function of this module and the committed DUT copy source, so re-running
    leaves `git status` clean (idempotency is pinned by the offline test)."""
    out_tb, out_req = TB_DIR, REQ_DIR
    out_tb.mkdir(parents=True, exist_ok=True)
    out_req.mkdir(parents=True, exist_ok=True)
    written = []
    src = HERE.parent / "macro-smoke" / "testbench" / DUT_COPY
    dst = out_tb / DUT_COPY
    if not dst.exists() or dst.read_bytes() != src.read_bytes():
        dst.write_bytes(src.read_bytes())
    written.append(dst)
    for name in names or DECKS:
        for dk in (DECKS[name](), at_layout_load(DECKS[name]())):
            body = out_tb / f"tb_macro_timing_{stem(dk)}.klt.spice"
            body.write_text(gen_klt(dk))
            req = out_req / f"{stem(dk)}.json"
            req.write_text(json.dumps(klt_request(dk), indent=2) + "\n")
            written += [body, req]
    return written


# --- follow-up collection ------------------------------------------------------

def ran(corner) -> bool:
    """A report corner that produced at least one measurement value. A unit
    the fleet never returned (`lost_shard`: a refused launch, a lost job) is
    an `error` record without values; so is a job that died before ngspice."""
    return corner is not None and any(m.get("value") is not None for m in corner.get("measurements") or [])


def uncollected(picked) -> list[str]:
    """The ratified corner ids, in matrix order, that no report has values
    for (`picked` as `merged` builds it): the pairs a follow-up has to run."""
    return [cid for cid in corner_ids() if not ran(picked.get(cid, (None, None))[1])]


def followup_request(dk: Deck, picked, out_dir: Path) -> dict | None:
    """`dk`'s request with `corners` replaced by the units no report has
    values for, or None when every ratified corner is collected.

    `corners.units` runs each record exactly as given, so the batch holds
    only the missing deck/corner pairs (the deck's own request sweeps the
    Cartesian product of its corner axes) and a unit keeps the crossed
    form's `corner_id`, which is what the grader keys a corner by. Nothing
    else differs from the deck's request: same body, measurements, analysis
    and per-unit timeout. `netlist` is made relative to `out_dir`.
    """
    missing = set(uncollected(picked))
    if not missing:
        return None
    process = {p["name"]: p for p in corners_block()["process"]}
    req = klt_request(dk)
    req["corners"] = {
        "units": [
            {"process": process[p], "supply_v": {"vvdd": float(v)}, "temperature_c": int(t)}
            for p, t, v in corners()
            if corner_id(p, t, v) in missing
        ]
    }
    req["netlist"] = os.path.relpath(TB_DIR / f"tb_macro_timing_{stem(dk)}.klt.spice", out_dir)
    return req


def write_followups(paths, out_dir=FOLLOWUP_DIR) -> list[Path]:
    """One `<out_dir>/<deck>.json` per deck that is missing corners, in deck
    priority order (`DECKS`) so `--batch-set` collects the most valuable
    decks first. Several reports of one deck merge as in `record`. A deck
    whose every corner is collected gets no request, and a stale one for a
    deck of this invocation is removed. A `*.json` for any other deck is left
    alone and refused up front, so the directory is exactly the open pairs
    of these reports or the call writes nothing."""
    decks = {name: (dk, picked, srcs) for name, (dk, _, srcs, picked) in merged(paths).items()}
    stems = {stem(dk) for dk, _, _ in decks.values()}
    unrelated = sorted(p.name for p in out_dir.glob("*.json") if p.stem not in stems) if out_dir.is_dir() else []
    if unrelated:
        raise SystemExit(
            f"{out_dir} holds requests this invocation does not cover ({', '.join(unrelated)}); a batch submit of "
            f"`{out_dir}/*.json` would run them too. Use an empty --out-dir (nothing was written or removed)."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name in [n for n in DECKS if n in decks] + [n for n in decks if n not in DECKS]:
        dk, picked, srcs = decks[name]
        req = followup_request(dk, picked, out_dir)
        p = out_dir / f"{stem(dk)}.json"
        if req is None:
            p.unlink(missing_ok=True)
            print(f"{name}: every corner collected in {', '.join(srcs)}")
            continue
        p.write_text(json.dumps(req, indent=2) + "\n")
        written.append(p)
        print(f"wrote {p} ({len(req['corners']['units'])} corners: {ids_text(uncollected(picked))})")
    return written


# --- grading -------------------------------------------------------------------

PASS, FAIL, OPEN = "PASS", "FAIL", "OPEN"
TIMED_FIRST = 4  # clkq: the first read whose Q transition is timed (cycle 4)
_NS = 1e-9


def report_at_layout_load(rep: dict) -> bool:
    """Whether a report's body is the layout-load form of its deck."""
    return rep.get("netlist", {}).get("path", "").endswith(f"{LOAD_SUFFIX}.klt.spice")


def deck_of(report) -> tuple[str, dict]:
    """(deck name, the report) from a report; the report dict if it was a
    path. Names the deck without constructing it: `merged` builds one Deck
    per deck name, however many reports name it."""
    rep = report if isinstance(report, dict) else json.loads(Path(report).read_text())
    m = re.search(rf"tb_macro_timing_(\w+?)(?:{LOAD_SUFFIX})?\.klt\.spice", rep.get("netlist", {}).get("path", ""))
    if not m:
        raise ValueError(f"report is not a macro-timing deck: {rep.get('netlist')}")
    return m.group(1), rep


def _vals(corner) -> dict:
    return {m["name"]: m for m in corner.get("measurements") or []}


def verdict_word(vals, k, expect, vdd) -> dict:
    """Grade cycle `k`'s Q sample from the scalar map `measurement_values`
    indexed (`vals[name]` is the sample or None where it is unavailable): the
    shared defined-bit rule (a bit is defined only if strictly below 0.2 x or
    strictly above 0.8 x the corner's own VDD; the band 0.2..0.8 x VDD, ends
    included, is undefined) and the shared unmeasured-is-OPEN rule."""
    word, undefined, unmeasured = read_word([vals.get(f"q{b}_op{k}") for b in range(32)], vdd)
    if unmeasured:
        return {"status": OPEN, "word": word, "undefined": undefined, "unmeasured": unmeasured}
    ok = not undefined and word == expect
    return {"status": PASS if ok else FAIL, "word": word, "undefined": undefined, "unmeasured": 0}


def _crossing_series(measurement) -> tuple[list[tuple[float, str]], bool]:
    """Return observed crossings and whether KLT returned the full series."""
    xs = measurement.get("crossings") or {}
    times, edges = xs.get("times"), xs.get("edges")
    if not isinstance(times, list) or not isinstance(edges, list) or len(times) != len(edges):
        return [], False
    return list(zip(times, edges)), xs.get("truncated") is False


def _admit_levels(vals, corner, dk) -> list[str]:
    """Exclude from `vals` every CLK or Q crossing series whose reported
    resolved voltage is not the requested fraction of the corner's own
    supply (`dk.levels` for the Q series, 50 % for the CLK window), and
    return the diagnostic of each.

    KLT reports the resolved threshold in volts. A matching measurement name
    alone cannot establish that the crossings are at the requested fraction
    of this corner's supply, so such a series is unavailable to whichever
    grader reads it -- delay or transition -- exactly as an absent one."""
    thresholds = {q_series(b, f): f for b in range(32) for f in dk.levels}
    thresholds["clk_x"] = 0.5
    invalid = []
    for name, fraction in thresholds.items():
        xs = vals.get(name, {}).get("crossings")
        if not xs:
            continue
        expected = fraction * corner["supply_v"]["vvdd"]
        level = xs.get("level")
        if type(level) not in (int, float) or not math.isclose(level, expected):
            actual = f"{level:g} V" if type(level) in (int, float) else "missing or nonnumeric"
            invalid.append(f"{name} level {actual} (expected {expected:g} V)")
            del vals[name]
    return invalid


def _read_windows(vals, corner, dk, out) -> list[tuple[float, float, float]]:
    """The timed reads' windows `(t0, t1, window_end)` from the CLK rising
    50 % series: read `k` opens at `times_clk[k]` and ends at the next
    recorded rising edge, or for the last read of a complete series at the
    transient stop (`window_end` is the lesser of that edge and the stop).
    An unexpected edge count in a complete CLK series leaves the cycle
    numbering ambiguous; a truncated prefix can bound early reads. A series
    that bounds no read says why in `out["note"]`.

    The one preparation both edge graders share: every CLK and Q series is
    admitted against its resolved voltage (`_admit_levels`) before the
    windows are read, so an excluded series is gone by the time a grader
    reads the Q series, and the diagnostic of each joins `out["note"]`."""
    invalid = _admit_levels(vals, corner, dk)
    clk, clk_complete = _crossing_series(vals.get("clk_x", {}))
    times_clk = [t for t, direction in clk if direction == "rise"]
    next_edges = times_clk[1:]
    if clk_complete and len(times_clk) == len(dk.ops):
        next_edges.append(float("inf"))
    else:
        if clk_complete or len(times_clk) > len(dk.ops):
            next_edges = []
        out["note"] = f"clk_x has {len(times_clk)} recorded rising edges, need a complete series of {len(dk.ops)}"
        if not ran(corner):
            out["note"] = not_collected(corner)
    tstop = transient_stop_ns(dk) * _NS
    if invalid:
        out["note"] = "; ".join(filter(None, (out.get("note"), "invalid crossing levels: " + ", ".join(invalid))))
    return [(times_clk[k], next_edges[k], min(next_edges[k], tstop)) for k in range(TIMED_FIRST, len(next_edges))]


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


def grade_clkq(corner, dk) -> dict:
    """Rising-edge CLK-to-Q of one corner, from the crossing series.

    Timed cycle `k` is the read whose expected word is `ops[k][6]`; every Q
    bit must cross 50 % of VDD in that word's direction inside the read's own
    cycle, up to the next measured CLK rise or the transient stop in the
    deck request. `first` and `last` are the first and last crossing delays.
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
    vals = _vals(corner)
    functional = grade_ops_corner(corner, dk.ops)
    out = {
        "functional": functional,
        "rise": [],
        "fall": [],
        "rise_first": [],
        "fall_first": [],
        "arcs_expected": (len(dk.ops) - TIMED_FIRST) * 32,
        "arcs": 0,
        "multi": 0,
        "glitch": 0,
        "missing": 0,
        "glitches": [],
    }
    tstop = transient_stop_ns(dk) * _NS
    windows = _read_windows(vals, corner, dk, out)
    q_mid = [_crossing_series(vals.get(f"q{b}_x", {})) for b in range(32)]
    for k, (t0, t1, window_end) in enumerate(windows, start=TIMED_FIRST):
        direction = "rise" if dk.ops[k][6] == DATA_T else "fall"
        for b, (series, complete) in enumerate(q_mid):
            hits = [(t, e) for t, e in series if t0 < t < t1 and t <= tstop]
            if any(e != direction for _, e in hits):
                out["glitch"] += 1
                out["glitches"].append((k, b, [(e, round((t - t0) / _NS, 3)) for t, e in hits]))
            elif not complete and (not series or series[-1][0] < window_end):
                continue
            elif not hits:
                out["missing"] += 1
            else:
                out["arcs"] += 1
                out["multi"] += len(hits) > 1
                out[direction].append((hits[-1][0] - t0) / _NS)
                out[direction + "_first"].append((hits[0][0] - t0) / _NS)
    return _finalize_edges(out, out["glitch"])


def grade_slew(corner, dk) -> dict:
    """The Q transition times of one corner, from the crossing series.

    The timed reads' windows, and the admission of every CLK and Q series
    against its resolved voltage, are `grade_clkq`'s. In a window a Q bit's
    edge is one crossing of each level of `dk.levels` (10 %, 50 % and 90 % of
    the corner's own VDD), in the read's direction and in strict time order --
    10 %, 50 %, 90 % for a rise, the reverse for a fall. The edge's
    transition is t90 - t10 for a rise and t10 - t90 for a fall. Its delay
    is the 50 % crossing after the CLK edge, both in ns. `rise` / `fall` hold
    the paired transitions and `rise_delay` / `fall_delay` their delays, one
    entry per bit and read. Within a bounded read a wrong-way crossing, a
    second crossing of a level or crossings out of order prove an
    `ambiguous` edge (`ambiguities` lists each with its crossings); a
    fully covered window without a crossing of some level proves a
    `missing` one; other incomplete series leave the edge `unmeasured`.
    Proven failures, including bad functional samples, take precedence over
    unmeasured evidence.
    """
    vals = _vals(corner)
    functional = grade_ops_corner(corner, dk.ops)
    out = {
        "functional": functional,
        "rise": [],
        "fall": [],
        "rise_delay": [],
        "fall_delay": [],
        "arcs_expected": (len(dk.ops) - TIMED_FIRST) * 32,
        "arcs": 0,
        "ambiguous": 0,
        "missing": 0,
        "ambiguities": [],
    }
    tstop = transient_stop_ns(dk) * _NS
    windows = _read_windows(vals, corner, dk, out)
    q_levels = [[_crossing_series(vals.get(q_series(b, f), {})) for f in dk.levels] for b in range(32)]

    def ambiguous(k, b, t0, per_level):
        out["ambiguous"] += 1
        out["ambiguities"].append(
            (k, b, [(f, e, round((t - t0) / _NS, 3)) for f, (hits, _covered) in zip(dk.levels, per_level) for t, e in hits])
        )

    for k, (t0, t1, window_end) in enumerate(windows, start=TIMED_FIRST):
        direction = "rise" if dk.ops[k][6] == DATA_T else "fall"
        for b in range(32):
            per_level = [
                (
                    [(t, e) for t, e in series if t0 < t < t1 and t <= tstop],
                    complete or (bool(series) and series[-1][0] >= window_end),
                )
                for series, complete in q_levels[b]
            ]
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
            out[direction].append((t90 - t10 if direction == "rise" else t10 - t90) / _NS)
            out[direction + "_delay"].append((t50 - t0) / _NS)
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
    maps, pre_bad = {}, 0
    for t in dk.trials:
        cells = maps.setdefault((t["sig"], t["mode"], t["kind"]), {})
        pre_ok = all(verdict_word(vals, k, dk.ops[k][6], vdd)["status"] == PASS for k in t["pre"])
        pre_bad += not pre_ok
        if t["bit_offs"] is None:
            v = verdict_word(vals, t["result"], dk.ops[t["result"]][6], vdd)
            cells[t["off"]] = OPEN if not pre_ok or v["status"] == OPEN else v["status"]
            continue
        expected_level = "high" if t["reads"] else "low"
        for b, off in enumerate(t["bit_offs"]):
            v = vals.get(f"q{b}_op{t['result']}")
            if v is None or not pre_ok:
                cells[off] = OPEN
            else:
                cells[off] = PASS if level(v, vdd) == expected_level else FAIL
    return {"maps": maps, "pre_bad": pre_bad}


def sweep_status(g: dict) -> str:
    """One corner's arc-deck status: PASS when every trial of every sweep was
    measured (its precondition held and its Q sample is defined), else OPEN.
    The FAIL entries a sweep finds are its result and live in the maps."""
    states = [v for m in g["maps"].values() for v in m.values()]
    return OPEN if g["pre_bad"] or OPEN in states else PASS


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
    offs = sorted(cells)
    easy = offs if kind == "setup" else offs[::-1]
    star, first_bad = None, None
    for o in easy:
        if cells[o] == PASS:
            star = o
        else:
            first_bad = o
            break
    if first_bad is None:
        return {"kind": "floor", "pass": None, "fail": None, "note": ""}
    beyond = easy[easy.index(first_bad) + 1 :]
    passes = [o for o in beyond if cells[o] == PASS]
    opens = [o for o in beyond if cells[o] == OPEN]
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


def matrix_rows(rep) -> list[tuple[str, list]]:
    """Every ratified corner id in matrix order with the report's rows under
    it, joined through the shared corner index (`klt_bench.index_corners`):
    none where the run did not collect the corner -- an unmeasured row, never
    a missing one -- exactly one where it did, and more than one where the
    report carries the corner repeatedly, of which no copy may be graded."""
    from corner_matrix import corner_ids

    index = index_corners(rep["corners"])
    return [(cid, index.get(key, [])) for cid, key in zip(corner_ids(), matrix_keys())]


DUPLICATE_KEY = "duplicate_rows"  # marks the stand-in for a corner a report carries repeatedly


def duplicate_corner(n: int) -> dict:
    """The record `merged` picks for a corner one report carries `n` times: no
    copy may be graded, so it holds no values and `ran` is false for it."""
    return {DUPLICATE_KEY: n, "status": "error", "measurements": [], "diagnostics": []}


def not_collected(corner) -> str:
    """`not collected (<diagnostic codes>)` for a report corner that holds
    no values, `not collected` when no report carries the corner at all."""
    if corner is None:
        return "not collected"
    if DUPLICATE_KEY in corner:
        return duplicate_note(corner[DUPLICATE_KEY])
    codes = ", ".join(sorted({d.get("code", "?") for d in corner.get("diagnostics") or []}))
    return f"not collected ({codes})" if codes else "not collected"


def netlist_identity(rep) -> str | None:
    """The netlist identity a report declares (`environment.netlist_identity`),
    None when it declares none. The filename names a deck, not a circuit
    revision, so reports merge only when their declared identities agree."""
    return (rep.get("environment") or {}).get("netlist_identity")


def merged(paths) -> dict[str, tuple[Deck, str | None, list[str], dict]]:
    """The decks of `paths` in first-seen order as `{name: (dk, ident,
    srcs, picked)}`: the deck, the netlist identity its first report
    declares, the report paths in input order and, per ratified corner id,
    the report and corner it is read from (`picked[cid] == (report index,
    corner)`, an index into `srcs`).

    Several reports of one deck -- a campaign and the follow-up that
    re-collected what the fleet lost -- grade as one table: a corner is read
    from the first report that has values for it, so a re-collected corner
    never duplicates its campaign row and a corner only the campaign carries
    keeps its verdict. A corner no report has values for keeps the record of
    the last report that carries one (the latest attempt's diagnostic).

    Reports of one deck must declare the same netlist identity; a mismatch
    raises `ValueError` before any corner is selected, so `followup`,
    `check-klt` and `record` all refuse to mix circuit revisions. Only the
    selected corner rows outlive a report: the deck is built once per deck
    name and a decoded report is dropped once its corners are selected.
    """
    decks: dict[str, tuple[Deck, str | None, list[str], dict]] = {}
    for path in paths:
        name, rep = deck_of(path)
        layout = report_at_layout_load(rep)
        if name not in decks:
            dk = DECKS[name]()
            decks[name] = (at_layout_load(dk) if layout else dk, netlist_identity(rep), [], {})
        dk, ident, srcs, picked = decks[name]
        if layout != dk.layout_load:
            raise ValueError(
                f"{path} and {srcs[0]} are both `{name}` reports but were taken at different bit-line loads: "
                "they measured different circuits and cannot merge"
            )
        if netlist_identity(rep) != ident:
            raise ValueError(
                f"{path} and {srcs[0]} are both `{name}` reports but declare different netlist identities "
                f"({netlist_identity(rep)} vs {ident}): they measured different circuits and cannot merge"
            )
        srcs.append(str(path))
        for cid, rows in matrix_rows(rep):
            if not rows:
                continue
            c = duplicate_corner(len(rows)) if len(rows) > 1 else rows[0]
            prev = picked.get(cid)
            if ran(c):
                if prev is None or not ran(prev[1]):  # the first report with values wins
                    picked[cid] = (len(srcs) - 1, c)
            elif prev is None or not ran(prev[1]):  # else the latest attempt's record
                picked[cid] = (len(srcs) - 1, c)
    return decks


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
            g = grade_deck(name, c, dk)
            st = g["status"]
            if is_slew(name):
                extra = "" if g["rise"] and g["fall"] else " " + g.get("note", "no paired edges")
                if g["rise"] and g["fall"]:
                    extra = (
                        f" rise[min {min(g['rise']):.3f} .. max {max(g['rise']):.3f}]"
                        f" fall[min {min(g['fall']):.3f} .. max {max(g['fall']):.3f}] ns"
                    )
                    if g.get("note"):
                        extra += " " + g["note"]
                print(
                    f"RESULT: {cid} {name} {st} (paired={g['arcs']}/{g['arcs_expected']}"
                    f" ambiguous={g['ambiguous']} missing={g['missing']}"
                    f" unmeasured={g['unmeasured']} words_bad={g['functional']['words_bad']}{extra})"
                )
                for k, b, xs in g["ambiguities"]:
                    crossings = ",".join(f"{f:.0%}{e}@{t:+.3f}ns" for f, e, t in xs)
                    print(f"RESULT: {cid} {name} ambiguous cycle={k} Q[{b}] crossings={crossings}")
            elif name.startswith("clkq"):
                extra = "" if g["rise"] and g["fall"] else " " + g.get("note", "no timed arcs")
                if g["rise"] and g["fall"]:
                    extra = (
                        f" rise[min {min(g['rise_first']):.3f} .. max {max(g['rise']):.3f}]"
                        f" fall[min {min(g['fall_first']):.3f} .. max {max(g['fall']):.3f}] ns"
                    )
                    if g.get("note"):
                        extra += " " + g["note"]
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

ARC_TITLE = {
    ("A", "read"): "A (read, GWEN=1)",
    ("A", "write"): "A (write, GWEN=0)",
    ("CEN", "read"): "CEN (read)",
    ("CEN", "write"): "CEN (write)",
    ("GWEN", "read"): "GWEN (read)",
    ("GWEN", "write"): "GWEN (write)",
    ("D", "write"): "D (write)",
    ("WEN", "write"): "WEN (write, per-bit)",
    ("D", WRITE_ZERO): "D (write, capturing 0)",
}


def _mm(xs):
    return f"{min(xs):.3f}..{max(xs):.3f}" if xs else "n/a"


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


def graded_arc(corner, dk) -> dict:
    """Prepare the sweep status and folded brackets for the checker and record."""
    g = grade_arc(corner, dk)
    return dict(g, status=sweep_status(g), folded={key: fold(cells, key[2]) for key, cells in g["maps"].items()})


def envelope_lines(graded) -> list[str]:
    """Per arc sweep, the range over the corners of the bracket's bounds, from
    the same folded rows the per-corner tables print. A corner whose sweep is
    not a plain bracket is counted in `other`, never folded into the range."""
    rows = ["| Deck | Arc | Sweep | corners bracketed | closed end (ns) range | open end (ns) range | other (sentinel / OPEN / noted) |", "|---|---|---|---|---|---|---|"]
    for name, dk, corner_rows, _, _ in graded:
        if name.startswith("clkq"):
            continue
        keys = []
        for t in dk.trials:
            k = (t["sig"], t["mode"], t["kind"])
            if k not in keys:
                keys.append(k)
        for key in keys:
            closed, opened, other, n = [], [], 0, 0
            for g in corner_rows.values():
                if g is None or g["status"] != PASS:
                    continue
                n += 1
                f = g["folded"][key]
                if f["kind"] == "bracket" and not f["note"]:
                    sg = -1 if key[2] == "setup" else 1
                    closed.append(sg * f["pass"])
                    opened.append(sg * f["fail"])
                else:
                    other += 1
            rng = lambda xs: f"{_sz(min(xs))} .. {_sz(max(xs))}" if xs else "n/a"
            rows.append(f"| `{name}` | {ARC_TITLE[key[:2]]} | {key[2]} | {len(closed)} of {n} complete | {rng(closed)} | {rng(opened)} | {other} |")
    return rows


def ids_text(cids) -> str:
    return ", ".join(f"`{c}`" for c in cids) if cids else "none"


def source_lines(decks) -> list[str]:
    """Per deck, every report with the corners it supplies, then the corners
    no report has values for, grouped by the latest attempt's diagnostic. A
    deck whose every corner was collected says `none` in that column."""
    rows = ["| Deck | Report | Corners read from it | Not collected |", "|---|---|---|---|"]
    for name, (dk, _, srcs, picked) in decks.items():
        for i, src in enumerate(srcs):
            got = [cid for cid in corner_ids() if picked.get(cid, (None,))[0] == i and ran(picked[cid][1])]
            rows.append(f"| `{name}` | `{src}` | {len(got)}: {ids_text(got)} | -- |")
        lost = [cid for cid in corner_ids() if not ran(picked.get(cid, (None, None))[1])]
        by = {}
        for cid in lost:
            by.setdefault(not_collected(picked.get(cid, (None, None))[1]), []).append(cid)
        for why, cids in by.items():
            rows.append(f"| `{name}` | -- | 0 | {len(cids)} {why}: {ids_text(cids)} |")
        if not lost:
            rows.append(f"| `{name}` | -- | 0 | none |")
    return rows


def grade_deck(name: str, corner, dk: Deck) -> dict:
    """One collected corner's grade for its deck family: the Q transitions of
    a transition deck, the CLK-to-Q delays of a delay deck, an arc deck's
    sweeps with their folded brackets."""
    if is_slew(name):
        return grade_slew(corner, dk)
    return grade_clkq(corner, dk) if name.startswith("clkq") else graded_arc(corner, dk)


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


def _words(g: dict) -> str:
    f = g["functional"]
    return f"{f['status']} (bad={f['words_bad']}, undefined={f['undefined_bits']}, unmeasured={f['unmeasured_bits']})"


def _verdict(g: dict) -> str:
    return f"{g['status']} ({g['note']})" if g.get("note") else g["status"]


def slew_table(dk: Deck, rows: dict, errs: dict, order: dict) -> list[str]:
    """One transition deck's per-corner table: the span of every paired
    edge's transition (elapsed time between 10 % and 90 %) and of the same
    edges' 50 % delays, the edge counts that keep a corner from a clean PASS, and the
    verdict. `min..max` runs over every paired bit and read; a corner with
    no paired edge prints `n/a` and its note."""
    n = (len(dk.ops) - TIMED_FIRST) * 32
    out = ["| " + " | ".join(SLEW_HEAD) + " |", "|" + "---|" * len(SLEW_HEAD)]
    for cid in sorted(rows, key=order.get):
        g = rows[cid]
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
    deck, then every sweep's raw pass/fail map so nothing is smoothed. An arc
    corner's sweep status and folded brackets are derived once with its grade
    (`graded_arc`): the envelope and the per-corner table read those, the
    raw-map table the grade's own maps.
    `pulse_widths=False` leaves out the reused `CLK` width table, for a
    record that adds arcs to an earlier one and does not restate it."""
    order = {c: i for i, c in enumerate(corner_ids())}
    decks = merged(paths)
    out, graded = [], []
    for name, (dk, _, _, picked) in decks.items():
        rows, errs, dups = {}, {}, {}
        for cid in order:
            c = picked.get(cid, (None, None))[1]
            rows[cid] = grade_deck(name, c, dk) if ran(c) else None
            if rows[cid] is None:
                errs[cid] = not_collected(c)
                if c is not None and DUPLICATE_KEY in c:
                    dups[cid] = c[DUPLICATE_KEY]
        graded.append((name, dk, rows, errs, dups))
    out.append("#### Sources (the report every corner is read from)\n")
    out.append("Several reports of one deck (a campaign and the follow-up that re-collected what it lost) grade as one table: each corner is read from the first report that has values for it. Not collected: no report has values for the corner; the diagnostic is the latest attempt's.\n")
    out += source_lines(decks)
    out.append("")
    for name, dk, rows, errs, dups in graded:
        if is_slew(name):
            out.append(f"#### `{name}` -- Q load {dk.qload} fF per bit\n")
            out += slew_table(dk, rows, errs, order)
            continue
        if not name.startswith("clkq"):
            continue
        out.append(f"#### `{name}` -- Q load {dk.qload} fF per bit\n")
        out.append("| Corner | words | CLK-to-Q rise (ns) | CLK-to-Q fall (ns) | arcs timed | multi-crossing arcs | glitch arcs | missing arcs | unmeasured arcs | verdict |")
        out.append("|---|---|---|---|---|---|---|---|---|---|")
        for cid in sorted(rows, key=order.get):
            g = rows[cid]
            if g is None:
                out.append(f"| `{cid}` | {errs[cid]} | n/a | n/a | 0/{(len(dk.ops) - TIMED_FIRST) * 32} | 0 | 0 | n/a | n/a | OPEN |")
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
    out.append("#### Exercised patterns (what each setup / hold bracket covers)\n")
    out += coverage_lines(decks)
    out.append("#### Measured envelope over the corners (derived from the graded rows below)\n")
    out.append("Closed end: `-pass` for setup (`T_su <=`), `pass` for hold (`T_h <=`); open end: the first failing grid point, same sign. Only complete corners (every trial measured) with a clean bracket are ranged.\n")
    out += envelope_lines(graded)
    out.append("")
    for name, dk, rows, errs, dups in graded:
        if name.startswith("clkq"):
            continue
        keys = []
        for t in dk.trials:
            k = (t["sig"], t["mode"])
            if k not in keys:
                keys.append(k)
        out.append(f"#### `{name}`\n")
        out.append("`T_su` / `T_h` in ns against the `CLK` rising 50 % crossing; a bracket's closed end is the measured pass bound for the exercised pattern only (see the exercised-patterns section), a bracket note in square brackets is a non-monotonic or unmeasured offset, a sentinel is an explicit non-result. Sweep: `complete` when every trial was measured.\n")
        head = "| Corner | sweep | " + " | ".join(f"{ARC_TITLE[k]}: T_su | {ARC_TITLE[k]}: T_h" for k in keys) + " |"
        out.append(head)
        out.append("|---|---|" + "---|---|" * len(keys))
        for cid in sorted(rows, key=order.get):
            if cid in dups:
                out.append(f"| `{cid}` | {duplicate_note(dups[cid])} | " + " | ".join([DUPLICATE] * (2 * len(keys))) + " |")
                continue
            if rows[cid] is None:
                out.append(f"| `{cid}` | {errs[cid]} | " + " | ".join(["not collected"] * (2 * len(keys))) + " |")
                continue
            g = rows[cid]
            st = g["status"]
            how = "complete" if st == PASS else f"{st.lower()} (precondition misses {g['pre_bad']})"
            cells = []
            for k in keys:
                for kind in ("setup", "hold"):
                    cells.append(bracket_text(g["folded"].get((k[0], k[1], kind)) or fold({}, kind), kind))
            out.append(f"| `{cid}` | {how} | " + " | ".join(cells) + " |")
        out.append("")
        out.append(f"Raw pass/fail maps of `{name}` (`offset:status`, P pass, F fail, O open/unmeasured):\n")
        out.append("| Corner | sweep | map |")
        out.append("|---|---|---|")
        for cid in sorted(rows, key=order.get):
            if rows[cid] is None:
                continue
            for key, cells in rows[cid]["maps"].items():
                out.append(f"| `{cid}` | {'/'.join(key)} | `{map_text(cells)}` |")
        out.append("")
    if pulse_widths:
        out.append("#### External `CLK` high / low width (reused from `sim/min-clock-pulse`, 2 ns grid, 4 ns floor)\n")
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
    for label, hi, hmap, lo, lmap in pulse_result_rows(Path(path), str(path)):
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
    return [
        "| Corner | min CLK high | high-axis map (ns:P/F) | min CLK low | low-axis map (ns:P/F) |",
        "|---|---|---|---|---|",
    ] + body


def record(paths, pulse_widths: bool = True) -> int:
    print(record_markdown(paths, pulse_widths))
    return 0



if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    gk = sub.add_parser("gen-klt", help="write the decks' bodies + requests + the DUT copy")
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
