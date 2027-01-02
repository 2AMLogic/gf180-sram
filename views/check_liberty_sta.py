#!/usr/bin/env python3
"""Read every Liberty view in OpenSTA and compare every timing arc (issue #200).

    python3 views/check_liberty_sta.py [--lib-dir DIR] [--coverage PATH]

``views/check_liberty.py`` rebuilds each view from the records and compares it
with the file, statement by statement. This is the second, independent read, by
a Liberty reader this repo did not write: one OpenROAD session per shipped
corner reads the tech LEF, the macro LEF and the view, links one instance, and
lists every timing arc and every ``Q`` slew at both output loads.

That list must equal the corner's entry in the coverage report: the same arcs on
every bit of every bus, under the same ``when`` condition, with the same values
to four digits. A missing arc, an extra one and a wrong number all fail. So do a
required table that the entry lacks, a table in it that the macro does not have,
a line of the listing this script cannot read, and any error or warning, which
covers a pin that only one of LEF and Liberty has (ORD-2001, ORD-2002).

Needs ``openroad`` on PATH and the PDK, so CI does not run it. ``views/verify.sh``
step 7 does.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from design.check_macro_pins import SIGNAL_PORTS  # noqa: E402

LOADS = ("0.020", "0.100")  # pF, in the order of a Q table's values
TECH_LEF = "gf180mcu_fd_sc_mcu9t5v0/techlef/gf180mcu_fd_sc_mcu9t5v0__nom.tlef"
# The Docker `openroad` wrapper passes on only variables that start with OPENROAD_,
# and shows the session its working directory, so that is this repository.
# Tcl does not expand what it reads from one, so a path may hold any character.
TCL = """
read_lef $env(OPENROAD_TECH_LEF)
read_lef $env(OPENROAD_MACRO_LEF)
read_liberty $env(OPENROAD_LIBERTY)
read_verilog $env(OPENROAD_BENCH)
link_design tb
set_cmd_units -time ns -capacitance pF
foreach load {%s} {
  puts "LOAD $load"
  set_load $load [get_ports Q]
  foreach pin [get_pins u0/*] { report_edges -from $pin -digits 4 }
  foreach q [get_ports Q] { report_slews $q -digits 4 }
}
puts DONE
""" % " ".join(LOADS)
ROLES = {"rising_edge": "Reg Clk to Q", "setup_rising": "setup", "hold_rising": "hold", "min_pulse_width": "width"}

READ, WRITE, SETUP, HOLD = "!CEN & GWEN", "!CEN & !GWEN", "setup_rising", "hold_rising"
RISE, FALL = "rise_constraint", "fall_constraint"
# The two tables of arc_d_zero. A corner carries them or lists them as unmeasured,
# and check_liberty.py holds it to one of the two.
D_ZERO = frozenset({("D", SETUP, WRITE, FALL), ("D", HOLD, WRITE, RISE)})
# The tables every view has, by pin, timing type, `when` and table. With D_ZERO
# they are all a view may have. check_liberty.py holds each view to the same
# tables without OpenSTA, from a list of its own (issue #2677).
REQUIRED_TABLES = frozenset(
    (pin, kind, when, table)
    for pin, kinds, conditions, tables in (
        ("Q", ["rising_edge"], [READ], ["cell_rise", "cell_fall", "rise_transition", "fall_transition"]),
        ("CLK", ["min_pulse_width"], [None], [RISE, FALL]),
        ("A", [SETUP, HOLD], [READ, WRITE], [RISE, FALL]),
        ("GWEN", [SETUP, HOLD], ["!CEN"], [RISE, FALL]),
        ("CEN", [SETUP], ["GWEN", "!GWEN"], [FALL]),
        ("CEN", [HOLD], ["GWEN", "!GWEN"], [RISE]),
        ("D", [SETUP], [WRITE], [RISE]),
        ("D", [HOLD], [WRITE], [FALL]),
        ("WEN", [SETUP], [WRITE], [FALL]),
        ("WEN", [HOLD], [WRITE], [RISE]),
    )
    for kind in kinds
    for when in conditions
    for table in tables
)


def table_key(table: dict) -> tuple:
    return table["pin"], table["timing_type"], table["when"], table["table"]


def bench() -> str:
    ports = ", ".join(
        f"{'output' if port == 'Q' else 'input'} {'' if msb is None else f'[{msb}:0] '}{port}" for port, msb in SIGNAL_PORTS
    )
    pins = ", ".join(f".{port}({port})" for port, _ in SIGNAL_PORTS)
    return f"module tb ({ports});\n  sram_256x32 u0 ({pins});\nendmodule\n"


def expected(entry: dict) -> dict[tuple, str]:
    """(load, arc, arc type, condition, edges) -> value, from a coverage entry."""
    arcs = {}
    for table in entry["tables"]:
        pin, msb = table["pin"], dict(SIGNAL_PORTS)[table["pin"]]
        role, edge = ROLES[table["timing_type"]], "^" if "rise" in table["table"] else "v"
        when = (table["when"] or "").replace(" & ", "*")
        if role == "width":  # a high pulse starts with the rising edge
            edges = "^ -> v" if edge == "^" else "v -> ^"
        elif table["table"].endswith("_transition"):
            role, when, edges = "slew", "", edge
        else:
            edges = f"^ -> {edge}"
        for i, load in enumerate(LOADS):
            value = float(table["values"][i if pin == "Q" else 0])
            for bit in [pin] if msb is None else [f"{pin}[{n}]" for n in range(msb + 1)]:
                arcs[load, f"CLK -> {bit}", role, when, edges] = f"{value:.4f}"
    return arcs


def reported(output: str) -> tuple[dict[tuple, str], list[str]]:
    """The same mapping, from what OpenSTA printed, and the lines of its listing
    that are none of these. An arc listed twice, or whose minimum and maximum
    differ, keeps both values and so matches nothing. An edge is kept under the
    names OpenSTA gives it, so one to or from high impedance matches nothing."""
    arcs: dict[tuple, str] = {}
    unread: list[str] = []
    load = arc = role = when = ""

    def add(edges, low, high):
        key = (load, arc, role, when, edges)
        value = low if low == high else f"{low}:{high}"
        arcs[key] = f"{arcs[key]}, {value}" if key in arcs else value

    for line in output.splitlines():
        if m := re.fullmatch(r"LOAD (\S+)", line):
            load = m[1]
        elif m := re.fullmatch(r"(\S+ -> \S+) (.+)", line):
            arc, role, when = m[1], m[2], ""
        elif m := re.fullmatch(r"  Condition: (\S+)", line):
            when = m[1]
        elif m := re.fullmatch(r"  (\S+ -> \S+) (\S+):(\S+)", line):
            if role != "wire":  # from a Q pin to its port
                add(*m.groups())
        elif m := re.fullmatch(r"(\S+) \^ (\S+):(\S+) v (\S+):(\S+)", line):
            arc, role, when = f"CLK -> {m[1]}", "slew", ""
            add("^", m[2], m[3])
            add("v", m[4], m[5])
        elif line == "DONE":
            load = ""
        elif load:  # the listing runs from the first LOAD to DONE
            unread.append(line)
    return arcs, unread


def problems(output: str, status: int, entry: dict) -> list[str]:
    """Every way one session disagrees with its coverage entry: each error and
    warning of OpenROAD, then the first 20 of what this script finds and a count
    of the rest, because a bus that differs does so on every bit."""
    said = [line.strip() for line in output.splitlines() if line.startswith("[ERROR") or "[WARNING" in line]
    if status or "DONE" not in output.splitlines():
        return [*said, f"OpenROAD did not finish the script (exit status {status})"]
    found, tables = [], {table_key(table) for table in entry["tables"]}
    for keys, fault in ((REQUIRED_TABLES - tables, "has no"), (tables - REQUIRED_TABLES - D_ZERO, "has a table the macro does not:")):
        found += [f"the report {fault} {' '.join(filter(None, key))}" for key in sorted(keys, key=str)]
    want, (got, unread) = expected(entry), reported(output)
    found += [f"OpenSTA listed a line this check cannot read: {line.strip()}" for line in unread]
    found += [
        f"{' '.join(filter(None, key[1:]))} at {key[0]} pF: OpenSTA has {got.get(key, 'no arc')}, the report {want.get(key, 'no arc')}"
        for key in sorted(want.keys() | got.keys())
        if want.get(key) != got.get(key)
    ]
    if len(found) > 20:
        found[20:] = [f"and {len(found) - 20} more"]
    return said + found


def tech_lef() -> Path:
    """In the PDK that `klt pdk find` resolves; it honours $PDK_ROOT."""
    find = ["klt", "pdk", "find", "--pdk", "gf180mcuD", "--format", "json"]
    found = json.loads(subprocess.run(find, stdout=subprocess.PIPE, text=True, check=True).stdout)
    return Path(found["assets"]["libs_ref"]) / TECH_LEF


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lib-dir", type=Path, default=ROOT / "views/liberty")
    parser.add_argument("--coverage", type=Path, default=ROOT / "views/reports/sram_256x32.liberty-coverage.json")
    args = parser.parse_args(argv)

    failed, arcs = 0, 0
    shipped = json.loads(args.coverage.read_text())["shipped"]
    with tempfile.TemporaryDirectory(prefix="liberty-sta-") as work:
        script, verilog = Path(work, "sta.tcl"), Path(work, "tb.v")
        script.write_text(TCL)
        verilog.write_text(bench())
        env = {
            **os.environ,
            "OPENROAD_TECH_LEF": str(tech_lef()),
            "OPENROAD_MACRO_LEF": str(ROOT / "views/sram_256x32.lef"),
            "OPENROAD_BENCH": str(verilog),
        }
        for entry in shipped:
            env["OPENROAD_LIBERTY"] = str((args.lib_dir / Path(entry["file"]).name).resolve())
            run = subprocess.run(
                ["openroad", "-exit", "-no_init", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, cwd=ROOT
            )
            found = problems(run.stdout, run.returncode, entry)
            failed += bool(found)
            arcs += len(expected(entry))
            print(f"{'FAIL' if found else 'PASS'}: {entry['liberty_corner']}", *found, sep="\n  ", flush=True)
    print(f"{'FAIL' if failed else 'PASS'}: {failed} of {len(shipped)} views failed; compared {arcs} values with OpenSTA")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
