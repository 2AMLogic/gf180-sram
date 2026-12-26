#!/usr/bin/env python3
"""Mint the three #1013 records from a campaign's reports (run from the worktree root).

    python3 sim/macro-timing/mint_blload_records.py --record-id <id> --campaign <dir> \
        [--followup <dir> ...] [--bodies <dir> | --bodies-tree <rev>] [--include-note "<text>"] \
        [--invocation "<text>" ...] [--artifact-manifest <name>]

One record per role the Liberty generator reads: the delay and setup/hold
decks (`<id>`), the two transition decks (`<id>` + 1 s) and `arc_d_zero`
(`<id>` + 2 s); `--roles` selects a subset. Every deck is read through
`timing.merged`, so a campaign and its follow-ups grade as one table and a
corner no report has values for is an explicit not-collected row; a deck no
report covers at all is a not-collected row of the Decks table. A corner
that did not read or write correctly is reported in the claim and keeps its
graded row; it is never given a timing value. The characterization
conditions of `20261222-123250-f385d44c`, `20261222-143706-d6f81402` and
`20261222-123920-f385d44c` are carried line for line except the Circuit,
which states the layout-derived load. A record with a deck not collected at
every corner says the 20 fF records stay the records of reference.
"""
import argparse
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
from record_markdown import read_sections  # noqa: E402

LOAD = json.loads(mt.LOAD_JSON.read_text())
LOAD_SHA = hashlib.sha256(mt.LOAD_JSON.read_bytes()).hexdigest()
WIRE = LOAD["wire"]["deck_ff"]
RES = LOAD["wire"]["resistance_ohm"]
SHA = subprocess.check_output(["git", "rev-parse", "--short=8", "HEAD"], text=True).strip()
DUT_SHA = hashlib.sha256(
    (ROOT / "sim/macro-smoke/testbench/sram_256x32.noarray.spice").read_bytes()
).hexdigest()
NOW = datetime.datetime.now(datetime.timezone.utc)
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
# The 20 fF records whose characterization conditions each new record carries.
CARRIED = {
    "timing": "20261222-123250-f385d44c", "slew": "20261222-143706-d6f81402", "zero": "20261222-123920-f385d44c",
}
CONDITIONS = "Characterization conditions (what every number below is measured under)"

CIRCUIT = (
    "- **Circuit**: the macro top netlist, periphery unmodified; reduced array -- rows 0, 15 and 41 populated "
    "(128 `bitcell_6t` each, the rows `sim/macro-smoke` addresses), a layout-derived stand-in per bit line for the "
    f"other 61 rows ({WIRE} fF of wire capacitance plus the off access-device junctions, from "
    f"`sim/pex/bitline-load/bitline-load.json` sha256 `{LOAD_SHA}`), no bit-line series resistance."
)


def reports(deck, campaign, followup):
    return [
        p for d in list(campaign) + list(followup)
        for p in [d / f"{deck}_blload" / "report.json"] if p.is_file()
    ]


def carried(kind: str) -> list[str]:
    """The 20 fF record's condition bullets, the Circuit replaced."""
    old = mt.HERE / "records" / f"{CARRIED[kind]}.md"
    section = read_sections(old.read_text(), old.name)[CONDITIONS]
    out = []
    for line in section.splitlines():
        if line.startswith("- **Circuit**:"):
            out.append(CIRCUIT)
        elif line.startswith("- **"):
            out.append(line)
    return out


def mint(rid, decks, title, kind, pulse, campaign, followup, bodies, include_note, invocations, manifest, compare):
    rows, snaps, idents, short = [], [], [], []
    engines = collections.Counter()
    fleet, failed, diags, paths, sources = [], [], collections.Counter(), [], []
    total_min = 0.0
    for deck in decks:
        ps = [str(p) for p in reports(deck, campaign, followup)]
        if not ps:
            dk = mt.DECKS[deck]()
            rows.append(f"| `{deck}` | {MEASURES[deck]} | {len(dk.ops)} / {mt.transient_stop_ns(dk):g} | 0 / 27 | not run | 0 |")
            short.append(deck)
            continue
        paths += ps
        name, (dk, ident, _, picked) = next(iter(mt.merged(ps).items()))
        assert name == deck and dk.layout_load
        ran = {c: r for c, (_, r) in picked.items() if mt.ran(r)}
        if len(ran) < 27:
            short.append(deck)
        status = collections.Counter(r.get("status") for r in ran.values())
        parts = [f"{k} {status[k]}" for k in ("pass", "fail", "inconclusive") if status.get(k)]
        if len(ran) < 27:
            parts.append(f"not collected {27 - len(ran)}")
        status_text = ", ".join(parts) if status else "not run"  # `not run`: no unit of the deck ran
        mins = sum(r.get("runtime_s") or 0 for r in ran.values()) / 60
        total_min += mins
        for cid, r in ran.items():
            g = mt.grade_deck(deck, r, dk)
            if g["status"] != mt.PASS:
                failed.append(f"`{deck}` `{cid}` {g['status']}")
            for d in r.get("diagnostics") or []:
                diags[f"{d.get('code') if isinstance(d, dict) else d}"] += 1
        rows.append(
            f"| `{deck}` | {MEASURES[deck]} | {len(dk.ops)} / {mt.transient_stop_ns(dk):g} | {len(ran)} / 27 | "
            + (status_text if status_text else "not run") + f" | {mins:.0f} |"
        )
        # The body as run: every report of the deck pins it by sha256.
        shas = {
            json.loads(Path(p).read_text())["environment"].get("netlist_sha256") for p in ps
        }
        assert len(shas) == 1 and None not in shas, (deck, shas)
        digest = shas.pop()
        name = f"tb_macro_timing_{mt.stem(dk)}.klt.spice"
        data = (
            subprocess.check_output(["git", "show", f"{tree}:{mt.TB_DIR.relative_to(ROOT) / name}"])
            if tree
            else (bodies / name).read_bytes()
        )
        assert hashlib.sha256(data).hexdigest() == digest, (name, tree or bodies, digest)
        snap = mt.HERE / "netlist-snapshots" / f"{rid}.{deck}.spice"
        snap.write_bytes(data)
        for p in ps:
            rep = json.loads(Path(p).read_text())
            env = rep["environment"]
            remote = env.get("remote") or {}
            for f in remote.get("fleet") or []:
                if not f or not f.get("state"):  # a shard the fleet never returned, or never launched
                    continue
                fleet.append(f)
                engines[(f.get("runner_klt_version"), f.get("client_klt_version"), f.get("runner_compatibility"))] += 1
            if rep["environment"].get("engine_version"):
                sources.append(f"`{deck}` `{Path(p).parent.name}`: {rep['environment'].get('engine_version')}")
        snaps.append(f"`{deck}` `{digest}`")
        idents.append(f"`{deck}` `{ident}`")
    inst = collections.Counter(f.get("instance_type") for f in fleet if f.get("instance_type"))
    states = collections.Counter(f.get("state") for f in fleet if f.get("state"))
    elapsed = [int(f["elapsed_seconds"]) for f in fleet if str(f.get("elapsed_seconds", "")).isdigit()]
    engine = collections.Counter(s.split(": ")[1] for s in sources)
    body = mt.record_markdown(paths, pulse_widths=pulse).replace(f"{ROOT}/", "")
    outcome = "every collected corner PASS" if not failed else "corners not PASS: " + "; ".join(failed)
    not_run = [r.split("|")[1].strip().strip("`") for r in rows if "| not run |" in r]
    if not COMPLETE:
        outcome += (
            f". Not collected at every corner: {', '.join(f'`{d}`' for d in short) or 'the decks of another role'}"
            " -- each of their corners is an explicit not-collected row of its record, and no record of this "
            "campaign is a collection of reference until every deck is"
        )
        supersession = (
            "they stay the records of reference, and the Liberty views keep taking their delay, transition, setup "
            f"and hold numbers from them, until every deck is collected at this load ({compare} once they are)."
        )
    else:
        supersession = f"the Liberty views now take their delay, transition, setup and hold numbers from this load ({compare})."
    text = f"""# Record {rid}

- **Record ID**: {rid}
- **Claim**: {title} at the layout-derived bit-line load (issue #1013), per corner of the ratified 27-point set; {outcome}. Measured values with their brackets and grids, no threshold: nothing here ratifies a limit or a cycle time.
- **Bit-line load**: `sim/pex/bitline-load/bitline-load.json`, sha256 `{LOAD_SHA}`, extracted from `layout/macro/sram_256x32.gds` (`ac091fa9`): {WIRE} fF of wire capacitance per bit line (the largest per-net sum over the 256 bit lines, coupling lumped to VSS, `wire.total_ff` min {LOAD['wire']['total_ff']['min']} / mean {LOAD['wire']['total_ff']['mean']} / max {WIRE} fF) plus one off access device per replaced row (`nfet_03v3` 0.28 x 0.24 um, junction areas and perimeters as extracted). The file records {RES['min']} .. {RES['max']} ohm of bit-line series resistance; it is NOT in the deck.
- **Netlist provenance**: schematic; bodies `sim/macro-timing/testbench/tb_macro_timing_<deck>_blload.klt.spice` via `sim/macro-timing/requests/<deck>_blload.json` (generated by `timing.py gen-klt`, the `<deck>` body with `standin_layout()` of `sim/macro-smoke/bl_load.py` in place of the 20 fF stand-in; everything else byte-identical){include_note}; DUT `design/netlist/sram_256x32.spice` at `70515821` with the array subcircuit removed in `sim/macro-smoke/testbench/sram_256x32.noarray.spice` (sha256 `{DUT_SHA}`), replaced by the reduced array below.
- **Corner matrix run** (per deck): process ff tt ss; temperature -40 25 125 C; supply 2.97 3.30 3.63 V.
- **Statistical convention**: N/A (corner-matrix timing, not a distribution claim)

### Decks and collection

| Deck | Measures | Cycles / tran (ns) | Corners measured | `klt sim` corner status | Sim time (min) |
|---|---|---|---|---|---|
""" + "\n".join(rows) + f"""

Corners measured per deck (every other corner of the matrix is an explicit not-collected row in the tables below, never a dropped one).

### {CONDITIONS}

""" + "\n".join(carried(kind)) + f"""

### Result

{body.rstrip()}

### Collection note

- Spot batch fleet. {"".join(f"({i + 1}) {t} " for i, t in enumerate(invocations))}Reports are read from {", ".join(f"`{d.name}`" for d in list(campaign) + list(followup))}.{" A deck marked `not run` above has no report: the fleet admitted no launch for its job, so none of its units ran." if not_run else ""}
- Engine and fleet: ngspice-{", ".join(sorted(engine))} on the fleet workers, transient step 20 ps; runner / client klt and compatibility over the jobs: {"; ".join(f"{r} / {c} / {m} x{n}" for (r, c, m), n in engines.items())}.
- Shard job states, over every job of the campaign (the reports' `environment.remote.fleet` entries): {"; ".join(f"{k} x{v}" for k, v in sorted(states.items()))}; instances {", ".join(f"{k} x{v}" for k, v in sorted(inst.items()))}; a job lasted {min(elapsed) if elapsed else 0} .. {max(elapsed) if elapsed else 0} s, its units side by side on its instance's worker pool.
- Diagnostics over the measured corner-runs: {"none" if not diags else "; ".join(f"`{k}` x{v}" for k, v in sorted(diags.items()))}.
- Against the 20 fF records: the same decks at the 20 fF stand-in are `{CARRIED[kind]}`; what moved is in `{compare}`.
- `sim/` records are append-only: nothing in the earlier `sim/macro-timing` records is changed by this one.

### Limits (what this does NOT show)

- Reduced array, no bit-line series resistance: the bit lines carry the extracted wire capacitance and the off access devices' junctions for the unpopulated rows, but the {RES['min']} .. {RES['max']} ohm per line that `bitline-load.json` records is not modelled, nor is any distributed RC; wordlines have no extracted RC (`sim/wordline-rc/`); only two addresses are ever read or written. A full-array or extracted-RC run would move every number here.
- The wire capacitance is the heaviest extracted bit-line net, with coupling lumped to VSS (the per-line total is {LOAD['wire']['total_ff']['min']} .. {WIRE} fF).
- Schematic-level, nominal devices: no Monte Carlo, no mismatch, so the 32 `Q` bits are identical by construction and the bit-to-bit spread a real part would show is not in these numbers.
- One input slew (0.1 ns) and two `Q` loads (20 and 100 fF); no slew or load sweep.
- Each bracket covers the transitions its deck exercised (the *Exercised patterns* table), not a bus-wide or opposite-polarity constraint; `D` and `WEN` confound a bit's offset with its position.
- The reused `CLK` width table (where present) was measured with a 20 fF bit-line stand-in, NOT at this load (issue #1010).
- Cells start from the DC operating point; the writes, not the initial state, set the compared data. `Q` is undefined before the first read and the first read is untimed.
- Supply is VVDD altered per corner, stimuli scaled by V(VDD) through B-sources; ngspice on the fleet workers, transient step 20 ps.

### Links

- Requests: `sim/macro-timing/requests/<deck>_blload.json` (one per deck); bodies: `sim/macro-timing/testbench/tb_macro_timing_<deck>_blload.klt.spice`
- Netlist snapshots `sim/macro-timing/netlist-snapshots/{rid}.<deck>.spice`, each the deck's body as run (equal to the `environment.netlist_sha256` of every report of the deck), sha256: {"; ".join(snaps)}
- Per-deck `environment.netlist_identity`: {"; ".join(idents)}
- Raw reports and batch receipts: stored in the artifact store, `manifests/artifacts/{manifest}` (the campaign's reports and shard maps)
- Re-run: `python3 sim/macro-timing/timing.py gen-klt`, then `klt sim --batch-set sim/macro-timing/requests/*_blload.json --wait-for-capacity 600 ... -o <fresh dir> --format json`; grade with `timing.py check-klt` / `record`
- Total simulation time: {total_min:.0f} min over {sum(int(r.split('|')[4].split('/')[0]) for r in rows)} corner-runs
- **Timestamp / author**: {NOW.strftime("%Y-%m-%dT%H:%M:%SZ")}, agent-builder
- **Supersedes**: none -- the 20 fF records stand as written; {supersession}
"""
    (mt.HERE / "records" / f"{rid}.md").write_text(text)
    print(rid, outcome)


ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--record-id", required=True, help="<date>-<time>[-<sha8>]; the sha8 is read from HEAD")
ap.add_argument("--campaign", type=Path, action="append", default=[])
ap.add_argument("--followup", type=Path, action="append", default=[])
ap.add_argument("--invocation", action="append", default=[], help="one klt sim invocation, as a sentence")
ap.add_argument("--artifact-manifest", default="macro-timing-<record-id>.manifest.json")
ap.add_argument("--compare", default="sim/macro-timing/bitline-load-comparison.md")
ap.add_argument("--bodies", type=Path, default=mt.TB_DIR, help="the deck bodies as run (default: the committed testbench/)")
ap.add_argument("--bodies-tree", help="a git revision whose committed testbench/ holds the bodies as run (overrides --bodies)")
ap.add_argument("--include-note", default="", help="how the as-run body's DUT include differs from the committed deck's, if it does")
ap.add_argument("--roles", default="timing,slew,zero", help="the roles to mint, comma-separated (default: all three)")
a = ap.parse_args()
# A full id (<date>-<time>-<sha8>) names the tree whose decks ran and is used
# as given; a bare <date>-<time> stamp takes HEAD's sha8.
full = a.record_id.count("-") == 2
stamp, sha8 = (a.record_id.rsplit("-", 1) if full else (a.record_id, SHA))
tree = a.bodies_tree
base = datetime.datetime.strptime(stamp, "%Y%m%d-%H%M%S").replace(tzinfo=datetime.timezone.utc)
ids = [(base + datetime.timedelta(seconds=i)).strftime("%Y%m%d-%H%M%S") + f"-{sha8}" for i in range(3)]
TIMING_ID, SLEW_ID, ZERO_ID = ids
manifest = a.artifact_manifest.replace("<record-id>", TIMING_ID)
ROLES = set(a.roles.split(","))
assert ROLES <= {"timing", "slew", "zero"}, a.roles


def campaign_complete() -> bool:
    """Whether every deck of the campaign, over every role, holds 27 collected corners."""
    for deck in mt.DECKS:
        ps = [str(p) for p in reports(deck, a.campaign, a.followup)]
        if not ps:
            return False
        (_, _, _, picked) = next(iter(mt.merged(ps).values()))
        if mt.uncollected(picked):
            return False
    return True


COMPLETE = campaign_complete()
if "timing" in ROLES:
    mint(TIMING_ID, TEN, "macro pin timing of the 256 x 32 1RW SRAM: CLK-to-`Q` at 20 and 100 fF `Q` load and the setup / hold brackets of `A`, `CEN`, `GWEN`, `D`, `WEN`", "timing", True, a.campaign, a.followup, a.bodies, a.include_note, a.invocation, manifest, a.compare)
if "slew" in ROLES:
    mint(SLEW_ID, SLEW, "the `Q` 10-90 % output transition times at 20 and 100 fF `Q` load", "slew", False, a.campaign, a.followup, a.bodies, a.include_note, a.invocation, manifest, a.compare)
if "zero" in ROLES:
    mint(ZERO_ID, ["arc_d_zero"], "`D` setup of a falling input and `D` hold of a rising one (`arc_d_zero`)", "zero", False, a.campaign, a.followup, a.bodies, a.include_note, a.invocation, manifest, a.compare)
print("IDS", *[i for i, r in zip(ids, ("timing", "slew", "zero")) if r in ROLES])
