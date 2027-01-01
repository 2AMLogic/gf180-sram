#!/usr/bin/env python3
"""sim/lib/mint_records.py -- mint append-only Monte Carlo evidence records
from a `klt sim` deck-mode run.

The #230 cutover retired the two launchers that minted this repo's evidence
(`run_corner_sweep.sh` for the deterministic 27-corner records, the
`run_mc_campaign.py` pool for the Monte Carlo records) and replaced the *run*
path with `sim/lib/deck_adapter.py` + `klt sim`. The minting the cutover
left undone then grew in two modules at once (2026-11-17, while #272 and
#437 were both in flight): this module and
`sim/lib/mint_corner_records.py` each carried its own deterministic corner
minter, and the two copies drifted apart (netlist provenance,
fail-closed coverage rules, record line shapes). #452 consolidated the
deterministic path into `mint_corner_records.mint_record` -- the single
corner minter for every family in `deck_adapter.FAMILIES`, whose Claim
strings its `FAMILY_CLAIMS` owns -- leaving this module what has no
counterpart there: the Monte Carlo path (`mint_mc`) and its artifacts.

* `mc` -- one Monte Carlo record per family plus the artifact set
  sim/README.md's MC convention requires:
    `sim/<exp>/mc/samples/<record-id>.json` (the `klt yield` sample-set
    document, rebuilt from `mc-reduce`'s measurements),
    `sim/<exp>/mc/yield-reports/<record-id>.{json,txt}` (`klt yield`, run
    from the reports directory with a report-relative samples path -- the
    invocation shape the #109/#160 provenance rules pin),
    `sim/<exp>/mc/records/<record-id>.md`.
  Each draw's seed, and the reason a draw produced no value, are in the
  `mc-reduce` grading. That file is stored with the run (sim/README.md,
  "Running a campaign") and is not committed.
  Inputs: the `deck_adapter.py mc-build` request and the `mc-reduce`
  --json-out grading.

Provenance hygiene (sim/README.md, issue #109): every path this module
writes into a record or JSON document is repo-relative; the PDK is recorded
by identity (variant + resolved open_pdks version from `sim/lib/pdk_env.sh`
via `pdk_identity`, owned by `mint_corner_records.py` since #452), never by
install location. `--supersedes` is written verbatim into the record's
Supersedes field and is how #272's records point at the `c6d73a3` records
they replace.

Usage:
    python3 sim/lib/mint_records.py mc <family> \
        --request <scratch>/<family>.json \
        --reduced <scratch>/<family>-reduced.json \
        --supersedes "<record-id> (<reason>)"

`--record-id` overrides the freshly minted `<YYYYMMDD>-<HHMMSS>-<sha>` id
(tests use this; live runs should not). Deterministic corner records have no
subcommand here: `mint_corner_records.py`'s CLI is the single minter's own
surface (it also serves the by-hand pex legs, whose claims arrive via
`--claim`).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Single owners, never re-derived: the ratified matrix (#331), the repo-root
# helper (#337), the deck composer / SNM grading the fleet run itself used
# (#230), and the MC identity library (derive_seed / RESULT grammar) the
# cutover kept alive. The deterministic corner-record machinery -- the
# single minter, FAMILY_CLAIMS, record-id/git-sha/klt-version/PDK-identity
# helpers -- lives in mint_corner_records.py since #452; this module imports
# it rather than keeping a second copy.
import deck_adapter  # noqa: E402 (path-injected sibling import)
import mint_corner_records as mcr  # noqa: E402
from corner_matrix import corner_axes  # noqa: E402
from mint_corner_records import klt_version, pdk_identity, stored_run_files  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO_ROOT = find_repo_root(Path(__file__))

AUTHOR = "agent-builder"
MINT_SCRIPT = "sim/lib/mint_records.py"

MC_CLAIMS = {
    "read-snm": "spec/sram.md Characterization -- read SNM (Monte Carlo device mismatch, combined with the ratified 9-corner PVT matrix)",
    "hold-snm": "spec/sram.md Characterization -- hold SNM (Monte Carlo device mismatch, combined with the ratified 9-corner PVT matrix)",
    "write-margin": "spec/sram.md Characterization -- write margin, as write trip voltage (Monte Carlo device mismatch, combined with the ratified 9-corner PVT matrix)",
}

SPEC_LIMITS_SOURCE = (
    "spec/sram.md 'Characterization' -- read SNM / hold SNM / write margin "
    "must be strictly positive at every corner"
)


# --------------------------------------------------------------------------
# Monte Carlo records
# --------------------------------------------------------------------------


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def build_sample_doc(family: str, meta: dict, measurements: list, rid: str,
                     nc_description: str, klt_ver: str, sha: str, pdk: dict,
                     key: str) -> dict:
    """The `klt yield` sample-set document, rebuilt from `mc-reduce`'s
    measurements -- the same shape the retired pool's main() wrote."""
    tb_rel = meta["testbench"]  # already sim/-relative (FAMILIES carries the prefix)
    provenance = {
        "record_id": rid,
        "claim": MC_CLAIMS[family],
        "testbench": tb_rel,
        "key": key,
        "seed": meta["base_seed"],
        "n_mismatch": meta["n_mismatch"],
        "n_determinism_control": meta["n_determinism_control"],
        "n_negative_control": meta["n_negative_control"],
        "negative_control_description": nc_description,
        "corners": meta["corners"],
        "spec_limits": {"min": 0.0, "source": SPEC_LIMITS_SOURCE},
        "mismatch": {
            "switch": "sw_stat_mismatch",
            "model_file": pdk["model_file_rel"],
            "mechanism": (
                "delvto='mis_vth*sw_stat_mismatch' / mulu0='1-mis_k*sw_stat_mismatch' "
                "per nfet_03v3/pfet_03v3 instance"
            ),
            "seeding": ".options seed=<derived>, one independent ngspice invocation per sample",
            "seed_derivation": (
                "sha256(base_seed:corner_id:kind:sample_index), truncated to a positive "
                "31-bit integer"
            ),
        },
        "pdk": {
            "variant": pdk["variant"],
            "version": pdk["version"],
            "source": "sim/lib/pdk_env.sh resolution (GF180_PDK_PATH / PDK_ROOT+PDK / standard install prefix)",
        },
        "klt_version": klt_ver,
        "git_sha": sha,
        "engine_environment": (
            "pinned run-directory .spiceinit staged per deck unit (issue #338; "
            "spec/environment-pin-decision.md)"
        ),
    }
    return {"measurements": measurements, "provenance": provenance}


def run_klt_yield(klt: str, samples: Path) -> tuple[str, str]:
    """Return the (JSON, text) report strings, or exit if either format fails.

    The caller stages samples/<name>.json in private scratch. Run both formats
    from its sibling yield-reports/ to preserve the published relative path.
    """
    reports = samples.parent.parent / "yield-reports"
    reports.mkdir()
    relative = os.path.relpath(samples, reports)
    outputs = []
    for fmt in ("json", "text"):
        proc = subprocess.run(
            [klt, "yield", relative, "--format", fmt],
            cwd=reports, capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0:
            raise SystemExit(f"klt yield --format {fmt} exited {proc.returncode}: "
                             f"{proc.stderr.strip() or proc.stdout.strip()}")
        outputs.append(proc.stdout)
    return outputs[0], outputs[1]


def render_mc_record(summary: dict, json_report_text: str, text_report_text: str,
                     supersedes: str, minted: str) -> str:
    """The MC record, field-for-field the retired pool's render_record()
    output (same field set sim/README.md documents), with the Supersedes
    line parameterized and the deck-mode Reproduce block this generator
    actually ran."""
    try:
        report = json.loads(json_report_text)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"invalid klt yield JSON: {exc}") from exc
    payload = report.get("payload", report) if isinstance(report, dict) else None
    measurements = payload.get("measurements") if isinstance(payload, dict) else None
    if not isinstance(measurements, list):
        raise SystemExit("klt yield JSON lacks a measurements list")
    by_name = {}
    for m in measurements:
        if not isinstance(m, dict) or not isinstance(m.get("name"), str):
            raise SystemExit("klt yield JSON contains an unnamed measurement")
        by_name[m["name"]] = m
    # The Reproduce block's --corner flags carry each corner's axis values,
    # taken from the one ratified source (corner_matrix) -- never re-parsed
    # from the corner id here.
    axes = corner_axes()

    rows = []
    for corner in summary["corners"]:
        name = f"{summary['key']}@{corner['corner_id']}"
        if name not in by_name:
            raise SystemExit(f"klt yield JSON lacks the requested measurement {name!r}")
        m = by_name[name]
        emp = ((m.get("yield") or {}).get("empirical") or {})
        ci = emp.get("confidence_interval") or {}
        cap = m.get("capability") or {}
        dist = m.get("distribution") or {}
        size = m.get("sample_size") or {}
        nc = m.get("negative_control") or {}
        rows.append(
            "| `{cid}` | {n} | {errored} | {mean} | {sd} | {yl} | {cpk} | {sts} | {verdict} | {ncv} |".format(
                cid=corner["corner_id"],
                n=corner["mm_n_ok"],
                errored=corner["mm_n_errored"],
                mean=_fmt(dist.get("mean")),
                sd=_fmt(dist.get("stddev")),
                yl=_fmt(ci.get("low")),
                cpk=_fmt(cap.get("cpk")),
                sts=_fmt(cap.get("sigma_to_spec")),
                verdict=size.get("verdict", "n/a"),
                ncv=nc.get("verdict", "none declared"),
            )
        )

    det_rows = [
        "| `{cid}` | {ok} | {errored} | {values} | {pinned} |".format(
            cid=c["corner_id"],
            ok=c["det_n_ok"],
            errored=c["det_n_errored"],
            values=", ".join(_fmt(v) for v in c["det_distinct_values"]) or "(none)",
            pinned="PINNED" if c["det_pinned"] else "**NOT PINNED**",
        )
        for c in summary["corners"]
    ]

    prov = summary["provenance"]
    overall = payload.get("status", "n/a")
    warnings = payload.get("warnings") or []
    meta = summary["request_meta"]
    staged_request = f"<scratch>/{summary['experiment']}/{summary['experiment']}.json"

    lines = [
        f"# MC/yield record `{summary['record_id']}`",
        "",
        f"- **Record ID**: `{summary['record_id']}`",
        "- **Kind**: Monte Carlo mismatch campaign + `klt yield` report (statistical evidence, "
        "klayout-tools `docs/design-evidence-tiers.md` item 6)",
        f"- **Claim**: {prov['claim']}",
        f"- **Testbench**: `{prov['testbench']}`",
        "- **Netlist provenance**: schematic (this repo has not yet produced an extracted netlist; "
        "a post-layout re-run would record `extracted` here and reference this record via "
        "**Supersedes**)",
        f"- **Corner matrix run**: {len(summary['corners'])} corner points from `spec/sram.md`'s "
        "ratified process x temperature x voltage set "
        f"({', '.join('`' + c['corner_id'] + '`' for c in summary['corners'])}) -- a deliberate "
        "Monte Carlo subset, chosen per `sim/README.md` \"Which corners, and why not all of them\". "
        "MC results **combine with**, and never replace, the deterministic corner records under "
        f"`sim/{summary['experiment']}/records/`, which sweep that set exhaustively.",
        f"- **Statistical convention**: Monte Carlo, per-instance device mismatch only "
        f"(`{prov['mismatch']['switch']}=1`; `{prov['mismatch']['mechanism']}`). "
        "Global/process variation is carried by the corner axis, not resampled -- so each corner "
        "is its own population and no estimate is pooled across corners.",
        f"- **Seed**: `{prov['seed']}` (base). Per-sample seed = {prov['mismatch']['seed_derivation']}; "
        f"delivered to ngspice as `{prov['mismatch']['seeding']}`.",
        f"- **Sample count**: {prov['n_mismatch']} mismatch samples per corner, "
        f"{prov['n_determinism_control']} determinism-control samples per corner, "
        f"{prov['n_negative_control']} negative-control samples per corner.",
        f"- **Spec limits**: `min = {prov['spec_limits']['min']}` V -- {prov['spec_limits']['source']}. "
        "No `target_yield` is declared: `spec/sram.md` ratifies no yield target for these rows "
        "(that is exactly the open operator decision tracked as issue #20), and this harness does "
        "not invent one. The estimates below are therefore *reported* against the spec's own "
        "`> 0` limit, with Cpk / sigma-to-spec as the quantitative margin statement.",
        f"- **PDK**: `{prov['pdk']['variant']}`, open_pdks `{prov['pdk']['version']}` (issue #173 "
        f"pin, `sim/lib/pdk_pin.txt`) -- **`klt`**: `{prov['klt_version']}` -- **git**: `{summary['git_sha']}`",
        f"- **Engine environment**: {prov['engine_environment']}; `.spiceinit` sha256 "
        f"`{meta.get('spiceinit_sha256', 'unknown')}`",        f"- **`klt yield` overall status**: `{overall}` (exit code {summary['klt_yield_exit_code']})",
        f"- **Timestamp / author**: {summary['timestamp']} / {summary['author']}",
    ]
    lines.append(
        f"- **Supersedes**: {supersedes}" if supersedes
        else "- **Supersedes**: (none -- first record for this claim)"
    )
    nc_infra_count = len(summary["nc_infra_draws"])
    if nc_infra_count:
        lines.append(
            f"- **Transport grading note**: {nc_infra_count} known-bad negative-control draw(s) "
            "aborted the engine before producing their declared sweep output (reducer: `declared "
            "outputs missing`); each is accounted as one of the errored negative-control draws "
            "counted above -- the same draws the superseded record's own negative-control errored "
            "set contains. No mismatch or determinism-control draw is implicated."
        )
    lines += [
        "",
        "## Per-corner result (verbatim from the `klt yield` JSON report)",
        "",
        "| Corner | N | errored | mean (V) | stddev (V) | empirical yield, 95% lower bound "
        "| Cpk | sigma-to-spec | sample-size verdict | negative control |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        "`errored` counts draws that produced no usable measurement (for the SNM fixtures: a draw "
        "whose butterfly was not bistable, so no square exists to measure). `klt yield` excludes "
        "them from every statistic, so a record with a non-zero `errored` column states a yield "
        "estimate *conditioned on a measurable draw* -- read the errored count alongside it, "
        "never the yield alone.",
        "",
        "## Determinism control (mismatch off)",
        "",
        "With `sw_stat_mismatch=0` the campaign must reproduce, exactly and identically for every "
        "draw, the number the deterministic corner sweep already recorded for the same corner. "
        "This is what ties the MC evidence to the ratified 27-corner evidence rather than leaving "
        "it a parallel, unanchored claim.",
        "",
        "| Corner | N | errored | distinct value(s) (V) | verdict |",
        "|---|---|---|---|---|",
        *det_rows,
        "",
        "## Negative control",
        "",
        (
            f"Deliberate defect: **{prov['negative_control_description']}**, drawn with its own "
            "independent, reproducibly-derived seeds and analysed by `klt yield` against the "
            "*same* spec limits as the nominal measurement. A `detected` verdict means the "
            "control's empirical yield is lower **and** its exact (Clopper-Pearson) confidence "
            "interval does not overlap the nominal's -- i.e. these statistics demonstrably do "
            "detect a degraded design, rather than being assumed to."
            if prov["n_negative_control"] > 0
            else "None declared for this campaign -- `klt yield` flags that with a run-level "
                 "warning (see below)."
        ),
        "",
        "## `klt yield` run-level warnings",
        "",
        *([f"- {w}" for w in warnings] or ["- (none)"]),
        "",
        "## Links",
        "",
        f"- Sample-set document: [`{summary['samples_path']}`](../samples/{summary['record_id']}.json)",
        f"- `klt yield` JSON report: [`{summary['json_report_path']}`](../yield-reports/{summary['record_id']}.json)",
        f"- `klt yield` text report: [`{summary['text_report_path']}`](../yield-reports/{summary['record_id']}.txt)",
        "- Per-draw seeds and error reasons: the `mc-reduce` grading, stored in the fleet artifact "
        "store, not committed (issue #262) -- "
        f"`manifests/artifacts/{summary['family']}-mc-{summary['record_id']}.manifest.json` "
        "(manifests/README.md)",
        f"- Deterministic 27-corner records for the same claim: `sim/{summary['experiment']}/records/`",
        "",
        "## Reproduce",
        "",
        "```bash",
        "# deck-mode path (#230 cutover); the retired run_mc_campaign.py CLI is a tombstone",
        f"python3 sim/lib/deck_adapter.py mc-build {summary['family']} \\",
        *[f"  --corner {':'.join(axes[c])} \\" for c in meta["corners"]],
        f"  --n {prov['n_mismatch']} --n-control {prov['n_determinism_control']} "
        f"--n-nc {prov['n_negative_control']} \\",
        f"  --nc-mismatch-scale {meta['nc_mismatch_scale']:g}"
        + (f" --nc-vdd {meta['nc_vdd']}" if meta.get("nc_vdd") is not None else "")
        + " \\",
        f"  --seed {prov['seed']} \\",
        # The request goes inside its stage dir: `klt sim` resolves each
        # `decks[].deck` against the request file's own directory, and
        # mc-build writes them as `units/<id>/...` under the stage dir.
        f"  --stage-dir <scratch>/{summary['experiment']} "
        f"--request-out {staged_request}",
        f"# then: klt sim --batch-set {staged_request} --wait-for-capacity 600 ...",
        "# and:  python3 sim/lib/deck_adapter.py mc-reduce <family> <request> <report> ...",
        "```",
        "",
        f"Minted by `{MINT_SCRIPT}` ({minted}); grading by "
        "`deck_adapter.py mc-reduce` (deck bytes and per-unit seeds asserted by the reducer; "
        "exit 0 is never a PASS).",
        "",
        "## `klt yield` text report (verbatim)",
        "",
        "```",
        text_report_text.rstrip("\n"),
        "```",
        "",
    ]
    return "\n".join(lines)


def _check_infra_accounted(request: dict, reduced: dict) -> list[dict]:
    """Classify every infra failure: (corner, kind, sample index) must land in
    a batch sample whose errors list is non-empty -- a counted errored draw,
    never a silently dropped one -- and the kind must be 'nc' only."""
    if not reduced.get("infra_failures"):
        return []
    units_by_id = {
        unit["id"]: unit for unit in request["x_gf180_sram_adapter"]["units"]
    }
    nc_errored = {}
    for cid, kinds in reduced["batches"].items():
        for i, _results, errors in kinds.get("nc", {}).get("samples", []):
            nc_errored[(cid, i)] = bool(errors)
    unaccounted = []
    for failure in reduced["infra_failures"]:
        unit = units_by_id.get(failure.get("id"))
        if (
            unit is None
            or unit["kind"] != "nc"
            or not nc_errored.get((unit["corner_id"], unit["index"]))
        ):
            unaccounted.append(failure)
    if unaccounted:
        raise SystemExit(
            "infra failures not accounted as counted negative-control errored "
            f"draws: {unaccounted}"
        )
    return reduced["infra_failures"]


def _check_draws(meta: dict, reduced: dict) -> None:
    """Refuse a grading that lacks a draw the request declares, or a seed.

    The record states the declared counts and names the stored grading for
    every draw's seed, so both must hold for all three batches. A draw missing
    from the request's own unit list is not a coverage error to the reducer.
    """
    problems = []
    for cid in meta["corners"]:
        batches = reduced["batches"].get(cid, {})
        for kind, field in (("mm", "n_mismatch"), ("ctrl", "n_determinism_control"),
                            ("nc", "n_negative_control")):
            # An explicit null batch is malformed, not absent: it raises here.
            batch = batches.get(kind, {"samples": [], "seed_labels": []})
            indices = [i for i, _results, _errors in batch["samples"]]
            declared = range(meta[field])
            if indices != list(declared):
                missing = sorted(set(declared) - set(indices))
                problems.append(f"{cid} {kind}: {len(indices)} draw(s) where the request declares "
                                f"{len(declared)} (missing sample indices: {missing[:5]})")
            seeds = batch["seed_labels"]
            if len(seeds) != len(indices) or not all(seeds):
                problems.append(f"{cid} {kind}: {sum(map(bool, seeds))} seed(s) for {len(indices)} draw(s)")
    if problems:
        raise SystemExit("incomplete grading, nothing written: " + "; ".join(problems))


def mint_mc(family: str, request_path: Path, reduced_path: Path, supersedes: str,
            record_id: str | None = None, repo_root: Path = REPO_ROOT,
            now: datetime | None = None, klt_bin: str | None = None) -> Path:
    request = json.loads(Path(request_path).read_text(encoding="utf-8"))
    reduced = json.loads(Path(reduced_path).read_text(encoding="utf-8"))
    meta = request.get("x_gf180_sram_adapter") or {}
    if meta.get("campaign") != "monte-carlo" or meta.get("family") != family:
        raise SystemExit(f"request is not a Monte Carlo request for {family!r}")
    if reduced.get("family") != family:
        raise SystemExit(f"reduced grading is for family {reduced.get('family')!r}, not {family!r}")
    if reduced.get("coverage_errors"):
        raise SystemExit(f"coverage errors in grading: {reduced['coverage_errors']}")
    # Infra failures are not automatically fatal: a known-bad negative-control
    # draw can hard-abort the engine before its declared output exists (the
    # committed campaigns show exactly these draws, e.g. hold-snm nc 11 R at
    # ff_25c_3.30v, "R: expected data file ... not produced" in the committed
    # raw log). The fatal case is a *silent* loss -- an infra failure whose
    # sample was NOT counted as an errored draw, or any failure in an mm/ctrl
    # batch (the measurement and its determinism anchors must be untouched).
    infra_accounted = _check_infra_accounted(request, reduced)
    _check_draws(meta, reduced)

    exp_dir = deck_adapter.FAMILIES[family][0]
    key = reduced.get("key") or deck_adapter.MC_KEYS[family]
    now = now or datetime.now(timezone.utc)
    sha = mcr.git_short_sha()
    rid = record_id or mcr.new_record_id(now=now, git_sha=sha)
    pdk = pdk_identity()
    klt_bin_resolved = klt_bin or os.environ.get("KLT", "klt")
    klt_ver = klt_version(klt_bin_resolved)

    scale = meta["nc_mismatch_scale"]
    parts = [f"sw_stat_mismatch={scale:g} ({scale:g}x the PDK's per-instance "
             f"Vt/current-factor mismatch sigma)"]
    if meta.get("nc_vdd") is not None:
        parts.append(f"VDD={meta['nc_vdd']} V (below spec/sram.md's ratified 2.97 V minimum)")
    nc_description = "known-bad variant: " + ", ".join(parts)

    root = Path(repo_root)
    mc_dir = root / exp_dir / "mc"
    samples_dir = mc_dir / "samples"
    reports_dir = mc_dir / "yield-reports"
    records_dir = mc_dir / "records"
    samples_path = samples_dir / f"{rid}.json"
    json_report_path = reports_dir / f"{rid}.json"
    text_report_path = reports_dir / f"{rid}.txt"
    record_path = records_dir / f"{rid}.md"

    # One collision decision, before any artifact is written (#528). Any
    # existing artifact for this ID -- including a partial set left by an
    # earlier failed run -- means the ID is occupied: campaign evidence is
    # append-only and a re-run takes a fresh ID (sim/README.md). So does a run
    # already stored under it. Campaigns up to 2026-12-22 also wrote
    # raw-logs/<id>/, so one on disk occupies its ID.
    legacy_logs_dir = mc_dir / "raw-logs" / rid
    for path in (samples_path, json_report_path, text_report_path, record_path, legacy_logs_dir,
                 *stored_run_files(root, f"{family}-mc", rid)):
        if path.exists():
            _id_occupied(rid, path)

    sample_doc = build_sample_doc(family, meta, reduced["measurements"], rid,
                                  nc_description, klt_ver, sha, pdk, key=key)
    samples_text = json.dumps(sample_doc, indent=2) + "\n"
    with TemporaryDirectory() as tmp:
        staged = Path(tmp) / "samples" / samples_path.name
        staged.parent.mkdir()
        staged.write_text(samples_text, encoding="utf-8")
        json_report, text_report = run_klt_yield(klt_bin_resolved, staged)

    # The record's per-corner tallies: usable and errored draws of the
    # mismatch batch and of the determinism control.
    per_corner_summary = []
    for cid in meta["corners"]:
        batches = reduced["batches"].get(cid, {})
        counts = {}
        det_values = set()
        for kind in ("mm", "ctrl"):
            if kind not in batches:  # declared as zero draws (_check_draws)
                continue
            ok = errored = 0
            for _i, results, errors in batches[kind]["samples"]:
                if errors or key not in results:
                    errored += 1
                else:
                    ok += 1
                    if kind == "ctrl":
                        det_values.add(results[key])
            counts[kind] = (ok, errored)

        det_distinct = sorted(det_values)
        per_corner_summary.append({
            "corner_id": cid,
            "mm_n_ok": counts.get("mm", (0, 0))[0],
            "mm_n_errored": counts.get("mm", (0, 0))[1],
            "det_n_ok": counts.get("ctrl", (0, 0))[0],
            "det_n_errored": counts.get("ctrl", (0, 0))[1],
            "det_distinct_values": det_distinct,
            "det_pinned": len(det_distinct) <= 1,
        })

    resolved_root = root.resolve()

    def relative_path(path: Path) -> str:
        return str(path.resolve().relative_to(resolved_root))

    summary = {
        "record_id": rid,
        "experiment": Path(exp_dir).name,
        "family": family,
        "key": key,
        "provenance": sample_doc["provenance"],
        "request_meta": {
            "corners": meta["corners"],
            "nc_mismatch_scale": meta["nc_mismatch_scale"],
            "nc_vdd": meta.get("nc_vdd"),
            "spiceinit_sha256": meta.get("spiceinit_sha256"),
        },
        "corners": per_corner_summary,
        "samples_path": relative_path(samples_path),
        "json_report_path": relative_path(json_report_path),
        "text_report_path": relative_path(text_report_path),
        "nc_infra_draws": [
            {"id": f.get("id"), "reason": f.get("reason")} for f in infra_accounted
        ],
        "klt_yield_exit_code": 0,  # run_klt_yield exits on any failure
        "git_sha": sha,
        "timestamp": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "author": AUTHOR,
    }
    record_text = render_mc_record(summary, json_report, text_report,
                                   supersedes, f"{rid} ({MINT_SCRIPT})")

    # The yield reports now cover the requested corners. Only the writer
    # that atomically reserves the ID may publish the artifacts (#528):
    # creating the samples file exclusively is the reservation, so a writer
    # that loses the race stops here and overwrites nothing.
    for d in (samples_dir, reports_dir, records_dir):
        d.mkdir(parents=True, exist_ok=True)
    try:
        with samples_path.open("x", encoding="utf-8") as handle:
            handle.write(samples_text)
    except FileExistsError:
        _id_occupied(rid, samples_path)
    json_report_path.write_text(json_report, encoding="utf-8")
    text_report_path.write_text(text_report, encoding="utf-8")
    record_path.write_text(record_text, encoding="utf-8")

    print(f"wrote {samples_path}")
    print(f"wrote {json_report_path}")
    print(f"wrote {text_report_path}")
    print(f"wrote {record_path}")
    print(f"record-id: {rid}")
    return record_path


def _id_occupied(rid: str, path: Path):
    raise SystemExit(
        f"record already exists: {path} -- record id {rid} is already used; "
        "record ids are <UTC-timestamp>-<sha>; re-run (or pass a fresh "
        "--record-id) so two records minted in the same second do not "
        "collide. Nothing was written."
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mc", help="mint one Monte Carlo campaign record + artifacts")
    m.add_argument("family", choices=sorted(MC_CLAIMS))
    m.add_argument("--request", required=True, type=Path)
    m.add_argument("--reduced", required=True, type=Path)
    m.add_argument("--supersedes", default="")
    m.add_argument("--record-id")
    m.add_argument("--klt", help="klt binary to run `klt yield` with (default: KLT env or PATH)")
    args = ap.parse_args(argv)

    mint_mc(args.family, args.request, args.reduced, args.supersedes,
            record_id=args.record_id, klt_bin=args.klt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
