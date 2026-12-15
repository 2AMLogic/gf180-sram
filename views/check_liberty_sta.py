#!/usr/bin/env python3
"""Read every Liberty view in OpenSTA and exercise its arcs (issue #200).

    python3 views/check_liberty_sta.py [--lib-dir DIR] [--coverage PATH] [--tech-lef PATH]

``views/check_liberty.py`` parses the Liberty with this repo's own parser;
this is the second, independent read the acceptance criteria name ("a parser
such as OpenSTA read"): OpenROAD's embedded OpenSTA. For each shipped corner
it starts one OpenROAD session that

* reads the tech LEF, the committed macro LEF and the Liberty view together
  and fails on any pin OpenROAD finds in one of LEF and Liberty but not the
  other (ORD-2001 / ORD-2002), on any error, and on any warning but the
  expected ``STA-1210`` (no ``rise_transition`` / ``fall_transition`` on ``Q``:
  none was measured);
* links a one-instance Verilog bench, clocks it, and, mode by mode
  (``set_case_analysis`` on ``CEN`` / ``GWEN``), reports the timing checks the
  acceptance criteria list -- CLK-to-Q rise and fall at 20 fF and at 100 fF,
  setup and hold of ``A``, ``CEN``, ``GWEN``, ``D`` and ``WEN``, and the
  minimum ``CLK`` high and low widths -- then requires every number OpenSTA
  used to be the coverage report's, to four digits;
* requires the arcs that must be absent to be absent: no ``D`` / ``WEN`` / ``Q``
  check outside its mode and no check for the polarity a deck did not exercise.

Pulse widths are read through ``::sta::report_min_pulse_width_checks``, which
this OpenROAD build exposes only in its internal form. Needs ``openroad`` on
PATH and a tech LEF (``--tech-lef``, else ``$PDK_ROOT``, else what
``klt pdk find`` resolves), so it is not run in CI: ``views/verify.sh`` step 7
runs it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MACRO = "sram_256x32"
LIB_SUBDIR = "liberty"
COVERAGE_REPORT = "reports/sram_256x32.liberty-coverage.json"
LEF = "views/sram_256x32.lef"
PDK_VARIANT, CELL_LIBRARY = "gf180mcuD", "gf180mcu_fd_sc_mcu9t5v0"
READ, WRITE, GWEN_FREE = "!CEN & GWEN", "!CEN & !GWEN", "!CEN"
ALLOWED_WARNING = "STA-1210"

BENCH = f"""module tb_liberty_sta (input CLK, input CEN, input GWEN, input [7:0] A,
                         input [31:0] D, input [31:0] WEN, output [31:0] Q);
  {MACRO} u0 (.CLK(CLK), .CEN(CEN), .GWEN(GWEN), .A(A), .D(D), .WEN(WEN), .Q(Q));
endmodule
"""


def setup(pin: str, edge: str) -> str:
    return f"report_checks -path_delay max -{edge}_to [get_pins {{u0/{pin}}}]"


def hold(pin: str, edge: str) -> str:
    return f"report_checks -path_delay min -{edge}_to [get_pins {{u0/{pin}}}]"


class Check(NamedTuple):
    """One report: its label, commands, how to read the report, the Liberty
    table it must match, and which of that table's values (the load index)."""

    label: str
    commands: list[str]
    kind: tuple
    key: tuple | None
    value_index: int = 0


def to_q(edge: str, load: str | None) -> list[str]:
    return ([f"set_load {load} [get_ports Q]"] if load else []) + [
        f"report_checks -path_delay {edge[1]} -{edge[0]}_to [get_ports {{Q[0]}}]"
    ]


PULSE = "::sta::report_min_pulse_width_checks [lindex [get_nets CLK] 0] 100 0 1 [get_scenes]"
SETUP_LINE, HOLD_LINE, ARRIVAL, ABSENT, PULSE_HIGH, PULSE_LOW = (
    ("library", "setup"),
    ("library", "hold"),
    ("arrival",),
    ("absent",),
    ("pulse", "high"),
    ("pulse", "low"),
)
Q_RISE, Q_FALL = (
    ("Q", "rising_edge", READ, "cell_rise"),
    ("Q", "rising_edge", READ, "cell_fall"),
)
# The two ordered Q loads (pF), matching the coverage values' load index.
Q_LOADS = [("20 fF", "0.020"), ("100 fF", "0.100")]
Q_ARRIVALS = [
    check
    for index, (label, load) in enumerate(Q_LOADS)
    for check in (
        Check(
            f"Q rise at {label}",
            to_q(("rise", "max"), load),
            ("arrival",),
            Q_RISE,
            index,
        ),
        Check(
            f"Q fall at {label}",
            to_q(("fall", "min"), None),
            ("arrival",),
            Q_FALL,
            index,
        ),
    )
]
SCENES = [
    (
        "read",
        "set_case_analysis 0 CEN; set_case_analysis 1 GWEN",
        [
            Check(
                "A setup rise",
                [setup("A[0]", "rise")],
                SETUP_LINE,
                ("A", "setup_rising", READ, "rise_constraint"),
            ),
            Check(
                "A setup fall",
                [setup("A[1]", "fall")],
                SETUP_LINE,
                ("A", "setup_rising", READ, "fall_constraint"),
            ),
            Check(
                "A hold rise",
                [hold("A[3]", "rise")],
                HOLD_LINE,
                ("A", "hold_rising", READ, "rise_constraint"),
            ),
            Check(
                "A hold fall",
                [hold("A[7]", "fall")],
                HOLD_LINE,
                ("A", "hold_rising", READ, "fall_constraint"),
            ),
            *Q_ARRIVALS,
            Check(
                "D has no setup check in read mode",
                [setup("D[0]", "rise")],
                ABSENT,
                None,
            ),
            Check(
                "WEN has no setup check in read mode",
                [setup("WEN[0]", "fall")],
                ABSENT,
                None,
            ),
            Check("a constant CEN has no check", [setup("CEN", "fall")], ABSENT, None),
            Check(
                "CLK high width",
                [PULSE],
                PULSE_HIGH,
                ("CLK", "min_pulse_width", None, "rise_constraint"),
            ),
            Check(
                "CLK low width",
                [PULSE],
                PULSE_LOW,
                ("CLK", "min_pulse_width", None, "fall_constraint"),
            ),
        ],
    ),
    (
        "write",
        "set_case_analysis 0 GWEN",
        [
            Check(
                "A setup rise",
                [setup("A[0]", "rise")],
                SETUP_LINE,
                ("A", "setup_rising", WRITE, "rise_constraint"),
            ),
            Check(
                "A setup fall",
                [setup("A[1]", "fall")],
                SETUP_LINE,
                ("A", "setup_rising", WRITE, "fall_constraint"),
            ),
            Check(
                "A hold rise",
                [hold("A[3]", "rise")],
                HOLD_LINE,
                ("A", "hold_rising", WRITE, "rise_constraint"),
            ),
            Check(
                "A hold fall",
                [hold("A[7]", "fall")],
                HOLD_LINE,
                ("A", "hold_rising", WRITE, "fall_constraint"),
            ),
            Check(
                "D setup rise",
                [setup("D[0]", "rise")],
                SETUP_LINE,
                ("D", "setup_rising", WRITE, "rise_constraint"),
            ),
            Check(
                "D hold fall",
                [hold("D[5]", "fall")],
                HOLD_LINE,
                ("D", "hold_rising", WRITE, "fall_constraint"),
            ),
            Check(
                "a falling D has no setup check",
                [setup("D[0]", "fall")],
                ABSENT,
                None,
            ),
            Check(
                "a rising D has no hold check",
                [hold("D[5]", "rise")],
                ABSENT,
                None,
            ),
            Check(
                "WEN setup fall",
                [setup("WEN[0]", "fall")],
                SETUP_LINE,
                ("WEN", "setup_rising", WRITE, "fall_constraint"),
            ),
            Check(
                "WEN hold rise",
                [hold("WEN[9]", "rise")],
                HOLD_LINE,
                ("WEN", "hold_rising", WRITE, "rise_constraint"),
            ),
            Check(
                "a rising WEN has no setup check",
                [setup("WEN[0]", "rise")],
                ABSENT,
                None,
            ),
            Check(
                "a falling WEN has no hold check",
                [hold("WEN[9]", "fall")],
                ABSENT,
                None,
            ),
            Check(
                "Q has no arc in write mode",
                to_q(("rise", "max"), None),
                ABSENT,
                None,
            ),
        ],
    ),
    (
        "gwen",
        "unset_case_analysis GWEN",
        [
            Check(
                "GWEN setup rise, the read bracket",
                [setup("GWEN", "rise")],
                SETUP_LINE,
                ("GWEN", "setup_rising", GWEN_FREE, "rise_constraint"),
            ),
            Check(
                "GWEN setup fall, the write bracket",
                [setup("GWEN", "fall")],
                SETUP_LINE,
                ("GWEN", "setup_rising", GWEN_FREE, "fall_constraint"),
            ),
            Check(
                "GWEN hold fall, the read bracket",
                [hold("GWEN", "fall")],
                HOLD_LINE,
                ("GWEN", "hold_rising", GWEN_FREE, "fall_constraint"),
            ),
            Check(
                "GWEN hold rise, the write bracket",
                [hold("GWEN", "rise")],
                HOLD_LINE,
                ("GWEN", "hold_rising", GWEN_FREE, "rise_constraint"),
            ),
        ],
    ),
    (
        "cen-read",
        "unset_case_analysis CEN; set_case_analysis 1 GWEN",
        [
            Check(
                "CEN setup fall in read mode",
                [setup("CEN", "fall")],
                SETUP_LINE,
                ("CEN", "setup_rising", "GWEN", "fall_constraint"),
            ),
            Check(
                "CEN hold rise in read mode",
                [hold("CEN", "rise")],
                HOLD_LINE,
                ("CEN", "hold_rising", "GWEN", "rise_constraint"),
            ),
            Check(
                "a rising CEN has no setup check",
                [setup("CEN", "rise")],
                ABSENT,
                None,
            ),
        ],
    ),
    (
        "cen-write",
        "set_case_analysis 0 GWEN",
        [
            Check(
                "CEN setup fall in write mode",
                [setup("CEN", "fall")],
                SETUP_LINE,
                ("CEN", "setup_rising", "!GWEN", "fall_constraint"),
            ),
            Check(
                "CEN hold rise in write mode",
                [hold("CEN", "rise")],
                HOLD_LINE,
                ("CEN", "hold_rising", "!GWEN", "rise_constraint"),
            ),
        ],
    ),
]
PATTERNS = {
    "library": re.compile(
        r"^\s+([-\d.]+)\s+([-\d.]+)\s+library (setup|hold) time", re.M
    ),
    "arrival": re.compile(r"^\s+([-\d.]+)\s+data arrival time", re.M),
    "pulse": re.compile(r"^\s+([\d.]+)\s+required pulse width \((high|low)\)", re.M),
}
CLK_ARRIVAL = re.compile(r"^\s+(?:[-\d.]+\s+)?([-\d.]+)\s+\^?\s*u0/CLK", re.M)
MARKER = re.compile(r"^LIBSTA: (BEGIN|END) (\S+)$")


def tech_lef(explicit: str | None) -> Path:
    """The 9-track library's nominal tech LEF of the pinned PDK variant, from
    `--tech-lef`, else `$PDK_ROOT`, else the root `klt pdk find` resolves."""
    if explicit:
        return Path(explicit)
    root = os.environ.get("PDK_ROOT")
    if not root:
        try:
            root = json.loads(
                subprocess.run(
                    ["klt", "pdk", "find", "--format", "json"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            ).get("root")
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
            root = None
    name = f"{CELL_LIBRARY}__nom.tlef"
    candidates = (
        [
            base / "libs.ref" / CELL_LIBRARY / "techlef" / name
            for base in (Path(root) / PDK_VARIANT, Path(root))
        ]
        if root
        else []
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit(
        f"FAIL: no {name} found: pass --tech-lef, set PDK_ROOT or install the PDK"
    )


def tcl_script(work: Path, tech: Path, lef: Path, lib: Path) -> str:
    lines = [
        f"read_lef {{{tech}}}",
        f"read_lef {{{lef}}}",
        f"read_liberty {{{lib}}}",
        f"read_verilog {{{work / 'tb.v'}}}",
        "link_design tb_liberty_sta",
        'puts "LIBSTA: LINK-OK"',
        "create_clock -name clk -period 20 -waveform {0 10} [get_ports CLK]",
        "foreach p {CEN GWEN A D WEN} { set_input_transition 0.08 [get_ports $p] }",
        "foreach p {CEN GWEN A D WEN} { set_input_delay 0 -clock clk [get_ports $p] }",
        "set_output_delay 0 -clock clk [get_ports Q]",
    ]
    for scene, analysis, checks in SCENES:
        lines.append(analysis)
        for i, check in enumerate(checks):
            lines.append(f'puts "LIBSTA: BEGIN {scene}|{i}"')
            lines += [
                f"{c} -digits 4 -format full_clock_expanded"
                if c.startswith("report_checks")
                else c
                for c in check.commands
            ]
            lines.append(f'puts "LIBSTA: END {scene}|{i}"')
    lines.append('puts "LIBSTA: DONE"')
    return "\n".join(lines) + "\n"


def report_blocks(output: str) -> dict[str, str]:
    """Every report the transcript closed, keyed ``scene|index``: the lines
    between a BEGIN marker and the END marker carrying the same full id, read
    in one pass. A BEGIN while a report is still open abandons that one (its
    END never printed), so each later report is still read on its own."""
    blocks: dict[str, str] = {}
    open_id, lines = None, []
    for line in output.splitlines():
        marker = MARKER.match(line)
        if marker:
            kind, report_id = marker.groups()
            if kind == "BEGIN":
                open_id, lines = report_id, []
            elif report_id == open_id:
                blocks[open_id] = "\n".join(lines).strip()
                open_id = None
        elif open_id is not None:
            lines.append(line)
    return blocks


def check_corner(name: str, output: str, entry: dict) -> list[str]:
    """Every way one corner's OpenSTA session disagrees with its coverage entry."""
    errors = [
        f"{name}: {line.strip()}"
        for line in output.splitlines()
        if line.startswith("[ERROR")
        or ("[WARNING" in line and ALLOWED_WARNING not in line)
    ]
    if "LIBSTA: LINK-OK" not in output or "LIBSTA: DONE" not in output:
        return errors + [f"{name}: OpenSTA did not finish the script"]
    want = {
        (t["pin"], t["timing_type"], t["when"], t["table"]): [
            Decimal(v) for v in t["values"]
        ]
        for t in entry["tables"]
    }
    blocks = report_blocks(output)
    for scene, _analysis, checks in SCENES:
        for i, check in enumerate(checks):
            label, kind, key = check.label, check.kind, check.key
            block = blocks.get(f"{scene}|{i}")
            if block is None:
                errors.append(f"{name}: {scene}: {label}: no report")
                continue
            if kind[0] == "absent":
                if "No paths found" not in block:
                    errors.append(
                        f"{name}: {scene}: {label}: a check was reported: {block[:160]}"
                    )
                continue
            group = {"library": 3, "pulse": 2}.get(kind[0])
            found = [
                m
                for m in PATTERNS[kind[0]].finditer(block)
                if group is None or m.group(group) == kind[1]
            ]
            if not found:
                errors.append(
                    f"{name}: {scene}: {label}: no {' '.join(kind)} line in the report: {block[:160]}"
                )
                continue
            found = found[0]
            if kind[0] == "library":
                clk = CLK_ARRIVAL.search(block[: found.start()])
                if not clk:
                    errors.append(
                        f"{name}: {scene}: {label}: no capturing clock arrival before the check: {block[:160]}"
                    )
                    continue
                required, clk_time = Decimal(found.group(2)), Decimal(clk.group(1))
                used = (
                    clk_time - required if kind[1] == "setup" else required - clk_time
                )
            else:
                used = Decimal(found.group(1))
            expected = want[key][check.value_index]
            if used != expected.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP):
                errors.append(
                    f"{name}: {scene}: {label}: OpenSTA used {used}, the view states {expected}"
                )
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--lib-dir",
        type=Path,
        default=HERE / LIB_SUBDIR,
        help="the directory holding the Liberty views",
    )
    ap.add_argument(
        "--coverage",
        type=Path,
        default=HERE / COVERAGE_REPORT,
        help="the coverage report naming each view's numbers",
    )
    ap.add_argument("--lef", type=Path, default=ROOT / LEF, help="the macro LEF")
    ap.add_argument(
        "--tech-lef", help="the tech LEF OpenROAD needs before it can link a design"
    )
    ap.add_argument("--openroad", default="openroad", help="the OpenROAD executable")
    a = ap.parse_args(argv)
    if not shutil.which(a.openroad):
        print(f"FAIL: {a.openroad} is not on PATH")
        return 1
    report = json.loads(a.coverage.read_text())
    tech = tech_lef(a.tech_lef)
    errors, per_corner = [], sum(len(c[2]) for c in SCENES)
    with tempfile.TemporaryDirectory(prefix="liberty-sta-") as td:
        work = Path(td)
        (work / "tb.v").write_text(BENCH)
        for entry in report["shipped"]:
            name = entry["liberty_corner"]
            lib = work / Path(entry["file"]).name
            shutil.copyfile(a.lib_dir / Path(entry["file"]).name, lib)
            (work / "sta.tcl").write_text(tcl_script(work, tech, a.lef, lib))
            proc = subprocess.run(
                [a.openroad, "-exit", "-no_init", str(work / "sta.tcl")],
                capture_output=True,
                text=True,
                cwd=ROOT,
            )
            found = check_corner(name, proc.stdout + proc.stderr, entry)
            errors += found
            print(
                ("PASS" if not found else "FAIL")
                + f": {name}: {per_corner} checks against {Path(entry['file']).name}",
                flush=True,
            )
    for error in errors:
        print(f"FAIL: {error}")
    if errors:
        print(
            f"FAIL: {len(errors)} OpenSTA check(s) failed over {len(report['shipped'])} corner(s)"
        )
        return 1
    print(
        f"PASS: OpenSTA read all {len(report['shipped'])} Liberty views beside the macro LEF (no pin mismatch, no error, only the "
        f"expected {ALLOWED_WARNING} warnings) and used the views' numbers in {per_corner * len(report['shipped'])} timing checks"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
