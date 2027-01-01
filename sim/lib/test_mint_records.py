#!/usr/bin/env python3
"""sim/lib/test_mint_records.py -- offline contract tests for the Monte
Carlo record minter (#272, #452).

`mint_records.py` owns the Monte Carlo path (`mint_mc`) since the #452
consolidation; deterministic corner records are minted by
`sim/lib/mint_corner_records.py`'s single minter (whose own contract is
pinned by test_mint_corner_records.py). These tests pin, with stub
artifacts -- the same stub-report discipline test_deck_adapter.py
documents -- the MC contract. They are contract checks, **not** physical
evidence: nothing here ran ngspice.

Covered:
  * mc minting rebuilds the sample-set document from the reducer's
    measurements and renders the record from the `klt yield` report a stub
    `klt` emits (KLT/--klt injectable, so CI needs no real klt and no PDK:
    pdk_identity is stubbed too). It writes nothing under `mc/raw-logs/`,
    which git ignores: the record names the stored run's manifest instead;
  * the minter's measurement default is the adapter's key table: a grading
    without a `key` mints every claimed family's artifacts under its
    `deck_adapter.MC_KEYS` default (#710);
  * the artifacts land under the experiment path `deck_adapter.FAMILIES`
    declares for the family (#806);
  * the mc CLI offers exactly the claimed families at argparse (#446);
  * a failing `klt --version` or `git rev-parse` refuses before anything is
    written (#985);
  * a grading that lacks a declared draw or a seed is refused before anything
    is written, and so is a record ID that a stored run already uses.

Run: `python3 sim/lib/test_mint_records.py` (in `npm test`).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deck_adapter  # noqa: E402
import mint_corner_records as mcr  # noqa: E402
import mint_records  # noqa: E402
from checks import check, report  # noqa: E402

STUB_PDK = {
    "variant": "gf180mcuD", "version": "f6eeac7" + "0" * 33,
    "design_inc_rel": "libs.tech/ngspice/design.ngspice",
    "model_file_rel": "libs.tech/ngspice/sm141064.ngspice",
}


def canned_yield_json(*measurement_names: str) -> str:
    """The `klt yield` JSON the stub `klt` emits for the named measurements."""
    return json.dumps({
        "payload": {
            "status": "reported",
            "warnings": ["stub run-level warning"],
            "measurements": [{
                "name": name, "unit": "V",
                "yield": {"empirical": {"confidence_interval": {"low": 0.98}}},
                "capability": {"cpk": 4.0, "sigma_to_spec": 12.0},
                "distribution": {"mean": 0.25, "stddev": 0.02},
                "sample_size": {"verdict": "sufficient"},
                "negative_control": {"verdict": "detected"},
            } for name in measurement_names],
        }
    })


def stub_mc_request(tmp: Path, key: str | None = "stub_v",
                    family: str = "read-snm") -> tuple[Path, dict, str]:
    """A stub `mc-build` request and `mc-reduce` grading for one family.
    `key=None` leaves the grading without a `key` and names its samples by
    the adapter's own default for the family (`deck_adapter.MC_KEYS`) -- the
    shape that exercises the minter's default lookup."""
    cid = "tt_25c_3.30v"
    seed = mint_records.deck_adapter.mc.derive_seed(1, cid, "mm", 0)
    sample_key = key or deck_adapter.MC_KEYS[family]
    request = {
        "engine": "ngspice", "decks": [], "options": {},
        "x_gf180_sram_adapter": {
            "campaign": "monte-carlo", "family": family,
            "mode": deck_adapter.format_mode(*deck_adapter.mc_mode(family)),
            "key": deck_adapter.MC_KEYS[family],
            "testbench": f"{family}/testbench/tb.spice",
            "testbench_sha256": "a" * 64, "composed_deck_sha256": "b" * 64,
            "base_seed": 1, "corners": [cid],
            "n_mismatch": 2, "n_determinism_control": 1, "n_negative_control": 1,
            "nc_mismatch_scale": 20.0, "nc_vdd": None, "spiceinit_sha256": "c" * 64,
            "units": [],
        },
    }
    reduced = {
        "family": family, "mode": request["x_gf180_sram_adapter"]["mode"],
        **({"key": key} if key else {}),
        "expected_units": 4,
        "expected_deck_sha256": "b" * 64, "coverage_errors": [], "infra_failures": [],
        "batches": {
            cid: {
                "mm": {"seed_labels": ["s1", "s2"],
                       "samples": [(0, {sample_key: 0.25}, []), (1, {}, ["RESULT-ERROR: not bistable"])]},
                "ctrl": {"seed_labels": ["s3"],
                         "samples": [(0, {sample_key: 0.249999}, [])]},
                "nc": {"seed_labels": ["s4"],
                       "samples": [(0, {sample_key: -0.001}, [])]},
            },
        },
        "measurements": [{
            "name": sample_key + "@" + cid, "unit": "V",
            "samples": [0.25], "errored": 1,
            "limits": {"min": 0.0}, "source_corners": [cid],
            "negative_control": {"samples": [-0.001], "errored": 0,
                                 "description": "known-bad variant: sw_stat_mismatch=20"},
        }],
    }
    request_path = tmp / "mc-request.json"
    request_path.write_text(json.dumps(request))
    reduced_path = tmp / "mc-reduced.json"
    reduced_path.write_text(json.dumps(reduced))
    return request_path, reduced_path, seed


def install_stub_klt(tmp: Path, measurement_name: str = "stub_v@tt_25c_3.30v",
                     *, fail_format: str = "", json_output: str | None = None) -> Path:
    shim = tmp / "klt-shim"
    shim.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ]; then echo "klt-stub 0.0.0"; exit 0; fi\n'
        'case "$2" in ../samples/*.json) test -f "$2" || exit 2 ;; *) exit 2 ;; esac\n'
        f'if [ "$4" = "{fail_format}" ]; then echo "stub $4 failure" >&2; exit 1; fi\n'
        'if [ "$4" = "json" ]; then cat <<\'EOT\'\n'
        + (canned_yield_json(measurement_name) if json_output is None else json_output)
        + "\nEOT\nexit 0; fi\n"
        'echo "stub text report"; exit 0\n'
    )
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    return shim


def test_mc_mint(tmp: Path) -> None:
    family = "read-snm"
    rid = "20270101-000001-abc0001"
    tb = tmp / "repo3" / "sim" / family / "testbench" / deck_adapter.FAMILIES[family][1]
    tb.parent.mkdir(parents=True)
    tb.write_text("* stub\n")
    request_path, reduced_path, _seed = stub_mc_request(tmp)
    shim = install_stub_klt(tmp)
    os.environ["KLT"] = str(shim)
    saved = mint_records.pdk_identity
    mint_records.pdk_identity = lambda: dict(STUB_PDK)
    try:
        record = mint_records.mint_mc(
            family, request_path, reduced_path,
            supersedes="20260921-124232-cf5e975 (unpinned environment, #272 re-qualification)",
            record_id=rid, repo_root=tmp / "repo3",
            now=mint_records.datetime(2027, 1, 1, tzinfo=mint_records.timezone.utc),
            klt_bin=str(shim),
        )
    finally:
        mint_records.pdk_identity = saved
        os.environ.pop("KLT", None)

    mc = tmp / "repo3" / "sim" / family / "mc"
    sample_doc = json.loads((mc / "samples" / f"{rid}.json").read_text())
    check("sample doc keeps the reducer's measurements verbatim",
          sample_doc["measurements"] == json.loads(reduced_path.read_text())["measurements"])
    prov = sample_doc["provenance"]
    check("sample doc pins the PDK by identity",
          prov["pdk"]["variant"] == "gf180mcuD" and "f6eeac7" in prov["pdk"]["version"])
    check("sample doc discloses the pinned engine environment",
          "environment-pin-decision" in prov["engine_environment"])

    minted = sorted(str(p.relative_to(mc)) for p in mc.rglob("*") if p.is_file())
    check("the mint writes the sample set, both yield reports and the record, and no raw logs",
          minted == [f"records/{rid}.md", f"samples/{rid}.json",
                     f"yield-reports/{rid}.json", f"yield-reports/{rid}.txt"]
          and not (mc / "raw-logs").exists(), str(minted))

    text = record.read_text()
    check("record links nothing under the git-ignored raw-logs tree", "raw-logs" not in text)
    check("record names the stored run's manifest for the per-draw seeds and error reasons",
          f"`manifests/artifacts/{family}-mc-{rid}.manifest.json`" in text)
    targets = re.findall(r"\]\(([^)]+)\)", text)
    check("every link in the record resolves to a file the mint wrote",
          len(targets) == 3 and all((record.parent / target).is_file() for target in targets),
          str(targets))
    check("record carries the yield table row from the report",
          "| `tt_25c_3.30v` | 1 | 1 | 0.25 | 0.02 | 0.98 | 4 | 12 | sufficient | detected |" in text)
    check("record determinism-control row",
          "| `tt_25c_3.30v` | 1 | 0 | 0.249999 | PINNED |" in text)
    check("record Supersedes line verbatim",
          "- **Supersedes**: 20260921-124232-cf5e975 (unpinned environment, #272 re-qualification)" in text)
    check("record Reproduce is the deck-mode path, not the retired CLI",
          "deck_adapter.py mc-build read-snm" in text
          and "run_mc_campaign.py --experiment" not in text)
    # `klt sim` resolves each `decks[].deck` against the request file's own
    # directory and mc-build writes them as `units/<id>/...` under the stage
    # dir, so a request written beside the stage dir names decks that do not
    # exist: the submit refuses it before anything runs.
    staged = re.search(r"--stage-dir (\S+) --request-out (\S+)", text)
    check("record Reproduce writes the request inside its stage dir",
          staged is not None and staged.group(2).startswith(staged.group(1) + "/"),
          staged.group(0) if staged else "no --stage-dir/--request-out line")
    check("record Reproduce submits the request it wrote",
          staged is not None and f"klt sim --batch-set {staged.group(2)} " in text)
    check("record carries the negative-control description",
          "sw_stat_mismatch=20" in text)
    check("record embeds the yield text report verbatim",
          "stub text report" in text)
    check("no absolute host path in the record", str(tmp) not in text)


def test_mc_default_record_id(tmp: Path) -> None:
    tmp.mkdir()
    request, reduced, _ = stub_mc_request(tmp)
    shim = install_stub_klt(tmp)
    now = mint_records.datetime(2027, 1, 1, tzinfo=mint_records.timezone.utc)
    rid = "20270101-000000-aaaaaaa"
    # Count lookups from both the writer and the shared ID helper.
    with (
        patch.object(mcr, "git_short_sha", side_effect=["aaaaaaa", "bbbbbbb"]) as git_sha,
        patch.object(mint_records, "pdk_identity", return_value=STUB_PDK),
    ):
        record = mint_records.mint_mc("read-snm", request, reduced, supersedes="",
                                      repo_root=tmp, now=now, klt_bin=str(shim))

    check("default ID uses one Git lookup", git_sha.call_count == 1, str(git_sha.call_count))
    check("default ID uses the supplied UTC time and Git SHA", record.stem == rid, record.stem)
    mc = tmp / "sim" / "read-snm" / "mc"
    sample = json.loads((mc / "samples" / f"{record.stem}.json").read_text())["provenance"]
    check("sample records the default ID", sample["record_id"] == rid)
    check("sample records the ID's SHA", sample["git_sha"] == "aaaaaaa")
    text = record.read_text()
    check("Markdown records the default ID, SHA and UTC time",
          f"**Record ID**: `{rid}`" in text and "**git**: `aaaaaaa`" in text
          and "**Timestamp / author**: 2027-01-01T00:00:00Z /" in text)


def test_mc_determinism_control(tmp: Path) -> None:
    """The control tally and distinct-value list cover the successful control
    draws only; where the request declares no control draws, an absent or empty
    batch is zero draws. A null one refuses, as does a corner whose batches are
    not an object."""
    tmp.mkdir()
    family = "read-snm"
    cid = "tt_25c_3.30v"
    rid = "20270101-000001-abc0001"
    request, reduced, _ = stub_mc_request(tmp)
    shim = install_stub_klt(tmp)
    doc = json.loads(reduced.read_text())
    mixed = {"seed_labels": ["a", "b", "c", "d", "e"], "samples": [
        (0, {"stub_v": 0.3}, []), (1, {"stub_v": 0.2}, []), (2, {"stub_v": 0.3}, []),
        (3, {"stub_v": 0.9}, ["RESULT-ERROR: boom"]), (4, {}, [])]}
    with patch.object(mint_records, "pdk_identity", lambda: dict(STUB_PDK)):
        for case, ctrl, n_ok, n_errored, distinct, verdict in [
            ("mixed", mixed, 3, 2, [0.2, 0.3], "**NOT PINNED**"),
            ("empty", {"seed_labels": [], "samples": []}, 0, 0, [], "PINNED"),
            ("absent", None, 0, 0, [], "PINNED"),
        ]:
            batches = doc["batches"][cid]
            batches.pop("ctrl", None)
            if ctrl is not None:
                batches["ctrl"] = ctrl
            reduced.write_text(json.dumps(doc))
            declared = json.loads(request.read_text())
            declared["x_gf180_sram_adapter"]["n_determinism_control"] = n_ok + n_errored
            request.write_text(json.dumps(declared))
            repo = tmp / case
            record = mint_records.mint_mc(family, request, reduced, supersedes="",
                                          record_id=rid, repo_root=repo, klt_bin=str(shim))
            row = (f"| `{cid}` | {n_ok} | {n_errored} | "
                   f"{', '.join(map(repr, distinct))}")
            line = [ln for ln in record.read_text().splitlines() if ln.startswith(row)
                    and ln.endswith(f"| {verdict} |")]
            check(f"{case} control row", len(line) == 1, row)

        doc["batches"][cid]["ctrl"] = None
        reduced.write_text(json.dumps(doc))
        repo = tmp / "null"
        try:
            mint_records.mint_mc(family, request, reduced, supersedes="",
                                 record_id=rid, repo_root=repo, klt_bin=str(shim))
        except TypeError:
            check("null control batch refuses", True)
        else:
            check("null control batch refuses", False)
        leftovers = [p for p in repo.rglob("*") if p.is_file() or p.name == rid]
        check("null control batch publishes nothing", not leftovers, str(leftovers))

        for case, malformed in [("array", []), ("string", "malformed")]:
            doc["batches"][cid] = malformed
            reduced.write_text(json.dumps(doc))
            repo = tmp / case
            try:
                mint_records.mint_mc(family, request, reduced, supersedes="",
                                     record_id=rid, repo_root=repo, klt_bin=str(shim))
            except AttributeError:
                check(f"{case} corner batches refuse", True)
            else:
                check(f"{case} corner batches refuse", False)
            leftovers = [p for p in repo.rglob("*") if p.is_file() or p.name == rid]
            check(f"{case} corner batches publish nothing", not leftovers, str(leftovers))


def test_mc_incomplete_grading(tmp: Path) -> None:
    """A grading that lacks a declared draw, or a draw's seed, in any batch is
    refused before anything is written: the record would state the declared
    counts and point at a seed that is not there."""
    tmp.mkdir()
    repo = tmp / "repo"

    def refusal(family, request: dict, reduced: dict, shim: Path) -> str:
        """The refusal text, or "" when the grading minted. Each call starts
        from an empty tree, so one wrong mint cannot refuse the next."""
        shutil.rmtree(repo, ignore_errors=True)
        request_path, reduced_path = tmp / "request.json", tmp / "reduced.json"
        request_path.write_text(json.dumps(request))
        reduced_path.write_text(json.dumps(reduced))
        try:
            mint_records.mint_mc(family, request_path, reduced_path, supersedes="",
                                 record_id="20270101-000001-abc0001", repo_root=repo, klt_bin=str(shim))
        except SystemExit as exc:
            return str(exc)
        return ""

    with patch.object(mint_records, "pdk_identity", lambda: dict(STUB_PDK)):
        request_path, reduced_path, _seed = stub_mc_request(tmp)
        request, text = json.loads(request_path.read_text()), reduced_path.read_text()
        shim = install_stub_klt(tmp)
        cid = "tt_25c_3.30v"
        for kind in ("mm", "ctrl", "nc"):
            for case, edit in [
                ("first draw missing", lambda b: (b["samples"].pop(0), b["seed_labels"].pop(0))),
                ("last draw missing", lambda b: (b["samples"].pop(), b["seed_labels"].pop())),
                ("draw repeated", lambda b: (b["samples"].append(b["samples"][0]), b["seed_labels"].append("s"))),
                ("index shifted", lambda b: b["samples"][-1].__setitem__(0, 7)),
                ("seed missing", lambda b: b["seed_labels"].pop()),
                ("seed null", lambda b: b["seed_labels"].__setitem__(0, None)),
            ]:
                reduced = json.loads(text)
                edit(reduced["batches"][cid][kind])
                said = refusal("read-snm", request, reduced, shim)
                check(f"{kind} {case} is named", f"{cid} {kind}: " in said, said or "minted")
                check(f"{kind} {case} writes nothing", not repo.exists())
            reduced = json.loads(text)
            del reduced["batches"][cid][kind]
            said = refusal("read-snm", request, reduced, shim)
            check(f"{kind} batch missing is named", f"{cid} {kind}: 0 draw(s)" in said, said or "minted")
            check(f"{kind} batch missing writes nothing", not repo.exists())
        reduced = json.loads(text)
        del reduced["batches"][cid]
        said = refusal("read-snm", request, reduced, shim)
        check("corner missing is named", all(f"{cid} {k}: " in said for k in ("mm", "ctrl", "nc")), said or "minted")
        check("corner missing writes nothing", not repo.exists())

        # A draw missing from both the decks and the unit list: the reducer
        # has nothing to compare it with and grades the rest as `recorded`.
        family, key = "write-margin", deck_adapter.MC_KEYS["write-margin"]
        full = deck_adapter.build_mc_request(family, tmp / "stage", ["tt:25:3.30", "ss:125:3.63"],
                                             n=5, n_control=1, n_nc=1, seed=1, nc_mismatch_scale=20.0)
        shim = install_stub_klt(tmp, json_output=canned_yield_json(
            *(f"{key}@{c}" for c in full["x_gf180_sram_adapter"]["corners"])))
        for dropped in (deck_adapter.mc_unit_id(cid, "mm", 1), None):
            request = json.loads(json.dumps(full))
            meta = request["x_gf180_sram_adapter"]
            request["decks"] = [d for d in request["decks"] if d["id"] != dropped]
            meta["units"] = [u for u in meta["units"] if u["id"] != dropped]
            units = []
            for unit in meta["units"]:
                run_dir = tmp / "out" / unit["id"]
                run_dir.mkdir(parents=True, exist_ok=True)
                (run_dir / "stdout.bin").write_text(f"RESULT: {key} = 0.25\n")
                (run_dir / "stderr.bin").write_text("")
                units.append({"id": unit["id"], "status": "pass", "exit_code": 0, "timed_out": False,
                              "stdout": f"{unit['id']}/stdout.bin", "stderr": f"{unit['id']}/stderr.bin",
                              "missing_outputs": [], "deck_sha256": meta["composed_deck_sha256"]})
            reduced = deck_adapter.reduce_mc_report(
                family, request, {"mode": "decks", "status": "pass", "units": units}, outdir=tmp / "out")
            check(f"reduction without {dropped} is recorded", reduced["overall"] == "recorded",
                  str(reduced["coverage_errors"] + reduced["infra_failures"]))
            said = refusal(family, request, reduced, shim)
            if dropped:
                check("draw missing from the request's units is named",
                      f"{cid} mm: 4 draw(s) where the request declares 5 (missing sample indices: [1])" in said,
                      said or "minted")
                check("draw missing from the request's units writes nothing", not repo.exists())
            else:
                check("the same campaign with every draw mints", said == "" and repo.exists(), said)


def test_mc_yield_failures(tmp: Path) -> None:
    """A failed yield command or incomplete JSON must leave the ID available."""
    tmp.mkdir()
    request, reduced, _ = stub_mc_request(tmp)
    family = "read-snm"
    rid = "20270101-000001-abc0001"
    saved = mint_records.pdk_identity
    mint_records.pdk_identity = lambda: dict(STUB_PDK)
    try:
        for case, fail_format, report, expected_error in [
            ("json-exit", "json", None, "stub json failure"),
            ("text-exit", "text", None, "stub text failure"),
            ("malformed", "", "{", "JSON"),
            ("wrong-corner", "", canned_yield_json("stub_v@ff_25c_3.30v"), "stub_v@tt_25c_3.30v"),
        ]:
            repo = tmp / case
            shim = install_stub_klt(tmp, fail_format=fail_format, json_output=report)
            try:
                mint_records.mint_mc(family, request, reduced, supersedes="", record_id=rid,
                                     repo_root=repo, klt_bin=str(shim))
            except SystemExit as exc:
                check(f"{case} explains the failure", expected_error in str(exc), str(exc))
            else:
                check(f"{case} exits nonzero", False)
            mc = repo / "sim" / family / "mc"
            leftovers = [p for p in mc.rglob("*") if p.is_file() or p.name == rid]
            check(f"{case} leaves no files or ID reservation", not leftovers, str(leftovers))
    finally:
        mint_records.pdk_identity = saved


def test_mc_identity_failures(tmp: Path) -> None:
    """A failing `klt --version` or `git rev-parse` stops the mint before it
    writes anything, rather than recording a placeholder (#985)."""
    tmp.mkdir()
    request, reduced, _ = stub_mc_request(tmp)
    good_klt = install_stub_klt(tmp)
    bad_klt = tmp / "klt-broken"
    bad_klt.write_text("#!/bin/sh\necho stub version failure >&2\nexit 3\n")
    bad_klt.chmod(0o755)
    with patch.object(mint_records, "pdk_identity", lambda: dict(STUB_PDK)):
        for case, klt, env, expected_error in [
            ("klt-version", bad_klt, {}, "stub version failure"),
            ("git-sha", good_klt, {"GIT_DIR": str(tmp / "no-git")}, "not a git repository"),
        ]:
            repo = tmp / case
            try:
                with patch.dict(os.environ, env):
                    mint_records.mint_mc("read-snm", request, reduced, supersedes="",
                                         record_id="20270101-000001-abc0001",
                                         repo_root=repo, klt_bin=str(klt))
            except SystemExit as exc:
                check(f"{case} failure is named", expected_error in str(exc), str(exc))
            else:
                check(f"{case} failure refuses", False, "minted")
            check(f"{case} failure writes nothing", not repo.exists())


def test_mc_default_key(tmp: Path) -> None:
    """The minter's measurement default is the adapter's key table
    (deck_adapter.MC_KEYS), never a mode lookup (#710): a grading that
    carries no `key` mints every artifact of every claimed family under
    that family's adapter default -- the sample-set provenance and the
    record's yield and determinism-control rows."""
    saved = mint_records.pdk_identity
    mint_records.pdk_identity = lambda: dict(STUB_PDK)
    try:
        for family in sorted(mint_records.MC_CLAIMS):
            home = tmp / f"dk-{family}"
            home.mkdir(parents=True)
            cid = "tt_25c_3.30v"
            default_key = deck_adapter.MC_KEYS[family]
            request_path, reduced_path, _seed = stub_mc_request(home, key=None, family=family)
            check(f"{family} stub grading carries no key", "key" not in json.loads(reduced_path.read_text()))
            shim = install_stub_klt(home, f"{default_key}@{cid}")
            record = mint_records.mint_mc(
                family, request_path, reduced_path, supersedes="", record_id="20270101-000001-abc0001",
                repo_root=home / "repo",
                now=mint_records.datetime(2027, 1, 1, tzinfo=mint_records.timezone.utc),
                klt_bin=str(shim),
            )
            mc = home / "repo" / "sim" / family / "mc"
            rid = "20270101-000001-abc0001"
            prov = json.loads((mc / "samples" / f"{rid}.json").read_text())["provenance"]
            check(f"{family} sample doc provenance key is the adapter default", prov["key"] == default_key,
                  prov["key"])
            text = record.read_text()
            check(f"{family} record yield row is keyed by the adapter default",
                  f"| `{cid}` | 1 | 1 | 0.25 | 0.02 | 0.98 | 4 | 12 | sufficient | detected |"
                  in text)
            # The stub grading names its draws by the default key alone, so a
            # tally under any other key would count every draw as errored.
            check(f"{family} record control row tallies draws under the adapter default",
                  f"| `{cid}` | 1 | 0 | 0.249999 | PINNED |" in text)
    finally:
        mint_records.pdk_identity = saved


def test_mc_output_dir_follows_adapter(tmp: Path) -> None:
    """The minter places every artifact under the experiment path
    `deck_adapter.FAMILIES` declares for the family (#806) -- the table
    `mc-build` stages the testbench from, never a second copy of the
    directory name. A moved directory moves the artifacts with it; the
    record keeps the bare experiment name, and its Reproduce block's
    `mc-build` command and its manifest name keep the family key."""
    family = "read-snm"
    cid = "tt_25c_3.30v"
    moved = "sim/moved-snm"
    repo = tmp / "repo"
    repo.mkdir(parents=True)
    saved_families = deck_adapter.FAMILIES[family]
    saved_pdk = mint_records.pdk_identity
    deck_adapter.FAMILIES[family] = (moved, *saved_families[1:])
    mint_records.pdk_identity = lambda: dict(STUB_PDK)
    try:
        request_path, reduced_path, _seed = stub_mc_request(tmp, family=family)
        shim = install_stub_klt(tmp, f"stub_v@{cid}")
        rid = "20270101-000001-abc0001"
        record = mint_records.mint_mc(
            family, request_path, reduced_path, supersedes="", record_id=rid,
            repo_root=repo, now=mint_records.datetime(2027, 1, 1, tzinfo=mint_records.timezone.utc),
            klt_bin=str(shim),
        )
        mc = repo / moved / "mc"
        check("record lands under the adapter's experiment path",
              record == mc / "records" / f"{rid}.md", str(record))
        check("sample doc lands under the adapter's experiment path",
              (mc / "samples" / f"{rid}.json").is_file())
        check("yield reports land under the adapter's experiment path",
              all((mc / "yield-reports" / f"{rid}.{ext}").is_file() for ext in ("json", "txt")))
        check("nothing is minted under the family key", not (repo / "sim" / family).exists())
        text = record.read_text()
        check("manifest name keeps the family key",
              f"`manifests/artifacts/{family}-mc-{rid}.manifest.json`" in text)
        check("Reproduce mc-build names the family key",
              f"deck_adapter.py mc-build {family} \\" in text)
        check("deterministic-records link names the bare experiment name",
              "`sim/moved-snm/records/`" in text)
    finally:
        deck_adapter.FAMILIES[family] = saved_families
        mint_records.pdk_identity = saved_pdk


def test_infra_accounted() -> None:
    """Infra failures mint only when every one is a counted negative-control
    errored draw; any mm/ctrl failure or unaccounted nc failure aborts."""
    for family, corner, side in [
        ("read-snm", "ff:25:3.30", "R"),
        ("write-margin", "tt:25:3", None),
        ("read-snm", "tt:25.5:3.30", "R"),
    ]:
        units = deck_adapter.mc_plan(family, [corner], n=1, n_control=1, n_nc=2, seed=1)
        request = {"x_gf180_sram_adapter": {"units": units}}
        cid = units[0]["corner_id"]
        errored = (0, {}, ["timed out"])
        batches = {
            cid: {
                "mm": {"samples": [errored]},
                "ctrl": {"samples": [errored]},
                "nc": {"samples": [errored, (1, {"k": -0.5}, [])]},
            }
        }
        accounted = [
            {"id": deck_adapter.mc_unit_id(cid, "nc", 0, side), "reason": "timed out"}
        ]
        out = mint_records._check_infra_accounted(
            request, {"batches": batches, "infra_failures": accounted}
        )
        check(f"{cid} counted nc failure classifies", out == accounted)

        # The other unit shape refers to the same errored draw but belongs
        # to a different manifest (paired SNM versus direct write margin).
        other_side = "R" if side is None else None
        for name, kind, index, unit_side in [
            ("nc draw without errors", "nc", 1, side),
            ("mm failure", "mm", 0, side),
            ("ctrl failure", "ctrl", 0, side),
            ("id absent from manifest", "nc", 0, other_side),
        ]:
            uid = deck_adapter.mc_unit_id(cid, kind, index, unit_side)
            infra = accounted + [{"id": uid, "reason": "timed out"}]
            try:
                mint_records._check_infra_accounted(
                    request, {"batches": batches, "infra_failures": infra}
                )
            except SystemExit as exc:
                check(
                    f"{cid} {name} names rejected id", repr(uid) in str(exc), str(exc)
                )
            else:
                check(f"{cid} {name} aborts", False)


def test_mc_reused_id_preserves_evidence(tmp: Path) -> None:
    """#528: a retry under an already-used record ID is refused before any
    artifact is opened for writing, so every byte of the first mint survives.
    A partial set from an earlier run also occupies the ID; a fresh ID works."""
    family = "read-snm"
    repo = tmp / "repo"
    tb = repo / "sim" / family / "testbench" / deck_adapter.FAMILIES[family][1]
    tb.parent.mkdir(parents=True)
    tb.write_text("* stub\n")
    request_path, reduced_path, _seed = stub_mc_request(tmp)
    shim = install_stub_klt(tmp)
    saved = mint_records.pdk_identity
    mint_records.pdk_identity = lambda: dict(STUB_PDK)
    now = mint_records.datetime(2027, 1, 1, tzinfo=mint_records.timezone.utc)

    def mint(rid: str):
        return mint_records.mint_mc(family, request_path, reduced_path, supersedes="",
                                    record_id=rid, repo_root=repo, now=now,
                                    klt_bin=str(shim))

    def snapshot() -> dict:
        return {str(p.relative_to(repo)): p.read_bytes()
                for p in sorted(repo.rglob("*")) if p.is_file()
                and "testbench" not in p.parts}

    try:
        mint("20270101-000001-abc0001")
        before = snapshot()
        check("first mint wrote artifacts", len(before) == 4, str(sorted(before)))

        # Same request shape, different measurement (0.25 -> 0.50).
        red = json.loads(reduced_path.read_text())
        for batches in red["batches"].values():
            batches["mm"]["samples"][0] = [0, {"stub_v": 0.50}, []]
        red["measurements"][0]["samples"] = [0.50]
        reduced_path.write_text(json.dumps(red))
        refused = False
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                mint("20270101-000001-abc0001")
        except SystemExit as exc:
            refused = "already exists" in str(exc)
        check("reused ID is refused", refused)
        check("reused ID leaves every byte of the first mint intact",
              snapshot() == before)

        # Each artifact alone occupies its ID: so does either file of a run
        # already stored under it, and even an empty raw-log directory of the
        # kind campaigns up to 2026-12-22 wrote.
        mc = repo / "sim" / family / "mc"
        stored = repo / "manifests" / "artifacts"
        stored.mkdir(parents=True)
        cases = (
            (mc / "samples", "", ".json"),
            (mc / "yield-reports", "", ".json"),
            (mc / "yield-reports", "", ".txt"),
            (mc / "records", "", ".md"),
            (mc / "raw-logs", "", ""),
            (stored, f"{family}-mc-", ".manifest.json"),
            (stored, f"{family}-mc-", ".summary.md"),
        )
        for second, (directory, prefix, suffix) in enumerate(cases, start=2):
            rid = f"20270101-0000{second:02d}-abc0001"
            partial = directory / f"{prefix}{rid}{suffix}"
            if suffix:
                partial.write_bytes(b"existing evidence\n")
            else:
                partial.mkdir(parents=True)
            before = snapshot()
            with patch.object(mint_records, "run_klt_yield", wraps=mint_records.run_klt_yield) as probe:
                try:
                    mint(rid)
                except SystemExit as exc:
                    check(f"collision names {partial.name} in {directory.name}",
                          f"record already exists: {partial} --" in str(exc), str(exc))
                else:
                    check(f"collision in {directory.name} refuses {rid}", False)
                probe.assert_not_called()
            check(f"collision preserves {directory.name}/{partial.name}",
                  partial.exists() and snapshot() == before)

        mint("20270101-000020-abc0001")
        check("fresh ID still succeeds",
              (mc / "records" / "20270101-000020-abc0001.md").exists())

        # Another writer takes the ID after this mint's collision check: the
        # samples file is created exclusively, so the mint stops there and
        # the other writer's bytes stand.
        rid = "20270101-000021-abc0001"
        taken = mc / "samples" / f"{rid}.json"
        render = mint_records.render_mc_record

        def render_while_another_writer_lands(*args, **kwargs):
            taken.write_bytes(b"another writer's evidence\n")
            return render(*args, **kwargs)

        before = snapshot()
        with patch.object(mint_records, "render_mc_record", render_while_another_writer_lands):
            try:
                mint(rid)
            except SystemExit as exc:
                check("lost race names the samples file",
                      f"record already exists: {taken} --" in str(exc), str(exc))
            else:
                check("lost race refuses", False, "minted")
        check("lost race leaves the other writer's file and adds nothing else",
              snapshot() == {**before, str(taken.relative_to(repo)): b"another writer's evidence\n"})
    finally:
        mint_records.pdk_identity = saved


def test_mc_cli_claim_gating() -> None:
    """Every MC_CLAIMS family resolves in MC_KEYS, the mc CLI offers
    exactly the claimed families at argparse, and an unclaimed family is
    refused with a readable 'invalid choice' -- never a bare KeyError
    inside mint_mc (#446)."""
    for family in mint_records.MC_CLAIMS:
        check(f"mc claimed family {family} resolves in MC_KEYS",
              family in deck_adapter.MC_KEYS)
    for family in sorted(deck_adapter.MC_KEYS):
        if family in mint_records.MC_CLAIMS:
            continue
        err = io.StringIO()
        refused = False
        try:
            with contextlib.redirect_stderr(err):
                mint_records.main(["mc", family, "--request", "nonexistent.json",
                                   "--reduced", "nonexistent.json"])
        except SystemExit:
            refused = "invalid choice" in err.getvalue()
        except Exception:
            refused = False
        check(f"mc CLI refuses unclaimed family {family} before mint_mc",
              refused)
    for family in sorted(mint_records.MC_CLAIMS):
        offered = False
        try:
            mint_records.main(["mc", family, "--request", "nonexistent.json",
                               "--reduced", "nonexistent.json"])
        except SystemExit:
            offered = False
        except Exception:
            offered = True
        check(f"mc CLI still offers claimed family {family}", offered)


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        test_mc_mint(tmp / "t3")
        test_mc_default_record_id(tmp / "default-id")
        test_mc_determinism_control(tmp / "det")
        test_mc_default_key(tmp / "t5")
        test_mc_reused_id_preserves_evidence(tmp / "t4")
        test_mc_output_dir_follows_adapter(tmp / "t6")
        test_mc_incomplete_grading(tmp / "incomplete")
        test_mc_yield_failures(tmp / "yield-failures")
        test_mc_identity_failures(tmp / "identity-failures")
        test_infra_accounted()
        test_mc_cli_claim_gating()
    return report(globals())


if __name__ == "__main__":
    raise SystemExit(main())
