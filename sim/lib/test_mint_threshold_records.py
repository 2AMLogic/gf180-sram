#!/usr/bin/env python3
"""Offline contract tests for sim/lib/mint_threshold_records.py (issue #856).

No ngspice, no PDK, no fleet and no `klt`: the fit reports below come from a
stub executable. Nothing here is physical evidence.

Run: python3 sim/lib/test_mint_threshold_records.py   (or via `npm run test`)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deck_adapter as da  # noqa: E402
import mint_threshold_records as mt  # noqa: E402
import threshold_campaign as tc  # noqa: E402
from checks import check, run  # noqa: E402


def _fit(mu, sigma, status="ok"):
    if status != "ok":
        return {
            "status": status,
            "reason": "x",
            "mu": None,
            "sigma": None,
            "mu_ci": None,
            "sigma_ci": None,
        }
    return {
        "status": "ok",
        "reason": None,
        "mu": mu,
        "sigma": sigma,
        "mu_ci": {"lower": mu - 0.01, "upper": mu + 0.01},
        "sigma_ci": {"lower": sigma * 0.8, "upper": sigma * 1.25},
        "goodness_of_fit": None,
    }


def _stub_klt(dirpath, *, open_control=False):
    """A `klt` stand-in: records its argv and cwd, and answers with a canned
    report whose fit scales with the records document's name."""
    klt = Path(dirpath) / "klt"
    klt.write_text(
        """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
if args == ["--version"]:
    print("klt 0.0.0-stub")
    sys.exit(0)
assert args[0] == "yield-threshold", args
path, fmt = args[1], ("json" if "--format" in args and args[args.index("--format") + 1] == "json" else "text")
assert path.startswith("../samples/"), path
control = "negative-control" in path
open_control = OPEN_CONTROL and control
scale = 3.0 if control and not open_control else 1.0
corners = []
for name in ("tt_25c_3.30v", "ss_125c_3.63v"):
    corners.append({"name": name, "n_samples": 10, "excluded": {"errored": 0, "inconclusive": 0},
                    "fit": {"status": "ok", "reason": None, "mu": 0.25, "sigma": 0.03 * scale,
                            "mu_ci": {"lower": 0.24, "upper": None if open_control else 0.26},
                            "sigma_ci": {"lower": 0.024 * scale, "upper": 0.04 * scale},
                            "goodness_of_fit": None},
                    "goodness_of_fit": {"p_value": 0.5, "reliable": True}})
    if name.startswith("ss") and scale == 1.0:
        pass
json.dump({"schema_version": 1, "status": "reported", "corners": corners}, sys.stdout) if fmt == "json" \\
    else print("text report for", path)
with open(os.environ["KLT_CALLS"], "a") as fh:
    fh.write(os.getcwd() + " " + " ".join(args) + "\\n")
""".replace("OPEN_CONTROL", repr(open_control))
    )
    klt.chmod(klt.stat().st_mode | stat.S_IEXEC)
    return klt


def _reduced_and_request(td, **kw):
    request = tc.build_request(
        "sa-offset",
        Path(td) / "stage",
        ["tt:25:3.30", "ss:125:3.63"],
        tc.parse_levels(["0.20", "0.35"]),
        n=2,
        n_control=2,
        n_nc=2,
        nc_mismatch_scale=3.0,
        seed=20261221,
        **kw,
    )
    units = request["x_gf180_sram_adapter"]["units"]
    outdir = Path(td) / "out"
    rep_units = []
    for m in units:
        ud = outdir / m["id"]
        shutil.copytree(Path(td) / "stage" / "units" / m["id"], ud)
        text = (
            "RESULT-ERROR: unresolved\n"
            if m["id"].startswith("mc.ss_") and m["id"].endswith("s00") and m["index"] == 0 and m["kind"] == "ctrl"
            else f"RESULT: sa_decided_high = {1 if m['stimulus'] >= 0.35 else 0}\n"
        )
        (ud / "stdout.bin").write_text(text)
        (ud / "stderr.bin").write_text("")
        rep_units.append(
            {
                "id": m["id"],
                "status": "pass",
                "exit_code": 0,
                "timed_out": False,
                "stdout": f"{m['id']}/stdout.bin",
                "stderr": f"{m['id']}/stderr.bin",
                "missing_outputs": [],
                "deck_sha256": request["x_gf180_sram_adapter"]["composed_deck_sha256"],
            }
        )
    report = {
        "mode": "decks",
        "status": "pass",
        "units": rep_units,
        "outdir": str(outdir),
    }
    reduced = tc.reduce_report("sa-offset", request, report, outdir=outdir)
    return reduced, request


def _mint(exp, reduced, klt, record_id="r", **kw):
    mc = exp / "mc"
    kw = {"timestamp": "t", "git_sha": "g", "author": "a", **kw}
    return mt.mint(
        reduced,
        "sim/sa-offset",
        mc / "yield-reports",
        mc / "records",
        mc / "samples",
        record_id=record_id,
        klt=str(klt),
        **kw,
    )


def _mint_canned(td, reduced, reports, record_id="r"):
    """Mint with `klt yield-threshold` answering from `reports` by kind."""
    exp = Path(td) / "sim" / "sa-offset"

    def canned(stem, _yield_dir, _klt="klt"):
        kind = {suffix: k for k, suffix in mt.KIND_DOCS}[stem[len(record_id):]]
        return reports[kind], f"text report for {stem}"

    with patch.object(mt, "run_yield_threshold", canned):
        _mint(exp, reduced, _stub_klt(td), record_id)
    return (exp / "mc" / "records" / f"{record_id}.md").read_text()


def test_helpers():
    check("ci", mt.ci(0.1, 0.2) == "[0.1, 0.2]" and mt.ci(None, None) == "-")
    check("ci_of", mt.ci_of(_fit(0.25, 0.03), "mu_ci") == "[0.24, 0.26]")
    check("ci_of degenerate", mt.ci_of(_fit(0, 0, "separated"), "mu_ci") == "-")
    check("ci_of none", mt.ci_of(None, "mu_ci") == "-")
    verdict, ratio = mt.control_verdict(_fit(0.25, 0.03), _fit(0.25, 0.09))
    check(
        "control detected by sigma",
        verdict == "detected (sigma)" and abs(ratio - 3) < 1e-9,
        f"{verdict} {ratio}",
    )
    verdict, _ = mt.control_verdict(_fit(0.25, 0.03), _fit(0.25, 0.03))
    check("control not detected", verdict == "not detected", verdict)
    verdict, _ = mt.control_verdict(_fit(0.25, 0.03), _fit(0.60, 0.03))
    check(
        "control detected by mean",
        verdict == "detected (mean)" and mt.control_text(verdict, _).startswith("detected (sigma x1.00, mean shift)"),
        verdict,
    )
    verdict, ratio = mt.control_verdict(_fit(0.25, 0.03), _fit(0, 0, "all_one_outcome"))
    check("control no fit", verdict == "no fit" and ratio is None, verdict)
    verdict, _ = mt.control_verdict(None, _fit(0.25, 0.03))
    check("control not collected", verdict == "no fit", verdict)
    left, right = _fit(0.25, 0.03), _fit(0.60, 0.03)
    left["mu_ci"]["lower"] = right["mu_ci"]["upper"] = None
    for nom, control in ((left, right), (right, left)):
        check("mean shift with open outer bounds", mt.control_verdict(nom, control)[0] == "detected (mean)")
    check("smaller disjoint sigma", mt.control_verdict(_fit(0.25, 0.09), _fit(0.25, 0.03))[0] == "detected (sigma)")
    check("touching intervals", not mt.intervals_disjoint({"upper": 0.25}, {"lower": 0.25}))
    row = {"name": "tt_25c_3.30v", "n_samples": 3, "excluded": {"errored": 2}, "fit": None, "goodness_of_fit": {"p_value": 0.0}}
    report = {"corners": [row, dict(row, fit=_fit(0.99, 0.09), goodness_of_fit={"p_value": 0.9})]}
    index = mt.report_rows(report)
    check("first matching report row", index.get("tt_25c_3.30v") is row and index.get("ss_125c_3.63v") is None)
    check("absent row", mt.fit_cells(None) == (None, None, None) and mt.gof_p(None) is None)
    check("present row with an empty fit", mt.fit_cells(row) == ({}, 3, 2))
    check("zero and absent p-values", mt.gof_p(row) == 0 and mt.gof_p({"name": "tt_25c_3.30v"}) is None)


def test_mint():
    with tempfile.TemporaryDirectory() as td:
        reduced, _request = _reduced_and_request(td)
        check("reduction recorded", reduced["overall"] == "recorded")
        klt = _stub_klt(td)
        os.environ["KLT_CALLS"] = str(Path(td) / "calls.txt")
        Path(os.environ["KLT_CALLS"]).write_text("")
        exp = Path(td).resolve() / "sim" / "sa-offset"
        rid = _mint(
            exp,
            reduced,
            klt,
            "20261221-000000-abc1234",
            timestamp="2026-12-21T00:00:00Z",
            git_sha="abc1234",
            expected_klt_ver="klt 0.0.0-stub",
            author="agent-builder",
        )
        check("mint returns id", rid == "20261221-000000-abc1234")
        mc = exp / "mc"
        stems = [rid + suffix for _kind, suffix in mt.KIND_DOCS]
        minted = sorted(str(p.relative_to(mc)) for p in mc.rglob("*") if p.is_file())
        check(
            "mint writes the records documents, their reports and the record, and no raw logs",
            minted
            == sorted(
                [f"samples/{s}.json" for s in stems]
                + [f"yield-reports/{s}.{ext}" for s in stems for ext in ("json", "txt")]
                + [f"records/{rid}.md"]
            )
            and not (mc / "raw-logs").exists(),
            str(minted),
        )
        doc = json.loads((mc / "samples/20261221-000000-abc1234.json").read_text())
        check(
            "samples doc is the records document",
            [c["name"] for c in doc["corners"]] == ["tt_25c_3.30v", "ss_125c_3.63v"]
            and len(doc["corners"][0]["records"]) == 4,
        )
        calls = Path(os.environ["KLT_CALLS"]).read_text().splitlines()
        check(
            "klt called from the report dir with a report-relative path",
            len(calls) == 6
            and all(c.startswith(str(exp / "mc" / "yield-reports") + " yield-threshold ../samples/") for c in calls),
            "\n".join(calls),
        )
        record = (mc / "records/20261221-000000-abc1234.md").read_text()
        for needle in (
            "**Record ID**: `20261221-000000-abc1234`",
            "recorded, not graded",
            "not graded",
            "| `tt_25c_3.30v` | 10 | 0 | 0.25 | [0.24, 0.26] | 0.03 | [0.024, 0.04] | ok | 0.5 | detected (sigma x3.00) |",
            "| `ss_125c_3.63v` | 2 levels | 1/2 | `?1` | NOT DETERMINISTIC |",
            "| `tt_25c_3.30v` | 2 levels | 2/2 | `01` | PINNED |",
            "| `ss_125c_3.63v` | 10 | 0 | 0.25 | [0.24, 0.26] | 0.09 | [0.072, 0.12] | detected (sigma x3.00) |",
            "--corner tt:25:3.30",
            "klt sim --batch-set <scratch>/tt/tt.request.json <scratch>/ss/ss.request.json",
            "--backend batch --max-workers 2 --wait-for-capacity 600",
            "threshold_campaign.py merge <receipt>/tt.json <receipt>/ss.json",
            "--level 0.20 --level 0.35",
            "--nc-mismatch-scale 3",
            "klt 0.0.0-stub",
            "text report for ../samples/20261221-000000-abc1234.json",
            "text report for ../samples/20261221-000000-abc1234.negative-control.json",
            "text report for ../samples/20261221-000000-abc1234.determinism-control.json",
            "corners below 0.01 are examined below.",
            "2 of 9 planned corner points collected",
            "| `ff_25c_3.30v` | not collected | - | - | - | - | - | - | - | - |",
            "- **PDK**: `gf180mcuD`, open_pdks revision unverified (executed model path;",
            "- **Seed**: `20261221` (base).",
            "at 2 levels (0.2, 0.35 V)",
            "- **`klt yield-threshold` status**: mismatch `no limits declared, ok at 2/2 corners`,",
            "`manifests/artifacts/sa-offset-mc-20261221-000000-abc1234.manifest.json`",
        ):
            check(f"record has {needle!r}", needle in record)
        check("record links nothing under the git-ignored raw-logs tree", "raw-logs" not in record)
        targets = re.findall(r"\]\(([^)]+)\)", record)
        check(
            "every link in the record but its README's resolves to a file the mint wrote",
            targets.count("../../README.md") == 1
            and len(targets) == 10
            and all((mc / "records" / t).is_file() for t in targets if t != "../../README.md"),
            str(targets),
        )
        # TMPDIR may be a symlink, so a leak could use either name of td.
        check("record has no absolute scratch path", not any(p in record for p in (str(td), str(Path(td).resolve()))))
        deck = (mt.REPO_ROOT / reduced["provenance"]["testbench"]).read_bytes()
        header = deck.decode().split(".include", 1)[0]
        check(
            "record quotes the committed deck's header verbatim",
            header.startswith("* Sense-amp input-referred offset bench") and f"```\n{header}```" in record,
        )
        check("record has the deck's sha256", f"(sha256 `{hashlib.sha256(deck).hexdigest()}`)" in record)
        check("record does not state the pre-#869 control phase", "eqn = wl_en_n" not in record)
        check("record does not say #851's record is absent", "bit-line differential record" not in record)
        check(
            "record without --supersedes has the other writers' fallback",
            "- **Supersedes**: (none -- first record for this claim)\n" in record and "--supersedes" not in record,
        )
        check("record has no {GOF_FLAG placeholder", "{GOF_FLAG" not in record)
        try:
            _mint(exp, reduced, klt, "20261221-000000-abc1234")
            check("refuse to re-mint an id", False, "accepted")
        except SystemExit:
            pass
        for pdk in (None, {"variant": "gf180mcuA", "version": tc.PDK_PIN}):
            older = dict(reduced, provenance=dict(reduced["provenance"]))
            if pdk is None:
                del older["provenance"]["pdk"]
            else:
                older["provenance"]["pdk"] = pdk
            dest = exp / "invalid-pdk"
            try:
                mt.mint(
                    older,
                    "sim/sa-offset",
                    dest / "reports",
                    dest / "records",
                    dest / "samples",
                    record_id="x",
                    timestamp="t",
                    git_sha="g",
                    author="a",
                    klt=str(klt),
                )
                check("unverified reduction cannot mint", False)
            except SystemExit as e:
                check("missing or wrong PDK refused before writing", "PDK" in str(e) and not dest.exists())
        reduced["overall"] = "OPEN"
        try:
            _mint(exp, reduced, klt, "x")
            check("refuse an OPEN reduction", False, "accepted")
        except SystemExit:
            pass
        del os.environ["KLT_CALLS"]


def test_mint_errored_draw():
    with tempfile.TemporaryDirectory() as td:
        reduced, _request = _reduced_and_request(td)
        klt = _stub_klt(td)
        os.environ["KLT_CALLS"] = str(Path(td) / "calls.txt")
        Path(os.environ["KLT_CALLS"]).write_text("")
        exp = Path(td) / "sim" / "sa-offset"
        cid = "ss_125c_3.63v"
        for c in reduced["corners"]:
            if c["corner_id"] == cid:
                c["kinds"]["mm"]["levels"][0]["samples"][0].update(outcome=None, error="engine timed out")
        _mint(exp, reduced, klt)
        check(
            "errored draw is a record, not an outcome",
            {"stimulus": 0.2, "status": "errored"}
            in json.loads((exp / "mc/samples/r.json").read_text())["corners"][1]["records"],
        )
        del os.environ["KLT_CALLS"]


def test_mint_absent_corner_and_undetected_control():
    with tempfile.TemporaryDirectory() as td:
        reduced, _request = _reduced_and_request(td)
        klt = _stub_klt(td, open_control=True)
        os.environ["KLT_CALLS"] = str(Path(td) / "calls.txt")
        exp = Path(td) / "sim" / "sa-offset"
        reduced["corners"] = reduced["corners"][:1]  # the other member never arrived
        merged = tc.merge_reductions([reduced])
        _mint(exp, merged, klt)
        record = (exp / "mc/records/r.md").read_text()
        check("absent corner row", "| `ss_125c_3.63v` | not collected |" in record)
        check(
            "never-planned-in-request corner row",
            "| `ff_25c_3.30v` | not collected |" in record,
        )
        check("collected count", "1 of 9 planned corner points collected" in record)
        check("undetected control is written", "not detected (sigma x1.00)" in record)
        check("open control interval is written", "[0.24, -]" in record)
        del os.environ["KLT_CALLS"]


def test_mint_selects_one_report_row_per_corner():
    """Each corner takes the first row of its name in each report, once: a
    present row with no fit still renders, `0` is a p-value rather than an
    absent one, and an absent row is `not collected`."""
    with tempfile.TemporaryDirectory() as td:
        reduced, _request = _reduced_and_request(td)
        tt, ss = "tt_25c_3.30v", "ss_125c_3.63v"
        mm = {
            "corners": [
                {"name": tt, "n_samples": 10, "excluded": {"errored": 1}, "fit": _fit(0.25, 0.03),
                 "goodness_of_fit": {"p_value": 0.0}},
                {"name": tt, "n_samples": 99, "excluded": {"errored": 9}, "fit": _fit(0.99, 0.09),
                 "goodness_of_fit": {"p_value": 0.7}},
                {"name": ss, "n_samples": 4, "excluded": {"errored": 0}, "fit": None},
            ]
        }
        nc = {
            "corners": [
                {"name": tt, "n_samples": 10, "excluded": {"errored": 0}, "fit": _fit(0.25, 0.09)},
                {"name": tt, "n_samples": 99, "excluded": {"errored": 9}, "fit": _fit(0.25, 0.27)},
            ]
        }
        record = _mint_canned(td, reduced, {"mm": mm, "nc": nc, "ctrl": {"corners": []}})
        # In order: the first nominal row's fit, counts and zero p-value; a
        # present row with an empty fit; the first negative-control row; an
        # absent negative-control row.
        for needle in (
            f"| `{tt}` | 10 | 1 | 0.25 | [0.24, 0.26] | 0.03 | [0.024, 0.0375] | ok | 0 | detected (sigma x3.00) |",
            f"| `{ss}` | 4 | 0 | - | - | - | - | None | - | no fit |",
            f"| `{tt}` | 10 | 0 | 0.25 | [0.24, 0.26] | 0.09 | [0.072, 0.1125] | detected (sigma x3.00) |",
            f"| `{ss}` | None | None | - | - | - | - | no fit (not collected) |",
        ):
            check(f"record has {needle!r}", needle in record)
        mm["corners"].pop()
        record = _mint_canned(td, reduced, {"mm": mm, "nc": nc, "ctrl": {"corners": []}}, record_id="r2")
        ss_rows = [line for line in record.splitlines() if line.startswith(f"| `{ss}` |")]
        check(
            "absent nominal row is not collected",
            f"| `{ss}` | not collected | - | - | - | - | - | - | - | - |" in ss_rows,
            str(ss_rows),
        )


def test_mint_replays_only_the_corners_that_ran():
    with tempfile.TemporaryDirectory() as td:
        reduced, request = _reduced_and_request(td)
        os.environ["KLT_CALLS"] = str(Path(td) / "calls.txt")
        reduced["corners"] = reduced["corners"][:1]
        exp = Path(td) / "sim" / "sa-offset"
        _mint(exp, reduced, _stub_klt(td))
        record = (exp / "mc/records/r.md").read_text()
        script = record.split("## Reproduce", 1)[1].split("```bash\n", 1)[1].split("```", 1)[0]
        commands = script.replace("\\\n", " ").splitlines()
        builds = [c.split()[2:] for c in commands if " build " in c]
        corners = [argv[i + 1] for argv in builds for i, arg in enumerate(argv) if arg == "--corner"]
        check("replay names only the corner that ran", corners == ["tt:25:3.30"], str(corners))
        rebuilt = []
        for i, argv in enumerate(builds):
            argv = [a.replace("<scratch>", str(Path(td) / f"replay{i}")) for a in argv]
            tc.main(argv)
            out = Path(argv[argv.index("--request-out") + 1])
            rebuilt += [u["id"] for u in json.loads(out.read_text())["x_gf180_sram_adapter"]["units"]]
        original = [u["id"] for u in request["x_gf180_sram_adapter"]["units"] if u["id"].startswith("mc.tt_")]
        check("replay builds the decks that ran", sorted(rebuilt) == sorted(original), rebuilt)
        del os.environ["KLT_CALLS"]


def test_mint_refuses_another_klt_version():
    with tempfile.TemporaryDirectory() as td:
        reduced, _request = _reduced_and_request(td)
        os.environ["KLT_CALLS"] = str(Path(td) / "calls.txt")
        dest = Path(td) / "dest"
        try:
            mt.mint(
                reduced,
                "sim/sa-offset",
                dest / "reports",
                dest / "records",
                dest / "samples",
                record_id="r",
                timestamp="t",
                git_sha="g",
                author="a",
                expected_klt_ver="klt 9.9.9-historical",
                klt=str(_stub_klt(td)),
            )
            check("refuse another klt version", False, "accepted")
        except SystemExit as e:
            check(
                "version mismatch names both, writes nothing",
                "9.9.9-historical" in str(e) and "0.0.0-stub" in str(e) and not dest.exists(),
                str(e),
            )
        del os.environ["KLT_CALLS"]


def test_mint_describes_the_bench_from_the_deck_that_ran():
    """The bench description is the header of the deck in the tree, so a tree
    whose deck is not the one the reduction ran mints nothing (#2421)."""
    with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, KLT_CALLS=str(Path(td) / "calls.txt")):
        reduced, _request = _reduced_and_request(td)
        klt = _stub_klt(td)
        ran = reduced["provenance"]["testbench_sha256"]
        tree = Path(td) / "tree"
        deck = tree / reduced["provenance"]["testbench"]
        deck.parent.mkdir(parents=True)

        def refused(case, run_reduction, needles):
            exp = Path(td) / case / "sim" / "sa-offset"
            try:
                _mint(exp, run_reduction, klt, repo_root=tree)
                check(f"{case} refuses", False, "minted")
            except SystemExit as e:
                check(f"{case} is named", all(n in str(e) for n in needles), str(e))
            check(f"{case} writes nothing", not exp.exists())

        def ran_deck(text, path=deck, **provenance):
            path.write_text(text)
            sha = hashlib.sha256(text.encode()).hexdigest()
            composed = hashlib.sha256(da.compose_deck(text).encode()).hexdigest()
            pins = {"testbench_sha256": sha, "composed_deck_sha256": composed, **provenance}
            return dict(reduced, provenance=dict(reduced["provenance"], **pins)), sha

        refused("absent deck", reduced, ("sha256 None", ran))
        _reduction, edited = ran_deck("* another bench\n.end\n")
        refused("edited deck", reduced, (edited, ran))
        headless, _sha = ran_deck(".include './corner.inc'\n* not a header\n")
        refused("deck without a header", headless, ("no header comment",))

        # the reduction's own path is never read: each of these names a deck
        # whose two hashes it carries, outside the family's testbench
        elsewhere = Path(td) / "elsewhere.spice"
        for case, named in (
            ("absolute testbench path", str(elsewhere)),
            ("escaping testbench path", "../elsewhere.spice"),
            ("absolute path of the tree's own deck", str(deck)),
        ):
            other, _sha = ran_deck("* eqn = wl_en_n\n.end\n", elsewhere, testbench=named)
            shutil.copyfile(elsewhere, deck)
            refused(case, other, (named, reduced["provenance"]["testbench"]))
        linked, _sha = ran_deck("* eqn = wl_en_n\n.end\n", elsewhere)
        deck.unlink()
        deck.symlink_to(elsewhere)
        refused("testbench linked from outside the tree", linked, ("outside this tree", str(elsewhere.resolve())))
        deck.unlink()

        source = ".include './corner.inc'\n.include '@@REPO_ROOT@@/design/netlist/io_slice.spice'\n"
        other, sha = ran_deck(f"* bench A\n*   eqn: held at `VDDC`\n{source}* not the header\n")
        exp = Path(td) / "sim" / "sa-offset"
        _mint(exp, other, klt, repo_root=tree)
        record = (exp / "mc/records/r.md").read_text()
        check(
            "bench conditions are the tree deck's header and its sha256",
            f"(sha256 `{sha}`), the deck this campaign ran, verbatim:\n\n"
            "```\n* bench A\n*   eqn: held at `VDDC`\n```\n" in record,
        )
        check("nothing past the header is quoted", "not the header" not in record)
        check("no bench text of the minter's own", "Sense-amp" not in record and "wl_en" not in record)


def _files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_mint_refuses_an_incomplete_reduction():
    """The record states the declared draw counts and names the stored
    reduction for every seed and exclusion reason, so a reduction that lacks
    any of them mints nothing. `reduce` checks a request's unit list against
    its report, not against the counts the request declares."""
    with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, KLT_CALLS=str(Path(td) / "calls.txt")):
        reduced, _request = _reduced_and_request(td)
        klt = _stub_klt(td)
        exp = Path(td) / "sim" / "sa-offset"
        text, cid = json.dumps(reduced), "ss_125c_3.63v"

        def exclude(draw, **error):
            draw.pop("error")
            draw.update(outcome=None, **error)

        for kind in ("mm", "ctrl", "nc"):
            for case, edit, needle in (
                ("seed missing", lambda lv: lv["samples"][1].pop("seed"), "sample 1: no seed"),
                ("seed null", lambda lv: lv["samples"][1].update(seed=None), "sample 1: no seed"),
                ("reason missing", lambda lv: exclude(lv["samples"][1]), "sample 1: excluded without a reason"),
                ("reason null", lambda lv: exclude(lv["samples"][1], error=None), "sample 1: excluded without a reason"),
                ("reason empty", lambda lv: exclude(lv["samples"][1], error=""), "sample 1: excluded without a reason"),
                ("first draw missing", lambda lv: lv["samples"].pop(0), "the 2 declared draw(s)"),
                ("last draw missing", lambda lv: lv["samples"].pop(), "the 2 declared draw(s)"),
                ("draw repeated", lambda lv: lv["samples"].append(lv["samples"][0]), "the 2 declared draw(s)"),
            ):
                bad = json.loads(text)
                edit(bad["corners"][1]["kinds"][kind]["levels"][0])
                _refuses_to_mint(f"{kind} {case}", exp, bad, klt, f"{cid} {kind} level 0", needle)
            bad = json.loads(text)
            bad["corners"][1]["kinds"][kind]["levels"].pop()
            _refuses_to_mint(f"{kind} level missing", exp, bad, klt, f"{cid} {kind}: 1 of 2 levels")
            bad = json.loads(text)
            del bad["corners"][1]["kinds"][kind]
            _refuses_to_mint(f"{kind} batch missing", exp, bad, klt, f"{cid} {kind}: 0 of 2 levels")
        _mint(exp, json.loads(text), klt)
        check("the unedited reduction mints", (exp / "mc/records/r.md").is_file())


def _refuses_to_mint(case, exp, reduced, klt, *needles):
    try:
        _mint(exp, reduced, klt)
        check(f"{case} refuses", False, "minted")
    except SystemExit as e:
        check(f"{case} is named", all(n in str(e) for n in needles), str(e))
    check(f"{case} writes nothing", not exp.exists())
    shutil.rmtree(exp, ignore_errors=True)  # one wrong mint must not refuse the next


def test_mint_refuses_a_taken_id():
    """Any one file of an earlier mint, or of a run already stored under the
    id, takes it: the mint refuses and every byte in the tree stands. So does
    a samples document that lands after the check."""
    with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, KLT_CALLS=str(Path(td) / "calls.txt")):
        reduced, _request = _reduced_and_request(td)
        klt = _stub_klt(td)
        tree = Path(td) / "tree"
        deck = tree / reduced["provenance"]["testbench"]
        deck.parent.mkdir(parents=True)
        shutil.copyfile(mt.REPO_ROOT / reduced["provenance"]["testbench"], deck)
        exp = tree / "sim" / "sa-offset"
        stems = ["r" + suffix for _kind, suffix in mt.KIND_DOCS]
        for taken in (
            tree / "manifests/artifacts/sa-offset-mc-r.manifest.json",
            tree / "manifests/artifacts/sa-offset-mc-r.summary.md",
            exp / "mc/records/r.md",
            *(exp / "mc/samples" / f"{s}.json" for s in stems),
            *(exp / "mc/yield-reports" / f"{s}.{ext}" for s in stems for ext in ("json", "txt")),
        ):
            taken.parent.mkdir(parents=True, exist_ok=True)
            taken.write_bytes(b"existing evidence\n")
            before = _files(tree)
            try:
                _mint(exp, reduced, klt, repo_root=tree)
                check(f"{taken.name} takes the id", False, "minted")
            except SystemExit as e:
                check(f"refusal names {taken.name}", f"{taken} already exists" in str(e), str(e))
            check(f"{taken.name} alone: every byte stands", _files(tree) == before)
            taken.unlink()

        taken = exp / "mc/samples/r.json"
        records_document = tc.records_document

        def another_writer_lands(*args):
            taken.write_bytes(b"another writer's evidence\n")
            return records_document(*args)

        before = _files(tree)
        with patch.object(tc, "records_document", another_writer_lands):
            try:
                _mint(exp, reduced, klt, repo_root=tree)
                check("lost race refuses", False, "minted")
            except SystemExit as e:
                check("lost race names the samples document", f"{taken} already exists" in str(e), str(e))
        check(
            "lost race leaves the other writer's file and adds nothing else",
            _files(tree) == {**before, str(taken.relative_to(tree)): b"another writer's evidence\n"},
        )
        taken.unlink()
        _mint(exp, reduced, klt, repo_root=tree)
        check("the freed id mints", (exp / "mc/records/r.md").is_file())


def test_mint_refuses_a_deck_variant():
    """A `deck_variant` keeps the source's hash but runs another circuit, which
    the source's header does not describe (#2421)."""

    def select_column_0(deck):
        selected = deck.replace("VCS0 csel0 0 DC 0\n", "VCS0 csel0 0 DC VDDC\n")
        check("variant changes a card the header describes", selected != deck)
        return selected

    with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, KLT_CALLS=str(Path(td) / "calls.txt")):
        reduced, _request = _reduced_and_request(td, deck_variant=select_column_0)
        provenance = reduced["provenance"]
        committed = (mt.REPO_ROOT / provenance["testbench"]).read_bytes()
        check(
            "variant run is recorded under the committed deck's source hash",
            reduced["overall"] == "recorded"
            and provenance["testbench_sha256"] == hashlib.sha256(committed).hexdigest(),
        )
        exp = Path(td) / "sim" / "sa-offset"
        try:
            _mint(exp, reduced, _stub_klt(td))
            check("deck variant refuses", False, "minted")
        except SystemExit as e:
            composed = hashlib.sha256(da.compose_deck(committed.decode()).encode()).hexdigest()
            check("deck variant names both hashes", composed in str(e) and provenance["composed_deck_sha256"] in str(e), str(e))
        check("deck variant writes nothing", not exp.exists())


def test_cli_mint_and_identity_refusals():
    """The CLI mints from `--reduced` alone, with one time and one sha in the
    record id and the record; a failing `klt --version` or `git rev-parse`
    stops it before it writes anything (#985)."""
    with tempfile.TemporaryDirectory() as td:
        reduced, _request = _reduced_and_request(td)
        path = Path(td) / "reduced.json"
        path.write_text(json.dumps(reduced))
        bad_klt = Path(td) / "klt-broken"
        bad_klt.write_text("#!/bin/sh\necho stub version failure >&2\nexit 3\n")
        bad_klt.chmod(0o755)
        klt = _stub_klt(td)
        root = Path(td) / "root"
        with patch.object(mt, "REPO_ROOT", root):
            for case, exe, env, needle in (
                ("klt --version", bad_klt, {}, "stub version failure"),
                ("git rev-parse", klt, {"GIT_DIR": str(Path(td) / "no-git")}, "not a git repository"),
            ):
                try:
                    with patch.dict(os.environ, env):
                        mt.main(["--reduced", str(path), "--klt", str(exe)])
                    check(f"failing {case} refuses", False, "minted")
                except SystemExit as e:
                    check(f"failing {case} is named", needle in str(e), str(e))
                check(f"failing {case} writes nothing", not root.exists())

            with patch.dict(os.environ, KLT_CALLS=str(Path(td) / "calls.txt")):
                supersedes = "20261221-195243-52c52c32 (the latch's pull-ups are off in the strobe since #869)"
                check("cli mints", mt.main(["--reduced", str(path), "--klt", str(klt), "--supersedes", supersedes]) == 0)
        (record,) = root.glob("sim/sa-offset/mc/records/*.md")
        rid = re.fullmatch(r"(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)-([0-9a-f]{7,})", record.stem)
        check("record id format", rid is not None, record.stem)
        if rid:
            y, mo, d, h, mi, s, sha = rid.groups()
            text = record.read_text()
            check("record timestamp is the id's", f": {y}-{mo}-{d}T{h}:{mi}:{s}Z / agent-builder" in text)
            check("record git sha is the id's", f"**git**: `{sha}`" in text)
            check("record Supersedes line verbatim", f"- **Supersedes**: {supersedes}\n" in text)
            script = text.split("```bash\n", 1)[1].split("```", 1)[0].replace("\\\n", " ")
            argv = shlex.split(script.splitlines()[-1])
            check("replayed mint supersedes the same record", argv[-2:] == ["--supersedes", supersedes], argv)


def test_gof_notes():
    level = {"stimulus": 0.1, "n": 40, "high": 1, "ci": [0.0, 0.13]}
    top = {"stimulus": 0.5, "n": 40, "high": 40, "ci": [0.91, 1.0]}
    corner = {
        "name": "tt_25c_3.30v",
        "fit": _fit(0.38, 0.076),
        "levels": [level, top],
        "goodness_of_fit": {"p_value": 1e-50, "pearson_chi2": 272.0, "reliable": False},
    }
    (note,) = mt.gof_notes({"corners": [corner]})
    for needle in ("The 0.1 V level", "1/40", "unreliable", "between 0.1 V and 0.5 V"):
        check(f"gof note has {needle!r}", needle in note, note)
    no_bracket = "the levels do not bracket the 50 % point"
    for case, levels, expected in (
        (
            "tightest endpoints",
            [dict(top, stimulus=0.6), dict(level, stimulus=0), top, dict(level, stimulus=-0.1)],
            "the 50 % point lies between 0 V and 0.5 V",
        ),
        (
            "zero upper endpoint",
            [dict(level, stimulus=-0.1), dict(top, stimulus=0)],
            "the 50 % point lies between -0.1 V and 0 V",
        ),
        ("missing lower endpoint", [dict(level, ci=[0.0, 0.5]), top], no_bracket),
        ("missing upper endpoint", [level, dict(top, ci=[0.5, 1.0])], no_bracket),
        ("equal endpoints", [level, dict(top, stimulus=0.1)], no_bracket),
        ("inverted endpoints", [dict(level, stimulus=0.6), top], no_bracket),
    ):
        (note,) = mt.gof_notes({"corners": [dict(corner, levels=levels)]})
        check(case, expected in note, note)
    corner["goodness_of_fit"]["p_value"] = 0.5
    check("good fit has no note", mt.gof_notes({"corners": [corner]}) == [])


if __name__ == "__main__":
    raise SystemExit(run(globals()))
