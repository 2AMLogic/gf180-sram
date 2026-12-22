#!/usr/bin/env python3
"""Threshold (binary-decision) Monte Carlo campaign: stage, reduce, mint.

    threshold_campaign.py build  --corner P:T:V ... --level V [V ...] --seed N
                                   --stage-dir DIR --request-out FILE
                                   [--n N] [--n-control N] [--n-nc N] [--nc-mismatch-scale K]
    threshold_campaign.py reduce <request.json> <klt-sim-report.json> [--outdir DIR] [--json-out FILE]
    threshold_campaign.py merge <reduced.json>... --json-out FILE
    threshold_campaign.py mint   <reduced.json> --exp-dir sim/sa-offset --klt-version V
                                   [--record-id ID] [--note FILE]

The sense-amp offset (issue #856) is never observed directly: each draw only
reports which way the latch decided at the differential it was given. So the
campaign is a stimulus sweep rather than the one-value-per-draw shape
`deck_adapter.py mc-build` stages: one deck per (corner, kind, stimulus level,
sample), the level carried in each unit's `corner.inc` as a `.param`, and the
reduction is the probit fit `klt yield-threshold` makes over the per-sample
`(stimulus, outcome)` records.

Identity is the MC convention's (`sim/README.md` "Monte Carlo / yield
evidence records"), imported rather than re-derived: the seed of every unit is
`run_mc_campaign.derive_seed(base_seed, corner_id, "<kind>-<level tag>",
sample_index)`, the unit id is `deck_adapter.mc_unit_id`, and `corner.inc` is
`run_mc_campaign.build_corner_inc`'s text plus one `.param` line for the
stimulus. `reduce` keeps the reducers' fail-closed rules: the request's seeds
must still hold, every unit's `deck_sha256` must equal the composed deck, and
a unit that timed out, never ran, lacked a RESULT line or reported
RESULT-ERROR is an errored draw -- never an outcome. It reads each unit's
streams below `--outdir DIR`, or the report's own `outdir`; a report whose
`outdir` klt redacted (`{"path": null, "scope": "external"}`, a run directory
outside the checkout) names none, and `reduce` refuses until `--outdir DIR` is
passed rather than read the working directory in its place (#886).

Kinds, as in the bitcell campaigns: `mm` (mismatch, the measurement), `ctrl`
(mismatch off, the determinism control) and `nc` (mismatch scaled by
`--nc-mismatch-scale`, the negative control).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deck_adapter as da  # noqa: E402
import run_mc_campaign as mc  # noqa: E402
from corner_matrix import corner_id  # noqa: E402

CAMPAIGN = "monte-carlo-threshold"
PDK_PIN = Path(__file__).with_name("pdk_pin.txt").read_text().strip()

# The threshold families. The testbench must read its stimulus from the
# `.param` named here and print `RESULT: <key> = 0|1`.
THRESHOLD_FAMILIES = {
    "sa-offset": {
        "exp_dir": "sim/sa-offset",
        # The intended matrix (the bitcell campaigns' 9-corner MC subset): a
        # record shows every one of these, collected or not.
        "corners": (
            "ff_-40c_2.97v",
            "ff_25c_3.30v",
            "ff_125c_2.97v",
            "tt_-40c_3.63v",
            "tt_25c_3.30v",
            "tt_125c_2.97v",
            "ss_-40c_3.63v",
            "ss_25c_2.97v",
            "ss_125c_3.63v",
        ),
        "testbench": "tb_sa_offset.spice",
        "staged": ("design/netlist/io_slice.spice",),
        "stimulus_param": "SA_STIM",
        "key": "sa_decided_high",
        "unit": "V",
        "quantity": "input-referred offset of the io_slice sense latch, as the imposed "
        "mblb-minus-mbl differential at s_en that flips its decision",
    },
}

# What every member of one campaign must share, carried from the request into
# the reduction so that `merge` can compare it and the minter can quote it.
PROVENANCE_FIELDS = (
    "testbench",
    "testbench_sha256",
    "composed_deck_sha256",
    "spiceinit_sha256",
    "staged_inputs",
    "base_seed",
    "n_mismatch",
    "n_determinism_control",
    "n_negative_control",
    "nc_mismatch_scale",
)

# (kind, sw_stat_mismatch); None = the caller's --nc-mismatch-scale.
KINDS = (("mm", 1.0), ("ctrl", 0.0), ("nc", None))
KIND_COUNTS = {"mm": "n", "ctrl": "n_control", "nc": "n_nc"}


def level_tag(level_index):
    """The unit-id and seed suffix of one stimulus level (the `side` slot of
    `deck_adapter.mc_unit_id` / `derive_seed`, so no two levels of one
    corner, kind and sample index can collide)."""
    return f"s{level_index:02d}"


def parse_levels(texts):
    """Signed floats in volts, strictly increasing, from `--level` text kept
    verbatim for the deck."""
    levels = []
    for text in texts:
        value = float(text)
        if levels and not value > levels[-1][1]:
            raise ValueError(f"levels must be strictly increasing: {text!r} after {levels[-1][1]!r}")
        levels.append((text, value))
    if len(levels) < 2:
        raise ValueError("at least two stimulus levels are required")
    return levels


def plan(family, corner_specs, levels, *, n, n_control, n_nc, seed, nc_mismatch_scale=1.0):
    """`(corner ids, manifest)` over corner x level x kind x sample.

    Corner ids are recorded before the samples expand, and every entry's seed
    comes from `mc.derive_seed`, keyed on the level tag so two levels never
    share a draw.
    """
    counts = {"mm": n, "ctrl": n_control, "nc": n_nc}
    cids, manifest = [], []
    for spec in corner_specs:
        process, temp, vdd = da.parse_corner_spec(spec)  # ratified corners only
        cid = corner_id(process, temp, vdd)
        cids.append(cid)
        for li, (text, value) in enumerate(levels):
            side = level_tag(li)
            for kind, sw in KINDS:
                sw = nc_mismatch_scale if sw is None else sw
                for i in range(max(0, counts[kind])):
                    manifest.append(
                        {
                            "id": da.mc_unit_id(cid, kind, i, side),
                            "corner_id": cid,
                            "process": process,
                            "temp": temp,
                            "vdd": vdd,
                            "kind": kind,
                            "level_index": li,
                            "stimulus": value,
                            "stimulus_text": text,
                            "index": i,
                            "seed": mc.derive_seed(seed, cid, f"{kind}-{side}", i),
                            "sw_stat_mismatch": sw,
                        }
                    )
    return cids, manifest


def compose_unit_inc(model_file, m, stimulus_param):
    """`build_corner_inc`'s text for one unit, plus its stimulus as one more
    single-line `.param` card (a fresh name, never part of the design.ngspice
    combined card -- see run_mc_campaign's "Known ngspice/PDK-file quirk")."""
    return (
        mc.build_corner_inc(
            {"GF180_MODEL_FILE": model_file},
            m["process"],
            m["temp"],
            m["vdd"],
            m["seed"],
            m["sw_stat_mismatch"],
        )
        + f".param {stimulus_param}={m['stimulus_text']}\n"
    )


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def build_request(
    family,
    stage_dir,
    corner_specs,
    levels,
    *,
    n,
    n_control,
    n_nc,
    seed,
    nc_mismatch_scale=1.0,
    pdk_dir=None,
    repo_root=da.REPO_ROOT,
    resubmit_member=False,
    deck_variant=None,
):
    """Stage one unit dir per draw and return the deck-list request.

    Same shape and same two rules as `deck_adapter.build_mc_request` (at
    least two corners; request fields `decks`/`options`/`models` only, the
    plan riding in `x_gf180_sram_adapter`), with the stimulus levels added.
    `resubmit_member=True` allows a single corner: re-submitting one member
    of a multi-corner batch set whose job failed, to be merged with the rest.
    """
    if len(corner_specs) < 2 and not resubmit_member:
        raise ValueError("at least two corners are required (nominal-only is not an MC campaign)")
    fam = THRESHOLD_FAMILIES[family]
    tb_name = fam["testbench"]
    tb_bytes, deck_bytes, needs_staging, staged = da._load_testbench_and_staged(
        fam["exp_dir"], tb_name, fam["staged"], repo_root
    )
    if deck_variant is not None:
        # Keep the original testbench identity and separately pin the circuit
        # actually sent to ngspice for this experimental arm.
        deck_bytes = deck_variant(deck_bytes.decode("utf-8")).encode("utf-8")
    if pdk_dir is not None:
        pdk_dir = str(Path(pdk_dir).resolve())
        model_file = f"{pdk_dir}/libs.tech/ngspice/sm141064.ngspice"
    else:
        model_file = f"$PDK_ROOT/{da.MODEL_REL}"

    cids, manifest = plan(
        family,
        corner_specs,
        levels,
        n=n,
        n_control=n_control,
        n_nc=n_nc,
        seed=seed,
        nc_mismatch_scale=nc_mismatch_scale,
    )
    stage = Path(stage_dir)
    decks = []
    for m in manifest:
        inc = compose_unit_inc(model_file, m, fam["stimulus_param"])
        m["corner_inc_sha256"] = _sha256(inc.encode("utf-8"))
        decks.append(da._stage_unit(stage, m["id"], tb_name, deck_bytes, inc, needs_staging, staged, None))

    request = da._base_deck_request(decks, pdk_dir)
    request["x_gf180_sram_adapter"] = {
        "campaign": CAMPAIGN,
        "family": family,
        "key": fam["key"],
        "stimulus_param": fam["stimulus_param"],
        "unit": fam["unit"],
        "testbench": f"{fam['exp_dir']}/testbench/{tb_name}",
        "testbench_sha256": _sha256(tb_bytes),
        "composed_deck_sha256": _sha256(deck_bytes),
        "base_seed": seed,
        "corners": cids,
        "levels": [{"index": li, "stimulus": value, "text": text} for li, (text, value) in enumerate(levels)],
        "n_mismatch": n,
        "n_determinism_control": n_control,
        "n_negative_control": n_nc,
        "nc_mismatch_scale": nc_mismatch_scale,
        "spiceinit_sha256": _sha256(da.SPICEINIT_TEXT.encode("utf-8")),
        "staged_inputs": [{"path": rel, "sha256": _sha256(data)} for rel, data in staged],
        "units": manifest,
    }
    return request


def seed_key(m):
    """The `kind` string a unit's seed was derived with."""
    return f"{m['kind']}-{level_tag(m['level_index'])}"


def outcome_from_log(log, key):
    """`(outcome, error)` for one unit's captured text: True/False from
    `RESULT: <key> = 1|0`, else `None` and the reason. A RESULT-ERROR, a
    malformed value or any other key-less log is an error, never a
    tie-break."""
    results = da.RESULT_RE.findall(log)
    errors = da.RESULT_ERROR_RE.findall(log)
    if errors:
        return None, "; ".join(e.strip() for e in errors)
    values = [v for k, v in results if k == key]
    if len(values) != 1 or values[0] not in ("0", "1", "0.0", "1.0"):
        return None, f"expected one RESULT: {key} = 0|1 line, got {values or 'none'}"
    return values[0] in ("1", "1.0"), None


def _as_requested(data):
    """A run directory's `corner.inc` with the one rewrite the engine makes
    undone: `$PDK_ROOT` expanded to the executing host's PDK path."""
    return re.sub(rb"'/[^'\n]*/(?=gf180mcu[A-D]/libs\.tech/)", rb"'$PDK_ROOT/", data)


def _worker_init_prefix(environment, requested_threads):
    """Bytes klt prepended to the staged init, or None for an inconsistent launch record."""
    init = environment.get("ngspice_init")
    threads = environment.get("threads_per_worker")
    if init is None and threads is None and requested_threads is None:
        return b""
    expected_threads = 1 if requested_threads is None else requested_threads
    if not isinstance(init, dict) or type(threads) is not int or threads < 1 or threads != expected_threads:
        return None
    line = f"set num_threads={threads}"
    prefix = (line + "\n").encode()
    if (
        init.get("source") == "thread_pin"
        and init.get("lines") == [line]
        and init.get("sha256") == "sha256:" + _sha256(prefix)
    ):
        return prefix
    return None


def executed_pdk(lines):
    """Identify the model selected by the executed include. Only versioned
    install paths name a revision; a portable worker path may name just the variant.
    """
    models = [match[1] for line in lines if (match := re.fullmatch(r"\.lib '([^']+)' \S+", line))]
    if len(models) != 1:
        raise ValueError("expected one model .lib in corner.inc")
    path = Path(models[0])
    if not path.match(da.MODEL_REL):
        raise ValueError(f"unexpected PDK model in corner.inc: {path} (expected {da.MODEL_REL})")
    variant_dir = path.parents[2]
    revision = None
    if variant_dir.parent.parent.name == "versions":
        revision = variant_dir.parent.name
        if revision != PDK_PIN:
            raise ValueError(f"unexpected PDK revision in corner.inc: {path} (expected {PDK_PIN})")
    return variant_dir.name, revision


def worker_prefixes(report, request):
    """`(default prefix, {unit id: prefix})`: the bytes klt prepended to each
    unit's staged init, `None` where the launch record is inconsistent.

    klt retains the executing environment on single-member reports. A split
    batch reports it per shard, since the workers may use different pins: a
    unit takes the prefix of the shard that lists it, and a unit that no shard
    or more than one shard lists has none.
    """
    environment = report.get("environment") or {}
    threads = (request.get("options") or {}).get("threads_per_worker")
    init_prefix = _worker_init_prefix(environment, threads)
    remote = environment.get("remote") or {}
    shard_prefixes = {}
    if remote.get("split"):
        init_prefix = None
        for shard in remote.get("shards") or []:
            prefix = _worker_init_prefix(shard, threads)
            for uid in shard.get("unit_ids") or []:
                shard_prefixes[uid] = None if uid in shard_prefixes else prefix
    return init_prefix, shard_prefixes


def staged_input_errors(run_dir, meta, corner_inc_sha256, init_prefix):
    """`(errors, corner.inc bytes)` for one unit's run directory.

    Its `corner.inc`, `.spiceinit` and staged inputs must hash to what the
    request pinned: `corner.inc` to `corner_inc_sha256` (as staged, or with
    the executing host's `$PDK_ROOT` expansion undone) and `.spiceinit` to the
    request's digest once the worker's `init_prefix` is taken off the front.
    The bytes are empty unless `corner.inc` matched.
    """
    pinned = [
        ("corner.inc", corner_inc_sha256),
        (da.SPICEINIT_NAME, meta.get("spiceinit_sha256")),
    ]
    pinned += [(s["path"], s["sha256"]) for s in meta.get("staged_inputs", [])]
    errors = []
    corner_bytes = b""
    for name, want in pinned:
        path = run_dir / name
        if not path.is_file():
            errors.append(f"{name} missing from the run directory")
            continue
        data = path.read_bytes()
        if name == da.SPICEINIT_NAME:
            if init_prefix is None or not data.startswith(init_prefix):
                errors.append(f"{name} differs from the worker launch configuration")
                continue
            data = data[len(init_prefix) :]
        if _sha256(data) != want and not (name == "corner.inc" and _sha256(_as_requested(data)) == want):
            errors.append(f"{name} differs from the request")
        elif name == "corner.inc":
            corner_bytes = data
    return errors, corner_bytes


def check_unit_inputs(run_dir, meta, m, init_prefix):
    """Return input errors and the PDK identity from the verified corner.inc.

    The deck is identical across units and the unit ids do not encode the seed
    or the stimulus, so neither binds a report to a request. The unit's run
    directory does: its `corner.inc` (which carries both) and staged inputs
    must hash to what the request pinned.
    """
    errors, corner_bytes = staged_input_errors(run_dir, meta, m.get("corner_inc_sha256"), init_prefix)
    if not errors:
        lines = corner_bytes.decode("utf-8").splitlines()
        param = f".param {meta.get('stimulus_param')}={m['stimulus_text']}"
        if param not in lines or float(m["stimulus_text"]) != m["stimulus"]:
            errors.append("corner.inc does not carry the request's stimulus")
        if not any(re.search(rf"\bseed={m['seed']}\b", line) for line in lines):
            errors.append("corner.inc does not carry the request's seed")
        try:
            pdk = executed_pdk(lines)
        except ValueError as exc:
            errors.append(str(exc))
        else:
            return errors, pdk
    return errors, None


def unit_failure_reasons(unit):
    reasons = da._unit_infra_reasons(unit)
    if unit.get("status") != "pass":
        diagnostics = [
            f"{d.get('code')}: {d.get('message')}" for d in unit.get("diagnostics", []) if d.get("severity") == "error"
        ]
        reasons.extend(diagnostics)
        if not reasons:
            reasons.append(f"klt unit status {unit.get('status')!r}")
    if unit.get("exit_code") not in (None, 0):
        reasons.append(f"engine exit code {unit['exit_code']}")
    return reasons


def resolve_run_dir(report, outdir=None):
    """The directory a deck report's relative unit streams resolve against:
    `outdir` when given, else the report's own `outdir` while klt kept it a
    string. A run directory outside the checkout is redacted to
    `{"path": null, "scope": "external"}`, and such a report names none --
    the working directory is not a stand-in for the run's, so refuse (issue
    #886) rather than grade against whatever the caller happens to be in.
    """
    if outdir:
        return outdir
    declared = report.get("outdir")
    if isinstance(declared, str) and declared:
        return declared
    raise ValueError(
        f"the report names no run directory (outdir: {json.dumps(declared)}); "
        "pass the run directory with --outdir DIR"
    )


def reduce_report(family, request, report, *, outdir=None):
    """Regroup a deck report into per-level `(index, seed, outcome)` draws.

    Returns `{"corners": [{"corner_id", "kinds": {kind: {"levels": [{"level_index",
    "stimulus", "samples": [{"index", "seed", "outcome", "error"}]}]}}}], ...}`
    with the same fail-closed fields as `deck_adapter.reduce_mc_report`
    (`coverage_errors`, `infra_failures`, `overall`); `overall` is `recorded`
    only if coverage is exact and no unit had an infrastructure failure. An
    errored draw (RESULT-ERROR) stays in its level with `outcome: null`.
    Raises `ValueError` when neither `outdir` nor the report names the run
    directory (`resolve_run_dir`).
    """
    fam = THRESHOLD_FAMILIES[family]
    key = fam["key"]
    meta = request.get("x_gf180_sram_adapter") or {}
    manifest = meta.get("units") or []
    composed = meta.get("composed_deck_sha256") or None
    base = Path(resolve_run_dir(report, outdir))

    coverage_errors = []
    if meta.get("campaign") != CAMPAIGN or meta.get("family") != family:
        coverage_errors.append(f"request is not a {CAMPAIGN} request for family {family!r}")
    if composed is None:
        coverage_errors.append("request has no x_gf180_sram_adapter.composed_deck_sha256")
    if not meta.get("spiceinit_sha256"):
        coverage_errors.append("request has no x_gf180_sram_adapter.spiceinit_sha256")
    for m in manifest:
        if m["seed"] != mc.derive_seed(meta.get("base_seed"), m["corner_id"], seed_key(m), m["index"]):
            coverage_errors.append(f"seed drift for {m['id']}")
    expected = [m["id"] for m in manifest]
    deck_errors, by_id = da._check_deck_coverage(report, expected, composed, missing_label="units")
    coverage_errors += deck_errors
    if report.get("status") != "pass":
        coverage_errors.append(f"klt deck report status {report.get('status')!r}")

    init_prefix, shard_prefixes = worker_prefixes(report, request)

    infra = []
    unbound = []
    pdks = set()
    levels_by_key = {}
    for m in manifest:
        unit = by_id.get(m["id"])
        draw = {"index": m["index"], "seed": m["seed"], "outcome": None, "error": None}
        if unit is None:
            draw["error"] = "no unit in report"
        elif reasons := unit_failure_reasons(unit):
            draw["error"] = "; ".join(reasons)
            infra.extend({"id": m["id"], "reason": reason} for reason in reasons)
        else:
            run_dir = da._unit_stream_paths(base, unit, m["id"])[0].parent
            errors, pdk = check_unit_inputs(run_dir, meta, m, shard_prefixes.get(m["id"], init_prefix))
            if errors:
                draw["error"] = "; ".join(errors)
                unbound.append(f"{m['id']} ({draw['error']})")
            else:
                pdks.add(pdk)
                draw["outcome"], draw["error"] = outcome_from_log(da._read_log(base, unit, m["id"]), key)
                if draw["error"] and draw["error"].startswith("expected one RESULT"):
                    infra.append({"id": m["id"], "reason": draw["error"]})
        lk = (m["corner_id"], m["kind"], m["level_index"])
        levels_by_key.setdefault(
            lk,
            {"level_index": m["level_index"], "stimulus": m["stimulus"], "samples": []},
        )["samples"].append(draw)

    if unbound:
        coverage_errors.append(
            f"executed inputs do not match the request or campaign requirements for {len(unbound)} units: {'; '.join(unbound[:5])}"
        )

    corners = []
    for cid in meta.get("corners", []):
        kinds = {}
        for (ccid, kind, _li), level in levels_by_key.items():
            if ccid == cid:
                level["samples"].sort(key=lambda d: d["index"])
                kinds.setdefault(kind, {"levels": []})["levels"].append(level)
        for kind in kinds:
            kinds[kind]["levels"].sort(key=lambda lv: lv["level_index"])
        corners.append({"corner_id": cid, "kinds": kinds})

    provenance = {field: meta.get(field) for field in PROVENANCE_FIELDS}
    if len(pdks) == 1:
        variant, revision = pdks.pop()
        provenance["pdk"] = {"variant": variant, "version": revision}
    elif len(pdks) > 1:
        coverage_errors.append("units carry different PDK identities")
    elif not coverage_errors and not infra:
        coverage_errors.append("no executed PDK identity")
    ok = not coverage_errors and not infra
    return {
        "family": family,
        "campaign": CAMPAIGN,
        "key": key,
        "unit": fam["unit"],
        "levels": meta.get("levels", []),
        "nc_mismatch_scale": meta.get("nc_mismatch_scale"),
        "provenance": provenance,
        "expected_units": len(expected),
        "expected_deck_sha256": composed,
        "coverage_errors": coverage_errors,
        "infra_failures": infra,
        "corners": corners,
        "overall": "recorded" if ok else "OPEN",
    }


def merge_reductions(results):
    """One reduction from several that graded one campaign submitted as a
    batch set (one request per member). Everything but the corners must
    agree -- family, key, levels, composed deck, mismatch scale -- and the
    corners are concatenated in the order given, with a duplicate corner
    refused; coverage errors and infra failures are concatenated too, so a
    member that lost units keeps the merged result OPEN.
    """
    if not results:
        raise ValueError("no reductions to merge")
    first = results[0]
    shared = (
        "family",
        "campaign",
        "key",
        "unit",
        "expected_deck_sha256",
        "nc_mismatch_scale",
    )
    for r in results[1:]:
        for field in shared:
            if r.get(field) != first.get(field):
                raise ValueError(f"cannot merge: {field} differs ({first.get(field)!r} vs {r.get(field)!r})")
        if r.get("levels") != first.get("levels"):
            raise ValueError("cannot merge: stimulus levels differ")
        for field in PROVENANCE_FIELDS:
            a, b = first["provenance"][field], r["provenance"][field]
            if a != b:
                raise ValueError(f"cannot merge: {field} differs ({a!r} vs {b!r})")
    pdks = [r["provenance"]["pdk"] for r in results if "pdk" in r["provenance"]]
    if any(pdk != pdks[0] for pdk in pdks):
        raise ValueError("cannot merge: executed PDK identities differ")
    if any(r["overall"] == "recorded" and "pdk" not in r["provenance"] for r in results):
        raise ValueError("missing executed PDK identity; reduce the original run again")
    seen, corners = set(), []
    for r in results:
        for c in r["corners"]:
            if c["corner_id"] in seen:
                raise ValueError(f"cannot merge: corner {c['corner_id']} appears twice")
            seen.add(c["corner_id"])
            corners.append(c)
    coverage = [e for r in results for e in r["coverage_errors"]]
    infra = [f for r in results for f in r["infra_failures"]]
    merged = dict(first)
    if pdks:
        merged["provenance"] = dict(first["provenance"], pdk=pdks[0])
    merged.update(
        {
            "corners": corners,
            "coverage_errors": coverage,
            "infra_failures": infra,
            "expected_units": sum(r["expected_units"] for r in results),
            "members": len(results),
            "overall": "recorded" if not coverage and not infra else "OPEN",
        }
    )
    return merged


def records_document(reduced, kind):
    """The `klt yield-threshold` records document for one batch kind: every
    draw as `{"stimulus", "outcome"}` (or `{"stimulus", "status": "errored"}`,
    which the fit excludes and counts)."""
    corners = []
    for c in reduced["corners"]:
        records = []
        for level in c["kinds"].get(kind, {}).get("levels", []):
            for d in level["samples"]:
                if d["outcome"] is None:
                    records.append({"stimulus": level["stimulus"], "status": "errored"})
                else:
                    records.append({"stimulus": level["stimulus"], "outcome": d["outcome"]})
        corners.append({"name": c["corner_id"], "records": records})
    return {"corners": corners}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("family", choices=sorted(THRESHOLD_FAMILIES))
    b.add_argument(
        "--corner",
        action="append",
        required=True,
        dest="corners",
        metavar="process:temp:vdd",
    )
    b.add_argument(
        "--level",
        action="append",
        required=True,
        dest="levels",
        metavar="VOLTS",
        help="one stimulus level in volts (repeatable, strictly increasing)",
    )
    b.add_argument("--n", type=int, default=100)
    b.add_argument("--n-control", type=int, default=8)
    b.add_argument("--n-nc", type=int, default=0)
    b.add_argument("--nc-mismatch-scale", type=float, default=1.0)
    b.add_argument("--seed", type=int, required=True)
    b.add_argument("--stage-dir", required=True)
    b.add_argument("--request-out", required=True)
    b.add_argument("--pdk-dir")
    b.add_argument(
        "--resubmit-member",
        action="store_true",
        help="allow a single corner: one member of a multi-corner batch set being re-submitted",
    )
    r = sub.add_parser("reduce")
    r.add_argument("request")
    r.add_argument("report")
    r.add_argument(
        "--outdir",
        help="run directory the report's unit streams resolve against "
        "(required when klt redacts the report's outdir)",
    )
    r.add_argument("--json-out")
    m = sub.add_parser("merge", help="merge the reductions of a batch set into one")
    m.add_argument("reduced", nargs="+")
    m.add_argument("--json-out", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "build":
        req = build_request(
            args.family,
            args.stage_dir,
            args.corners,
            parse_levels(args.levels),
            n=args.n,
            n_control=args.n_control,
            n_nc=args.n_nc,
            seed=args.seed,
            nc_mismatch_scale=args.nc_mismatch_scale,
            pdk_dir=args.pdk_dir,
            resubmit_member=args.resubmit_member,
        )
        Path(args.request_out).write_text(json.dumps(req, indent=2) + "\n")
        print(f"wrote {len(req['decks'])} decks; request: {args.request_out}")
        return 0
    if args.cmd == "merge":
        merged = merge_reductions([json.loads(Path(p).read_text()) for p in args.reduced])
        Path(args.json_out).write_text(json.dumps(merged, indent=2) + "\n")
        print(
            f"merged {len(merged['corners'])} corners from {len(args.reduced)} reductions; overall: {merged['overall']}"
        )
        for e in merged["coverage_errors"]:
            print(f"COVERAGE: {e}", file=sys.stderr)
        for f in merged["infra_failures"]:
            print(f"OPEN: {f['id']}: {f['reason']}", file=sys.stderr)
        return 0 if merged["overall"] == "recorded" else 1
    request = json.loads(Path(args.request).read_text())
    report = json.loads(Path(args.report).read_text())
    meta = request.get("x_gf180_sram_adapter") or {}
    if meta.get("campaign") != CAMPAIGN:
        print(f"not a {CAMPAIGN} request: {args.request}", file=sys.stderr)
        return 2
    try:
        outdir = resolve_run_dir(report, args.outdir)
    except ValueError as exc:
        print(f"{args.report}: {exc}", file=sys.stderr)
        return 2
    result = reduce_report(meta["family"], request, report, outdir=outdir)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=2) + "\n")
    for c in result["corners"]:
        for kind, body in sorted(c["kinds"].items()):
            ok = sum(1 for lv in body["levels"] for d in lv["samples"] if d["outcome"] is not None)
            err = sum(1 for lv in body["levels"] for d in lv["samples"] if d["outcome"] is None)
            print(f"{c['corner_id']} {kind}: {ok} decided, {err} errored")
    for e in result["coverage_errors"]:
        print(f"COVERAGE: {e}", file=sys.stderr)
    for f in result["infra_failures"]:
        print(f"OPEN: {f['id']}: {f['reason']}", file=sys.stderr)
    print(f"overall: {result['overall']}")
    return 0 if result["overall"] == "recorded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
