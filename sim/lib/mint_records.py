#!/usr/bin/env python3
"""Mint the append-only record of a graded Monte Carlo mismatch campaign.

    mint_records.py mc <family> --request REQUEST.json --reduced REDUCED.json
                    [--supersedes TEXT] [--klt KLT] [--record-id ID]

REQUEST is what `deck_adapter.py mc-build` wrote and REDUCED is its `mc-reduce
--json-out` grading. Four files go under the family's `mc/` directory: the
sample set, both `klt yield` reports on it, and the record. Each draw's seed,
and the reason a draw has no value, stay in REDUCED, which is stored with the
run (sim/README.md, "Running a campaign").

Nothing is written unless all of these hold:

* the request and the grading are for this family, with no coverage error;
* the grading has every draw the request declares, each with its seed;
* a deck that failed to run belongs to a negative-control draw that is counted
  as errored: a lost mismatch or determinism draw refuses;
* the PDK is the pinned one, and the git sha and klt version resolve;
* `klt yield` succeeds in both formats and reports every corner;
* no file of this record exists yet, and no stored run has its ID.

Every path written is repo-relative, and the PDK is named by variant and
version (#109). Corner records are `mint_corner_records.py`'s.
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

import deck_adapter  # noqa: E402
import mint_corner_records as mcr  # noqa: E402
from corner_matrix import corner_axes  # noqa: E402
from mint_corner_records import klt_version, pdk_identity, stored_run_files  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO_ROOT = find_repo_root(Path(__file__))

MC_CLAIMS = {
    family: f"spec/sram.md Characterization -- {quantity} (Monte Carlo device mismatch, "
            "combined with the ratified 9-corner PVT matrix)"
    for family, quantity in (
        ("read-snm", "read SNM"),
        ("hold-snm", "hold SNM"),
        ("write-margin", "write margin, as write trip voltage"),
    )
}

SPEC_LIMITS_SOURCE = (
    "spec/sram.md 'Characterization' -- read SNM / hold SNM / write margin "
    "must be strictly positive at every corner"
)


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:.6g}" if isinstance(value, float) else str(value)


def build_provenance(family, key, meta, rid, klt_ver, sha, pdk) -> dict:
    """The `provenance` block of the sample-set document. The record quotes it."""
    scale, nc_vdd = meta["nc_mismatch_scale"], meta.get("nc_vdd")
    defect = (f"known-bad variant: sw_stat_mismatch={scale:g} ({scale:g}x the PDK's per-instance "
              "Vt/current-factor mismatch sigma)")
    if nc_vdd is not None:
        defect += f", VDD={nc_vdd} V (below spec/sram.md's ratified 2.97 V minimum)"
    return {
        "record_id": rid,
        "claim": MC_CLAIMS[family],
        "testbench": meta["testbench"],
        "key": key,
        "seed": meta["base_seed"],
        "n_mismatch": meta["n_mismatch"],
        "n_determinism_control": meta["n_determinism_control"],
        "n_negative_control": meta["n_negative_control"],
        "negative_control_description": defect,
        "corners": meta["corners"],
        "spec_limits": {"min": 0.0, "source": SPEC_LIMITS_SOURCE},
        "mismatch": {
            "switch": "sw_stat_mismatch",
            "model_file": pdk["model_file_rel"],
            "mechanism": "delvto='mis_vth*sw_stat_mismatch' / mulu0='1-mis_k*sw_stat_mismatch' "
                         "per nfet_03v3/pfet_03v3 instance",
            "seeding": ".options seed=<derived>, one independent ngspice invocation per sample",
            "seed_derivation": "sha256(base_seed:corner_id:kind:sample_index), truncated to a positive "
                               "31-bit integer",
        },
        "pdk": {
            "variant": pdk["variant"],
            "version": pdk["version"],
            "source": "sim/lib/pdk_env.sh resolution (GF180_PDK_PATH / PDK_ROOT+PDK / standard install prefix)",
        },
        "klt_version": klt_ver,
        "git_sha": sha,
        "engine_environment": "pinned run-directory .spiceinit staged per deck unit (issue #338; "
                              "spec/environment-pin-decision.md)",
    }


def run_klt_yield(klt: str, samples: Path) -> tuple[str, str]:
    """The (JSON, text) `klt yield` reports on `samples`, or exit if either fails.

    The caller stages samples/<name>.json in scratch. klt runs in a sibling
    yield-reports/, so the path it prints is right for the published files."""
    reports = samples.parent.parent / "yield-reports"
    reports.mkdir()
    outputs = []
    for fmt in ("json", "text"):
        proc = subprocess.run([klt, "yield", os.path.relpath(samples, reports), "--format", fmt],
                              cwd=reports, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise SystemExit(f"klt yield --format {fmt} exited {proc.returncode}: "
                             f"{proc.stderr.strip() or proc.stdout.strip()}")
        outputs.append(proc.stdout)
    return outputs[0], outputs[1]


def _yield_payload(json_report: str) -> tuple[dict, dict]:
    """The report's payload, and its measurements by name."""
    try:
        doc = json.loads(json_report)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"invalid klt yield JSON: {exc}") from exc
    payload = doc.get("payload", doc) if isinstance(doc, dict) else None
    measurements = payload.get("measurements") if isinstance(payload, dict) else None
    if not isinstance(measurements, list):
        raise SystemExit("klt yield JSON lacks a measurements list")
    if not all(isinstance(m, dict) and isinstance(m.get("name"), str) for m in measurements):
        raise SystemExit("klt yield JSON contains an unnamed measurement")
    return payload, {m["name"]: m for m in measurements}


def _yield_row(cid, draws, m) -> str:
    """One corner of the record's result table, from its `klt yield` measurement `m`."""
    def get(*path):
        value = m
        for name in path:
            value = (value or {}).get(name)
        return _fmt(value)

    ok, errored = draws
    return (f"| `{cid}` | {len(ok)} | {errored} | {get('distribution', 'mean')} | {get('distribution', 'stddev')} "
            f"| {get('yield', 'empirical', 'confidence_interval', 'low')} | {get('capability', 'cpk')} "
            f"| {get('capability', 'sigma_to_spec')} | {get('sample_size', 'verdict')} "
            f"| {(m.get('negative_control') or {}).get('verdict', 'none declared')} |")


def _control_row(cid, draws) -> str:
    """One corner of the determinism table. Only one repeated value is PINNED."""
    ok, errored = draws
    distinct = sorted(set(ok))
    return (f"| `{cid}` | {len(ok)} | {errored} | {', '.join(map(_fmt, distinct)) or '(none)'} "
            f"| {'PINNED' if len(distinct) == 1 else '**NOT PINNED**'} |")


def render_mc_record(family, meta, prov, tallies, infra_count, json_report, text_report,
                     supersedes, now) -> str:
    """The record's Markdown. `tallies` is {corner id: {kind: (usable values, errored count)}}."""
    payload, by_name = _yield_payload(json_report)
    rows = []
    for cid, tally in tallies.items():
        name = f"{prov['key']}@{cid}"
        if name not in by_name:
            raise SystemExit(f"klt yield JSON lacks the requested measurement {name!r}")
        rows.append(_yield_row(cid, tally["mm"], by_name[name]))
    rid, mismatch, axes = prov["record_id"], prov["mismatch"], corner_axes()
    exp_rel = deck_adapter.FAMILIES[family][0]
    exp = Path(exp_rel).name
    nl = "\n"
    infra_note = (
        f"\n- **Transport grading note**: {infra_count} known-bad negative-control draw(s) aborted the engine "
        "before producing their declared sweep output (reducer: `declared outputs missing`); each is accounted "
        "as one of the errored negative-control draws counted above. No mismatch or determinism-control draw is "
        "implicated." if infra_count else "")
    control_note = (
        f"Deliberate defect: **{prov['negative_control_description']}**, drawn with its own independent, "
        "reproducibly-derived seeds and analysed by `klt yield` against the *same* spec limits as the nominal "
        "measurement. A `detected` verdict means the control's empirical yield is lower **and** its exact "
        "(Clopper-Pearson) confidence interval does not overlap the nominal's -- i.e. these statistics "
        "demonstrably do detect a degraded design, rather than being assumed to."
        if prov["n_negative_control"] > 0 else
        "None declared for this campaign -- `klt yield` flags that with a run-level warning (see below).")
    nc_vdd = f" --nc-vdd {meta['nc_vdd']}" if meta.get("nc_vdd") is not None else ""
    return f"""\
# MC/yield record `{rid}`

- **Record ID**: `{rid}`
- **Kind**: Monte Carlo mismatch campaign + `klt yield` report (statistical evidence, klayout-tools `docs/design-evidence-tiers.md` item 6)
- **Claim**: {prov['claim']}
- **Testbench**: `{prov['testbench']}`
- **Netlist provenance**: schematic (this repo has not yet produced an extracted netlist; a post-layout re-run \
would record `extracted` here and reference this record via **Supersedes**)
- **Corner matrix run**: {len(tallies)} corner points from `spec/sram.md`'s ratified process x temperature x \
voltage set ({', '.join(f'`{cid}`' for cid in tallies)}) -- a deliberate Monte Carlo subset, chosen per \
`sim/README.md` "Which corners, and why not all of them". MC results **combine with**, and never replace, the \
deterministic corner records under `sim/{exp}/records/`, which sweep that set exhaustively.
- **Statistical convention**: Monte Carlo, per-instance device mismatch only (`{mismatch['switch']}=1`; \
`{mismatch['mechanism']}`). Global/process variation is carried by the corner axis, not resampled -- so each \
corner is its own population and no estimate is pooled across corners.
- **Seed**: `{prov['seed']}` (base). Per-sample seed = {mismatch['seed_derivation']}; delivered to ngspice as \
`{mismatch['seeding']}`.
- **Sample count**: {prov['n_mismatch']} mismatch samples per corner, {prov['n_determinism_control']} \
determinism-control samples per corner, {prov['n_negative_control']} negative-control samples per corner.
- **Spec limits**: `min = {prov['spec_limits']['min']}` V -- {prov['spec_limits']['source']}. No `target_yield` is \
declared: `spec/sram.md` ratifies no yield target for these rows (that is exactly the open operator decision \
tracked as issue #20), and this harness does not invent one. The estimates below are therefore *reported* against \
the spec's own `> 0` limit, with Cpk / sigma-to-spec as the quantitative margin statement.
- **PDK**: `{prov['pdk']['variant']}`, open_pdks `{prov['pdk']['version']}` (issue #173 pin, \
`sim/lib/pdk_pin.txt`) -- **`klt`**: `{prov['klt_version']}` -- **git**: `{prov['git_sha']}`
- **Engine environment**: {prov['engine_environment']}; `.spiceinit` sha256 `{meta.get('spiceinit_sha256')}`
- **`klt yield` overall status**: `{payload.get('status', 'n/a')}` (exit code 0)
- **Timestamp / author**: {now:%Y-%m-%dT%H:%M:%SZ} / agent-builder
- **Supersedes**: {supersedes or '(none -- first record for this claim)'}{infra_note}

## Per-corner result (verbatim from the `klt yield` JSON report)

| Corner | N | errored | mean (V) | stddev (V) | empirical yield, 95% lower bound | Cpk | sigma-to-spec \
| sample-size verdict | negative control |
|---|---|---|---|---|---|---|---|---|---|
{nl.join(rows)}

`errored` counts draws that produced no usable measurement (for the SNM fixtures: a draw whose butterfly was not \
bistable, so no square exists to measure). `klt yield` excludes them from every statistic, so a record with a \
non-zero `errored` column states a yield estimate *conditioned on a measurable draw* -- read the errored count \
alongside it, never the yield alone.

## Determinism control (mismatch off)

With `sw_stat_mismatch=0` the campaign must reproduce, exactly and identically for every draw, the number the \
deterministic corner sweep already recorded for the same corner. This is what ties the MC evidence to the ratified \
27-corner evidence rather than leaving it a parallel, unanchored claim.

| Corner | N | errored | distinct value(s) (V) | verdict |
|---|---|---|---|---|
{nl.join(_control_row(cid, t['ctrl']) for cid, t in tallies.items())}

## Negative control

{control_note}

## `klt yield` run-level warnings

{nl.join(f'- {w}' for w in payload.get('warnings') or ['(none)'])}

## Links

- Sample-set document: [`{exp_rel}/mc/samples/{rid}.json`](../samples/{rid}.json)
- `klt yield` JSON report: [`{exp_rel}/mc/yield-reports/{rid}.json`](../yield-reports/{rid}.json)
- `klt yield` text report: [`{exp_rel}/mc/yield-reports/{rid}.txt`](../yield-reports/{rid}.txt)
- Per-draw seeds and error reasons: the `mc-reduce` grading, stored in the fleet artifact store, not committed \
(issue #262) -- `manifests/artifacts/{family}-mc-{rid}.manifest.json` (manifests/README.md)
- Deterministic 27-corner records for the same claim: `sim/{exp}/records/`

## Reproduce

```bash
# deck-mode path (#230 cutover); the retired run_mc_campaign.py CLI is a tombstone
python3 sim/lib/deck_adapter.py mc-build {family} \\
{nl.join(f"  --corner {':'.join(axes[cid])} {chr(92)}" for cid in tallies)}
  --n {prov['n_mismatch']} --n-control {prov['n_determinism_control']} --n-nc {prov['n_negative_control']} \\
  --nc-mismatch-scale {meta['nc_mismatch_scale']:g}{nc_vdd} \\
  --seed {prov['seed']} \\
  --stage-dir <scratch>/{exp} --request-out <scratch>/{exp}/{exp}.json
# then: klt sim --batch-set <scratch>/{exp}/{exp}.json --wait-for-capacity 600 ...
# and:  python3 sim/lib/deck_adapter.py mc-reduce <family> <request> <report> ...
```

Minted by `sim/lib/mint_records.py` ({rid} (sim/lib/mint_records.py)); grading by `deck_adapter.py mc-reduce` \
(deck bytes and per-unit seeds asserted by the reducer; exit 0 is never a PASS).

## `klt yield` text report (verbatim)

```
{text_report.rstrip(nl)}
```
"""


def _check_infra_accounted(request: dict, reduced: dict) -> int:
    """How many draws lost a deck that failed to run. Refuse unless each one is
    a negative-control draw that the grading counts as errored."""
    units = {u["id"]: u for u in request["x_gf180_sram_adapter"]["units"]}
    errored = {(cid, i) for cid, kinds in reduced["batches"].items()
               for i, _results, errors in kinds.get("nc", {}).get("samples", []) if errors}
    lost = [f for f in reduced["infra_failures"]
            if (u := units.get(f.get("id"))) is None or u["kind"] != "nc" or (u["corner_id"], u["index"]) not in errored]
    if lost:
        raise SystemExit(f"infra failures not accounted as counted negative-control errored draws: {lost}")
    # Both decks of one SNM draw can fail, so count draws rather than decks.
    return len({(units[f["id"]]["corner_id"], units[f["id"]]["index"]) for f in reduced["infra_failures"]})


def _tally(meta: dict, batches: dict, key: str) -> dict:
    """{corner: {kind: (usable values, errored count)}}. Refuse a grading that
    lacks a declared draw or a seed: the reducer can't see a draw that is
    missing from the request's own unit list."""
    problems, tallies = [], {}
    for cid in meta["corners"]:
        tallies[cid] = {}
        for kind, field in (("mm", "n_mismatch"), ("ctrl", "n_determinism_control"), ("nc", "n_negative_control")):
            batch = batches.get(cid, {}).get(kind, {"samples": [], "seed_labels": []})
            samples, seeds, declared = batch["samples"], batch["seed_labels"], range(meta[field])
            indices = [i for i, _results, _errors in samples]
            if indices != list(declared):
                problems.append(f"{cid} {kind}: {len(indices)} draw(s) where the request declares {len(declared)} "
                                f"(missing sample indices: {sorted(set(declared) - set(indices))[:5]})")
            if len(seeds) != len(indices) or not all(seeds):
                problems.append(f"{cid} {kind}: {sum(map(bool, seeds))} seed(s) for {len(indices)} draw(s)")
            ok = [results[key] for _i, results, errors in samples if not errors and key in results]
            tallies[cid][kind] = (ok, len(samples) - len(ok))
    if problems:
        raise SystemExit("incomplete grading, nothing written: " + "; ".join(problems))
    return tallies


def _id_occupied(rid: str, path: Path):
    raise SystemExit(f"record already exists: {path} -- record id {rid} is already used; record ids are "
                     "<UTC-timestamp>-<sha>; re-run (or pass a fresh --record-id) so two records minted in the same "
                     "second do not collide. Nothing was written.")


def mint_mc(family, request_path, reduced_path, supersedes="", record_id=None,
            repo_root=REPO_ROOT, klt_bin=None) -> Path:
    """Write the four files and return the record's path. Raises before writing
    anything if a rule above is broken."""
    request = json.loads(Path(request_path).read_text(encoding="utf-8"))
    reduced = json.loads(Path(reduced_path).read_text(encoding="utf-8"))
    meta = request.get("x_gf180_sram_adapter") or {}
    if meta.get("campaign") != "monte-carlo" or meta.get("family") != family:
        raise SystemExit(f"request is not a Monte Carlo request for {family!r}")
    if reduced.get("family") != family:
        raise SystemExit(f"reduced grading is for family {reduced.get('family')!r}, not {family!r}")
    if reduced["coverage_errors"]:
        raise SystemExit(f"coverage errors in grading: {reduced['coverage_errors']}")
    key = reduced.get("key") or deck_adapter.MC_KEYS[family]
    infra_count = _check_infra_accounted(request, reduced)
    tallies = _tally(meta, reduced["batches"], key)

    now = datetime.now(timezone.utc)
    sha = mcr.git_short_sha()
    rid = record_id or mcr.new_record_id(now=now, git_sha=sha)
    klt = klt_bin or os.environ.get("KLT", "klt")
    prov = build_provenance(family, key, meta, rid, klt_version(klt), sha, pdk_identity())

    mc_dir = Path(repo_root) / deck_adapter.FAMILIES[family][0] / "mc"
    samples, json_path, text_path, record = paths = (
        mc_dir / "samples" / f"{rid}.json", mc_dir / "yield-reports" / f"{rid}.json",
        mc_dir / "yield-reports" / f"{rid}.txt", mc_dir / "records" / f"{rid}.md")
    # Campaigns up to 2026-12-22 also wrote raw-logs/<id>/, so one on disk takes its ID.
    for path in (*paths, mc_dir / "raw-logs" / rid, *stored_run_files(repo_root, f"{family}-mc", rid)):
        if path.exists():
            _id_occupied(rid, path)
        path.resolve().relative_to(Path(repo_root).resolve())  # Keep evidence inside the repo, even through symlinks.

    samples_text = json.dumps({"measurements": reduced["measurements"], "provenance": prov}, indent=2) + "\n"
    with TemporaryDirectory() as tmp:
        staged = Path(tmp) / "samples" / samples.name
        staged.parent.mkdir()
        staged.write_text(samples_text, encoding="utf-8")
        json_report, text_report = run_klt_yield(klt, staged)
    record_text = render_mc_record(family, meta, prov, tallies, infra_count, json_report, text_report,
                                   supersedes, now)

    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
    # Creating the samples file exclusively reserves the ID: a mint that loses a
    # race for it stops here and overwrites nothing (#528).
    try:
        with samples.open("x", encoding="utf-8") as handle:
            handle.write(samples_text)
    except FileExistsError:
        _id_occupied(rid, samples)
    for path, text in ((json_path, json_report), (text_path, text_report), (record, record_text)):
        path.write_text(text, encoding="utf-8")
    for path in paths:
        print(f"wrote {path}")
    print(f"record-id: {rid}")
    return record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    m = ap.add_subparsers(dest="cmd", required=True).add_parser(
        "mc", help="mint one Monte Carlo campaign record + artifacts")
    m.add_argument("family", choices=sorted(MC_CLAIMS))
    m.add_argument("--request", required=True, type=Path)
    m.add_argument("--reduced", required=True, type=Path)
    m.add_argument("--supersedes", default="")
    m.add_argument("--record-id", help="only to replace a fresh id that is already taken")
    m.add_argument("--klt", help="klt binary to run `klt yield` with (default: KLT env or PATH)")
    args = ap.parse_args(argv)
    mint_mc(args.family, args.request, args.reduced, args.supersedes, record_id=args.record_id, klt_bin=args.klt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
