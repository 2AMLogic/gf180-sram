#!/usr/bin/env python3
"""Shared code for the `klt sim` benches: build a request, grade its report.

Rules the graders share:

- A measured Q bit is defined only if it is strictly below 20 % or strictly
  above 80 % of that corner's own VDD. A defined bit reads 1 above VDD/2.
- A Q bit with no value is unmeasured, which makes its corner OPEN, not FAIL.
- A report row belongs to a ratified corner only if `corner_key` matches: the
  process, the supply to the millivolt, and the temperature exactly as
  reported. A 25.75 C row is not the 25 C corner (#841).
- A corner that one report carries twice is ambiguous, because which row wins
  would depend on row order. `index_corners` keeps every row, and the caller
  must not pass a key that has more than one. A grader that builds a dict
  keyed by the `corner_id` text calls `refuse_repeated_corners` first.

The benches' committed decks and requests are written through this module, so
a change to the text or key order written here means regenerating them.
Offline tests catch most such changes, but none covers `sim/wordline-rc/`.

Import it by adding `sim/lib` to `sys.path`.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corner_matrix import LIB_SECTION, PROCESSES, TEMPS, VDDS, corner_id, corners as ratified_corners  # noqa: E402

# The model library and default per-unit timeout of every request.
MODELS_LIB = "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice"
TIMEOUT_S = 1500

_WORD_BITS = 32


def corners_block() -> dict:
    """The ratified 27-corner matrix as a request's `corners` block. The matrix
    holds each axis as the spec's text, and `klt sim` takes the supply and
    temperature as JSON numbers."""
    return {
        "process": [_process_descriptor(p) for p in PROCESSES],
        "supply_v": {"vvdd": [float(v) for v in VDDS]},
        "temperature_c": [int(t) for t in TEMPS],
    }


def corner_units(keys) -> dict:
    """Serialize (process, numeric VDD, numeric temperature) keys as request units in caller order."""
    processes = {p: _process_descriptor(p) for p in PROCESSES}
    return {
        "units": [
            {"process": processes[p], "supply_v": {"vvdd": v}, "temperature_c": t}
            for p, v, t in keys
        ]
    }


def _process_descriptor(name: str) -> dict:
    return {"name": name, "sections": [LIB_SECTION[name]]}


def base_request(
    netlist: str,
    tran_args: str,
    measurements: list,
    *,
    corners: dict | None = None,
    timeout_s: int = TIMEOUT_S,
) -> dict:
    """The `klt sim` request the benches share.

    `netlist` is the deck's path relative to the request, `tran_args` the
    transient analysis arguments, and `measurements` the bench's `.meas` list.
    The request sweeps the ratified matrix unless `corners` gives another axis
    block or explicit units. `timeout_s` applies to each unit.
    """
    return {
        "netlist": netlist,
        "engine": "ngspice",
        "models": {"lib": MODELS_LIB},
        "corners": corners_block() if corners is None else corners,
        "analysis": {"kind": "tran", "args": tran_args},
        "measurements": measurements,
        "netlist_source": "schematic",
        "options": {"timeout_s": timeout_s},
    }


def write_deck_and_request(out_tb: Path, out_req: Path, request: dict, body: str) -> tuple[Path, Path]:
    """Write a bench deck and its JSON request, both named from the request's netlist.

    A deck `tb_<stem>.klt.spice` goes to `out_tb` and its request to
    `out_req/<stem>.json`.
    """
    deck_path = out_tb / Path(request["netlist"]).name
    stem = deck_path.name.removeprefix("tb_").removesuffix(".klt.spice")
    request_path = out_req / f"{stem}.json"
    deck_path.write_text(body)
    request_path.write_text(json.dumps(request, indent=2) + "\n")
    return deck_path, request_path


def q_probes(samples):
    """One `.meas tran ... FIND v(Q[b])` per Q bit per sample, named
    `q{b}_{suffix}`. `samples` yields `(suffix, time in ns)` pairs. The order is
    by sample, then by bit."""
    return [
        {
            "name": f"q{b}_{suffix}",
            "spice": f".meas tran q{b}_{suffix} FIND v(Q[{b}]) AT={at:g}n",
            "unit": "V",
        }
        for suffix, at in samples
        for b in range(_WORD_BITS)
    ]


def sampled_ops(ops):
    """Yield (cycle index, expected Q word), skipping rows whose expected word is None."""
    for i, op in enumerate(ops):
        expected = op[6]
        if expected is not None:
            yield i, expected


def ops_q_probes(ops, sample_time):
    """Emit Q probes at sample_time(i) in ns for each sampled cycle i."""
    return q_probes((f"op{i}", sample_time(i)) for i, _ in sampled_ops(ops))


def pwl(bps: list[tuple[float, int]], trise: float) -> str:
    """One 0..1 stimulus as a `PWL(...)` value.

    `bps` is `[(t_ns, 0/1), ...]`: the level held from time zero, then each later
    time at which the level may change. A change holds the old level until `t`
    and reaches the new one at `t + trise`. An entry that repeats the current
    level writes nothing. The first entry's time is not read."""
    pts = []
    cur = bps[0][1]
    pts.append(f"0 {cur}")
    for t, v in bps[1:]:
        if v != cur:
            pts.append(f"{t:g}n {cur}")
            pts.append(f"{t + trise:g}n {v}")
            cur = v
    return "PWL(" + " ".join(pts) + ")"


def level(v: float, vdd: float) -> str:
    """Classify a measured voltage against its corner's supply. Both limits are mid."""
    if v > 0.8 * vdd:
        return "high"
    if v < 0.2 * vdd:
        return "low"
    return "mid"


def _decode_word(bit_values, vdd: float) -> tuple[int, int, int]:
    """Return the Q word, undefined bit count and unmeasured bit mask in bit order."""
    word = undefined = unknown_bits = 0
    for b, v in enumerate(bit_values):
        if v is None:
            unknown_bits |= 1 << b
            continue
        if level(v, vdd) == "mid":
            undefined += 1
        word |= (1 if v > vdd / 2 else 0) << b
    return word, undefined, unknown_bits


def read_word(bit_values, vdd: float) -> tuple:
    """Decode one 32-bit Q word at supply `vdd`. Returns (word, undefined_bits,
    unmeasured_bits).

    `bit_values` is the 32 probe voltages in bit order, `None` where the report
    carries no value. An unmeasured bit reads 0 in the word and is counted, so
    the caller can report OPEN."""
    word, undefined, unknown_bits = _decode_word(bit_values, vdd)
    return word, undefined, unknown_bits.bit_count()


def measurement_values(
    corner, *, allow_nonfinite=(), as_decimal=False, not_reached: dict[str, bool] | None = None,
) -> dict:
    """Index scalar samples by exact name. Duplicate names and malformed values are unmeasured.

    By default only finite values are available. Names in `allow_nonfinite`
    also retain infinities and NaNs for callers that grade them as failures.
    With `as_decimal`, retain the reported decimals for exact threshold checks:
    a value the JSON decoder already produced as a `Decimal` is kept as is, and
    any other number is converted through its text.
    A dictionary passed as `not_reached` maps each unique name reported with
    that status to True if its row has an explicit null value, False otherwise.
    """
    vals = {}
    for m in corner.get("measurements") or []:
        if not isinstance(m, dict) or not isinstance(m.get("name"), str):
            continue
        name = m["name"]
        raw = m.get("value")
        if name in vals:
            vals[name] = None
            if not_reached is not None:
                not_reached.pop(name, None)
            continue
        if not_reached is not None and m.get("status") == "not_reached":
            not_reached[name] = raw is None and "value" in m
        if isinstance(raw, bool):
            vals[name] = None
            continue
        try:
            if not as_decimal:
                value = float(raw)
            elif type(raw) is Decimal:
                value = raw
            else:
                value = Decimal(str(raw))
            vals[name] = value if math.isfinite(value) or name in allow_nonfinite else None
        except (TypeError, ValueError, ArithmeticError):
            vals[name] = None
    return vals


def word_row(vals: dict, i: int, expected: int, vdd: float) -> dict:
    """Read cycle `i`'s Q word from the indexed samples (`measurement_values`)
    and compare it with `expected`: one of `ops_words`' rows."""
    probes = (vals.get(f"q{b}_op{i}") for b in range(_WORD_BITS))
    got, undefined, unknown_bits = _decode_word(probes, vdd)
    return {
        "op": i,
        "expected": expected,
        "got": got,
        "undefined_bits": undefined,
        "unmeasured_bits": unknown_bits.bit_count(),
        "unknown_bits": unknown_bits,
        "bad": bool(undefined or (got ^ expected) & ~unknown_bits),
    }


def _iter_ops_words(corner, ops, vals):
    vdd = float(corner["supply_v"]["vvdd"])
    if vals is None:
        vals = measurement_values(corner)
    for i, expected in sampled_ops(ops):
        yield word_row(vals, i, expected, vdd)


def ops_words(corner, ops, vals: dict | None = None) -> list[dict]:
    """One row per sampled cycle of `ops`, in order, read at the corner's own VDD.

    `ops[i][6]` is the word Q must read after cycle `i`, or None if Q is not
    sampled there. A row has `op` (the cycle index), `expected`, `got`,
    `undefined_bits`, `unmeasured_bits`, `unknown_bits` (the mask of unmeasured
    bits) and `bad`. A word is bad if any measured bit is undefined or differs
    from `expected`; unmeasured bits do not count against it. A corner with no
    measurements still yields every row. Pass `vals` to reuse the corner's
    `measurement_values` index."""
    return list(_iter_ops_words(corner, ops, vals))


def grade_ops_words(words) -> dict:
    """Roll `ops_words` rows up into one corner's verdict.

    Returns `status`, `words_bad`, `unmeasured_bits` and `undefined_bits`. The
    status is OPEN if any sampled bit is unmeasured, else FAIL if any word is
    bad, else PASS. No rows at all is PASS."""
    bad = missing = und_total = 0
    for w in words:
        bad += w["bad"]
        missing += w["unmeasured_bits"]
        und_total += w["undefined_bits"]
    return {
        "status": "OPEN" if missing else "FAIL" if bad else "PASS",
        "words_bad": bad,
        "unmeasured_bits": missing,
        "undefined_bits": und_total,
    }


def grade_ops_corner(corner, ops, *, vals: dict | None = None) -> dict:
    """One report corner's verdict: `grade_ops_words` over its `ops_words` rows.
    Use this when the rows themselves are not needed."""
    return grade_ops_words(_iter_ops_words(corner, ops, vals))


# The decimals of the supply axis: the matrix's own resolution (`3.30`), so a
# report's 3.3, 3.30 or 3.3000000001 are one corner and 3.301 is another.
_SUPPLY_DECIMALS = 3


def _temperature(value):
    """The temperature as a corner key holds it: an `int` if it is a whole
    number, so 25, 25.0 and '25' are one value, otherwise the number as reported.
    Do not round or truncate it (#841)."""
    t = float(value)
    return int(t) if t.is_integer() else t


def corner_key(corner) -> tuple:
    """A report corner's identity: `(process, vvdd to the millivolt,
    temperature_c)`. The report's `corner_id` text takes no part."""
    return (corner["process"], round(float(corner["supply_v"]["vvdd"]), _SUPPLY_DECIMALS), _temperature(corner["temperature_c"]))


def report_label(process, vdd, temp) -> str:
    """The `corner_id` that `klt sim` gives a corner: `ff/2.970V/-40C`.

    Takes the numbers of a `corner_key` or the matrix's own text. A fractional
    temperature is written in full (`tt/3.300V/25.75C`), so an off-grid row never
    gets a ratified corner's label. The repo's own id for the same corner,
    `ff_-40c_2.97v`, comes from `corner_matrix.corner_id`."""
    return f"{process}/{float(vdd):.3f}V/{_temperature(temp)}C"


def matrix_key_ids() -> dict:
    """`{corner_key: corner_matrix.corner_id}` of every ratified corner, in
    matrix order."""
    return {
        (p, round(float(v), _SUPPLY_DECIMALS), _temperature(t)): corner_id(p, t, v)
        for p, t, v in ratified_corners()
    }


def matrix_keys() -> list:
    """The `corner_key` of every ratified corner, in matrix order."""
    return list(matrix_key_ids())


def matrix_label_keys() -> dict:
    """`{report_label: corner_key}` of every ratified corner, in matrix order.
    Each call returns a new dict."""
    return {report_label(*key): key for key in matrix_keys()}


def index_corners(corners) -> dict:
    """A report's corners grouped by `corner_key`: `{key: [corner, ...]}` in
    first-seen order. A key with more than one row is a corner the report
    repeats, and the caller must not pass it. A key outside
    `matrix_keys()` is not a ratified corner."""
    index = {}
    for c in corners or []:
        index.setdefault(corner_key(c), []).append(c)
    return index


class DuplicateCornerError(ValueError):
    """One report carries the same `corner_id` on more than one row. `tag` names
    the report and `repeated` maps each such id to its row count."""

    def __init__(self, tag: str, repeated: dict):
        self.tag, self.repeated = tag, repeated
        super().__init__(f"{tag}: corner_id on more than one row: {sorted(repeated)}")

    def print_errors(self) -> int:
        """Print one ERROR line per repeated id to stderr; return exit code 1."""
        for cid, n in sorted(self.repeated.items()):
            print(
                f"ERROR: {self.tag}: corner {cid} appears {n} times in one report"
                " (one row per corner)",
                file=sys.stderr,
            )
        return 1


def refuse_repeated_corners(tag: str, corners) -> None:
    """Raise `DuplicateCornerError` if a report carries one `corner_id` on more
    than one row. This compares the id text, because that is the key the caller's
    dict would collapse on. It does not compare `corner_key`'s axes."""
    rows = Counter(c["corner_id"] for c in corners)
    if repeated := {cid: n for cid, n in rows.items() if n > 1}:
        raise DuplicateCornerError(tag, repeated)


def print_variant_verdicts(tag: str, verdicts: dict) -> tuple[int, int]:
    """Print one `RESULT:` line per corner of `verdicts` (`{corner_id:
    verdict}`), then a rollup line for the report under `tag`. Return
    `(fail_count, open_count)`.

    A verdict is `grade_ops_words`' four fields plus `klt_status`. A non-empty
    `wl` mapping adds a `WL:` JSON line after the corner's `RESULT:` line."""
    fail = open_ = 0
    for cid, v in verdicts.items():
        fail += v["status"] == "FAIL"
        open_ += v["status"] == "OPEN"
        extra = f"words_bad={v['words_bad']} unmeasured_bits={v['unmeasured_bits']}"
        if v["status"] == "OPEN":
            extra += f" klt_status={v['klt_status']}"
        elif v["status"] == "PASS":
            extra += f" undefined_bits={v['undefined_bits']}"
        print(f"RESULT: {cid} {tag} {v['status']} ({extra})")
        if v.get("wl"):
            print("WL: " + json.dumps({"corner": cid, "variant": tag, **v["wl"]}))
    print(f"RESULT: {tag} = {'FAIL' if fail else 'OPEN' if open_ else 'PASS'} over {len(verdicts)} corners")
    return fail, open_
