"""Circuit and readout contracts for the mismatch-off load sweep."""

import csv
import hashlib
import io
import json
import shutil
import subprocess
import sys
import unittest
from collections import Counter
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

BENCH = Path(__file__).resolve().parents[1] / "sa-offset/testbench"
EVIDENCE = BENCH.parent / "corners/20261221-233034-48a1ce9b"
NINE = BENCH.parent / "corners/20261222-012401-2b2d9b36"
sys.path.insert(0, str(BENCH))
import load_sweep as sweep


def log_rows(evidence, arm, corner):
    return [
        json.loads(line)
        for line in (evidence / arm / f"{corner}.log").read_text().splitlines()
    ]


def nine_corner_evidence(folder):
    """The nominal rows and report relabelled onto the nine-corner manifest.

    Values repeat the nominal corner; only the binding of each row to its
    unit, corner and include is real, which is what replay checks.
    """
    specs = sweep.corner_specs(sweep.ALL_CORNERS)
    manifest = sweep.manifest(specs)
    # `build_request` pins each include; do the same without staging.
    for m in manifest:
        inc = sweep.tc.compose_unit_inc(
            f"$PDK_ROOT/{sweep.da.MODEL_REL}",
            m,
            sweep.tc.THRESHOLD_FAMILIES[sweep.FAMILY]["stimulus_param"],
        )
        m["corner_inc_sha256"] = hashlib.sha256(inc.encode()).hexdigest()
    folder.mkdir(parents=True)
    shutil.copyfile(EVIDENCE / "inputs.json", folder / "inputs.json")
    for arm in sweep.ARMS:
        out = folder / arm
        out.mkdir(parents=True)
        rows = log_rows(EVIDENCE, arm, sweep.NOMINAL)
        report = json.loads((EVIDENCE / arm / "report.json").read_text())
        units = []
        for cid in sweep.ALL_CORNERS:
            lines = []
            for m in (m for m in manifest if m["corner_id"] == cid):
                row = dict(rows[m["level_index"]])
                row.update(
                    id=m["id"],
                    corner=cid,
                    imposed_V=m["stimulus_text"],
                    canonical_corner_inc_sha256=m["corner_inc_sha256"],
                )
                lines.append(json.dumps(row))
                unit = dict(report["units"][m["level_index"]])
                unit.update(
                    id=m["id"],
                    stdout=f"{m['id']}/stdout.bin",
                    stderr=f"{m['id']}/stderr.bin",
                )
                units.append(unit)
            (out / f"{cid}.log").write_text("\n".join(lines) + "\n")
        report["units"] = units
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return folder


def fabricate_run(evidence, stage, output):
    """A finished live run of `evidence`: each arm's request and run directory."""
    for arm, (request, base, report) in sweep.materialize(evidence, stage).items():
        (stage / arm / f"{arm}.json").write_text(json.dumps(request, indent=2) + "\n")
        shutil.copytree(base, output / arm)
        (output / arm / "report.json").write_text(report)


class LoadSweepTest(unittest.TestCase):
    def test_four_arms_share_strobe_and_only_load_the_selected_pair(self):
        deck = sweep.da.compose_deck((BENCH / "tb_sa_offset.spice").read_text())
        for arm in sweep.ARMS:
            with self.subTest(arm=arm):
                generated = sweep.variant(deck, arm)
                self.assertEqual(
                    deck.split(".control\n")[1], generated.split(".control\n")[1]
                )
                for card in deck.splitlines():
                    if card.startswith(
                        ("VSEN ", "VEQN ", "VQCLK ", "VCTL ", "SBL ", "SBLB ")
                    ):
                        self.assertIn(card, generated.splitlines())
                self.assertEqual(
                    "XDUMMY xslice.mblb q_clk dummy_q dummy_qb VDD 0 dff" in generated,
                    arm.startswith("mirrored"),
                )
                layout = arm.endswith("-layout")
                self.assertEqual("VCS0 csel0 0 DC VDDC" in generated, layout)
                for pin, source in (("BL0", "hbl"), ("BLB0", "hblb")):
                    self.assertEqual(f"V{pin} " in generated, not layout)
                    self.assertEqual(
                        f"S{pin} {pin.lower()} {source} sa_ctl 0 SASW" in generated,
                        layout,
                    )
                self.assertEqual(generated.count(" m=64\n"), 2 if layout else 0)

    def test_new_build_uses_current_inputs_and_rejects_pre_fix_logs(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            request = sweep.build_arm(root / "stage", "shipped", ["tt:25:3.30"])
            meta = request["x_gf180_sram_adapter"]
            deck = (BENCH / "tb_sa_offset.spice").read_bytes()
            self.assertEqual(meta["testbench_sha256"], hashlib.sha256(deck).hexdigest())

            kept = root / "evidence"
            shutil.copytree(EVIDENCE, kept)
            inputs = json.loads((kept / "inputs.json").read_text())
            pins = sweep.request_pins(meta)
            dut = "design/netlist/io_slice.spice"
            current = (sweep.da.REPO_ROOT / dut).read_bytes()
            self.assertEqual(pins[dut], hashlib.sha256(current).hexdigest())
            self.assertNotEqual(inputs["sha256"][dut], pins[dut])
            inputs["sha256"] = pins
            (kept / "inputs.json").write_text(json.dumps(inputs))
            with self.assertRaisesRegex(ValueError, "log belongs to a different deck"):
                list(sweep.replay(kept))

    def test_only_the_live_build_writes_json(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            staged = sweep.materialize(EVIDENCE, root / "replay")
            self.assertEqual(list((root / "replay").rglob("*.json")), [])
            for arm, (request, base, _) in staged.items():
                for m in request["x_gf180_sram_adapter"]["units"]:
                    for name in ("corner.inc", "stdout.bin"):
                        self.assertTrue((base / m["id"] / name).is_file(), (arm, name))

            sweep.build(root / "live", ["tt:25:3.30"])
            for arm in sweep.ARMS:
                path = root / "live" / arm / f"{arm}.json"
                meta = json.loads(path.read_text())["x_gf180_sram_adapter"]
                self.assertEqual(meta["corners"], [sweep.NOMINAL])

    def test_nominal_evidence_replays_and_binds_the_log_to_its_arm(self):
        result = subprocess.check_output(
            [sys.executable, str(BENCH / "load_sweep.py"), "replay", str(EVIDENCE)]
        )
        self.assertEqual(result, (EVIDENCE / "samples.tsv").read_bytes())

        # The two logs have the same unit IDs and imposed levels.
        with TemporaryDirectory() as scratch:
            swapped = Path(scratch) / "evidence"
            shutil.copytree(EVIDENCE, swapped)
            log = f"{sweep.NOMINAL}.log"
            shutil.copyfile(swapped / "mirrored" / log, swapped / "shipped" / log)
            with self.assertRaisesRegex(ValueError, "different deck"):
                list(sweep.replay(swapped))

    def test_evidence_corners_come_from_the_logs_each_arm_retains(self):
        self.assertEqual(sweep.evidence_specs(EVIDENCE), ["tt:25:3.30"])
        with TemporaryDirectory() as scratch:
            kept = Path(scratch) / "evidence"
            for arm in sweep.ARMS:
                (kept / arm).mkdir(parents=True)
                for cid in sweep.ALL_CORNERS:
                    (kept / arm / f"{cid}.log").touch()
            self.assertEqual(
                sweep.evidence_specs(kept), sweep.corner_specs(sweep.ALL_CORNERS)
            )
            self.assertEqual(len(sweep.evidence_specs(kept)), 9)
            # The pilot is not an arm: its extra log names no corner.
            (kept / "pilot").mkdir()
            (kept / "pilot" / "tt_27c_3.30v.log").touch()
            self.assertEqual(len(sweep.evidence_specs(kept)), 9)

            (kept / "mirrored" / f"{sweep.NOMINAL}.log").unlink()
            with self.assertRaisesRegex(ValueError, "different corners"):
                sweep.evidence_specs(kept)
            (kept / "mirrored" / f"{sweep.NOMINAL}.log").touch()

            for arm in sweep.ARMS:
                (kept / arm / "tt_27c_3.30v.log").touch()
            with self.assertRaisesRegex(ValueError, "outside the ratified matrix"):
                sweep.evidence_specs(kept)

    def test_nine_corner_evidence_replays_every_corner(self):
        with TemporaryDirectory() as scratch:
            kept = nine_corner_evidence(Path(scratch) / "evidence")
            rows = list(sweep.replay(kept))
            self.assertEqual(len(rows), 43 * 9 * len(sweep.ARMS))
            self.assertEqual(
                [r.corner for r in rows[:86:43]], ["ff_-40c_2.97v", "ff_25c_3.30v"]
            )
            self.assertEqual([r.corner for r in rows[-43:]], ["ss_125c_3.63v"] * 43)
            self.assertEqual(rows[0].differential, -2.59158)
            self.assertEqual(rows[-1].decision, "high")

    def test_nine_corner_evidence_replays_its_recorded_table(self):
        command = [sys.executable, str(BENCH / "load_sweep.py"), "replay", str(NINE)]
        self.assertEqual(
            subprocess.check_output(command), (NINE / "samples.tsv").read_bytes()
        )
        bounds = subprocess.check_output([*command, "--bounds"]).decode()
        self.assertEqual(len(bounds.splitlines()), 1 + 9 * len(sweep.ARMS))
        self.assertEqual(
            sweep.evidence_specs(NINE), sweep.corner_specs(sweep.ALL_CORNERS)
        )
        shared = json.loads((NINE / "inputs.json").read_text())
        self.assertEqual(
            shared["pdk"], {"variant": sweep.da.PDK_VARIANT, "version": None}
        )

    def test_nine_corner_table_brackets_the_balance_at_every_corner(self):
        """The invariants the nine-corner record states, read from its table."""
        rows = [
            sweep.Sample(corner, arm, imposed, float(diff), decision)
            for corner, arm, imposed, diff, decision in list(
                csv.reader(
                    io.StringIO((NINE / "samples.tsv").read_text()), delimiter="\t"
                )
            )[1:]
        ]
        table = {
            key: sweep.bounds(list(group))
            for key, group in groupby(rows, key=lambda r: (r.corner, r.arm))
        }
        self.assertEqual(len(table), 9 * len(sweep.ARMS))
        for (corner, arm), (last_low, first_high, lo, hi, _) in table.items():
            with self.subTest(corner=corner, arm=arm):
                # The sampled differential changes sign within one grid step.
                self.assertLessEqual(round(float(hi) - float(lo), 6), 0.05)
                self.assertLess(float(lo), float(hi))
                if last_low is not None and first_high is not None:
                    self.assertLess(float(last_low), float(first_high))
        for corner in sweep.ALL_CORNERS:
            with self.subTest(corner=corner):
                shipped, mirrored = table[corner, "shipped"], table[corner, "mirrored"]
                self.assertGreaterEqual(float(shipped[2]), 0.2)
                self.assertLessEqual(float(shipped[3]), 0.4)
                for bound in mirrored[2:4]:
                    self.assertLessEqual(abs(float(bound)), 0.025)
                self.assertEqual(
                    table[corner, "shipped-layout"][2:4], ("0.050", "0.100")
                )
                for bound in table[corner, "mirrored-layout"][2:4]:
                    self.assertLessEqual(abs(float(bound)), 0.025)
                # Every arm resolves on both sides once the input is large enough.
                for arm in sweep.ARMS:
                    self.assertIsNotNone(table[corner, arm][0], (arm, "low"))
                    self.assertIsNotNone(table[corner, arm][1], (arm, "high"))

    def test_replay_binds_each_corner_to_its_own_log(self):
        with TemporaryDirectory() as scratch:
            for name, change in (
                ("swapped", "swap"),
                ("short", "drop"),
                ("long", "extra"),
            ):
                with self.subTest(change=name):
                    kept = nine_corner_evidence(Path(scratch) / name)
                    logs = kept / "shipped"
                    a, b = logs / "ff_-40c_2.97v.log", logs / "ff_25c_3.30v.log"
                    if change == "swap":
                        a.rename(logs / "tmp.log")
                        b.rename(a)
                        (logs / "tmp.log").rename(b)
                    elif change == "drop":
                        a.write_text("\n".join(a.read_text().splitlines()[:-1]) + "\n")
                    else:
                        a.write_text(
                            a.read_text() + a.read_text().splitlines()[0] + "\n"
                        )
                    with self.assertRaisesRegex(ValueError, "log row"):
                        list(sweep.replay(kept))

    def test_read_checks_the_selected_grid_and_emits_its_samples(self):
        cli = [sys.executable, str(BENCH / "load_sweep.py")]
        for evidence, matching_flags, wrong_flags in (
            (EVIDENCE, ["--nominal"], []),
            (NINE, [], ["--nominal"]),
        ):
            with self.subTest(evidence=evidence.name), TemporaryDirectory() as scratch:
                root = Path(scratch)
                stage, output = root / "stage", root / "out"
                fabricate_run(evidence, stage, output)
                read = [*cli, "read", stage, output]
                self.assertEqual(
                    subprocess.check_output([*read, *matching_flags]),
                    (evidence / "samples.tsv").read_bytes(),
                )
                rejected = subprocess.run([*read, *wrong_flags], capture_output=True)
                self.assertNotEqual(rejected.returncode, 0)
                self.assertIn(
                    b"request differs from the planned mismatch-off grid",
                    rejected.stderr,
                )

    def test_unplanned_unit_lists_are_rejected_before_reduction(self):
        specs = sweep.corner_specs((sweep.NOMINAL,))
        with TemporaryDirectory() as scratch:
            request = sweep.build_arm(Path(scratch), "shipped", specs)
            units = request["x_gf180_sram_adapter"]["units"]
            for name, wrong in (
                ("short", units[:-1]),
                ("long", [*units, units[-1]]),
                ("reordered", [units[1], units[0], *units[2:]]),
            ):
                request["x_gf180_sram_adapter"]["units"] = wrong
                with (
                    self.subTest(name),
                    mock.patch.object(sweep.tc, "reduce_report") as reducer,
                    self.assertRaisesRegex(ValueError, "planned mismatch-off grid"),
                ):
                    sweep.reduce_arm(request, {}, Path(scratch), "shipped", specs)
                reducer.assert_not_called()

    def test_collect_keeps_what_replay_needs(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            fabricate_run(EVIDENCE, root / "stage", root / "out")
            kept = root / "kept"
            expected_hashes = Counter()
            for inc in (root / "out").glob("*/*/corner.inc"):
                canonical = inc.read_bytes()
                expected_hashes[canonical] += 1
                if inc.parents[1].name == "mirrored":
                    expanded = canonical.replace(b"$PDK_ROOT/", b"/opt/pdk/")
                    self.assertNotEqual(expanded, canonical)
                    inc.write_bytes(expanded)
                    expected_hashes[expanded] += 1
            read_log = sweep.da._read_log
            streamed = []

            def changes_on_repeat(paths):
                repeat = paths in streamed
                streamed.append(paths)
                if repeat:
                    return ""
                # Simulator chatter around every line, none of it a result line.
                chatter = "Note: solver chatter\n  quoted RESULT: x = 1\n"
                return chatter + "".join(
                    line + chatter for line in read_log(paths).splitlines(keepends=True)
                )

            read_bytes = Path.read_bytes
            included = []

            def includes_change_on_repeat(path):
                data = read_bytes(path)
                if path.name != "corner.inc" or not path.is_relative_to(root / "out"):
                    return data
                repeat = path in included
                included.append(path)
                if not repeat:
                    return data
                # Same canonical digest, different executed bytes.
                canonical = data.replace(b"/opt/pdk/", b"$PDK_ROOT/")
                moved = canonical.replace(b"$PDK_ROOT/", b"/moved/pdk/")
                self.assertNotEqual(moved, data)
                self.assertEqual(sweep.tc._as_requested(moved), canonical)
                return moved

            with (
                mock.patch.object(hashlib, "sha256", wraps=hashlib.sha256) as hashes,
                mock.patch.object(
                    Path,
                    "read_bytes",
                    autospec=True,
                    side_effect=includes_change_on_repeat,
                ),
                mock.patch.object(
                    Path, "read_text", autospec=True, side_effect=Path.read_text
                ) as reads,
                mock.patch.object(
                    sweep.da, "_read_log", side_effect=changes_on_repeat
                ),
                mock.patch.object(
                    sweep.tc,
                    "outcome_from_log",
                    side_effect=sweep.tc.outcome_from_log,
                ) as decisions,
                mock.patch.object(
                    sweep.da, "RESULT_RE", wraps=sweep.da.RESULT_RE
                ) as numeric,
            ):
                rows = sweep.collect(root / "stage", root / "out", kept)
            # Hash each executed include once, plus its portable form if it changed.
            hashed = Counter(call.args[0] for call in hashes.call_args_list if call.args)
            for data, count in expected_hashes.items():
                self.assertEqual(hashed[data], count, data)
            # One stream read per unit: graded, sampled and archived together.
            self.assertEqual(
                streamed,
                [
                    [root / "out" / arm / m["id"] / name for name in ("stdout.bin", "stderr.bin")]
                    for arm in sweep.ARMS
                    for m in sweep.manifest(["tt:25:3.30"])
                ],
            )
            # One decision parse per unit: the sweep reuses the reducer's.
            self.assertEqual(decisions.call_count, len(streamed))
            # One full-log numeric scan per unit: the decision and the
            # differential are read from the same matches.
            self.assertEqual(numeric.findall.call_count, len(streamed))
            numeric.finditer.assert_not_called()
            numeric.search.assert_not_called()
            # One include read per unit: what is hashed is what was verified.
            self.assertEqual(
                included,
                [
                    root / "out" / arm / m["id"] / "corner.inc"
                    for arm in sweep.ARMS
                    for m in sweep.manifest(["tt:25:3.30"])
                ],
            )
            # One decode per arm: what is archived is what was validated.
            self.assertEqual(
                [
                    call.args[0]
                    for call in reads.call_args_list
                    if call.args[0].name == "report.json"
                ],
                [root / "out" / arm / "report.json" for arm in sweep.ARMS],
            )

            table = sweep.sample_table(rows)
            self.assertEqual(table, (EVIDENCE / "samples.tsv").read_text())
            self.assertEqual((kept / "samples.tsv").read_text(), table)
            self.assertEqual(list(sweep.replay(kept)), rows)
            # Neither fixture path carries the original's PDK revision.
            inputs = json.loads((EVIDENCE / "inputs.json").read_text())
            inputs["pdk"]["version"] = None
            self.assertEqual(
                (kept / "inputs.json").read_bytes(),
                (json.dumps(inputs, indent=2) + "\n").encode(),
            )
            for arm in sweep.ARMS:
                self.assertEqual(
                    (kept / arm / "report.json").read_bytes(),
                    (EVIDENCE / arm / "report.json").read_bytes(),
                    msg=arm,
                )
                # Only the executed hash can differ from the retained log.
                original, collected = (
                    log_rows(folder, arm, sweep.NOMINAL) for folder in (EVIDENCE, kept)
                )
                self.assertEqual(len(collected), 43)
                for before, after in zip(original, collected):
                    staged = root / "out" / arm / before["id"] / "corner.inc"
                    self.assertEqual(
                        after["corner_inc_sha256"],
                        hashlib.sha256(staged.read_bytes()).hexdigest(),
                    )
                    after["corner_inc_sha256"] = before["corner_inc_sha256"]
                    self.assertEqual(after, before)
            # Evidence is append-only: an existing directory is refused.
            with self.assertRaisesRegex(ValueError, "already exists"):
                sweep.collect(root / "stage", root / "out", kept)

    def test_collect_keeps_each_corner_in_its_own_log(self):
        def files(folder):
            return sorted(
                p.relative_to(folder) for p in folder.rglob("*") if p.is_file()
            )

        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            fabricate_run(NINE, root / "stage", root / "out")
            kept = root / "kept"
            sweep.collect(root / "stage", root / "out", kept)
            # The two shared files, then a report and nine logs per arm.
            self.assertEqual(files(kept), files(NINE))
            self.assertEqual(len(files(kept)), 2 + len(sweep.ARMS) * (1 + 9))
            for rel in files(NINE):
                with self.subTest(file=rel.as_posix()):
                    expected = (NINE / rel).read_text()
                    if rel.suffix == ".log":
                        rows = log_rows(NINE, rel.parent.name, rel.stem)
                        self.assertEqual(len(rows), 43)
                        self.assertEqual({row["corner"] for row in rows}, {rel.stem})
                        # The fabricated run executes each canonical include,
                        # so only that hash differs from the retained record.
                        for row in rows:
                            canonical = row["canonical_corner_inc_sha256"]
                            self.assertNotEqual(row["corner_inc_sha256"], canonical)
                            row["corner_inc_sha256"] = canonical
                        expected = "".join(json.dumps(row) + "\n" for row in rows)
                    self.assertEqual((kept / rel).read_text(), expected)

    def test_collect_refuses_a_pin_matching_only_the_expanded_include(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            stage, output, kept = root / "stage", root / "out", root / "kept"
            fabricate_run(EVIDENCE, stage, output)
            request_file = stage / "shipped/shipped.json"
            request = json.loads(request_file.read_text())
            unit = request["x_gf180_sram_adapter"]["units"][0]
            base = output / "shipped"
            inc = base / unit["id"] / "corner.inc"
            expanded = inc.read_bytes().replace(b"$PDK_ROOT/", b"/opt/pdk/")
            inc.write_bytes(expanded)
            unit["corner_inc_sha256"] = hashlib.sha256(expanded).hexdigest()
            request_file.write_text(json.dumps(request))

            report = json.loads((base / "report.json").read_text())
            with mock.patch.object(
                sweep.tc, "_as_requested", wraps=sweep.tc._as_requested
            ) as normalize:
                result = sweep.tc.reduce_report(
                    sweep.FAMILY, request, report, outdir=base
                )
            self.assertEqual(result["overall"], "recorded")
            normalize.assert_not_called()
            with self.assertRaisesRegex(ValueError, "executed corner.inc differs"):
                sweep.collect(stage, output, kept)
            self.assertFalse(kept.exists())

    def test_collect_refuses_mixed_corner_grids_without_writing_evidence(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            stage = root / "stage"
            output = root / "out"
            fabricate_run(NINE, stage, output)
            fabricate_run(EVIDENCE, root / "nominal", root / "nominal-out")
            shutil.copyfile(
                root / "nominal" / "shipped" / "shipped.json",
                stage / "shipped" / "shipped.json",
            )
            shutil.rmtree(output / "shipped")
            shutil.copytree(root / "nominal-out" / "shipped", output / "shipped")

            kept = root / "kept"
            with self.assertRaisesRegex(ValueError, "arms ran at different corners"):
                sweep.collect(stage, output, kept)
            self.assertFalse(kept.exists())

    def test_collect_refuses_different_arm_inputs_before_writing_evidence(self):
        for mismatch in ("pdk", "sha256"):
            with self.subTest(mismatch=mismatch), TemporaryDirectory() as scratch:
                root = Path(scratch)
                stage, output, kept = root / "stage", root / "out", root / "kept"
                fabricate_run(EVIDENCE, stage, output)
                arm = output / "mirrored"
                if mismatch == "pdk":
                    pdk_root = f"/opt/pdk/versions/{sweep.tc.PDK_PIN}"
                    for inc in arm.glob("*/corner.inc"):
                        inc.write_text(inc.read_text().replace("$PDK_ROOT", pdk_root))
                else:
                    init = (sweep.da.SPICEINIT_TEXT + "\n").encode()
                    for path in arm.glob("*/.spiceinit"):
                        path.write_bytes(init)
                    request_path = stage / "mirrored/mirrored.json"
                    request = json.loads(request_path.read_text())
                    meta = request["x_gf180_sram_adapter"]
                    meta["spiceinit_sha256"] = hashlib.sha256(init).hexdigest()
                    request_path.write_text(json.dumps(request))

                with self.assertRaisesRegex(
                    ValueError, "arms ran on different PDKs or inputs"
                ):
                    sweep.collect(stage, output, kept)
                self.assertFalse(kept.exists())

    def test_collect_refuses_an_unrecorded_run(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            fabricate_run(EVIDENCE, root / "stage", root / "out")
            report = root / "out" / "shipped" / "report.json"
            data = json.loads(report.read_text())
            data["units"][0]["status"] = "error"
            data["units"][0]["exit_code"] = 1
            report.write_text(json.dumps(data, indent=2) + "\n")
            with self.assertRaisesRegex(ValueError, "shipped:"):
                sweep.collect(root / "stage", root / "out", root / "kept")
            self.assertFalse((root / "kept" / "shipped").exists())

    def test_collect_refuses_an_unverified_deck_digest_without_writing_evidence(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            fabricate_run(EVIDENCE, root / "stage", root / "out")
            report = root / "out" / "shipped" / "report.json"
            original = report.read_text()
            for digest, error in (
                (None, "deck_sha256 not reported"),
                ("0" * 64, "deck bytes differ"),
            ):
                with self.subTest(digest=digest):
                    data = json.loads(original)
                    data["units"][0]["deck_sha256"] = digest
                    report.write_text(json.dumps(data, indent=2) + "\n")
                    with self.assertRaisesRegex(ValueError, error):
                        sweep.collect(root / "stage", root / "out", root / "kept")
                    self.assertFalse((root / "kept").exists())

    def test_kept_reports_carry_no_host_paths(self):
        original = (EVIDENCE / "shipped/report.json").read_text()
        report = json.loads(original)
        report["outdir"] = "/home/someone/run/shipped"
        report["environment"]["ngspice_binary"] = "/usr/local/bin/ngspice"
        report["units"][0]["host_resolved"] = [
            "/opt/pdk/versions/f6eeac7d/gf180mcuD/libs.tech/ngspice/sm141064.ngspice"
        ]
        report["environment"]["remote"] = {
            "worker_environment": {
                "simulator": {"selected_path": "/usr/local/bin/ngspice"},
                "pdk": {"root": "/opt/pdk", "stamp_text": None},
            }
        }
        kept = sweep.portable(report)
        self.assertEqual(
            kept["environment"].pop("remote"),
            {
                "worker_environment": {
                    "simulator": {"selected_path": "ngspice"},
                    "pdk": {"root": "$PDK_ROOT", "stamp_text": None},
                }
            },
        )
        text = json.dumps(kept)
        self.assertEqual(text, json.dumps(json.loads(original)))
        self.assertNotIn("/opt/pdk", text)
        self.assertNotIn("/home/someone", text)

        # The original report is left as it was; only the kept copy is portable.
        self.assertEqual(report["outdir"], "/home/someone/run/shipped")

    def test_retained_reports_and_inputs_use_portable_paths(self):
        inputs = json.loads((EVIDENCE / "inputs.json").read_text())
        self.assertNotIn("pdk_root", inputs)
        for arm in ("pilot", *sweep.ARMS):
            with self.subTest(arm=arm, evidence="nominal"):
                report = json.loads((EVIDENCE / arm / "report.json").read_text())
                self.assertEqual(report["outdir"], {"scope": "external", "path": None})
                self.assertEqual(report["environment"]["ngspice_binary"], "ngspice")
                for unit in report["units"]:
                    self.assertEqual(
                        unit["host_resolved"], [f"$PDK_ROOT/{sweep.da.MODEL_REL}"]
                    )
        for arm in sweep.ARMS:
            with self.subTest(arm=arm, evidence="nine corners"):
                text = (NINE / arm / "report.json").read_text()
                self.assertNotIn("/opt/pdk", text)
                self.assertNotIn("/usr/local", text)
                report = json.loads(text)
                self.assertEqual(report["outdir"], {"scope": "external", "path": None})
                self.assertEqual(report["environment"]["ngspice_binary"], "ngspice")
                for unit in report["units"]:
                    self.assertEqual(
                        unit["host_resolved"], [f"$PDK_ROOT/{sweep.da.MODEL_REL}"]
                    )

    def test_replay_rejects_a_different_include_or_pdk_revision(self):
        with TemporaryDirectory() as scratch:
            copied = Path(scratch) / "evidence"
            shutil.copytree(EVIDENCE, copied)
            log = copied / "shipped" / f"{sweep.NOMINAL}.log"
            rows = log.read_text().splitlines()
            first, second = map(json.loads, rows[:2])
            first["canonical_corner_inc_sha256"] = second["canonical_corner_inc_sha256"]
            rows[0] = json.dumps(first)
            log.write_text("\n".join(rows) + "\n")
            with self.assertRaisesRegex(ValueError, "canonical corner.inc differs"):
                list(sweep.replay(copied))

            shutil.copyfile(EVIDENCE / "shipped" / log.name, log)
            inputs = copied / "inputs.json"
            shared = json.loads(inputs.read_text())
            shared["pdk"]["version"] = "unverified"
            inputs.write_text(json.dumps(shared))
            with self.assertRaisesRegex(ValueError, "recorded PDK"):
                list(sweep.replay(copied))

            del shared["pdk"]["version"]
            inputs.write_text(json.dumps(shared))
            with self.assertRaisesRegex(ValueError, "recorded PDK"):
                list(sweep.replay(copied))

            shared["pdk"]["version"] = None
            inputs.write_text(json.dumps(shared))
            self.assertEqual(
                sweep.sample_table(list(sweep.replay(copied))),
                (EVIDENCE / "samples.tsv").read_text(),
            )

    def test_unresolved_samples_only_constrain_analog_balance(self):
        rows = [
            sweep.Sample("tt", "arm", str(v), diff, decision)
            for v, diff, decision in (
                (-0.1, -1.0, "low"),
                (0.0, -0.2, "unresolved"),
                (0.05, 0.1, "unresolved"),
                (0.2, 1.1, "high"),
            )
        ]
        self.assertEqual(sweep.bounds(iter(rows)), ("-0.1", "0.2", "0.0", "0.05", 2))
        self.assertEqual(sweep.bounds(rows[1:3]), (None, None, "0.0", "0.05", 2))

    def test_equal_numeric_bounds_keep_their_spelling(self):
        rows = [
            sweep.Sample("tt", "arm", "0.1", 1.0, "high"),
            sweep.Sample("tt", "arm", "0.10", -1.0, "low"),
        ]
        self.assertEqual(sweep.bounds(rows), ("0.10", "0.1", "0.10", "0.1", 0))

    def test_bounds_reject_interleaved_decisions_or_signs(self):
        for decisions, signs in (
            (("high", "low"), (-1.0, 1.0)),
            (("low", "high"), (1.0, -1.0)),
        ):
            with self.subTest(decisions=decisions, signs=signs):
                rows = [
                    sweep.Sample("tt", "arm", "0", signs[0], decisions[0]),
                    sweep.Sample("tt", "arm", "1", signs[1], decisions[1]),
                ]
                with self.assertRaisesRegex(ValueError, "tt arm: multiple transitions"):
                    sweep.bounds(iter(rows))


if __name__ == "__main__":
    unittest.main()
