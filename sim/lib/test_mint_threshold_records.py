#!/usr/bin/env python3
"""Offline tests for sim/lib/mint_threshold_records.py, which writes the offset records.

No ngspice, PDK or fleet, and `klt` is a stub that answers from files. One test
writes the committed record again from its own committed documents and reports.
The others use a small stub run, graded by the real `threshold_campaign.py
reduce`. Nothing here is physical evidence.

Run: python3 sim/lib/test_mint_threshold_records.py   (or via `npm run test`)
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import shlex
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deck_adapter as da  # noqa: E402
import mint_threshold_records as mt  # noqa: E402
import threshold_campaign as tc  # noqa: E402

EXP, STORED = "sim/sa-offset", "manifests/artifacts"
TB = "sim/sa-offset/testbench/tb_sa_offset.spice"
DECK = (mt.REPO_ROOT / TB).read_text()
COMMITTED = mt.REPO_ROOT / "sim/sa-offset/mc"
RID = "20261221-195243-52c52c32"
SUFFIX = {"mm": "", "nc": ".negative-control", "ctrl": ".determinism-control"}
TT, SS, FF = "tt_25c_3.30v", "ss_125c_3.63v", "ff_125c_3.63v"  # FF is outside the planned nine
STUB_KLT = """#!/usr/bin/env python3
import os, sys
from pathlib import Path
here, args = Path(__file__).parent, sys.argv[1:]
if args == ["--version"]:
    sys.exit(print("klt stub"))
with (here / "calls").open("a") as calls:
    print(os.getcwd(), *args, file=calls)
sys.stdout.write((here / (Path(args[1]).stem + (".json" if args[2:] == ["--format", "json"] else ".txt"))).read_text())
"""


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def snapshot(root):
    """Every file with its bytes, and every directory, so that an empty one shows."""
    return files(root), {p for p in root.rglob("*") if p.is_dir()}


def fit(mu=0.25, sigma=0.03, **edits):
    return {"status": "ok", "mu": mu, "sigma": sigma, "mu_ci": {"lower": mu - 0.01, "upper": mu + 0.01},
            "sigma_ci": {"lower": sigma * 0.8, "upper": sigma * 1.25}, **edits}


def row(name, a_fit, p_value=0.5, n=10, errored=0):
    return {"name": name, "n_samples": n, "excluded": {"errored": errored}, "fit": a_fit,
            "goodness_of_fit": {"p_value": p_value}}


def stub_run(tmp, **build):
    """`(request, reduction)` of a run with two draws a level at TT, SS and FF. The SS control draws have no decision at
    0.20 V and disagree at 0.35 V. One of the two FF control draws has no decision at 0.20 V."""
    request = tc.build_request(
        "sa-offset", tmp / "stage", ["tt:25:3.30", "ss:125:3.63", "ff:125:3.63"], tc.parse_levels(["0.20", "0.35"]),
        n=2, n_control=2, n_nc=2, nc_mismatch_scale=3.0, seed=7, **build)
    plan, units = request["x_gf180_sram_adapter"], []
    for m in plan["units"]:
        unit = tmp / "stage/units" / m["id"]
        high, odd = m["stimulus"] > 0.3, (m["corner_id"], m["kind"]) == (SS, "ctrl")
        unresolved = not high and (odd or (m["corner_id"], m["kind"], m["index"]) == (FF, "ctrl", 1))
        (unit / "stdout").write_text("RESULT-ERROR: unresolved\n" if unresolved else
                                     f"RESULT: sa_decided_high = {int(high and not (odd and m['index']))}\n")
        (unit / "stderr").write_text("")
        units.append({"id": m["id"], "status": "pass", "exit_code": 0, "timed_out": False, "missing_outputs": [],
                      "stdout": f"{m['id']}/stdout", "stderr": f"{m['id']}/stderr",
                      "deck_sha256": plan["composed_deck_sha256"]})
    outdir = tmp / "stage/units"
    report = {"mode": "decks", "status": "pass", "units": units, "outdir": str(outdir)}
    return request, tc.reduce_report("sa-offset", request, report, outdir=outdir)


class MintThresholdRecords(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.tree = self.tmp / "tree"
        self.mc = self.tree / "sim/sa-offset/mc"
        (self.tree / TB).parent.mkdir(parents=True)
        (self.tree / TB).write_text(DECK)
        self.klt = self.tmp / "klt"
        self.klt.write_text(STUB_KLT)
        self.klt.chmod(0o755)
        self.request, self.reduced = stub_run(self.tmp)

    def answer(self, rid="r", **reports):
        """Let the stub klt answer for record `rid`, with `{"corners": []}` for a kind not given."""
        for kind, suffix in SUFFIX.items():
            (self.tmp / f"{rid}{suffix}.json").write_text(json.dumps(reports.get(kind, {"corners": []})))
            (self.tmp / f"{rid}{suffix}.txt").write_text(f"{kind} text\n")

    def mint(self, reduced, rid="r", **options):
        options = {"timestamp": "T", "git_sha": "G", "author": "A", "klt": str(self.klt), "repo_root": self.tree, **options}
        mt.mint(reduced, "sim/sa-offset", self.mc / "yield-reports", self.mc / "records", self.mc / "samples",
                record_id=rid, **options)
        return (self.mc / f"records/{rid}.md").read_text()

    def refuses(self, reduced, *needles, **options):
        before = snapshot(self.tree)
        with self.assertRaises(SystemExit) as refusal:
            self.mint(reduced, **options)
        for needle in needles:
            self.assertIn(needle, str(refusal.exception))
        self.assertEqual(snapshot(self.tree), before)

    def edited(self, **provenance):
        return {**self.reduced, "provenance": {**self.reduced["provenance"], **provenance}}

    def test_the_committed_record_is_written_again(self):
        """Every table, note, command and report of the record on file comes out byte for byte. `changed` lists what
        the writer has said differently since. Seeds and error reasons are not committed, so those are stand-ins."""
        docs = {kind: json.loads((COMMITTED / f"samples/{RID}{suffix}.json").read_text()) for kind, suffix in SUFFIX.items()}
        stimuli = sorted({r["stimulus"] for r in docs["mm"]["corners"][0]["records"]})
        corners = [{"corner_id": corner["name"], "kinds": {kind: {"levels": [
            {"level_index": i, "stimulus": s, "samples": [
                {"index": n, "seed": 1, "outcome": r.get("outcome"), "error": r.get("status")}
                for n, r in enumerate(r for r in doc["corners"][c]["records"] if r["stimulus"] == s)]}
            for i, s in enumerate(stimuli)]} for kind, doc in docs.items()}}
            for c, corner in enumerate(docs["mm"]["corners"])]
        old = (COMMITTED / f"records/{RID}.md").read_text()
        # This record's own files: a later campaign adds its files to the same directories.
        names = [name for suffix in SUFFIX.values() for name in (
            f"samples/{RID}{suffix}.json", f"yield-reports/{RID}{suffix}.json", f"yield-reports/{RID}{suffix}.txt")]
        wanted = {name: (COMMITTED / name).read_bytes() for name in names}
        for name, data in wanted.items():
            if name.startswith("yield-reports"):
                (self.tmp / Path(name).name).write_bytes(data)
        self.klt.write_text(STUB_KLT.replace("klt stub", "klt 0.10.10.dev246+gee6e74a21e78"))
        pin = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
        reduced = {**self.edited(
            base_seed=20261221, n_mismatch=40, n_negative_control=40, pdk={"variant": "gf180mcuD", "version": pin},
            spiceinit_sha256="e1a1d1767609427159244035b5a761f1bf43df653e7cfd0cd40a6f762829dffc"),
            "corners": corners, "levels": [{"text": f"{s:.2f}", "stimulus": s} for s in stimuli]}
        new = self.mint(reduced, RID, timestamp="2026-12-21T19:52:43Z", git_sha="52c52c32", author="agent-builder",
                        submit_note=old.split("reduced.json --klt-version", 1)[1].split("```\n\n", 1)[1].split("\n\nMinted by", 1)[0])
        header = DECK.split(".include", 1)[0]
        changed = (
            ("9 corner points from", "9 of 9 planned corner points collected, from"),
            ("(issue #173 pin, `sim/lib/pdk_pin.txt`)", f"(executed model path; project pin `{pin}`)"),
            ("(none; first record", "(none -- first record"),
            (old.split("## Bench conditions\n\n")[1].split("\n\n## Limits")[0],
             f"The header comment of `{TB}` (sha256 `{sha(DECK)}`), the deck this campaign ran, verbatim:\n\n```\n{header}```"),
            ("- #851's bit-line differential record was not on `main` at `52c52c32`, so no differential is quoted beside `sigma`.\n", ""),
            (f"- Per-draw raw logs: [`sim/sa-offset/mc/raw-logs/{RID}`](../raw-logs/{RID})",
             "- Per-draw seeds and error reasons: the reduction, stored in the fleet artifact store, not committed (issue #262)"
             f" -- `{STORED}/sa-offset-mc-{RID}.manifest.json` (manifests/README.md)"),
        )
        for before, after in changed:
            self.assertEqual(old.count(before), 1, before)
            old = old.replace(before, after)
        self.assertEqual(new, old)
        wanted[f"records/{RID}.md"] = old.encode()  # the text above is read with its line endings normalized
        made = files(self.mc)
        self.assertEqual(set(made), set(wanted))
        for name, data in wanted.items():  # by name: a diff of documents this size does not finish
            self.assertTrue(made[name] == data, f"{name} is not the expected file")

    def test_the_command_line_and_the_commands_it_records(self):
        path = self.tmp / "reduced.json"
        # One reduction a member, merged: the file the recorded commands hand to the mint.
        path.write_text(json.dumps(tc.merge_reductions([{**self.reduced, "corners": [c]} for c in self.reduced["corners"]])))
        broken = self.tmp / "broken-klt"
        broken.write_text(STUB_KLT.replace('print("klt stub")', '"no version"'))
        broken.chmod(0o755)
        note = "an older record (the latch's pull-ups changed)"
        argv = ["--reduced", str(path), "--klt", str(self.klt), "--supersedes", note, "--submit-note", "Ran twice."]
        before = snapshot(self.tree)
        with patch.object(mt, "REPO_ROOT", self.tree), redirect_stdout(io.StringIO()) as out:
            for options, env, needle in ((["--klt", str(broken)], {}, "no version"),
                                         ([], {"GIT_DIR": str(self.tmp / "none")}, "not a git repository"),
                                         (["--klt-version", "klt 9"], {}, "expected 'klt 9', but")):
                with patch.dict(os.environ, env), self.assertRaisesRegex(SystemExit, needle):
                    mt.main([*argv, *options])
                self.assertEqual(snapshot(self.tree), before)
            self.answer("given")
            self.assertEqual(mt.main([*argv, "--record-id", "given", "--klt-version", "klt stub"]), 0)
            with patch.object(mt, "run_yield_threshold", lambda *_: ({}, "")):
                self.assertEqual(mt.main(argv), 0)
        self.assertTrue(out.getvalue().startswith(f"minted {EXP}/mc/records/given.md\n"))
        calls = [f"{self.mc}/yield-reports yield-threshold ../samples/given{suffix}.json{form}"
                 for suffix in SUFFIX.values() for form in (" --format json", "")]
        self.assertEqual((self.tmp / "calls").read_text().splitlines(), calls)

        (made,) = (p for p in (self.mc / "records").iterdir() if p.stem != "given")
        y, mo, d, h, mi, s, commit = re.fullmatch(r"(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)-([0-9a-f]{7,})", made.stem).groups()
        record = made.read_text()
        for line in (f"**Timestamp / author**: {y}-{mo}-{d}T{h}:{mi}:{s}Z / agent-builder\n", f"**git**: `{commit}`\n",
                     f"- **Supersedes**: {note}\n", "\n```\n\nRan twice.\n\nMinted by", "open_pdks revision unverified (executed"):
            self.assertIn(line, record)
        self.assertNotIn(str(self.tmp), record)

        commands = record.split("```bash\n")[1].split("```")[0].replace("\\\n", "").splitlines()
        self.assertEqual(shlex.split(commands[-1])[-2:], ["--supersedes", note])
        rebuilt = []
        for command in commands[:3]:
            build = [arg.replace("<scratch>", str(self.tmp / "again")) for arg in shlex.split(command)[2:]]
            with redirect_stdout(io.StringIO()):
                tc.main(build)
            rebuilt += json.loads(Path(build[-1]).read_text())["x_gf180_sram_adapter"]["units"]
        self.assertEqual(rebuilt, self.request["x_gf180_sram_adapter"]["units"])

    def test_rows_of_incomplete_reports(self):
        """The first row of a name counts, 0 is a p-value, and a planned corner that did not run is still listed."""
        open_fit = fit(mu_ci={"lower": 0.24, "upper": None}, sigma_ci=None)
        self.answer(mm={"corners": [row(SS, None, None, n=4), row(FF, fit(), 0.0, errored=1), row(FF, fit(0.9), n=99)]},
                    nc={"corners": [row(TT, fit()), row(FF, open_fit), row(FF, fit(0.9))]})
        record = self.mint(self.reduced)
        rows = [line for line in record.splitlines() if line.startswith((f"| `{TT}", f"| `{SS}", f"| `{FF}", "| `ff_25c"))]
        gone = " | not collected" + " | -" * 8 + " |"
        self.assertEqual(rows, [
            f"| `ff_25c_3.30v`{gone}",
            f"| `{TT}`{gone}",
            f"| `{SS}` | 4 | 0 | - | - | - | - | None | - | no fit |",
            f"| `{FF}` | 10 | 1 | 0.25 | [0.24, 0.26] | 0.03 | [0.024, 0.0375] | ok | 0 | not detected (sigma x1.00) |",
            "| `ff_25c_3.30v` | not collected | - | - | - |",
            f"| `{TT}` | 2 levels | 2/2 | `01` | PINNED |",
            f"| `{SS}` | 2 levels | 0/2 | `??` | NOT DETERMINISTIC |",
            f"| `{FF}` | 2 levels | 1/2 | `?1` | NOT DETERMINISTIC |",
            "| `ff_25c_3.30v` | not collected | - | - | - | - | - | - |",
            f"| `{TT}` | 10 | 0 | 0.25 | [0.24, 0.26] | 0.03 | [0.024, 0.0375] | no fit |",
            f"| `{SS}` | None | None | - | - | - | - | no fit (not collected) |",
            f"| `{FF}` | 10 | 0 | 0.25 | [0.24, -] | 0.03 | - | not detected (sigma x1.00) |",
        ])
        self.assertIn("3 of 10 planned corner points collected", record)
        self.assertIn("mismatch `no limits declared, None at 1/3, ok at 2/3 corners`", record)
        errored = {"stimulus": 0.2, "status": "errored"}
        self.assertEqual(json.loads((self.mc / "samples" / "r.determinism-control.json").read_text())["corners"][1]["records"][0], errored)

        uncontrolled = self.edited(n_determinism_control=0)
        uncontrolled["corners"] = copy.deepcopy(self.reduced["corners"])
        for corner in uncontrolled["corners"]:
            del corner["kinds"]["ctrl"]
        # Report rows without the optional keys, and no negative control at the first corner that ran.
        self.answer("r2", mm={"corners": [{"name": TT, "fit": fit()}, {**row(SS, fit()), "excluded": {}, "goodness_of_fit": {}}]})
        record = self.mint(uncontrolled, "r2")
        for line in (f"| `{TT}` | 0 levels | 0/0 | `` | NOT DETERMINISTIC |",
                     f"| `{TT}` | None | None | 0.25 | [0.24, 0.26] | 0.03 | [0.024, 0.0375] | ok | - | no fit |",
                     f"| `{SS}` | 10 | None | 0.25 | [0.24, 0.26] | 0.03 | [0.024, 0.0375] | ok | - | no fit |"):
            self.assertIn(line, record.splitlines())

    def test_control_verdicts(self):
        bad = {"status": "separated"}
        open_low, open_high = ({"mu_ci": {"lower": None, "upper": 0.26}}, {"mu_ci": {"lower": 0.59, "upper": None}})
        for nominal, control, wanted in (
            (fit(), fit(sigma=0.09), "detected (sigma x3.00)"),
            (fit(sigma=0.09), fit(), "detected (sigma x0.33)"),
            (fit(), fit(0.6), "detected (sigma x1.00, mean shift)"),
            (fit(**open_low), fit(0.6, **open_high), "detected (sigma x1.00, mean shift)"),
            (fit(0.6, **open_high), fit(**open_low), "detected (sigma x1.00, mean shift)"),
            (fit(), fit(0.6, **open_low), "not detected (sigma x1.00)"),
            (fit(), fit(0.6, mu_ci={"lower": float("inf"), "upper": None}), "not detected (sigma x1.00)"),
            (fit(mu_ci={"upper": 0.25}), fit(mu_ci={"lower": 0.25}), "not detected (sigma x1.00)"),
            (fit(mu_ci=None), fit(mu_ci=None), "not detected (sigma x1.00)"),
            (fit(sigma=0), fit(sigma=0), "not detected"),
            (None, fit(), "no fit"), (fit(), None, "no fit"), (bad, fit(), "no fit"), (fit(), bad, "no fit"),
        ):
            with self.subTest(wanted, nominal=nominal, control=control):
                self.assertEqual(mt.control_text(*mt.control_verdict(nominal, control)), wanted)

    def test_goodness_of_fit_notes(self):
        """The committed record pins the whole text. These are the cases it does not have."""
        def level(stimulus, high, low_ci, high_ci):
            return {"stimulus": stimulus, "n": 40, "high": high, "ci": [low_ci, high_ci]}

        def notes(levels, p_value=0.001, **edits):
            gof = {"p_value": p_value, "pearson_chi2": 9.0, "reliable": False}
            return mt.gof_notes({"corners": [{"name": TT, "fit": fit(0.38, 0.076), "levels": levels, "goodness_of_fit": gof, **edits}]})

        low, high = level(0.1, 1, 0, 0.13), level(0.5, 40, 0.91, 1)
        unbracketed = "the levels do not bracket the 50 % point"
        for levels, wanted in (
            ([level(9, 40, 0.91, 1), level(0, 0, 0, 0.1), high, level(-0.1, 0, 0, 0.1)], "lies between 0 V and 0.5 V"),
            ([level(-0.1, 1, 0, 0.1), level(0, 40, 0.9, 1)], "lies between -0.1 V and 0 V"),
            ([level(0.1, 1, 0, 0.5), high], unbracketed),
            ([low, level(0.5, 40, 0.5, 1)], unbracketed),
            ([low, level(0.1, 40, 0.91, 1)], unbracketed),
            ([level(0.6, 1, 0, 0.13), high], unbracketed),
        ):
            with self.subTest(wanted, levels=levels):
                (note,) = notes(levels)
                self.assertIn(wanted, note)
                self.assertIn("`klt` marks this p-value unreliable.", note)
        pair = [low, high]
        for none in (notes(pair, 0.01), notes(pair, None), notes([]), notes(pair, goodness_of_fit=None), notes(pair, fit=None),
                     notes(pair, fit={"status": "separated"})):
            self.assertEqual(none, [])

    def test_refusals(self):
        def deck(text, **provenance):
            return self.edited(testbench_sha256=sha(text), composed_deck_sha256=sha(da.compose_deck(text)), **provenance)

        def select_column_0(text):
            return text.replace("VCS0 csel0 0 DC 0\n", "VCS0 csel0 0 DC VDDC\n")

        tb, other = self.tree / TB, self.tmp / "other.spice"
        other.write_text(DECK)
        variant = select_column_0(DECK)
        self.assertNotEqual(variant, DECK)
        composed = sha(da.compose_deck(variant))
        # A run that `build_request` made with a `deck_variant`: it keeps the source's hash and changes the units' deck.
        varied = stub_run(self.tmp / "variant", deck_variant=select_column_0)[1]
        self.assertEqual(varied["provenance"]["testbench_sha256"], sha(DECK))
        headless = ".include './corner.inc'\n* not a header\n"
        legacy = self.edited()  # from before the reducer recorded the PDK: the key is absent, not null
        del legacy["provenance"]["pdk"]
        for case, reduced, text, needles in (
            ("open", {**self.reduced, "overall": "OPEN"}, DECK, ("'OPEN'",)),
            ("no PDK key", legacy, DECK, ("PDK identity",)),
            ("no PDK", self.edited(pdk=None), DECK, ("PDK identity",)),
            ("PDK variant", self.edited(pdk={"variant": "gf180mcuA", "version": tc.PDK_PIN}), DECK, ("PDK identity",)),
            ("PDK version", self.edited(pdk={"variant": "gf180mcuD", "version": "other"}), DECK, ("PDK identity",)),
            ("no PDK version", self.edited(pdk={"variant": "gf180mcuD"}), DECK, ("PDK identity",)),
            ("edited deck", self.reduced, "* edited\n", (sha("* edited\n"), sha(DECK))),
            ("deck variant", varied, DECK, (composed, sha(da.compose_deck(DECK)))),
            ("no header", deck(headless), headless, ("no header comment",)),
            ("another path", self.edited(testbench=str(other)), DECK, (str(other), TB)),
            ("the same deck by another path", self.edited(testbench=str(tb)), DECK, (str(tb), TB)),
        ):
            with self.subTest(case):
                tb.write_text(text)
                self.refuses(reduced, *needles)
        tb.unlink()
        self.refuses(self.reduced, "sha256 None", sha(DECK))
        tb.symlink_to(other)
        self.refuses(self.reduced, "outside this tree", str(other))

    def test_a_klt_that_fails_leaves_no_record(self):
        self.answer()
        (self.tmp / "r.negative-control.txt").unlink()
        with self.assertRaisesRegex(RuntimeError, r"(?s)r\.negative-control\.json \(exit 0/1\).*FileNotFoundError"):
            self.mint(self.reduced)
        self.assertFalse((self.mc / "records/r.md").exists())

    def test_an_incomplete_reduction(self):
        def excluded(**error):
            return lambda draws: (draws[1].pop("error", None), draws[1].update(outcome=None, **error))

        seed, reason, count = "sample 1: no seed", "sample 1: excluded without a reason", "the 2 declared draw(s)"
        for kind in SUFFIX:
            for edit, problem in (
                (lambda draws: draws[1].pop("seed"), seed), (lambda draws: draws[1].update(seed=None), seed),
                (excluded(), reason), (excluded(error=None), reason), (excluded(error=""), reason),
                (lambda draws: draws.pop(0), count), (lambda draws: draws.pop(), count),
                (lambda draws: draws.append(draws[0]), count),
            ):
                with self.subTest(problem, kind=kind):
                    bad = copy.deepcopy(self.reduced)
                    edit(bad["corners"][1]["kinds"][kind]["levels"][0]["samples"])
                    self.refuses(bad, f"nothing written: {SS} {kind} level 0", problem)
            bad = copy.deepcopy(self.reduced)
            bad["corners"][1]["kinds"][kind]["levels"].pop()
            self.refuses(bad, f"{SS} {kind}: 1 of 2 levels")
            del bad["corners"][1]["kinds"][kind]
            self.refuses(bad, f"{SS} {kind}: 0 of 2 levels")
        for corner in bad["corners"]:
            corner["kinds"] = {}
        first = "; ".join(f"{where}: 0 of 2 levels" for where in (f"{TT} mm", f"{TT} ctrl", f"{TT} nc", f"{SS} mm", f"{SS} ctrl"))
        self.refuses(bad, f"nothing written: {first} (and 4 more)")

    def test_a_taken_id(self):
        """Any file of an earlier mint or stored run takes the id, and so does one that lands after the check."""
        self.answer()
        stems = ["r" + suffix for suffix in SUFFIX.values()]
        names = [f"samples/{s}.json" for s in stems]
        names += [f"yield-reports/{s}.{ext}" for s in stems for ext in ("json", "txt")]
        stored = self.tree / STORED
        for path in (self.mc / "records/r.md", *(self.mc / n for n in names),
                     stored / "sa-offset-mc-r.manifest.json", stored / "sa-offset-mc-r.summary.md"):
            with self.subTest(path.name):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("evidence")
                self.refuses(self.reduced, f"{path} already exists")
                path.unlink()
        late, document = self.mc / names[0], tc.records_document
        with patch.object(tc, "records_document", lambda *args: (late.write_text("theirs"), document(*args))[1]):
            with self.assertRaisesRegex(SystemExit, re.escape(f"{late} already exists")):
                self.mint(self.reduced)
        self.assertEqual(files(self.mc), {names[0]: b"theirs"})
        late.unlink()
        self.mint(self.reduced)
        self.assertEqual(set(files(self.mc)), {"records/r.md", *names})


if __name__ == "__main__":
    unittest.main()
