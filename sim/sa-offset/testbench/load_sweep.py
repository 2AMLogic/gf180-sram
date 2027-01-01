#!/usr/bin/env python3
"""Stage, read, keep and replay the four mismatch-off io_slice load experiments (#876)."""

import argparse
import copy
import csv
import hashlib
import io
import json
import math
import re
import sys
from functools import partial
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

SIM = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SIM / "lib"), str(SIM / "macro-smoke")]
import bl_load
import deck_adapter as da
import threshold_campaign as tc
from corner_matrix import corner_id, corner_ids, corners

FAMILY = "sa-offset"
ARMS = ("shipped", "mirrored", "shipped-layout", "mirrored-layout")
NOMINAL = "tt_25c_3.30v"
# Both pre-#869 records used the same io_slice and bench.
RECORDED_ROOT = SIM / "sa-offset/netlist-snapshots/20261221-233034-48a1ce9b"
ALL_CORNERS = tc.THRESHOLD_FAMILIES[FAMILY]["corners"]
# A common signed grid, with half steps either side of the symmetry point.
LEVELS = [f"{mv / 1000:.3f}" for mv in sorted({*range(-1000, 1001, 50), -25, 25})]
DRAW_SETTINGS = {"n": 0, "n_control": 1, "n_nc": 0, "seed": 876}
# The one rewrite the engine makes to `$PDK_ROOT` (see threshold_campaign's
# `_as_requested`), for a report's model path instead of an include.
HOST_PDK = re.compile(r"^.*(?=gf180mcu[A-D]/libs\.tech/)")


class Sample(NamedTuple):
    corner: str
    arm: str
    imposed: str
    differential: float
    decision: str


class Reading(NamedTuple):
    pdk: dict
    samples: list
    units: dict  # unit id: tc.UnitEvidence, what the reducer graded


def bounds(rows):
    """Resolved low/high endpoints and the separate sign crossing at the sample.

    Rows arrive in increasing stimulus order. A missing side leaves its bound
    open. Interleaving signs or decisions cannot be summarized by one interval.
    """

    first = None
    last_low = first_high = None
    balance_lo = balance_hi = None
    unresolved = 0
    for row in rows:
        if first is None:
            first = row
        if row.decision == "low":
            last_low = row.imposed
        elif row.decision == "high" and first_high is None:
            first_high = row.imposed
        elif row.decision == "unresolved":
            unresolved += 1

        if row.differential < 0:
            balance_lo = row.imposed
        elif row.differential > 0 and balance_hi is None:
            balance_hi = row.imposed

    for lo, hi in ((last_low, first_high), (balance_lo, balance_hi)):
        if lo is not None and hi is not None and float(lo) > float(hi):
            raise ValueError(
                f"{first.corner} {first.arm}: multiple transitions, inspect the samples"
            )
    return last_low, first_high, balance_lo, balance_hi, unresolved


def replace_card(deck, old, new):
    line = old + "\n"
    if deck.splitlines().count(old) != 1:
        raise ValueError(f"expected one source card {old!r}")
    return deck.replace("\n" + line, "\n" + new + "\n")


def variant(deck, arm):
    if arm == "shipped":
        return deck
    # Discard the baseline-only description in the generated variant.
    deck = (
        f"* sa-offset load sweep: {arm}\n"
        + deck[deck.index(".include './corner.inc'") :]
    )
    cards = []
    if arm.startswith("mirrored"):
        cards.append("XDUMMY xslice.mblb q_clk dummy_q dummy_qb VDD 0 dff")
    if arm.endswith("-layout"):
        deck = replace_card(deck, "VCS0 csel0 0 DC 0", "VCS0 csel0 0 DC VDDC")
        deck = replace_card(deck, "VCSN0 cseln0 0 DC VDDC", "VCSN0 cseln0 0 DC 0")
        # Clamp the selected pair to the same two sources as the sense nodes.
        # All four switches then release together before regeneration.
        for pin, source in (("bl0", "hbl"), ("blb0", "hblb")):
            deck = replace_card(
                deck,
                f"V{pin.upper()} {pin} 0 DC VDDC",
                f"S{pin.upper()} {pin} {source} sa_ctl 0 SASW",
            )
        load = bl_load.load_doc()
        layout = bl_load.standin_layout(load)(0, load["rows_per_bit_line"])
        cards.extend(card.replace(" VSS ", " 0 ") for card in layout)
    return replace_card(deck, ".control", "\n".join([*cards, "", ".control"]))


def corner_specs(wanted):
    """The ratified `process:temp:vdd` specs for `wanted` corner ids, in matrix order."""
    return [":".join(c) for c in corners() if corner_id(*c) in wanted]


def manifest(specs):
    """The planned units: corner x level, one mismatch-off draw each."""
    return tc.plan(specs, tc.parse_levels(LEVELS), **DRAW_SETTINGS)[1]


def request_pins(meta):
    return {
        da.SPICEINIT_NAME: meta["spiceinit_sha256"],
        **{item["path"]: item["sha256"] for item in meta["staged_inputs"]},
    }


def input_root(pins):
    """Select the matching bench and netlist by the run's io_slice digest."""
    dut = "design/netlist/io_slice.spice"
    for root in (RECORDED_ROOT, da.REPO_ROOT):
        if hashlib.sha256((root / dut).read_bytes()).hexdigest() == pins.get(dut):
            return root
    raise ValueError("no io_slice netlist matches the recorded inputs")


def build_arm(stage, arm, specs, repo_root=da.REPO_ROOT):
    return tc.build_request(
        FAMILY,
        stage / arm,
        specs,
        tc.parse_levels(LEVELS),
        **DRAW_SETTINGS,
        resubmit_member=len(specs) < 2,
        deck_variant=partial(variant, arm=arm),
        repo_root=repo_root,
    )


def build(stage, specs):
    for arm in ARMS:
        request = build_arm(stage, arm, specs)
        path = stage / arm / f"{arm}.json"
        path.write_text(json.dumps(request, indent=2) + "\n")


def evidence_specs(evidence):
    """The corner specs an evidence directory covers: one retained log per arm and corner."""
    found = {
        arm: sorted(p.stem for p in (evidence / arm).glob("*.log")) for arm in ARMS
    }
    if len({tuple(cids) for cids in found.values()}) != 1:
        raise ValueError(f"arms retain different corners: {found}")
    specs = corner_specs(found[ARMS[0]])
    if unknown := set(found[ARMS[0]]) - set(corner_ids()):
        raise ValueError(
            f"evidence names corners outside the ratified matrix: {sorted(unknown)}"
        )
    if not specs:
        raise ValueError("the evidence retains no corner log")
    return specs


def read_arm(stage, output, arm, specs=None):
    request = json.loads((stage / arm / f"{arm}.json").read_text())
    meta = request["x_gf180_sram_adapter"]
    if specs is None:
        specs = corner_specs(meta["corners"])
    base = output / arm
    report = json.loads((base / "report.json").read_text())
    reading = reduce_arm(request, report, base, arm, specs)
    return meta, specs, report, reading


def reduce_arm(request, report, base, arm, specs):
    """Verify the executed unit identities before interpreting any differential."""
    meta = request["x_gf180_sram_adapter"]
    root = input_root(request_pins(meta))
    family = tc.THRESHOLD_FAMILIES[FAMILY]
    template = root / family["exp_dir"] / "testbench" / family["testbench"]
    expected = variant(da.compose_deck(template.read_text()), arm)
    if meta["composed_deck_sha256"] != hashlib.sha256(expected.encode()).hexdigest():
        raise ValueError(f"{arm}: request does not match the generated arm")
    planned = manifest(specs)
    # One projected unit at a time; `any` stops at the first difference.
    if len(meta["units"]) != len(planned) or any(
        {k: v for k, v in unit.items() if k != "corner_inc_sha256"} != want
        for unit, want in zip(meta["units"], planned)
    ):
        raise ValueError(f"{arm}: request differs from the planned mismatch-off grid")
    units = {}
    reduced = tc.reduce_report(FAMILY, request, report, outdir=base, evidence=units)
    if reduced["overall"] != "recorded":
        raise ValueError(
            f"{arm}: {reduced['coverage_errors']} {reduced['infra_failures']}"
        )
    samples = []
    for m in planned:
        unit = units[m["id"]]
        outcome, error = unit.outcome, unit.error
        values = [float(v) for k, v in unit.results if k == "sa_diff_v"]
        if len(values) != 1 or not math.isfinite(values[0]):
            raise ValueError(f"{arm} {m['id']}: missing or invalid sample differential")
        if outcome is None and error != (
            "RESULT-ERROR: sa_offset -- the pair did not resolve to VDDC/4 before the sample at 1.95 ns"
        ):
            raise ValueError(f"{arm} {m['id']}: {error}")
        samples.append(
            Sample(
                m["corner_id"],
                arm,
                m["stimulus_text"],
                values[0],
                {None: "unresolved", True: "high", False: "low"}[outcome],
            )
        )
    return Reading(reduced["provenance"]["pdk"], samples, units)


def corner_groups(meta):
    """Each retained log's `(corner id, units)`, in manifest order.

    The manifest plans a corner's units as one contiguous run, so a request
    that `build_arm` staged or `reduce_arm` accepted yields each corner once.
    """
    return groupby(meta["units"], key=lambda m: m["corner_id"])


def bind_logs(evidence, arm, meta, base):
    """Write each unit's recorded ngspice lines once its row is bound to the unit."""
    for cid, group in corner_groups(meta):
        units = list(group)
        with (evidence / arm / f"{cid}.log").open() as stream:
            for m in units:
                line = stream.readline()
                if not line.strip():
                    raise ValueError(f"{arm}: expected log row for {m['id']}")
                row = json.loads(line)
                if (row["id"], row["corner"], row["imposed_V"]) != (
                    m["id"],
                    m["corner_id"],
                    m["stimulus_text"],
                ):
                    raise ValueError(f"{arm}: expected log row for {m['id']}")
                if row["deck_sha256"] != meta["composed_deck_sha256"]:
                    raise ValueError(
                        f"{arm} {m['id']}: log belongs to a different deck"
                    )
                if row["canonical_corner_inc_sha256"] != m["corner_inc_sha256"]:
                    raise ValueError(f"{arm} {m['id']}: canonical corner.inc differs")
                (base / m["id"] / "stdout.bin").write_text(
                    "\n".join(row["results"]) + "\n"
                )
            if stream.read().strip():
                raise ValueError(
                    f"{arm} {cid}: unexpected log rows after {units[-1]['id']}"
                )


def materialize(evidence, stage):
    """Stage each arm's run as its request pinned it and write the recorded streams.

    Returns `{arm: (request, run directory, retained report text)}`. The log's canonical hash uses
    the same literal $PDK_ROOT as the staged include; the executed hash
    in each row identifies the raw bytes of the original run for audit.
    """
    inputs = json.loads((evidence / "inputs.json").read_text())
    pdk = inputs.get("pdk")
    if (
        not isinstance(pdk, dict)
        or pdk.get("variant") != da.PDK_VARIANT
        or "version" not in pdk
        or pdk["version"] not in (tc.PDK_PIN, None)
    ):
        raise ValueError("missing or unexpected recorded PDK identity")
    specs = evidence_specs(evidence)
    root = input_root(inputs["sha256"])
    staged = {}
    for arm in ARMS:
        request = build_arm(stage, arm, specs, repo_root=root)
        base = stage / arm / "units"
        meta = request["x_gf180_sram_adapter"]
        if inputs["sha256"] != request_pins(meta):
            raise ValueError(f"{arm}: staged inputs differ from the recorded run")
        bind_logs(evidence, arm, meta, base)
        report = (evidence / arm / "report.json").read_text()
        staged[arm] = (request, base, report)
    return staged


def replay(evidence):
    """Recreate the reader's inputs from the recorded hashes and ngspice lines."""
    with TemporaryDirectory() as scratch:
        staged = materialize(evidence, Path(scratch))
        for arm, (request, base, text) in staged.items():
            report = json.loads(text)
            specs = corner_specs(request["x_gf180_sram_adapter"]["corners"])
            yield from reduce_arm(request, report, base, arm, specs).samples


def portable(report):
    """A klt report as kept: the run directory external, the engine named rather
    than pathed, each model include $PDK_ROOT-relative, and a fleet worker's
    observed engine and PDK root named the same way (identity, never location)."""
    report = copy.deepcopy(report)
    report["outdir"] = {"path": None, "scope": "external"}
    environment = report.setdefault("environment", {})
    if "ngspice_binary" in environment:
        environment["ngspice_binary"] = "ngspice"
    worker = (environment.get("remote") or {}).get("worker_environment") or {}
    simulator = worker.get("simulator")
    if simulator and "selected_path" in simulator:
        simulator["selected_path"] = "ngspice"
    if (worker.get("pdk") or {}).get("root"):
        worker["pdk"]["root"] = "$PDK_ROOT"
    for unit in report["units"]:
        unit["host_resolved"] = [
            HOST_PDK.sub("$PDK_ROOT/", path) for path in unit.get("host_resolved") or []
        ]
    return report


def collect(stage, output, evidence):
    """Reduce a finished run into a new evidence directory; returns its samples."""
    if evidence.exists():
        raise ValueError(f"evidence directory already exists: {evidence}")
    kept, rows = {}, []
    arm_corners = {}
    arm_inputs = []
    for arm in ARMS:
        meta, specs, report, reading = read_arm(stage, output, arm)
        arm_corners[arm] = tuple(specs)
        arm_inputs.append({"pdk": reading.pdk, "sha256": request_pins(meta)})
        kept[f"{arm}/report.json"] = json.dumps(portable(report), indent=2) + "\n"
        # One corner's log at a time, in the grouping `bind_logs` replays.
        for cid, group in corner_groups(meta):
            log = io.StringIO()
            for m in group:
                unit = reading.units[m["id"]]
                if unit.canonical_corner_inc_sha256 != m["corner_inc_sha256"]:
                    raise ValueError(f"{arm} {m['id']}: executed corner.inc differs")
                row = {
                    "id": m["id"],
                    "corner": m["corner_id"],
                    "imposed_V": m["stimulus_text"],
                    "corner_inc_sha256": unit.corner_inc_sha256,
                    "canonical_corner_inc_sha256": unit.canonical_corner_inc_sha256,
                    "deck_sha256": meta["composed_deck_sha256"],
                    "results": unit.result_lines,
                }
                log.write(json.dumps(row) + "\n")
            kept[f"{arm}/{cid}.log"] = log.getvalue()
        rows += reading.samples
    if len(set(arm_corners.values())) != 1:
        raise ValueError(f"arms ran at different corners: {arm_corners}")
    inputs = arm_inputs[0]
    if any(other != inputs for other in arm_inputs[1:]):
        distinct = {
            json.dumps(mapping, sort_keys=True)
            for arm_input in arm_inputs
            for mapping in arm_input.values()
        }
        raise ValueError(f"arms ran on different PDKs or inputs: {sorted(distinct)}")
    kept["inputs.json"] = json.dumps(inputs, sort_keys=True, indent=2) + "\n"
    kept["samples.tsv"] = sample_table(rows)
    evidence.mkdir(parents=True)
    for rel, text in kept.items():
        path = evidence / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return rows


def sample_table(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(("corner", "arm", "imposed_V", "diff_at_1.95ns_V", "decision"))
    writer.writerows(rows)
    return buffer.getvalue()


def bounds_table(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(
        (
            "corner",
            "arm",
            "last_low_V",
            "first_high_V",
            "balance_lo_V",
            "balance_hi_V",
            "unresolved",
        )
    )
    for key, group in groupby(rows, key=lambda r: (r.corner, r.arm)):
        writer.writerow((*key, *bounds(group)))
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for cmd in ("build", "read"):
        p = sub.add_parser(cmd)
        p.add_argument("stage", type=Path)
        p.add_argument(
            "--nominal",
            action="store_true",
            help="only the bounded TT/25 C/3.30 V probe",
        )
        if cmd == "read":
            p.add_argument(
                "--bounds",
                action="store_true",
                help="show decision and analog bounds in volts per arm and corner",
            )
            p.add_argument(
                "output",
                type=Path,
                help="contains <arm>/report.json and run directories",
            )
    replay_parser = sub.add_parser("replay", help="read the compact evidence")
    replay_parser.add_argument("evidence", type=Path)
    replay_parser.add_argument(
        "--bounds", action="store_true", help="show bounds per arm"
    )
    collect_parser = sub.add_parser(
        "collect", help="reduce a run and keep its compact evidence"
    )
    collect_parser.add_argument("stage", type=Path)
    collect_parser.add_argument(
        "output", type=Path, help="contains <arm>/report.json and run directories"
    )
    collect_parser.add_argument(
        "evidence", type=Path, help="new directory receiving the kept files"
    )
    args = parser.parse_args()
    if args.action == "build":
        build(args.stage, corner_specs((NOMINAL,) if args.nominal else ALL_CORNERS))
        return
    if args.action == "replay":
        rows = list(replay(args.evidence))
    elif args.action == "collect":
        rows = collect(args.stage, args.output, args.evidence)
    else:
        specs = corner_specs((NOMINAL,) if args.nominal else ALL_CORNERS)
        rows = []
        for arm in ARMS:
            _, _, _, reading = read_arm(args.stage, args.output, arm, specs)
            rows.extend(reading.samples)
    table = bounds_table(rows) if getattr(args, "bounds", False) else sample_table(rows)
    sys.stdout.write(table)


if __name__ == "__main__":
    main()
