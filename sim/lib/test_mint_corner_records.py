#!/usr/bin/env python3
"""Offline contract tests for sim/lib/mint_corner_records.py (#437, #452).

No ngspice, no PDK, no fleet. The graded reports below are hand-built STUBS
fed through the real `deck_adapter.py reduce` grading; nothing here is
physical evidence and no stub value may be quoted as a measurement. What is
under test is the minting CONTRACT: record format (including the PDK/Run
lines folded in from the retired mint_records.py corner path at the #452
consolidation), append-only refusals, fail-closed coverage rules, PDK
identity resolution fail-closed on a drifted tree (#454), git and klt
identity lookups that refuse rather than return a placeholder (#985), canonical
Claim ownership (FAMILY_CLAIMS) built from the signoff selector's own
fragments so the reader always finds what the writer minted (#831),
SNM-family support, report-declared
stream-path resolution (#444), newline-preserving composition of the
snapshot from the validated source bytes (#682), and that
`compare_corner_records.py` consumes the minted output unchanged.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deck_adapter as da  # noqa: E402
import mint_corner_records as mcr  # noqa: E402
import render_signoff_table as signoff  # noqa: E402
from checks import check, run  # noqa: E402

REPO = da.REPO_ROOT


SCH_KEY = "pex-write-margin-schematic"
EXT_KEY = "pex-write-margin-extracted"

STUB_PDK = {
    "variant": "gf180mcuD", "version": "f6eeac7" + "0" * 33,
    "design_inc_rel": "libs.tech/ngspice/design.ngspice",
    "model_file_rel": "libs.tech/ngspice/sm141064.ngspice",
}


def stub_pdk():
    saved = mcr.pdk_identity
    mcr.pdk_identity = lambda: dict(STUB_PDK)
    return saved


def restore_pdk(saved):
    mcr.pdk_identity = saved


def _graded(family, request, values, *, drop=(), open_corners=(), stream_decl="declared"):
    """Stub deck report -> real reduce grading. NOT a measurement.

    `values` maps corner id -> the write_trip_voltage_v stub; corners in
    `drop` are missing from the report entirely (a coverage error); corners
    in `open_corners` produce no RESULT line (grade OPEN). SNM families get
    no stdout RESULT stub -- their measurement comes from the extractor the
    reducer runs over each unit's own sweep data file, stubbed here with a
    six-point falling line (a deterministic, non-physical curve).
    `stream_decl` picks the unit stream layout (#444): "declared" (default)
    declares `<cid>/stdout.bin`-shaped paths, "units" declares a non-default
    `units/<cid>/out.bin` layout, "omitted" writes the default layout with
    no `stdout`/`stderr` fields (exercising the fallback). The returned
    dict carries `_stub_report_outdir` (the unit dir to pass as `unit_dir`)
    and `_stub_report` (the report to pass as `report`) -- which no real
    reduce output ever has."""
    ids = [c for c in request["x_gf180_sram_adapter"]["corners"] if c not in drop]
    kind, datafile, _label = da.FAMILIES[family][2]
    outdir = Path(tempfile.mkdtemp(prefix="mint-units-"))
    units = []
    for cid in ids:
        if stream_decl == "units":
            stdout_rel, stderr_rel = f"units/{cid}/out.bin", f"units/{cid}/err.bin"
        else:
            stdout_rel, stderr_rel = f"{cid}/stdout.bin", f"{cid}/stderr.bin"
        if kind == "snm" or cid in open_corners:
            text = ""
        else:
            text = f"RESULT: write_trip_voltage_v = {values[cid]}\nRESULT: write_vdd_v = 3.3\n"
        (outdir / stdout_rel).parent.mkdir(parents=True, exist_ok=True)
        (outdir / stdout_rel).write_bytes(text.encode())
        (outdir / stderr_rel).write_bytes(b"")
        if kind == "snm" and cid not in open_corners:
            (outdir / cid / datafile).write_text(
                "\n".join(f"{i * 0.1:.1f} {1.0 - i * 0.1:.1f}" for i in range(6)) + "\n"
            )
        unit = {"id": cid, "status": "pass", "exit_code": 0, "timed_out": False,
                "missing_outputs": [],
                "deck_sha256": request["x_gf180_sram_adapter"]["composed_deck_sha256"]}
        if stream_decl != "omitted":
            unit["stdout"], unit["stderr"] = stdout_rel, stderr_rel
        units.append(unit)
    report = {"mode": "decks", "status": "pass", "unit_count": len(units), "units": units,
              "outdir": str(outdir),
              "environment": {"engine_version": "47",
                              "remote": {"job_id": "klt-sim-stub", "ami_id": "ami-stub",
                                         "provider": "aws-batch-fleet", "region": "us-east-1"}}}
    exp_ids, exp_sha = da.expected_from_request(family, request)
    reduced = da.reduce_report(family, report, outdir=outdir,
                               expected_ids=exp_ids, expected_deck_sha256=exp_sha)
    reduced["_stub_report_outdir"] = str(outdir)
    reduced["_stub_report"] = report
    return reduced


def _seed_exp_dir(td, family):
    """A minimal experiment dir carrying the family's real testbench."""
    exp_dir, tb, _mode, _staged = da.FAMILIES[family]
    (Path(td) / "testbench").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / exp_dir / "testbench" / tb, Path(td) / "testbench" / tb)


def _tb_bytes(family):
    exp_dir, tb, _m, _s = da.FAMILIES[family]
    return (REPO / exp_dir / "testbench" / tb).read_bytes()


def _tb_composed(family):
    return da.compose_deck(_tb_bytes(family).decode("utf-8")).encode("utf-8")


def _eol_repo_root(root, family, eol):
    """A scratch repo root whose family testbench carries `eol` line endings.

    Every other byte is the committed testbench's, and the family's staged
    DUT input is copied unchanged so the real adapter's staging check
    resolves. `da.build_request(..., repo_root=...)` reads the testbench as
    bytes and decodes without newline translation, so a request built from
    this root pins a composed-deck sha256 over the `eol` bytes verbatim --
    a CRLF source hashes differently from the committed LF one.
    """
    exp_dir, tb, _mode, staged_files = da.FAMILIES[family]
    root = Path(root)
    (root / exp_dir / "testbench").mkdir(parents=True)
    lf = _tb_bytes(family).replace(b"\r\n", b"\n")
    (root / exp_dir / "testbench" / tb).write_bytes(lf.replace(b"\n", eol))
    for rel in staged_files:
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, dest)
    return root


def _root_composed(root, family):
    """The composed deck bytes the adapter hashes for a scratch repo root."""
    exp_dir, tb, _m, _s = da.FAMILIES[family]
    tb_bytes = (Path(root) / exp_dir / "testbench" / tb).read_bytes()
    return da.compose_deck(tb_bytes.decode("utf-8")).encode("utf-8")


def test_mint_recorded():
    """A fully-recorded full-grid grading mints the launcher-format record,
    PDK and Run lines included (#452 folded them into the single template)."""
    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            req = da.build_request(SCH_KEY, ud)
            values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
            reduced = _graded(SCH_KEY, req, values)
            exp = Path(td)
            _seed_exp_dir(td, SCH_KEY)
            rid = "20261117-120000-deadbee"
            md = mcr.mint_record(SCH_KEY, reduced, req, report=reduced["_stub_report"],
                                 unit_dir=Path(reduced["_stub_report_outdir"]),
                                 exp_dir=exp, record_id=rid, claim="test claim",
                                 timestamp="2026-11-17T12:00:00Z")
            text = md.read_text()
            for needle in (
                f"# Record {rid}",
                f"- **Record ID**: {rid}",
                "- **Claim**: test claim",
                f"- **PDK**: `{STUB_PDK['variant']}`, open_pdks `{STUB_PDK['version']}` "
                "(issue #173 pin, `sim/lib/pdk_pin.txt`)",
                "- **Run**: `klt sim` deck mode on the batch fleet (#230 cutover path), "
                "job `klt-sim-stub` (ngspice 47, `ami-stub`); pinned run-directory "
                "`.spiceinit` staged per unit (issue #338, sha256 "
                f"`{req['x_gf180_sram_adapter']['spiceinit_sha256']}`; "
                "spec/environment-pin-decision.md)",
                "- **Timestamp / author**: 2026-11-17T12:00:00Z, agent-builder",
                "- **Supersedes**: (none -- first record for this claim)",
                "  - **Overall: recorded**",
                "- **Netlist provenance**: schematic (`testbench/tb_write_margin_schematic.spice`, "
                "DUT per `sim/pex/access-time/dut/bitcell_6t_subckt.spice` at ",
                f"  - Netlist snapshot: `netlist-snapshots/{rid}.spice`",
                f"  - Raw logs: `corners/{rid}/`",
            ):
                check(f"record contains {needle[:60]}", needle in text, f"missing from:\n{text[:1100]}")
            # every corner row carries the launcher's grep|tr RESULT-joined shape
            row = [ln for ln in text.splitlines() if ln.startswith("  - **tt_25c_3.30v**:")]
            check("recorded row shape",
                  row and row[0] == "  - **tt_25c_3.30v**: RESULT: write_trip_voltage_v = 1.0;RESULT: write_vdd_v = 3.3;",
                  str(row))
            check("27 corner rows",
                  sum(1 for ln in text.splitlines()
                      if ln.startswith("  - **") and "Overall" not in ln) == 27)
            # corner log: raw streams + launcher trailer
            log = (exp / "corners" / rid / "tt_25c_3.30v.log").read_text()
            check("log has RESULT", "RESULT: write_trip_voltage_v = 1.0" in log, log[-200:])
            check("log trailer corner",
                  "=== corner: tt_25c_3.30v (process=tt temp=25C vdd=3.30V) ===" in log, log[-200:])
            check("log trailer exit", "=== ngspice exit status: 0 ===" in log, log[-200:])
            # snapshot is the composed deck -- the bytes that actually ran,
            # @@REPO_ROOT@@ rewritten -- not the raw testbench bytes
            snap = (exp / "netlist-snapshots" / f"{rid}.spice").read_bytes()
            check("snapshot is the composed deck bytes", snap == _tb_composed(SCH_KEY),
                  "snapshot != composed deck")
            check("snapshot is sha-pinned to the request",
                  da._sha256(snap) == req["x_gf180_sram_adapter"]["composed_deck_sha256"])
            # parseable by the shared record parser (render_signoff_table)
            parsed = signoff.parse_record(md)
            check("parse_record sees 27 corners", len(parsed) == 27, str(len(parsed)))
            check("parse_record value",
                  parsed["tt_25c_3.30v"]["write_trip_voltage_v"] == 1.0, str(parsed.get("tt_25c_3.30v")))
    finally:
        restore_pdk(saved)


def test_mint_corner_logs_to_store():
    """`corner_logs_to` (issue #262): the per-corner logs -- raw run output
    CI refuses as a new commit -- land under the store staging tree with the
    same bytes, the experiment dir gets no corners/, and the record differs
    from a default mint in its one Raw logs line only: the same grading, so
    the rollup is not weakened."""
    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            req = da.build_request(SCH_KEY, ud)
            values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
            reduced = _graded(SCH_KEY, req, values)
            rid = "20261117-120000-deadbee"

            def mint(exp_sub, **kw):
                exp = Path(td) / exp_sub
                _seed_exp_dir(str(exp), SCH_KEY)
                return exp, mcr.mint_record(
                    SCH_KEY, reduced, req, report=reduced["_stub_report"],
                    unit_dir=Path(reduced["_stub_report_outdir"]),
                    exp_dir=exp, record_id=rid, claim="test claim",
                    timestamp="2026-11-17T12:00:00Z", **kw)

            exp_a, md_a = mint("a")
            exp_b, md_b = mint("b", corner_logs_to=Path(td) / "store")
            logs_a = sorted(p.name for p in (exp_a / "corners" / rid).iterdir())
            logs_b = sorted(p.name for p in (Path(td) / "store" / "corners").iterdir())
            check("same 27 corner logs", logs_a == logs_b and len(logs_a) == 27, f"{logs_a} vs {logs_b}")
            for name in logs_a:
                check(f"log bytes unchanged: {name}",
                      (exp_a / "corners" / rid / name).read_bytes()
                      == (Path(td) / "store" / "corners" / name).read_bytes())
            check("experiment dir gets no corners/",
                  not (exp_b / "corners").exists(), str(sorted(p.name for p in exp_b.iterdir())))
            a = md_a.read_text().splitlines()
            b = md_b.read_text().splitlines()
            diff = [(x, y) for x, y in zip(a, b) if x != y]
            check("records differ in length by nothing", len(a) == len(b), f"{len(a)} vs {len(b)}")
            check("records differ in the Raw logs line only", len(diff) == 1, str(diff))
            check("Raw logs line names the stored manifest",
                  len(diff) == 1 and diff[0][1] == (
                      "  - Raw logs: stored in the fleet artifact store, not committed (issue #262) -- "
                      f"`manifests/artifacts/{SCH_KEY}-{rid}.manifest.json`, names "
                      f"`{SCH_KEY}/{rid}/corners/<corner-id>.log` (manifests/README.md)"),
                  str(diff))
            # the seam with the store step: the key the record names is the
            # one store_artifacts.store() writes for this staging tree
            sys.path.insert(0, str(REPO / "scripts"))
            import store_artifacts
            root = Path(td) / "store"
            keys = {f"{SCH_KEY}/{rid}/{f.relative_to(root).as_posix()}"
                    for f in store_artifacts.stage_files(root)}
            template = diff[0][1].split("names `")[1].split("`")[0]
            named = {template.replace("<corner-id>", name[:-len(".log")]) for name in logs_a}
            check("record names the keys the store writes", named == keys, f"{sorted(named)[:2]} vs {sorted(keys)[:2]}")
            sys.path.insert(0, str(REPO / "scripts" / "ci"))
            import check_evidence_format as cef
            check("rollup parses the stored record the same",
                  signoff.parse_record(md_a) == signoff.parse_record(md_b))
            written = [p.relative_to(Path(td)).as_posix() for p in exp_b.rglob("*") if p.is_file()]
            check("nothing minted into the experiment dir is raw run output",
                  [p for p in written if cef.raw_run_output_kind("sim/x/" + p)] == [], str(written))
            # append-only covers the redirected tree too
            try:
                mint("c", corner_logs_to=Path(td) / "store")
                check("second mint into the same store tree refused", False, "minted")
            except ValueError as exc:
                check("second mint into the same store tree refused", "already exists" in str(exc), str(exc))
    finally:
        restore_pdk(saved)


def test_mint_refusals():
    """Every fail-closed rule refuses with an error, writing nothing."""
    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            req = da.build_request(SCH_KEY, ud)
            values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
            good = _graded(SCH_KEY, req, values)
            exp = Path(td) / "seeded"
            _seed_exp_dir(exp, SCH_KEY)
            rid = "20261117-120000-deadbee"

            def mint(**kw):
                args = dict(family=SCH_KEY, request=req, report=good["_stub_report"],
                            exp_dir=exp, record_id=rid, claim="c")
                args.update(kw)
                return mcr.mint_record(**args)

            # bounded request (a parity run) never mints
            with tempfile.TemporaryDirectory() as ud2:
                bounded = da.build_request(SCH_KEY, ud2, corner_specs=["tt:25:3.30"])
                try:
                    mint(request=bounded, reduced={}, unit_dir=Path("/x"))
                    check("bounded refused", False, "minted from a bounded request")
                except ValueError as ve:
                    check("bounded refused", "full-grid" in str(ve), str(ve))
            # coverage errors
            broken = _graded(SCH_KEY, req, values, drop=("tt_25c_3.30v",))
            try:
                mint(reduced=broken, unit_dir=Path("/x"))
                check("coverage errors refused", False)
            except ValueError as ve:
                check("coverage errors refused", "coverage errors" in str(ve), str(ve))
            # a grading that is not the full grid: real bounded gradings carry a
            # subset `expected` (reduce --request pins coverage to the corners
            # the request asked for), and a subset never mints a record that
            # claims the full ratified matrix
            one_corner = dict(good, expected=good["expected"][:1])
            try:
                mint(reduced=one_corner, unit_dir=Path("/x"))
                check("partial grid refused", False)
            except ValueError as ve:
                check("partial grid refused", "full ratified corner grid" in str(ve), str(ve))
            # A complete expected grid still requires one graded row per ID, in order.
            rows = good["corners"]
            for case, malformed in (
                ("missing graded row", rows[:-1]),
                ("duplicate graded ID", [rows[1], *rows[1:]]),
                ("reordered graded rows", list(reversed(rows))),
            ):
                try:
                    mint(reduced=dict(good, corners=malformed), unit_dir=Path(good["_stub_report_outdir"]))
                    check(f"{case} refused", False, "minted")
                except ValueError as ve:
                    check(f"{case} refused", "graded entry" in str(ve), str(ve))
            # a grading that does not pin this request's composed deck sha256
            # (the check the retired mint_records.py corner path contributed
            # at the #452 consolidation)
            drift = dict(good, expected_deck_sha256="0" * 64)
            try:
                mint(reduced=drift, unit_dir=Path("/x"))
                check("deck-sha drift refused", False)
            except ValueError as ve:
                check("deck-sha drift refused", "composed deck sha256" in str(ve), str(ve))
            # a request whose recorded deck sha the committed testbench no
            # longer composes to: the snapshot must be the bytes that ran
            with tempfile.TemporaryDirectory() as ud3:
                mut = da.build_request(SCH_KEY, ud3)
                mut["x_gf180_sram_adapter"]["composed_deck_sha256"] = "f" * 64
                mutated = _graded(SCH_KEY, mut, values)
                try:
                    mint(request=mut, reduced=mutated,
                         report=mutated["_stub_report"],
                         unit_dir=Path(mutated["_stub_report_outdir"]))
                    check("compose drift refused", False)
                except ValueError as ve:
                    check("compose drift refused", "no longer composes" in str(ve), str(ve))
            # missing raw log for a recorded corner
            try:
                mint(reduced=good, unit_dir=Path("/nonexistent"))
                check("missing raw log refused", False)
            except ValueError as ve:
                check("missing raw log refused", "stdout.bin missing" in str(ve), str(ve))
            # request for another family
            with tempfile.TemporaryDirectory() as ud4:
                other = da.build_request(EXT_KEY, ud4)
                try:
                    mint(reduced=good, request=other, unit_dir=Path("/x"))
                    check("family mismatch refused", False)
                except ValueError as ve:
                    check("family mismatch refused", "family" in str(ve), str(ve))
            # MC request
            with tempfile.TemporaryDirectory() as ud5:
                mc = da.build_mc_request("write-margin", ud5, ["tt:25:3.30", "ff:125:2.97"],
                                         n=2, n_control=1, n_nc=1, seed=1)
                try:
                    mint(reduced=good, request=mc, unit_dir=Path("/x"))
                    check("MC request refused", False)
                except ValueError as ve:
                    check("MC request refused", "Monte Carlo" in str(ve), str(ve))
            # reduced report for another family
            try:
                mint(reduced=dict(good, family=EXT_KEY), unit_dir=Path("/x"))
                check("reduced family mismatch refused", False)
            except ValueError as ve:
                check("reduced family mismatch refused", "family" in str(ve), str(ve))
            # missing testbench under the exp dir
            empty = Path(td) / "empty"
            empty.mkdir()
            try:
                mint(reduced=good, exp_dir=empty, unit_dir=Path("/x"))
                check("missing testbench refused", False)
            except FileNotFoundError as fe:
                check("missing testbench refused", "testbench" in str(fe), str(fe))
            # wrong testbench bytes under the exp dir
            wrong = Path(td) / "wrong"
            (wrong / "testbench").mkdir(parents=True)
            (wrong / "testbench" / da.FAMILIES[SCH_KEY][1]).write_bytes(b"* different\n.end\n")
            try:
                mint(reduced=good, exp_dir=wrong, unit_dir=Path("/x"))
                check("wrong testbench refused", False)
            except ValueError as ve:
                check("wrong testbench refused", "differs" in str(ve), str(ve))
            # report that is not a deck-list report
            try:
                mint(reduced=good, report={"mode": "engines", "units": []}, unit_dir=Path("/x"))
                check("non-decks report refused", False)
            except ValueError as ve:
                check("non-decks report refused", "deck-list report" in str(ve), str(ve))
            # a recorded corner with no unit in the report (grading/report mismatch)
            first_cid = good["corners"][0]["id"]
            stripped = dict(good["_stub_report"],
                            units=[u for u in good["_stub_report"]["units"] if u["id"] != first_cid])
            try:
                mint(reduced=good, report=stripped, unit_dir=Path(good["_stub_report_outdir"]))
                check("report missing recorded unit refused", False)
            except ValueError as ve:
                check("report missing recorded unit refused", "no unit in the report" in str(ve), str(ve))
            # nothing was written under the seeded exp dir
            check("refusals wrote nothing",
                  sorted(p.name for p in exp.iterdir()) == ["testbench"],
                  str(sorted(p.name for p in exp.iterdir())))
    finally:
        restore_pdk(saved)


def _fake_pdk_tree(root, sha):
    """Scratch gf180mcuD tree (no real PDK): model + design files and a
    SOURCES file declaring `sha` -- the shape `pdk_env.sh` resolves."""
    ng = root / "gf180mcuD" / "libs.tech" / "ngspice"
    ng.mkdir(parents=True)
    (ng / "sm141064.ngspice").write_text("*\n")
    (ng / "design.ngspice").write_text("*\n")
    (root / "gf180mcuD" / "SOURCES").write_text(f"open_pdks {sha}\n")
    return root / "gf180mcuD"


def test_pdk_identity_fail_closed():
    """`pdk_identity()` propagates pdk_env.sh's failure: a drifted tree (the
    #454 reproduction -- SOURCES declaring a non-pinned revision) and a
    missing install both refuse with pdk_env.sh's own stderr text, and a
    pinned scratch tree still resolves the identity dict."""
    pin = (REPO / "sim" / "lib" / "pdk_pin.txt").read_text().strip()
    saved_env = os.environ.pop("GF180_PDK_PATH", None)
    try:
        with tempfile.TemporaryDirectory() as td:
            # drifted revision: must refuse, naming the mismatch pdk_env.sh printed
            drifted = _fake_pdk_tree(Path(td) / "drifted", "deadbeef" * 5)
            os.environ["GF180_PDK_PATH"] = str(drifted)
            try:
                mcr.pdk_identity()
                check("drifted tree refuses", False,
                      "pdk_identity() returned a dict instead of SystemExit")
            except SystemExit as e:
                msg = str(e.code)
                check("drifted refusal carries pdk_env.sh stderr",
                      "PDK revision mismatch" in msg, msg)
                check("drifted refusal names found revision",
                      "deadbeef" in msg, msg)
                check("drifted refusal names the pin", pin in msg, msg)
            # missing install: refusal message carries pdk_env.sh's stderr
            os.environ["GF180_PDK_PATH"] = str(Path(td) / "nonexistent" / "gf180mcuD")
            try:
                mcr.pdk_identity()
                check("missing install refuses", False,
                      "pdk_identity() returned a dict instead of SystemExit")
            except SystemExit as e:
                msg = str(e.code)
                check("missing-install refusal carries stderr",
                      "libs.tech/ngspice" in msg, msg)
            # pinned scratch tree: SOURCES carries the pin -- identity resolves
            pinned = _fake_pdk_tree(Path(td) / "pinned", pin)
            os.environ["GF180_PDK_PATH"] = str(pinned)
            ident = mcr.pdk_identity()
            check("pinned tree resolves variant",
                  ident.get("variant") == "gf180mcuD", str(ident))
            check("pinned tree resolves version",
                  ident.get("version") == pin, str(ident))
            check("pinned tree resolves model/design rels",
                  ident.get("design_inc_rel") == "libs.tech/ngspice/design.ngspice"
                  and ident.get("model_file_rel") == "libs.tech/ngspice/sm141064.ngspice",
                  str(ident))
    finally:
        if saved_env is None:
            os.environ.pop("GF180_PDK_PATH", None)
        else:
            os.environ["GF180_PDK_PATH"] = saved_env


def test_cli_default_identity_is_single():
    """The CLI's default record ID, Netlist provenance sha and Timestamp come
    from one clock read and one git lookup (#2188): a second or checkout
    boundary mid-mint must not split them."""
    shas, times = [], []

    def sha_stub(*_a, **_k):
        shas.append(("aaaaaaa", "bbbbbbb", "ccccccc")[len(shas)])
        return shas[-1]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            times.append(datetime(2026, 11, 17, 18, 0, len(times), tzinfo=tz))
            return times[-1]

    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            req = da.build_request(SCH_KEY, ud)
            values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
            reduced = _graded(SCH_KEY, req, values)
            exp = Path(td) / da.FAMILIES[SCH_KEY][0]
            _seed_exp_dir(exp, SCH_KEY)
            paths = {}
            for name, obj in (("reduced", reduced), ("request", req),
                              ("report", reduced["_stub_report"])):
                paths[name] = Path(td) / f"{name}.json"
                paths[name].write_text(json.dumps(obj))
            out = io.StringIO()
            with patch.object(mcr, "REPO_ROOT", Path(td)), \
                    patch.object(mcr, "git_short_sha", sha_stub), \
                    patch.object(mcr, "datetime", Clock), redirect_stdout(out):
                mcr.main([SCH_KEY, str(paths["reduced"]), "--request", str(paths["request"]),
                          "--report", str(paths["report"]),
                          "--unit-dir", reduced["_stub_report_outdir"], "--claim", "test claim"])
            rid = "20261117-180000-aaaaaaa"
            check("one git lookup", len(shas) == 1, str(shas))
            check("one clock read", len(times) == 1, str(times))
            check("emitted record-id", f"record-id: {rid}\n" in out.getvalue(), out.getvalue())
            md = exp / "records" / f"{rid}.md"
            text = md.read_text() if md.is_file() else ""
            for needle in (f"- **Record ID**: {rid}\n", "bitcell_6t_subckt.spice` at `aaaaaaa`)",
                           "- **Timestamp / author**: 2026-11-17T18:00:00Z, agent-builder"):
                check(f"record contains {needle.strip()[:60]}", needle in text, text[:1100])
    finally:
        restore_pdk(saved)


def test_git_and_klt_identity_fail_closed():
    """`git_short_sha()` and `klt_version()` refuse with the tool's own
    stderr when the lookup fails, and when it exits 0 naming nothing: no
    placeholder reaches an append-only record (#985)."""
    with tempfile.TemporaryDirectory() as td:
        klt = Path(td) / "klt"

        def refusal(name, lookup):
            try:
                check(f"{name} refuses", False, f"returned {lookup()!r}")
            except SystemExit as e:
                return str(e.code)
            return ""

        with patch.dict(os.environ, GIT_DIR=str(Path(td) / "no-git")):
            for name, lookup in (("git sha", mcr.git_short_sha), ("record id", mcr.new_record_id)):
                msg = refusal(name, lookup)
                check(f"{name} refusal carries git's stderr", "not a git repository" in msg, msg)
        for name, body, needle in (
            ("failing klt", "echo half-a-version; echo stub klt failure >&2; exit 3", "(exit 3): stub klt failure"),
            ("silent klt", "exit 0", "gave no identity"),
        ):
            klt.write_text(f"#!/bin/sh\n{body}\n")
            klt.chmod(0o755)
            msg = refusal(name, lambda: mcr.klt_version(str(klt)))
            check(f"{name} refusal says why", needle in msg, msg)
        klt.write_text("#!/bin/sh\necho klt 0.0.0-stub\n")
        check("klt version resolves", mcr.klt_version(str(klt)) == "klt 0.0.0-stub")
    now = datetime(2026, 11, 17, 12, 0, 0, tzinfo=timezone.utc)
    check("record id uses the caller's time and sha",
          mcr.new_record_id(now=now, git_sha="deadbee") == "20261117-120000-deadbee")


def test_mint_refuses_without_git_identity():
    """A corner mint whose git lookup fails writes nothing (#985)."""
    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            req = da.build_request(SCH_KEY, ud)
            reduced = _graded(SCH_KEY, req, {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]})
            _seed_exp_dir(td, SCH_KEY)
            before = sorted(Path(td).rglob("*"))
            try:
                with patch.dict(os.environ, GIT_DIR=str(Path(td) / "no-git")):
                    mcr.mint_record(SCH_KEY, reduced, req, report=reduced["_stub_report"],
                                    unit_dir=Path(reduced["_stub_report_outdir"]),
                                    exp_dir=td, record_id="20261117-120400-deadbee", claim="c")
                check("corner mint refuses without a git sha", False, "minted")
            except SystemExit as e:
                check("corner mint names the git failure", "not a git repository" in str(e.code), str(e.code))
            check("corner mint without a git sha writes nothing", sorted(Path(td).rglob("*")) == before)
    finally:
        restore_pdk(saved)


def test_claim_ownership():
    """FAMILY_CLAIMS owns the ratified families' Claim strings: no claim
    mints the canonical one, a divergent claim refuses (the signoff rollup
    finds records by Claim substring), and a family outside it must be
    handed one. SNM families mint through the same single minter (#452)."""
    for family in sorted(mcr.FAMILY_CLAIMS):
        _exp, _tb, mode, _staged = da.FAMILIES[family]
        check(f"claimed family {family} resolves in FAMILIES", len(da.FAMILIES[family]) == 4)
        check(f"claimed family {family} supports deterministic grading", mode[0] in ("direct", "snm"))

    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            # canonical default: write-margin mints its FAMILY_CLAIMS claim
            req = da.build_request("write-margin", ud)
            values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
            reduced = _graded("write-margin", req, values)
            exp = Path(td)
            _seed_exp_dir(td, "write-margin")
            md = mcr.mint_record("write-margin", reduced, req, report=reduced["_stub_report"],
                                 unit_dir=Path(reduced["_stub_report_outdir"]),
                                 exp_dir=exp, record_id="20261117-120310-deadbee")
            canonical = mcr.FAMILY_CLAIMS["write-margin"]
            check("canonical claim minted by default",
                  f"- **Claim**: {canonical}" in md.read_text(), md.read_text()[:400])
            # a divergent explicit claim refuses
            try:
                mcr.mint_record("write-margin", reduced, req, report=reduced["_stub_report"],
                                unit_dir=Path(reduced["_stub_report_outdir"]), exp_dir=exp,
                                record_id="20261117-120311-deadbee",
                                claim="reworded claim the rollup cannot match")
                check("divergent claim refused", False)
            except ValueError as ve:
                check("divergent claim refused", "FAMILY_CLAIMS owns" in str(ve), str(ve))
            # a family outside FAMILY_CLAIMS without a claim refuses
            with tempfile.TemporaryDirectory() as ud2:
                pex = da.build_request(SCH_KEY, ud2)
                pex_reduced = _graded(SCH_KEY, pex, {c: 1.0 for c in pex["x_gf180_sram_adapter"]["corners"]})
                try:
                    mcr.mint_record(SCH_KEY, pex_reduced, pex, report=pex_reduced["_stub_report"],
                                    unit_dir=Path(pex_reduced["_stub_report_outdir"]),
                                    exp_dir=exp / "pex",
                                    record_id="20261117-120312-deadbee", claim=None)
                    check("claimless non-canonical family refused", False)
                except ValueError as ve:
                    check("claimless non-canonical family refused", "--claim" in str(ve), str(ve))
    finally:
        restore_pdk(saved)


def test_mint_claimed_families():
    """Every FAMILY_CLAIMS family mints through the single minter with its
    canonical claim -- SNM families included: their measurement is the
    extractor's output over the unit's own sweep data, and the corner log
    carries that extractor output (the clause the retired mint_records.py
    corner path contributed at the #452 consolidation)."""
    saved = stub_pdk()
    try:
        for i, (family, claim) in enumerate(sorted(mcr.FAMILY_CLAIMS.items())):
            with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
                req = da.build_request(family, ud)
                values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
                reduced = _graded(family, req, values)
                exp = Path(td)
                _seed_exp_dir(td, family)
                rid = f"20261117-1204{i:02d}-deadbee"
                md = mcr.mint_record(family, reduced, req, report=reduced["_stub_report"],
                                     unit_dir=Path(reduced["_stub_report_outdir"]),
                                     exp_dir=exp, record_id=rid,
                                     timestamp="2026-11-17T12:04:00Z")
                text = md.read_text()
                check(f"claimed family {family} mints with its canonical claim",
                      f"- **Claim**: {claim}" in text, text[:400])
                # The real signoff selector must find what the real minter
                # wrote: the reader matches its RECORD_CLAIMS fragment against
                # the Claim line, so a minted record it cannot select would be
                # evidence no rollup ever sees (#831).
                _records_rel, fragment, _metric, _unit = signoff.RECORD_CLAIMS[family]
                selected = signoff.latest_record_for_claim(exp / "records", fragment)
                check(f"claimed family {family} minted record is selected by the signoff selector",
                      selected.path == md and selected.data == md.read_bytes(),
                      f"selector chose {selected.path}, minter wrote {md}")
                check(f"claimed family {family} has 27 corner rows",
                      sum(1 for ln in text.splitlines()
                          if ln.startswith("  - **") and "Overall" not in ln) == 27)
                check(f"claimed family {family} snapshot is the composed deck",
                      (exp / "netlist-snapshots" / f"{rid}.spice").read_bytes()
                      == _tb_composed(family))
                log = (exp / "corners" / rid / "tt_25c_3.30v.log").read_text()
                kind, _datafile, label = da.FAMILIES[family][2]
                if kind == "snm":
                    # deterministic stub curve -> deterministic extractor RESULT
                    check(f"{family} corner log carries the extractor RESULT",
                          f"RESULT: {label}_v = -0.100000" in log, log[-300:])
                    check(f"{family} record row carries the extractor RESULTs",
                          f"- **tt_25c_3.30v**: RESULT: {label}_lobe_low_v = -0.100000;"
                          f"RESULT: {label}_lobe_high_v = -0.100000;"
                          f"RESULT: {label}_v = -0.100000;" in text,
                          [ln for ln in text.splitlines() if ln.startswith("  - **tt_25c_3.30v**:")])
    finally:
        restore_pdk(saved)


def test_missing_snm_sweep_in_grade_and_log():
    cid = "tt_25c_3.30v"
    saved = stub_pdk()
    try:
        for family in ("read-snm", "hold-snm"):
            with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
                req = da.build_request(family, ud)
                reduced = _graded(family, req, {}, open_corners=(cid,))
                corner = next(c for c in reduced["corners"] if c["id"] == cid)
                _, datafile, label = da.FAMILIES[family][2]
                diagnostic = f"RESULT-ERROR: {label} -- expected data file {datafile} not produced"
                check(f"{family} missing sweep explains OPEN grade",
                      corner["status"] == "OPEN" and corner["reasons"] == [diagnostic], str(corner))

                exp = Path(td)
                _seed_exp_dir(exp, family)
                rid = "20261117-120500-deadbee"
                mcr.mint_record(family, reduced, req, report=reduced["_stub_report"],
                                unit_dir=reduced["_stub_report_outdir"], exp_dir=exp, record_id=rid)
                log = (exp / "corners" / rid / f"{cid}.log").read_bytes()
                check(f"{family} missing sweep diagnostic follows the ngspice trailer",
                      log.endswith(f"=== ngspice exit status: 0 ===\n{diagnostic}\n".encode()), repr(log))
    finally:
        restore_pdk(saved)


def test_claims_built_from_signoff_selector():
    """FAMILY_CLAIMS is built from the signoff selector's own fragments
    (#831), so the writer and the reader cannot drift into a coordinated
    edit: the minter's phrase is whatever RECORD_CLAIMS selects on. The
    derived strings must stay byte-identical to the Claim lines the
    committed records carry -- a reworded fragment is a reworded claim,
    and the append-only records keep the old text."""
    derived = {
        family: mcr.CLAIM_PREFIX + fragment + mcr.CLAIM_SUFFIXES.get(family, "")
        for family, (_records_rel, fragment, _metric, _unit) in signoff.RECORD_CLAIMS.items()
    }
    check("FAMILY_CLAIMS is the selector fragment, wrapped in the prefix and suffix",
          mcr.FAMILY_CLAIMS == derived, f"{mcr.FAMILY_CLAIMS} != {derived}")
    committed = {
        "read-snm": "spec/sram.md Characterization -- read SNM",
        "hold-snm": "spec/sram.md Characterization -- hold SNM",
        "write-margin": "spec/sram.md Characterization -- write margin (write trip voltage)",
        "read-access": "spec/sram.md Characterization -- read access time (bit-line differential proxy)",
        "write-access": "spec/sram.md Characterization -- write access time",
    }
    check("canonical claims are byte-identical to the committed records' Claim lines",
          mcr.FAMILY_CLAIMS == committed, f"{mcr.FAMILY_CLAIMS} != {committed}")
    for family, (_records_rel, fragment, _metric, _unit) in signoff.RECORD_CLAIMS.items():
        check(f"selector fragment {fragment!r} is inside {family}'s canonical claim",
              fragment in mcr.FAMILY_CLAIMS[family], mcr.FAMILY_CLAIMS[family])


def test_mint_open_and_append_only():
    """An OPEN corner mints honestly (Overall: OPEN, row says OPEN); a
    second mint for the same record id refuses -- append-only."""
    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            req = da.build_request(EXT_KEY, ud)
            values = {c: 2.0 for c in req["x_gf180_sram_adapter"]["corners"]}
            reduced = _graded(EXT_KEY, req, values, open_corners=("tt_25c_3.30v",))
            exp = Path(td)
            _seed_exp_dir(td, EXT_KEY)
            rid = "20261117-120001-deadbee"
            md = mcr.mint_record(EXT_KEY, reduced, req, report=reduced["_stub_report"],
                                 unit_dir=Path(reduced["_stub_report_outdir"]),
                                 exp_dir=exp, record_id=rid, claim="c",
                                 supersedes="20260822-093435-fc6ce30 (testbench changed)",
                                 timestamp="2026-11-17T12:00:01Z")
            text = md.read_text()
            check("open overall", "  - **Overall: OPEN**" in text, text[-400:])
            row = [ln for ln in text.splitlines() if ln.startswith("  - **tt_25c_3.30v**:")]
            check("open row shape", row and row[0].startswith("  - **tt_25c_3.30v**: OPEN -- no RESULT line captured"),
                  str(row))
            check("extracted provenance word",
                  "- **Netlist provenance**: extracted (`testbench/tb_write_margin_extracted.spice`, "
                  "DUT per `sim/pex/write-margin/dut/extracted-netlist.spice` at " in text, text[:700])
            check("supersedes recorded",
                  "- **Supersedes**: 20260822-093435-fc6ce30 (testbench changed)" in text)
            # parse_record treats the open corner as OPEN
            parsed = signoff.parse_record(md)
            check("parse_record OPEN", parsed["tt_25c_3.30v"] == "OPEN", str(parsed.get("tt_25c_3.30v")))
            # append-only: same id again refuses, and the first artifacts survive
            before = {p: p.read_bytes() for p in exp.rglob("*") if p.is_file()}
            try:
                mcr.mint_record(EXT_KEY, reduced, req, report=reduced["_stub_report"],
                                unit_dir=Path(reduced["_stub_report_outdir"]),
                                exp_dir=exp, record_id=rid, claim="c")
                check("append-only refused", False)
            except ValueError as ve:
                check("append-only refused", "already exists" in str(ve), str(ve))
            after = {p: p.read_bytes() for p in exp.rglob("*") if p.is_file()}
            check("append-only artifacts intact", before == after)
    finally:
        restore_pdk(saved)


def test_compare_corner_records_consumes_minted():
    """The real compare_corner_records.py pairs all 27 corners of two minted
    records unchanged (#437 criterion)."""
    import compare_corner_records as ccr

    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            exp = Path(td)
            _seed_exp_dir(td, SCH_KEY)
            _seed_exp_dir(td, EXT_KEY)
            sch_req = da.build_request(SCH_KEY, ud)
            ext_req = da.build_request(EXT_KEY, Path(ud) / "extracted")
            sch_vals = {c: 1.0 + i * 0.001 for i, c in enumerate(sch_req["x_gf180_sram_adapter"]["corners"])}
            ext_vals = {c: v * 1.05 for c, v in sch_vals.items()}
            sch_id, ext_id = "20261117-120100-deadbee", "20261117-120101-deadbee"
            for key, req, vals, rid in ((SCH_KEY, sch_req, sch_vals, sch_id),
                                        (EXT_KEY, ext_req, ext_vals, ext_id)):
                graded = _graded(key, req, vals)
                mcr.mint_record(key, graded, req, report=graded["_stub_report"],
                                unit_dir=Path(graded["_stub_report_outdir"]),
                                exp_dir=exp, record_id=rid, claim="c",
                                timestamp="2026-11-17T12:01:00Z")
            rows = ccr.compare(ccr.load(exp / "records", sch_id), ccr.load(exp / "records", ext_id),
                               "write_trip_voltage_v")
            check("compare pairs all 27 corners",
                  len(rows) == 27 and all(r[3] is not None for r in rows),
                  str([r for r in rows if r[3] is None]))
            # spot-check one row: the stub ext value is exactly +5%
            cid = "tt_25c_3.30v"
            row = [r for r in rows if r[0] == cid]
            check("compare row values",
                  row and abs(row[0][1] - sch_vals[cid]) < 1e-5 and abs(row[0][2] - ext_vals[cid]) < 1e-5
                  and abs(row[0][4] - 5.0) < 1e-2, str(row))
    finally:
        restore_pdk(saved)


def test_mint_declared_stream_paths():
    """The minter takes a unit's raw streams from the report's declared
    `units[].stdout`/`.stderr` paths -- a non-default layout included --
    falls back to `<cid>/stdout.bin` when the fields are omitted, and
    refuses fail-closed when a declared path is missing on disk (#444)."""
    saved = stub_pdk()
    try:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud:
            req = da.build_request(SCH_KEY, ud)
            values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
            exp = Path(td)
            _seed_exp_dir(td, SCH_KEY)

            # non-default declared layout: units/<cid>/out.bin + err.bin, nothing
            # at the default layout -- the mint can only succeed via the
            # declaration (the old hardcoded minter refused here)
            declared = _graded(SCH_KEY, req, values, stream_decl="units")
            outdir = Path(declared["_stub_report_outdir"])
            check("declared stub has no default-layout files",
                  not (outdir / "tt_25c_3.30v").exists())
            rid = "20261117-120200-deadbee"
            mcr.mint_record(SCH_KEY, declared, req, report=declared["_stub_report"],
                            unit_dir=outdir, exp_dir=exp, record_id=rid, claim="c",
                            timestamp="2026-11-17T12:02:00Z")
            log = (exp / "corners" / rid / "tt_25c_3.30v.log").read_text()
            check("declared layout streams minted",
                  "RESULT: write_trip_voltage_v = 1.0" in log, log[:300])

            # omitted stream fields: the default <cid>/stdout.bin layout is the
            # fallback, and the mint still finds the streams
            omitted = _graded(SCH_KEY, req, values, stream_decl="omitted")
            check("omitted stub declares no stream fields",
                  "stdout" not in omitted["_stub_report"]["units"][0])
            rid2 = "20261117-120201-deadbee"
            mcr.mint_record(SCH_KEY, omitted, req, report=omitted["_stub_report"],
                            unit_dir=Path(omitted["_stub_report_outdir"]), exp_dir=exp,
                            record_id=rid2, claim="c", timestamp="2026-11-17T12:02:01Z")
            log2 = (exp / "corners" / rid2 / "tt_25c_3.30v.log").read_text()
            check("fallback layout streams minted",
                  "RESULT: write_trip_voltage_v = 1.0" in log2, log2[:300])
    finally:
        restore_pdk(saved)


def test_mint_source_line_endings():
    """The snapshot is composed from the same testbench bytes that passed
    the source comparison, decoded as the adapter decodes the bytes it
    hashes (#682). A CRLF source therefore mints a snapshot that matches
    its request's composed-deck sha256 -- the second read's universal
    newline translation used to strip the `\\r` and refuse with "no longer
    composes" -- while an LF source mints the committed composed bytes
    byte-identically. The fail-closed checks still fire around it: an LF
    experiment dir against a CRLF request differs, and a request whose
    recorded sha the source does not compose to refuses. The scratch roots
    are not git repositories, so the sha lookup is stubbed."""
    saved = stub_pdk()
    try:
        with (tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as ud,
              patch.object(mcr, "git_short_sha", lambda _root: "deadbee")):
            fixture_dir = Path(td)
            exp_rel = da.FAMILIES[SCH_KEY][0]
            lf_root = _eol_repo_root(fixture_dir / "lf-root", SCH_KEY, b"\n")
            crlf_root = _eol_repo_root(fixture_dir / "crlf-root", SCH_KEY, b"\r\n")
            crlf = None
            for i, (tag, root, eol) in enumerate((
                ("lf", lf_root, b"\n"),
                ("crlf", crlf_root, b"\r\n"),
            )):
                req = da.build_request(SCH_KEY, Path(ud) / tag, repo_root=root)
                composed = _root_composed(root, SCH_KEY)
                check(f"{tag} source pins its own line endings",
                      (b"\r\n" in composed) == (eol == b"\r\n")
                      and da._sha256(composed)
                      == req["x_gf180_sram_adapter"]["composed_deck_sha256"])
                values = {c: 1.0 for c in req["x_gf180_sram_adapter"]["corners"]}
                reduced = _graded(SCH_KEY, req, values)
                exp = root / exp_rel
                rid = f"20261117-12030{i}-deadbee"
                source = root / req["x_gf180_sram_adapter"]["testbench"]
                try:
                    with patch.object(Path, "read_bytes", autospec=True,
                                      side_effect=Path.read_bytes) as reads:
                        mcr.mint_record(SCH_KEY, reduced, req, report=reduced["_stub_report"],
                            unit_dir=Path(reduced["_stub_report_outdir"]),
                            exp_dir=exp, record_id=rid, claim="c",
                            repo_root=root, timestamp="2026-11-17T12:03:00Z")
                except ValueError as ve:
                    check(f"{tag} source mints", False, str(ve))
                    continue
                n_reads = sum(c.args[0] == source for c in reads.call_args_list)
                check(f"{tag} same-path source is read once", n_reads == 1,
                      f"{n_reads} reads of {source}")
                snap = (exp / "netlist-snapshots" / f"{rid}.spice").read_bytes()
                check(f"{tag} snapshot is the composed source bytes", snap == composed,
                      f"snapshot != adapter's composed {tag.upper()} deck")
                check(f"{tag} snapshot is sha-pinned to the request",
                      da._sha256(snap) == req["x_gf180_sram_adapter"]["composed_deck_sha256"])
                check(f"{tag} snapshot keeps its source line endings",
                      (b"\r\n" in snap) == (eol == b"\r\n"))
                if eol == b"\n":
                    lf_bytes = _tb_bytes(SCH_KEY).replace(b"\r\n", b"\n")
                    expected_lf = da.compose_deck(lf_bytes.decode("utf-8")).encode("utf-8")
                    check("lf snapshot is the committed composed deck",
                          snap == expected_lf)
                else:
                    crlf = (exp, req, reduced)
            if crlf is None:
                return
            crlf_exp, crlf_req, crlf_reduced = crlf
            before = {p: p.read_bytes() for p in fixture_dir.rglob("*") if p.is_file()}

            # Reuse the explicitly LF experiment for the CRLF source refusal.
            try:
                mcr.mint_record(SCH_KEY, crlf_reduced, crlf_req, report=crlf_reduced["_stub_report"],
                                unit_dir=Path(crlf_reduced["_stub_report_outdir"]),
                                exp_dir=lf_root / exp_rel, record_id="20261117-120310-deadbee", claim="c",
                                repo_root=crlf_root)
                check("crlf wrong-source refused", False, "minted from an LF experiment dir")
            except ValueError as ve:
                check("crlf wrong-source refused", "differs" in str(ve), str(ve))
            # the composed-deck sha pin on a CRLF request
            with tempfile.TemporaryDirectory() as ud2:
                mut = da.build_request(SCH_KEY, ud2, repo_root=crlf_root)
                mut["x_gf180_sram_adapter"]["composed_deck_sha256"] = "f" * 64
                mutated = _graded(SCH_KEY, mut, {c: 1.0 for c in mut["x_gf180_sram_adapter"]["corners"]})
                try:
                    mcr.mint_record(SCH_KEY, mutated, mut, report=mutated["_stub_report"],
                                    unit_dir=Path(mutated["_stub_report_outdir"]),
                                    exp_dir=crlf_exp, record_id="20261117-120311-deadbee", claim="c",
                                    repo_root=crlf_root)
                    check("crlf compose drift refused", False)
                except ValueError as ve:
                    check("crlf compose drift refused", "no longer composes" in str(ve), str(ve))
            after = {p: p.read_bytes() for p in fixture_dir.rglob("*") if p.is_file()}
            check("crlf refusals wrote nothing", before == after)
    finally:
        restore_pdk(saved)


if __name__ == "__main__":
    raise SystemExit(run(globals()))
