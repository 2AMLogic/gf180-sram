"""Mint the three #1013 records from a campaign's reports (run from the worktree root).

usage: mkrecords.py <campaign-dir> [<followup-dir> ...]
"""
import collections
import datetime
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path.cwd()
sys.path[:0] = [str(ROOT / "sim/lib"), str(ROOT / "sim/macro-timing"), str(ROOT / "sim/macro-smoke")]
import timing as mt  # noqa: E402

dirs = [Path(a) for a in sys.argv[1:]]
LOAD = json.loads(mt.LOAD_JSON.read_text())
LOAD_SHA = hashlib.sha256(mt.LOAD_JSON.read_bytes()).hexdigest()
WIRE = LOAD["wire"]["deck_ff"]
SHA = subprocess.check_output(["git", "rev-parse", "--short=8", "HEAD"], text=True).strip()
NOW = datetime.datetime.now(datetime.timezone.utc)
ids = [(NOW + datetime.timedelta(seconds=i)).strftime("%Y%m%d-%H%M%S") + f"-{SHA}" for i in range(3)]
TIMING_ID, SLEW_ID, ZERO_ID = ids
TEN = [d for d in mt.DECKS if not (mt.is_slew(d) or d == "arc_d_zero")]
SLEW = ["clkq_slew_c20", "clkq_slew_c100"]
MEASURES = {
    "clkq_c20": "CLK-to-Q, Q load 20 fF per bit", "arc_d": "D, write mode (per-bit)",
    "arc_wen": "WEN, write mode (per-bit)", "arc_a_r": "A, read mode", "arc_a_w": "A, write mode",
    "arc_cen_r": "CEN, read mode", "arc_gwen_r": "GWEN, read mode", "arc_cen_w": "CEN, write mode",
    "arc_gwen_w": "GWEN, write mode", "clkq_c100": "CLK-to-Q, Q load 100 fF per bit",
    "clkq_slew_c20": "Q transition, Q load 20 fF per bit", "clkq_slew_c100": "Q transition, Q load 100 fF per bit",
    "arc_d_zero": "D, write mode, the edge captures 0 (per-bit)",
}


def reports(deck):
    return [p for d in dirs for p in [d / f"{deck}_blload" / "report.json"] if p.is_file()]


CIRCUIT = (
    "- **Circuit**: the macro top netlist, periphery unmodified; reduced array -- rows 0, 15 and 41 populated "
    "(128 `bitcell_6t` each, the rows `sim/macro-smoke` addresses), a layout-derived stand-in per bit line for the "
    f"other 61 rows ({WIRE} fF of wire capacitance plus the off access-device junctions, from "
    f"`sim/pex/bitline-load/bitline-load.json` sha256 `{LOAD_SHA}`), no bit-line series resistance."
)
STIMULUS = (
    "- **Stimulus**: `CLK` 10 ns high / 10 ns low (the ratified operating point of `sim/macro-smoke`); 0.1 ns linear "
    "ramps (0 to 100 %, about 0.08 ns 10-90 %) on `CLK` and on every input; every non-trial input transition 6 ns "
    "before the edge."
)
THRESH = (
    "- **Thresholds**: 50 % of each corner's own VDD on `CLK` and on every `Q` bit; a sampled `Q` bit is defined only "
    "if strictly below 0.2 x or strictly above 0.8 x the corner's own VDD (`sim/lib/klt_bench.py`)."
)
SLEWCOND = (
    "- **Transition**: each `Q` series is collected at 10 %, 50 % and 90 % of each corner's own VDD; a transition is "
    "the elapsed time between one bit's own 10 % and 90 % crossings (t90 - t10 for a rise, t10 - t90 for a fall). "
    "Ambiguous and missing edges fail the corner, unmeasured ones leave it OPEN."
)
RULE = (
    "- **Grading**: the rules, offset convention and grids of `20261222-123250-f385d44c`, unchanged (the same "
    "`timing.py` grader and the same stimulus); `sim/macro-timing/README.md`."
)


def mint(rid, decks, title, extra_cond, pulse):
    rows, counts, snaps, idents, engines = [], [], [], [], collections.Counter()
    failed, total_min, paths, fleet = [], 0.0, [], []
    for deck in decks:
        ps = [str(p) for p in reports(deck)]
        paths += ps
        _, (dk, ident, _, picked) = next(iter(mt.merged(ps).items()))
        assert dk.layout_load
        ran = {c: r for c, (_, r) in picked.items() if mt.ran(r)}
        status = collections.Counter(r.get("status") for r in ran.values())
        mins = sum(r.get("runtime_s") or 0 for r in ran.values()) / 60
        total_min += mins
        for cid, r in ran.items():
            g = mt.grade_deck(deck, r, dk)
            if g["status"] != mt.PASS:
                failed.append(f"`{deck}` `{cid}` {g['status']}")
        rows.append(
            f"| `{deck}` | {MEASURES[deck]} | {len(dk.ops)} / {mt.transient_stop_ns(dk):g} | {len(ran)} / 27 | "
            + ", ".join(f"{k} {v}" for k, v in sorted(status.items())) + f" | {mins:.0f} |"
        )
        counts.append(f"`{deck}` {len(ran)}/27")
        body = mt.TB_DIR / f"tb_macro_timing_{mt.stem(dk)}.klt.spice"
        snap = mt.HERE / "netlist-snapshots" / f"{rid}.{deck}.spice"
        snap.write_bytes(body.read_bytes())
        digest = hashlib.sha256(snap.read_bytes()).hexdigest()
        for p in ps:
            env = json.loads(Path(p).read_text())["environment"]
            assert env.get("netlist_sha256") in (digest, None), (p, env.get("netlist_sha256"), digest)
            for f in (env.get("remote") or {}).get("fleet", []):
                fleet.append(f)
                engines[(f.get("runner_klt_version"), f.get("client_klt_version"), f.get("runner_compatibility"))] += 1
        snaps.append(f"`{deck}` `{digest}`")
        idents.append(f"`{deck}` `{ident}`")
    inst = collections.Counter(f.get("instance_type") for f in fleet if f.get("instance_type"))
    body = mt.record_markdown(paths, pulse_widths=pulse).replace(f"{ROOT}/", "")
    outcome = "every collected corner PASS" if not failed else "corners not PASS: " + "; ".join(failed)
    text = f"""# Record {rid}

- **Record ID**: {rid}
- **Claim**: {title} at the layout-derived bit-line load (issue #1013), per corner of the ratified 27-point set; {outcome}. Measured values with their brackets and grids, no threshold: nothing here ratifies a limit or a cycle time.
- **Bit-line load**: `sim/pex/bitline-load/bitline-load.json`, sha256 `{LOAD_SHA}` ({WIRE} fF of wire capacitance per bit line, plus one off access device per replaced row). Series resistance is recorded there and not used.
- **Netlist provenance**: schematic; bodies `sim/macro-timing/testbench/tb_macro_timing_<deck>_blload.klt.spice` via `sim/macro-timing/requests/<deck>_blload.json` (generated by `timing.py gen-klt`); DUT `design/netlist/sram_256x32.spice` at `70515821` with the array subcircuit removed in `testbench/sram_256x32.noarray.spice`, replaced by the reduced array below.
- **Corner matrix run** (per deck): process ff tt ss; temperature -40 25 125 C; supply 2.97 3.30 3.63 V.
- **Statistical convention**: N/A (corner-matrix timing, not a distribution claim)

### Decks and collection

| Deck | Measures | Cycles / tran (ns) | Corners measured | `klt sim` corner status | Sim time (min) |
|---|---|---|---|---|---|
""" + "\n".join(rows) + f"""

Corners measured per deck (every other corner of the matrix would be an explicit not-collected row in the tables below, never a dropped one): {"; ".join(counts)}.

### Characterization conditions (what every number below is measured under)

""" + "\n".join([CIRCUIT, STIMULUS, THRESH] + extra_cond + [RULE]) + f"""

### Result

{body.rstrip()}

### Collection note

- `klt sim --batch-set` on the Spot batch fleet, `--wait-for-capacity 5400 --hosts 2 --max-units-per-job 14`; reports collected from {", ".join(f"`{d.name}`" for d in dirs)}. A first submission of 9 jobs per deck never started a job (the fleet's launch admission was backed up); its queued jobs were abandoned and cancelled, and none of them supplies a number here.
- Runner / client klt and compatibility over the jobs: {"; ".join(f"{r} / {c} / {m} x{n}" for (r, c, m), n in engines.items())}. Instances: {", ".join(f"{k} x{v}" for k, v in sorted(inst.items()))}.

### Limits (what this does NOT show)

- Reduced array, no wire RC beyond the lumped bit-line capacitance: no bit-line series resistance, no wordline RC, no distributed RC, not a full array; only two addresses are read or written.
- The wire capacitance is the heaviest extracted bit-line net, with coupling lumped to VSS.
- Schematic-level, nominal devices: no Monte Carlo, no mismatch.
- One input slew (0.1 ns) and two `Q` loads (20 and 100 fF).
- Each bracket covers only the transitions its deck exercised.
- The reused `CLK` width table (where present) was measured with a 20 fF bit-line stand-in, NOT at this load (issue #1010).

### Links

- Netlist snapshots `sim/macro-timing/netlist-snapshots/{rid}.<deck>.spice`, sha256: {"; ".join(snaps)}
- Per-deck `environment.netlist_identity`: {"; ".join(idents)}
- Raw reports: stored in the artifact store, `manifests/artifacts/macro-timing-{TIMING_ID}.manifest.json` (all three records' reports)
- Re-run: `python3 sim/macro-timing/timing.py gen-klt`, then `klt sim --batch-set sim/macro-timing/requests/*_blload.json --wait-for-capacity 600 ...`; grade with `timing.py check-klt` / `record`.
- Total simulation time: {total_min:.0f} min over {sum(int(c.split()[-1].split("/")[0]) for c in counts)} corner-runs
- **Timestamp / author**: {NOW.strftime("%Y-%m-%dT%H:%M:%SZ")}, agent-builder
- **Supersedes**: none -- the 20 fF records stand as written; the Liberty views now take their delay, transition, setup and hold numbers from this load.
"""
    (mt.HERE / "records" / f"{rid}.md").write_text(text)
    print(rid, outcome)


mint(TIMING_ID, TEN, "macro pin timing of the 256 x 32 1RW SRAM: CLK-to-`Q` at 20 and 100 fF `Q` load and the setup / hold brackets of `A`, `CEN`, `GWEN`, `D`, `WEN`", [], True)
mint(SLEW_ID, SLEW, "the `Q` 10-90 % output transition times at 20 and 100 fF `Q` load", [SLEWCOND], False)
mint(ZERO_ID, ["arc_d_zero"], "`D` setup of a falling input and `D` hold of a rising one (`arc_d_zero`)", [], False)
print("IDS", *ids)
