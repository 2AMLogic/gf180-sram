#!/usr/bin/env python3
"""Stage and read the four mismatch-off io_slice load experiments (#876)."""

import argparse
import csv
import hashlib
import json
import math
import shutil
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
from corner_matrix import corner_id, corners

FAMILY = "sa-offset"
ARMS = ("shipped", "mirrored", "shipped-layout", "mirrored-layout")
NOMINAL = "tt_25c_3.30v"
# The deck and the io_slice netlist as evidence 20261221-233034-48a1ce9b ran
# them, laid out as a repository root: #869 has since moved the latch gate to
# wl_en in both, so the recorded inputs replay from here, not from the tree.
RECORDED_ROOT = Path(__file__).resolve().parents[1] / "netlist-snapshots" / "20261221-233034-48a1ce9b"
# A common signed grid, with half steps either side of the symmetry point.
LEVELS = [f"{mv / 1000:.3f}" for mv in sorted({*range(-1000, 1001, 50), -25, 25})]


class Sample(NamedTuple):
    corner: str
    arm: str
    imposed: str
    differential: float
    decision: str


def bounds(rows):
    """Resolved low/high endpoints and the separate sign crossing at the sample.

    Rows arrive in increasing stimulus order. A missing side leaves its bound
    open. Interleaving signs or decisions cannot be summarized by one interval.
    """

    def interval(lower, upper):
        lo = next((r.imposed for r in reversed(rows) if lower(r)), None)
        hi = next((r.imposed for r in rows if upper(r)), None)
        if lo is not None and hi is not None and float(lo) > float(hi):
            raise ValueError(
                f"{rows[0].corner} {rows[0].arm}: multiple transitions, inspect the samples"
            )
        return lo, hi

    resolved = interval(lambda r: r.decision == "low", lambda r: r.decision == "high")
    analog = interval(lambda r: r.differential < 0, lambda r: r.differential > 0)
    return (*resolved, *analog, sum(r.decision == "unresolved" for r in rows))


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


def corner_specs(nominal):
    wanted = (NOMINAL,) if nominal else tc.THRESHOLD_FAMILIES[FAMILY]["corners"]
    return [":".join(c) for c in corners() if corner_id(*c) in wanted]


def build(stage, nominal, repo_root=da.REPO_ROOT):
    specs = corner_specs(nominal)
    for arm in ARMS:
        directory = stage / arm
        request = tc.build_request(
            FAMILY,
            directory,
            specs,
            tc.parse_levels(LEVELS),
            n=0,
            n_control=1,
            n_nc=0,
            seed=876,
            resubmit_member=nominal,
            deck_variant=partial(variant, arm=arm),
            repo_root=repo_root,
        )
        (directory / f"{arm}.json").write_text(json.dumps(request, indent=2) + "\n")


def read_arm(stage, output, arm, nominal):
    request = json.loads((stage / arm / f"{arm}.json").read_text())
    return reduce_arm(request, output / arm, arm, nominal)


def reduce_arm(request, base, arm, nominal, repo_root=da.REPO_ROOT):
    """Verify the executed unit identities before interpreting any differential."""
    report = json.loads((base / "report.json").read_text())
    meta = request["x_gf180_sram_adapter"]
    template = (
        (Path(repo_root) / meta["testbench"]).read_text()
    )
    expected = variant(da.compose_deck(template), arm)
    if meta["composed_deck_sha256"] != hashlib.sha256(expected.encode()).hexdigest():
        raise ValueError(f"{arm}: request does not match the generated arm")
    specs = corner_specs(nominal)
    _, manifest = tc.plan(
        FAMILY, specs, tc.parse_levels(LEVELS), n=0, n_control=1, n_nc=0, seed=876
    )
    requested = [
        {k: v for k, v in unit.items() if k != "corner_inc_sha256"}
        for unit in meta["units"]
    ]
    if requested != manifest:
        raise ValueError(f"{arm}: request differs from the planned mismatch-off grid")
    reduced = tc.reduce_report(FAMILY, request, report, outdir=base)
    if reduced["overall"] != "recorded":
        raise ValueError(
            f"{arm}: {reduced['coverage_errors']} {reduced['infra_failures']}"
        )
    runs = {u["id"]: u for u in report["units"]}
    for m in manifest:
        log = da._read_log(base, runs[m["id"]], m["id"])
        samples = [float(v) for k, v in da.RESULT_RE.findall(log) if k == "sa_diff_v"]
        if len(samples) != 1 or not math.isfinite(samples[0]):
            raise ValueError(f"{arm} {m['id']}: missing or invalid sample differential")
        outcome, error = tc.outcome_from_log(log, "sa_decided_high")
        if outcome is None and error != (
            "RESULT-ERROR: sa_offset -- the pair did not resolve to VDDC/4 before the sample at 1.95 ns"
        ):
            raise ValueError(f"{arm} {m['id']}: {error}")
        yield Sample(
            m["corner_id"],
            arm,
            m["stimulus_text"],
            samples[0],
            {None: "unresolved", True: "high", False: "low"}[outcome],
        )


def replay_nominal(evidence):
    """Recreate the reader's inputs from the recorded hashes and ngspice lines."""
    inputs = json.loads((evidence / "inputs.json").read_text())
    if inputs["pdk"] != {"variant": da.PDK_VARIANT, "version": tc.PDK_PIN}:
        raise ValueError("recorded PDK differs from the project pin")
    with TemporaryDirectory() as scratch:
        stage = Path(scratch)
        build(stage, nominal=True, repo_root=RECORDED_ROOT)
        for arm in ARMS:
            folder = stage / arm
            base = folder / "units"
            request = json.loads((folder / f"{arm}.json").read_text())
            meta = request["x_gf180_sram_adapter"]
            pins = {item["path"]: item["sha256"] for item in meta["staged_inputs"]}
            pins[da.SPICEINIT_NAME] = meta["spiceinit_sha256"]
            if inputs["sha256"] != pins:
                raise ValueError(f"{arm}: staged inputs differ from the recorded run")

            # The log's canonical hash uses the same literal $PDK_ROOT as the
            # staged include. Its separate executed hash identifies the raw bytes.
            with (evidence / arm / f"{NOMINAL}.log").open() as stream:
                for m, line in zip(meta["units"], stream, strict=True):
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
                        raise ValueError(
                            f"{arm} {m['id']}: canonical corner.inc differs"
                        )
                    unit = base / m["id"]
                    (unit / "stdout.bin").write_text("\n".join(row["results"]) + "\n")
            shutil.copyfile(evidence / arm / "report.json", base / "report.json")
            yield from reduce_arm(request, base, arm, nominal=True, repo_root=RECORDED_ROOT)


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
    replay = sub.add_parser("replay", help="read the compact nominal-corner evidence")
    replay.add_argument("evidence", type=Path)
    replay.add_argument("--bounds", action="store_true", help="show bounds per arm")
    args = parser.parse_args()
    if args.action == "build":
        build(args.stage, args.nominal)
        return
    if args.action == "replay":
        rows = list(replay_nominal(args.evidence))
    else:
        rows = [
            row
            for arm in ARMS
            for row in read_arm(args.stage, args.output, arm, args.nominal)
        ]
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    if args.bounds:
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
            writer.writerow((*key, *bounds(list(group))))
    else:
        writer.writerow(("corner", "arm", "imposed_V", "diff_at_1.95ns_V", "decision"))
        writer.writerows(rows)


if __name__ == "__main__":
    main()
