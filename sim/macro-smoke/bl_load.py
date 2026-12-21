#!/usr/bin/env python3
"""Macro write/read smoke at a layout-derived bit-line load (issue #851).

    bl_load.py gen-klt [--standin layout|20ff] [--out ...] [--request-out ...]
    bl_load.py check-klt <klt-sim-report.json> [--subset]
    bl_load.py table <klt-sim-report.json>          # the record's per-corner rows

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
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
sys.path.insert(0, str(HERE))
from klt_bench import (  # noqa: E402
    base_request,
    grade_ops_corner,
    index_corners,
    matrix_keys,
    q_probes,
    read_word,
    report_label,
)
import smoke  # noqa: E402

LOAD_JSON = HERE.parent / "pex" / "bitline-load" / "bitline-load.json"
LOAD_REL = "sim/pex/bitline-load/bitline-load.json"
BODY = "testbench/tb_macro_write_read_blload.klt.spice"
REQUEST = "requests/macro_write_read_blload.json"
WORD_BITS = 32
MUX = 4  # columns per I/O slice; A[1:0] selects one (col_decode: csel<A[1:0]>)

# Each corner takes 5-7 minutes, and a batch job is killed at the fleet's
# whole-job ceiling, so the 27 corners go out as shards of at most two (the
# reason sim/access-power's request carries the same block).
REMOTE_HOSTS = 14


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
    ]
    return head


def gen_klt(standin: str = "layout", load: dict | None = None) -> str:
    """The body: smoke.gen_klt() under this bench's banner and stand-in, then the probes."""
    if standin not in ("layout", "20ff"):
        raise ValueError(f"unknown stand-in {standin!r}")
    load = load_doc() if load is None else load
    cards = standin_layout(load) if standin == "layout" else smoke.standin_20ff
    out = [smoke.gen_klt(banner=banner(standin, load), standin=cards).rstrip("\n")]
    w = out.append
    w("* probes (issue #851): s_en against half of the corner's own VDD, and BL - BLB of every")
    w("* column a read selects. B-sources take no current from the nodes they read.")
    w("Bp_sen p_sen 0 V='v(XDUT.s_en)-v(VDD)/2'")
    for c in probed_columns():
        w(f"Bp_d{c} p_d{c} 0 V='v(XDUT.BL{c})-v(XDUT.BLB{c})'")
    return "\n".join(out) + "\n"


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


def klt_request(body: str = "../" + BODY) -> dict:
    """smoke.klt_request()'s Q probes (same names, same times) plus the differential probes."""
    ops = smoke.OPS
    meas = q_probes((f"op{i}", smoke.edge(i) + smoke.SAMPLE) for i, o in enumerate(ops) if o[6] is not None)
    req = base_request(body, f"0.02n {smoke.edge(len(ops) - 1) + smoke.PERIOD:g}n", meas + diff_probes())
    req["remote"] = {"hosts": REMOTE_HOSTS}
    return req


def _finite_value(raw):
    if isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def grade_diff(corner) -> dict:
    """One corner's differential, signed towards the data, in volts.

    Returns `collected` (every probe of every read present, each `s_en`
    crossing inside its own cycle), `missing` (probes without a value),
    `read1` / `read0` as `(volts, op index, bit)` for the smallest
    differential of each polarity (None if that polarity has no value), and
    `t_sen` as `{op index: seconds after that cycle's CLK edge}`."""
    vals = {}
    for m in corner.get("measurements") or []:
        name = m["name"]
        # Keep the name even when the first value is null. Every repeat is ambiguous.
        vals[name] = None if name in vals else m.get("value")
    missing = 0
    best = {1: None, 0: None}
    t_sen = {}
    for i, o in read_ops():
        t = _finite_value(vals.get(f"t_sen_op{i}"))
        lo = smoke.edge(i) * 1e-9
        in_cycle = t is not None and lo <= t < lo + smoke.PERIOD * 1e-9
        if not in_cycle:
            missing += 1 + WORD_BITS
            continue
        t_sen[i] = t - lo
        for b in range(WORD_BITS):
            d = _finite_value(vals.get(f"dbl{b}_op{i}"))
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


class SampledWord(NamedTuple):
    op: int
    expected: int
    value: int
    undefined: int
    unmeasured: int


def words_read(corner) -> dict:
    """What `Q` returned in each sampled cycle, by the shared rule
    (`klt_bench.read_word`: digitised at half of the corner's own VDD).

    `words` lists the sampled words and their bit counts in cycle order; the three
    counts are over every sampled bit the report carries a value for. The
    verdict stays `grade_ops_corner`'s: this is the detail behind it."""
    vdd = corner["supply_v"]["vvdd"]
    vals = {
        m["name"]: float(m["value"])
        for m in corner.get("measurements") or []
        if m["name"].startswith("q") and m.get("value") is not None
    }
    words = []
    sampled = one_as_zero = zero_as_one = 0
    for i, o in enumerate(smoke.OPS):
        if o[6] is None:
            continue
        probes = [vals.get(f"q{b}_op{i}") for b in range(WORD_BITS)]
        got, undefined, unmeasured = read_word(probes, vdd)
        measured = sum(1 << b for b, v in enumerate(probes) if v is not None)
        words.append(SampledWord(i, o[6], got, undefined, unmeasured))
        sampled += WORD_BITS - unmeasured
        one_as_zero += bin(o[6] & ~got & measured).count("1")
        zero_as_one += bin(~o[6] & got & measured).count("1")
    return {"words": words, "sampled": sampled, "one_as_zero": one_as_zero, "zero_as_one": zero_as_one}


def grade_report(rep: dict, subset: bool = False) -> list:
    """Every ratified corner, in matrix order, as a row dict: `label`,
    `words` (PASS / FAIL / OPEN / the reason there is nothing to grade) and
    the `grade_diff()` and `words_read()` fields. With `subset`, only the
    corners the report carries (a single-corner control run); a corner
    outside the matrix is a row either way."""
    index = index_corners(rep.get("corners"))
    keys = matrix_keys()
    rows = []
    for key in keys + [k for k in index if k not in keys]:
        got = index.get(key, [])
        row = {"key": key, "label": report_label(*key), "diff": None, "read": None, "detail": ""}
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
            v = grade_ops_corner(got[0], smoke.OPS)
            row["words"] = v["status"]
            row["detail"] = (
                f"words_bad={v['words_bad']} unmeasured_bits={v['unmeasured_bits']} undefined_bits={v['undefined_bits']}"
            )
            row["diff"] = grade_diff(got[0])
            row["read"] = words_read(got[0])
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
    if all(not w.unmeasured and not w.undefined and w.value == w.expected for w in words):
        return "as expected"
    out = []
    for w in words:
        if w.unmeasured or w.undefined:
            label = f"op{w.op} ({w.unmeasured} unmeasured, {w.undefined} undefined)"
        else:
            label = f"{w.value:08X}"
        if out and out[-1][0] == label:
            out[-1][1] += 1
        else:
            out.append([label, 1])
    return " ".join(label + (f" x{n}" if n > 1 else "") for label, n in out)


def check_klt(report, subset=False) -> int:
    """Print `RESULT:` lines for a report of klt_request(). Exit 1 if any
    corner's words FAIL, else 2 if any corner is OPEN or its differential is
    not fully collected, else 0. The differential never fails a corner."""
    with open(report) as f:
        rows = grade_report(json.load(f), subset)
    if not rows:
        print("RESULT: smoke = OPEN over 0 corners")
        return 2
    fail = sum(r["words"] == "FAIL" for r in rows)
    open_ = sum(r["words"] == "OPEN" or not (r["diff"] and r["diff"]["collected"]) for r in rows)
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    gk = sub.add_parser("gen-klt")
    gk.add_argument("--standin", choices=("layout", "20ff"), default="layout")
    gk.add_argument("--out", default=str(HERE / BODY))
    gk.add_argument("--request-out", default=str(HERE / REQUEST))
    ck = sub.add_parser("check-klt")
    ck.add_argument("report")
    ck.add_argument("--subset", action="store_true", help="grade only the corners the report carries (a control run)")
    tb = sub.add_parser("table")
    tb.add_argument("report")
    a = ap.parse_args(argv)
    if a.cmd == "gen-klt":
        Path(a.out).write_text(gen_klt(a.standin))
        request = Path(a.request_out)
        body = os.path.relpath(Path(a.out).resolve(), request.resolve().parent)
        request.write_text(json.dumps(klt_request(body), indent=2) + "\n")
        return 0
    if a.cmd == "check-klt":
        return check_klt(a.report, a.subset)
    sys.stdout.write(table(a.report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
