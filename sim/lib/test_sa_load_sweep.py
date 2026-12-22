"""Circuit and readout contracts for the mismatch-off load sweep."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

BENCH = Path(__file__).resolve().parents[1] / "sa-offset/testbench"
EVIDENCE = BENCH.parent / "corners/20261221-233034-48a1ce9b"
sys.path.insert(0, str(BENCH))
import load_sweep as sweep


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
                list(sweep.replay_nominal(swapped))

    def test_retained_reports_and_inputs_use_portable_paths(self):
        inputs = json.loads((EVIDENCE / "inputs.json").read_text())
        self.assertNotIn("pdk_root", inputs)
        for arm in ("pilot", *sweep.ARMS):
            with self.subTest(arm=arm):
                report = json.loads((EVIDENCE / arm / "report.json").read_text())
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
                list(sweep.replay_nominal(copied))

            shutil.copyfile(EVIDENCE / "shipped" / log.name, log)
            inputs = copied / "inputs.json"
            shared = json.loads(inputs.read_text())
            shared["pdk"]["version"] = "unverified"
            inputs.write_text(json.dumps(shared))
            with self.assertRaisesRegex(ValueError, "recorded PDK"):
                list(sweep.replay_nominal(copied))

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
        self.assertEqual(sweep.bounds(rows), ("-0.1", "0.2", "0.0", "0.05", 2))
        self.assertEqual(sweep.bounds(rows[1:3]), (None, None, "0.0", "0.05", 2))


if __name__ == "__main__":
    unittest.main()
