#!/usr/bin/env python3
"""Threshold (binary-decision) Monte Carlo campaign: build, reduce, merge.

    threshold_campaign.py build <family> --corner P:T:V ... --level V ... --seed N
                                  --stage-dir DIR --request-out FILE
                                  [--n N] [--n-control N] [--n-nc N] [--nc-mismatch-scale K]
    threshold_campaign.py reduce <request.json> <klt-sim-report.json> [--outdir DIR] [--json-out FILE]
    threshold_campaign.py merge <reduced.json>... --json-out FILE

`<family>` is a key of `THRESHOLD_FAMILIES` (`sa-offset`): it selects the
testbench and the experiment directory the records are minted under.
`--corner` and `--level` take one value each and repeat. Minting is not a
subcommand of this script; `sim/lib/mint_threshold_records.py` mints the
record tree under `sim/<experiment>/mc/` from a reduction:

    mint_threshold_records.py --reduced <reduced.json> [--record-id ID]
                               [--klt-version V] [--klt KLT] [--submit-note TEXT]
                               [--supersedes TEXT]

The sense-amp offset (issue #856) is never observed directly: each draw only
reports which way the latch decided at the differential it was given. So the
campaign is a stimulus sweep rather than the one-value-per-draw shape
`deck_adapter.py mc-build` stages: one deck per (corner, kind, stimulus level,
sample), the level carried in each unit's `corner.inc` as a `.param`, and the
reduction is the probit fit `klt yield-threshold` makes over the per-sample
`(stimulus, outcome)` records.

Identity is the MC convention's (`sim/README.md` "Monte Carlo / yield
evidence records"), imported rather than re-derived: the seed of every unit is
`run_mc_campaign.derive_seed(base_seed, corner_id, kind, sample_index,
side=level_tag(level_index))`, the unit id is `deck_adapter.mc_unit_id`, and `corner.inc` is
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
import json
import re
import sys
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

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


def testbench_rel(family):
    """The repo-relative path of a family's testbench."""
    fam = THRESHOLD_FAMILIES[family]
    return f"{fam['exp_dir']}/testbench/{fam['testbench']}"


def mismatch_switches(nc_mismatch_scale):
    """`(kind, sw_stat_mismatch)` pairs: `deck_adapter.MC_KINDS` in its batch
    order, the fixed switches as floats and `nc` at the caller's scale."""
    return tuple((kind, nc_mismatch_scale if sw is None else float(sw)) for kind, sw in da.MC_KINDS)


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


def plan(corner_specs, levels, *, n, n_control, n_nc, seed, nc_mismatch_scale=1.0):
    """`(corner ids, manifest)` over corner x level x kind x sample.

    Corner ids are recorded before the samples expand, and every entry's seed
    comes from `mc.derive_seed`, keyed on the level tag so two levels never
    share a draw.
    """
    counts = {"mm": n, "ctrl": n_control, "nc": n_nc}
    switches = mismatch_switches(nc_mismatch_scale)
    cids, manifest = [], []
    for spec in corner_specs:
        process, temp, vdd = da.parse_corner_spec(spec)  # ratified corners only
        cid = corner_id(process, temp, vdd)
        cids.append(cid)
        for li, (text, value) in enumerate(levels):
            side = level_tag(li)
            for kind, sw in switches:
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
                            "seed": mc.derive_seed(seed, cid, kind, i, side=side),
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
            model_file,
            m["process"],
            m["temp"],
            m["vdd"],
            m["seed"],
            m["sw_stat_mismatch"],
        )
        + f".param {stimulus_param}={m['stimulus_text']}\n"
    )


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
    tb_bytes, deck_bytes, staged = da._load_testbench_and_staged(
        fam["exp_dir"], tb_name, fam["staged"], repo_root
    )
    if deck_variant is not None:
        # Keep the original testbench identity and separately pin the circuit
        # actually sent to ngspice for this experimental arm.
        deck_bytes = deck_variant(deck_bytes.decode("utf-8")).encode("utf-8")
    if pdk_dir is not None:
        pdk_dir = str(Path(pdk_dir).resolve())
    model_file = da.pdk_include_path(da.MODEL_REL, pdk_dir)

    cids, manifest = plan(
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
        m["corner_inc_sha256"] = da._sha256(inc.encode("utf-8"))
        decks.append(da._stage_unit(stage, m["id"], tb_name, deck_bytes, inc, staged, None))

    request = da._base_deck_request(decks, pdk_dir)
    digests = da._deck_digests(tb_bytes, deck_bytes)
    request["x_gf180_sram_adapter"] = {
        "campaign": CAMPAIGN,
        "family": family,
        "key": fam["key"],
        "stimulus_param": fam["stimulus_param"],
        "unit": fam["unit"],
        "testbench": testbench_rel(family),
        "testbench_sha256": digests["testbench_sha256"],
        "composed_deck_sha256": digests["composed_deck_sha256"],
        "base_seed": seed,
        "corners": cids,
        "levels": [{"index": li, "stimulus": value, "text": text} for li, (text, value) in enumerate(levels)],
        "n_mismatch": n,
        "n_determinism_control": n_control,
        "n_negative_control": n_nc,
        "nc_mismatch_scale": nc_mismatch_scale,
        "spiceinit_sha256": digests["spiceinit_sha256"],
        "staged_inputs": [{"path": rel, "sha256": da._sha256(data)} for rel, data in staged],
        "units": manifest,
    }
    return request


def outcome_from_log(log, key, results=None):
    """`(outcome, error, infra_failure)` for one unit's captured text:
    True/False from `RESULT: <key> = 1|0`, else `None` and the reason. A
    RESULT-ERROR, a malformed value or any other key-less log is an error,
    never a tie-break. `infra_failure` is True only for a missing, repeated or
    malformed decision; a RESULT-ERROR is an excluded draw, not one.
    `results` is `da.RESULT_RE.findall(log)` when the caller already holds it."""
    if results is None:
        results = da.RESULT_RE.findall(log)
    errors = da.RESULT_ERROR_RE.findall(log)
    if errors:
        return None, "; ".join(e.strip() for e in errors), False
    values = [v for k, v in results if k == key]
    if len(values) != 1 or values[0] not in ("0", "1", "0.0", "1.0"):
        return None, f"expected one RESULT: {key} = 0|1 line, got {values or 'none'}", True
    return values[0] in ("1", "1.0"), None, False


def _as_requested(data):
    """A run directory's `corner.inc` with the one rewrite the engine makes
    undone: `$PDK_ROOT` expanded to the executing host's PDK path."""
    return re.sub(rb"'/[^'\n]*/(?=gf180mcu[A-D]/libs\.tech/)", rb"'$PDK_ROOT/", data)


class CornerInclude:
    """Executed bytes and the digests used for verification and collection."""

    def __init__(self, data: bytes):
        self.data = data
        self.sha256 = da._sha256(data)

    @cached_property
    def canonical_sha256(self) -> str:
        canonical = _as_requested(self.data)
        return self.sha256 if canonical == self.data else da._sha256(canonical)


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
        and init.get("sha256") == "sha256:" + da._sha256(prefix)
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
    """`(errors, matched CornerInclude or None)` for one unit's run directory.

    Its `corner.inc`, `.spiceinit` and staged inputs must hash to what the
    request pinned: `corner.inc` to `corner_inc_sha256` (as staged, or with
    the executing host's `$PDK_ROOT` expansion undone) and `.spiceinit` to the
    request's digest once the worker's `init_prefix` is taken off the front.
    """
    pinned = [
        ("corner.inc", corner_inc_sha256),
        (da.SPICEINIT_NAME, meta.get("spiceinit_sha256")),
    ]
    pinned += [(s["path"], s["sha256"]) for s in meta.get("staged_inputs", [])]
    errors = []
    corner_inc = None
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
        if name == "corner.inc":
            include = CornerInclude(data)
            if include.sha256 == want or include.canonical_sha256 == want:
                corner_inc = include
                continue
        elif da._sha256(data) == want:
            continue
        errors.append(f"{name} differs from the request")
    return errors, corner_inc


def check_unit_inputs(run_dir, meta, m, init_prefix):
    """`(errors, PDK identity, CornerInclude)` from the verified corner.inc.

    The deck is identical across units and the unit ids do not encode the seed
    or the stimulus, so neither binds a report to a request. The unit's run
    directory does: its `corner.inc` (which carries both) and staged inputs
    must hash to what the request pinned.
    """
    errors, corner_inc = staged_input_errors(run_dir, meta, m.get("corner_inc_sha256"), init_prefix)
    if not errors:
        lines = corner_inc.data.decode("utf-8").splitlines()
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
            return errors, pdk, corner_inc
    return errors, None, None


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


class UnitEvidence(NamedTuple):
    """What `reduce_report` graded for one unit that passed the input checks."""

    result_lines: list[str]  # its `RESULT:` and `RESULT-ERROR:` lines, verbatim, in order
    results: list[tuple[str, str]]  # its numeric `RESULT:` (key, text) pairs, in order
    corner_inc_sha256: str
    canonical_corner_inc_sha256: str
    outcome: bool | None
    error: str | None


def reduce_report(family, request, report, *, outdir=None, evidence=None):
    """Regroup a deck report into per-level `(index, seed, outcome)` draws.

    Returns `{"corners": [{"corner_id", "kinds": {kind: {"levels": [{"level_index",
    "stimulus", "samples": [{"index", "seed", "outcome", "error"}]}]}}}], ...}`
    with the same fail-closed fields as `deck_adapter.reduce_mc_report`
    (`coverage_errors`, `infra_failures`, `overall`); `overall` is `recorded`
    only if coverage is exact and no unit had an infrastructure failure. An
    errored draw (RESULT-ERROR) stays in its level with `outcome: null`.
    Raises `ValueError` when neither `outdir` nor the report names the run
    directory (`resolve_run_dir`).

    An `evidence` dict receives `{unit id: UnitEvidence}` for each unit that
    passed the input checks.
    """
    fam = THRESHOLD_FAMILIES[family]
    key = fam["key"]
    meta = request.get("x_gf180_sram_adapter") or {}
    manifest = meta.get("units") or []
    composed = meta.get("composed_deck_sha256") or None
    base = Path(da.resolve_run_dir(report, outdir))

    coverage_errors = []
    if meta.get("campaign") != CAMPAIGN or meta.get("family") != family:
        coverage_errors.append(f"request is not a {CAMPAIGN} request for family {family!r}")
    if composed is None:
        coverage_errors.append("request has no x_gf180_sram_adapter.composed_deck_sha256")
    if not meta.get("spiceinit_sha256"):
        coverage_errors.append("request has no x_gf180_sram_adapter.spiceinit_sha256")
    for m in manifest:
        expected_seed = mc.derive_seed(
            meta.get("base_seed"), m["corner_id"], m["kind"], m["index"], side=level_tag(m["level_index"])
        )
        if m["seed"] != expected_seed:
            coverage_errors.append(f"seed drift for {m['id']}")
    expected = [m["id"] for m in manifest]
    deck_errors, by_id = da._check_deck_coverage(
        report, expected, composed, missing_label="units", require_pass=True
    )
    coverage_errors += deck_errors

    init_prefix, shard_prefixes = worker_prefixes(report, request)

    infra = []
    unbound_count = 0
    unbound_examples = []  # the first five in manifest order, for the diagnostic
    pdks = set()
    levels_by_corner = {}
    for m in manifest:
        unit = by_id.get(m["id"])
        draw = {"index": m["index"], "seed": m["seed"], "outcome": None, "error": None}
        if unit is None:
            draw["error"] = "no unit in report"
        elif reasons := unit_failure_reasons(unit):
            draw["error"] = "; ".join(reasons)
            infra.extend({"id": m["id"], "reason": reason} for reason in reasons)
        else:
            stream_paths = da._unit_stream_paths(base, unit, m["id"])
            run_dir = stream_paths[0].parent
            errors, pdk, corner_inc = check_unit_inputs(run_dir, meta, m, shard_prefixes.get(m["id"], init_prefix))
            if errors:
                draw["error"] = "; ".join(errors)
                unbound_count += 1
                if len(unbound_examples) < 5:
                    unbound_examples.append(f"{m['id']} ({draw['error']})")
            else:
                pdks.add(pdk)
                log = da._read_log(stream_paths)
                results = da.RESULT_RE.findall(log)
                draw["outcome"], draw["error"], infra_failure = outcome_from_log(log, key, results)
                if evidence is not None:
                    evidence[m["id"]] = UnitEvidence(
                        [
                            line
                            for line in log.splitlines()
                            if da.RESULT_RE.match(line) or da.RESULT_ERROR_RE.match(line)
                        ],
                        results,
                        corner_inc.sha256,
                        corner_inc.canonical_sha256,
                        draw["outcome"],
                        draw["error"],
                    )
                if infra_failure:
                    infra.append({"id": m["id"], "reason": draw["error"]})
        by_kind = levels_by_corner.setdefault(m["corner_id"], {})
        by_index = by_kind.setdefault(m["kind"], {})
        index = m["level_index"]
        if index not in by_index:
            by_index[index] = {"level_index": index, "stimulus": m["stimulus"], "samples": []}
        by_index[index]["samples"].append(draw)

    if unbound_count:
        coverage_errors.append(
            f"executed inputs do not match the request or campaign requirements for {unbound_count} units: {'; '.join(unbound_examples)}"
        )

    corners = []
    for cid in meta.get("corners", []):
        kinds = {}
        for kind, by_index in levels_by_corner.get(cid, {}).items():
            levels = [by_index[i] for i in sorted(by_index)]
            for level in levels:
                level["samples"].sort(key=lambda d: d["index"])
            kinds[kind] = {"levels": levels}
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
            f"merged {len(merged['corners'])} corners from {len(args.reduced)} reductions; overall: {merged['overall']}",
            flush=True,  # ahead of the stderr diagnostics when both share a pipe
        )
        return da.report_mc_outcome(merged)
    request = json.loads(Path(args.request).read_text())
    report = json.loads(Path(args.report).read_text())
    meta = request.get("x_gf180_sram_adapter") or {}
    if meta.get("campaign") != CAMPAIGN:
        print(f"not a {CAMPAIGN} request: {args.request}", file=sys.stderr)
        return 2
    try:
        outdir = da.resolve_run_dir(report, args.outdir)
    except ValueError as exc:
        print(f"{args.report}: {exc}", file=sys.stderr)
        return 2
    result = reduce_report(meta["family"], request, report, outdir=outdir)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=2) + "\n")
    for c in result["corners"]:
        for kind, body in sorted(c["kinds"].items()):
            levels = body["levels"]
            total = sum(len(level["samples"]) for level in levels)
            decided = sum(1 for level in levels for draw in level["samples"] if draw["outcome"] is not None)
            print(f"{c['corner_id']} {kind}: {decided} decided, {total - decided} errored")
    return da.report_mc_outcome(result, footer=True)


if __name__ == "__main__":
    raise SystemExit(main())
