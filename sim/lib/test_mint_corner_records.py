#!/usr/bin/env python3
"""Offline tests for sim/lib/mint_corner_records.py.

Each run is a stub: a real request, a made-up `klt sim` report, and the grading
`deck_adapter.py reduce` gives it. No stub value is a measurement.

Run: python3 sim/lib/test_mint_corner_records.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "sim" / "lib"), str(REPO / "scripts"), str(REPO / "scripts" / "ci")]

import check_evidence_format  # noqa: E402
import deck_adapter as da  # noqa: E402
import mint_corner_records as mcr  # noqa: E402
import render_signoff_table as signoff  # noqa: E402
import store_artifacts  # noqa: E402

SCH, EXT = "pex-write-margin-schematic", "pex-write-margin-extracted"
CORNERS = [(p, t, v) for p in ("ff", "tt", "ss") for t in ("-40", "25", "125") for v in ("2.97", "3.30", "3.63")]
IDS = [f"{p}_{t}c_{v}v" for p, t, v in CORNERS]
TT = "tt_25c_3.30v"
RID = "20261117-180000-abc1234"
CLAIMS = {  # as the committed records have them
    "read-snm": "spec/sram.md Characterization -- read SNM",
    "hold-snm": "spec/sram.md Characterization -- hold SNM",
    "write-margin": "spec/sram.md Characterization -- write margin (write trip voltage)",
    "read-access": "spec/sram.md Characterization -- read access time (bit-line differential proxy)",
    "write-access": "spec/sram.md Characterization -- write access time",
}
RECORD = """\
# Record {rid}

- **Record ID**: {rid}
- **Claim**: test claim
- **Netlist provenance**: {word} (`sim/pex/write-margin/testbench/{tb}`, DUT per `{dut}` at `abc1234`)
- **PDK**: `gf180mcuD`, open_pdks `f6eeac7` (issue #173 pin, `sim/lib/pdk_pin.txt`)
- **Run**: `klt sim` deck mode on the batch fleet (#230 cutover path), job `job-1` (ngspice 47, `ami-1`); pinned \
run-directory `.spiceinit` staged per unit (issue #338, sha256 `{init}`; spec/environment-pin-decision.md)
- **Corner matrix run**:
  - Process: ff tt ss
  - Temperature: -40 25 125 C
  - Supply: 2.97 3.30 3.63 V
  - (27 corner points total -- full process x temp x supply matrix, per spec/sram.md's ratified corner set)
- **Statistical convention**: N/A (corner-matrix claim, not a distribution claim)
- **Result**:
{rows}
  - **Overall: {overall}
- **Links**:
  - Testbench: `sim/pex/write-margin/testbench/{tb}`
  - Netlist snapshot: `sim/pex/write-margin/netlist-snapshots/{rid}.spice`
  - Raw logs: stored in the fleet artifact store, not committed (issue #262) -- \
`manifests/artifacts/{family}-{rid}.manifest.json`, names `{family}/{rid}/corners/<corner-id>.log` (manifests/README.md)
- **Timestamp / author**: 2026-11-17T18:00:00Z, agent-builder
- **Supersedes**: {supersedes}
"""
RECORDED = ("recorded** -- all 27 corners produced a measured result; see sim/README.md for how to interpret "
            "sign-off against spec/sram.md's positive-margin requirement.")
OPEN = ("OPEN** -- at least one corner did not produce a valid measured result (see per-corner notes above); per "
        "spec/sram.md's Signoff definition this corner is recorded as an open result, not dropped from the corner set.")


class Run:
    """A scratch repo root with one family's testbench, and a stub run of its decks."""

    def __init__(self, tmp, family, *, open_=(), layout="{cid}/{stream}.bin", declare=True, eol=b"\n"):
        exp, self.tb, (kind, datafile, _label), staged = da.FAMILIES[family]
        self.family, self.root = family, Path(tempfile.mkdtemp(dir=tmp))
        self.exp, self.units, self.store = self.root / exp, self.root / "units", self.root / "store"
        for rel in (f"{exp}/testbench/{self.tb}", *staged):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / rel, self.root / rel)
        self.source = self.exp / "testbench" / self.tb
        self.source.write_bytes(self.source.read_bytes().replace(b"\n", eol))
        self.request = da.build_request(family, self.root / "stage", repo_root=self.root)
        units = []
        for i, cid in enumerate(IDS):
            rel = {s: layout.format(cid=cid, stream=s) for s in ("stdout", "stderr")}
            text = {"stdout": f"RESULT: write_trip_voltage_v = {1 + i / 100}\nRESULT: write_vdd_v = 3.3\n".encode(),
                    "stderr": b"not UTF-8: \xff\n"}
            if kind == "snm" or cid in open_:
                text["stdout"] = b"no result\n"
            for s in rel:
                (self.units / rel[s]).parent.mkdir(parents=True, exist_ok=True)
                (self.units / rel[s]).write_bytes(text[s])
            if kind == "snm" and cid not in open_:
                (self.units / cid / datafile).write_text("".join(f"{x / 10} {1 - x / 10}\n" for x in range(6)))
            units.append({"id": cid, "status": "pass", "exit_code": 0, "timed_out": False, "missing_outputs": [],
                          "deck_sha256": self.request["x_gf180_sram_adapter"]["composed_deck_sha256"],
                          **(rel if declare else {})})
        self.report = {"mode": "decks", "status": "pass", "unit_count": 27, "units": units, "environment": {
            "engine_version": "47", "remote": {"job_id": "job-1", "ami_id": "ami-1"}}}
        ids, sha = da.expected_from_request(family, self.request)
        self.reduced = da.reduce_report(family, self.report, outdir=self.units, expected_ids=ids,
                                        expected_deck_sha256=sha)

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def mint(self, **changed):
        args = {"family": self.family, "reduced": self.reduced, "request": self.request, "report": self.report,
                "unit_dir": self.units, "corner_logs_to": self.store, "repo_root": self.root,
                "claim": None if self.family in CLAIMS else "test claim", **changed}
        return mcr.mint_record(**args)


class Mint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        pdk = {"variant": "gf180mcuD", "version": "f6eeac7"}
        self.addCleanup(patch.stopall)
        patch.object(mcr, "pdk_identity", return_value=pdk).start()
        self.git = patch.object(mcr, "git_short_sha", return_value="abc1234").start()
        self.clock = patch.object(mcr, "datetime").start()
        self.clock.now.side_effect = lambda tz: datetime(2026, 11, 17, 18, 0, 0, tzinfo=tz)
        patch("sys.stdout", io.StringIO()).start()

    def test_whole_record(self):
        rows = [f"  - **{cid}**: RESULT: write_trip_voltage_v = {1 + i / 100};RESULT: write_vdd_v = 3.3;"
                for i, cid in enumerate(IDS)]
        open_rows = [f"  - **{TT}**: OPEN -- no RESULT line captured (engine exit 0); see the corner log under corners/"
                     if cid == TT else row for cid, row in zip(IDS, rows)]
        none = "(none -- first record for this claim)"
        for family, word, tb, dut, open_, want, overall, old in (
            (SCH, "schematic", "tb_write_margin_schematic.spice", "sim/pex/access-time/dut/bitcell_6t_subckt.spice",
             (), rows, RECORDED, ""),
            (EXT, "extracted", "tb_write_margin_extracted.spice", "sim/pex/write-margin/dut/extracted-netlist.spice",
             (TT,), open_rows, OPEN, "20260822-093435-fc6ce30 (why)"),
        ):
            with self.subTest(family):
                run = Run(self.tmp, family, open_=open_)
                md = run.mint(supersedes=old)
                self.assertEqual(md, run.exp / "records" / f"{RID}.md")
                self.assertEqual(md.read_text(), RECORD.format(
                    rid=RID, word=word, tb=tb, dut=dut, rows="\n".join(want), overall=overall, family=family,
                    init=run.request["x_gf180_sram_adapter"]["spiceinit_sha256"], supersedes=old or none))
                self.assertEqual(signoff.parse_record(md)[TT], "OPEN" if open_ else
                                 {"write_trip_voltage_v": 1.13, "write_vdd_v": 3.3})

    def test_gaps_in_a_run_are_named(self):
        run = Run(self.tmp, SCH, open_=(TT,))
        del run.report["environment"]
        run.reduced["corners"][IDS.index(TT)]["reasons"] = ["timed out", "no result"]
        text = run.mint().read_text()
        self.assertIn("job `unknown` (ngspice unknown, `unknown`)", text)
        self.assertIn(f"  - **{TT}**: OPEN -- timed out; no result; see", text)
        self.assertIn("overall: OPEN (27 corners, 1 open)\n", sys.stdout.getvalue())

    def test_files_and_logs(self):
        """The logs go to the stored folder under the names the record gives."""
        for kw in ({}, {"declare": False}, {"layout": "u/{cid}/{stream}.txt"}):
            with self.subTest(**kw):
                run = Run(self.tmp, SCH, **kw)
                before = run.files()
                run.mint()
                new = {k: v for k, v in run.files().items() if k not in before}
                exp = "sim/pex/write-margin"
                committed = {f"{exp}/records/{RID}.md", f"{exp}/netlist-snapshots/{RID}.spice"}
                self.assertEqual(set(new) - committed, {f"store/corners/{cid}.log" for cid in IDS})
                self.assertEqual([check_evidence_format.raw_run_output_kind(p) for p in committed], [None, None])
                self.assertEqual({p.relative_to(run.store).as_posix() for p in store_artifacts.stage_files(run.store)},
                                 {f"corners/{cid}.log" for cid in IDS})
                for i, (cid, (p, t, v)) in enumerate(zip(IDS, CORNERS)):
                    self.assertEqual(new[f"store/corners/{cid}.log"].decode(), (
                        f"RESULT: write_trip_voltage_v = {1 + i / 100}\nRESULT: write_vdd_v = 3.3\nnot UTF-8: \ufffd\n"
                        f"=== corner: {cid} (process={p} temp={t}C vdd={v}V) ===\n=== ngspice exit status: 0 ===\n"))

    def test_snapshot_is_the_deck_that_ran_with_its_line_endings(self):
        for eol in (b"\n", b"\r\n"):
            run = Run(self.tmp, SCH, eol=eol)
            run.mint()
            deck = (run.exp / "netlist-snapshots" / f"{RID}.spice").read_bytes()
            self.assertEqual(deck, run.source.read_bytes().replace(b"@@REPO_ROOT@@", b"."))
            self.assertEqual(deck, (run.root / "stage" / "units" / TT / run.tb).read_bytes())
            self.assertEqual(deck.count(eol), deck.count(b"\n"))

    def test_each_ratified_family_gets_its_claim_and_the_rollup_finds_it(self):
        self.assertEqual(mcr.FAMILY_CLAIMS, CLAIMS)
        for family, claim in CLAIMS.items():
            with self.subTest(family):
                run = Run(self.tmp, family, open_=("ss_125c_3.63v",))
                md = run.mint(claim=claim if family == "read-snm" else None)
                self.assertIn(f"\n- **Claim**: {claim}\n", md.read_text())
                fragment = signoff.RECORD_CLAIMS[family][1]
                self.assertEqual(signoff.latest_record_for_claim(run.exp / "records", fragment).path, md)
                if da.FAMILIES[family][2][0] != "snm":
                    continue
                _kind, datafile, label = da.FAMILIES[family][2]
                lines = [f"RESULT: {label}{part}_v = -0.100000" for part in ("_lobe_low", "_lobe_high", "")]
                self.assertIn(f"  - **{TT}**: {';'.join(lines)};\n", md.read_text())
                for cid, text in ((TT, "\n".join(lines)), ("ss_125c_3.63v", f"RESULT-ERROR: {label} -- expected "
                                                           f"data file {datafile} not produced")):
                    log = (run.store / "corners" / f"{cid}.log").read_text()
                    self.assertEqual(log.partition("=== ngspice exit status: 0 ===\n")[2], text + "\n")

    def test_refusals_write_nothing(self):
        run, other = Run(self.tmp, SCH), Run(self.tmp, EXT)
        meta = "x_gf180_sram_adapter"

        def request(**changed):
            return {**run.request, meta: {**run.request[meta], **changed}}

        def reduced(**changed):
            return {**run.reduced, **changed}

        graded, units = run.reduced["corners"], run.report["units"]
        outside = copy.deepcopy(run.report)
        outside["units"][0]["stdout"] = "../x"
        bounded = da.build_request(SCH, run.root / "one", repo_root=run.root, corner_specs=["tt:25:3.30"])
        campaign = da.build_mc_request("write-margin", run.root / "mc", ["tt:25:3.30", "ff:125:2.97"],
                                       n=2, n_control=1, n_nc=1, seed=1)
        before = run.files()
        for why, changed in (
            ("Monte Carlo", {"request": campaign}),
            ("request is for family", {"request": other.request}),
            ("request is for family None", {"request": {}}),
            ("full-grid", {"request": bounded}),
            ("reduced report is for family", {"reduced": reduced(family=EXT)}),
            ("coverage errors", {"reduced": reduced(coverage_errors=["missing"])}),
            ("does not pin", {"reduced": reduced(expected_deck_sha256="0" * 64)}),
            ("full ratified corner grid", {"reduced": reduced(expected=IDS[:1])}),
            ("graded entry", {"reduced": reduced(corners=graded[:-1])}),
            ("graded entry", {"reduced": reduced(corners=[graded[1], *graded[1:]])}),
            ("graded entry", {"reduced": reduced(corners=graded[::-1])}),
            ("deck-list", {"report": {**run.report, "mode": "engines"}}),
            ("deck-list", {"report": {"mode": "decks"}}),
            ("no unit", {"report": {**run.report, "units": units[1:]}}),
            ("resolves outside", {"report": outside}),
            ("stdout.bin missing", {"unit_dir": run.root / "none"}),
            ("raw lost missing", {"report": {**run.report, "units": [{**units[0], "stderr": "lost"}, *units[1:]]}}),
            ("no longer composes", {"request": request(composed_deck_sha256="f" * 64),
                                    "reduced": reduced(expected_deck_sha256="f" * 64)}),
            ("pass --claim", {"claim": None}),
            ("FAMILY_CLAIMS owns", {**{k: getattr(Run(self.tmp, "write-margin"), k) for k in
                                       ("family", "request", "reduced", "report")}, "claim": "reworded"}),
        ):
            with self.subTest(why), self.assertRaisesRegex(ValueError, why):
                run.mint(**changed)
        for name in ("pdk_identity", "git_short_sha"):
            with patch.object(mcr, name, side_effect=SystemExit("no identity")), self.assertRaises(SystemExit):
                run.mint()
        self.assertEqual(run.files(), before)
        self.assertEqual([p for p in (run.store, run.exp / "records") if p.exists()], [])

    def test_a_record_is_never_overwritten(self):
        for taken in (f"sim/pex/write-margin/records/{RID}.md",
                      f"sim/pex/write-margin/netlist-snapshots/{RID}.spice", "store/corners/x.log"):
            with self.subTest(taken):
                run = Run(self.tmp, SCH)
                (run.root / taken).parent.mkdir(parents=True)
                (run.root / taken).write_text("first")
                before = run.files()
                with self.assertRaisesRegex(ValueError, "already exists"):
                    run.mint()
                self.assertEqual(run.files(), before)

    def test_command_line(self):
        """Also: the ID, sha and timestamp come from one clock read and one lookup (#2188)."""
        run = Run(self.tmp, SCH)
        args = [SCH]
        for flag, data in (("", run.reduced), ("--request", run.request), ("--report", run.report)):
            path = run.root / f"in{flag}.json"
            path.write_text(json.dumps(data))
            args += [*filter(None, [flag]), str(path)]
        args += ["--unit-dir", str(run.units), "--claim", "test claim", "--supersedes", "old (why)"]
        with patch.object(mcr, "REPO_ROOT", run.root), contextlib.redirect_stdout(io.StringIO()) as out:
            with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                mcr.main(args)  # the logs need a stored folder
            self.assertIn("--corner-logs-to", err.getvalue())
            self.assertEqual(mcr.main([*args, "--corner-logs-to", str(run.store)]), 0)
        self.assertEqual(out.getvalue().splitlines(), [
            f"Wrote 27 corner logs under {run.store}/corners",
            f"Wrote netlist snapshot: {run.exp}/netlist-snapshots/{RID}.spice",
            f"Wrote record: {run.exp}/records/{RID}.md",
            "overall: recorded (27 corners, 0 open)", f"record-id: {RID}"])
        text = (run.exp / "records" / f"{RID}.md").read_text()
        for line in ("- **Claim**: test claim", "- **Supersedes**: old (why)"):
            self.assertIn(f"\n{line}\n", text)
        self.assertEqual((self.clock.now.call_count, self.git.call_count), (1, 1))


class Identity(unittest.TestCase):
    """A lookup that fails must refuse: a record cannot be corrected later."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def refusal(self, lookup, **env):
        with patch.dict(os.environ, env), self.assertRaises(SystemExit) as raised:
            lookup()
        return str(raised.exception)

    def test_pdk_must_be_the_pinned_one(self):
        pin = (REPO / "sim" / "lib" / "pdk_pin.txt").read_text().strip()
        drifted = "deadbeef" * 5
        for version in (pin, drifted):
            ngspice = self.tmp / version / "gf180mcuD" / "libs.tech" / "ngspice"
            ngspice.mkdir(parents=True)
            for name in ("sm141064.ngspice", "design.ngspice"):
                (ngspice / name).write_text("*\n")
            (self.tmp / version / "gf180mcuD" / "SOURCES").write_text(f"open_pdks {version}\n")
        with patch.dict(os.environ, GF180_PDK_PATH=str(self.tmp / pin / "gf180mcuD")):
            self.assertEqual(mcr.pdk_identity(), {
                "variant": "gf180mcuD", "version": pin, "design_inc_rel": "libs.tech/ngspice/design.ngspice",
                "model_file_rel": "libs.tech/ngspice/sm141064.ngspice"})
        message = self.refusal(mcr.pdk_identity, GF180_PDK_PATH=str(self.tmp / drifted / "gf180mcuD"))
        for part in ("PDK revision mismatch", drifted, pin):
            self.assertIn(part, message)
        self.assertIn("libs.tech/ngspice", self.refusal(mcr.pdk_identity, GF180_PDK_PATH=str(self.tmp / "none")))

    def test_git_and_klt_must_answer(self):
        for lookup in (mcr.git_short_sha, mcr.new_record_id):
            self.assertIn("not a git repository", self.refusal(lookup, GIT_DIR=str(self.tmp / "none")))
        klt = self.tmp / "klt"
        for body, why in (("echo half; echo broken >&2; exit 3", "(exit 3): broken"), ("exit 0", "gave no identity")):
            klt.write_text(f"#!/usr/bin/env sh\n{body}\n")
            klt.chmod(0o755)
            self.assertIn(why, self.refusal(lambda: mcr.klt_version(str(klt))))
        klt.write_text('#!/usr/bin/env sh\necho "klt 1.2.3 $*"\n')
        self.assertEqual(mcr.klt_version(str(klt)), "klt 1.2.3 --version")
        with patch.dict(os.environ, KLT=str(klt)):
            self.assertEqual(mcr.klt_version(), "klt 1.2.3 --version")
        head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
        sha = mcr.git_short_sha()
        self.assertTrue(7 <= len(sha) < 40 and head.stdout.startswith(sha), sha)

    def test_record_id_and_stored_file_names(self):
        now = datetime(2026, 11, 17, 18, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(mcr.new_record_id(now=now, git_sha="abc1234"), RID)
        self.assertEqual(mcr.stored_run_files(Path("r"), SCH, RID), [
            Path(f"r/manifests/artifacts/{SCH}-{RID}{end}") for end in (".manifest.json", ".summary.md")])


if __name__ == "__main__":
    unittest.main()
