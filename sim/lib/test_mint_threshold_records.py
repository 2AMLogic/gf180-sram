#!/usr/bin/env python3
"""Offline contract tests for sim/lib/mint_threshold_records.py (issue #856).

No ngspice, no PDK, no fleet and no `klt`: the fit reports below come from a
stub executable. Nothing here is physical evidence.

Run: python3 sim/lib/test_mint_threshold_records.py   (or via `npm run test`)
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mint_threshold_records as mt  # noqa: E402
import threshold_campaign as tc  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if not cond:
        FAILURES.append(f"{name}: {detail}")


def _fit(mu, sigma, status="ok"):
    if status != "ok":
        return {"status": status, "reason": "x", "mu": None, "sigma": None, "mu_ci": None, "sigma_ci": None}
    return {
        "status": "ok",
        "reason": None,
        "mu": mu,
        "sigma": sigma,
        "mu_ci": {"lower": mu - 0.01, "upper": mu + 0.01},
        "sigma_ci": {"lower": sigma * 0.8, "upper": sigma * 1.25},
        "goodness_of_fit": None,
    }


def _stub_klt(dirpath):
    """A `klt` stand-in: records its argv and cwd, and answers with a canned
    report whose fit scales with the records document's name."""
    klt = Path(dirpath) / "klt"
    klt.write_text("""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
assert args[0] == "yield-threshold", args
path, fmt = args[1], ("json" if "--format" in args and args[args.index("--format") + 1] == "json" else "text")
assert path.startswith("../samples/"), path
scale = 3.0 if "negative-control" in path else 1.0
corners = []
for name in ("tt_25c_3.30v", "ss_125c_2.97v"):
    corners.append({"name": name, "n_samples": 10, "excluded": {"errored": 0, "inconclusive": 0},
                    "fit": {"status": "ok", "reason": None, "mu": 0.25, "sigma": 0.03 * scale,
                            "mu_ci": {"lower": 0.24, "upper": 0.26},
                            "sigma_ci": {"lower": 0.024 * scale, "upper": 0.04 * scale},
                            "goodness_of_fit": None},
                    "goodness_of_fit": {"p_value": 0.5, "reliable": True}})
    if name.startswith("ss") and scale == 1.0:
        pass
json.dump({"schema_version": 1, "status": "reported", "corners": corners}, sys.stdout) if fmt == "json" \\
    else print("text report for", path)
with open(os.environ["KLT_CALLS"], "a") as fh:
    fh.write(os.getcwd() + " " + " ".join(args) + "\\n")
""")
    klt.chmod(klt.stat().st_mode | stat.S_IEXEC)
    return klt


def _reduced_and_request(td):
    request = tc.build_request(
        "sa-offset",
        Path(td) / "stage",
        ["tt:25:3.30", "ss:125:2.97"],
        tc.parse_levels(["0.20", "0.35"]),
        n=2,
        n_control=2,
        n_nc=2,
        nc_mismatch_scale=3.0,
        seed=20261221,
    )
    units = request["x_gf180_sram_adapter"]["units"]
    outdir = Path(td) / "out"
    rep_units = []
    for m in units:
        ud = outdir / m["id"]
        ud.mkdir(parents=True)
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
    report = {"mode": "decks", "status": "pass", "units": rep_units, "outdir": str(outdir)}
    reduced = tc.reduce_report("sa-offset", request, report, outdir=outdir)
    return reduced, request


def test_helpers():
    check("corner_spec", mt.corner_spec("ff_-40c_2.97v") == "ff:-40:2.97")
    check("corner_spec nominal", mt.corner_spec("tt_25c_3.30v") == "tt:25:3.30")
    check("corner_spec hot", mt.corner_spec("ss_125c_3.63v") == "ss:125:3.63")
    check("ci", mt.ci(0.1, 0.2) == "[0.1, 0.2]" and mt.ci(None, None) == "-")
    check("ci_of", mt.ci_of(_fit(0.25, 0.03), "mu_ci") == "[0.24, 0.26]")
    check("ci_of degenerate", mt.ci_of(_fit(0, 0, "separated"), "mu_ci") == "-")
    check("ci_of none", mt.ci_of(None, "mu_ci") == "-")
    verdict, ratio = mt.control_verdict(_fit(0.25, 0.03), _fit(0.25, 0.09))
    check("control detected by sigma", verdict == "detected (sigma)" and abs(ratio - 3) < 1e-9, f"{verdict} {ratio}")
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


def test_mint():
    with tempfile.TemporaryDirectory() as td:
        reduced, request = _reduced_and_request(td)
        check("reduction recorded", reduced["overall"] == "recorded")
        klt = _stub_klt(td)
        os.environ["KLT_CALLS"] = str(Path(td) / "calls.txt")
        Path(os.environ["KLT_CALLS"]).write_text("")
        exp = Path(td) / "sim" / "sa-offset"
        rid, _summary = mt.mint(
            reduced,
            request,
            "sim/sa-offset",
            exp / "mc" / "yield-reports",
            exp / "mc" / "raw-logs" / "20261221-000000-abc1234",
            exp / "mc" / "records",
            exp / "mc" / "samples",
            record_id="20261221-000000-abc1234",
            timestamp="2026-12-21T00:00:00Z",
            git_sha="abc1234",
            klt_ver="klt 0.0.0-stub",
            author="agent-builder",
            klt=str(klt),
        )
        check("mint returns id", rid == "20261221-000000-abc1234")
        mc = exp / "mc"
        for name in (
            "samples/20261221-000000-abc1234.json",
            "samples/20261221-000000-abc1234.negative-control.json",
            "samples/20261221-000000-abc1234.determinism-control.json",
            "yield-reports/20261221-000000-abc1234.json",
            "yield-reports/20261221-000000-abc1234.negative-control.txt",
            "yield-reports/20261221-000000-abc1234.determinism-control.txt",
            "raw-logs/20261221-000000-abc1234/tt_25c_3.30v.log",
            "raw-logs/20261221-000000-abc1234/summary.json",
            "records/20261221-000000-abc1234.md",
        ):
            check(f"minted {name}", (mc / name).is_file())
        doc = json.loads((mc / "samples/20261221-000000-abc1234.json").read_text())
        check(
            "samples doc is the records document",
            [c["name"] for c in doc["corners"]] == ["tt_25c_3.30v", "ss_125c_2.97v"]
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
            "| `ss_125c_2.97v` | 2 levels | 1/2 | `?1` | NOT DETERMINISTIC |",
            "| `tt_25c_3.30v` | 2 levels | 2/2 | `01` | PINNED |",
            "| `ss_125c_2.97v` | 10 | 0 | 0.25 | [0.24, 0.26] | 0.09 | [0.072, 0.12] | detected (sigma x3.00) |",
            "--corner tt:25:3.30 --corner ss:125:2.97",
            "--level 0.20 --level 0.35",
            "--nc-mismatch-scale 3",
            "klt 0.0.0-stub",
            "text report for ../samples/20261221-000000-abc1234.json",
            "text report for ../samples/20261221-000000-abc1234.negative-control.json",
            "text report for ../samples/20261221-000000-abc1234.determinism-control.json",
        ):
            check(f"record has {needle!r}", needle in record)
        check("record has no absolute scratch path", str(td) not in record)
        log = (mc / "raw-logs/20261221-000000-abc1234/tt_25c_3.30v.log").read_text()
        first = request["x_gf180_sram_adapter"]["units"][0]
        check(
            "raw log line",
            f"level 0 stimulus=0.2 V sample 0 seed={first['seed']}: RESULT: sa_decided_high = 0" in log,
            log[:400],
        )
        ss_log = (mc / "raw-logs/20261221-000000-abc1234/ss_125c_2.97v.log").read_text()
        check("raw log error line", "RESULT-ERROR: unresolved" in ss_log and "RESULT-ERROR" not in log)
        check("raw log kinds", log.count("=== corner") == 3)
        s = json.loads((mc / "raw-logs/20261221-000000-abc1234/summary.json").read_text())
        check("summary corners", [c["corner_id"] for c in s["corners"]] == ["tt_25c_3.30v", "ss_125c_2.97v"])
        check(
            "summary fit",
            s["corners"][0]["fit"]["mu"] == 0.25
            and s["corners"][0]["negative_control"]["verdict"] == "detected (sigma)",
        )
        check("summary pdk", s["provenance"]["pdk"]["version"] == mt.PDK_PIN and s["provenance"]["seed"] == 20261221)
        check("summary levels", s["provenance"]["levels"] == [0.20, 0.35])
        check("summary yield status", s["yield_threshold_status"]["mm"] == "no limits declared, ok at 2/2 corners")
        try:
            mt.mint(
                reduced,
                request,
                "sim/sa-offset",
                exp / "mc" / "yield-reports",
                exp / "mc" / "raw-logs" / "20261221-000000-abc1234",
                exp / "mc" / "records",
                exp / "mc" / "samples",
                record_id="20261221-000000-abc1234",
                timestamp="t",
                git_sha="g",
                klt_ver="v",
                author="a",
                klt=str(klt),
            )
            check("refuse to re-mint an id", False, "accepted")
        except SystemExit:
            pass
        reduced["overall"] = "OPEN"
        try:
            mt.mint(
                reduced,
                request,
                "sim/sa-offset",
                exp / "mc" / "yield-reports",
                exp / "mc" / "raw-logs" / "x",
                exp / "mc" / "records",
                exp / "mc" / "samples",
                record_id="x",
                timestamp="t",
                git_sha="g",
                klt_ver="v",
                author="a",
                klt=str(klt),
            )
            check("refuse an OPEN reduction", False, "accepted")
        except SystemExit:
            pass
        del os.environ["KLT_CALLS"]


def test_mint_not_collected():
    with tempfile.TemporaryDirectory() as td:
        reduced, request = _reduced_and_request(td)
        klt = _stub_klt(td)
        os.environ["KLT_CALLS"] = str(Path(td) / "calls.txt")
        Path(os.environ["KLT_CALLS"]).write_text("")
        exp = Path(td) / "sim" / "sa-offset"
        cid = "ss_125c_2.97v"
        for c in reduced["corners"]:
            if c["corner_id"] == cid:
                c["kinds"]["mm"]["levels"][0]["samples"].append(
                    dict(c["kinds"]["mm"]["levels"][0]["samples"][0], outcome=None, error="engine timed out")
                )
        mt.mint(
            reduced,
            request,
            "sim/sa-offset",
            exp / "mc" / "yield-reports",
            exp / "mc" / "raw-logs" / "r",
            exp / "mc" / "records",
            exp / "mc" / "samples",
            record_id="r",
            timestamp="t",
            git_sha="g",
            klt_ver="v",
            author="a",
            klt=str(klt),
        )
        check(
            "errored draw is a record, not an outcome",
            {"stimulus": 0.2, "status": "errored"}
            in json.loads((exp / "mc/samples/r.json").read_text())["corners"][1]["records"],
        )
        del os.environ["KLT_CALLS"]


def main():
    for t in (test_helpers, test_mint, test_mint_not_collected):
        t()
    if FAILURES:
        for f in FAILURES[:10]:
            print("FAIL", f)
        print(f"{len(FAILURES)} failure(s)")
        return 1
    print("test_mint_threshold_records: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
