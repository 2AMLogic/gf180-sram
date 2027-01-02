#!/usr/bin/env python3
"""Mint the append-only record of a graded 27-corner `klt sim` deck run.

    mint_corner_records.py <family> <reduced.json> --request REQUEST.json
                           --report REPORT.json --unit-dir DIR --corner-logs-to DIR
                           [--claim TEXT] [--supersedes TEXT]

`reduced.json` is what `deck_adapter.py reduce --json-out` wrote, REPORT is the
`klt sim` report it graded, and `--unit-dir` is that run's outdir. The record
and its netlist snapshot go under the family's experiment directory. The corner
logs go to `corners/` under `--corner-logs-to`, the folder that is stored with
the run (manifests/README.md): CI refuses new logs in Git (#262).

Nothing is written unless all of these hold:

* the request and the grading cover the full ratified grid for this family,
  with no coverage error;
* the testbench still composes to the deck that ran, by sha256;
* every recorded corner has its raw stdout and stderr inside the unit dir;
* a family in `FAMILY_CLAIMS` keeps that Claim text, and any other family
  passes `--claim`;
* the PDK is the pinned one and the git sha resolves;
* no file of this record exists yet.

An OPEN corner does not block a record. Its row and the Overall line say OPEN.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deck_adapter as da  # noqa: E402
from corner_matrix import PROCESSES, TEMPS, VDDS, corner_axes, corner_ids  # noqa: E402
from repo_root import find_repo_root  # noqa: E402
from render_signoff_table import RECORD_CLAIMS  # noqa: E402

REPO_ROOT = find_repo_root(Path(__file__))

# The record's Netlist provenance word. Every other family runs a schematic DUT.
PROVENANCE_WORD = {"pex-write-margin-extracted": "extracted"}

# family -> the Claim its records carry. Each one contains the phrase the signoff
# rollup selects records by, so a new record cannot be missed (#831).
CLAIM_PREFIX = "spec/sram.md Characterization -- "
CLAIM_SUFFIXES = {
    "write-margin": " (write trip voltage)",
    "read-access": " (bit-line differential proxy)",
}
FAMILY_CLAIMS = {
    family: CLAIM_PREFIX + fragment + CLAIM_SUFFIXES.get(family, "")
    for family, (_records_rel, fragment, _metric, _unit) in RECORD_CLAIMS.items()
}


def _identity_line(argv: list[str]) -> str:
    """The stripped stdout of a command a record's identity is read from. A
    failure (or no output) refuses: a record is append-only, so a placeholder
    minted into one would stay there."""
    out = subprocess.run(argv, capture_output=True, text=True, check=False)
    text = out.stdout.strip()
    if out.returncode != 0 or not text:
        raise SystemExit(
            f"`{' '.join(argv)}` gave no identity to record "
            f"(exit {out.returncode}): {out.stderr.strip()}"
        )
    return text


def git_short_sha(repo_root: Path = REPO_ROOT) -> str:
    return _identity_line(["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"])


def klt_version(klt: str | None = None) -> str:
    return _identity_line([klt or os.environ.get("KLT", "klt"), "--version"])


def new_record_id(repo_root: Path = REPO_ROOT, *, now: datetime | None = None,
                  git_sha: str | None = None) -> str:
    """`<YYYYMMDD>-<HHMMSS>-<short-git-sha>` -- the launcher's convention
    (sim/README.md); sorts chronologically as a plain string. A caller that
    also records the UTC time or the sha passes the values it records."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{git_sha or git_short_sha(repo_root)}"


def stored_run_files(repo_root: Path, bench: str, record_id: str) -> list[Path]:
    """The manifest and summary `scripts/store_artifacts.py` writes for one
    stored run. Either file means the id is taken: a record minted under it
    would name another run's bytes, and its own run could not be stored."""
    stem = f"{bench}-{record_id}"
    return [Path(repo_root) / "manifests" / "artifacts" / f"{stem}{suffix}"
            for suffix in (".manifest.json", ".summary.md")]


def pdk_identity() -> dict[str, str]:
    """Resolve the PDK by identity via sim/lib/pdk_env.sh (never a path).

    The env file fails non-zero when the resolved install is not the pin
    (and on no install, or missing model/design files); that status and
    pdk_env.sh's own stderr message propagate here as a SystemExit (#454),
    so a drifted tree cannot be minted into a record silently.
    """
    out = subprocess.run(
        ["bash", "-c",
         'source sim/lib/pdk_env.sh >/dev/null || exit 1; '
         'printf "%s\\t%s\\t%s\\t%s" "$GF180_VARIANT_DIR" "$GF180_PDK_VERSION" '
         '"$GF180_DESIGN_INC" "$GF180_MODEL_FILE"'],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False,
    )
    if out.returncode != 0:
        raise SystemExit(
            f"pdk_env.sh failed ({out.returncode}): {out.stderr.strip()}"
        )
    variant_dir, version, design_inc, model_file = out.stdout.split("\t")
    if not variant_dir or not version:
        raise SystemExit("pdk_env.sh resolved no PDK identity")
    model_rel = os.path.relpath(model_file, variant_dir)
    return {
        "variant": Path(variant_dir).name,
        "version": version,
        "design_inc_rel": os.path.relpath(design_inc, variant_dir),
        "model_file_rel": model_rel,
    }


def _result_row(entry) -> str:
    """One corner's Result text: its RESULT lines joined by `;`, or why it is OPEN."""
    if entry["status"] == "recorded":
        lines = [ln if ln.endswith("\n") else ln + "\n" for ln in entry["result_lines"]]
        return "".join(lines).replace("\n", ";")
    reasons = "; ".join(entry.get("reasons") or ["no RESULT line captured"])
    return f"OPEN -- {reasons}; see the corner log under corners/"


def _check_run(family, request, reduced, report) -> None:
    """Refuse a run that does not grade this family's whole ratified grid."""
    meta = request.get("x_gf180_sram_adapter") or {}
    grid = corner_ids()
    for ok, why in (
        (meta.get("campaign") != "monte-carlo", "request is a Monte Carlo deck request"),
        (meta.get("family") == family, f"request is for family {meta.get('family')!r}, not {family!r}"),
        (meta.get("full_grid"), "request is not a full-grid request: a record claims all 27 corners"),
        (reduced.get("family") == family, f"reduced report is for family {reduced.get('family')!r}, not {family!r}"),
        (not reduced.get("coverage_errors"), f"reduced report has coverage errors: {reduced.get('coverage_errors')}"),
        (reduced.get("expected_deck_sha256") == meta.get("composed_deck_sha256"),
         "reduced grading does not pin this request's composed deck sha256"),
        (reduced.get("expected") == grid, "reduced report did not grade the full ratified corner grid"),
        ([c.get("id") for c in reduced.get("corners") or []] == grid,
         "reduced report has no graded entry for every ratified corner, in order"),
        (report.get("mode") == "decks" and isinstance(report.get("units"), list), "report is not a deck-list report"),
    ):
        if not ok:
            raise ValueError(f"{why} -- refusing to mint")


def _corner_log(family, entry, unit, unit_dir) -> str:
    """One corner's raw streams, then the corner, the exit status and any SNM extraction."""
    _exp, _tb, (kind, datafile, label), _staged = da.FAMILIES[family]
    cid = entry["id"]
    recorded = entry["status"] == "recorded"
    if recorded and unit is None:
        raise ValueError(f"recorded corner {cid} has no unit in the report -- refusing")
    parts = []
    for stream in ("stdout", "stderr"):
        rel = da.unit_stream_relpath(unit or {}, cid, stream, base=unit_dir)
        if (unit_dir / rel).is_file():
            parts.append((unit_dir / rel).read_bytes().decode("utf-8", errors="replace"))
        elif recorded:
            raise ValueError(f"raw {rel} missing for recorded corner {cid} under {unit_dir}")
    process, temp, vdd = corner_axes()[cid]
    parts.append(f"=== corner: {cid} (process={process} temp={temp}C vdd={vdd}V) ===\n")
    parts.append(f"=== ngspice exit status: {entry.get('engine_exit_code')} ===\n")
    if kind == "snm":
        parts.append(da.corner_snm_lines(unit_dir, cid, datafile, label))
    return "".join(parts)


def mint_record(family, reduced, request, *, report, unit_dir, corner_logs_to,
                claim=None, supersedes="", repo_root=REPO_ROOT) -> Path:
    """Write the record, its netlist snapshot and its corner logs. Returns the
    record's path. Raises before writing anything if a rule above is broken."""
    _check_run(family, request, reduced, report)
    canonical = FAMILY_CLAIMS.get(family)
    if canonical and claim not in (None, canonical):
        raise ValueError(f"{family}: FAMILY_CLAIMS owns its Claim text ({canonical!r}), "
                         "and the signoff rollup would not find a record with another one")
    claim = claim or canonical
    if not claim:
        raise ValueError(f"{family}: not in FAMILY_CLAIMS, so pass --claim")

    meta = request["x_gf180_sram_adapter"]
    exp_rel, tb_name, _mode, staged_files = da.FAMILIES[family]
    exp = Path(repo_root) / exp_rel
    # The snapshot is the deck that ran, not the testbench it was composed from.
    deck = da.compose_deck((exp / "testbench" / tb_name).read_bytes().decode("utf-8")).encode("utf-8")
    if da._sha256(deck) != meta["composed_deck_sha256"]:
        raise ValueError(f"{exp_rel}/testbench/{tb_name} no longer composes to the deck that ran "
                         f"(sha256 {meta['composed_deck_sha256']})")

    # The ID, the sha and the timestamp come from one clock read and one lookup (#2188).
    now = datetime.now(timezone.utc)
    short_sha = git_short_sha(repo_root)
    record_id = new_record_id(repo_root, now=now, git_sha=short_sha)
    pdk = pdk_identity()

    record_md = exp / "records" / f"{record_id}.md"
    snapshot = exp / "netlist-snapshots" / f"{record_id}.spice"
    # The store puts <family>/<record-id>/ in front of every name in this folder.
    corners_dir = Path(corner_logs_to) / "corners"
    for path in (record_md, snapshot, corners_dir):
        if path.exists():
            raise ValueError(f"append-only: {path} already exists -- records are never overwritten")

    units = {}
    for u in report["units"]:
        units.setdefault(u.get("id"), u)
    graded = reduced["corners"]
    logs = {c["id"]: _corner_log(family, c, units.get(c["id"]), Path(unit_dir)) for c in graded}

    open_count = sum(c["status"] != "recorded" for c in graded)
    if open_count:
        overall = (
            "OPEN** -- at least one corner did not produce a valid measured result "
            "(see per-corner notes above); per spec/sram.md's Signoff definition this corner is "
            "recorded as an open result, not dropped from the corner set."
        )
    else:
        overall = (
            f"recorded** -- all {len(graded)} corners produced a measured result; see "
            "sim/README.md for how to interpret sign-off against spec/sram.md's positive-margin "
            "requirement."
        )
    env = report.get("environment") or {}
    remote = env.get("remote") or {}
    lines = [
        f"# Record {record_id}",
        "",
        f"- **Record ID**: {record_id}",
        f"- **Claim**: {claim}",
        f"- **Netlist provenance**: {PROVENANCE_WORD.get(family, 'schematic')} (`{exp_rel}/testbench/{tb_name}`, "
        f"DUT per {', '.join(f'`{f}`' for f in staged_files)} at `{short_sha}`)",
        f"- **PDK**: `{pdk['variant']}`, open_pdks `{pdk['version']}` (issue #173 pin, `sim/lib/pdk_pin.txt`)",
        f"- **Run**: `klt sim` deck mode on the batch fleet (#230 cutover path), job `{remote.get('job_id') or 'unknown'}` "
        f"(ngspice {env.get('engine_version') or 'unknown'}, `{remote.get('ami_id', 'unknown')}`); pinned run-directory "
        f"`.spiceinit` staged per unit (issue #338, sha256 `{meta.get('spiceinit_sha256', 'unknown')}`; "
        f"spec/environment-pin-decision.md)",
        "- **Corner matrix run**:",
        f"  - Process: {' '.join(PROCESSES)}",
        f"  - Temperature: {' '.join(TEMPS)} C",
        f"  - Supply: {' '.join(VDDS)} V",
        f"  - ({len(graded)} corner points total -- full process x temp x supply matrix, per spec/sram.md's ratified corner set)",
        "- **Statistical convention**: N/A (corner-matrix claim, not a distribution claim)",
        "- **Result**:",
        *(f"  - **{c['id']}**: {_result_row(c)}" for c in graded),
        f"  - **Overall: {overall}",
        "- **Links**:",
        f"  - Testbench: `{exp_rel}/testbench/{tb_name}`",
        f"  - Netlist snapshot: `{exp_rel}/netlist-snapshots/{record_id}.spice`",
        "  - Raw logs: stored in the fleet artifact store, not committed (issue #262) -- "
        f"`manifests/artifacts/{family}-{record_id}.manifest.json`, names "
        f"`{family}/{record_id}/corners/<corner-id>.log` (manifests/README.md)",
        f"- **Timestamp / author**: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}, agent-builder",
        f"- **Supersedes**: {supersedes or '(none -- first record for this claim)'}",
    ]

    corners_dir.mkdir(parents=True)
    for cid, body in logs.items():
        (corners_dir / f"{cid}.log").write_text(body, encoding="utf-8")
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snapshot.write_bytes(deck)
    record_md.parent.mkdir(parents=True, exist_ok=True)
    record_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Wrote {len(logs)} corner logs under {corners_dir}")
    print(f"Wrote netlist snapshot: {snapshot}")
    print(f"Wrote record: {record_md}")
    print(f"overall: {'OPEN' if open_count else 'recorded'} ({len(graded)} corners, {open_count} open)")
    return record_md


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("family", choices=sorted(da.FAMILIES))
    ap.add_argument("reduced", help="deck_adapter.py reduce --json-out output")
    ap.add_argument("--request", required=True, help="the request `deck_adapter.py build` wrote")
    ap.add_argument("--report", required=True, help="the `klt sim` report `reduce` graded")
    ap.add_argument("--unit-dir", required=True, help="the run's outdir (`klt sim -o`)")
    ap.add_argument("--corner-logs-to", required=True,
                    help="the folder that will be stored with the run; the logs go to corners/ in it")
    ap.add_argument("--claim", help="the spec/sram.md claim; only for a family outside FAMILY_CLAIMS")
    ap.add_argument("--supersedes", default="", help="the record this one replaces, and why")
    args = ap.parse_args(argv)

    reduced, request, report = (json.loads(Path(p).read_text()) for p in (args.reduced, args.request, args.report))
    record_md = mint_record(
        args.family, reduced, request, report=report, unit_dir=args.unit_dir,
        corner_logs_to=args.corner_logs_to, claim=args.claim, supersedes=args.supersedes,
        repo_root=REPO_ROOT,
    )
    print(f"record-id: {record_md.stem}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
