#!/usr/bin/env python3
"""Sense-latch precharge polarity on the macro netlist: one paired
nominal-corner measurement (issue #854).

    polarity.py gen-klt [--check]          # bodies, requests and the inverted DUT copy
    polarity.py check-klt <baseline.json> <inverted.json>
    polarity.py retain <klt-sim-report.json>...            # host paths out of fresh evidence

`sa_latch`'s MPE1 and MPE2 pull the muxed bit-line pair to VDD. Their common
gate (`eqn`) was wired to the I/O slice port `wl_en_n`, which the macro top
tied to the controller's inverted access pulse, so the netlist this bench
recorded enabled both pull-ups during an access and disabled them in idle --
the opposite of `design/generate_periphery.py`'s stated intent ("keep the latch
nodes at VDD whenever no access is in flight"). This bench measures what that
does to a read and a write. #869 has since moved the committed netlist to the
`inverted` wiring (the gate on `wl_en`); both legs run on the pre-fix DUT the
records cite, `RECORDED_DUT`, so they replay that comparison.

Two legs, one corner each (`tt`, 3.30 V, 25 C), the same circuit, the same
20 fF bit-line stand-ins and the same ten-cycle stimulus:

`baseline`  the wiring as recorded: `.include`s the pre-fix array-stripped
            DUT `sim/macro-smoke/netlist-snapshots/20261221-234509-c85f461-dut.spice`.
`inverted`  a simulation-only copy of it in which the 32 `XXio<n>` instances'
            latch-gate pin is tied to `wl_en` instead of `wl_en_n`, so the
            pull-ups are off during an access and on in idle. That is the only
            electrical difference (32 tokens on 32 instance lines); nothing
            under `design/` or `layout/` changes.

Both bodies are `sim/macro-smoke/smoke.py`'s `gen_klt()` verbatim (imported,
not forked), so the baseline leg runs at exactly the operating point the
functional smoke grades. The measurement set, shared by both legs:

- every sampled `Q` word of the smoke stimulus (`q{b}_op{i}`, decoded by
  `klt_bench.read_word` from the exact requested names), including the masked
  write and its readback;
- `q_write` and `q_read`: `INTEG i(vvdd)` over the same edge-to-edge cycle
  windows `sim/access-power` integrates (imported from `access_power.py`);
- the latch gate voltage in idle (40 ns, between accesses, and the `CEN`=1
  cycle's sample instant) and at sense enable. ngspice merges a subcircuit
  port node into the net wired to it, so the latch's `eqn` pin has no vector
  of its own: it is the controller output net itself, read as `wl_en_n` in
  the baseline leg and `wl_en` in the inverted leg. That is the one card that
  differs between the two measurement sets (same names throughout); being
  one net, it is probed once, not per slice;
- the latch's two input nodes (the I/O slice's `mbl` and `mblb`, the nets the
  latch's `bl`/`blb` pins resolve to) on bits 0 and 4 at sense enable -- the first rising crossing of VDD/2 by `s_en` -- of the two
  reads of opposite data on those bits ("read A7" = `0xDEADBEEF`, "read 3C" =
  `0x12345678`), and at the first read's `Q` sample instant;
- the `VDD/2` crossing times of `wl_en`, `s_en` and `q_clk` in the "read A7"
  cycle, which is where a change in control-net loading shows, and of `s_en`
  in the "read 3C" cycle, so that read's samples are bound to their cycle.

Grading is fail-closed. A leg is OPEN if its report lacks the nominal corner,
carries it more than once, or is missing any measurement (a repeated name
counts as missing, `Q` probes included), or if a crossing falls outside its own
cycle window (that read's differentials are then withheld); FAIL if a sampled word is wrong or
undefined, a charge is non-physical, or the gate is not at the rail its leg's
name claims (a report of the committed wiring passed off as `inverted` fails
here). The sign convention lives in this file: the differential is
`V(bl) - V(blb)` at the latch, positive when the non-inverting input is
higher, which is the data-1 side (`XXfq` clocks `mbl`); energy is
`E = -INTEG(i(vvdd)) x VDD`. A differential whose sign disagrees with the
stored bit is reported (`sign_ok=0`), not failed: the sampled words decide
function.

The requests run one corner each, so `klt sim` keeps them on the host
(`--backend local`). They pin the repo's ngspice environment through
`options.ngspice_init`, the `set` lines of `deck_adapter.SPICEINIT_TEXT`
(`spec/environment-pin-decision.md`), and keep the engine log
(`options.keep_artifacts`).

Recorded quantities, no threshold; see `README.md` and the record's "Limits".
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("sense-latch-precharge", "macro-smoke", "access-power", "lib"):
    sys.path.insert(0, str(REPO_ROOT / "sim" / _rel))

import access_power as ap  # noqa: E402  (path-injected import, as access_power.py does)
import smoke  # noqa: E402
from corner_matrix import LIB_SECTION  # noqa: E402
from deck_adapter import SPICEINIT_TEXT  # noqa: E402
from klt_bench import (  # noqa: E402
    base_request,
    index_corners,
    q_probes,
    read_word,
    report_label,
)

LEGS = ("baseline", "inverted")
BENCH = "sim/sense-latch-precharge"

# The one point of the ratified 27-corner matrix both legs run: process,
# supply in V, temperature in C.
NOMINAL = ("tt", 3.30, 25)
HALF_VDD = NOMINAL[1] / 2

IDLE_PROBE_NS = 40.0
IDLE_LABEL = "idle (CEN=1) no write"
DIFF_BITS = (0, 4)
# OPS label -> the short tag in measurement names; both reads are sampled.
READS = (("read A7", "rdA7"), ("read 3C", "rd3C"))
READ_LABEL = {tag: label for label, tag in READS}
# measurement tag -> (control net, the pulse whose rising-edge ordinal it takes)
TIMING = (("wlen", "wl_en", "wl_en"), ("sen", "s_en", "s_en"), ("qclk", "q_clk", "q_clk"))

# Every recorded crossing as `<control>_<read tag>` (measurement `t_<key>`).
CROSSINGS = tuple(f"{name}_{READS[0][1]}" for name, _, _ in TIMING) + (f"sen_{READS[1][1]}",)

# The array-stripped DUT both legs ran, as records 20261221-191732-0606f37 and
# 20261221-204412-771e5be cite it (sha256 61514f9590100c8a49b2c5df296fb72309c0f60a07ee7d254060d650cb2d1bd):
# the netlist before #869's fix, whose io_slice latch gate follows wl_en_n.
# The committed DUT now carries that fix (the gate on wl_en, this bench's
# `inverted` wiring), so both legs include the snapshot to stay the comparison
# the records describe.
RECORDED_DUT = "sim/macro-smoke/netlist-snapshots/20261221-234509-c85f461-dut.spice"
RECORDED_DUT_TEXT = (REPO_ROOT / RECORDED_DUT).read_text()
INVERTED_DUT_NAME = "sram_256x32.noarray.eqn_wl_en.spice"
BASELINE_INCLUDE = f".include '../../{RECORDED_DUT.removeprefix('sim/')}'"
INVERTED_INCLUDE = f".include './{INVERTED_DUT_NAME}'"

INVERTED_HEADER = "\n".join(
    [
        "* Simulation-only DUT for the 'inverted' leg of sim/sense-latch-precharge (issue #854).",
        "* GENERATED by sim/sense-latch-precharge/polarity.py gen-klt from",
        "* sim/macro-smoke/testbench/sram_256x32.noarray.spice -- do not hand-edit.",
        "* The 32 io_slice instances' latch-gate pin (io_slice port wl_en_n: the eqn input",
        "* of sa_latch, the common gate of pull-ups MPE1 and MPE2) is tied to the controller's",
        "* active-high access pulse wl_en instead of its inverse wl_en_n, so the pull-ups are",
        "* off during an access and on in idle. Those 32 tokens on the 32 XXio lines are the",
        "* only electrical difference from the committed netlist. Not a design change: nothing",
        "* under design/ or layout/ is altered by this file.",
    ]
) + "\n"

OUTPUTS = (
    f"{BENCH}/testbench/sram_256x32.noarray.eqn_wl_en.spice",
    f"{BENCH}/testbench/tb_sa_polarity_baseline.klt.spice",
    f"{BENCH}/testbench/tb_sa_polarity_inverted.klt.spice",
    f"{BENCH}/requests/sa_polarity_baseline.json",
    f"{BENCH}/requests/sa_polarity_inverted.json",
)

CHARGE_SIGN = ap.CHARGE_SIGN
RAIL = 0.2
# The net feeding every latch's eqn pin in each leg: ngspice merges the latch
# port into it, so it is the only place the gate can be read.
GATE_NET = {"baseline": "wl_en_n", "inverted": "wl_en"}
GATE_MEAS = (
    ("eqn_idle_40n", "idle"),
    ("eqn_idle_174n", "idle"),
    ("eqn_sen_rdA7", "sen"),
)
# What the gate must read for a leg to be the wiring its name claims.
GATE_EXPECT = {
    "baseline": {"idle": "high", "sen": "low"},
    "inverted": {"idle": "low", "sen": "high"},
}
GATE_READING = {
    "baseline": "pull-ups on during an access, off in idle",
    "inverted": "pull-ups off during an access, on in idle",
}


def nominal_key():
    """The corner both legs run, as a `klt_bench.corner_key`."""
    process, vdd, temp = NOMINAL
    return (process, round(float(vdd), 3), int(temp))


def op_index(label):
    return ap.op_index(label)


def rise_ordinal(i, pulse):
    """1-based index of cycle `i`'s rising edge of `pulse` among that pulse's
    rising edges over the whole stimulus, for `.meas ... RISE=`. `wl_en`
    rises once per access cycle (CEN=0); `s_en` and `q_clk` once per read
    cycle (CEN=0, GWEN=1), since the controller gates both with `rd_q`."""
    reads = pulse in ("s_en", "q_clk")
    return 1 + sum(1 for o in smoke.OPS[:i] if o[1] == 0 and (o[2] == 1 or not reads))


def latch(bit, side):
    """The `v(...)` of one input of the latch on I/O slice `bit`: `sa_latch`'s
    `bl`/`blb` pins, which ngspice names after the slice's own `mbl`/`mblb`."""
    return f"v(xdut.xxio{bit}.{'mbl' if side == 'bl' else 'mblb'})"


def gate(leg):
    """The `v(...)` of the net feeding every latch's `eqn` pin in `leg`."""
    return f"v(xdut.{GATE_NET[leg]})"


def _find(name, expr):
    return {"name": name, "spice": f".meas tran {name} FIND {expr}", "unit": "V"}


def _sense_when(i):
    """Sense enable of cycle `i`: the `s_en` rising VDD/2 crossing. A literal,
    because ngspice refuses an expression as a WHEN target; it is HALF_VDD of
    the one corner the requests name."""
    return f"v(xdut.s_en)={HALF_VDD:g} RISE={rise_ordinal(i, 's_en')}"


def measurements(leg):
    """The `.meas` list of one leg's request (the module docstring lists it);
    the two legs differ only in the net the three gate cards read."""
    meas = []
    for name, label in (("q_write", ap.WRITE_LABEL), ("q_read", ap.READ_LABEL)):
        t0, t1 = ap.window(op_index(label))
        meas.append(
            {
                "name": name,
                "spice": f".meas tran {name} INTEG i(vvdd) FROM={t0:g}n TO={t1:g}n",
                "unit": "C",
            }
        )
    meas += q_probes(
        (f"op{i}", smoke.edge(i) + smoke.SAMPLE)
        for i, o in enumerate(smoke.OPS)
        if o[6] is not None
    )

    tag = READS[0][1]
    i0 = op_index(READ_LABEL[tag])
    when0 = _sense_when(i0)
    at0 = f"AT={smoke.edge(i0) + smoke.SAMPLE:g}n"
    meas.append(_find("eqn_idle_40n", f"{gate(leg)} AT={IDLE_PROBE_NS:g}n"))
    meas.append(
        _find("eqn_idle_174n", f"{gate(leg)} AT={smoke.edge(op_index(IDLE_LABEL)) + smoke.SAMPLE:g}n")
    )
    meas.append(_find("eqn_sen_rdA7", f"{gate(leg)} WHEN {when0}"))

    for label, short in READS:
        when = _sense_when(op_index(label))
        for b in DIFF_BITS:
            for pin in ("bl", "blb"):
                meas.append(_find(f"{pin}_b{b}_sen_{short}", f"{latch(b, pin)} WHEN {when}"))
    # The second read's sense-enable instant, so its samples can be bound to
    # that cycle's window (read A7's is in TIMING below).
    other = READS[1][1]
    meas.append(
        {
            "name": f"t_sen_{other}",
            "spice": f".meas tran t_sen_{other} WHEN {_sense_when(op_index(READ_LABEL[other]))}",
            "unit": "s",
        }
    )
    for b in DIFF_BITS:
        for pin in ("bl", "blb"):
            meas.append(_find(f"{pin}_b{b}_sample_{tag}", f"{latch(b, pin)} {at0}"))

    for name, net, pulse in TIMING:
        meas.append(
            {
                "name": f"t_{name}_{tag}",
                "spice": (
                    f".meas tran t_{name}_{tag} WHEN v(xdut.{net})={HALF_VDD:g}"
                    f" RISE={rise_ordinal(i0, pulse)}"
                ),
                "unit": "s",
            }
        )
    return meas


def inverted_dut(text=None):
    """The committed array-stripped macro netlist with the 32 `XXio<n>`
    instances' `wl_en_n` argument replaced by `wl_en`, under this bench's
    header. Every other byte is the committed file's. Fails loudly, generating
    nothing, if the committed file lacks the shape the substitution relies on:
    exactly 32 `XXio` lines, each naming `wl_en_n` exactly once."""
    lines = (RECORDED_DUT_TEXT if text is None else text).splitlines()
    io = [i for i, ln in enumerate(lines) if ln.startswith("XXio")]
    if len(io) != 32:
        raise SystemExit(
            f"polarity: {RECORDED_DUT} has {len(io)} XXio instance lines, expected 32 -- "
            "the macro top netlist changed; re-derive the inverted DUT before regenerating."
        )
    out = list(lines)
    for i in io:
        tokens = out[i].split(" ")
        if tokens.count("wl_en_n") != 1 or " ".join(tokens) != out[i]:
            raise SystemExit(
                f"polarity: {RECORDED_DUT} line {i + 1} is an XXio instance that does not "
                "name wl_en_n exactly once; the io_slice pin order or the latch gate "
                "wiring changed -- re-derive the inverted DUT before regenerating."
            )
        tokens[tokens.index("wl_en_n")] = "wl_en"
        out[i] = " ".join(tokens)
    return INVERTED_HEADER + "\n".join(out) + "\n"


def banner(leg):
    """The body's leading comment lines: what the leg is, and that everything
    but the DUT include is `smoke.gen_klt()`'s."""
    wiring = {
        "baseline": (
            "the committed wiring: the latch gate follows wl_en_n, so the pull-ups",
            "are on during an access and off in idle",
        ),
        "inverted": (
            "a simulation-only DUT copy in which the latch gate follows wl_en, so the",
            "pull-ups are off during an access and on in idle",
        ),
    }[leg]
    return [
        f"* Sense-latch precharge polarity, '{leg}' leg -- klt sim circuit BODY (issue #854).",
        "* GENERATED by sim/sense-latch-precharge/polarity.py gen-klt -- do not hand-edit.",
        "*",
        f"* The DUT is {wiring[0]} {wiring[1]}.",
        "*",
        "* The circuit and the stimulus are sim/macro-smoke/smoke.py's gen_klt() verbatim",
        "* (imported, not copied): the same reduced two-row array, the same 20 fF bit-line",
        "* stand-ins, the same 32 x 20 fF Q[*] output load, the same ten-cycle PWL stimulus.",
        "* Only the DUT include and the request's measurement set differ from the smoke",
        "* bench; the energy windows are sim/access-power's. Recorded quantity, no",
        "* threshold; one corner (tt, 3.30 V, 25 C); see the record's Limits.",
    ]


def body(leg):
    include = {"baseline": BASELINE_INCLUDE, "inverted": INVERTED_INCLUDE}[leg]
    return smoke.gen_klt(banner=banner(leg), dut_include=include)


def request(leg):
    """The `klt sim` request for `body(leg)`: the one nominal corner, the
    shared measurement set, the pinned ngspice environment and kept logs."""
    req = base_request(
        f"../testbench/tb_sa_polarity_{leg}.klt.spice",
        f"0.02n {smoke.edge(len(smoke.OPS) - 1) + smoke.PERIOD:g}n",
        measurements(leg),
    )
    process, vdd, temp = NOMINAL
    req["corners"] = {
        "process": [{"name": process, "sections": [LIB_SECTION[process]]}],
        "supply_v": {"vvdd": [float(vdd)]},
        "temperature_c": [int(temp)],
    }
    req["options"]["ngspice_init"] = [
        ln for ln in SPICEINIT_TEXT.splitlines() if ln.startswith("set ")
    ]
    req["options"]["keep_artifacts"] = True
    return req


def generated():
    """Every file `gen-klt` writes, keyed by repo-relative path, in OUTPUTS order."""
    return {
        OUTPUTS[0]: inverted_dut(),
        OUTPUTS[1]: body("baseline"),
        OUTPUTS[2]: body("inverted"),
        OUTPUTS[3]: json.dumps(request("baseline"), indent=2) + "\n",
        OUTPUTS[4]: json.dumps(request("inverted"), indent=2) + "\n",
    }


# --- grading ---------------------------------------------------------------


def values(corner):
    """`{measurement name: float or None}`; a repeated name is ambiguous and
    reads as unmeasured rather than letting last-wins pick a copy."""
    out = {}
    for m in corner.get("measurements") or []:
        v = m.get("value")
        out[m["name"]] = None if (m["name"] in out or v is None) else float(v)
    return out


def level(v, vdd):
    """`high` / `low` outside the defined-bit band of `klt_bench.read_word`
    (the middle 20 % of VDD), else `mid`."""
    if v > (1 - RAIL) * vdd:
        return "high"
    return "low" if v < RAIL * vdd else "mid"


def _some(items, limit=8):
    more = [f"+{len(items) - limit} more"] if len(items) > limit else []
    return ", ".join(items[:limit] + more)


def _v(v):
    return "unmeasured" if v is None else f"{v:.4f}"


def _dv(d):
    return "unmeasured" if d is None else f"{d:+.4f}"


def _diff(vals, a, b):
    va, vb = vals.get(a), vals.get(b)
    return None if va is None or vb is None else va - vb


def _signed_charge(raw):
    """`-INTEG(i(vvdd))`, or None if it is not finite and positive."""
    q = raw * CHARGE_SIGN + 0.0
    return q if math.isfinite(q) and q > 0.0 else None


def grade_leg(leg, report):
    """One leg's report -> its status with reasons, the parsed values, and
    the differences, energies and times derived from them."""
    res = {"leg": leg, "status": "OPEN", "fail": [], "open": []}
    rows = index_corners(report.get("corners") or [])
    res["off_grid"] = [report_label(*k) for k in rows if k != nominal_key()]
    corners = rows.get(nominal_key(), [])
    if len(corners) != 1:
        res["open"].append(
            "corner absent from report" if not corners else f"duplicate corner, {len(corners)} rows"
        )
        return res
    corner = corners[0]
    vdd = res["vdd"] = float(corner["supply_v"]["vvdd"])
    vals = res["vals"] = values(corner)
    tag = READS[0][1]

    # Grade and display the same 32 requested names for each sampled word.
    # Missing samples and measured failures are independent findings.
    res["words"] = {}
    bad_bits = []
    missing_bits = []
    words_bad = 0
    for i, o in enumerate(smoke.OPS):
        if o[6] is None:
            continue
        probes = [vals.get(f"q{b}_op{i}") for b in range(32)]
        word, undefined, unmeasured = read_word(probes, vdd)
        unresolved = []
        word_failures = []
        for b, v in enumerate(probes):
            if v is None:
                missing_bits.append(f"op{i} b{b} unmeasured")
                unresolved.append(f"b{b}")
            elif level(v, vdd) == "mid":
                word_failures.append(f"op{i} b{b} undefined ({v:.4f} V)")
                unresolved.append(f"b{b}")
            elif (word ^ o[6]) & (1 << b):
                word_failures.append(f"op{i} b{b} wrong ({v:.4f} V)")
        words_bad += bool(word_failures)
        bad_bits.extend(word_failures)
        res["words"][f"op{i}"] = (
            f"unresolved({_some(unresolved)})" if undefined or unmeasured else f"0x{word:08X}"
        )
    if bad_bits:
        res["fail"].append(f"words_bad={words_bad}: {_some(bad_bits)}")
    if missing_bits:
        res["open"].append(f"unmeasured_q_bits={len(missing_bits)}: {_some(missing_bits)}")
    res["sample"] = {
        f"b{b}_{tag}": _diff(vals, f"bl_b{b}_sample_{tag}", f"blb_b{b}_sample_{tag}")
        for b in DIFF_BITS
    }

    res["energy"] = {}
    for name in ("q_write", "q_read"):
        raw = vals.get(name)
        if raw is None:
            continue
        q = _signed_charge(raw)
        if q is None:
            res["fail"].append(f"{name}={raw * CHARGE_SIGN + 0.0:g} C non-physical")
            continue
        res["energy"][name] = q * vdd

    res["time"] = {}
    for key in CROSSINGS:
        t = vals.get(f"t_{key}")
        if t is None:
            continue
        t_ns = t * 1e9
        t0 = smoke.edge(op_index(READ_LABEL[key.rsplit("_", 1)[1]]))
        t1 = t0 + smoke.PERIOD
        if not t0 <= t_ns < t1:
            res["open"].append(
                f"t_{key}={t_ns:.4f}ns outside its cycle window [{t0:g}ns, {t1:g}ns)"
            )
            continue
        res["time"][key] = t_ns

    # A sense-enable sample belongs to a read only if that read's own `s_en`
    # crossing was recorded inside its cycle; otherwise it is withheld.
    res["sen"] = {
        f"{pin}_b{b}_{short}": vals.get(f"{pin}_b{b}_sen_{short}")
        if f"sen_{short}" in res["time"]
        else None
        for _, short in READS
        for b in DIFF_BITS
        for pin in ("bl", "blb")
    }
    res["diff"] = {
        f"b{b}_{short}": _diff(res["sen"], f"bl_b{b}_{short}", f"blb_b{b}_{short}")
        for _, short in READS
        for b in DIFF_BITS
    }

    # The sense-triggered gate probe uses the same A7 crossing as its latch
    # inputs. Withhold it before both the polarity check and the display.
    if f"sen_{tag}" not in res["time"]:
        vals[f"eqn_sen_{tag}"] = None

    for name, when in GATE_MEAS:
        v = vals.get(name)
        if v is not None and level(v, vdd) != GATE_EXPECT[leg][when]:
            res["fail"].append(f"eqn_polarity: {name[4:]}={v:.4f} is not {GATE_EXPECT[leg][when]}")

    expected = [m["name"] for m in measurements(leg) if not _is_q_probe(m["name"])]
    missing = sorted(n for n in expected if vals.get(n) is None)
    if missing:
        res["open"].append("unmeasured: " + ", ".join(missing))
    res["status"] = "FAIL" if res["fail"] else "OPEN" if res["open"] else "PASS"
    return res


def _is_q_probe(name):
    return name.startswith("q") and "_op" in name


def leg_lines(res):
    """The `RESULT:` lines of one graded leg."""
    leg = res["leg"]
    label = report_label(*nominal_key())
    reasons = res["fail"] + res["open"]
    detail = "; ".join(reasons) if reasons else "words_bad=0 unmeasured=0"
    out = [f"RESULT: {leg} {label} {res['status']} ({detail})"]
    for off in res["off_grid"]:
        out.append(f"RESULT: coverage {off} OPEN (corner outside the nominal point)")
    if "vals" not in res:
        return out
    vals = res["vals"]
    vdd = res["vdd"]
    tag = READS[0][1]

    out.append(
        f"RESULT: {leg} words "
        + " ".join(f"{op}={word}" for op, word in res["words"].items())
    )
    out.append(
        f"RESULT: {leg} eqn_v "
        + " ".join(f"{name[4:]}={_v(vals.get(name))}" for name, _ in GATE_MEAS)
        + f" ({GATE_READING[leg]})"
    )
    cells = []
    for _, short in READS:
        i = op_index(READ_LABEL[short])
        for b in DIFF_BITS:
            d = res["diff"][f"b{b}_{short}"]
            data = (smoke.OPS[i][6] >> b) & 1
            if d is None:
                sign_ok = "unmeasured"
            else:
                sign_ok = "no_sign" if d == 0 else str(int((d > 0) == bool(data)))
            cells.append(
                f"b{b}_{short}={_dv(d)} (bl={_v(res['sen'][f'bl_b{b}_{short}'])} "
                f"blb={_v(res['sen'][f'blb_b{b}_{short}'])} data={data} sign_ok={sign_ok})"
            )
    out.append(f"RESULT: {leg} d_sen_v bl-blb " + " ".join(cells))
    out.append(
        f"RESULT: {leg} d_sample_v bl-blb "
        + " ".join(f"b{b}_{tag}={_dv(res['sample'][f'b{b}_{tag}'])}" for b in DIFF_BITS)
    )
    parts = []
    for name, op in (("q_write", "write"), ("q_read", "read")):
        if name in res["energy"]:
            e = res["energy"][name]
            parts.append(f"e_{op}={e / 1e-12:.4g} pJ (q={e / vdd / 1e-12:.4g} pC)")
        else:
            parts.append(f"e_{op}=unmeasured")
    out.append(f"RESULT: {leg} " + "; ".join(parts))
    out.append(
        f"RESULT: {leg} t_ns "
        + " ".join(
            f"{key}=" + ("unmeasured" if key not in res["time"] else f"{res['time'][key]:.4f}")
            for key in CROSSINGS
        )
    )
    return out


def pair_lines(base, inv):
    """The inverted-minus-baseline deltas the record quotes."""
    out = [
        "RESULT: pair d_sen_v inverted-baseline "
        + " ".join(
            f"{k}="
            + (
                "unmeasured"
                if base["diff"][k] is None or inv["diff"][k] is None
                else f"{inv['diff'][k] - base['diff'][k]:+.4f}"
            )
            for k in base["diff"]
        )
    ]
    parts = []
    for name, op in (("q_write", "write"), ("q_read", "read")):
        if name in base["energy"] and name in inv["energy"]:
            d = inv["energy"][name] - base["energy"][name]
            parts.append(f"{op}={d / 1e-12:+.4g} ({d / base['energy'][name] * 100:+.1f}%)")
        else:
            parts.append(f"{op}=unmeasured")
    out.append("RESULT: pair e_pj inverted-baseline " + " ".join(parts))
    out.append(
        "RESULT: pair t_ns inverted-baseline "
        + " ".join(
            f"{key}="
            + (
                "unmeasured"
                if key not in base["time"] or key not in inv["time"]
                else f"{inv['time'][key] - base['time'][key]:+.4f}"
            )
            for key in CROSSINGS
        )
    )
    return out


def check_klt(baseline_report, inverted_report):
    """Grade the paired reports. Prints `RESULT:` lines, then returns 1 on any
    FAIL, 2 if only OPEN remains, else 0."""
    results = [
        grade_leg(leg, json.loads(Path(path).read_text()))
        for leg, path in zip(LEGS, (baseline_report, inverted_report), strict=True)
    ]
    by_leg = {r["leg"]: r for r in results}
    lines = [ln for r in results for ln in leg_lines(r)]
    if all("vals" in r for r in results):
        lines += pair_lines(by_leg["baseline"], by_leg["inverted"])
    else:
        lines.append("RESULT: pair inverted-baseline unmeasured (a leg has no nominal corner)")
    fail = sum(r["status"] == "FAIL" for r in results)
    open_ = sum(r["status"] == "OPEN" or bool(r["off_grid"]) for r in results)
    status = "FAIL" if fail else "OPEN" if open_ else "PASS"
    lines.append(f"RESULT: sense_latch_precharge = {status} over 2 legs ({open_} open, {fail} fail)")
    print("\n".join(lines))
    return 1 if fail else 2 if open_ else 0


def retain(report_path):
    """Make a fresh `klt sim` report committable (`sim/README.md`, provenance
    hygiene): move the kept engine log beside the report under the repo's
    corner-id name, point `artifacts.log` at it repo-relatively, drop the deck
    link (the deck is not retained) and record the engine by name. Only those
    fields change; version and hashes stay."""
    report_path = Path(report_path)
    if report_path.is_symlink():
        raise ValueError("retention report must not be a symlink")
    report_path = report_path.resolve()
    run_dir = report_path.parent
    process, vdd, temp = NOMINAL
    kept = run_dir / f"{process}_{temp}c_{vdd:.2f}v.log"
    kept_rel = kept.relative_to(REPO_ROOT).as_posix()
    if kept.exists() or kept.is_symlink():
        raise FileExistsError(f"retained log already exists: {kept}")

    # klt puts the nominal corner's scratch files in this directory under -o.
    # Never let paths echoed in a report select files from another run.
    artifact_dir = run_dir / f"{process}_{vdd:.3f}V_{temp}C".replace(".", "p")
    log = artifact_dir / "ngspice.log"
    deck = artifact_dir / "corner.cir"
    init = artifact_dir / ".spiceinit"
    if artifact_dir.is_symlink() or not artifact_dir.is_dir():
        raise ValueError(f"expected a local corner directory: {artifact_dir}")

    report = json.loads(report_path.read_text())
    (corner,) = report["corners"]
    artifacts = corner["artifacts"]
    for name, path in (("log", log), ("deck", deck)):
        recorded = artifacts[name]
        if not isinstance(recorded, str) or Path(recorded).resolve() != path:
            raise ValueError(f"{name} must belong to the selected run: {path}")
    if not log.is_file():
        raise ValueError(f"missing engine log: {log}")
    for path in (log, deck, init):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"expected a regular file: {path}")
    if set(artifact_dir.iterdir()) - {log, deck, init}:
        raise ValueError(f"unexpected files in corner directory: {artifact_dir}")

    artifacts.update(log=kept_rel, deck=None)
    report["environment"]["ngspice_binary"] = "ngspice"
    text = json.dumps(report, indent=2) + "\n"

    # Publish the log without clobbering an existing destination, even if one
    # appeared after preflight. Replace the report atomically before cleanup.
    with tempfile.TemporaryDirectory(dir=run_dir) as staging:
        staged_report = Path(staging) / report_path.name
        staged_report.write_text(text)
        kept.hardlink_to(log)
        try:
            staged_report.replace(report_path)
        except OSError:
            kept.unlink()
            raise
    log.unlink()
    deck.unlink(missing_ok=True)
    init.unlink(missing_ok=True)  # recorded in the report
    artifact_dir.rmdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    gk = sub.add_parser("gen-klt", help="write the bodies, requests and the inverted DUT copy")
    gk.add_argument("--check", action="store_true", help="exit 1 if any file would change")
    ck = sub.add_parser("check-klt", help="grade the paired reports")
    ck.add_argument("baseline_report")
    ck.add_argument("inverted_report")
    rt = sub.add_parser("retain", help="strip host paths from fresh reports, keep their logs")
    rt.add_argument("reports", nargs="+")
    args = parser.parse_args(argv)
    if args.cmd == "retain":
        for path in args.reports:
            retain(path)
        return 0
    if args.cmd == "check-klt":
        return check_klt(args.baseline_report, args.inverted_report)
    drift = False
    for rel, text in generated().items():
        path = REPO_ROOT / rel
        if args.check:
            same = path.is_file() and path.read_text() == text
            drift |= not same
            print(f"{'ok   ' if same else 'DRIFT'} {rel}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print(f"wrote {rel}")
    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())
