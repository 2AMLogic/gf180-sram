#!/usr/bin/env python3
"""Dynamic energy per read/write access on the macro-smoke netlist (#329).

    access_power.py gen-klt [--out ...] [--request-out ...]   # klt sim body + request
    access_power.py check-klt <klt-sim-report.json>

`gen-klt` emits the *same* circuit and the *same* stimulus as
`sim/macro-smoke/smoke.py gen-klt` -- it imports that generator rather than
forking its 800-odd generated lines -- and differs from it only in the
measurement set of the request it writes beside it: two `.meas tran ... INTEG
i(vvdd)` windows, one per full clock cycle of one write and one read, plus the
read cycle's functional `FIND v(Q[*])` probes.

`check-klt` converts each corner's integrated supply charge to energy per
access at that corner's own supply (`E = Q x VDD`), checks that the read cycle
actually returned the expected word, and fails closed: a corner missing from
the report, a duplicated corner, a null measurement, a repeated measurement
name, or a read that did not return `0xDEADBEEF` is
reported `OPEN`, never dropped; a non-physical charge is `FAIL`.

Recorded quantity, no threshold: see `sim/access-power/README.md` and the
records' "Limits" for what the number does and does not include.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "sim" / "macro-smoke"))
sys.path.insert(0, str(REPO_ROOT / "sim" / "lib"))
import smoke  # noqa: E402  (path-injected import, as measurements/generate_report.py does)

# The request skeleton, the Q-word grading rule (#388), the report-corner
# index (#582) and the report corner label (#611) have a single owner,
# sim/lib/klt_bench.py, next to corner_matrix.
from klt_bench import (  # noqa: E402
    base_request,
    index_corners,
    matrix_keys,
    measurement_values,
    q_probes,
    read_word,
    report_label,
)

# The DUT include as this body needs it (one checked-in copy, not a second one here).
OUR_INCLUDE = ".include '../../macro-smoke/testbench/sram_256x32.noarray.spice'"

# The two operations whose cycles are integrated, by their `smoke.OPS` label:
# an edge-to-edge window, so the control-pulse chain, bit-line restore and
# output charging that follow the edge are all inside the number.
WRITE_LABEL = "write A7"
READ_LABEL = "read A7"

# Measurement name, smoke operation label, and output label in report order.
CHARGE_CYCLES = (
    ("q_write", WRITE_LABEL, "write"),
    ("q_read", READ_LABEL, "read"),
)
CHARGE_NAMES = tuple(name for name, _, _ in CHARGE_CYCLES)

# ngspice reports the current *through* a voltage source as flowing from its
# `+` node into the source, so `i(vvdd)` is negative while VVDD supplies the
# circuit. The raw `.meas ... INTEG` is kept unsigned in SPICE and negated
# here, so the committed report holds the simulator's own number and the
# convention lives in exactly one place.
CHARGE_SIGN = -1.0


def op_index(label):
    """Index of `label` in `smoke.OPS`, or a loud failure if it moved."""
    for i, o in enumerate(smoke.OPS):
        if o[0] == label:
            return i
    raise SystemExit(
        f"access_power: no operation labelled {label!r} in smoke.OPS -- the "
        "macro-smoke stimulus changed; re-derive the integration windows "
        "before regenerating this testbench."
    )


def window(i):
    """The full clock cycle of `smoke.OPS[i]`, in ns: edge to the next edge."""
    return smoke.edge(i), smoke.edge(i) + smoke.PERIOD


def charge_probes():
    """The two cycle-charge measurement cards, `q_write` then `q_read`: each
    a `.meas tran ... INTEG i(vvdd)` over one full clock cycle of its
    operation, in C, raw (the graders convert with `supplied_charge`). The one
    owner of that definition for every bench integrating i(vvdd) --
    sim/sense-latch-precharge imports these cards rather than retyping them
    (#923) -- and a fresh list on every call, since each caller extends it in
    place with its own probes."""
    meas = []
    for name, label, _ in CHARGE_CYCLES:
        t0, t1 = window(op_index(label))
        meas.append(
            {
                "name": name,
                "spice": f".meas tran {name} INTEG i(vvdd) FROM={t0:g}n TO={t1:g}n",
                "unit": "C",
            }
        )
    return meas


def supplied_charge(raw):
    """One decoded `INTEG i(vvdd)` sample -> `(q, physical)`: the supplied
    charge `q` in C, and whether it is finite and positive. The one owner of
    that rule for both energy graders; what a missing sample or a
    non-physical charge does to a verdict stays with each grader."""
    q = raw * CHARGE_SIGN
    return q, math.isfinite(q) and q > 0.0


def gen_klt():
    """The macro-smoke circuit body, under this bench's own banner and pointed
    at the one checked-in `sram_256x32.noarray.spice`. Identical cards
    otherwise: the energy is attributable to the same operating point the
    functional smoke already grades."""
    banner = [
        "* Macro dynamic access energy -- klt sim circuit BODY (issue #329).",
        "* GENERATED by sim/access-power/access_power.py gen-klt -- do not hand-edit.",
        "*",
        "* The circuit and the stimulus are sim/macro-smoke/smoke.py's gen_klt()",
        "* verbatim (imported, not copied): the same reduced two-row array, the same",
        "* 20 fF bit-line stand-ins, the same 32 x 20 fF Q[*] output load, the same",
        "* ten-cycle PWL stimulus. Only the request's measurement set differs --",
        "* requests/access_power.json integrates i(vvdd) over one write cycle and",
        "* one read cycle instead of sampling Q. The DUT include points at the one",
        "* checked-in copy under sim/macro-smoke/testbench/ rather than a second one.",
        "* Recorded quantity, no threshold; see the records' Limits.",
    ]
    return smoke.gen_klt(banner=banner, dut_include=OUR_INCLUDE)


def klt_request():
    """The `klt sim` request for gen_klt(): 27 corners, two cycle-charge
    integrals, and the read cycle's 32 functional `Q` probes. The skeleton is
    sim/lib/klt_bench.py's (#388); this bench adds its sharding block."""
    meas = charge_probes()
    ts = smoke.edge(op_index(READ_LABEL)) + smoke.SAMPLE
    meas += q_probes([("rd", ts)])
    req = base_request(
        "../testbench/tb_access_power.klt.spice",
        f"0.02n {smoke.edge(len(smoke.OPS) - 1) + smoke.PERIOD:g}n",
        meas,
    )
    # Each corner of this deck takes ~5-7 minutes, so 27 of them serially
    # in one batch job (~2.6 h) is killed at the fleet's whole-job ceiling
    # with every unit reported `batch_job_timeout`. Shard it: 14 hosts is
    # at most 2 units per shard, each comfortably inside the ceiling. The
    # same reason `sim/macro-smoke`'s 27-corner run of this deck went out
    # as 9 shards (its record's fleet array).
    req["remote"] = {"hosts": 14}
    return req


def grade_corner(c, expected_word):
    """One corner -> (status, note). `energies` in J, `charges` in C."""
    vdd = c["supply_v"]["vvdd"]
    meas = measurement_values(c, allow_nonfinite=CHARGE_NAMES)

    charges, bad = {}, []
    for name in CHARGE_NAMES:
        q = meas.get(name)
        if q is None:
            bad.append(f"{name}=unmeasured")
            continue
        q, physical = supplied_charge(q)
        if not physical:
            bad.append(f"{name}={q:.4g}C non-physical")
        charges[name] = q

    word, undefined, unmeasured = read_word(
        [meas.get(f"q{b}_rd") for b in range(32)], vdd
    )
    if unmeasured:
        return "OPEN", f"unmeasured_q_bits={unmeasured}"
    if undefined:
        return "OPEN", f"undefined_q_bits={undefined}"
    if word != expected_word:
        return "OPEN", f"read_word=0x{word:08X} expected=0x{expected_word:08X}"
    if bad:
        status = "OPEN" if any(name not in charges for name in CHARGE_NAMES) else "FAIL"
        return status, " ".join(bad)

    parts = []
    for name, _, op in CHARGE_CYCLES:
        q = charges[name]
        parts.append(f"e_{op}={q * vdd / 1e-12:.4g} pJ (q={q / 1e-12:.4g} pC)")
    return "PASS", " ".join(parts) + f" vdd={vdd:g} V"


def check_klt(report):
    """Grade a `klt sim` report of klt_request(). Prints one `RESULT:` line per
    expected corner -- a corner absent from the report, or a corner the report
    carries more than once, is `OPEN`, not dropped -- then one `OPEN` line per
    report row outside the matrix (an off-grid supply or temperature), named
    by its own axes, then the rollup. Exit 1 on any FAIL, 2 if only OPEN rows
    remain, else 0."""
    rep = json.loads(Path(report).read_text())
    expected_word = smoke.OPS[op_index(READ_LABEL)][6]
    if expected_word is None:
        raise SystemExit(
            f"access_power: smoke.OPS[{READ_LABEL!r}] declares no expected word; "
            "the functional read check cannot be graded."
        )

    index = index_corners(rep.get("corners") or [])

    expected = matrix_keys()
    fail = open_ = 0
    for key in expected:
        rows = index.pop(key, [])
        label = report_label(*key)
        if len(rows) > 1:
            # The report carries two corners under one identity: whichever
            # copy graded better, the report is ambiguous. Fail closed.
            status, note = "OPEN", "duplicate corner in report"
        elif not rows:
            status, note = "OPEN", "corner absent from report"
        else:
            label = rows[0].get("corner_id") or label
            status, note = grade_corner(rows[0], expected_word)
        fail += status == "FAIL"
        open_ += status == "OPEN"
        print(f"RESULT: {label} {status} ({note})")
    for key, rows in sorted(index.items()):
        open_ += 1
        # Named by the axes that put the row off the grid, not by the label
        # the report gives it: a label is not evidence of the temperature, and
        # one that still reads as a ratified corner would print beside that
        # corner's own absent row (#841). A differing label rides along.
        label = report_label(*key)
        note = "corner not in the ratified 27-point matrix"
        reported = rows[-1].get("corner_id")
        if reported and reported != label:
            note = f"{note}; reported as {reported}"
        if len(rows) > 1:
            note = f"duplicate corner in report; {note}"
        print(f"RESULT: {label} OPEN ({note})")

    total = len(expected) + len(index)
    roll = "FAIL" if fail else "OPEN" if open_ else "PASS"
    print(f"RESULT: access_power = {roll} over {total} corners ({open_} open, {fail} fail)")
    return 1 if fail else 2 if open_ else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    gk = sub.add_parser("gen-klt")
    gk.add_argument("--out", default="sim/access-power/testbench/tb_access_power.klt.spice")
    gk.add_argument("--request-out", default="sim/access-power/requests/access_power.json")
    ck = sub.add_parser("check-klt")
    ck.add_argument("report")
    a = ap.parse_args()
    if a.cmd == "gen-klt":
        Path(a.out).write_text(gen_klt())
        Path(a.request_out).write_text(json.dumps(klt_request(), indent=2) + "\n")
    else:
        sys.exit(check_klt(a.report))
