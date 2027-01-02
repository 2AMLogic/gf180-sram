#!/usr/bin/env python3
"""Check the 27 Liberty views of the SRAM macro against the simulation records.

    python3 views/check_liberty.py [--out-dir DIR] [--fresh]
                                   [--timing-record PATH] [--pulse-record PATH]
                                   [--slew-record PATH] [--d-zero-record PATH]
                                   [--cap-record PATH] [--pair-record PATH]

``views/gen_liberty.py`` writes the views and a coverage report that names the
record row behind each number. This check imports none of that code. It works
out from the records what every view must contain, then compares:

* Every statement in the file must match, in order. A missing, extra, repeated
  or changed one fails. Comments are skipped.
* The coverage report must cite the same record cells and values.
* A corner ships only if all its timing rows are clean passes. The two tables
  from the ``arc_d_zero`` record may instead be listed as ``unmeasured``.

The two ``CLK`` widths are the one choice left to the generator. The pair must
be recorded as passing together at that corner (issue #1104).

``--fresh`` also runs the generator twice and compares every byte. Records come
from the coverage report's ``sources`` unless a flag overrides them. Only the
standard library is needed, so this runs in CI (``npm run test:liberty``).
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "sim" / "lib"), str(ROOT)]

from corner_matrix import corner_axes  # noqa: E402
from design import check_macro_pins  # noqa: E402
from liberty_corner import CornerTableError, corner_table  # noqa: E402
from record_flags import RECORD_ROLES, add_record_arguments, record_flag  # noqa: E402

GENERATOR = HERE / "gen_liberty.py"
COVERAGE = "reports/sram_256x32.liberty-coverage.json"
DECISION = ROOT / "spec" / "macro-interface-decision.md"
READ, WRITE = "!CEN & GWEN", "!CEN & !GWEN"

# The deck that measured each setup and hold edge, by pin and mode, in file order.
ARCS = (
    ("A", READ, "rise=arc_a_r fall=arc_a_r", "rise=arc_a_r fall=arc_a_r"),
    ("A", WRITE, "rise=arc_a_w fall=arc_a_w", "rise=arc_a_w fall=arc_a_w"),
    ("CEN", "GWEN", "fall=arc_cen_r", "rise=arc_cen_r"),
    ("CEN", "!GWEN", "fall=arc_cen_w", "rise=arc_cen_w"),
    ("GWEN", "!CEN", "rise=arc_gwen_r fall=arc_gwen_w", "fall=arc_gwen_r rise=arc_gwen_w"),
    ("D", WRITE, "rise=arc_d fall=arc_d_zero", "fall=arc_d rise=arc_d_zero"),
    ("WEN", WRITE, "fall=arc_wen", "rise=arc_wen"),
)
ARC_DECKS = ("arc_a_r", "arc_a_w", "arc_cen_r", "arc_cen_w", "arc_gwen_r", "arc_gwen_w", "arc_d", "arc_wen")
# Each Q table: its record, its decks (20 and 100 fF), its column, the column
# that must read 160/160 and the columns that must read 0.
DELAY = ("timing_record", ("clkq_c20", "clkq_c100"), "CLK-to-Q {} (ns)", "arcs timed",
         ("glitch arcs", "missing arcs", "unmeasured arcs"))
SLEW = ("slew_record", ("clkq_slew_c20", "clkq_slew_c100"), "Q {} transition (ns)", "edges paired",
        ("ambiguous edges", "missing crossings", "unmeasured edges"))
Q_TABLES = (("cell_rise", "rise", DELAY), ("cell_fall", "fall", DELAY),
            ("rise_transition", "rise", SLEW), ("fall_transition", "fall", SLEW))
INDEX_1, INDEX_2 = ["0.080"], ["0.020", "0.100"]
COMMON_PAIR, HELD_NS = (8, 6), 10
CAPS = ("capacitance", "rise_capacitance", "fall_capacitance")

LIBRARY = """library (sram_256x32__{lib}) {{
  delay_model : table_lookup; time_unit : "1ns"; voltage_unit : "1V"; capacitive_load_unit (1, pf);
  nom_process : 1; nom_temperature : {temp}; nom_voltage : {volt}; slew_derate_from_library : 1.000;
  slew_lower_threshold_pct_fall : 10.000; slew_upper_threshold_pct_fall : 90.000;
  slew_lower_threshold_pct_rise : 10.000; slew_upper_threshold_pct_rise : 90.000;
  input_threshold_pct_fall : 50.000; input_threshold_pct_rise : 50.000;
  output_threshold_pct_fall : 50.000; output_threshold_pct_rise : 50.000;
  operating_conditions ({lib}) {{
    process : 1; temperature : {temp}; voltage : {volt}; tree_type : "balanced_tree"; }}
  default_operating_conditions : {lib}; voltage_map (VDD, {volt}); voltage_map (VSS, 0);
  lu_table_template (clk_to_q) {{
    variable_1 : input_net_transition; variable_2 : total_output_net_capacitance; }}
  type (A_BUS) {{
    base_type : array; data_type : bit; bit_width : 8; bit_from : 7; bit_to : 0; downto : true; }}
  type (DATA_BUS) {{
    base_type : array; data_type : bit; bit_width : 32; bit_from : 31; bit_to : 0; downto : true; }}
  cell (sram_256x32) {{ interface_timing : true; area : {area};
    bus (A) {{ bus_type : A_BUS; direction : input; {A} }}
    pin (CEN) {{ direction : input; {CEN} }}
    pin (GWEN) {{ direction : input; {GWEN} }}
    pin (CLK) {{ direction : input; clock : true; {CLK} }}
    bus (D) {{ bus_type : DATA_BUS; direction : input; {D} }}
    bus (WEN) {{ bus_type : DATA_BUS; direction : input; {WEN} }}
    bus (Q) {{ bus_type : DATA_BUS; direction : output; {Q} }}
    pg_pin (VDD) {{ voltage_name : VDD; pg_type : primary_power; }}
    pg_pin (VSS) {{ voltage_name : VSS; pg_type : primary_ground; }} }} }}"""
PINS = {"A": 8, "CEN": 0, "GWEN": 0, "CLK": 0, "D": 32, "WEN": 32, "Q": 32, "VDD": 0, "VSS": 0}


class CheckError(ValueError):
    """A record or report this check cannot read."""


def expected_pins() -> tuple[list[str], dict[str, str]]:
    """Every pin bit, and each one's direction in the Verilog model."""
    model = check_macro_pins.verilog_port_directions(str(HERE / "sram_256x32.v"))
    return check_macro_pins.expected(), {pin: d.lower() for pin, d in model.items()}


def statements(text: str) -> list[str]:
    """The Liberty statements of `text`, without comments or layout."""
    parts = re.split(r"(?<=[;{}])", re.sub(r"/\*.*?\*/", " ", text, flags=re.S))
    return [" ".join(p.split()) for p in parts if p.strip()]


def table(text: str, section: str) -> dict[str, dict[str, str]]:
    """The first table under a heading, as ``{corner or pin: {column: cell}}``."""
    sections = re.split(r"(?m)^ {0,3}#+(?:[ \t]+|$)", text)[1:]
    found = [s for s in sections if re.match(re.escape(section) + r"( --.*)?\n", s)]
    if len(found) > 1:
        raise CheckError(f"{len(found)} sections are named {section}")
    block = re.search(r"(?m)(?:^\|.*\n?)+", found[0]) if found else None
    if not block:
        return {}
    head, _, *body = [[c.strip() for c in line.strip()[1:-1].split("|")] for line in block[0].splitlines()]
    rows: dict[str, dict[str, str]] = {}
    for cells in body:
        name = cells[0].strip("`")
        if m := re.fullmatch(r"(\w+)/([\d.]+)V/(-?\d+)C", name):
            name = f"{m[1]}_{m[3]}c_{Decimal(m[2]):.2f}v"
        if len(cells) != len(head) or name in rows:
            raise CheckError(f"{section}: the row {cells} is repeated or has missing cells")
        rows[name] = dict(zip(head, cells))
    return rows


def arc_cells(row: dict | None) -> dict[str, str] | None:
    """The setup and hold brackets of a clean row, else None."""
    if not row or row.get("sweep") != "complete" or len(row) != 4:
        return None
    out = {}
    for sweep, symbol in (("setup", "T_su"), ("hold", "T_h")):
        cell = next((c for title, c in row.items() if title.endswith(": " + symbol)), "")
        m = re.fullmatch(rf"([+-]?\d+\.\d\d) < {symbol} <= ([+-]?\d+\.\d\d) ns", cell)
        if not m or Decimal(m[1]) >= Decimal(m[2]):
            return None
        out[sweep] = cell
    return out


def q_cells(row: dict | None, source: tuple) -> dict[str, str] | None:
    """The rise and fall cells of a clean ``Q`` row, else None. Only a delay may
    cross twice."""
    _, _, title, timed, faults = source
    if (not row or row["verdict"] != "PASS" or not row["words"].startswith("PASS (")
            or row[timed] != "160/160" or any(row[f] != "0" for f in faults)):
        return None
    cells = {edge: row[title.format(edge)] for edge in ("rise", "fall")}
    for cell in cells.values():
        spans = cell.split(" / ")
        if len(spans) > (2 if source is DELAY else 1):
            return None
        for span in spans:
            m = re.fullmatch(r"(\d+\.\d+)\.\.(\d+\.\d+)", span)
            if not m or Decimal(m[1]) > Decimal(m[2]):
                return None
    return cells


def swept(row: dict, axis: str) -> tuple[int, set[int], str, str]:
    """A ``CLK`` sweep's minimum, its passing widths, and the two cells."""
    cell, points = row[f"min CLK {axis} (ns)"], row[f"{axis}-axis map"].strip("`")
    graded = re.findall(r"(\d+):([PF])", points)
    passed, failed = ({int(w) for w, v in graded if v == verdict} for verdict in "PF")
    low = min(passed, default=0)
    if (points != " ".join(map(":".join, graded)) or max(failed, default=0) >= low
            or cell != f"{low} ns" + ("" if failed else " (grid floor)")):
        raise CheckError(f"the minimum CLK {axis} width {cell!r} does not follow from {points!r}")
    return low, passed, cell, points


class Expected:
    """What the records say the views and the coverage report must hold."""

    def __init__(self, records: dict[str, Path]):
        text = {role: path.read_text() for role, path in records.items()}
        self.arcs = {d: table(text["timing_record"], f"`{d}`") for d in ARC_DECKS}
        self.arcs["arc_d_zero"] = table(text["d_zero_record"], "`arc_d_zero`")
        self.q = {d: table(text[s[0]], f"`{d}`") for s in (DELAY, SLEW) for d in s[1]}
        self.pulse, self.pairs = table(text["pulse_record"], "Result"), table(text["pair_record"], "Result")
        self.loads = table(text["cap_record"], "Device load, CLK low (master latch transparent) (fF)")
        self.clk_loads = table(text["cap_record"], "Device load of `CLK` (fF)")
        self.wires = table(text["cap_record"], "Wire capacitance, from the macro layout"
                           " (fF, nominal extraction, the same at every corner)")
        for row in self.pairs.values():
            high, low = re.fullmatch(r"(\d+) / (\d+) ns", row["stated pair (high, low)"]).groups()
            if row["variant"] != f"`h{high:0>2}_l{low:0>2}_blload`" or row["verdict"] not in ("**PASS**", "**FAIL**"):
                raise CheckError(f"the CLK pair row {list(row.values())} is not graded by its own run")
            row["pair"] = (int(high), int(low))
        # The common pair ran at every corner; its failures are rows of their own.
        failed = sum(r["pair"] == COMMON_PAIR and r["verdict"] == "**FAIL**" for r in self.pairs.values())
        totals = re.findall(r"(?m)^\| `h08_l06_blload` \| 8 / 6 ns \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|",
                            text["pair_record"])
        n = len(self.pairs)
        self.common = totals == [(str(n), str(n - failed), str(failed), "0")]
        size = re.search(r"(?m)^MACRO sram_256x32\n(?:.*\n)*?\s*SIZE ([\d.]+) BY ([\d.]+)",
                         (HERE / "sram_256x32.lef").read_text())
        self.area = f"{Decimal(size[1]) * Decimal(size[2]):.4f}"

    def ships(self, cid: str) -> bool:
        return (all(arc_cells(self.arcs[d].get(cid)) for d in ARC_DECKS)
                and all(q_cells(self.q[d].get(cid), s) for s in (DELAY, SLEW) for d in s[1]))

    def clock_pairs(self, cid: str) -> set[tuple[int, int]]:
        """Every (high, low) pair recorded as passing together at this corner."""
        (high, highs, *_), (low, lows, *_) = (swept(self.pulse[cid], a) for a in ("high", "low"))
        stated, passed = self.pairs[cid]["pair"], self.pairs[cid]["verdict"] == "**PASS**"
        pairs = {stated} | {(HELD_NS, w) for w in lows} | {(w, HELD_NS) for w in highs}
        pairs |= {COMMON_PAIR} if self.common else set()
        return {p for p in pairs if p[0] >= high and p[1] >= low and (passed or p != stated)}

    def capacitance(self, cid: str, pin: str) -> dict[str, str]:
        rows = self.clk_loads if pin == "CLK" else self.loads
        loads = []
        for edge in ("rise", "fall"):
            titles = [f"{edge}, inputs 0", f"{edge}, inputs 1"] if pin == "CLK" else [f"{pin} {edge}"]
            load = max(Decimal(rows[cid][t]) for t in titles) + Decimal(self.wires[pin]["largest"])
            loads.append(f"{load / 1000:.6f}")
        return dict(zip(CAPS, (max(loads), *loads)))

    def corner(self, cid: str, lib: str, clock: tuple[int, int]) -> tuple[str, dict]:
        """One shipped corner's Liberty text and its coverage entry."""
        _, temp, volt = corner_axes()[cid]
        body, tables, unmeasured = {}, [], []
        caps = {pin: self.capacitance(cid, pin) for pin in ("A", "CEN", "GWEN", "CLK", "D", "WEN")}
        for pin, values in caps.items():
            body[pin] = "".join(f"{name} : {value}; " for name, value in values.items())

        def timing(pin, kind, when, written):
            groups = ""
            for entry in written:
                values = f'values ("{", ".join(entry["values"])}"); }}'
                axes = "".join(f'{i} ("{", ".join(entry[i])}"); ' for i in ("index_1", "index_2") if i in entry)
                groups += f"{entry['table']} ({'clk_to_q' if axes else 'scalar'}) {{ {axes}{values} "
                tables.append({"pin": pin, "timing_type": kind, "when": when, **entry})
            sense = "timing_sense : non_unate; " if pin == "Q" else ""
            condition = f'when : "{when}"; ' if when else ""
            body[pin] = body.get(pin, "") + (
                f'timing () {{ related_pin : "CLK"; timing_type : {kind}; {sense}{condition}{groups}}} ')

        written = []
        for name, edge, source in Q_TABLES:
            cells = [q_cells(self.q[d][cid], source)[edge] for d in source[1]]
            written.append({"table": name, "index_1": INDEX_1, "index_2": INDEX_2, "record_file": source[0],
                            "deck": list(source[1]), "values": [c.rsplit("..", 1)[1] for c in cells], "record": cells})
        timing("Q", "rising_edge", READ, written)
        for pin, when, *edges in ARCS:
            for sweep, decks in zip(("setup", "hold"), edges):
                written = []
                for edge, deck in (e.split("=") for e in decks.split()):
                    zero = deck == "arc_d_zero"
                    entry = {"table": f"{edge}_constraint", "deck": [deck], "sweep": [sweep],
                             "record_file": "d_zero_record" if zero else "timing_record"}
                    cells = arc_cells(self.arcs[deck].get(cid))
                    if cells is None:
                        unmeasured.append({"pin": pin, "timing_type": f"{sweep}_rising", "when": when,
                                           **entry, "deck": deck, "sweep": sweep})
                        continue
                    value = f"{Decimal(cells[sweep].split()[-2]):.2f}"
                    written.append({**entry, "values": [value], "record": [cells[sweep]]})
                timing(pin, f"{sweep}_rising", when, written)
        widths = []
        for edge, axis, width in zip(("rise", "fall"), ("high", "low"), clock):
            *_, cell, points = swept(self.pulse[cid], axis)
            widths.append({"table": f"{edge}_constraint", "record_file": "pulse_record", "deck": [axis],
                           "record_corner": [self.pulse[cid]["Corner"].strip("`")], "map": [points],
                           "values": [f"{width}.00"], "record": [cell]})
        timing("CLK", "min_pulse_width", None, widths)
        text = LIBRARY.format(lib=lib, temp=temp, volt=Decimal(volt).normalize(), area=self.area, **body)
        entry = {"corner_id": cid, "liberty_corner": lib, "file": f"liberty/sram_256x32__{lib}.lib",
                 "tables": tables, "unmeasured": unmeasured,
                 "pin_capacitance": [{"pin": p, "record_file": "cap_record", **caps[p]} for p in caps]}
        return text, entry


def differences(where: str, want, got) -> list[str]:
    """How the report's `got` departs from `want`; keys only it has are ignored."""
    if isinstance(want, dict) and isinstance(got, dict):
        return [e for k in want for e in differences(f"{where}.{k}", want[k], got.get(k))]
    if isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        return [e for i, w in enumerate(want) for e in differences(f"{where}[{i}]", w, got[i])]
    return [] if want == got else [f"{where} is {str(got)[:200]}, the records give {str(want)[:200]}"]


def check_corner(expected: Expected, cid: str, lib: str, text: str, entry: dict) -> list[str]:
    """How one view and its coverage entry depart from the records."""
    got = statements(text)
    widths = re.findall(r'min_pulse_width;.*?"([\d.]+)".*?"([\d.]+)"', " ".join(got))
    allowed = {(f"{h}.00", f"{w}.00"): (h, w) for h, w in expected.clock_pairs(cid)}
    if not widths or widths[0] not in allowed:
        return [f"{lib}: the CLK widths {widths} are not recorded passing together at {cid}"]
    body, want = expected.corner(cid, lib, allowed[widths[0]])
    diff = list(difflib.unified_diff(statements(body), got, "the records give", lib, n=4, lineterm=""))
    errors = ["\n  ".join([f"{lib}: the view differs from the records", *diff[:40]])] if diff else []
    if not text.isascii():
        errors.append(f"{lib}: the view is not ASCII")
    return errors + differences(cid, want, entry)


def check_views(out_dir: Path, report: dict, records: dict[str, Path]) -> list[str]:
    expected, errors = Expected(records), []
    pins, directions = expected_pins()
    bits = {f"{p}[{b}]" if width else p: p for p, width in PINS.items() for b in range(width or 1)}
    want = {bit: {"Q": "output", "VDD": "inout", "VSS": "inout"}.get(pin, "input") for bit, pin in bits.items()}
    if sorted(want) != sorted(pins) or any(directions.get(b, d) != d for b, d in want.items()):
        errors.append("the macro's pins or directions are not the ones this check expects")
    corners = {cid: row["liberty"] for cid, row in corner_table(DECISION).items()}
    shipped = [cid for cid in corner_axes() if expected.ships(cid)]
    entries, omitted = report["shipped"], [cid for cid in corner_axes() if cid not in shipped]
    errors += differences("coverage report", {
        "schema": "gf180-sram/liberty-coverage/2", "macro": "sram_256x32", "generator": "views/gen_liberty.py",
        "ratified_corners": len(corners), "shipped_count": len(shipped), "omitted_count": len(omitted),
        "cell": {"area_um2": expected.area}, "omitted": [{"corner_id": cid} for cid in omitted]}, report)
    if [e["corner_id"] for e in entries] != shipped:
        return errors + [f"the report ships {[e['corner_id'] for e in entries]}, the clean corners are {shipped}"]
    files = {p.name for p in (out_dir / "liberty").glob("*.lib")}
    if extra := files ^ {f"sram_256x32__{corners[cid]}.lib" for cid in shipped}:
        errors.append(f"liberty/ has missing or extra files: {sorted(extra)}")
    for cid, entry in zip(shipped, entries):
        if f"sram_256x32__{corners[cid]}.lib" in files:
            text = (out_dir / "liberty" / f"sram_256x32__{corners[cid]}.lib").read_text()
            errors += check_corner(expected, cid, corners[cid], text, entry)
    return errors


def check_fresh(out_dir: Path, records: dict[str, Path]) -> list[str]:
    """Regenerate twice, and compare every file with the delivered one."""
    runs = []
    for _ in range(2):
        with tempfile.TemporaryDirectory() as scratch:
            flags = [str(a) for role, path in records.items() for a in (record_flag(role), path)]
            proc = subprocess.run([sys.executable, str(GENERATOR), "--out-dir", scratch, *flags],
                                  capture_output=True, text=True)
            if proc.returncode:
                return [f"the generator failed: {proc.stdout.strip()} {proc.stderr.strip()}"]
            runs.append({str(p.relative_to(scratch)): p.read_bytes() for p in Path(scratch).rglob("*") if p.is_file()})
    delivered = {str(p.relative_to(out_dir)): p.read_bytes()
                 for p in [*(out_dir / "liberty").glob("*"), out_dir / COVERAGE] if p.is_file()}
    errors = [] if runs[0] == runs[1] else ["the generator is not deterministic: two runs differ"]
    return errors + [f"{name} differs from a fresh regeneration" for name in sorted(runs[0].keys() | delivered.keys())
                     if runs[0].get(name) != delivered.get(name)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out-dir", type=Path, default=HERE, help="holds liberty/ and reports/ (default: views/)")
    ap.add_argument("--fresh", action="store_true", help="also regenerate twice and compare every byte")
    add_record_arguments(ap, dict.fromkeys(RECORD_ROLES, "read this record, not the one the report cites"))
    args = ap.parse_args(argv)
    try:
        report = json.loads((args.out_dir / COVERAGE).read_text())
        records = {role: getattr(args, role) or ROOT / report["sources"][role] for role in RECORD_ROLES}
        errors = check_views(args.out_dir, report, records)
        errors += check_fresh(args.out_dir, records) if args.fresh else []
    except (ArithmeticError, AttributeError, CornerTableError, LookupError, OSError, TypeError, ValueError) as exc:
        errors = [f"cannot read the report or its records: {type(exc).__name__}: {exc}"]
    for error in errors:
        print(f"FAIL: {error}")
    if not errors:
        print(f"PASS: {report['shipped_count']} Liberty views and their coverage report hold what the records give; "
              f"{report['omitted_count']} corner(s) omitted" + ("; a regeneration is byte-identical" if args.fresh else ""))
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
