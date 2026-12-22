#!/usr/bin/env python3
"""Macro write/read smoke at a layout-derived bit-line load (issue #851).

    bl_load.py gen-klt [--standin layout|20ff] [--out ...] [--request-out ...]
        (the default writes the layout-derived deck and request; the committed
        20 fF control is gen-klt --standin 20ff --out <CONTROL_BODY>
        --request-out <CONTROL_REQUEST>)
    bl_load.py check-klt <klt-sim-report.json> [--subset]
    bl_load.py table <klt-sim-report.json>          # the record's per-corner rows
    bl_load.py path-table <klt-sim-report.json>     # the read-path rows (#869)
    bl_load.py gen-variant [--check] [--out-dir ...]  # the simulation-only DUT variants (#869)

The circuit and stimulus are `smoke.py`'s `gen_klt()` (imported, not copied)
with two differences, and nothing else:

1. **The bit-line stand-in.** Every committed macro deck loads each bit line
   with 20 fF in place of the rows the reduced array leaves out. Here the
   stand-in is read from `sim/pex/bitline-load/bitline-load.json`, which
   `sim/pex/bitline-load/generate.sh` derives from a `klt extract
   --parasitics` run on `layout/macro/sram_256x32.gds`:

   - the **wire** part, one capacitor to `VSS` per line, is the extracted net
     capacitance of the heaviest of the 256 bit lines (to substrate, to the
     neighbouring bit lines and to the supply metal). It is the whole line,
     not a per-row share: the schematic deck has no wire capacitance anywhere
     else;
   - the **junction** part is one off access transistor per replaced row,
     written as the extracted device card with a multiplier: wordline at
     `VSS`, storage side at `VDD`. The PDK model then supplies the diffusion
     and overlap capacitance at each corner and at the line's own bias, so no
     capacitance is chosen by hand. Tied high, the stand-in devices carry no
     channel current off a precharged line: this deck adds load, not the
     leakage of unselected cells.

   `--standin 20ff` generates the same deck with the committed 20 fF
   stand-in, which is the control: it differs from
   `testbench/tb_macro_write_read.klt.spice` only by the probes below.

2. **Probes.** Behavioural sources that read node voltages and drive nothing
   back: `p_sen` is `s_en` relative to half of the corner's own VDD, and
   `p_d<c>` is `BL<c> - BLB<c>` for every column a read selects. The request
   adds, per read cycle, the time `s_en` rises through VDD/2 and the 32
   selected columns' differential at that instant.

`check-klt` grades the words with the shared OPS grader and reports the
differential; for a corner whose words fail it also says what `Q` returned
and in which direction the bits were wrong, which is the detail a FAIL is
filed with. The differential is **recorded, not graded**: no ratified
number exists for it, and sense-amp offset is a Monte Carlo question
(`spec/statistical-treatment-decision.md`). It is signed towards the data --
`BL - BLB` for a bit that reads 1, `BLB - BL` for a bit that reads 0 -- so a
negative value would be a pair split the wrong way when the sense amp fired.
A corner the report does not carry, carries twice, or carries without every
probe is written as such, never dropped.

Read path (issue #869)
----------------------

The record above found the pair split the right way on the bit lines and the
wrong word on `Q`, at the layout-derived load only, and probed nothing in
between. The deck therefore also carries read-path probes, on both loads:
`p_wlen` and `p_qclk` are the controller's `wl_en` and `q_clk` against half of
the corner's own VDD, and `p_mbl<b>_h` / `p_mblb<b>_h` (slices 0 and 4) are
`mbl` / `mblb` against the same reference: the nets behind the column mux
that `sa_latch`'s `bl` / `blb` pins resolve to and that the `Q` flop (`XXfq`)
clocks. Every slice's `mbl` / `mblb` is read where it is needed directly.

Per read cycle the request adds the `wl_en` rising and falling crossings and
the `q_clk` rising crossing; every slice's stored-bit side at the `q_clk`
crossing (`low<b>_qclk`: `mbl` for a stored 0, `mblb` for a stored 1); and on
bits 0 and 4 (a read of each polarity in each addressed word) the other side
there, both nodes at the `s_en` crossing and at the `Q` sample instant, plus
the time each node next falls through half of VDD inside the cycle. A
node that never does is reported by `klt sim` as `not_reached`
(`on_unreached: "null"`), which the grader records as `never`: any other
probe without a value leaves the corner's read path uncollected. A report of
the request before these probes (the three of record `20261221-175221-518770e`)
has no read path: none is printed and none is counted missing.

`grade_path` classifies each probed bit-read from the crossings alone, never
from the sampled word: the stored bit's side fell first at or before `q_clk`
(`on_time`) or after it (`late`); the other side fell first (`wrong`); or
neither side fell within the cycle (`never`). What the latch had settled on
at the sample instant is recorded beside it. All of it is **recorded, not
graded**: the sampled words decide a corner.

To separate the candidate causes, `gen-variant` writes simulation-only
copies of the array-stripped DUT under `variants/<name>/`, each with one
named edit (`eqn_wl_en`, `qclk_later`, `sym_load`), a deck per copy at the
layout-derived load with the same probes, and requests for one corner each
plus, for the two edits that recover the read, the whole matrix. Each edit
is checked against the netlist's shape; nothing under `design/` or
`layout/` changes. The copies derive from `netlist-snapshots/
20261221-234509-c85f461-dut.spice`, the array-stripped DUT as the record ran
it, so they replay byte for byte now that the committed DUT carries #869's
fix (`eqn` on `wl_en`).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
sys.path.insert(0, str(HERE))
from corner_matrix import LIB_SECTION  # noqa: E402
from klt_bench import (  # noqa: E402
    base_request,
    grade_ops_words,
    index_corners,
    matrix_keys,
    measurement_values,
    ops_words,
    q_probes,
    report_label,
)
import smoke  # noqa: E402

LOAD_JSON = HERE.parent / "pex" / "bitline-load" / "bitline-load.json"
LOAD_REL = "sim/pex/bitline-load/bitline-load.json"
BODY = "testbench/tb_macro_write_read_blload.klt.spice"
REQUEST = "requests/macro_write_read_blload.json"
# The 20 fF control of the read-path sweep (#869): the same deck at the
# committed stand-in, committed beside the layout-derived one so that both
# 27-corner runs cite a repo-relative body and request.
CONTROL_BODY = "testbench/tb_macro_write_read_blload_control.klt.spice"
CONTROL_REQUEST = "requests/macro_write_read_blload_control.json"
# Simulation-only variants of the DUT (#869): one controlled comparison per
# candidate cause, each a generated copy of the array-stripped DUT with one
# named edit, run at the layout-derived load on one corner per request.
DUT = HERE / "testbench" / "sram_256x32.noarray.spice"
# The array-stripped DUT as record 20261221-234509-c85f461 ran it (sha256
# 61514f9590100c8a49b2c5df296fbf72309c0f60a07ee7d254060d650cb2d1bd): the netlist
# before #869's fix tied every io_slice latch gate to wl_en_n. The variants
# are derived from this snapshot, not from the committed DUT, which carries the
# fix: regenerating them from the committed file would fail its shape check and
# rewrite the inputs the record cites.
VARIANT_DUT = HERE / "netlist-snapshots" / "20261221-234509-c85f461-dut.spice"
VARIANT_DIR = "variants"
VARIANTS = ("eqn_wl_en", "qclk_later", "sym_load")
QCLK_EXTRA_STAGES = 8  # inv_dly stages added between s_en and q_clk by `qclk_later`
VARIANT_CORNERS = {"nominal": ("tt", 3.30, 25), "slow": ("ss", 2.97, -40)}
# The variants whose one-corner runs recover the read are also swept over the
# ratified matrix (`<variant>_sweep.json`), sharded like the main sweep.
VARIANT_SWEEPS = ("eqn_wl_en", "qclk_later")
WORD_BITS = 32
MUX = 4  # columns per I/O slice; A[1:0] selects one (col_decode: csel<A[1:0]>)

# Each corner takes 5-7 minutes, and a batch job is killed at the fleet's
# whole-job ceiling, so the 27 corners go out as shards of at most two (the
# reason sim/access-power's request carries the same block).
REMOTE_HOSTS = 14

# --- read path (issue #869) -------------------------------------------------
# The I/O slices whose latch nodes are read at every instant: one bit of each
# polarity in each of the two addressed words (`DEADBEEF` and `12345678`
# differ on both), so each read cycle holds a read of a 0 and a read of a 1.
# Every slice's nodes are read at `q_clk`.
LATCH_BITS = (0, 4)
SIDES = ("mbl", "mblb")  # the flop `XXfq` clocks `mbl`; `mblb` is its complement
# How a probed bit-read went at the latch, from the half-VDD crossings alone.
ON_TIME = "on_time"  # the stored bit's side fell first, at or before q_clk
LATE = "late"  # the stored bit's side fell first, after q_clk
NEVER = "never"  # neither side fell through half of VDD inside the cycle
WRONG = "wrong"  # the other side fell first
CLASSES = (ON_TIME, LATE, NEVER, WRONG)
# Which side sat below half of VDD at the sample instant.
DATA, OTHER, NEITHER, BOTH = "data", "other", "neither", "both"
END_STATES = (DATA, OTHER, NEITHER, BOTH)


def load_doc(path=LOAD_JSON) -> dict:
    return json.loads(Path(path).read_text())


def _card(name, nodes, geom, m) -> str:
    """One extracted access-device card: `klt extract`'s own spelling
    (`D G S B`, `L W AS AD PS PD`) plus the multiplier."""
    return (
        f"{name} {nodes} {geom['model']} L={geom['l_um']:g}U W={geom['w_um']:g}U "
        f"AS={geom['as_um2']:g}P AD={geom['ad_um2']:g}P PS={geom['ps_um']:g}U PD={geom['pd_um']:g}U m={m}"
    )


def standin_layout(load: dict):
    """The layout-derived stand-in as a `smoke.reduced_array()` argument."""
    wire = load["wire"]["deck_ff"]
    src = load["junction"]["source_on_bit_line"]
    drn = load["junction"]["drain_on_bit_line"]
    if (src["bit_line_terminal"], drn["bit_line_terminal"]) != ("S", "D"):
        raise ValueError(f"{LOAD_REL}: junction cards are not the source-side and drain-side pair")

    def cards(p, rows_replaced):
        return [
            f"Cbl{p} BL{p} VSS {wire}f",
            f"Cblb{p} BLB{p} VSS {wire}f",
            # drain = storage side (VDD), gate = wordline (VSS), source = the bit line
            _card(f"XJbl{p}", f"VDD VSS BL{p} VSS", src, rows_replaced),
            # drain = the bit line, gate = wordline (VSS), source = storage side (VDD)
            _card(f"XJblb{p}", f"BLB{p} VSS VDD VSS", drn, rows_replaced),
        ]

    return cards


def is_read(op) -> bool:
    """CEN=0 and GWEN=1: the cycles in which the control block fires `s_en`."""
    return op[1] == 0 and op[2] == 1


def read_ops():
    return [(i, o) for i, o in enumerate(smoke.OPS) if is_read(o)]


def column(op, bit) -> int:
    """The array column a read of `op`'s address muxes onto I/O bit `bit`."""
    return MUX * bit + (op[3] & (MUX - 1))


def probed_columns():
    return sorted({column(o, b) for _, o in read_ops() for b in range(WORD_BITS)})


def banner(standin: str, load: dict) -> list:
    head = [
        "* Macro write/read smoke at a layout-derived bit-line load -- klt sim circuit BODY (issue #851).",
        "* GENERATED by sim/macro-smoke/bl_load.py gen-klt -- do not hand-edit.",
        "*",
        "* The circuit and the stimulus are sim/macro-smoke/smoke.py's gen_klt() (imported, not",
        "* copied): the same reduced array, the same DUT include, the same ten-cycle PWL stimulus",
        "* and the same Q load. Two things differ from tb_macro_write_read.klt.spice:",
    ]
    if standin == "layout":
        w = load["wire"]
        j = load["junction"]["source_on_bit_line"]
        head += [
            f"*  1. the bit-line stand-in, from {LOAD_REL}",
            f"*     (klt extract --parasitics on {load['source']['layout']}):",
            f"*     wire, Cbl/Cblb = {w['deck_ff']} fF, the heaviest of the {load['bit_lines']} extracted bit-line nets",
            f"*     ({w['ground_ff']['min']}..{w['ground_ff']['max']} fF to substrate, up to {w['bit_line_coupling_ff']['max']} fF to the",
            f"*     neighbouring bit lines and {w['supply_coupling_ff']['min']}..{w['supply_coupling_ff']['max']} fF to VDD / VSS metal, all",
            "*     lumped to VSS); junction, XJbl/XJblb = one off access device",
            f"*     per replaced row as extracted (bit-line diffusion {j['as_um2']:g} um^2 / {j['ps_um']:g} um), wordline",
            "*     at VSS, storage side at VDD;",
        ]
    else:
        head += [
            "*  1. nothing in the stand-in: this is the CONTROL deck, 20 fF per bit line as committed;",
        ]
    head += [
        "*  2. the probes at the end: behavioural sources that read s_en and the selected",
        "*     columns' BL - BLB and drive nothing back.",
        "* Recorded quantity, no threshold; see the records' Limits.",
        "*  3. the read-path probes after them (issue #869): wl_en and q_clk against half of VDD, and on",
        "*     I/O slices 0 and 4 the latch input nodes mbl / mblb against half of VDD. They read only.",
    ]
    return head


def latch(bit: int, side: str) -> str:
    """The `v(...)` of one latch input node of I/O slice `bit`: the slice's
    `mbl` / `mblb`, the nets `sa_latch`'s `bl` / `blb` pins resolve to."""
    return f"v(XDUT.XXio{bit}.{side})"


def half_node(bit: int, side: str) -> str:
    """The probe node that is `latch(bit, side)` against half of VDD."""
    return f"p_{side}{bit}_h"


def path_sources() -> list:
    """The read-path probe sources: `wl_en`, `q_clk` and, on `LATCH_BITS`, the
    two latch input nodes, each against half of the corner's own VDD (only
    the nodes whose half-VDD crossing is measured need the reference)."""
    return [
        "Bp_wlen p_wlen 0 V='v(XDUT.wl_en)-v(VDD)/2'",
        "Bp_qclk p_qclk 0 V='v(XDUT.q_clk)-v(VDD)/2'",
    ] + [f"Bp_{side}{b}h {half_node(b, side)} 0 V='{latch(b, side)}-v(VDD)/2'" for b in LATCH_BITS for side in SIDES]


def gen_klt(
    standin: str = "layout",
    load: dict | None = None,
    dut_include: str = smoke.DUT_INCLUDE,
    head: list | None = None,
) -> str:
    """The body: smoke.gen_klt() under this bench's banner and stand-in, then the probes.
    `dut_include` and `head` name another DUT include and banner for a
    simulation-only variant (`variant_deck`)."""
    if standin not in ("layout", "20ff"):
        raise ValueError(f"unknown stand-in {standin!r}")
    load = load_doc() if load is None else load
    cards = standin_layout(load) if standin == "layout" else smoke.standin_20ff
    out = [
        smoke.gen_klt(banner=banner(standin, load) if head is None else head, dut_include=dut_include, standin=cards).rstrip("\n")
    ]
    w = out.append
    w("* probes (issue #851): s_en against half of the corner's own VDD, and BL - BLB of every")
    w("* column a read selects. B-sources take no current from the nodes they read.")
    w("Bp_sen p_sen 0 V='v(XDUT.s_en)-v(VDD)/2'")
    for c in probed_columns():
        w(f"Bp_d{c} p_d{c} 0 V='v(XDUT.BL{c})-v(XDUT.BLB{c})'")
    w("* read-path probes (issue #869): wl_en and q_clk, and on I/O slices 0 and 4 the latch input nodes")
    w("* mbl / mblb, each against half of the corner's own VDD. They read only, as above.")
    out += path_sources()
    return "\n".join(out) + "\n"


def _window(i: int) -> str:
    return f"FROM={smoke.edge(i):g}n TO={smoke.edge(i) + smoke.PERIOD:g}n"


def _crossing(name: str, node: str, i: int, kind: str) -> dict:
    """When `node` next crosses zero, rising (`RISE`) or falling (`FALL`),
    inside cycle `i`."""
    return {"name": name, "spice": f".meas tran {name} WHEN v({node})=0 {kind}=1 {_window(i)}", "unit": "s"}


def _find(name: str, expr: str, at: str) -> dict:
    return {"name": name, "spice": f".meas tran {name} FIND {expr} {at}", "unit": "V"}


def diff_probes() -> list:
    """Per read cycle: when `s_en` rises through VDD/2 inside that cycle, and
    the selected column's BL - BLB then, for each of the 32 bits. The search
    is bounded to the cycle (`FROM`/`TO`), so a read in which `s_en` never
    rises reports no value instead of the next read's."""
    meas = []
    for i, o in read_ops():
        win = f"WHEN v(p_sen)=0 RISE=1 FROM={smoke.edge(i):g}n TO={smoke.edge(i) + smoke.PERIOD:g}n"
        meas.append({"name": f"t_sen_op{i}", "spice": f".meas tran t_sen_op{i} {win}", "unit": "s"})
        for b in range(WORD_BITS):
            meas.append(
                {
                    "name": f"dbl{b}_op{i}",
                    "spice": f".meas tran dbl{b}_op{i} FIND v(p_d{column(o, b)}) {win}",
                    "unit": "V",
                }
            )
    return meas


def path_probes() -> list:
    """Per read cycle (#869): the `wl_en` rising and falling and the `q_clk`
    rising crossings; every slice's stored-bit side (`low<b>_qclk`: `mbl` for
    a stored 0, `mblb` for a stored 1) at the `q_clk` crossing; and on
    `LATCH_BITS` the other side there (`high<b>_qclk`), both nodes at the
    `s_en` crossing and at the `Q` sample instant, plus when each node next
    falls through half of VDD inside the cycle. That last one is the only
    probe allowed to find nothing: a node that never falls is `not_reached`,
    which is the recorded answer."""
    meas = []
    for i, o in read_ops():
        for key, node, kind in (("wlen", "p_wlen", "RISE"), ("wlenf", "p_wlen", "FALL"), ("qclk", "p_qclk", "RISE")):
            meas.append(_crossing(f"t_{key}_op{i}", node, i, kind))
        at_qclk = f"WHEN v(p_qclk)=0 RISE=1 {_window(i)}"
        at_sen = f"WHEN v(p_sen)=0 RISE=1 {_window(i)}"
        at_end = f"AT={smoke.edge(i) + smoke.SAMPLE:g}n"
        for b in range(WORD_BITS):
            low = _low_side(o[6] >> b & 1)
            meas.append(_find(f"low{b}_qclk_op{i}", latch(b, low), at_qclk))
            if b not in LATCH_BITS:
                continue
            other = SIDES[1 - SIDES.index(low)]
            meas.append(_find(f"high{b}_qclk_op{i}", latch(b, other), at_qclk))
            for side in SIDES:
                meas.append(_find(f"{side}{b}_sen_op{i}", latch(b, side), at_sen))
                meas.append(_find(f"{side}{b}_end_op{i}", latch(b, side), at_end))
                crossing = _crossing(f"thalf{side}{b}_op{i}", half_node(b, side), i, "FALL")
                crossing["on_unreached"] = "null"
                meas.append(crossing)
    return meas


# --- simulation-only variants (issue #869) ------------------------------------
VARIANT_TEXT = {
    "eqn_wl_en": (
        "The 32 io_slice instances' latch-gate pin (io_slice port wl_en_n: the eqn input of",
        "sa_latch, the common gate of pull-ups MPE1 and MPE2) is tied to the controller's",
        "active-high access pulse wl_en instead of its inverse wl_en_n, so the pull-ups are",
        "OFF during an access and ON in idle (the wiring sim/sense-latch-precharge, #854,",
        "measured at 20 fF). Isolates: the eqn pull-ups opposing the latch's pull-down.",
    ),
    "qclk_later": (
        f"sram_ctrl's chain from s_en to q_clk carries {QCLK_EXTRA_STAGES} more inv_dly stages",
        "(XXdq3 now drives s_d1 and XXdq4 .. XXdq10 end at s_d), so the Q register is strobed",
        "that much later after s_en. Isolates: the latch pulling the selected bit line below",
        "the Q flop's threshold too late for q_clk.",
    ),
    "sym_load": (
        "Every io_slice carries a second, unloaded Q flop on mblb (XXfsym mblb q_clk qsym",
        "qsyb VDD VSS dff), so the latch's two input nodes see the same flop load. Isolates:",
        "the latch offset sim/sa-offset (#876) infers from the Q-flop input load on mbl alone.",
    ),
}


def variant_header(variant: str) -> str:
    return "\n".join(
        [
            f"* Simulation-only DUT variant '{variant}' for the read-path comparison of issue #869.",
            "* GENERATED by sim/macro-smoke/bl_load.py gen-variant from",
            "* sim/macro-smoke/testbench/sram_256x32.noarray.spice -- do not hand-edit.",
            "*",
            f"* The edit ({variant}):",
        ]
        + [f"*   {ln}" for ln in VARIANT_TEXT[variant]]
        + [
            "* Nothing under design/ or layout/ is altered: this file exists to separate candidate",
            "* causes by measurement and is not a proposed change.",
        ]
    ) + "\n"


def _one_line(lines, prefix, expected):
    """Index of the one line that starts with `prefix`; it must be `expected`."""
    hits = [i for i, ln in enumerate(lines) if ln.startswith(prefix)]
    if len(hits) != 1 or lines[hits[0]] != expected:
        raise SystemExit(
            f"bl_load: the array-stripped DUT has {len(hits)} lines starting {prefix!r}, expected exactly the one "
            f"{expected!r} -- the netlist changed; re-derive the variants before regenerating."
        )
    return hits[0]


def variant_dut(variant: str, text=None) -> str:
    """The array-stripped DUT with the one edit `variant` names, under a header
    that says so. Fails loudly, generating nothing, if `VARIANT_DUT` (the
    pre-fix DUT of record 20261221-234509-c85f461) lacks the shape the edit
    relies on."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}")
    lines = list((VARIANT_DUT.read_text() if text is None else text).splitlines())
    if variant == "eqn_wl_en":
        io = [i for i, ln in enumerate(lines) if ln.startswith("XXio")]
        if len(io) != 32:
            raise SystemExit(
                f"bl_load: the array-stripped DUT has {len(io)} XXio instance lines, expected 32 -- "
                "the macro top netlist changed; re-derive the variants before regenerating."
            )
        for i in io:
            tokens = lines[i].split(" ")
            if tokens.count("wl_en_n") != 1 or " ".join(tokens) != lines[i]:
                raise SystemExit(
                    f"bl_load: XXio line {i + 1} of the array-stripped DUT does not name wl_en_n "
                    "exactly once -- the io_slice pin order or the latch gate wiring changed; "
                    "re-derive the variants before regenerating."
                )
            tokens[tokens.index("wl_en_n")] = "wl_en"
            lines[i] = " ".join(tokens)
    elif variant == "qclk_later":
        k = _one_line(lines, "XXdq3 ", "XXdq3 dq3 s_d VDD VSS inv_dly")
        _one_line(lines, "XXqn ", "XXqn s_en s_d q_clk_i VDD VSS nand2")
        n = QCLK_EXTRA_STAGES
        chain = ["XXdq3 dq3 s_d1 VDD VSS inv_dly"]
        chain += [f"XXdq{4 + j} s_d{1 + j} s_d{2 + j} VDD VSS inv_dly" for j in range(n - 1)]
        chain += [f"XXdq{3 + n} s_d{n} s_d VDD VSS inv_dly"]
        lines[k : k + 1] = chain
    else:
        k = _one_line(lines, "XXfq ", "XXfq mbl q_clk q_out qnc VDD VSS dff")
        lines.insert(k + 1, "XXfsym mblb q_clk qsym qsyb VDD VSS dff")
    return variant_header(variant) + "\n".join(lines) + "\n"


def variant_banner(variant: str) -> list:
    return [
        f"* Read-path comparison '{variant}' -- klt sim circuit BODY (issue #869). SIMULATION ONLY.",
        "* GENERATED by sim/macro-smoke/bl_load.py gen-variant -- do not hand-edit.",
        "*",
        f"* The DUT include is {VARIANT_DIR}/sram_256x32.noarray.{variant}.spice, a generated copy of",
        "* the array-stripped macro netlist with one edit (stated in its header).",
        "*",
        "* Everything else is the layout-derived-load deck of this bench: sim/macro-smoke/smoke.py's",
        "* gen_klt() circuit and stimulus, the layout-derived bit-line stand-in and the probes.",
        "* A controlled comparison on one corner, recorded with no threshold; not a proposed change.",
    ]


def variant_deck(variant: str) -> str:
    """The layout-derived-load deck including `variant`'s DUT copy."""
    return gen_klt(
        dut_include=f".include './sram_256x32.noarray.{variant}.spice'", head=variant_banner(variant)
    )


def variant_request(variant: str, corner: str) -> dict:
    """The sweep's request for `variant_deck`: on the one corner `corner` of
    `VARIANT_CORNERS`, without the sharding block (one unit); or, for a
    variant in `VARIANT_SWEEPS` and `corner` `"sweep"`, the whole ratified
    matrix, sharded like the main sweep."""
    if corner == "sweep":
        if variant not in VARIANT_SWEEPS:
            raise ValueError(f"{variant!r} is not swept over the matrix")
        return klt_request(f"tb_readpath_{variant}.klt.spice")
    process, vdd, temp = VARIANT_CORNERS[corner]
    req = klt_request(f"tb_readpath_{variant}.klt.spice")  # the request sits beside its deck
    del req["remote"]
    req["corners"] = {
        "process": [{"name": process, "sections": [LIB_SECTION[process]]}],
        "supply_v": {"vvdd": [float(vdd)]},
        "temperature_c": [int(temp)],
    }
    return req


def generated_variants(root=HERE) -> dict:
    """Every file `gen-variant` writes, keyed by path relative to `root`."""
    out = {}
    for v in VARIANTS:
        out[f"{VARIANT_DIR}/{v}/sram_256x32.noarray.{v}.spice"] = variant_dut(v)
        out[f"{VARIANT_DIR}/{v}/tb_readpath_{v}.klt.spice"] = variant_deck(v)
        corners = list(VARIANT_CORNERS) + (["sweep"] if v in VARIANT_SWEEPS else [])
        for corner in corners:
            out[f"{VARIANT_DIR}/{v}/{v}_{corner}.json"] = json.dumps(variant_request(v, corner), indent=2) + "\n"
    return out


def klt_request(body: str = "../" + BODY) -> dict:
    """smoke.klt_request()'s Q probes (same names, same times) plus the differential and read-path probes."""
    ops = smoke.OPS
    meas = q_probes((f"op{i}", smoke.edge(i) + smoke.SAMPLE) for i, o in enumerate(ops) if o[6] is not None)
    req = base_request(body, f"0.02n {smoke.edge(len(ops) - 1) + smoke.PERIOD:g}n", meas + diff_probes() + path_probes())
    req["remote"] = {"hosts": REMOTE_HOSTS}
    return req


def grade_diff(corner) -> dict:
    """One corner's differential, signed towards the data, in volts.

    Returns `collected` (every probe of every read present, each `s_en`
    crossing inside its own cycle), `missing` (probes without a value),
    `read1` / `read0` as `(volts, op index, bit)` for the smallest
    differential of each polarity (None if that polarity has no value), and
    `t_sen` as `{op index: seconds after that cycle's CLK edge}`."""
    vals = measurement_values(corner)
    missing = 0
    best = {1: None, 0: None}
    t_sen = {}
    for i, o in read_ops():
        t = vals.get(f"t_sen_op{i}")
        lo = smoke.edge(i) * 1e-9
        in_cycle = t is not None and lo <= t < lo + smoke.PERIOD * 1e-9
        if not in_cycle:
            missing += 1 + WORD_BITS
            continue
        t_sen[i] = t - lo
        for b in range(WORD_BITS):
            d = vals.get(f"dbl{b}_op{i}")
            if d is None:
                missing += 1
                continue
            bit = o[6] >> b & 1
            signed = d if bit else -d
            if best[bit] is None or signed < best[bit][0]:
                best[bit] = (signed, i, b)
    return {
        "collected": missing == 0,
        "missing": missing,
        "read1": best[1],
        "read0": best[0],
        "t_sen": t_sen,
    }


def words_read(words) -> dict:
    """What `Q` returned in each sampled cycle, counted off the rows the
    corner's verdict was rolled up from (`klt_bench.ops_words`: each word
    digitised once, at half of the corner's own VDD).

    `words` is those rows, in cycle order; the three counts are over every
    sampled bit the report carries a value for. A bit without a value is in
    neither direction, by the verdict's own mask (`unknown_bits`); a bit with
    a value is counted as it digitised, defined or not."""
    sampled = one_as_zero = zero_as_one = 0
    for w in words:
        measured = ~w["unknown_bits"] & ((1 << WORD_BITS) - 1)
        sampled += WORD_BITS - w["unmeasured_bits"]
        one_as_zero += bin(w["expected"] & ~w["got"] & measured).count("1")
        zero_as_one += bin(~w["expected"] & w["got"] & measured).count("1")
    return {"words": words, "sampled": sampled, "one_as_zero": one_as_zero, "zero_as_one": zero_as_one}



def _unreached(corner) -> set:
    """Names whose target the analysis never reached, as `klt sim` reports a
    measurement carrying `on_unreached: "null"`: no value, status
    `not_reached`. A name the report carries twice is not one of them: an
    ambiguous probe is uncollected, never `never`."""
    seen, twice, never = set(), set(), set()
    for m in corner.get("measurements") or []:
        if not isinstance(m, dict) or not isinstance(m.get("name"), str):
            continue
        (twice if m["name"] in seen else seen).add(m["name"])
        if m.get("status") == "not_reached":
            never.add(m["name"])
    return never - twice


def _low_side(data: int) -> str:
    """The latch node a read of `data` pulls down: `mbl` for a stored 0 (it is
    what the flop clocks), `mblb` for a stored 1."""
    return "mblb" if data else "mbl"


def _classify(half: dict, low: str, to_qclk: float) -> str:
    """How a probed bit-read went, from its two half-VDD crossings (seconds
    after `s_en`, None where the cycle never reached them) and the `s_en` to
    `q_clk` interval: which side fell first decides, then whether that was
    by `q_clk`."""
    if half[low] is not None and (half[low] <= min(half[s] for s in SIDES if half[s] is not None)):
        return ON_TIME if half[low] <= to_qclk else LATE
    return WRONG if any(half[s] is not None for s in SIDES) else NEVER


def _settled(end: dict, low: str, vdd: float) -> str:
    """Which side of the pair sat below half of VDD at the sample instant."""
    down = {s for s in SIDES if end[s] < vdd / 2}
    if down == {low}:
        return DATA
    if down == set(SIDES):
        return BOTH
    return OTHER if down else NEITHER


def _signed(nodes: dict, data: int) -> tuple:
    """`(mbl - mblb signed towards the data, mbl, mblb)`."""
    d = nodes["mbl"] - nodes["mblb"]
    return (d if data else -d, nodes["mbl"], nodes["mblb"])


def grade_path(corner) -> dict:
    """One corner's read path (#869): the controller crossings and, per read
    and bit, the latch input nodes at `q_clk`; on `LATCH_BITS` also the nodes
    at `s_en` and at the sample instant, each side's half-VDD crossing after
    `s_en` and the class the crossings give.

    Returns `collected` (every probe of every read present, each control
    crossing inside its own cycle and in the committed order `wl_en` rise,
    `s_en` rise, `q_clk` rise, `wl_en` fall), `missing` (probes without a
    value; a crossing the cycle never reached is a value), `reads` as
    `{op index: {"t": {crossing: seconds after the CLK edge}, "bits": {bit:
    row}}}` -- a row's `at` holds the stored bit's side at `q_clk` for every
    bit and the other side on `LATCH_BITS` -- `counts` / `end_counts` as
    `{stored bit: {class: bit-reads}}` over `LATCH_BITS`, `above_half` /
    `below_half` as `{stored bit: bit-reads}` over all 32 bits (the stored
    bit's side at `q_clk` against half of the corner's own VDD) and
    `latch_sen` / `latch_end` as `{op index: {bit: _signed(...)}}` over
    `LATCH_BITS`. Everything here is recorded, not graded."""
    vals = measurement_values(corner)
    never = _unreached(corner)
    vdd = corner["supply_v"]["vvdd"]
    missing = 0
    reads, latch_sen, latch_end = {}, {}, {}
    counts = {d: dict.fromkeys(CLASSES, 0) for d in (0, 1)}
    end_counts = {d: dict.fromkeys(END_STATES, 0) for d in (0, 1)}
    above, below = {0: 0, 1: 0}, {0: 0, 1: 0}
    per_read = 3 + WORD_BITS + len(LATCH_BITS) * 7
    for i, o in read_ops():
        lo, hi = smoke.edge(i) * 1e-9, (smoke.edge(i) + smoke.PERIOD) * 1e-9
        t = {}
        for key in ("t_sen", "t_wlen", "t_wlenf", "t_qclk"):
            v = vals.get(f"{key}_op{i}")
            if v is None or not lo <= v < hi:
                break
            t[key] = v
        if len(t) < 4 or not t["t_wlen"] <= t["t_sen"] <= t["t_qclk"] <= t["t_wlenf"]:
            missing += per_read
            continue
        reads[i] = {"t": {k: v - lo for k, v in t.items()}, "bits": {}}
        bits = reads[i]["bits"]
        for b in range(WORD_BITS):
            data = o[6] >> b & 1
            low = _low_side(data)
            other = SIDES[1 - SIDES.index(low)]
            row = {
                "data": data,
                "low": low,
                "at": {low: vals.get(f"low{b}_qclk_op{i}")},
                "half": None,
                "end": None,
                "cls": None,
                "end_cls": None,
            }
            bits[b] = row
            if row["at"][low] is None:
                missing += 1
                continue
            (above if row["at"][low] >= vdd / 2 else below)[data] += 1
            if b not in LATCH_BITS:
                continue
            row["at"][other] = vals.get(f"high{b}_qclk_op{i}")
            if row["at"][other] is None:
                missing += 1
                continue
            sen = {s: vals.get(f"{s}{b}_sen_op{i}") for s in SIDES}
            end = {s: vals.get(f"{s}{b}_end_op{i}") for s in SIDES}
            half, bad = dict.fromkeys(SIDES), 0
            for s in SIDES:
                name = f"thalf{s}{b}_op{i}"
                v = vals.get(name)
                if v is None:
                    bad += name not in never
                elif not t["t_sen"] <= v < hi:
                    bad += 1  # outside this read's cycle, or before the latch was enabled
                else:
                    half[s] = v - t["t_sen"]
            row.update(half=half, end=end)
            absent = sum(v is None for v in sen.values()) + sum(v is None for v in end.values())
            if bad or absent:
                missing += bad + absent
                continue
            row["cls"] = _classify(half, low, t["t_qclk"] - t["t_sen"])
            counts[data][row["cls"]] += 1
            row["end_cls"] = _settled(end, low, vdd)
            end_counts[data][row["end_cls"]] += 1
            latch_sen.setdefault(i, {})[b] = _signed(sen, data)
            latch_end.setdefault(i, {})[b] = _signed(end, data)
    return {
        "collected": missing == 0,
        "missing": missing,
        "reads": reads,
        "counts": counts,
        "end_counts": end_counts,
        "above_half": above,
        "below_half": below,
        "latch_sen": latch_sen,
        "latch_end": latch_end,
    }


def _span(values, nd=3) -> str:
    """`min..max` of the finite values, in ns; empty if there are none."""
    values = [v for v in values if v is not None]
    if not values:
        return ""
    return f"{min(values) * 1e9:.{nd}f}..{max(values) * 1e9:.{nd}f}ns"


def path_line(label: str, path) -> str:
    """The `RESULT:` line of one corner's read path: the control intervals
    over the corner's reads, the stored bit's side at `q_clk` over every
    bit-read, and over `LATCH_BITS` when that side crossed half of VDD, the
    class and what had settled by the sample instant."""
    if path is None:
        return f"RESULT: {label} readpath uncollected (no corner to grade)"
    if not path["collected"]:
        return f"RESULT: {label} readpath uncollected ({path['missing']} probes without a value)"
    reads = list(path["reads"].values())
    probed = [(b["data"], b) for r in reads for b in r["bits"].values() if b["half"] is not None]
    half, cls, end = [], [], []
    for d in (0, 1):
        span = _span(b["half"][b["low"]] for data, b in probed if data == d)
        never = sum(1 for data, b in probed if data == d and b["half"][b["low"]] is None)
        half.append(f"read{d} {span + ' ' if span else ''}never={never}")
        cls.append(f"read{d}: " + " ".join(f"{c}={path['counts'][d][c]}" for c in CLASSES))
        end.append(f"read{d} " + " ".join(f"{e}={path['end_counts'][d][e]}" for e in END_STATES))
    total = {d: path["above_half"][d] + path["below_half"][d] for d in (0, 1)}
    return (
        f"RESULT: {label} readpath "
        f"wlen_sen={_span(r['t']['t_sen'] - r['t']['t_wlen'] for r in reads)} "
        f"sen_qclk={_span(r['t']['t_qclk'] - r['t']['t_sen'] for r in reads)} "
        f"sen_rise_wlen_fall={_span(r['t']['t_wlenf'] - r['t']['t_sen'] for r in reads)}; "
        f"low side at q_clk above half: read0 {path['above_half'][0]} of {total[0]}, "
        f"read1 {path['above_half'][1]} of {total[1]}; "
        f"half-VDD after s_en (bits 0, 4): {', '.join(half)}; "
        f"class (bits 0, 4): {', '.join(cls)}; "
        f"settled at the sample instant toward: {', '.join(end)}; recorded, not graded"
    )


def declares_path(rep: dict) -> bool:
    """Whether the report answers a request that declared the read-path
    probes (every request since #869): any one of them is among the report's
    declared measurements or among any corner's, so a report that lost some
    is graded, and found uncollected, instead of passing unprobed. A report of
    the earlier request, such as the three committed ones of record
    20261221-175221-518770e, carries none and has no read path to grade:
    `grade_report` leaves `path` empty for it."""
    names = {m["name"] for m in path_probes()}
    carriers = [rep, *(rep.get("corners") or [])]
    return any(
        isinstance(m, dict) and m.get("name") in names for c in carriers for m in c.get("measurements") or []
    )


def grade_report(rep: dict, subset: bool = False) -> list:
    """Every ratified corner, in matrix order, as a row dict: `label`,
    `words` (PASS / FAIL / OPEN / the reason there is nothing to grade) and
    the `grade_diff()`, `words_read()` and `grade_path()` fields. Each carried
    corner's words are rebuilt once (`ops_words`); the verdict rolls those rows
    up (`grade_ops_words`) and `words_read()` counts off them, so the tally is
    the detail behind the verdict and cannot disagree with it. With `subset`,
    only the corners the report carries (a single-corner control run); a
    corner outside the matrix is a row either way. `path` is the read path
    only where the request declared its probes."""
    index = index_corners(rep.get("corners"))
    keys = matrix_keys()
    wants_path = declares_path(rep)
    rows = []
    for key in keys + [k for k in index if k not in keys]:
        got = index.get(key, [])
        row = {"key": key, "label": report_label(*key), "diff": None, "read": None, "path": None, "detail": ""}
        if key not in keys:
            row["words"] = "OPEN"
            row["detail"] = "corner outside the ratified matrix"
        elif not got:
            if subset:
                continue
            row["words"] = "OPEN"
            row["detail"] = "uncollected: corner absent from the report"
        elif len(got) > 1:
            row["words"] = "OPEN"
            row["detail"] = f"uncollected: corner carried {len(got)} times"
        else:
            sampled = ops_words(got[0], smoke.OPS)
            v = grade_ops_words(sampled)
            row["words"] = v["status"]
            row["detail"] = (
                f"words_bad={v['words_bad']} unmeasured_bits={v['unmeasured_bits']} undefined_bits={v['undefined_bits']}"
            )
            row["diff"] = grade_diff(got[0])
            row["read"] = words_read(sampled)
            if wants_path:
                row["path"] = grade_path(got[0])
        rows.append(row)
    return rows


def _mv(entry) -> str:
    return "-" if entry is None else f"{entry[0] * 1e3:.1f}"


def _where(entry) -> str:
    return "" if entry is None else f" (op{entry[1]} bit {entry[2]})"


def minimum(rows):
    """`(volts, label, polarity, op, bit)` of the smallest collected differential, or None."""
    cands = []
    for r in rows:
        d = r["diff"]
        if d and d["collected"]:
            for pol in (1, 0):
                e = d[f"read{pol}"]
                if e is not None:
                    cands.append((e[0], r["label"], pol, e[1], e[2]))
    return min(cands) if cands else None


def _word_summary(words) -> str:
    """List sampled words in order, marking incomplete words by cycle."""
    if all(not w["unmeasured_bits"] and not w["undefined_bits"] and w["got"] == w["expected"] for w in words):
        return "as expected"
    out = []
    for w in words:
        if w["unmeasured_bits"] or w["undefined_bits"]:
            label = f"op{w['op']} ({w['unmeasured_bits']} unmeasured, {w['undefined_bits']} undefined)"
        else:
            label = f"{w['got']:08X}"
        if out and out[-1][0] == label:
            out[-1][1] += 1
        else:
            out.append([label, 1])
    return " ".join(label + (f" x{n}" if n > 1 else "") for label, n in out)


def check_klt(report, subset=False) -> int:
    """Print `RESULT:` lines for a report of klt_request(). Exit 1 if any
    corner's words FAIL, else 2 if any corner is OPEN or its differential or
    read path is not fully collected, else 0; a report of the request before
    the read-path probes has none to collect. Neither the differential nor
    the read path ever fails a corner."""
    with open(report) as f:
        rep = json.load(f)
    rows = grade_report(rep, subset)
    wants_path = declares_path(rep)
    if not rows:
        print("RESULT: smoke = OPEN over 0 corners")
        return 2
    fail = sum(r["words"] == "FAIL" for r in rows)
    open_ = sum(
        r["words"] == "OPEN"
        or not (r["diff"] and r["diff"]["collected"])
        or (wants_path and not (r["path"] and r["path"]["collected"]))
        for r in rows
    )
    for r in rows:
        d = r["diff"]
        if d is None:
            diff = "differential uncollected"
        elif not d["collected"]:
            diff = f"differential uncollected ({d['missing']} probes without a value)"
        else:
            diff = (
                f"diff_read1_min={_mv(d['read1'])}mV{_where(d['read1'])} "
                f"diff_read0_min={_mv(d['read0'])}mV{_where(d['read0'])}"
            )
        print(f"RESULT: {r['label']} {r['words']} ({r['detail']}) {diff}")
        if r["path"] is not None:
            print(path_line(r["label"], r["path"]))
    read = [r["read"] for r in rows if r["read"]]
    if read:
        print(
            f"RESULT: sampled bits = {sum(x['sampled'] for x in read)}: "
            f"a 1 read as 0 in {sum(x['one_as_zero'] for x in read)}, "
            f"a 0 read as 1 in {sum(x['zero_as_one'] for x in read)}"
        )
    low = minimum(rows)
    if low is not None:
        print(
            f"RESULT: differential minimum = {low[0] * 1e3:.1f} mV at {low[1]} "
            f"(read of a {low[2]}, op{low[3]} [{smoke.OPS[low[3]][0]}] bit {low[4]}); recorded, not graded"
        )
    print(f"RESULT: smoke = {'FAIL' if fail else 'OPEN' if open_ else 'PASS'} over {len(rows)} corners")
    return 1 if fail else 2 if open_ else 0


TABLE_HEAD = [
    "Corner",
    "Words",
    "min differential, read of a 1 (mV)",
    "min differential, read of a 0 (mV)",
    "`s_en` after `CLK` (ns)",
    "`Q` in the sampled cycles, in order",
]


def table(report) -> str:
    """The record's per-corner table: word verdict, the smallest differential
    of each polarity with the read and bit it came from, the span of the
    `s_en` crossing over the corner's reads, and the words `Q` returned (`as
    expected`, or the words themselves). An uncollected corner or
    differential is written in its row."""
    with open(report) as f:
        rows = grade_report(json.load(f))
    out = ["| " + " | ".join(TABLE_HEAD) + " |", "|" + "---|" * len(TABLE_HEAD)]
    for r in rows:
        d = r["diff"]
        words = r["words"] if r["words"] == "PASS" else f"{r['words']} ({r['detail']})"
        if d is None:
            cells = ["uncollected"] * 4
        else:
            ts = sorted(d["t_sen"].values())
            span = f"{ts[0] * 1e9:.2f}..{ts[-1] * 1e9:.2f}" if ts else "uncollected"
            if d["collected"]:
                cells = [f"{_mv(d[k])}{_where(d[k])}" for k in ("read1", "read0")] + [span]
            else:
                cells = [f"uncollected ({d['missing']} probes without a value)"] * 2 + [span]
            cells.append(_word_summary(r["read"]["words"]))
        out.append(f"| `{r['label']}` | {words} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


PATH_TABLE_HEAD = [
    "Corner",
    "Words",
    "`wl_en` rise to `s_en` rise (ns)",
    "`s_en` rise to `q_clk` rise (ns)",
    "`s_en` rise to `wl_en` fall (ns)",
    "`mbl` at `q_clk`, stored 0 (V)",
    "`mblb` at `q_clk`, stored 1 (V)",
    "stored bit's side at or above half of VDD at `q_clk` (stored 0 of 52, stored 1 of 108)",
    "`mbl - mblb` at `s_en`, bits 0 and 4, signed towards the data (mV)",
    "half-VDD crossing after `s_en`, bits 0 and 4 (ns)",
    "class from the crossings, bits 0 and 4 (stored 0; stored 1)",
    "settled toward at the sample instant, bits 0 and 4 (stored 0; stored 1)",
]


def _vspan(values) -> str:
    values = [v for v in values if v is not None]
    return f"{min(values):.3f}..{max(values):.3f}" if values else "uncollected"


def path_cells(r) -> list:
    """One corner's read-path cells under `PATH_TABLE_HEAD`, after Corner and
    Words; an uncollected read path is written in each."""
    path = r["path"]
    if path is None:
        empty = "not probed" if r["read"] is not None else "uncollected"
        return [empty] * (len(PATH_TABLE_HEAD) - 2)
    if not path["collected"]:
        return [f"uncollected ({path['missing']} probes without a value)"] * (len(PATH_TABLE_HEAD) - 2)
    reads = list(path["reads"].values())
    bits = [(b["data"], b) for rd in reads for b in rd["bits"].values()]
    probed = [(d, b) for d, b in bits if b["half"] is not None]
    low_at = {d: [b["at"][b["low"]] for dd, b in bits if dd == d] for d in (0, 1)}
    at_sen = [(op, b, v) for op, rows in path["latch_sen"].items() for b, v in rows.items()]
    half, cls, end = [], [], []
    for d in (0, 1):
        span = _span(b["half"][b["low"]] for dd, b in probed if dd == d)
        never = sum(1 for dd, b in probed if dd == d and b["half"][b["low"]] is None)
        half.append(f"stored {d}: {span + ' ' if span else ''}never={never}")
        cls.append(f"stored {d}: " + " ".join(f"{c}={path['counts'][d][c]}" for c in CLASSES))
        end.append(f"stored {d}: " + " ".join(f"{e}={path['end_counts'][d][e]}" for e in END_STATES))
    sen = []
    for d in (0, 1):
        mine = [(op, b, v) for op, b, v in at_sen if smoke.OPS[op][6] >> b & 1 == d]
        if not mine:
            sen.append(f"stored {d} -")
            continue
        op, b, v = min(mine, key=lambda x: x[2][0])
        sen.append(f"stored {d} {_mv(v)} (op{op} bit {b})")
    return [
        _span(rd["t"]["t_sen"] - rd["t"]["t_wlen"] for rd in reads),
        _span(rd["t"]["t_qclk"] - rd["t"]["t_sen"] for rd in reads),
        _span(rd["t"]["t_wlenf"] - rd["t"]["t_sen"] for rd in reads),
        _vspan(low_at[0]),
        _vspan(low_at[1]),
        f"{path['above_half'][0]} of {path['above_half'][0] + path['below_half'][0]}, "
        f"{path['above_half'][1]} of {path['above_half'][1] + path['below_half'][1]}",
        " / ".join(sen),
        ", ".join(half),
        "; ".join(cls),
        "; ".join(end),
    ]


def path_table(report) -> str:
    """The read-path table of a #869 record: per corner the control intervals,
    the stored bit's side at `q_clk` over every bit-read, and over bits 0 and
    4 the latch differential at `s_en`, the half-VDD crossings, the class and
    the settled state. An uncollected corner or read path is written in its
    row."""
    with open(report) as f:
        rows = grade_report(json.load(f))
    out = ["| " + " | ".join(PATH_TABLE_HEAD) + " |", "|" + "---|" * len(PATH_TABLE_HEAD)]
    for r in rows:
        words = r["words"] if r["words"] == "PASS" else f"{r['words']} ({r['detail']})"
        out.append(f"| `{r['label']}` | {words} | " + " | ".join(path_cells(r)) + " |")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    gk = sub.add_parser("gen-klt")
    gk.add_argument("--standin", choices=("layout", "20ff"), default="layout")
    gk.add_argument("--out", help="default: the committed deck of --standin")
    gk.add_argument("--request-out", help="default: the committed request of --standin")
    ck = sub.add_parser("check-klt")
    ck.add_argument("report")
    ck.add_argument("--subset", action="store_true", help="grade only the corners the report carries (a control run)")
    tb = sub.add_parser("table")
    tb.add_argument("report")
    pt = sub.add_parser("path-table")
    pt.add_argument("report")
    gv = sub.add_parser("gen-variant", help="write the simulation-only DUT variants, their decks and requests")
    gv.add_argument("--check", action="store_true", help="exit 1 if any file would change")
    gv.add_argument("--out-dir", default=str(HERE))
    a = ap.parse_args(argv)
    if a.cmd == "gen-klt":
        deck, req = (BODY, REQUEST) if a.standin == "layout" else (CONTROL_BODY, CONTROL_REQUEST)
        out = Path(a.out or HERE / deck)
        out.write_text(gen_klt(a.standin))
        request = Path(a.request_out or HERE / req)
        body = os.path.relpath(out.resolve(), request.resolve().parent)
        request.write_text(json.dumps(klt_request(body), indent=2) + "\n")
        return 0
    if a.cmd == "gen-variant":
        drift = False
        for rel, text in generated_variants(Path(a.out_dir)).items():
            path = Path(a.out_dir) / rel
            if a.check:
                same = path.is_file() and path.read_text() == text
                drift |= not same
                print(f"{'ok   ' if same else 'DRIFT'} {rel}")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
        return 1 if drift else 0
    if a.cmd == "check-klt":
        return check_klt(a.report, a.subset)
    if a.cmd == "path-table":
        sys.stdout.write(path_table(a.report))
        return 0
    sys.stdout.write(table(a.report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
