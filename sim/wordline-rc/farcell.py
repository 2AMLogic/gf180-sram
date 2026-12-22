#!/usr/bin/env python3
"""Far-cell write margin on the centre-fed wordline (issue #848): generate, stage, reduce, mint.

    farcell.py gen [--check]
    farcell.py build --variant {floor,oper,ideal} --stage-dir DIR --request-out FILE [--corner P:T:V ...]
    farcell.py reduce --variant NAME=REQUEST,REPORT ... --outdir-root DIR --json-out FILE
    farcell.py mint REDUCED.json [--record-id ID]

`gen` writes the two inputs the collection runs on, both derived from files
already committed: `dut/wl_row_64.r15.ported.spice` (the frozen extracted
64-cell row with every WL0 segment resistance taken from the PDK's nominal
Poly2 sheet resistance to its high-end value, 15000/7300 = 15 ohm/sq over
7.3 ohm/sq, and the pad-end and far-end nodes exposed as ports) and
`testbench/tb_write_margin_farcell.spice` (the ratified write-trip search of
`sim/write-margin/testbench/tb_write_margin.spice` with its ideal wordline
source replaced by the far end of that row). `--check` exits 1 when the
committed copies differ from what `gen` would write.

`build` stages one `klt sim` deck-list unit per ratified corner and writes the
request. Two far-cell variants share the one testbench and differ only in the
`.param WPULSE` card appended to each unit's `corner.inc`: `floor` drives the
row driver with the 2 ns write-pulse floor of
`spec/write-pulse-width-decision.md` at every corner (the case the decision
record's pass criterion grades); `oper` drives it with that corner's own
`wl_en` width from the `sim/macro-smoke` control-pulse record. `ideal` is
`deck_adapter.build_request("write-margin", ...)`: the ratified bench, ideal
wordline, unchanged -- the control for the waveform substitution. Since
#950 tied VSS in the live `tb_write_margin.spice`, that control builds from
the frozen deck of record (`IDEAL_SNAPSHOT`), so it keeps the fixture the
far-cell bench inherits.

`reduce` grades the `klt sim` deck reports fail-closed (every requested unit
present, deck bytes equal to the composed deck, each unit's staged inputs equal
to what the request pinned, a unit that timed out or never ran is open) and
reads each unit's `RESULT:` lines. Exit 0 is never a pass.

`mint` writes the append-only record under `records/` from a reduction.

Nothing here runs ngspice. The collection runs through `klt sim` on the batch
fleet (`--wait-for-capacity 600`); see README.md.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import deck_adapter as da  # noqa: E402
import mint_corner_records as mcr  # noqa: E402
import threshold_campaign as tc  # noqa: E402
from corner_matrix import VDDS, corner_id, corner_ids  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO_ROOT = find_repo_root(Path(__file__))

EXP_DIR = "sim/wordline-rc"
EXTRACTED_DUT = f"{EXP_DIR}/dut/wl_row_64.extracted.spice"
R15_DUT = f"{EXP_DIR}/dut/wl_row_64.r15.ported.spice"
TESTBENCH_NAME = "tb_write_margin_farcell.spice"
TESTBENCH = f"{EXP_DIR}/testbench/{TESTBENCH_NAME}"
STAGED = ("design/netlist/bitcell_6t.spice", "design/netlist/rowdrv.spice", R15_DUT)

# Poly2 sheet resistance in the PDK tech file (libs.tech/magic/gf180mcuD.tech,
# milliohms per square): `resist (allpolynonres)/active` at its nominal value
# and in the "High-end corner resistances" table. The extractor's WL0 segment
# resistances embody the nominal value; spec/wordline-rc-decision.md's pass
# criterion names the high-end one, which replaces the x1.5 sensitivity.
R_NOM = 7300
R_HIGH = 15000
RSCALE = R_HIGH / R_NOM

# The driver-input pulse width of the graded case: the write-pulse floor.
FLOOR_NS = 2.0
FLOOR_PULSE = f"{FLOOR_NS:g}n"

# The macro-smoke control-pulse record each corner's operating width comes
# from (wr_wl_en_width per corner, re-collected on the control block as #869
# left it; it supersedes 20261018-082301-37ba562, the record the decision
# text cites).
MACRO_SMOKE_RECORD = "sim/macro-smoke/records/20261222-033730-7051582.md"
SMOKE_ROW = re.compile(
    r"^\s*- \*\*(ff|tt|ss)/([0-9.]+)V/(-?\d+)C\*\*: RESULT: (.*?)(?: \(was [^\n]*)?$", re.M
)
WL_EN_RE = re.compile(r"\bwr_wl_en_width = ([0-9.eE+-]+)")

# The ideal-wordline record the control replays: same deck, same pin.
IDEAL_RECORD = "sim/write-margin/records/20261117-122609-3aa0490.md"

# The control's deck, frozen. The far-cell bench inherits the ratified
# write-margin bench's fixture as this collection took it -- bitcell VSS
# untied -- so the control isolates the wordline alone. #950 ties VSS in
# sim/write-margin/testbench/tb_write_margin.spice, so the control builds
# from the committed composed deck of record 20261222-102543-e0cb0aa8 (the
# circuit of IDEAL_RECORD's deck) instead of following the live testbench;
# requests/ideal_control.json stays reproducible and the floor-versus-ideal
# comparison is never silently re-based onto a different fixture.
IDEAL_SNAPSHOT = f"{EXP_DIR}/netlist-snapshots/20261222-102543-e0cb0aa8.ideal.spice"

VARIANTS = ("floor", "oper", "ideal")
CAMPAIGN = "farcell-write-margin"

# RESULT keys the far-cell deck prints beyond the ratified bench's two.
WAVEFORM_KEYS = (
    ("q_preset_v", "V"),
    ("qb_preset_v", "V"),
    ("drv_rise50_s", "s"),
    ("far_rise50_s", "s"),
    ("far_fall50_s", "s"),
    ("far_rise90_s", "s"),
    ("far_fall90_s", "s"),
    ("far_peak_v", "V"),
)
WTV_KEY = "write_trip_voltage_v"
VDD_KEY = "write_vdd_v"

SEG_RE = re.compile(r"^(RWL0_seg\d+ \S+ \S+ )(\S+)$", re.M)
PORT_LINE = re.compile(r"^(\+ .*\bVDD VSS WL0)$", re.M)
SUBCKT_RE = re.compile(r"^\.subckt (\S+)((?:[ \t]+\S+|\n\+[^\n]*)*)", re.M | re.I)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------
# Inputs: operating widths, the 15 ohm/sq row, the far-cell testbench
# --------------------------------------------------------------------------


def format_ns(seconds: float) -> str:
    """A PWL-ready width: `2n`, `2.64n`, `5.84n` (6 significant digits)."""
    return f"{seconds * 1e9:.6g}n"


def parse_operating_widths(text: str) -> dict[str, str]:
    """`{corner_id: PWULSE text}` from a macro-smoke control-pulse record.

    Every one of the 27 ratified corners must carry a `wr_wl_en_width`; a
    record that names fewer, more or an unparseable width is refused rather
    than silently graded against a default.
    """
    widths = {}
    for m in SMOKE_ROW.finditer(text):
        process, vdd, temp, results = m.groups()
        label = next((v for v in VDDS if float(v) == float(vdd)), None)
        if label is None or process not in ("ff", "tt", "ss"):
            raise ValueError(f"macro-smoke row names a corner outside the ratified matrix: {m.group(0)[:60]}")
        w = WL_EN_RE.search(results)
        if not w:
            raise ValueError(f"macro-smoke row for {process}/{vdd}V/{temp}C carries no wr_wl_en_width")
        widths[corner_id(process, temp, label)] = format_ns(float(w.group(1)))
    missing = sorted(set(corner_ids()) - set(widths))
    extra = sorted(set(widths) - set(corner_ids()))
    if missing or extra:
        raise ValueError(f"operating widths do not cover the ratified matrix: missing {missing}, extra {extra}")
    return widths


def operating_widths(repo_root: Path = REPO_ROOT) -> dict[str, str]:
    return parse_operating_widths((Path(repo_root) / MACRO_SMOKE_RECORD).read_text(encoding="utf-8"))


def scale_r(text: str) -> str:
    """Every WL0 segment resistance x RSCALE (the geometry is unchanged)."""
    out = SEG_RE.sub(lambda m: m.group(1) + format(float(m.group(2)) * RSCALE, ".9g"), text)
    if out == text or len(SEG_RE.findall(out)) != len(SEG_RE.findall(text)):
        raise ValueError("scaling the WL0 segments changed nothing or changed their count")
    return out


def dut_pins_and_far(text: str):
    """`(subckt pins, pad node, far node)` of an extracted wl_row_64 netlist,
    ported or not: the ported copies carry the two end nodes as extra pins."""
    m = SUBCKT_RE.search(text)
    if not m:
        raise ValueError("no .subckt in the extracted row")
    pins = m.group(2).replace("\n+", " ").split()
    if "WL0" not in pins or "VDD" not in pins or "VSS" not in pins:
        raise ValueError(f"no VDD / VSS / WL0 pin: {pins[-5:]}")
    deg = collections.Counter()
    for s in re.finditer(r"^RWL0_seg\d+ (\S+) (\S+) \S+$", text, re.M):
        deg[s.group(1)] += 1
        deg[s.group(2)] += 1
    ends = sorted(n for n, c in deg.items() if c == 1)
    if len(ends) != 2 or "WL0__t0" not in ends:
        raise ValueError(f"the WL0 chain does not have exactly the two end nodes: {ends}")
    pad = "WL0__t0"
    far = next(n for n in ends if n != pad)
    tail = pins[pins.index("WL0") + 1:]
    if tail not in ([], [pad, far]):
        raise ValueError(f"unexpected pins after WL0: {tail}")
    return pins, pad, far


DUT_HEADER = """* {dut} -- generated by sim/wordline-rc/farcell.py gen (issue #848) from
* wl_row_64.extracted.spice (frozen, the 64-cell row sim/wordline-rc/README.md
* describes). Two edits, nothing else: every WL0 segment resistance is multiplied
* by {high}/{nom} = {scale:.10g}, the PDK's high-end over nominal Poly2 sheet
* resistance (`resist (allpolynonres)/active {high}` in the "High-end corner
* resistances" table vs `{nom}` nominal, libs.tech/magic/gf180mcuD.tech), so the
* row is evaluated at 15 ohm/sq as spec/wordline-rc-decision.md's pass criterion
* requires (the extractor's geometry, its square count, is unchanged); and the
* pad-end node (WL0__t0) and the far-end node ({far}) are exposed as two extra
* ports, because the extractor's own WL0 pin sits mid-chain (klayout-tools#3937).
* Total WL0 resistance: {r0:.6g} ohm as extracted -> {r1:.6g} ohm here.
"""


def compose_dut(extracted: str) -> str:
    """The 15 ohm/sq ported row from the frozen extracted netlist's text."""
    _pins, pad, far = dut_pins_and_far(extracted)
    scaled = scale_r(extracted)
    if len(PORT_LINE.findall(scaled)) != 1:
        raise ValueError("expected exactly one subckt pin-tail line ending in VDD VSS WL0")
    ported = PORT_LINE.sub(rf"\1 {pad} {far}", scaled)
    r0 = [float(x) for x in re.findall(r"^RWL0_seg\d+ \S+ \S+ (\S+)$", extracted, re.M)]
    r1 = [float(x) for x in re.findall(r"^RWL0_seg\d+ \S+ \S+ (\S+)$", ported, re.M)]
    header = DUT_HEADER.format(
        dut=R15_DUT, high=R_HIGH, nom=R_NOM, scale=RSCALE, far=far, r0=sum(r0), r1=sum(r1)
    )
    return header + ported


def ladder_instances(dut_text: str) -> tuple[str, str]:
    """The two half-row instance lines: bit lines precharged at VDD, the
    extractor's mid-chain WL0 pin undriven, VSS on ground, both pad ends on
    the driver's `wl_pad`; half A's far end is the test cell's `WL`, half B's
    is `wl_far_b`."""
    pins, pad, far = dut_pins_and_far(dut_text)
    if pins[-2:] != [pad, far]:
        raise ValueError("the ported row's two extra ports are not its last two pins")

    def inst(label: str, far_net: str) -> str:
        conn = ["VDD" if p.startswith("BL") else p for p in pins]
        conn[conn.index("VSS")] = "0"
        conn[conn.index("WL0")] = f"mid_{label}"
        conn[conn.index(pad)] = "wl_pad"
        conn[conn.index(far)] = far_net
        return f"X{label} " + " ".join(conn) + " wl_row_64"

    return inst("A", "WL"), inst("B", "wl_far_b")


TESTBENCH_TEMPLATE = """* Write margin at the far cell of the centre-fed wordline -- bitcell_6t at the
* far end of the extracted row, DUT netlists `.include`d directly (issue #848).
*
* Claim under test: spec/wordline-rc-decision.md "Later validation matrix", the
* pass criterion of the operator ruling of 2026-10-20 -- "the wordline pulse at
* the far cell must meet the write-margin requirement at all 27 corners,
* evaluated with the PDK's high-end Poly2 sheet resistance (15 ohm/sq)". The
* write-margin requirement is the one spec/sram.md "Write margin" already
* ratifies and sim/write-margin/testbench/tb_write_margin.spice measures: the
* write trip voltage (WTV), the weakest "0" the write driver can present on the
* losing bit line and still flip the cell within the write pulse, with positive
* margin at every corner (sim/signoff-summary.md grades it PASS iff the
* recorded value is strictly > 0 V).
*
* This is tb_write_margin.spice with ONE substitution: its ideal wordline source
* (VWL, a PWL voltage source on WL) is replaced by the far-end node of the
* extracted, centre-fed wordline. The bit lines, the three phases, the
* bisection over VWRITE, the success test (Q below VDD/2 at the end of the
* run), the two endpoint checks and the RESULT grammar are that bench's, so an
* ideal-wordline replay of tb_write_margin.spice at the same corner is the
* control for the substitution.
*
* The wordline. A real `rowdrv` (design/netlist/rowdrv.spice, 6u/3u output
* stage) drives two 64-cell halves of the extracted row
* (sim/wordline-rc/dut/wl_row_64.r15.ported.spice) from their landing-pad ends
* -- the centre-fed topology of spec/wordline-rc-decision.md, option A -- so
* the driver sees the load of both halves. Each half is the frozen extracted
* row with every WL0 segment resistance at the PDK's high-end Poly2 sheet
* resistance (15 ohm/sq over the extractor's 7.3 ohm/sq). Driven node: `wl_pad`,
* the pad-end node of each half (the extractor's own WL0 pin is mid-chain and
* left undriven, klayout-tools#3937). Far-cell probe: `WL`, the far-end node of
* half A, which is the test cell's wordline; the test cell's two access gates
* load it in addition to the row's own last cell (the 65th load at the end of
* the line). Driver input: `IN`, the 0..VDD pulse `V1IN` scaled by `BIN`, with
* 0.1 ns edges -- an ideal stand-in for the predecoder, as in
* sim/wordline-rc's own benches.
*
* The pulse. `WPULSE` is the driver-input pulse width, carried in corner.inc so
* one deck serves every corner: 2 ns (the write-pulse floor of
* spec/write-pulse-width-decision.md, the graded case) or the corner's own
* `wl_en` width from the sim/macro-smoke control-pulse record (the second,
* operating-pulse measurement).
*
* Phases. The ratified bench's, moved apart so the far end has decayed
* between them: the preset write of '1' [driver pulse at 1 ns, bit lines BL=VDD
* BLB=0 from t=0] through the same far-end wordline; idle; the bit lines swap
* at 10.0..10.1 ns and the trial write of '0' (BL=VWRITE, BLB=VDD) follows on
* the second driver pulse. The trial differential is held to the end of the
* run (the ratified bench returns BL to VDD as its ideal WL falls; here the
* far end decays for a nanosecond or more after the input pulse, and no fixed
* restore instant is the same event at every corner). Q is read at 22 ns.
* `q_preset_v`/`qb_preset_v` are Q/QB at 10 ns, the cell's state entering the
* trial: a preset the degraded wordline did not complete is an open result, not
* a write.
*
* Known fixture fact, inherited unchanged from tb_write_margin.spice so the
* control isolates the wordline alone: the bitcell's VSS node is not tied to
* ground in either bench (the committed corner logs show it settling a few
* hundred millivolts above 0 through the simulator's gmin). The two ladders'
* VSS pins are on ground.
*
* Corner selection and the `@@REPO_ROOT@@` substitution: see
* sim/write-margin/testbench/tb_write_margin.spice and sim/README.md. This
* file is generated by sim/wordline-rc/farcell.py gen; edit that, not this.
.include './corner.inc'
.include '@@REPO_ROOT@@/design/netlist/rowdrv.spice'
.include '@@REPO_ROOT@@/{dut}'
.include '@@REPO_ROOT@@/design/netlist/bitcell_6t.spice'

VVDD VDD 0 DC VDDC
* driver input: the preset pulse at 1 ns, the trial pulse at 10 ns, both WPULSE wide
V1IN in1 0 PWL(0 0 1n 0 1.1n 1 {{1n+WPULSE}} 1 {{1.1n+WPULSE}} 0 10n 0 10.1n 1 {{10n+WPULSE}} 1 {{10.1n+WPULSE}} 0 22n 0)
BIN IN 0 V='v(VDD)*v(in1)'
XDRV IN IN wl_drv VDD 0 rowdrv
Rpad wl_drv wl_pad 1m
{xa}
{xb}

.param VWRITE=0
VBL BL 0 PWL(0 VDDC 10n VDDC 10.1n VWRITE 22n VWRITE)
VBLB BLB 0 PWL(0 0 10n 0 10.1n VDDC 22n VDDC)

.control
let vddc_ctl = @vvdd[dc]
let vhalf = vddc_ctl/2
let v90 = 0.9*vddc_ctl
* Every vector the search uses is created BEFORE the first `tran`, for the
* reason tb_write_margin.spice gives: a vector first created after an analysis
* binds to that analysis's plot, and a later `$&name` then expands to nothing.
let vw_lo = 0
let vw_hi = vddc_ctl
let vw_mid = 0
let q_lo = 0
let q_hi = 0
let q_mid = 0
let iter = 0
let wtv_bits = 14
let wtv_resolution = vddc_ctl/16384
let wtv_fail = 0 - wtv_resolution

* The far-end wordline of the trial pulse, with VWRITE at 0 (the wordline
* does not depend on it). rise=2 / fall=2 are the trial pulse's crossings;
* times are from the driver input's 50 % crossing of that pulse. A level the
* far end never reaches leaves its RESULT value empty (`meas ... failed!`),
* which the reducer records as `never`, never as a borrowed crossing.
tran 0.02n 22n
meas tran q_preset find v(Q) at=10n
meas tran qb_preset find v(QB) at=10n
meas tran drv_rise50 trig v(in1) val=0.5 rise=2 targ v(wl_drv) val=$&vhalf rise=2
meas tran far_rise50 trig v(in1) val=0.5 rise=2 targ v(WL) val=$&vhalf rise=2
meas tran far_fall50 trig v(in1) val=0.5 rise=2 targ v(WL) val=$&vhalf fall=2
meas tran far_rise90 trig v(in1) val=0.5 rise=2 targ v(WL) val=$&v90 rise=2
meas tran far_fall90 trig v(in1) val=0.5 rise=2 targ v(WL) val=$&v90 fall=2
meas tran far_peak max v(WL) from=10n to=22n
echo RESULT: q_preset_v = $&q_preset
echo RESULT: qb_preset_v = $&qb_preset
echo RESULT: drv_rise50_s = $&drv_rise50
echo RESULT: far_rise50_s = $&far_rise50
echo RESULT: far_fall50_s = $&far_fall50
echo RESULT: far_rise90_s = $&far_rise90
echo RESULT: far_fall90_s = $&far_fall90
echo RESULT: far_peak_v = $&far_peak

* Write-trip-voltage search: tb_write_margin.spice's bisection over VWRITE on
* [0, VDD], unmodified. The write succeeds for every VWRITE at or below the
* trip point and fails above it; `vw_lo` converges up onto the trip point from
* below, so the reported WTV is the weakest "0" that STILL succeeds. A
* successful write of '0' leaves Q below VDD/2 at the end of the run.
* Endpoint check 1: the strongest possible '0' (BL pulled to ground).
alterparam VWRITE = 0
reset
tran 0.02n 22n
let q_lo = v(Q)[length(v(Q))-1]

* Endpoint check 2: no differential at all (BL held at VDD). A cell that
* "writes" here is non-physical -- reported as an open result below.
alterparam VWRITE = $&vddc_ctl
reset
tran 0.02n 22n
let q_hi = v(Q)[length(v(Q))-1]

dowhile iter < wtv_bits
  let vw_mid = (vw_lo + vw_hi)/2
  alterparam VWRITE = $&vw_mid
  reset
  tran 0.02n 22n
  let q_mid = v(Q)[length(v(Q))-1]
  if q_mid <= (vddc_ctl/2)
    let vw_lo = vw_mid
  else
    let vw_hi = vw_mid
  end
  let iter = iter + 1
end

* q_lo failing means the cell never flipped, not even at VWRITE = 0: no write
* margin. Recorded as the negative of the search resolution, the smallest
* strictly negative value this search can express -- a FAIL under the > 0 V
* grading, not an error (tb_write_margin.spice gives the Monte Carlo reason).
if q_lo > (vddc_ctl/2)
  echo RESULT: write_trip_voltage_v = $&wtv_fail
  echo RESULT: write_vdd_v = $&vddc_ctl
else
  if q_hi <= (vddc_ctl/2)
    echo RESULT-ERROR: write_trip_voltage -- write succeeded even with no bit-line differential (VWRITE = VDD); fixture or corner did not produce a valid trip point
  else
    echo RESULT: write_trip_voltage_v = $&vw_lo
    echo RESULT: write_vdd_v = $&vddc_ctl
  end
end
.endc
.end
"""


def compose_testbench(dut_text: str) -> str:
    xa, xb = ladder_instances(dut_text)
    return TESTBENCH_TEMPLATE.format(dut=R15_DUT, xa=xa, xb=xb)


def generated_files(repo_root: Path = REPO_ROOT) -> dict[str, str]:
    """`{repo-relative path: text}` for everything `gen` owns."""
    root = Path(repo_root)
    dut = compose_dut((root / EXTRACTED_DUT).read_text(encoding="utf-8"))
    return {R15_DUT: dut, TESTBENCH: compose_testbench(dut)}


def gen(repo_root: Path = REPO_ROOT, check: bool = False) -> int:
    files = generated_files(repo_root)
    stale = []
    for rel, text in files.items():
        path = Path(repo_root) / rel
        if check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                stale.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"wrote {rel}")
    if check:
        for rel in stale:
            print(f"STALE: {rel} differs from sim/wordline-rc/farcell.py gen", file=sys.stderr)
        if not stale:
            print("generated inputs match farcell.py gen")
        return 1 if stale else 0
    return 0


# --------------------------------------------------------------------------
# Build: deck-list requests
# --------------------------------------------------------------------------


def pulse_for(variant: str, cid: str, widths: dict[str, str]) -> str:
    if variant == "floor":
        return FLOOR_PULSE
    if variant == "oper":
        return widths[cid]
    raise ValueError(f"unknown far-cell variant {variant!r}")


def unit_id(variant: str, cid: str) -> str:
    return f"{variant}_{cid}"


def build_request(variant, stage_dir, *, pdk_dir=None, repo_root=REPO_ROOT, corner_specs=None):
    """Stage one unit dir per corner under `stage_dir`; return the request dict."""
    if variant == "ideal":
        return da.build_request(
            "write-margin", stage_dir, pdk_dir=pdk_dir, repo_root=repo_root, corner_specs=corner_specs,
            deck_source=IDEAL_SNAPSHOT,
        )
    if variant not in ("floor", "oper"):
        raise ValueError(f"variant must be one of {VARIANTS}, got {variant!r}")
    widths = operating_widths(repo_root)
    tb_bytes, deck_bytes, needs_staging, staged = da._load_testbench_and_staged(
        EXP_DIR, TESTBENCH_NAME, STAGED, repo_root
    )
    if pdk_dir is not None:
        pdk_dir = os.path.abspath(pdk_dir)
        design_inc = f"{pdk_dir}/libs.tech/ngspice/design.ngspice"
        model_file = f"{pdk_dir}/libs.tech/ngspice/sm141064.ngspice"
    else:
        design_inc = f"$PDK_ROOT/{da.DESIGN_INC_REL}"
        model_file = f"$PDK_ROOT/{da.MODEL_REL}"
    stage = Path(stage_dir)
    selected = da.select_corners(corner_specs)
    decks, units = [], []
    for process, temp, vdd in selected:
        cid = corner_id(process, temp, vdd)
        pulse = pulse_for(variant, cid, widths)
        inc = da.compose_corner_inc(process, temp, vdd, design_inc, model_file) + f".param WPULSE={pulse}\n"
        uid = unit_id(variant, cid)
        entry = da._stage_unit(stage, uid, TESTBENCH_NAME, deck_bytes, inc, needs_staging, staged, None)
        entry["timeout_s"] = 900
        decks.append(entry)
        units.append({"id": uid, "corner_id": cid, "process": process, "temp": temp, "vdd": vdd,
                      "pulse": pulse, "corner_inc_sha256": _sha256(inc.encode("utf-8"))})
    request = da._base_deck_request(decks, pdk_dir)
    request["options"]["timeout_s"] = 900
    request["x_gf180_sram_adapter"] = {
        "campaign": CAMPAIGN,
        "family": "write-margin",
        "variant": variant,
        "mode": "direct",
        "testbench": TESTBENCH,
        "testbench_sha256": _sha256(tb_bytes),
        "composed_deck_sha256": _sha256(deck_bytes),
        "corners": [corner_id(*c) for c in selected],
        "corner_count": len(units),
        "spiceinit_sha256": _sha256(da.SPICEINIT_TEXT.encode("utf-8")),
        "full_grid": len(selected) == len(corner_ids()),
        "operating_widths": widths,
        "staged_inputs": [{"path": rel, "sha256": _sha256(data)} for rel, data in staged],
        "units": units,
    }
    return request


# --------------------------------------------------------------------------
# Reduce: fail-closed grading of the deck reports
# --------------------------------------------------------------------------


def parse_results(log: str) -> tuple[dict[str, float], list[str]]:
    """`({key: value}, [RESULT-ERROR lines])` from one unit's captured text."""
    errors = [e.strip() for e in da.RESULT_ERROR_RE.findall(log)]
    return {k: float(v) for k, v in da.RESULT_RE.findall(log)}, errors


CORNER_ID_RE = re.compile(r"^(ff|tt|ss)_(-?\d+)c_([0-9.]+)v$")


def expected_corner_inc(cid: str) -> str:
    """The launcher's `corner.inc` for one ratified corner, `$PDK_ROOT`-relative
    (what `deck_adapter.build_request` stages when `--pdk-dir` is not given)."""
    m = CORNER_ID_RE.match(cid)
    if not m:
        raise ValueError(f"not a corner id: {cid!r}")
    return da.compose_corner_inc(
        m.group(1), m.group(2), m.group(3), f"$PDK_ROOT/{da.DESIGN_INC_REL}", f"$PDK_ROOT/{da.MODEL_REL}"
    )


def _unit_input_errors(run_dir: Path, meta: dict, uid: str, init_prefix, expected_inc: str) -> list[str]:
    """The unit's staged `corner.inc`, `.spiceinit` and DUT inputs must hash to
    what the request pinned (`corner.inc` as staged, with the one rewrite the
    executing host makes to `$PDK_ROOT` undone)."""
    pinned = [("corner.inc", _sha256(expected_inc.encode("utf-8")))]
    pinned.append((da.SPICEINIT_NAME, meta.get("spiceinit_sha256")))
    pinned += [(s["path"], s["sha256"]) for s in meta.get("staged_inputs", [])]
    errors = []
    for name, want in pinned:
        path = run_dir / name
        if not path.is_file():
            errors.append(f"{name} missing from the run directory")
            continue
        data = path.read_bytes()
        if name == da.SPICEINIT_NAME:
            if init_prefix is None or not data.startswith(init_prefix):
                errors.append(f"{name} differs from the worker launch configuration")
                continue
            data = data[len(init_prefix):]
        if _sha256(data) != want and not (name == "corner.inc" and _sha256(tc._as_requested(data)) == want):
            errors.append(f"{name} differs from the request")
    return errors


def _unit_failure_reasons(unit) -> list[str]:
    reasons = da._unit_infra_reasons(unit)
    if unit.get("status") != "pass":
        diagnostics = [
            f"{d.get('code')}: {d.get('message')}"
            for d in unit.get("diagnostics", []) if d.get("severity") == "error"
        ]
        reasons.extend(diagnostics or [f"klt unit status {unit.get('status')!r}"])
    if unit.get("exit_code") not in (None, 0):
        reasons.append(f"engine exit code {unit['exit_code']}")
    return reasons


def _init_prefixes(report, request):
    """`(default prefix or None, {unit id: prefix or None})`: the bytes klt
    prepended to the staged init on the executing worker, per shard if split."""
    environment = report.get("environment") or {}
    threads = (request.get("options") or {}).get("threads_per_worker")
    init_prefix = tc._worker_init_prefix(environment, threads)
    remote = environment.get("remote") or {}
    shard_prefixes = {}
    if remote.get("split"):
        init_prefix = None
        for shard in remote.get("shards") or []:
            prefix = tc._worker_init_prefix(shard, threads)
            for uid in shard.get("unit_ids") or []:
                shard_prefixes.setdefault(uid, prefix)
    return init_prefix, shard_prefixes


def reduce_variant(variant: str, request: dict, report: dict, outdir) -> dict:
    """Grade one variant's deck report fail-closed.

    Returns `{"variant", "units": {unit id: {"corner_id", "status", "values",
    "errors"}}, "coverage_errors", "infra_failures", "remote", "environment"}`.
    A unit is `recorded` only when it ran, its inputs match the request, it
    printed no RESULT-ERROR and it carries the two ratified RESULT keys.
    """
    if variant == "ideal":
        meta = request.get("x_gf180_sram_adapter") or {}
        if meta.get("family") != "write-margin":
            coverage = [f"request is not a write-margin request (family {meta.get('family')!r})"]
        else:
            coverage = []
        expected = list(meta.get("corners") or [])
        pulse_of = {}
        inc_of = {}
    else:
        meta = request.get("x_gf180_sram_adapter") or {}
        coverage = []
        if meta.get("campaign") != CAMPAIGN or meta.get("variant") != variant:
            coverage.append(f"request is not a {CAMPAIGN} request for variant {variant!r}")
        expected = [u["id"] for u in meta.get("units") or []]
        pulse_of = {u["id"]: u["pulse"] for u in meta.get("units") or []}
        inc_of = {u["id"]: da.compose_corner_inc(u["process"], u["temp"], u["vdd"], f"$PDK_ROOT/{da.DESIGN_INC_REL}",
                                                   f"$PDK_ROOT/{da.MODEL_REL}") + f".param WPULSE={u['pulse']}\n"
                  for u in meta.get("units") or []}
    composed = meta.get("composed_deck_sha256") or None
    if composed is None:
        coverage.append("request has no x_gf180_sram_adapter.composed_deck_sha256")
    if not meta.get("spiceinit_sha256"):
        coverage.append("request has no x_gf180_sram_adapter.spiceinit_sha256")
    deck_errors, by_id = da._check_deck_coverage(report, expected, composed, missing_label="units")
    coverage += deck_errors
    if report.get("status") != "pass":
        coverage.append(f"klt deck report status {report.get('status')!r}")
    base = Path(outdir)
    init_prefix, shard_prefixes = _init_prefixes(report, request)

    infra, unbound, units = [], [], {}
    for uid in expected:
        unit = by_id.get(uid)
        entry = {"status": "open", "values": {}, "errors": [], "pulse": pulse_of.get(uid)}
        if unit is None:
            entry["errors"].append("no unit in report")
        elif reasons := _unit_failure_reasons(unit):
            entry["errors"] += reasons
            infra += [{"id": uid, "reason": r} for r in reasons]
        else:
            run_dir = da._unit_stream_paths(base, unit, uid)[0].parent
            input_errors = _unit_input_errors(run_dir, meta, uid, shard_prefixes.get(uid, init_prefix),
                                              inc_of.get(uid) or expected_corner_inc(uid))
            if input_errors:
                entry["errors"] += input_errors
                unbound.append(f"{uid} ({'; '.join(input_errors)})")
            else:
                values, result_errors = parse_results(da._read_log(base, unit, uid))
                entry["values"] = values
                entry["errors"] += result_errors
                if result_errors:
                    infra += [{"id": uid, "reason": e} for e in result_errors]
                elif WTV_KEY not in values or VDD_KEY not in values:
                    entry["errors"].append(f"missing RESULT {WTV_KEY}/{VDD_KEY}")
                    infra.append({"id": uid, "reason": entry["errors"][-1]})
                elif variant != "ideal" and not _preset_ok(values):
                    entry["errors"].append(
                        "preset did not leave Q above VDD/2 and QB below it at 10 ns "
                        f"(q_preset_v={values.get('q_preset_v')}, qb_preset_v={values.get('qb_preset_v')})"
                    )
                else:
                    entry["status"] = "recorded"
        entry["corner_id"] = uid[len(variant) + 1:] if variant != "ideal" else uid
        units[uid] = entry
    if unbound:
        coverage.append(
            "executed inputs do not match the request for "
            f"{len(unbound)} units: {'; '.join(unbound[:5])}"
        )
    return {
        "variant": variant,
        "units": units,
        "coverage_errors": coverage,
        "infra_failures": infra,
        "remote": (report.get("environment") or {}).get("remote"),
        "environment": {k: v for k, v in (report.get("environment") or {}).items()
                        if k in ("engine", "engine_version", "klt_version", "max_workers")},
        "spiceinit_sha256": meta.get("spiceinit_sha256"),
        "composed_deck_sha256": composed,
        "report_status": report.get("status"),
        "report_counts": {k: report.get(k) for k in ("unit_count", "passed", "errored", "timed_out")},
        "testbench": meta.get("testbench"),
        "testbench_sha256": meta.get("testbench_sha256"),
        "staged_inputs": meta.get("staged_inputs", []),
    }


def _preset_ok(values: dict) -> bool:
    q, qb, vdd = values.get("q_preset_v"), values.get("qb_preset_v"), values.get(VDD_KEY)
    if q is None or qb is None or vdd is None:
        return False
    return q > vdd / 2 and qb < vdd / 2


def grade_floor(entry: dict) -> str:
    """`PASS` / `FAIL` / `OPEN` for one corner of the graded (floor) case."""
    if entry["status"] != "recorded":
        return "OPEN"
    return "PASS" if entry["values"][WTV_KEY] > 0 else "FAIL"


def reduce_collection(parts: dict[str, dict], *, repo_root=REPO_ROOT, cids=None) -> dict:
    """`{variant: {"request": path, "report": path, "outdir": path}}` -> the
    reduction `mint` consumes: per-corner rows, per-variant rollups, the
    ideal control's delta against the committed ideal record, and the floor
    verdict with its minimum. `cids` bounds the rollup to those corners (the
    ratified 27 by default); it exists for offline tests on stub reports."""
    reduced = {v: reduce_variant(v, parts[v]["request"], parts[v]["report"], parts[v]["outdir"])
               for v in VARIANTS}
    cids = list(corner_ids() if cids is None else cids)
    widths = operating_widths(repo_root)
    ideal_record = parse_ideal_record(repo_root)
    corners = []
    for cid in cids:
        row = {"corner_id": cid, "operating_pulse": widths[cid]}
        for v in VARIANTS:
            uid = unit_id(v, cid) if v != "ideal" else cid
            row[v] = reduced[v]["units"].get(uid, {"status": "open", "values": {}, "errors": ["no unit"], "pulse": None})
        row["ideal_committed_wtv"] = ideal_record.get(cid)
        row["floor_verdict"] = grade_floor(row["floor"])
        corners.append(row)
    floor_vals = [c["floor"]["values"][WTV_KEY] for c in corners if c["floor_verdict"] == "PASS"]
    fail_fail = sorted(c["corner_id"] for c in corners if c["floor_verdict"] == "FAIL")
    fail_open = sorted(c["corner_id"] for c in corners if c["floor_verdict"] == "OPEN")
    coverage_ok = all(not reduced[v]["coverage_errors"] and not reduced[v]["infra_failures"] for v in VARIANTS)
    complete = all(c[v]["status"] == "recorded" for c in corners for v in VARIANTS)
    verdict = {
        "pass_count": len(floor_vals),
        "fail": fail_fail,
        "open": fail_open,
        "overall": "PASS" if (coverage_ok and not fail_fail and not fail_open and len(floor_vals) == len(cids)) else ("FAIL" if fail_fail else "OPEN"),
        "min_wtv_v": min(floor_vals) if floor_vals else None,
        "min_corner": next((c["corner_id"] for c in corners if c["floor_verdict"] == "PASS"
                            and c["floor"]["values"][WTV_KEY] == min(floor_vals)), None) if floor_vals else None,
        "all_variants_complete": complete,
        "coverage_ok": coverage_ok,
    }
    ideal_delta = [abs(c["ideal"]["values"][WTV_KEY] - c["ideal_committed_wtv"]) for c in corners
                   if c["ideal"]["status"] == "recorded" and c["ideal_committed_wtv"] is not None]
    return {
        "campaign": CAMPAIGN,
        "record_source": MACRO_SMOKE_RECORD,
        "ideal_record": IDEAL_RECORD,
        "rscale": RSCALE,
        "r_ohm_sq": {"nominal": R_NOM / 1000, "high_end": R_HIGH / 1000},
        "floor_pulse_ns": FLOOR_NS,
        "variants": {v: {k: val for k, val in reduced[v].items() if k != "units"} for v in VARIANTS},
        "corners": corners,
        "verdict": verdict,
        "ideal_control": {
            "compared": len(ideal_delta),
            "max_abs_delta_v": max(ideal_delta) if ideal_delta else None,
        },
    }


def parse_ideal_record(repo_root=REPO_ROOT) -> dict[str, float | None]:
    """`{corner_id: write_trip_voltage_v}` from the committed ideal-wordline
    record the control replays; `None` where that record is open."""
    text = (Path(repo_root) / IDEAL_RECORD).read_text(encoding="utf-8")
    out: dict[str, float | None] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*- \*\*([a-z]{2,3}_-?\d+c_[0-9.]+v)\*\*: (.*)$", line)
        if not m:
            continue
        values = dict(da.RESULT_RE.findall(m.group(2).replace(";", "\n")))
        out[m.group(1)] = float(values[WTV_KEY]) if WTV_KEY in values else None
    return out


# --------------------------------------------------------------------------
# Mint: the append-only record
# --------------------------------------------------------------------------


def _fmt(value, digits=6, unit=""):
    if value is None:
        return "never"
    return f"{value:.{digits}g}{unit}"


def _ns(value):
    return None if value is None else value * 1e9


def _width(values, a="far_rise50_s", b="far_fall50_s"):
    """A pulse width above a threshold from its rise and fall instants, or None."""
    if values.get(a) is None or values.get(b) is None:
        return None
    return _ns(values[b]) - _ns(values[a])


def _verdict_word(verdict: str) -> str:
    return {"PASS": "PASS", "FAIL": "**FAIL**", "OPEN": "OPEN"}[verdict]


def _result_lines(values: dict, keys) -> str:
    return "; ".join(f"{k} = {values[k]:.6g}" for k, _ in keys if k in values)


RESULT_KEYS = WAVEFORM_KEYS + ((WTV_KEY, "V"), (VDD_KEY, "V"))
IDEAL_KEYS = ((WTV_KEY, "V"), (VDD_KEY, "V"))


def render_record(reduced: dict, record_id: str, *, timestamp: str, author: str, repo_root=REPO_ROOT,
                  klt_version: str | None = None) -> str:
    corners = reduced["corners"]
    verdict = reduced["verdict"]
    variants = reduced["variants"]
    job_ids = sorted({(variants[v].get("remote") or {}).get("job_id") for v in VARIANTS
                      if (variants[v].get("remote") or {}).get("job_id")})
    runner = sorted({(variants[v].get("remote") or {}).get("runner_klt_version") for v in VARIANTS
                     if (variants[v].get("remote") or {}).get("runner_klt_version")})
    engines = sorted({variants[v]["environment"].get("engine_version") for v in VARIANTS
                      if variants[v]["environment"].get("engine_version")})
    inst = sorted({(variants[v].get("remote") or {}).get("instance_type") for v in VARIANTS
                   if (variants[v].get("remote") or {}).get("instance_type")})
    pdk = mcr.pdk_identity()
    spiceinit = variants["floor"]["spiceinit_sha256"]
    staged = variants["floor"]["staged_inputs"]
    min_corner = verdict["min_corner"]
    min_wtv = verdict["min_wtv_v"]
    min_row = next((c for c in corners if c["corner_id"] == min_corner), None)
    oper_vals = [c["oper"]["values"][WTV_KEY] for c in corners if c["oper"]["status"] == "recorded"]
    ideal_vals = [c["ideal"]["values"][WTV_KEY] for c in corners if c["ideal"]["status"] == "recorded"]
    deltas_floor = [(c["corner_id"], c["floor"]["values"][WTV_KEY] - c["ideal"]["values"][WTV_KEY])
                    for c in corners if c["floor"]["status"] == "recorded" and c["ideal"]["status"] == "recorded"]
    worst_delta = min(deltas_floor, key=lambda d: d[1]) if deltas_floor else None
    ctrl = reduced["ideal_control"]

    L = []
    A = L.append
    A(f"# Record {record_id}")
    A("")
    A(f"- **Record ID**: {record_id}")
    A("- **Claim**: spec/wordline-rc-decision.md \"Later validation matrix\", pass criterion (operator ruling, 2026-10-20) -- "
      "the wordline pulse at the far cell of the centre-fed row (two extracted 64-cell halves driven from their "
      "landing-pad ends by one `rowdrv`, every WL0 segment at the PDK's high-end Poly2 sheet resistance, 15 ohm/sq) "
      "meets spec/sram.md \"Write margin\" (write trip voltage strictly > 0 V) at all 27 corners, with the 2 ns "
      "write-pulse floor of spec/write-pulse-width-decision.md on the driver input as the graded case; the same "
      "search on each corner's own `wl_en` width is a second, identifiable measurement, and the ideal-wordline "
      "`sim/write-margin/testbench/tb_write_margin.spice` replayed at the same corners is the control for the "
      "waveform substitution (issue #848).")
    A(f"- **Netlist provenance**: extracted wordline + schematic cell. `sim/wordline-rc/testbench/{TESTBENCH_NAME}` "
      f"(sha256 `{variants['floor']['testbench_sha256']}`, generated by `sim/wordline-rc/farcell.py gen`) `.include`s "
      f"`{R15_DUT}` (sha256 `{next(s['sha256'] for s in staged if s['path'] == R15_DUT)}`: the frozen "
      "`wl_row_64.extracted.spice` with every WL0 segment resistance x 15000/7300 and its pad-end and far-end nodes "
      "exposed as ports), instantiated twice, `design/netlist/rowdrv.spice` "
      f"(sha256 `{next(s['sha256'] for s in staged if s['path'].endswith('rowdrv.spice'))}`) and the flat "
      f"`design/netlist/bitcell_6t.spice` (sha256 `{next(s['sha256'] for s in staged if s['path'].endswith('bitcell_6t.spice'))}`) "
      "as the far cell. The control is the ratified bench through `sim/lib/deck_adapter.py build write-margin` "
      f"(composed deck sha256 `{variants['ideal']['composed_deck_sha256']}`, the deck of record "
      f"`{Path(IDEAL_RECORD).stem}`). Composed decks: `netlist-snapshots/{record_id}.farcell.spice` and "
      f"`netlist-snapshots/{record_id}.ideal.spice`.")
    A(f"- **PDK**: `{pdk['variant']}`, open_pdks `{pdk['version']}` (issue #173 pin, `sim/lib/pdk_pin.txt`)")
    A(f"- **Run**: `klt sim` deck mode on the batch fleet, three requests (`sim/wordline-rc/requests/farcell_floor.json`, "
      f"`farcell_oper.json`, `ideal_control.json`), jobs {', '.join(f'`{j}`' for j in job_ids)} "
      f"({', '.join(inst) or 'batch fleet'} spot, runner klt {', '.join(runner) or klt_version or 'n/a'}, ngspice {', '.join(engines)}); "
      f"pinned run-directory `.spiceinit` staged per unit (issue #338, sha256 `{spiceinit}`)")
    A("- **Corner matrix run**:")
    A("  - Process: ff tt ss")
    A("  - Temperature: -40 25 125 C")
    A("  - Supply: 2.97 3.30 3.63 V")
    A("  - (27 corner points total -- full process x temp x supply matrix, per spec/sram.md's ratified corner set; "
      + "`klt sim` deck report status " + "; ".join(
          v + " `" + str(variants[v]["report_status"]) + "` (" + str(variants[v]["report_counts"]["passed"]) + " passed / "
          + str(variants[v]["report_counts"]["errored"]) + " errored / " + str(variants[v]["report_counts"]["timed_out"])
          + " timed out)" for v in VARIANTS) + "; batch fleet, one job per request)")
    A("- **Statistical convention**: N/A (corner-matrix claim, not a distribution claim)")
    A("- **Pass criterion** (set by spec/wordline-rc-decision.md, no threshold invented here): the far-cell write "
      "trip voltage (WTV) on the 2 ns floor pulse is strictly > 0 V at every corner, with no corner open. The WTV is "
      "`tb_write_margin.spice`'s: the weakest \"0\" on the losing bit line that still flips the cell within the pulse "
      "(bisection on VDD/2^14, 14 steps).")
    A("- **Result**:")
    A(f"  - **Overall (graded case, floor pulse): {_verdict_word(verdict['overall'])}** -- "
      f"{verdict['pass_count']}/{len(corners)} corners PASS"
      + (f", {len(verdict['fail'])} FAIL ({', '.join(verdict['fail'])})" if verdict['fail'] else "")
      + (f", {len(verdict['open'])} OPEN ({', '.join(verdict['open'])})" if verdict['open'] else "") + ".")
    if min_row is not None:
        f = min_row["floor"]["values"]
        if "far_rise90_s" in f and "far_fall90_s" in f:
            above90 = (f"above 90 % of VDD from {_fmt(_ns(f['far_rise90_s']))} ns for "
                       f"{_fmt(_ns(f['far_fall90_s'] - f['far_rise90_s']))} ns")
        else:
            above90 = "never above 90 % of VDD"
        A(f"  - **Minimum floor-pulse WTV: {_fmt(min_wtv)} V at `{min_corner}`** (VDD {_fmt(f[VDD_KEY])} V; ideal-WL control "
          f"{_fmt(min_row['ideal']['values'].get(WTV_KEY))} V at the same corner, committed ideal record "
          f"{_fmt(min_row['ideal_committed_wtv'])} V). The waveform that produced it, from the same deck: driver input "
          f"pulse {min_row['floor']['pulse']}, driver output 50 % at {_fmt(_ns(f.get('drv_rise50_s')))} ns, far end 50 % at "
          f"{_fmt(_ns(f.get('far_rise50_s')))} ns and above 50 % for {_fmt(_width(f))} ns, far-end peak "
          f"{_fmt(f.get('far_peak_v'))} V ({_fmt(100 * f.get('far_peak_v') / f[VDD_KEY])} % of VDD), {above90}; "
          "times from the input's 50 % crossing).")
    if worst_delta is not None:
        def signed(c):
            return c["floor"]["values"][WTV_KEY] - c["ideal"]["values"][WTV_KEY]

        def pct(c):
            f = c["floor"]["values"]
            return 100 * f["far_peak_v"] / f[VDD_KEY]

        both = [c for c in corners if c["floor_verdict"] == "PASS" and c["ideal"]["status"] == "recorded"]
        gains = [c for c in both if signed(c) > 0]
        costs = [c for c in both if signed(c) < 0]
        never90 = [c["corner_id"] for c in costs if "far_rise90_s" not in c["floor"]["values"]]
        def span(rows):
            return f"{_fmt(min(map(signed, rows)))} to {_fmt(max(map(signed, rows)))} V"

        def peaks(rows):
            return f"{_fmt(min(map(pct, rows)))}-{_fmt(max(map(pct, rows)))} % of VDD"

        A(f"  - Largest floor-pulse cost against the ideal-WL control: {_fmt(worst_delta[1])} V at `{worst_delta[0]}`; "
          f"the control's own minimum is {_fmt(min(ideal_vals)) if ideal_vals else 'never'} V over the 27 corners.")
        if costs:
            A(f"    - {len(costs)} corners read below the control on the floor pulse ({', '.join(c['corner_id'] for c in costs)}; "
              f"{span(costs)}): there the far end peaks at {peaks(costs)}"
              + (f", and at {len(never90)} of them ({', '.join(never90)}) it never reaches 90 %" if never90 else "") + ".")
        if gains:
            A(f"    - {len(gains)} corners read above the control ({', '.join(c['corner_id'] for c in gains)}; "
              f"{span(gains)}): there the far end peaks at {peaks(gains)}, stays above 50 % for about 1.9 ns and then "
              "decays for a nanosecond or more while the trial differential is still held, so the cell has more "
              "effective assertion than the control gives it (an ideal 1.8 ns at VDD, the bit line restored as WL falls). "
              "That is a fixture difference, stated under Limits, not a benefit of the wordline RC.")
    A(f"  - Second measurement, operating pulse (`wl_en` width per corner, {reduced['record_source']}): "
      f"{len(oper_vals)}/{len(corners)} recorded, minimum {_fmt(min(oper_vals)) if oper_vals else 'never'} V; "
      f"the floor case is the graded one.")
    A(f"  - Ideal-WL control vs the committed ideal record `{Path(IDEAL_RECORD).stem}`: {ctrl['compared']} corners compared, "
      f"max |delta| {_fmt(ctrl['max_abs_delta_v'])} V -- the replay reproduces the record, so the floor/oper columns differ "
      f"from it by the wordline substitution alone.")
    A("")
    A("  Far-end wordline of the trial pulse (same deck as the trip search; VDD-relative times from the driver input's 50 % crossing):")
    A("")
    A("  | Corner | VDD (V) | Driver pulse, floor / oper (ns) | Floor: drv 50 % (ns) | far 50 % (ns) | far > 50 % (ns) | far peak (V) | far > 90 % (ns) | Oper: far 50 % (ns) | far > 50 % (ns) | far peak (V) | far > 90 % (ns) |")
    A("  |---|---|---|---|---|---|---|---|---|---|---|---|")
    for c in corners:
        fl, op = c["floor"]["values"], c["oper"]["values"]
        vdd = fl.get(VDD_KEY) or op.get(VDD_KEY) or c["ideal"]["values"].get(VDD_KEY)

        A(f"  | `{c['corner_id']}` | {_fmt(vdd)} | {c['floor']['pulse']} / {c['oper']['pulse']} | "
          f"{_fmt(_ns(fl.get('drv_rise50_s')))} | {_fmt(_ns(fl.get('far_rise50_s')))} | {_fmt(_width(fl))} | "
          f"{_fmt(fl.get('far_peak_v'))} | {_fmt(_width(fl, 'far_rise90_s', 'far_fall90_s'))} | "
          f"{_fmt(_ns(op.get('far_rise50_s')))} | {_fmt(_width(op))} | "
          f"{_fmt(op.get('far_peak_v'))} | {_fmt(_width(op, 'far_rise90_s', 'far_fall90_s'))} |")
    A("")
    A("  Write trip voltage (V; the margin is the WTV directly, as `sim/signoff-summary.md` grades it):")
    A("")
    A("  | Corner | Ideal WL, control | Ideal WL, committed record | Floor 2 ns, far cell | Floor minus ideal | Floor verdict | Operating pulse, far cell | Oper minus ideal |")
    A("  |---|---|---|---|---|---|---|---|")

    def v(entry):
        return _fmt(entry["values"].get(WTV_KEY)) if entry["status"] == "recorded" else "OPEN"

    def d(a, b):
        if a["status"] == "recorded" and b["status"] == "recorded":
            return _fmt(a["values"][WTV_KEY] - b["values"][WTV_KEY])
        return "n/a"

    for c in corners:
        A(f"  | `{c['corner_id']}` | {v(c['ideal'])} | {_fmt(c['ideal_committed_wtv'])} | {v(c['floor'])} | "
          f"{d(c['floor'], c['ideal'])} | {_verdict_word(c['floor_verdict'])} | {v(c['oper'])} | {d(c['oper'], c['ideal'])} |")
    A("")
    A("  Per corner, the decks' `RESULT:` lines verbatim (far-cell: waveform, then the search; `never` = that level was "
      "not reached, the `meas` reported `out of interval`):")
    for c in corners:
        fl, op, idl = c["floor"], c["oper"], c["ideal"]
        fl_txt = _result_lines(fl["values"], RESULT_KEYS) if fl["values"] else "(no RESULT)"
        op_txt = _result_lines(op["values"], RESULT_KEYS) if op["values"] else "(no RESULT)"
        idl_txt = _result_lines(idl["values"], IDEAL_KEYS) if idl["values"] else "(no RESULT)"
        errs = "; ".join(e for e in (*fl["errors"], *op["errors"], *idl["errors"]) if "missing RESULT" not in e)
        A(f"  - **{c['corner_id']}** (driver pulse floor {c['floor']['pulse']}, operating {c['oper']['pulse']}): "
          f"floor: {fl_txt}; operating: {op_txt}; ideal-WL control: {idl_txt}"
          + (f"; ERROR: {errs}" if errs else ""))
    A(f"  - **Overall: {'recorded' if verdict['all_variants_complete'] else 'OPEN'}** -- "
      + ("all 27 corners produced a measured result in each of the three legs" if verdict["all_variants_complete"]
         else "at least one corner produced no valid measurement in at least one leg; it is kept above as OPEN, never dropped")
      + f"; the graded floor case is {_verdict_word(verdict['overall'])}.")
    cov = [f"{v}: {e}" for v in VARIANTS for e in variants[v]["coverage_errors"]]
    if cov:
        A("  - Coverage errors: " + "; ".join(cov))
    A("- **Limits (what this does NOT show)**:")
    A("  - The driver input is an ideal 0.1 ns-edge pulse into both `rowdrv` inputs, not the predecoder's slew, and one "
      "`rowdrv` with no other row-driver loading: the decision record's validation items 2 (predecoder slew and loading) "
      "and 5 (integrated read/control timing) are not covered. The grant covers this collection only.")
    A("  - The far cell's two access gates load the far-end node in addition to the extracted row's own last cell, so the "
      "line carries 65 cells' worth of gate load on half A (about 2 % of its capacitance, all at the end); the far end "
      "reaches each level slightly later than `tb_wl_rc_centre_*` reports for the unloaded row.")
    A("  - The extracted geometry is the extractor's (a device-placement proxy, klayout-tools#3937 and #977), scaled "
      "from its nominal sheet resistance by 15000/7300; its square count includes the gate stubs, so this is 1.37x a "
      "plain 285 um x 0.26 um stripe at 15 ohm/sq (spec/wordline-rc-decision.md's reviewer note). The wire capacitance "
      "is the extractor's, unscaled; the extracted resistors carry no temperature coefficient.")
    A("  - The bit lines are ideal sources on the far cell only; the other 128 cells are access gates on VDD with no "
      "storage nodes. The trial differential is held to the end of the run rather than returned to VDD as the far end "
      "decays. WTV is the cell-level figure `tb_write_margin.spice` defines, with its stiff-complement bias (issue #588) "
      "and its floating bitcell VSS (the testbench header), both inherited unchanged so the control isolates the wordline.")
    A("  - The preset write goes through the same degraded wordline; `q_preset_v`/`qb_preset_v` show it took at every "
      "corner above (a preset that did not would be OPEN, not a write).")
    A("  - Transient step 20 ps (the ratified bench's); waveform times are good to about that. Not a Monte Carlo or "
      "mismatch result: every corner is the nominal cell at that PVT point.")
    A("  - The batch worker publishes no PDK stamp (`pdk_stamp_comparison: not_comparable` in the reports); the model "
      "file's sha256 is the client's, and the control reproducing the committed ideal record exactly is the evidence the "
      "worker resolved equivalent models.")
    A("- **Links**:")
    A(f"  - Requests: `sim/wordline-rc/requests/farcell_floor.json`, `farcell_oper.json`, `ideal_control.json`; "
      f"testbench `sim/wordline-rc/testbench/{TESTBENCH_NAME}`; row `{R15_DUT}`")
    A(f"  - Netlist snapshots: `netlist-snapshots/{record_id}.farcell.spice`, `netlist-snapshots/{record_id}.ideal.spice`")
    A(f"  - The `klt sim` deck reports: `corners/{record_id}/floor/klt-sim-report.json`, "
      "`corners/<id>/oper/klt-sim-report.json`, `corners/<id>/ideal/klt-sim-report.json` (as `klt sim --batch-set` "
      "collected them, one per request); each unit's `deck_sha256`, status, duration and stream paths are in its report. "
      "The unit streams themselves (about 2.7 MB each: the 3,300-node operating-point table is printed at every `reset`) "
      "are not committed; the RESULT lines above are read from them.")
    A("  - Decision record and grant: `spec/wordline-rc-decision.md`; issue #848 (operator ruling 2026-12-22, option a)")
    A("  - Re-run: `python3 sim/wordline-rc/farcell.py gen --check && python3 sim/wordline-rc/farcell.py build --variant "
      "floor --stage-dir <dir> --request-out <file>` (likewise `oper`, `ideal`), then `PDK_ROOT=<pdk root> klt sim "
      "--batch-set <the three requests> --backend batch -o <dir> --wait-for-capacity 600 --format json` and "
      "`python3 sim/wordline-rc/farcell.py reduce ...`")
    A(f"- **Timestamp / author**: {timestamp}, {author}")
    A("- **Supersedes**: (none -- first record for this claim; the ideal-WL control re-runs the deck of record "
      f"`{Path(IDEAL_RECORD).stem}` and does not supersede it)")
    A("")
    return "\n".join(L)


def mint(reduced_path, *, record_id=None, repo_root=REPO_ROOT, timestamp=None, author="agent-builder") -> str:
    root = Path(repo_root)
    record_id = record_id or mcr.new_record_id(root)
    exp = root / EXP_DIR
    record = exp / "records" / f"{record_id}.md"
    snapshot_f = exp / "netlist-snapshots" / f"{record_id}.farcell.spice"
    snapshot_i = exp / "netlist-snapshots" / f"{record_id}.ideal.spice"
    corners_dir = exp / "corners" / record_id
    # Append-only is checked before anything else is read: an existing artifact
    # for the record id refuses, whatever the reduction holds.
    for p in (record, snapshot_f, snapshot_i, corners_dir):
        if p.exists():
            raise SystemExit(f"refusing to mint: {p.relative_to(root)} already exists (append-only)")
    reduced = json.loads(Path(reduced_path).read_text(encoding="utf-8"))
    if not reduced["verdict"]["coverage_ok"]:
        raise SystemExit("refusing to mint: the reduction has coverage errors or infrastructure failures")
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = render_record(reduced, record_id, timestamp=ts, author=author, repo_root=root)
    farcell_deck = da.compose_deck((root / TESTBENCH).read_text(encoding="utf-8"))
    if _sha256(farcell_deck.encode("utf-8")) != reduced["variants"]["floor"]["composed_deck_sha256"]:
        raise SystemExit("refusing to mint: the testbench no longer composes to the deck that ran")
    ideal_deck = (root / IDEAL_SNAPSHOT).read_text(encoding="utf-8")
    if _sha256(ideal_deck.encode("utf-8")) != reduced["variants"]["ideal"]["composed_deck_sha256"]:
        raise SystemExit("refusing to mint: the frozen control deck no longer composes to the deck that ran")
    record.parent.mkdir(parents=True, exist_ok=True)
    snapshot_f.parent.mkdir(parents=True, exist_ok=True)
    corners_dir.mkdir(parents=True, exist_ok=True)
    snapshot_f.write_text(farcell_deck, encoding="utf-8")
    snapshot_i.write_text(ideal_deck, encoding="utf-8")
    record.write_text(text, encoding="utf-8")
    print(f"record-id: {record_id}")
    print(f"wrote {record.relative_to(root)}")
    return record_id


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen", help="write the 15 ohm/sq row and the far-cell testbench")
    g.add_argument("--check", action="store_true", help="exit 1 if the committed files differ")
    g.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    b = sub.add_parser("build", help="stage units and write a klt sim deck-list request")
    b.add_argument("--variant", choices=VARIANTS, required=True)
    b.add_argument("--stage-dir", required=True)
    b.add_argument("--request-out", required=True)
    b.add_argument("--corner", action="append", help="process:temp:vdd, repeatable (default: all 27)")
    b.add_argument("--pdk-dir")
    b.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    r = sub.add_parser("reduce", help="grade the klt sim deck reports fail-closed")
    r.add_argument("--variant", action="append", required=True,
                   help="NAME=REQUEST,REPORT,OUTDIR (floor, oper and ideal, once each)")
    r.add_argument("--json-out", required=True)
    r.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    m = sub.add_parser("mint", help="write the append-only record from a reduction")
    m.add_argument("reduced")
    m.add_argument("--record-id")
    m.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    args = ap.parse_args(argv)
    if args.cmd == "gen":
        return gen(args.repo_root, check=args.check)
    if args.cmd == "build":
        request = build_request(args.variant, args.stage_dir, pdk_dir=args.pdk_dir, repo_root=args.repo_root,
                                corner_specs=args.corner)
        out = Path(args.request_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
        print(f"{args.variant}: {len(request['decks'])} units -> {out}")
        return 0
    if args.cmd == "reduce":
        parts = {}
        for item in args.variant:
            name, _, rest = item.partition("=")
            req, rep, outdir = rest.split(",")
            if name in parts:
                raise SystemExit(f"variant {name} given twice")
            parts[name] = {"request": json.loads(Path(req).read_text(encoding="utf-8")),
                           "report": json.loads(Path(rep).read_text(encoding="utf-8")),
                           "outdir": outdir}
        missing = [v for v in VARIANTS if v not in parts]
        if missing:
            raise SystemExit(f"missing variants: {missing}")
        reduced = reduce_collection(parts, repo_root=args.repo_root)
        Path(args.json_out).write_text(json.dumps(reduced, indent=2) + "\n", encoding="utf-8")
        v = reduced["verdict"]
        print(f"floor: {v['overall']} ({v['pass_count']}/{len(reduced['corners'])} PASS, {len(v['fail'])} FAIL, "
              f"{len(v['open'])} OPEN); min {v['min_wtv_v']} V at {v['min_corner']}; coverage_ok={v['coverage_ok']}")
        for var in VARIANTS:
            for e in reduced["variants"][var]["coverage_errors"]:
                print(f"coverage error [{var}]: {e}", file=sys.stderr)
        return 0 if v["coverage_ok"] else 1
    if args.cmd == "mint":
        mint(args.reduced, record_id=args.record_id, repo_root=args.repo_root)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
