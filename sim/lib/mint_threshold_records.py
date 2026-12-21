#!/usr/bin/env python3
"""Mint the threshold campaign's record tree under sim/<experiment>/mc/ (issue #856).

    mint_threshold_records.py --reduced <reduced.json>
                                 [--record-id ID] [--git-sha SHA] [--klt-version V]
                                 [--author agent-builder] [--timestamp ISO]

`threshold_campaign.py reduce` grades a deck report into per-draw outcomes;
this mints the evidence from a reduction whose `overall` is `recorded`:

    mc/samples/<id>[.<kind-suffix>].json   the `klt yield-threshold` records documents
    mc/yield-reports/<id>[...].json|txt    `klt yield-threshold` on each, verbatim
    mc/raw-logs/<id>/<corner>.log          one line per draw: level, sample, seed, outcome
    mc/raw-logs/<id>/summary.json          per-corner rollup and campaign metadata
    mc/records/<id>.md                     the append-only record

The fit is `klt yield-threshold`'s and nothing else is: a corner whose fit is
degenerate is written with its `fit.status` as `klt` reports it, never with a
number this minter made up, and a corner with no collected draws is written as
not collected. No estimate is pooled across corners and no threshold is
declared: the offset is recorded, not graded (no ratified limit exists).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deck_adapter as da  # noqa: E402
import threshold_campaign as tc  # noqa: E402

REPO_ROOT = da.REPO_ROOT

KIND_DOCS = (("mm", ""), ("nc", ".negative-control"), ("ctrl", ".determinism-control"))
KIND_LABEL = {"mm": "mismatch", "nc": "negative control", "ctrl": "determinism control"}


def short_git_sha(repo_root=REPO_ROOT):
    return subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def klt_version(klt="klt"):
    return subprocess.run([klt, "--version"], check=True, capture_output=True, text=True).stdout.strip()


def new_record_id(now=None, git_sha=None):
    now = now or dt.datetime.now(dt.UTC)
    return f"{now:%Y%m%d}-{now:%H%M%S}-{git_sha or short_git_sha()}", now


def run_yield_threshold(records_path, report_stem, yield_dir, klt="klt"):
    """`klt yield-threshold` over one records document, invoked from inside
    `yield_dir` with a report-relative samples path (the invocation shape
    `sim/README.md` "Provenance hygiene" pins for `klt yield`). Returns the
    parsed JSON report and the verbatim text."""
    rel = Path("..") / "samples" / Path(records_path).name
    json_run = subprocess.run(
        [klt, "yield-threshold", str(rel), "--format", "json"],
        cwd=yield_dir,
        check=False,
        capture_output=True,
        text=True,
    )
    text_run = subprocess.run(
        [klt, "yield-threshold", str(rel)],
        cwd=yield_dir,
        check=False,
        capture_output=True,
        text=True,
    )
    if json_run.returncode != 0 or text_run.returncode != 0:
        raise RuntimeError(
            f"klt yield-threshold failed on {rel} (exit {json_run.returncode}/"
            f"{text_run.returncode}): {json_run.stderr.strip()} {text_run.stderr.strip()}"
        )
    (yield_dir / f"{report_stem}.json").write_text(json_run.stdout)
    (yield_dir / f"{report_stem}.txt").write_text(text_run.stdout)
    return json.loads(json_run.stdout), text_run.stdout


def corner_spec(cid):
    """`ff_-40c_2.97v` -> `ff:-40:2.97`, the `--corner` text that names it."""
    process, temp, vdd = cid.split("_")
    return f"{process}:{temp.rstrip('c')}:{vdd.rstrip('v')}"


def fmt(x, nd=6):
    return "-" if x is None else f"{x:.{nd}g}"


def ci(lo, hi):
    if lo is None and hi is None:
        return "-"
    return f"[{fmt(lo)}, {fmt(hi)}]"


def ci_of(fit, name):
    """`[lower, upper]` of a fit's interval, `-` where the profile left it open."""
    box = (fit or {}).get(name) or {}
    return ci(box.get("lower"), box.get("upper"))


def fit_cells(report, corner_id):
    """`(fit, n_samples, errored)` for one corner of a `klt yield-threshold`
    JSON report, or three `None`s when the corner is absent."""
    for c in report.get("corners", []):
        if c["name"] == corner_id:
            return (
                c.get("fit") or {},
                c.get("n_samples"),
                (c.get("excluded") or {}).get("errored"),
            )
    return None, None, None


def fit_status(fit):
    return fit.get("status") if fit else "not collected"


def gof_p(report, corner_id):
    for c in report.get("corners", []):
        if c["name"] == corner_id:
            g = c.get("goodness_of_fit") or {}
            return g.get("p_value")
    return None


def intervals_disjoint(first, second):
    """An open end cannot establish separation, but the opposite pair still can."""
    for left, right in ((first, second), (second, first)):
        upper, lower = left.get("upper"), right.get("lower")
        if upper is not None and lower is not None and math.isfinite(upper) and math.isfinite(lower) and upper < lower:
            return True
    return False


def control_verdict(nom_fit, nc_fit):
    """How the negative control compares with the nominal fit at one corner.

    The control draws mismatch at `k` times the PDK sigma, so its fitted
    sigma is expected near `k` times the nominal's. `detected` requires the
    two profile-likelihood sigma intervals to be disjoint, or the two mu
    intervals to be; a point estimate that merely looks worse is not enough.
    """
    if not nom_fit or not nc_fit or nom_fit.get("status") != "ok" or nc_fit.get("status") != "ok":
        return "no fit", None
    ratio = (nc_fit["sigma"] / nom_fit["sigma"]) if nom_fit.get("sigma") else None
    ns, cs = nom_fit.get("sigma_ci") or {}, nc_fit.get("sigma_ci") or {}
    nm, cm = nom_fit.get("mu_ci") or {}, nc_fit.get("mu_ci") or {}
    if intervals_disjoint(ns, cs):
        return "detected (sigma)", ratio
    if intervals_disjoint(nm, cm):
        return "detected (mean)", ratio
    return "not detected", ratio


def control_text(verdict, ratio):
    """The record's verdict cell: `detected (sigma x3.00)`, `detected (mean, sigma
    x1.00)`, `not detected (sigma x1.00)` or `no fit`."""
    if verdict == "no fit":
        return "no fit"
    if verdict == "not detected":
        return verdict if ratio is None else f"{verdict} (sigma x{ratio:.2f})"
    decision, kind = verdict.split(" (")
    kind = kind.rstrip(")")
    return f"{decision} (sigma x{ratio:.2f}{'' if kind == 'sigma' else ', mean shift'})"


def determinism(result_corner):
    """`(pattern, unanimous_levels, level count)` for a corner's ctrl batch.

    `pattern` holds one character per level: the unanimous decision (`0`/`1`)
    or `?` when its draws disagree or errored.
    """
    levels = result_corner["kinds"].get("ctrl", {}).get("levels", [])
    pattern, unanimous = "", 0
    for level in levels:
        outs = {d["outcome"] for d in level["samples"]}
        if len(outs) == 1 and None not in outs:
            pattern += "1" if True in outs else "0"
            unanimous += 1
        else:
            pattern += "?"
    return pattern, unanimous, len(levels)


def fit_status_line(report):
    """The record's status line for one `klt yield-threshold` report: the
    tool declares no run-level status without `limits`, so this counts the
    corners whose fit returned an estimate."""
    corners = report.get("corners") or []
    statuses = [(c.get("fit") or {}).get("status") for c in corners]
    kinds = ", ".join(f"{k} at {statuses.count(k)}/{len(corners)}" for k in sorted(set(statuses), key=str))
    return f"no limits declared, {kinds} corners"


GOF_FLAG = 0.01


def gof_notes(report):
    """One paragraph per corner with `gof p` below `GOF_FLAG`: which level
    drives the Pearson statistic, and what the counts support without the
    probit (the model-free fallback)."""
    notes = []
    for c in report.get("corners") or []:
        gof, fit = c.get("goodness_of_fit") or {}, c.get("fit") or {}
        p_value, levels = gof.get("p_value"), c.get("levels") or []
        if p_value is None or p_value >= GOF_FLAG or fit.get("status") != "ok" or not levels:
            continue
        terms = []
        for lv in levels:
            p = 0.5 * math.erfc(-(lv["stimulus"] - fit["mu"]) / (fit["sigma"] * math.sqrt(2)))
            var = lv["n"] * p * (1 - p)
            if var > 0:
                terms.append(((lv["high"] - lv["n"] * p) ** 2 / var, lv, lv["n"] * p))
        term, worst, expected = max(terms, key=lambda t: t[0])
        below = [lv["stimulus"] for lv in levels if lv["ci"][1] < 0.5]
        above = [lv["stimulus"] for lv in levels if lv["ci"][0] > 0.5]
        bracket = (
            f"the 50 % point lies between {max(below):g} V and {min(above):g} V"
            if below and above and max(below) < min(above)
            else "the levels do not bracket the 50 % point"
        )
        mixed = ", ".join(f"{lv['stimulus']:g} V: {lv['high']}/{lv['n']}" for lv in levels if 0 < lv["high"] < lv["n"])
        reliability = "" if gof.get("reliable", True) else " `klt` marks this p-value unreliable."
        notes.append(
            f"**`{c['name']}`** (`gof p` {fmt(p_value, 3)}).{reliability} The {worst['stimulus']:g} V level "
            f"contributes {term:.2f} of the {gof['pearson_chi2']:.2f} Pearson statistic: {worst['high']}/{worst['n']} "
            f"decided high where the fitted probit expects {expected:.3g}. Levels with mixed decisions: {mixed}. "
            f"Without assuming a distribution (per-level Clopper-Pearson 95 % intervals), {bracket}. "
            "That bracket is what this corner supports on its own; its `mu`, `sigma`, their intervals and its "
            "negative-control ratio are properties of the probit model, which these counts do not confirm."
        )
    return notes


def reproduce_commands(family, cids, levels, meta, klt_ver):
    """The campaign's commands: one batch-set member per process corner (a
    single request of the whole matrix does not fit the fleet's job ceiling
    at the sizes this campaign runs), reduced per member, merged, minted."""
    members = {}
    for cid in cids:
        members.setdefault(cid.split("_")[0], []).append(cid)
    level_args = " ".join("--level " + lv["text"] for lv in levels)
    lines = []
    for name, group in members.items():
        resubmit = " --resubmit-member" if len(group) == 1 else ""
        lines.append(
            f"python3 sim/lib/threshold_campaign.py build {family}{resubmit} \\\n"
            f"  {' '.join('--corner ' + corner_spec(c) for c in group)} \\\n"
            f"  {level_args} \\\n"
            f"  --seed {meta['base_seed']} --n {meta['n_mismatch']} --n-control {meta['n_determinism_control']} "
            f"--n-nc {meta['n_negative_control']} --nc-mismatch-scale {meta['nc_mismatch_scale']:g} \\\n"
            f"  --stage-dir <scratch>/{name} --request-out <scratch>/{name}/{name}.request.json"
        )
    requests = " ".join(f"<scratch>/{n}/{n}.request.json" for n in members)
    lines.append(
        f"klt sim --batch-set {requests} \\\n"
        "  --backend batch --max-workers 2 --wait-for-capacity 600 -o <out> --format json"
    )
    for name in members:
        lines.append(
            f"python3 sim/lib/threshold_campaign.py reduce <scratch>/{name}/{name}.request.json "
            f"<out>/{name}/report.json \\\n  --outdir <out>/{name} --json-out <receipt>/{name}.json"
        )
    reductions = " ".join(f"<receipt>/{n}.json" for n in members)
    lines.append(f"python3 sim/lib/threshold_campaign.py merge {reductions} --json-out <receipt>/reduced.json")
    lines.append(
        f'python3 sim/lib/mint_threshold_records.py --reduced <receipt>/reduced.json --klt-version "{klt_ver}"'
    )
    return "\n".join(lines)


def mint(
    reduced,
    exp_dir,
    yield_dir,
    raw_dir,
    records_dir,
    samples_dir,
    *,
    record_id,
    timestamp,
    git_sha,
    author,
    expected_klt_ver=None,
    klt="klt",
    submit_note="",
):
    if reduced.get("overall") != "recorded":
        raise SystemExit(
            f"refusing to mint from a reduction whose overall is {reduced.get('overall')!r}: "
            "resolve the coverage errors / infra failures first"
        )
    meta = reduced["provenance"]
    pdk = meta.get("pdk")
    if (
        not pdk
        or pdk.get("variant") != da.PDK_VARIANT
        or "version" not in pdk
        or pdk["version"] not in (None, tc.PDK_PIN)
    ):
        raise SystemExit("missing or unexpected executed PDK identity; reduce the original run again")
    # the record attributes the fits to the executable that makes them; a
    # recipe's version is an expectation to check, never the value recorded
    klt_ver = klt_version(klt)
    if expected_klt_ver is not None and expected_klt_ver != klt_ver:
        raise SystemExit(
            f"klt version mismatch: expected {expected_klt_ver!r}, but {klt!r} reports {klt_ver!r}; "
            "nothing written (select that version with --klt, or drop --klt-version to record this one)"
        )
    pdk_revision = f"open_pdks `{pdk['version']}`" if pdk["version"] else "open_pdks revision unverified"
    family = reduced["family"]
    fam = tc.THRESHOLD_FAMILIES[family]
    for d in (yield_dir, raw_dir, records_dir, samples_dir):
        d.mkdir(parents=True, exist_ok=True)
    if any((records_dir / f"{record_id}.md").exists() for _ in (0,)):
        raise SystemExit(f"record {record_id} already exists; records are append-only")

    reports, texts = {}, {}
    for kind, suffix in KIND_DOCS:
        doc = tc.records_document(reduced, kind)
        samples_path = samples_dir / f"{record_id}{suffix}.json"
        samples_path.write_text(json.dumps(doc, indent=1) + "\n")
        reports[kind], texts[kind] = run_yield_threshold(samples_path, f"{record_id}{suffix}", yield_dir, klt)

    # per-draw raw logs: one file per corner, one line per draw in sample order
    for c in reduced["corners"]:
        lines = []
        for kind, _s in KIND_DOCS:
            body = c["kinds"].get(kind)
            if body is None:
                continue
            sw = {"mm": 1, "ctrl": 0, "nc": meta["nc_mismatch_scale"]}[kind]
            lines.append(f"=== corner {c['corner_id']} -- {KIND_LABEL[kind]} samples (sw_stat_mismatch={sw:g}) ===")
            for level in body["levels"]:
                for d in level["samples"]:
                    tail = (
                        f"RESULT: {reduced['key']} = {1 if d['outcome'] else 0}"
                        if d["outcome"] is not None
                        else f"RESULT-ERROR: {d['error']}"
                    )
                    lines.append(
                        f"level {level['level_index']} stimulus={level['stimulus']:g} V "
                        f"sample {d['index']} seed={d['seed']}: {tail}"
                    )
        (raw_dir / f"{c['corner_id']}.log").write_text("\n".join(lines) + "\n")

    corners_out, rows, det_rows, nc_rows = [], [], [], []
    collected_by_id = {c["corner_id"]: c for c in reduced["corners"]}
    cids = list(fam["corners"]) + [cid for cid in collected_by_id if cid not in fam["corners"]]
    for cid in cids:
        c = collected_by_id.get(cid)
        if c is None:
            corners_out.append({"corner_id": cid, "collected": False})
            rows.append(f"| `{cid}` | not collected | - | - | - | - | - | - | - | - |")
            det_rows.append(f"| `{cid}` | not collected | - | - | - |")
            nc_rows.append(f"| `{cid}` | not collected | - | - | - | - | - | - |")
            continue
        mm_fit, mm_n, mm_err = fit_cells(reports["mm"], cid)
        nc_fit, nc_n, nc_err = fit_cells(reports["nc"], cid)
        verdict, ratio = control_verdict(mm_fit, nc_fit)
        pattern, unanimous, n_levels = determinism(c)
        det_ok = n_levels > 0 and unanimous == n_levels
        n_mm = sum(len(lv["samples"]) for lv in c["kinds"].get("mm", {}).get("levels", []))
        collected = c["kinds"].get("mm") is not None and mm_fit is not None
        entry = {
            "corner_id": cid,
            "n_mismatch_draws": n_mm,
            "n_fit": mm_n,
            "n_errored": mm_err,
            "fit": mm_fit,
            "goodness_of_fit_p": gof_p(reports["mm"], cid),
            "determinism_control": {
                "pattern": pattern,
                "unanimous_levels": unanimous,
                "levels": n_levels,
                "deterministic": det_ok,
            },
            "negative_control": {
                "n_fit": nc_n,
                "n_errored": nc_err,
                "fit": nc_fit,
                "verdict": verdict,
                "sigma_ratio": ratio,
            },
        }
        corners_out.append(entry)
        if not collected:
            rows.append(f"| `{cid}` | not collected | - | - | - | - | - | - | - | - |")
        else:
            rows.append(
                f"| `{cid}` | {mm_n} | {mm_err} | {fmt(mm_fit.get('mu'))} | {ci_of(mm_fit, 'mu_ci')} "
                f"| {fmt(mm_fit.get('sigma'))} | {ci_of(mm_fit, 'sigma_ci')} "
                f"| {mm_fit.get('status')} | {fmt(gof_p(reports['mm'], cid), 3)} "
                f"| {control_text(verdict, ratio)} |"
            )
        det_rows.append(
            f"| `{cid}` | {n_levels} levels | {unanimous}/{n_levels} | `{pattern}` | "
            f"{'PINNED' if det_ok else 'NOT DETERMINISTIC'} |"
        )
        if nc_fit and nc_fit.get("status") == "ok":
            nc_rows.append(
                f"| `{cid}` | {nc_n} | {nc_err} | {fmt(nc_fit.get('mu'))} | "
                f"{ci_of(nc_fit, 'mu_ci')} | "
                f"{fmt(nc_fit.get('sigma'))} | "
                f"{ci_of(nc_fit, 'sigma_ci')} | {control_text(verdict, ratio)} |"
            )
        else:
            nc_rows.append(f"| `{cid}` | {nc_n} | {nc_err} | - | - | - | - | no fit ({fit_status(nc_fit)}) |")

    # the table shows the planned matrix; the recorded request and replay
    # commands name only the corners that ran
    run_cids = [cid for cid in cids if cid in collected_by_id]
    levels_txt = ", ".join(f"{lv['stimulus']:g}" for lv in reduced["levels"])
    n_collected = len(collected_by_id)
    notes = "".join(f"\n\n{note}" for note in gof_notes(reports["mm"]))
    nc_scale = meta["nc_mismatch_scale"]
    counts = (
        meta["n_mismatch"],
        meta["n_determinism_control"],
        meta["n_negative_control"],
    )
    summary = {
        "record_id": record_id,
        "experiment": Path(exp_dir).name,
        "family": family,
        "key": reduced["key"],
        "quantity": fam["quantity"],
        "provenance": {
            "record_id": record_id,
            "testbench": meta["testbench"],
            "testbench_sha256": meta["testbench_sha256"],
            "composed_deck_sha256": meta["composed_deck_sha256"],
            "staged_inputs": meta.get("staged_inputs", []),
            "seed": meta["base_seed"],
            "seed_derivation": "sha256(base_seed:corner_id:kind-level_tag:sample_index), truncated to a positive 31-bit integer",
            "levels": [lv["stimulus"] for lv in reduced["levels"]],
            "n_mismatch": counts[0],
            "n_determinism_control": counts[1],
            "n_negative_control": counts[2],
            "negative_control_description": f"known-bad variant: sw_stat_mismatch={nc_scale:g} "
            f"({nc_scale:g}x the PDK's per-instance Vt/current-factor mismatch sigma)",
            "corners": run_cids,
            "spec_limits": "none: no ratified offset threshold exists; recorded, not graded",
            "mismatch": {
                "switch": "sw_stat_mismatch",
                "model_file": "libs.tech/ngspice/sm141064.ngspice",
                "mechanism": "delvto='mis_vth*sw_stat_mismatch' / mulu0='1-mis_k*sw_stat_mismatch' per nfet_03v3/pfet_03v3 instance",
                "seeding": ".options seed=<derived>, one independent ngspice invocation per draw",
            },
            "pdk": {**pdk, "source": "executed corner.inc model path", "project_pin": tc.PDK_PIN},
            "klt_version": klt_ver,
            "git_sha": git_sha,
            "engine_environment": "pinned run-directory .spiceinit staged per deck unit (issue #338; spec/environment-pin-decision.md)",
            "spiceinit_sha256": meta["spiceinit_sha256"],
        },
        "request_meta": {
            "corners": run_cids,
            "levels": [lv["stimulus"] for lv in reduced["levels"]],
            "nc_mismatch_scale": nc_scale,
        },
        "corners": corners_out,
    }
    summary["yield_threshold_status"] = {k: fit_status_line(reports[k]) for k in reports}
    (raw_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    tb_rel = meta["testbench"]
    reproduce = reproduce_commands(family, run_cids, reduced["levels"], meta, klt_ver)
    mc_rel = f"{exp_dir}/mc"
    yts = summary["yield_threshold_status"]
    record = (
        f"""# MC/threshold record `{record_id}`

- **Record ID**: `{record_id}`
- **Kind**: Monte Carlo mismatch campaign + `klt yield-threshold` probit fit (statistical evidence, klayout-tools `docs/design-evidence-tiers.md` item 6, for a decision whose offset is never observed directly)
- **Claim**: {fam["quantity"]} (Monte Carlo device mismatch, combined with the ratified 9-corner PVT subset). Decision row 6 of `spec/periphery-architecture.md`; **recorded, not graded**: no ratified offset threshold exists and this record adds none
- **Testbench**: `{tb_rel}`
- **Netlist provenance**: schematic (the committed `design/netlist/io_slice.spice`, staged unmodified; no layout-extracted parasitics)
- **Corner matrix run**: {n_collected} of {len(cids)} planned corner points collected, from `spec/sram.md`'s ratified process x temperature x voltage set ({", ".join(f"`{c}`" for c in cids)}) -- the same deliberate Monte Carlo subset the three bitcell campaigns use (`sim/README.md` "Which corners, and why not all of them"). MC results **combine with**, and never replace, the deterministic corner records
- **Statistical convention**: Monte Carlo, per-instance device mismatch only (`sw_stat_mismatch=1`; `delvto='mis_vth*sw_stat_mismatch'` / `mulu0='1-mis_k*sw_stat_mismatch'` per nfet_03v3/pfet_03v3 instance). Global/process variation is carried by the corner axis, not resampled -- each corner is its own population and no estimate is pooled across corners
- **Stimulus**: an imposed differential `s = V(mblb) - V(mbl)` at `s_en`, at {len(reduced["levels"])} levels ({levels_txt} V), the higher line at VDD and common mode `VDD - |s|/2`; the fitted threshold `mu` is the input-referred offset (the differential that flips the decision) and `sigma` its mismatch-driven spread
- **Seed**: `{meta["base_seed"]}` (base). Per-draw seed = sha256(base_seed:corner_id:kind-level:sample_index), truncated to a positive 31-bit integer; delivered to ngspice as `.options seed=<derived>`, one independent ngspice invocation per draw
- **Sample count**: {counts[0]} mismatch draws per corner and level, {counts[1]} determinism-control draws per corner and level, {counts[2]} negative-control draws per corner and level
- **Spec limits**: none. `spec/sram.md` ratifies no sense-amp offset row; `klt yield-threshold` is run without `--target-error-rate` or `limits`, so it fits and reports, never grades
- **PDK**: `{pdk["variant"]}`, {pdk_revision} (executed model path; project pin `{tc.PDK_PIN}`) -- **`klt`**: `{klt_ver}` -- **git**: `{git_sha}`
- **Engine environment**: pinned run-directory .spiceinit staged per deck unit (issue #338; spec/environment-pin-decision.md); `.spiceinit` sha256 `{meta["spiceinit_sha256"]}`
- **`klt yield-threshold` status**: mismatch `{yts["mm"]}`, negative control `{yts["nc"]}`, determinism control `{yts["ctrl"]}`
- **Timestamp / author**: {timestamp} / {author}
- **Supersedes**: (none; first record for this claim)

## Per-corner result (verbatim from the `klt yield-threshold` JSON report)

| Corner | N used | errored | mu (V) | mu 95% CI (V) | sigma (V) | sigma 95% CI (V) | fit | gof p | negative control |
|---|---|---|---|---|---|---|---|---|---|
"""
        + "\n".join(rows)
        + f"""

`mu` and `sigma` are the maximum-likelihood probit fit of `P(decided high | s) = Phi((s - mu) / sigma)`; the intervals are profile-likelihood (the threshold is never observed directly, so no sample-standard-deviation interval applies). `errored` counts draws excluded from the fit (a draw whose pair had not resolved to VDD/4 at the sample); `N used` is what the fit saw. `gof p` is the Pearson chi-square goodness-of-fit p-value; `klt yield-threshold` flags it unreliable when an expected count falls below 5 (see the verbatim reports below). A small `gof p` says the counts disagree with the fitted probit, not why; corners below {GOF_FLAG:g} are examined below."""
        + notes
        + """

## Determinism control (mismatch off)

With `sw_stat_mismatch=0` no draw is random, so at every level the draws must agree; `pattern` is the agreed decision per level in rising stimulus order (`0` low, `1` high, `?` draws disagree or errored). A corner is PINNED when every level is unanimous. The pattern also shows the mismatch-free threshold: the step from `0` to `1` is the systematic offset the shipped slice carries before any mismatch is drawn.

| Corner | levels | unanimous | pattern | verdict |
|---|---|---|---|---|
"""
        + "\n".join(det_rows)
        + f"""

## Negative control

Deliberate defect: **known-bad variant: sw_stat_mismatch={nc_scale:g} ({nc_scale:g}x the PDK's per-instance Vt/current-factor mismatch sigma)**, same corners and levels, drawn with its own reproducibly-derived seeds and fitted by the same `klt yield-threshold` call. A mismatch-scaled latch is expected to show about {nc_scale:g}x the nominal `sigma`. `detected` requires the control's profile-likelihood interval for `sigma` (or for `mu`) to lie entirely outside the nominal's; a point estimate that merely looks worse is not enough.

| Corner | N used | errored | mu (V) | mu 95% CI (V) | sigma (V) | sigma 95% CI (V) | verdict |
|---|---|---|---|---|---|---|---|
"""
        + "\n".join(nc_rows)
        + f"""

## Bench conditions

- **DUT**: the committed `io_slice`, so the sense latch `XXsa` sees the loading it ships with on `mbl`/`mblb`: four `tg_mux` gates per line, the `wdrv` output devices and the `Q`-flop input. Column selects are off and the `bl*`/`blb*` pins sit at VDD, the state of the unselected columns during an access; the selected column's bit-line capacitance is **absent** (that load is issue #851's).
- **Common mode**: `VDD - |s|/2` (the higher line at VDD).
- **Control phase, as the committed control block gives it** (`design/netlist/sram_ctrl.spice`): `eqn = wl_en_n = ~wl_en` and `s_en = wl_en & delay(wl_en) & read`, so the latch pull-ups `XMPE1`/`XMPE2` are **on** before `s_en` rises and for the whole `s_en` window, releasing as `s_en` falls. The bench drives `s_en` 0 -> VDD at t = 0 and back to 0 at 2 ns, and `eqn` 0 V until 2 ns then VDD, with 100 ps linear edges from ideal sources.
- **Strobe**: 2 ns, the smallest `rd_sen_width` in the committed control record `sim/macro-smoke/records/20261018-082301-37ba562.md` (2.04 ns), so the decision window is the shortest the shipped control gives at any corner.
- **Sample**: the decision is read 50 ps before `s_en` falls (`mblb` high = decided high).

## Limits

- The mean `mu` is not a pure mismatch figure: the shipped slice loads `mbl` with the `Q`-flop input and `mblb` with nothing, so the common-mode discharge that follows `s_en` lags on `mbl` and tilts every draw the same way. That systematic offset scales with the asymmetric share of each line's capacitance; with an array bit line attached (#851) the share is smaller. `sigma` is the mismatch-driven quantity; `mu` is the shipped circuit's offset under this bench's loading.
- The strobe edges are ideal 100 ps sources, not the `inv_x8` drivers and their wiring; the tail node starts from its operating-point voltage.
- Schematic level, `io_slice` loading only; no wire RC, no layout parasitics, no systematic offset from layout asymmetry.
- A probit fit assumes a normal CDF in the stimulus; read `gof p` beside every row.
- #851's bit-line differential record was not on `main` at `{git_sha}`, so no differential is quoted beside `sigma`.

## Links

- Records documents: [`{mc_rel}/samples/{record_id}.json`](../samples/{record_id}.json), [`{record_id}.negative-control.json`](../samples/{record_id}.negative-control.json), [`{record_id}.determinism-control.json`](../samples/{record_id}.determinism-control.json)
- `klt yield-threshold` JSON reports: [`{mc_rel}/yield-reports/{record_id}.json`](../yield-reports/{record_id}.json), [`{record_id}.negative-control.json`](../yield-reports/{record_id}.negative-control.json), [`{record_id}.determinism-control.json`](../yield-reports/{record_id}.determinism-control.json)
- `klt yield-threshold` text reports: [`{mc_rel}/yield-reports/{record_id}.txt`](../yield-reports/{record_id}.txt), [`{record_id}.negative-control.txt`](../yield-reports/{record_id}.negative-control.txt), [`{record_id}.determinism-control.txt`](../yield-reports/{record_id}.determinism-control.txt)
- Per-draw raw logs: [`{mc_rel}/raw-logs/{record_id}`](../raw-logs/{record_id})
- Bench and campaign description: [`{exp_dir}/README.md`](../../README.md)

## Reproduce

One `klt sim --batch-set` member per process, each reduced against its own request and then merged.

```bash
{reproduce}
```

{submit_note}

Minted by `sim/lib/mint_threshold_records.py`; grading by `threshold_campaign.py reduce` (deck bytes and per-unit seeds asserted by the reducer; exit 0 is never a PASS).

## `klt yield-threshold` text report, mismatch batch (verbatim)

```
{texts["mm"].rstrip()}
```

## `klt yield-threshold` text report, negative control (verbatim)

```
{texts["nc"].rstrip()}
```

## `klt yield-threshold` text report, determinism control (verbatim)

```
{texts["ctrl"].rstrip()}
```
"""
    )
    (records_dir / f"{record_id}.md").write_text(record)
    return record_id, summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--reduced", required=True)
    ap.add_argument("--record-id")
    ap.add_argument("--timestamp")
    ap.add_argument("--git-sha")
    ap.add_argument("--klt-version", help="require --klt to report this version; refuse to mint otherwise")
    ap.add_argument("--author", default="agent-builder")
    ap.add_argument("--klt", default="klt")
    ap.add_argument(
        "--submit-note",
        default="",
        help="paragraph for the Reproduce section on how the campaign was submitted (batch-set members, merges)",
    )
    args = ap.parse_args(argv)

    reduced = json.loads(Path(args.reduced).read_text())
    now = dt.datetime.now(dt.UTC)
    git_sha = args.git_sha or short_git_sha()
    record_id, now = (args.record_id, now) if args.record_id else (*new_record_id(now, git_sha),)
    timestamp = args.timestamp or f"{now:%Y-%m-%dT%H:%M:%SZ}"
    family = reduced["family"]
    exp_rel = tc.THRESHOLD_FAMILIES[family]["exp_dir"]
    exp_dir = REPO_ROOT / exp_rel
    rid, _summary = mint(
        reduced,
        exp_rel,
        exp_dir / "mc" / "yield-reports",
        exp_dir / "mc" / "raw-logs" / record_id,
        exp_dir / "mc" / "records",
        exp_dir / "mc" / "samples",
        record_id=record_id,
        timestamp=timestamp,
        git_sha=git_sha,
        author=args.author,
        expected_klt_ver=args.klt_version,
        klt=args.klt,
        submit_note=args.submit_note,
    )
    print(f"minted {exp_rel}/mc/records/{rid}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
