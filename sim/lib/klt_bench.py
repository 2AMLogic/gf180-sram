#!/usr/bin/env python3
"""Single owner for the `klt sim` request skeleton and the Q-word grading rule
shared by the three benches that run on the macro-smoke netlist (#388):
`sim/macro-smoke/smoke.py`, `sim/access-power/access_power.py` and
`sim/min-clock-pulse/pulse.py`.

#331 gave the corner *axes* a single owner (`corner_matrix.py`) because four
copies had drifted; the code that consumes those axes drifts the same way one
layer up. Before this module each bench re-listed the request skeleton
(`engine`, `models.lib`, the `corners` block, `netlist_source`,
`options.timeout_s`) and re-implemented the same defined-bit rule, so a change
to the 20%/80% rail rule or the per-unit timeout had to be made in three
places, and a missed copy silently redefined "PASS" for one bench only.

The defined-bit rule the three copies graded by (pulse.py's grader called it
"the smoke.py rule"): a
measured Q bit is *defined* iff its voltage is strictly outside the 20% to 80%
band of that corner's own VDD -- `v < 0.2*VDD` or `v > 0.8*VDD`, so a probe
landing exactly on 0.2*VDD or 0.8*VDD is undefined. A defined bit reads `1`
iff `v > VDD/2`; an unmeasured bit (no value in the report) is counted
separately and contributes 0 to the word, so the caller can fail closed
(OPEN) instead of grading a partial word.

The loop around that rule -- per corner, gather each sampled word's probes
out of the report's `measurements`, grade them against the OPS table and roll
the corner to OPEN > FAIL > PASS -- was copied between `smoke.py` and
`pulse.py` until #521 took it too (`grade_ops_corner`), which also puts the
parse side of `q_probes`' `q{b}_op{i}` naming beside its emit side.

The report side of the corner matrix is here too (#582). Two graders join a
`klt sim` report back to the ratified matrix -- access power, to assert the
report is complete, and macro timing, to print every matrix row collected or
not -- and each keyed that join its own way: access power on the numeric
axes at millivolt precision with duplicate tracking, macro timing on a
two-decimal supply string with last-wins. The disagreement mattered: a
report carrying one corner twice graded PASS or OPEN in macro timing by row
order alone, and a 3.301 V row filled the 3.300 V one, where access power
called both OPEN. `corner_key`, `matrix_keys` and `index_corners` are now
the one join; a corner the report carries more than once stays visible in
the index as several rows under one key, for each grader to fail closed on.

The label a report corner carries (`corner_id`, `ff/2.970V/-40C`) is spelled
here too (#611). Access power names an absent corner by it and macro timing
looks a reused record's rows up by it, and each hand-built it from the axes
-- one with the temperature as a number, one with the matrix's text -- so
they agreed only while the text temperatures were integer strings.
`report_label` is the one spelling, for either type of axis.

The temperature axis is joined on the number a report carries (#841). The
key used to take `int(temperature_c)`, which drops a fraction toward zero:
a row measured at 25.75 C keyed as the 25 C corner and one at -40.5 C as
the -40 C corner, so each graded as a ratified corner that had not been
measured -- and beside the real row, the pair read as a duplicate. An
integer-valued temperature is one value however it is typed (25, 25.0, the
matrix's `'25'`); any other is its own key and its own label, off the grid.

The words behind a verdict are handed out too (#843). `grade_ops_corner`
returned only counts, so a record that wanted to show the words it graded --
or even say how many there were -- retyped them by hand, and the 27-corner
macro-smoke record says "8 sampled words" where its report holds seven.
`ops_words` is the per-word loop that verdict is the sum of; a grader prints
its rows (`smoke.py check-klt --words`) instead of a count of its own.

That sum is a function of the rows on their own (#890). The grader held the
rows for its `--words` lines and coverage counts, then called
`grade_ops_corner` for the verdict printed beside them -- a second walk of
every probe (6,048 bit reads per 27-corner report) for rows it already had.
`grade_ops_corner` streams the sampled rows into the four-field rollup,
`grade_ops_words`. A grader that needs the rows for diagnostics gets the
list from `ops_words` and passes it to the same rollup.

The mask that exclusion is made with is handed out with the rows (#895). The
layout-load grader (`bl_load.py`) tallied its sampled bits and its wrong bits
by direction from a second reconstruction of every word, in a row type of its
own, beside a verdict `grade_ops_corner` took from the first. `ops_words` now
carries `unknown_bits`, the mask of a row's unmeasured bits, so that grader
reads its counts off the rows it rolled up by `grade_ops_words`: the tally
beside a verdict cannot disagree with it, and each sampled word is rebuilt
once there too.

The one-row-per-corner guard is here too (#1043). A grader whose verdict map
is keyed by a report's raw `corner_id` -- min-clock-pulse and clock-pattern --
must refuse a report that carries one id on two rows before it builds that
map, because which row would win is an accident of row order (#839). Both
already shared the exception; each then counted the ids and raised it from
its own copy of the check, so a missed edit at either call site let that
grader silently overwrite a row again. `refuse_repeated_corners` is the one
count and `DuplicateCornerError` the one refusal. The count is over the
`corner_id` string as the report spells it, not the numeric axes `corner_key`
joins on: a grader keyed by label must refuse exactly the repeats that would
collide in its own map.

The edge a stimulus carries is handed out too (#1042). Four benches write a
0..1 input as a `PWL(...)` source -- a point pair wherever the value changes
-- and each held its own copy of that loop: macro-smoke changing an input at
`edge(i) - SETUP`, min-clock-pulse at its derived period and setup,
clock-pattern at a per-cycle rise less its setup, and macro-timing from the
`(time, level)` breakpoints `signals()` had already timed. The first three
differed only in how they named the change time. `pwl` is the fourth form,
breakpoints in with the ramp time as an argument: a bench keeps its own time
arithmetic and only the format of the edge is shared, so the four benches'
committed decks regenerate byte for byte through it.

The min-clock-pulse and clock-pattern graders also print a graded report the
same way (#1110): one `RESULT:` line per corner, then the report's own rollup
line. Each had its own copy of that loop, so the line format could drift
between them. `print_variant_verdicts` is the one printer; it returns the FAIL
and OPEN counts, and each grader still decides its own exit status from them.

Consumers import via the `sys.path.insert` sibling-import pattern
(`sim/lib/repo_root.py` sets the precedent), then call:

    base_request(netlist, tran_args, measurements)  # the request skeleton
    q_probes(samples)                               # the FIND v(Q[b]) emitter
    sampled_ops(ops)                                # sampled cycle indices and expected Q words
    ops_q_probes(ops, sample_time)                  # Q probes at each sampled cycle's time
    pwl(bps, trise)                                 # one 0..1 stimulus's PWL(...) value
    level(v, vdd)                                   # one measured sample's rail level
    read_word(bit_values, vdd)                      # one 32-bit word + counts
    grade_ops_corner(corner, ops, vals=None)        # one corner's OPS verdict
    word_row(vals, i, expected, vdd)                # one sampled word's row
    ops_words(corner, ops)                          # that verdict's per-word rows
    grade_ops_words(words)                          # those rows, rolled up
    corner_key(corner)                              # a report corner's identity
    matrix_key_ids()                                # every ratified corner's key -> id
    matrix_keys()                                   # every ratified corner's
    matrix_label_keys()                             # every ratified corner's label -> key
    index_corners(corners)                          # a report's corners, grouped
    refuse_repeated_corners(tag, corners)           # one row per corner_id, or DuplicateCornerError
    report_label(process, vdd, temp)                # a report corner's label
    print_variant_verdicts(tag, verdicts)           # one report's RESULT lines -> (fail, open)

Generated artifacts are unaffected by construction: each bench's committed
request JSON and testbench must regenerate byte-identically (pinned by the
bench's own offline test plus `sim/lib/test_corner_matrix.py`), which is what
sharing the skeleton instead of copying it buys.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The ratified corner matrix has a single owner, sim/lib/corner_matrix.py
# (#331). By default, macro-netlist requests sweep the deck adapter's matrix.
from corner_matrix import LIB_SECTION, PROCESSES, TEMPS, VDDS, corner_id, corners as ratified_corners  # noqa: E402

# The model library every macro-netlist request points at, and the default per-unit
# simulator timeout it allows. Held once here because a change made in one
# bench's copy and missed in another silently redefined that bench's run.
MODELS_LIB = "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice"
TIMEOUT_S = 1500

_WORD_BITS = 32


def corners_block() -> dict:
    """The ratified 27-corner matrix as a request's `corners` block. The
    owner holds every axis point as the spec's literal label (see
    corner_matrix's "Axis element type"); `klt sim` wants the two numeric
    axes as JSON numbers, so they are converted here, at the shared consumer
    boundary (each bench previously did the conversion itself)."""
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
    """The shared `klt sim` request skeleton.

    `netlist` is the request's relative path to its generated body,
    `tran_args` the transient analysis arguments (each bench derives its own
    end time), and `measurements` the bench's own `.meas` list. By default
    the request sweeps the ratified axes. Pass `corners` to select a
    different axis block or explicit units, and `timeout_s` to override
    the per-unit simulator timeout. Bench-specific extras
    (access-power's sharding block) are added by the bench after the call.
    Keys are inserted in the order the committed request JSONs serialise
    (json.dumps preserves dict insertion order), so switching a bench to this
    helper is byte-identical for its committed request.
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
    `out_req/<stem>.json`. Used by the clock-sweep, write and pin-cap benches.
    """
    deck_path = out_tb / Path(request["netlist"]).name
    stem = deck_path.name.removeprefix("tb_").removesuffix(".klt.spice")
    request_path = out_req / f"{stem}.json"
    deck_path.write_text(body)
    request_path.write_text(json.dumps(request, indent=2) + "\n")
    return deck_path, request_path


def q_probes(samples):
    """The `.meas tran ... FIND v(Q[b]) AT=` emitter: 32 measurements (one per
    Q bit) per sample. `samples` is an iterable of (name_suffix, at_ns); each
    yields the measurements named `q{b}_{name_suffix}`, in sample order then
    bit order, exactly as the benches previously emitted them inline."""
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
    """One 0..1 stimulus's `PWL(...)` value (#1042): the card text after the
    nodes, from breakpoints the bench has already timed. `bps` is
    `[(t_ns, 0/1), ...]` -- the level the signal holds from time zero, then
    one entry per later point at which it may change. An entry repeating the
    level held writes nothing; one changing it holds the old level to `t` and
    reaches the new one at `t + trise`. The first entry's time is not read:
    the card starts at 0.

    Takes the times, not a bench's rule for them, so each of the four decks
    that share it keeps its own arithmetic and the text it committed."""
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
    """Rebuild one 32-bit Q word from that corner's own probes, graded against
    that corner's own VDD. Returns (word, undefined_bits, unmeasured_bits).

    `bit_values` is the 32 probe voltages in bit order, `None` where the
    report carries no value. A measured bit is undefined when its level is
    `mid`. An unmeasured bit contributes 0 to the word and is
    counted in `unmeasured_bits` so the caller can fail closed (OPEN), never
    silently grade a partial word.
    """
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
    """The per-word rows `grade_ops_corner` is the rollup of (#843): one per
    sampled OPS row (`ops[i][6]` not None), in OPS order, each read against
    that corner's own VDD. Callers that already indexed the corner with
    `measurement_values` can pass that index as `vals`.

    A row is `op` (the OPS row index), `expected`, `got` (the word decoded
    from the row's 32 probes), `undefined_bits`, `unmeasured_bits`,
    `unknown_bits` -- the mask of those unmeasured bits, the one `bad` is
    judged under -- and `bad`, the last the very condition the corner verdict
    counts, so a grader that prints the words behind a verdict (smoke.py
    `check-klt --words`) prints rows that cannot disagree with it. An
    unmeasured bit is never held against the word: that is the corner's OPEN,
    not this word's FAIL; a grader that counts a corner's wrong bits by
    direction (bl_load.py) leaves the same bits out by the same mask. A
    corner with no measurements still yields a row per sampled OPS row, every
    bit unmeasured."""
    return list(_iter_ops_words(corner, ops, vals))


def grade_ops_words(words) -> dict:
    """One corner's verdict as the rollup of `ops_words`' rows (#890).

    Takes the rows, not the corner, so it reads no probe of its own: a
    grader that already holds them -- smoke.py `check-klt`, which prints
    them under `--words` and counts its coverage from them -- rolls them up
    where they stand instead of walking the corner a second time for the
    verdict printed beside them.

    Returns `status`, `words_bad`, `unmeasured_bits` and `undefined_bits`,
    each count a sum over the rows. The status is OPEN if any sampled bit is
    unmeasured, else FAIL if any word is bad, else PASS; no rows at all
    (an OPS table with nothing sampled) sum to PASS with nothing counted."""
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
    """Grade one report corner against a bench's OPS table: the per-corner
    loop over the sampled Q words (#521). `ops` is smoke.py's row shape --
    `ops[i][6]` is the word Q must read after cycle i, or None for a cycle Q
    is not sampled in -- and the corner's probes are the `q{b}_op{i}`
    measurements `q_probes` emits, read against that corner's own VDD.
    Pass `vals` to reuse the corner's existing `measurement_values` index.

    Returns `status`, `words_bad`, `unmeasured_bits` and `undefined_bits`.
    A word is bad if any measured bit is undefined or differs from the
    expected bit. The status is OPEN if any sampled bit is unmeasured, else
    FAIL if any word is bad, else PASS."""
    return grade_ops_words(_iter_ops_words(corner, ops, vals))


# The decimals of the supply axis: the matrix's own resolution (`3.30`), so a
# report's 3.3, 3.30 or 3.3000000001 are one corner and 3.301 is another.
_SUPPLY_DECIMALS = 3


def _temperature(value):
    """A temperature as the corner index holds it: the number itself, with an
    integer-valued one as an `int`, so a report's 25 and 25.0 and the matrix's
    `'25'` are one value that prints as `25`. Never rounded or truncated, and
    with no tolerance band (unlike the supply): `int()` drops the fraction
    toward zero, which keyed a 25.75 C row as the 25 C corner and a -40.5 C
    row as the -40 C one, each filling a ratified corner nothing had measured
    (#841)."""
    t = float(value)
    return int(t) if t.is_integer() else t


def corner_key(corner) -> tuple:
    """A report corner's identity on the ratified axes, as `klt sim` reports
    them: `(process, vvdd rounded to the millivolt, temperature_c)`, the
    temperature exactly as reported (`_temperature`). Only the three axis
    fields take part -- not the `corner_id` label, which the reports spell as
    `ff/2.970V/-40C` and the repo as `ff_-40c_2.97v`, and not the
    measurements."""
    return (corner["process"], round(float(corner["supply_v"]["vvdd"]), _SUPPLY_DECIMALS), _temperature(corner["temperature_c"]))


def report_label(process, vdd, temp) -> str:
    """The label `klt sim` reports a corner's `corner_id` as: `ff/2.970V/-40C`
    -- process, supply to the millivolt, temperature. `corner_key`'s three
    fields spelled, for a grader that prints or matches a report row by its
    label. Takes the axes as either caller holds them: a `corner_key`'s
    numbers (`3.3`, `-40`) or the matrix's own text (`'3.30'`, `'-40'`).
    The temperature is spelled as `klt sim` spells one -- an integer-valued
    one without a fraction, any other in full (`tt/3.300V/25.75C`) -- so an
    off-grid row's label is never a ratified corner's (#841).
    Not `corner_matrix.corner_id`, the repo's own and different id
    (`ff_-40c_2.97v`)."""
    return f"{process}/{float(vdd):.3f}V/{_temperature(temp)}C"


def matrix_key_ids() -> dict:
    """`{corner_key: corner_id}` of every ratified corner, in the matrix
    owner's own order (`corner_matrix.corners()`). Each key and its literal id
    come from one matrix row, so a grader joining a report to the ids never
    pairs two lists by position."""
    return {
        (p, round(float(v), _SUPPLY_DECIMALS), _temperature(t)): corner_id(p, t, v)
        for p, t, v in ratified_corners()
    }


def matrix_keys() -> list:
    """The keys of `matrix_key_ids()`, in matrix order: the keys a complete
    report carries."""
    return list(matrix_key_ids())


def matrix_label_keys() -> dict:
    """`{report_label: corner_key}` of every ratified corner, in matrix order:
    the one correspondence between the label a report or record row carries
    and the key it is joined on. A bench that selects corners by label builds
    this once and iterates it, so its selection stays in matrix order whatever
    order the labels arrive in, and no call formats the labels again (#2424).
    A new dict on each call: a bench owns the one it keeps."""
    return {report_label(*key): key for key in matrix_keys()}


def index_corners(corners) -> dict:
    """A report's corners grouped by `corner_key`: `{key: [corner, ...]}` in
    first-seen order. Every copy is kept, so a corner the report carries more
    than once is a key with two or more rows -- for the caller to fail closed
    on -- rather than one row that happens to be whichever copy came last.
    A key outside `matrix_keys()` is a corner the report should not carry:
    an off-grid supply or temperature is its own key, never a ratified row's."""
    index = {}
    for c in corners or []:
        index.setdefault(corner_key(c), []).append(c)
    return index


class DuplicateCornerError(ValueError):
    """One report carries the same `corner_id` on more than one row (#839).
    `tag` names the report (its variant); `repeated` maps each such id to its
    row count."""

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
    """Refuse a report that carries one `corner_id` on more than one row
    (#839): raise `DuplicateCornerError`, naming `tag` and every repeated id
    with its row count, or return None when each id is on exactly one row.

    The rows are counted by the `corner_id` string as the report spells it --
    the key a verdict map keyed by label would collapse on -- never by
    `corner_key`'s numeric axes, which `index_corners` groups by for the
    graders that join a report to the matrix. A short report (one corner, or
    none) carries no repeat and passes."""
    rows = Counter(c["corner_id"] for c in corners)
    if repeated := {cid: n for cid, n in rows.items() if n > 1}:
        raise DuplicateCornerError(tag, repeated)


def print_variant_verdicts(tag: str, verdicts: dict) -> tuple[int, int]:
    """Print one graded report's `RESULT:` lines in the repo convention: one
    per corner of `verdicts` (`{corner_id: verdict}`), then the report's own
    rollup line under `tag`. Return `(fail_count, open_count)` over its
    corners, for the caller's exit status.

    A verdict is `grade_ops_words`' four fields plus `klt_status`. One that
    also carries a non-empty `wl` mapping gets a `WL:` JSON line after its
    `RESULT:` line."""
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
