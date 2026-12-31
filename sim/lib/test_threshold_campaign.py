#!/usr/bin/env python3
"""Offline contract tests for sim/lib/threshold_campaign.py (issue #856).

No ngspice, no PDK, no fleet. Reports below are hand-built STUBS that exercise
the reducer's contract (coverage, shapes, failure handling); nothing here is
physical evidence and no stub result may be quoted as a measurement.

Run: python3 sim/lib/test_threshold_campaign.py   (or via `npm run test`)
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deck_adapter as da  # noqa: E402
import run_mc_campaign as mc  # noqa: E402
import threshold_campaign as tc  # noqa: E402
from checks import check, run  # noqa: E402

REPO = da.REPO_ROOT
LEVELS = tc.parse_levels(["-0.10", "0.20", "0.35"])
CORNERS = ["tt:25:3.30", "ss:125:2.97"]


def _cli(*argv):
    """threshold_campaign.py as a real process: (exit status, stdout, stderr)."""
    p = subprocess.run(
        [sys.executable, "-X", "utf8", str(REPO / "sim/lib/threshold_campaign.py"), *map(str, argv)],
        capture_output=True,
        text=True,
    )
    return p.returncode, p.stdout, p.stderr


def _build(td, **kw):
    args = {
        "n": 3,
        "n_control": 2,
        "n_nc": 2,
        "nc_mismatch_scale": 3.0,
        "seed": 20261221,
    }
    args.update(kw)
    return tc.build_request("sa-offset", Path(td) / "stage", CORNERS, LEVELS, **args)


def _stub(
    request,
    outdir,
    *,
    drop=(),
    outcomes=None,
    errors=(),
    nostdout=(),
    timeouts=(),
    deck_sha256=None,
):
    """Hand-built stub deck report. NOT a measurement.

    `outcomes` maps unit id -> "0"/"1" (default: decided high iff the
    stimulus is at least 0.20); a unit in `errors` prints a RESULT-ERROR
    instead; a unit in `nostdout` prints nothing; one in `timeouts` timed out.
    """
    outcomes = outcomes or {}
    units = []
    for m in request["x_gf180_sram_adapter"]["units"]:
        uid = m["id"]
        if uid in drop:
            continue
        ud = Path(outdir) / uid
        # the run directory holds the inputs the unit actually ran with
        staged = Path(outdir).parent / "stage" / "units" / uid
        shutil.copytree(staged, ud, dirs_exist_ok=True)
        if uid in errors:
            text = "RESULT-ERROR: sa_offset -- unresolved\n"
        elif uid in nostdout:
            text = ""
        else:
            value = outcomes.get(uid, "1" if m["stimulus"] >= 0.20 else "0")
            text = f"RESULT: sa_diff_v = -2.5\nRESULT: {request['x_gf180_sram_adapter']['key']} = {value}\n"
        (ud / "stdout.bin").write_bytes(text.encode())
        (ud / "stderr.bin").write_bytes(b"")
        timed = uid in timeouts
        unit = {
            "id": uid,
            "status": "timeout" if timed else "pass",
            "exit_code": None if timed else 0,
            "timed_out": timed,
            "stdout": f"{uid}/stdout.bin",
            "stderr": f"{uid}/stderr.bin",
            "missing_outputs": [],
        }
        unit["deck_sha256"] = (
            request["x_gf180_sram_adapter"]["composed_deck_sha256"] if deck_sha256 is None else deck_sha256
        )
        units.append(unit)
    return {
        "mode": "decks",
        "status": "pass",
        "unit_count": len(units),
        "units": units,
        "outdir": str(outdir),
    }


def test_levels_rule():
    texts = ["-0.10", "0.20", "0.35"]
    check(
        "levels parsed",
        tc.parse_levels(texts) == [("-0.10", -0.10), ("0.20", 0.20), ("0.35", 0.35)],
    )
    for bad in (["0.20", "0.10"], ["0.10", "0.10"], ["0.10"]):
        try:
            tc.parse_levels(bad)
            check(f"refuse levels {bad}", False, "accepted")
        except ValueError:
            pass


def test_plan_identity():
    cids, manifest = tc.plan(
        CORNERS,
        LEVELS,
        n=3,
        n_control=2,
        n_nc=2,
        seed=7,
        nc_mismatch_scale=3.0,
    )
    check("plan corners", cids == ["tt_25c_3.30v", "ss_125c_2.97v"], str(cids))
    check("plan size", len(manifest) == 2 * 3 * (3 + 2 + 2), str(len(manifest)))
    check("plan ids unique", len({m["id"] for m in manifest}) == len(manifest))
    check("plan seeds unique", len({m["seed"] for m in manifest}) == len(manifest))
    for m in manifest:
        want = mc.derive_seed(
            7,
            m["corner_id"],
            f"{m['kind']}-{tc.level_tag(m['level_index'])}",
            m["index"],
        )
        check(f"seed identity {m['id']}", m["seed"] == want)
        check(
            f"unit id {m['id']}",
            m["id"] == f"mc.{m['corner_id']}.{m['kind']}.{m['index']:05d}.{tc.level_tag(m['level_index'])}",
        )
        check(
            f"sw {m['id']}",
            m["sw_stat_mismatch"] == {"mm": 1.0, "ctrl": 0.0, "nc": 3.0}[m["kind"]],
        )
        check(
            f"stimulus text {m['id']}",
            m["stimulus_text"] == LEVELS[m["level_index"]][0] and m["stimulus"] == LEVELS[m["level_index"]][1],
        )


def test_build_stages_stimulus():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        meta = req["x_gf180_sram_adapter"]
        fam = tc.THRESHOLD_FAMILIES["sa-offset"]
        check("campaign tag", meta["campaign"] == tc.CAMPAIGN)
        check(
            "request keys",
            sorted(k for k in req if k != "x_gf180_sram_adapter") == ["decks", "engine", "options"],
            str(sorted(req)),
        )
        check(
            "decks = manifest",
            [d["id"] for d in req["decks"]] == [m["id"] for m in meta["units"]],
        )
        check(
            "levels recorded",
            [lv["stimulus"] for lv in meta["levels"]] == [-0.10, 0.20, 0.35],
        )
        check(
            "counts recorded",
            (
                meta["n_mismatch"],
                meta["n_determinism_control"],
                meta["n_negative_control"],
                meta["nc_mismatch_scale"],
                meta["base_seed"],
            )
            == (3, 2, 2, 3.0, 20261221),
        )
        check(
            "key recorded",
            meta["key"] == "sa_decided_high" and meta["stimulus_param"] == "SA_STIM",
        )
        tb = (REPO / fam["exp_dir"] / "testbench" / fam["testbench"]).read_bytes()
        deck = da.compose_deck(tb.decode()).encode()
        check(
            "composed deck sha",
            meta["composed_deck_sha256"] == hashlib.sha256(deck).hexdigest(),
        )
        check("testbench sha", meta["testbench_sha256"] == hashlib.sha256(tb).hexdigest())
        check(
            "spiceinit sha",
            meta["spiceinit_sha256"] == hashlib.sha256(da.SPICEINIT_TEXT.encode()).hexdigest(),
        )
        check(
            "staged_inputs",
            [s["path"] for s in meta["staged_inputs"]] == ["design/netlist/io_slice.spice"],
        )
        for m, d in zip(meta["units"], req["decks"]):
            ud = Path(td) / "stage" / "units" / m["id"]
            check(
                f"deck bytes {m['id']}",
                (Path(td) / "stage" / d["deck"]).read_bytes() == deck,
            )
            check(
                f"spiceinit {m['id']}",
                (ud / ".spiceinit").read_text() == da.SPICEINIT_TEXT,
            )
            check(
                f"spiceinit declared {m['id']}",
                [i["name"] for i in d["inputs"]] == [".spiceinit"] and "outputs" not in d,
            )
            check(
                f"DUT staged {m['id']}",
                (ud / "design/netlist/io_slice.spice").read_bytes()
                == (REPO / "design/netlist/io_slice.spice").read_bytes(),
            )
            inc = (ud / "corner.inc").read_text()
            base = mc.build_corner_inc(
                f"$PDK_ROOT/{da.MODEL_REL}",
                m["process"],
                m["temp"],
                m["vdd"],
                m["seed"],
                m["sw_stat_mismatch"],
            )
            check(
                f"corner.inc {m['id']}",
                inc == base + f".param SA_STIM={m['stimulus_text']}\n" and ".param VDDC=" in base,
                inc,
            )
            check(
                f"corner.inc sha {m['id']}",
                m["corner_inc_sha256"] == hashlib.sha256(inc.encode()).hexdigest(),
            )
        inc0 = (Path(td) / "stage/units" / meta["units"][0]["id"] / "corner.inc").read_text()
        check("stimulus text verbatim in deck", ".param SA_STIM=-0.10\n" in inc0, inc0)
        try:
            tc.build_request(
                "sa-offset",
                Path(td) / "one",
                ["tt:25:3.30"],
                LEVELS,
                n=1,
                n_control=1,
                n_nc=0,
                seed=1,
            )
            check("refuse one corner", False, "accepted")
        except ValueError:
            pass
        one = tc.build_request(
            "sa-offset",
            Path(td) / "resubmit",
            ["tt:25:3.30"],
            LEVELS,
            n=1,
            n_control=1,
            n_nc=0,
            seed=1,
            resubmit_member=True,
        )
        check(
            "resubmit member stages one corner",
            len(one["decks"]) == 3 * 2 and one["x_gf180_sram_adapter"]["corners"] == ["tt_25c_3.30v"],
        )
        try:
            tc.build_request(
                "sa-offset",
                Path(td) / "bad",
                ["tt:25:9.30", "ss:125:2.97"],
                LEVELS,
                n=1,
                n_control=1,
                n_nc=0,
                seed=1,
            )
            check("refuse unratified corner", False, "accepted")
        except ValueError:
            pass


def _missing_decision(parsed):
    outcome, error, infra_failure = parsed
    return outcome is None and error.startswith("expected one RESULT") and infra_failure is True


def test_outcome_from_log():
    key = "sa_decided_high"
    check(
        "high",
        tc.outcome_from_log("RESULT: sa_diff_v = -2.5\nRESULT: sa_decided_high = 1\n", key) == (True, None, False),
    )
    check(
        "low",
        tc.outcome_from_log("RESULT: sa_decided_high = 0\n", key) == (False, None, False),
    )
    check(
        "error line",
        tc.outcome_from_log("RESULT-ERROR: sa_offset -- unresolved\n", key)
        == (None, "RESULT-ERROR: sa_offset -- unresolved", False),
    )
    check(
        "no result",
        _missing_decision(tc.outcome_from_log("blast\n", key)),
    )
    check(
        "malformed",
        _missing_decision(tc.outcome_from_log("RESULT: sa_decided_high = 2\n", key)),
    )
    check(
        "duplicate",
        _missing_decision(tc.outcome_from_log("RESULT: sa_decided_high = 1\nRESULT: sa_decided_high = 0\n", key)),
    )
    check(
        "error line quoting the missing-result wording is not infra",
        tc.outcome_from_log("RESULT-ERROR: expected one RESULT\n", key)
        == (None, "RESULT-ERROR: expected one RESULT", False),
    )
    check(
        "other key ignored",
        tc.outcome_from_log("RESULT: sa_diff_v = 1\nRESULT: sa_decided_high = 0\n", key) == (False, None, False),
    )


def _level(result, cid, kind, li):
    return result["corners"][cid]["kinds"][kind]["levels"][li]


def test_reduce_recorded():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        out = Path(td) / "out"
        rep = _stub(req, out)
        with patch.object(da, "unit_stream_relpath", wraps=da.unit_stream_relpath) as resolve:
            res = tc.reduce_report("sa-offset", req, rep, outdir=out)
        check("resolve each unit's streams once", resolve.call_args_list == [
            call(unit, unit["id"], stream, base=out) for unit in rep["units"] for stream in ("stdout", "stderr")
        ])
        check(
            "recorded",
            res["overall"] == "recorded",
            json.dumps(res["coverage_errors"]) + str(res["infra_failures"]),
        )
        check(
            "corners",
            [c["corner_id"] for c in res["corners"]] == ["tt_25c_3.30v", "ss_125c_2.97v"],
        )
        mm = _level(res, 0, "mm", 0)
        check(
            "level shape",
            mm["stimulus"] == -0.10 and [d["index"] for d in mm["samples"]] == [0, 1, 2],
        )
        check("outcomes", [d["outcome"] for d in mm["samples"]] == [False, False, False])
        check(
            "seeds carried",
            [d["seed"] for d in mm["samples"]] == [m["seed"] for m in req["x_gf180_sram_adapter"]["units"][:3]],
        )
        check(
            "high level",
            [d["outcome"] for d in _level(res, 0, "mm", 2)["samples"]] == [True, True, True],
        )
        check("kinds", sorted(res["corners"][1]["kinds"]) == ["ctrl", "mm", "nc"])
        doc = tc.records_document(res, "mm")
        check(
            "records doc corners",
            [c["name"] for c in doc["corners"]] == ["tt_25c_3.30v", "ss_125c_2.97v"],
        )
        check("records doc size", [len(c["records"]) for c in doc["corners"]] == [9, 9])
        check(
            "records doc first",
            doc["corners"][0]["records"][0] == {"stimulus": -0.10, "outcome": False},
        )
        check(
            "records doc last",
            doc["corners"][0]["records"][-1] == {"stimulus": 0.35, "outcome": True},
        )
        check("nc doc", len(tc.records_document(res, "nc")["corners"][0]["records"]) == 6)


def test_reduce_shuffled_manifest_and_empty_corner():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        report = _stub(req, Path(td) / "out")
        meta = req["x_gf180_sram_adapter"]
        meta["units"].reverse()
        meta["corners"].insert(1, "ff_25c_3.30v")

        corners = tc.reduce_report("sa-offset", req, report)["corners"]
        check("requested corner order", [c["corner_id"] for c in corners] == meta["corners"])
        check("empty corner", corners[1]["kinds"] == {})
        for corner in (corners[0], corners[2]):
            check("first-seen kind order", list(corner["kinds"]) == ["nc", "ctrl", "mm"])
            for kind, group in corner["kinds"].items():
                check("level order", [lv["level_index"] for lv in group["levels"]] == [0, 1, 2])
                for level in group["levels"]:
                    indices = [draw["index"] for draw in level["samples"]]
                    check("draw order", indices == ([0, 1, 2] if kind == "mm" else [0, 1]))


def test_reduce_fails_closed():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        meta = req["x_gf180_sram_adapter"]
        first = meta["units"][0]["id"]
        rep = _stub(req, Path(td) / "o1", drop=(first,))
        res = tc.reduce_report("sa-offset", req, rep, outdir=Path(td) / "o1")
        check(
            "missing unit => OPEN",
            res["overall"] == "OPEN" and any("missing units" in e for e in res["coverage_errors"]),
            str(res["coverage_errors"]),
        )
        check(
            "missing unit keeps its draws",
            _level(res, 0, "mm", 0)["samples"][0]["outcome"] is None
            and _level(res, 0, "mm", 0)["samples"][0]["error"] == "no unit in report",
        )

        rep = _stub(req, Path(td) / "o2", deck_sha256="0" * 64)
        res = tc.reduce_report("sa-offset", req, rep, outdir=Path(td) / "o2")
        check(
            "deck drift => OPEN",
            res["overall"] == "OPEN" and any("deck bytes differ" in e for e in res["coverage_errors"]),
        )

        rep = _stub(req, Path(td) / "o3", deck_sha256=None)
        for u in rep["units"]:
            del u["deck_sha256"]
        res = tc.reduce_report("sa-offset", req, rep, outdir=Path(td) / "o3")
        check(
            "deck sha unreported => OPEN",
            res["overall"] == "OPEN" and any("not reported" in e for e in res["coverage_errors"]),
        )

        drifted = json.loads(json.dumps(req))
        drifted["x_gf180_sram_adapter"]["units"][5]["seed"] += 1
        rep = _stub(req, Path(td) / "o4")
        res = tc.reduce_report("sa-offset", drifted, rep, outdir=Path(td) / "o4")
        check(
            "seed drift => OPEN",
            res["overall"] == "OPEN" and any("seed drift" in e for e in res["coverage_errors"]),
        )

        rep = _stub(req, Path(td) / "o5", nostdout=(first,))
        res = tc.reduce_report("sa-offset", req, rep, outdir=Path(td) / "o5")
        check(
            "no RESULT => OPEN",
            res["overall"] == "OPEN" and any(f["id"] == first for f in res["infra_failures"]),
        )

        rep = _stub(req, Path(td) / "o6", timeouts=(first,))
        res = tc.reduce_report("sa-offset", req, rep, outdir=Path(td) / "o6")
        check(
            "timeout => OPEN",
            res["overall"] == "OPEN" and _level(res, 0, "mm", 0)["samples"][0]["error"] == "engine timed out",
        )

        rep = _stub(req, Path(td) / "o7", errors=(first,))
        res = tc.reduce_report("sa-offset", req, rep, outdir=Path(td) / "o7")
        check(
            "RESULT-ERROR is an errored draw, not infra",
            res["overall"] == "recorded" and _level(res, 0, "mm", 0)["samples"][0]["outcome"] is None,
            str(res["infra_failures"]),
        )
        check(
            "RESULT-ERROR excluded from outcomes",
            tc.records_document(res, "mm")["corners"][0]["records"][0] == {"stimulus": -0.10, "status": "errored"},
        )

        rep = _stub(req, Path(td) / "o8", outcomes={first: "1"})
        res = tc.reduce_report("sa-offset", req, rep, outdir=Path(td) / "o8")
        check(
            "outcome read from the log, not assumed",
            _level(res, 0, "mm", 0)["samples"][0]["outcome"] is True,
        )

        wrong = json.loads(json.dumps(req))
        wrong["x_gf180_sram_adapter"]["campaign"] = "monte-carlo"
        rep = _stub(req, Path(td) / "o9")
        res = tc.reduce_report("sa-offset", wrong, rep, outdir=Path(td) / "o9")
        check(
            "wrong campaign => OPEN",
            res["overall"] == "OPEN" and any("not a monte-carlo-threshold" in e for e in res["coverage_errors"]),
        )


def test_failed_unit_preserves_diagnostic():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td, n=1, n_control=0, n_nc=0)
        out = Path(td) / "out"
        report = _stub(req, out)
        report["status"] = "error"
        check("job-level error => OPEN", tc.reduce_report("sa-offset", req, report, outdir=out)["overall"] == "OPEN")
        diagnostic = {"severity": "error", "code": "pdk_stamp_not_comparable", "message": "no comparable worker stamp"}
        for unit in report["units"]:
            unit.update(status="error", diagnostics=[diagnostic])
        res = tc.reduce_report("sa-offset", req, report, outdir=out)
        check("collector failure => OPEN", res["overall"] == "OPEN")
        check(
            "every failed unit identified",
            {f["id"] for f in res["infra_failures"]} == {u["id"] for u in report["units"]},
        )
        for corner in res["corners"]:
            for level in corner["kinds"]["mm"]["levels"]:
                (draw,) = level["samples"]
                check("collector overrides successful stdout", draw["outcome"] is None)
                check(
                    "collector diagnostic retained",
                    all(s in (draw["error"] or "") for s in (diagnostic["code"], diagnostic["message"])),
                )


def test_executed_pdk():
    with tempfile.TemporaryDirectory() as td:
        for variant, revision, expected in (
            ("gf180mcuA", tc.PDK_PIN, "OPEN"),
            ("gf180mcuD", "0" * 40, "OPEN"),
            ("gf180mcuD", tc.PDK_PIN, "recorded"),
        ):
            stage = Path(td) / variant / revision
            req = _build(stage, n=1, n_control=0, n_nc=0, pdk_dir=stage / "versions" / revision / variant)
            out = stage / "out"
            res = tc.reduce_report("sa-offset", req, _stub(req, out), outdir=out)
            check("executed PDK eligibility", res["overall"] == expected, str(res["coverage_errors"]))
            if expected == "recorded":
                check("executed PDK provenance", res["provenance"]["pdk"] == {"variant": variant, "version": revision})
            else:
                check(
                    "PDK failure identifies input", any(variant in e and revision in e for e in res["coverage_errors"])
                )


def test_report_bound_to_request():
    """A report is refused against a request with another seed or stimulus,
    although unit ids and deck bytes are identical."""
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        out = Path(td) / "out"
        rep = _stub(req, out)
        other_seed = _build(Path(td) / "b", seed=2)
        shifted = tc.build_request(
            "sa-offset",
            Path(td) / "c" / "stage",
            CORNERS,
            tc.parse_levels(["0.00", "0.30", "0.60"]),
            n=3,
            n_control=2,
            n_nc=2,
            nc_mismatch_scale=3.0,
            seed=20261221,
        )
        for name, other in (("seed", other_seed), ("stimulus", shifted)):
            with patch.object(da, "_read_log", side_effect=AssertionError("log read with mismatched inputs")):
                res = tc.reduce_report("sa-offset", other, rep, outdir=out)
            check(
                f"other {name} => OPEN",
                res["overall"] == "OPEN" and any("do not match the request" in e for e in res["coverage_errors"]),
                str(res["coverage_errors"]),
            )
            check(
                f"other {name} => no outcome",
                _level(res, 0, "mm", 0)["samples"][0]["outcome"] is None,
            )
        first = req["x_gf180_sram_adapter"]["units"][0]["id"]
        inc = out / first / "corner.inc"
        inc.write_text(inc.read_text().replace("$PDK_ROOT", "/opt/pdk"))
        res = tc.reduce_report("sa-offset", req, rep, outdir=out)
        check(
            "engine's PDK_ROOT expansion accepted",
            res["overall"] == "recorded",
            str(res["coverage_errors"]),
        )
        (out / first / "corner.inc").unlink()
        res = tc.reduce_report("sa-offset", req, rep, outdir=out)
        check("no corner.inc => OPEN", res["overall"] == "OPEN")

        ids = [u["id"] for u in req["x_gf180_sram_adapter"]["units"]]
        for uid in ids[1:6]:
            (out / uid / "corner.inc").unlink()
        res = tc.reduce_report("sa-offset", req, rep, outdir=out)
        draws = [
            d["error"]
            for c in res["corners"]
            for k in c["kinds"].values()
            for level in k["levels"]
            for d in level["samples"]
            if d["error"]
        ]
        check("six unbound => every draw keeps its error", len(draws) == 6, str(draws))
        summary = [e for e in res["coverage_errors"] if e.startswith("executed inputs do not match")]
        check(
            "six unbound => full count, first five in manifest order",
            len(summary) == 1
            and " for 6 units: " in summary[0]
            and [uid for uid in ids if f"{uid} (" in summary[0]] == ids[:5]
            and sorted(ids[:5], key=lambda uid: summary[0].index(f"{uid} (")) == ids[:5],
            str(summary),
        )


def test_redacted_outdir():
    """klt redacts a run directory outside the checkout to `{"path": null,
    "scope": "external"}` (issue #886). Without `--outdir` such a report
    names no run directory: `reduce` must say so, name `--outdir DIR` and
    exit nonzero without a traceback -- never resolve the units' relative
    streams against the working directory, which is not the run's. An
    explicit directory, or a report that still carries its string path,
    reduces as before."""
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        out = Path(td) / "out"
        first = req["x_gf180_sram_adapter"]["units"][0]["id"]
        rep = _stub(req, out, errors=(first,))
        redacted = dict(rep, outdir={"path": None, "scope": "external"})
        request, report = Path(td) / "request.json", Path(td) / "report.json"
        request.write_text(json.dumps(req))
        report.write_text(json.dumps(redacted))

        rc, so, se = _cli("reduce", request, report)
        shown = so + se
        check("redacted outdir => nonzero", rc == 2, f"rc={rc}")
        check("redacted outdir => no traceback", "Traceback" not in shown, shown)
        check(
            "redacted outdir => diagnostic names --outdir DIR",
            "--outdir DIR" in shown and str(report) in shown,
            shown,
        )
        check("redacted outdir => nothing reduced", "overall:" not in shown, shown)

        rc, so, se = _cli("reduce", request, report, "--outdir", out)
        check("--outdir with redacted report => recorded", rc == 0 and "overall: recorded" in so, so + se)
        check(
            "reduce CLI counts decided and errored draws by corner and kind",
            so.splitlines() == [
                "tt_25c_3.30v ctrl: 6 decided, 0 errored",
                "tt_25c_3.30v mm: 8 decided, 1 errored",
                "tt_25c_3.30v nc: 6 decided, 0 errored",
                "ss_125c_2.97v ctrl: 6 decided, 0 errored",
                "ss_125c_2.97v mm: 9 decided, 0 errored",
                "ss_125c_2.97v nc: 6 decided, 0 errored",
                "overall: recorded",
            ],
            so,
        )

        report.write_text(json.dumps(rep))
        rc, so, se = _cli("reduce", request, report)
        check("string outdir without --outdir => recorded", rc == 0 and "overall: recorded" in so, so + se)

        absent = {k: v for k, v in rep.items() if k != "outdir"}
        for label, bad in (("redacted", redacted), ("absent", absent)):
            try:
                tc.reduce_report("sa-offset", req, bad)
            except ValueError as exc:
                check(f"{label} outdir => reduce_report names --outdir DIR", "--outdir DIR" in str(exc), str(exc))
            else:
                check(f"{label} outdir => reduce_report refuses", False, "accepted")
        res = tc.reduce_report("sa-offset", req, rep)
        check("reduce_report reads a string outdir", res["overall"] == "recorded", str(res["coverage_errors"]))


def test_worker_spiceinit():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td, n=1, n_control=0, n_nc=0)
        out = Path(td) / "out"
        rep = _stub(req, out)
        prefix = b"set num_threads=1\n"
        worker = {
            "threads_per_worker": 1,
            "ngspice_init": {
                "source": "thread_pin",
                "lines": ["set num_threads=1"],
                "sha256": "sha256:" + hashlib.sha256(prefix).hexdigest(),
            },
        }
        rep["environment"] = worker
        paths = [out / unit["id"] / ".spiceinit" for unit in rep["units"]]
        staged = paths[0].read_bytes()
        for path in paths:
            path.write_bytes(prefix + staged)

        def reduce():
            return tc.reduce_report("sa-offset", req, rep, outdir=out)

        check("worker pin plus staged init", reduce()["overall"] == "recorded")
        for name, data in (
            ("missing worker pin", staged),
            ("changed worker pin", b"set num_threads=2\n" + staged),
            ("changed staged init", prefix + staged.replace(b"wnflag=1", b"wnflag=0")),
        ):
            paths[0].write_bytes(data)
            result = reduce()
            draw = _level(result, 0, "mm", 0)["samples"][0]
            check(name, result["overall"] == "OPEN" and draw["outcome"] is None and ".spiceinit" in draw["error"])

        # A split batch can have both a lone worker and workers with a thread pin.
        paths[0].write_bytes(staged)
        ids = [unit["id"] for unit in rep["units"]]
        shards = [{"unit_ids": ids[:1], "ngspice_init": None}, {"unit_ids": ids[1:], **worker}]
        rep["environment"] = {"remote": {"split": True, "shards": shards}}
        check("init pinned by the worker of each unit", reduce()["overall"] == "recorded")
        paths[0].write_bytes(prefix + staged)
        check("prefix on serial unit", reduce()["overall"] == "OPEN")

        rep["environment"] = worker
        worker["ngspice_init"]["lines"] = ["set wnflag=0"]
        check("unrelated reported prefix", reduce()["overall"] == "OPEN")
        worker["ngspice_init"]["lines"] = ["set num_threads=1"]
        del req["x_gf180_sram_adapter"]["spiceinit_sha256"]
        result = reduce()
        check(
            "staged digest required",
            result["overall"] == "OPEN" and _level(result, 0, "mm", 0)["samples"][0]["outcome"] is None,
        )


def test_merge_refuses_other_provenance():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        res = tc.reduce_report("sa-offset", req, _stub(req, Path(td) / "out"), outdir=Path(td) / "out")
        for field, value in (
            ("base_seed", 2),
            ("n_mismatch", 2),
            ("staged_inputs", []),
            ("pdk", {"variant": "gf180mcuA", "version": None}),
        ):
            a, b = json.loads(json.dumps(res)), json.loads(json.dumps(res))
            a["corners"], b["corners"] = a["corners"][:1], b["corners"][1:]
            b["provenance"][field] = value
            try:
                tc.merge_reductions([a, b])
                check(f"merge refuses differing {field}", False, "accepted")
            except ValueError:
                pass


def test_merge_reductions():
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        res = tc.reduce_report("sa-offset", req, _stub(req, Path(td) / "out"), outdir=Path(td) / "out")
        a = json.loads(json.dumps(res))
        b = json.loads(json.dumps(res))
        b["corners"] = b["corners"][1:]
        a["corners"] = a["corners"][:1]
        merged = tc.merge_reductions([a, b])
        check(
            "merge corners",
            [c["corner_id"] for c in merged["corners"]] == ["tt_25c_3.30v", "ss_125c_2.97v"],
        )
        check("merge recorded", merged["overall"] == "recorded" and merged["members"] == 2)
        check("merge counts units", merged["expected_units"] == 2 * res["expected_units"])
        try:
            tc.merge_reductions([a, json.loads(json.dumps(res))])
            check("merge refuses a duplicate corner", False, "accepted")
        except ValueError:
            pass
        c = json.loads(json.dumps(res))
        c["levels"] = c["levels"][:-1]
        try:
            tc.merge_reductions([json.loads(json.dumps(res)), c])
            check("merge refuses differing levels", False, "accepted")
        except ValueError:
            pass
        d = json.loads(json.dumps(res))
        d["corners"] = d["corners"][1:]
        d["coverage_errors"] = ["missing units: [x]"]
        d["overall"] = "OPEN"
        merged = tc.merge_reductions([a, d])
        check(
            "merge keeps a member OPEN",
            merged["overall"] == "OPEN" and merged["coverage_errors"] == ["missing units: [x]"],
        )
        try:
            tc.merge_reductions([])
            check("merge refuses nothing", False, "accepted")
        except ValueError:
            pass


def test_merge_cli_combined_stream_order():
    """Summary, then coverage, then infrastructure, with both streams on one pipe."""
    with tempfile.TemporaryDirectory() as td:
        req = _build(td)
        res = tc.reduce_report("sa-offset", req, _stub(req, Path(td) / "out"), outdir=Path(td) / "out")
        res["coverage_errors"] = ["missing units: [x]"]
        res["infra_failures"] = [{"id": "u1", "reason": "engine timed out"}]
        res["overall"] = "OPEN"
        reduced = Path(td) / "reduced.json"
        reduced.write_text(json.dumps(res))
        env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}
        p = subprocess.run(
            [sys.executable, str(REPO / "sim/lib/threshold_campaign.py"), "merge", str(reduced)]
            + ["--json-out", str(Path(td) / "merged.json")],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        lines = p.stdout.splitlines()
        check("merge CLI exit OPEN", p.returncode == 1, p.stdout)
        check(
            "merge CLI combined order",
            [line.split()[0] for line in lines] == ["merged", "COVERAGE:", "OPEN:"],
            p.stdout,
        )


if __name__ == "__main__":
    raise SystemExit(run(globals()))
