#!/usr/bin/env python3
"""Read every Liberty view in OpenSTA and exercise its arcs (issue #200).

    python3 views/check_liberty_sta.py [--lib-dir DIR] [--coverage PATH] [--tech-lef PATH]

``views/check_liberty.py`` parses the Liberty with this repo's own parser;
this is the second, independent read the acceptance criteria name ("a parser
such as OpenSTA read"): OpenROAD's embedded OpenSTA. For each shipped corner
it starts one OpenROAD session that

* reads the tech LEF, the committed macro LEF and the Liberty view together;
  the corner fails if the session exits unsuccessfully or on any pin OpenROAD
  finds in one of LEF and Liberty but not the other (ORD-2001 / ORD-2002), on
  any error, and on any warning -- ``Q`` carries ``rise_transition`` /
  ``fall_transition`` since #838, so the ``STA-1210`` a view without them
  used to raise is a failure here, not the expected warning;
* links a one-instance Verilog bench, clocks it, and, mode by mode
  (``set_case_analysis`` on ``CEN`` / ``GWEN``), reports the timing checks the
  acceptance criteria list -- CLK-to-Q rise and fall at 20 fF and at 100 fF,
  the ``Q`` slew OpenSTA propagates to the output port for a rise and for a
  fall at each of those loads, setup and hold of ``A``, ``CEN``, ``GWEN``,
  ``D`` and ``WEN``, and the minimum ``CLK`` high and low widths -- then
  requires every number OpenSTA used to be the coverage report's, to four
  digits;
* requires the arcs that must be absent to be absent: no ``D`` / ``WEN`` / ``Q``
  check outside its mode and no check for the polarity a deck did not exercise;
* holds the two ``arc_d_zero`` checks (issue #840: setup of a falling ``D``,
  hold of a rising ``D``, write mode) to each corner's own coverage: where the
  corner carries the table OpenSTA must use its number, and where the corner
  lists it as ``unmeasured`` OpenSTA must report no check -- a table that is
  neither written nor listed fails. Neither check may appear in read mode.

``REQUIRED_TABLES`` is what ``views/check_liberty.py`` holds each view to
without OpenSTA (issue #2677): the Liberty key of every check above that
reads a table, less the two a corner may list as ``unmeasured``, so the two
readers require the same tables by pin, timing type, ``when`` and table name
and parse the file independently.

The sessions share one Tcl script, written to scratch once. Each is handed
its Liberty view's absolute path in the ``OPENROAD_LIBSTA_LIBERTY`` environment
variable, which the script reads with ``$env()``; so a relative ``--lib-dir``
stays relative to the caller even though OpenROAD runs from the repository
root, the path may hold spaces and Tcl punctuation, and a view OpenROAD cannot
read fails its corner. The ``OPENROAD_`` prefix is the one the Docker
``openroad`` wrapper forwards into its container.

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
from collections.abc import Iterator
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from design import check_macro_pins  # noqa: E402

MACRO = "sram_256x32"
LIB_SUBDIR = "liberty"
COVERAGE_REPORT = "reports/sram_256x32.liberty-coverage.json"
LEF = "views/sram_256x32.lef"
PDK_VARIANT, CELL_LIBRARY = "gf180mcuD", "gf180mcu_fd_sc_mcu9t5v0"
READ, WRITE, GWEN_FREE = "!CEN & GWEN", "!CEN & !GWEN", "!CEN"
LIBERTY_VAR = "OPENROAD_LIBSTA_LIBERTY"


def bench_verilog() -> str:
    """The one-instance timing bench: every ratified signal port (no supplies),
    in ratified order, connected by name to the macro. ``Q`` is the output."""
    declarations = ",\n".join(
        f"  {'output' if port == 'Q' else 'input'} "
        + ("" if msb is None else f"[{msb}:0] ")
        + port
        for port, msb in check_macro_pins.SIGNAL_PORTS
    )
    connections = ", ".join(
        f".{port}({port})" for port, _ in check_macro_pins.SIGNAL_PORTS
    )
    return (
        f"module tb_liberty_sta (\n{declarations});\n"
        f"  {MACRO} u0 ({connections});\n"
        "endmodule\n"
    )


def constraint_report(check: str, pin: str, edge: str) -> str:
    """The report of one pin's `check` (``setup`` or ``hold``) for a data `edge`."""
    delay = {"setup": "max", "hold": "min"}[check]
    return f"report_checks -path_delay {delay} -{edge}_to [get_pins {{u0/{pin}}}]"


class Check(NamedTuple):
    """One check: its label, commands, how to read the report, the Liberty
    table it must match, and which of that table's values (the load index).
    `optional` marks a table a corner may list as `unmeasured` instead of
    carrying: the check is then that OpenSTA reports none. Checks of one
    scene naming the same `report` read one transcript block: exactly one of
    them carries the commands that emit it, ahead of the others, whose
    `commands` are empty. A check naming none has a block of its own."""

    label: str
    commands: list[str]
    kind: tuple
    key: tuple | None
    value_index: int = 0
    optional: bool = False
    report: str | None = None


def report_id(scene: str, index: int, check: Check) -> str:
    """The id of the transcript block that `check`, the `index`th of `scene`,
    reads."""
    return f"{scene}|{check.report or index}"


def timing_check(
    label: str, bit: str, edge: str, check: str, when: str, optional: bool = False
) -> Check:
    """One setup or hold check of a bit pin, from a single declaration (issue
    #712): the Tcl names the bit pin and the coverage key its bus, so the two
    cannot drift apart; the report line type follows from the check type, the
    Liberty timing type from the check type and the rising clock, and the
    constraint table from the data edge. The coverage condition stays a
    declaration of its own because the CEN and GWEN scenarios are measured
    under distinct conditions and polarities."""
    return Check(
        label,
        [constraint_report(check, bit, edge)],
        ("library", check),
        (bit.partition("[")[0], f"{check}_rising", when, f"{edge}_constraint"),
        optional=optional,
    )


def address_checks(when: str) -> Iterator[Check]:
    """The address setup and hold checks, probing the same bits and edges in
    every mode; only the coverage condition `when` differs."""
    yield timing_check("A setup rise", "A[0]", "rise", "setup", when)
    yield timing_check("A setup fall", "A[1]", "fall", "setup", when)
    yield timing_check("A hold rise", "A[3]", "rise", "hold", when)
    yield timing_check("A hold fall", "A[7]", "fall", "hold", when)


PULSE = "::sta::report_min_pulse_width_checks [lindex [get_nets CLK] 0] 100 0 1 [get_scenes]"
ARRIVAL, ABSENT, PULSE_HIGH, PULSE_LOW, SLEW_RISE, SLEW_FALL = (
    ("arrival",),
    ("absent",),
    ("pulse", "high"),
    ("pulse", "low"),
    ("slew", "rise"),
    ("slew", "fall"),
)
Q_RISE, Q_FALL, Q_SLEW_RISE, Q_SLEW_FALL = (
    ("Q", "rising_edge", READ, "cell_rise"),
    ("Q", "rising_edge", READ, "cell_fall"),
    ("Q", "rising_edge", READ, "rise_transition"),
    ("Q", "rising_edge", READ, "fall_transition"),
)
Q_RISE_PATH = "report_checks -path_delay max -rise_to [get_ports {Q[0]}]"
Q_FALL_PATH = "report_checks -path_delay min -fall_to [get_ports {Q[0]}]"
# The two ordered Q loads (pF), matching the coverage values' load index.
Q_LOADS = [("20 fF", "0.020"), ("100 fF", "0.100")]


def q_checks() -> Iterator[Check]:
    """Read the arrival and port slew from the same path at each edge and load."""
    for index, (label, load) in enumerate(Q_LOADS):
        rise = [f"set_load {load} [get_ports Q]", Q_RISE_PATH + " -fields {slew}"]
        fall = [Q_FALL_PATH + " -fields {slew}"]
        rise_id, fall_id = f"q_rise_{load}", f"q_fall_{load}"
        yield Check(f"Q rise at {label}", rise, ARRIVAL, Q_RISE, index, report=rise_id)
        yield Check(f"Q fall at {label}", fall, ARRIVAL, Q_FALL, index, report=fall_id)
        yield Check(
            f"Q rise slew at {label}", [], SLEW_RISE, Q_SLEW_RISE, index, report=rise_id
        )
        yield Check(
            f"Q fall slew at {label}", [], SLEW_FALL, Q_SLEW_FALL, index, report=fall_id
        )


def absent_check(label: str, command: str) -> Check:
    """Require the command to report no paths in this scene."""
    return Check(label, [command], ABSENT, None)


def cen_scene(*, read: bool) -> tuple[str, str, list[Check]]:
    """Select the same GWEN mode in Tcl and both CEN coverage keys."""
    mode, gwen, when = ("read", 1, "GWEN") if read else ("write", 0, "!GWEN")
    analysis = f"set_case_analysis {gwen} GWEN"
    checks = [
        timing_check(f"CEN setup fall in {mode} mode", "CEN", "fall", "setup", when),
        timing_check(f"CEN hold rise in {mode} mode", "CEN", "rise", "hold", when),
    ]
    if read:
        # cen-read runs first and leaves CEN free for cen-write.
        analysis = f"unset_case_analysis CEN; {analysis}"
        checks.append(
            absent_check(
                "a rising CEN has no setup check",
                constraint_report("setup", "CEN", "rise"),
            )
        )
    return f"cen-{mode}", analysis, checks


SCENES = [
    (
        "read",
        "set_case_analysis 0 CEN; set_case_analysis 1 GWEN",
        [
            *address_checks(READ),
            *q_checks(),
            absent_check(
                "D has no setup check in read mode",
                constraint_report("setup", "D[0]", "rise"),
            ),
            absent_check(
                "a falling D has no setup check in read mode",
                constraint_report("setup", "D[0]", "fall"),
            ),
            absent_check(
                "a rising D has no hold check in read mode",
                constraint_report("hold", "D[5]", "rise"),
            ),
            absent_check(
                "WEN has no setup check in read mode",
                constraint_report("setup", "WEN[0]", "fall"),
            ),
            absent_check(
                "a constant CEN has no check",
                constraint_report("setup", "CEN", "fall"),
            ),
            Check(
                "CLK high width",
                [PULSE],
                PULSE_HIGH,
                ("CLK", "min_pulse_width", None, "rise_constraint"),
                report="pulse_width",
            ),
            Check(
                "CLK low width",
                [],
                PULSE_LOW,
                ("CLK", "min_pulse_width", None, "fall_constraint"),
                report="pulse_width",
            ),
        ],
    ),
    (
        "write",
        "set_case_analysis 0 GWEN",
        [
            *address_checks(WRITE),
            timing_check("D setup rise", "D[0]", "rise", "setup", WRITE),
            timing_check("D hold fall", "D[5]", "fall", "hold", WRITE),
            timing_check(
                "D setup fall, where measured", "D[0]", "fall", "setup", WRITE, True
            ),
            timing_check(
                "D hold rise, where measured", "D[5]", "rise", "hold", WRITE, True
            ),
            timing_check("WEN setup fall", "WEN[0]", "fall", "setup", WRITE),
            timing_check("WEN hold rise", "WEN[9]", "rise", "hold", WRITE),
            absent_check(
                "a rising WEN has no setup check",
                constraint_report("setup", "WEN[0]", "rise"),
            ),
            absent_check(
                "a falling WEN has no hold check",
                constraint_report("hold", "WEN[9]", "fall"),
            ),
            absent_check("Q has no arc in write mode", Q_RISE_PATH),
        ],
    ),
    (
        "gwen",
        "unset_case_analysis GWEN",
        [
            timing_check(
                "GWEN setup rise, the read bracket", "GWEN", "rise", "setup", GWEN_FREE
            ),
            timing_check(
                "GWEN setup fall, the write bracket", "GWEN", "fall", "setup", GWEN_FREE
            ),
            timing_check(
                "GWEN hold fall, the read bracket", "GWEN", "fall", "hold", GWEN_FREE
            ),
            timing_check(
                "GWEN hold rise, the write bracket", "GWEN", "rise", "hold", GWEN_FREE
            ),
        ],
    ),
    cen_scene(read=True),
    cen_scene(read=False),
]
# The tables `check_liberty.py` holds each view to without OpenSTA (issue
# #2677): the Liberty key of each check above that reads one, less the two a
# corner may list as `unmeasured` instead.
REQUIRED_TABLES = frozenset(
    check.key
    for _, _, checks in SCENES
    for check in checks
    if check.key is not None and not check.optional
)
PATTERNS = {
    ARRIVAL: re.compile(r"^\s+([-\d.]+)\s+data arrival time", re.M),
    **{
        ("library", check): re.compile(
            rf"^\s+[-\d.]+\s+([-\d.]+)\s+library {check} time", re.M
        )
        for check in ("setup", "hold")
    },
    **{
        ("pulse", width): re.compile(
            rf"^\s+([\d.]+)\s+required pulse width \({width}\)", re.M
        )
        for width in ("high", "low")
    },
    # The output port's line of a `-fields {slew}` path report: the slew
    # OpenSTA propagated to it, the delay, the arrival, then the edge.
    **{
        ("slew", edge): re.compile(
            rf"^\s+([-\d.]+)\s+[-\d.]+\s+[-\d.]+\s+{arrow}\s+Q\[0\] \(out\)", re.M
        )
        for edge, arrow in (("rise", r"\^"), ("fall", "v"))
    },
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


def tcl_script(work: Path, tech: Path, lef: Path) -> str:
    # The constrained inputs: the ratified signal ports but the clock and output.
    inputs = " ".join(
        port for port, _ in check_macro_pins.SIGNAL_PORTS if port not in ("CLK", "Q")
    )
    lines = [
        f"read_lef {{{tech}}}",
        f"read_lef {{{lef}}}",
        f"read_liberty $env({LIBERTY_VAR})",
        f"read_verilog {{{work / 'tb.v'}}}",
        "link_design tb_liberty_sta",
        'puts "LIBSTA: LINK-OK"',
        "create_clock -name clk -period 20 -waveform {0 10} [get_ports CLK]",
        f"foreach p {{{inputs}}} {{ set_input_transition 0.08 [get_ports $p] }}",
        f"foreach p {{{inputs}}} {{ set_input_delay 0 -clock clk [get_ports $p] }}",
        "set_output_delay 0 -clock clk [get_ports Q]",
    ]
    for scene, analysis, checks in SCENES:
        lines.append(analysis)
        for i, check in enumerate(checks):
            if not check.commands:
                continue
            block_id = report_id(scene, i, check)
            lines.append(f'puts "LIBSTA: BEGIN {block_id}"')
            lines += [
                f"{c} -digits 4 -format full_clock_expanded"
                if c.startswith("report_checks")
                else c
                for c in check.commands
            ]
            lines.append(f'puts "LIBSTA: END {block_id}"')
    lines.append('puts "LIBSTA: DONE"')
    return "\n".join(lines) + "\n"


def read_transcript(output: str) -> tuple[list[str], dict[str, str]]:
    """One pass over a session transcript: its error and warning lines, and
    every report it closed.

    The diagnostics are every line that starts with ``[ERROR`` or contains
    ``[WARNING``, stripped and in transcript order, whether or not a report
    holds it. The reports are keyed by `report_id`: the lines between a BEGIN
    marker and the END marker carrying the same full id. A BEGIN while a report
    is still open abandons that one (its END never printed), so each later
    report is still read on its own."""
    diagnostics: list[str] = []
    blocks: dict[str, str] = {}
    open_id, lines = None, []
    for line in output.splitlines():
        if line.startswith("[ERROR") or "[WARNING" in line:
            diagnostics.append(line.strip())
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
    return diagnostics, blocks


def check_corner(name: str, output: str, entry: dict) -> list[str]:
    """Every way one corner's OpenSTA session disagrees with its coverage entry."""
    diagnostics, blocks = read_transcript(output)
    errors = [f"{name}: {line}" for line in diagnostics]
    if "LIBSTA: LINK-OK" not in output or "LIBSTA: DONE" not in output:
        return errors + [f"{name}: OpenSTA did not finish the script"]
    want = {
        (t["pin"], t["timing_type"], t["when"], t["table"]): [
            Decimal(v) for v in t["values"]
        ]
        for t in entry["tables"]
    }
    unmeasured = {
        (u.get("pin"), u.get("timing_type"), u.get("when"), u.get("table"))
        for u in entry.get("unmeasured") or []
        if isinstance(u, dict)
    }
    for scene, _analysis, checks in SCENES:
        for i, check in enumerate(checks):
            label, kind, key = check.label, check.kind, check.key
            block = blocks.get(report_id(scene, i, check))
            if block is None:
                errors.append(f"{name}: {scene}: {label}: no report")
                continue
            if check.optional and key not in want:
                # The corner does not carry the table: it must say so, and
                # OpenSTA must then find no check for that data edge.
                if key not in unmeasured:
                    errors.append(
                        f"{name}: {scene}: {label}: the coverage entry neither carries {key[3]} of {key[0]} {key[1]} "
                        "nor lists it as unmeasured"
                    )
                kind = ABSENT
            elif check.optional and key in unmeasured:
                errors.append(
                    f"{name}: {scene}: {label}: {key[3]} of {key[0]} {key[1]} is both written and listed as unmeasured"
                )
            if kind[0] == "absent":
                if "No paths found" not in block:
                    errors.append(
                        f"{name}: {scene}: {label}: a check was reported: {block[:160]}"
                    )
                continue
            found = PATTERNS[kind].search(block)
            if not found:
                errors.append(
                    f"{name}: {scene}: {label}: no {' '.join(kind)} line in the report: {block[:160]}"
                )
                continue
            if kind[0] == "library":
                clk = CLK_ARRIVAL.search(block[: found.start()])
                if not clk:
                    errors.append(
                        f"{name}: {scene}: {label}: no capturing clock arrival before the check: {block[:160]}"
                    )
                    continue
                required, clk_time = Decimal(found.group(1)), Decimal(clk.group(1))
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
        (work / "tb.v").write_text(bench_verilog())
        (work / "sta.tcl").write_text(tcl_script(work, tech, a.lef))
        for entry in report["shipped"]:
            name = entry["liberty_corner"]
            filename = Path(entry["file"]).name
            lib = (a.lib_dir / filename).resolve()
            proc = subprocess.run(
                [a.openroad, "-exit", "-no_init", str(work / "sta.tcl")],
                capture_output=True,
                text=True,
                cwd=ROOT,
                env={**os.environ, LIBERTY_VAR: str(lib)},
            )
            found = check_corner(name, proc.stdout + proc.stderr, entry)
            if proc.returncode != 0:
                found.insert(
                    0, f"{name}: OpenROAD exited with status {proc.returncode}"
                )
            errors += found
            print(
                ("PASS" if not found else "FAIL")
                + f": {name}: {per_corner} checks against {filename}",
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
        f"PASS: OpenSTA read all {len(report['shipped'])} Liberty views beside the macro LEF (no pin mismatch, no error, no warning) "
        f"and used the views' numbers in {per_corner * len(report['shipped'])} timing checks, the propagated Q slew included"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
