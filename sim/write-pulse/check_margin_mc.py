"""Reduce staged far-cell mismatch reports into per-draw outcomes and a klt yield sample set."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import shutil
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import margin_mc as mc
from margin_mc import wm, wp


def read_overlay(include_shas):
    """Cache the observer digest and decode the same bytes for seed replay."""
    raw = (wm.TB_DIR / mc.OVERLAY).read_bytes()
    include_shas[mc.OVERLAY] = hashlib.sha256(raw).hexdigest()
    return io.TextIOWrapper(io.BytesIO(raw)).read()  # Decodes as read_text() does.


SEED_FIELDS = ("sample_index", "seed", "mismatch_seed", "process_seed")


def seed_replay(request, overlay_text=None, block=None):
    """Replay klt's seeds for this single-PVT, mismatch-only request.

    Returns a new seed row for each requested draw, and a function giving the complete
    record klt publishes for one row. Only that function draws device coefficients.
    The observer declarations are resolved here, once, whether or not any row is replayed.
    `overlay_text` is the observer include a caller has already read; without it the file is read here.
    `block` numbers the request within a split population. Each row then leads with it, so block and
    sample index identify a draw. klt does not publish it, and the complete record leaves it out."""
    from klayout_tools import sim_injected
    from klayout_tools.sim_monte_carlo import derive_mc_seed

    spec = request["monte_carlo"]
    declarations, scale = sim_injected.validate(spec)
    if overlay_text is None:
        overlay_text = (wm.TB_DIR / mc.OVERLAY).read_text()
    resolved = sim_injected.resolve(declarations, [overlay_text])
    proc = derive_mc_seed(spec["seed"], "process", 0, "fixed")
    origin = {} if block is None else {"block": block}
    rows = []
    for index in range(spec["n"]):
        mismatch = derive_mc_seed(spec["seed"], "mismatch", 0, index)
        seed = derive_mc_seed(spec["seed"], "rndseed", proc, mismatch) or 1
        rows.append(origin | {"sample_index": index, "seed": seed, "mismatch_seed": mismatch, "process_seed": proc})

    def sample(row):
        draws = sim_injected.draw(resolved, row["mismatch_seed"], scale)
        # These are the fields klt publishes in corners[].monte_carlo.injected.
        injected = [{k: v for k, v in draw.items() if k not in ("param", "scale")} for draw in draws]
        return {k: row[k] for k in SEED_FIELDS} | {"injected": injected}

    return rows, sample


def expected_samples(request, overlay_text=None):
    """Every draw of the request as klt publishes it in corners[].monte_carlo."""
    rows, sample = seed_replay(request, overlay_text)
    for row in rows:
        yield sample(row)


def summarize(row, *, nominal=False):
    """Keep the observer bounds and qualify cell draws with the macro readback."""
    cases = {}
    for key, case in row["cases"].items():
        result = {"status": case["status"], "why": case["why"], "floor": case["floor"]}
        if case["status"] == wm.PASS:
            result["headroom_mv"] = wm.published_mv(case["headroom"])
        cases[key] = result
    # The nominal row grades the macro and observers together. An isolated
    # cell draw can enter the yield denominator only with a qualified drive.
    readback = row.get("readback_status")
    status = row["status"] if nominal or readback == wm.PASS else wm.OPEN
    result = {"status": status, "why": row["why"], "readback_status": readback, "cases": cases}
    if cases and all(c["status"] == wm.PASS for c in cases.values()):
        result["headroom_mv"] = min(c["headroom_mv"] for c in cases.values())
    return result


def population_record(draws, report_sha256):
    counts = dict.fromkeys((wm.PASS, wm.FAIL, wm.OPEN), 0)
    for draw in draws:
        counts[draw["status"]] += 1
    return {"report_sha256": report_sha256, "draws": draws, "counts": counts}


def find_report(reports, stem):
    """A `klt sim --batch-set` member's report, or the one finished `repo-script` job output that holds the stem.

    The partial output of an interrupted, timed-out or failed job is passed over: its block is not collected."""
    direct = reports / stem / "report.json"
    if direct.exists():
        return direct
    found = [path for path in reports.rglob(f"{stem}/report.json")
             if "files" in path.relative_to(reports).parts and wm.job_finished(path)]
    if len(found) > 1:
        raise ValueError(f"{stem}: collected more than once: {', '.join(map(str, sorted(found)))}")
    return found[0] if found else direct


def read_block(path, label, pair, tag, req, *, include_shas, overlay_text, digests=None, block=None):
    """Grade one returned request: its draws in request order, and the digest of the report they were graded from.

    A request whose report was not collected keeps every draw OPEN, with no digest.
    `include_shas` is verify_netlist()'s per-invocation cache.
    `overlay_text` comes from the same read as that cache's observer digest.
    `digests` is repo_script_job()'s cache of collected output digests.
    `block` numbers the request within a split population; an unsplit population has none.
    Every requested draw keeps its seeds. Device coefficients are replayed only for a row that ran."""
    draws, sample = seed_replay(req, overlay_text, block)
    for draw in draws:
        draw.update(status=wm.OPEN, why="not collected")
    if not path.exists():
        return draws, None

    raw = path.read_bytes()
    report = json.loads(raw, parse_float=Decimal)
    deck = mc.deck_name(tag)
    if Path(str((report.get("netlist") or {}).get("path"))).name != deck:
        raise ValueError(f"{path}: expected {deck}")
    wp.verify_netlist(report, deck, include_shas, extra_includes=(wm.deck_name(tag), mc.OVERLAY, wm.ROW_DUT))
    env = report["environment"]
    jobs = wm.verify_request(report, deck, req, batch_only=True, producer=wm.repo_script_job(path, digests))
    spec = req["monte_carlo"]
    for key in ("seed", "n", "vary", "injected_scale"):
        if (env.get("monte_carlo") or {}).get(key) != spec[key]:
            raise ValueError(f"{path}: environment.monte_carlo.{key} differs from the request")

    unit, = req["corners"]["units"]
    enabled = unit["params"]["wmwrite"]
    remaining = {f"{label}/params:wmwrite={enabled}/mc{i}": draw for i, draw in enumerate(draws)}
    windows = wm.timing(*pair)["windows"]
    for corner in report["corners"]:
        cid = corner.get("corner_id")
        result = remaining.pop(cid, None)
        if result is None:
            raise ValueError(f"{path}: unexpected or repeated corner {cid}")
        if reason := wm.unrun_reason(corner):
            result["why"] = reason
            continue
        # Compare decimal readings with the exact JSON representation of klt's floats.
        want = json.loads(json.dumps(sample(result)), parse_float=Decimal)
        if corner.get("monte_carlo") != want:
            raise ValueError(f"{path}: seed or injected device draw differs for {cid}")
        result["job_id"] = jobs[cid]
        values = None
        if corner.get("status") == "pass":
            values = wm.measurement_values(corner)
            if values.get("write_enabled") != enabled:
                result["why"] = "applied observer write-enable differs from the request or is missing"
                continue
            # ngspice prints these .meas results to six significant digits.
            # A zero mismatch-off coefficient must read exactly zero.
            if not all((measured := values.get(mc.coefficient_probe(x["instance"], x["parameter"]))) is not None
                       and math.isclose(measured, float(x["relative_delta"]), rel_tol=5e-6)
                       for x in want["injected"]):
                result["why"] = "measured observer coefficients differ from the replayed device draw or are missing"
                continue
        result.update(summarize(wm.grade(corner, *pair, float_values=values, windows=windows)))
    return draws, hashlib.sha256(raw).hexdigest()


def controls_match_nominal(controls, nominal):
    """All controls must repeat at publication precision and agree with nominal."""
    if nominal["status"] == wm.OPEN or len(controls) < 2:
        return False
    cases = controls[0].get("cases", {})
    if cases.keys() != nominal["cases"].keys():
        return False
    for draw in controls:
        if draw["status"] != nominal["status"] or draw["why"] != nominal["why"] or draw.get("cases") != cases:
            return False
    for key, target in nominal["cases"].items():
        actual = cases[key]
        if any(actual[k] != target[k] for k in ("status", "why", "floor")):
            return False
        if abs(actual.get("headroom_mv", 0) - target.get("headroom_mv", 0)) > 1:
            return False
    return True


def yield_population(population, *, binary=False):
    if binary:
        return {
            "samples": [int(d["status"] == wm.PASS) for d in population["draws"] if d["status"] != wm.OPEN],
            "errored": population["counts"][wm.OPEN],
        }
    return {
        "samples": [d["headroom_mv"] / 1000 for d in population["draws"] if d["status"] == wm.PASS],
        "failed_unmeasurable": population["counts"][wm.FAIL],
        "errored": population["counts"][wm.OPEN],
    }


def yield_unavailable_reason(anchored, degraded, mm, nc):
    if not anchored:
        return "need at least two repeatable mismatch-off controls matching nominal"
    if not degraded:
        return "no measured baseline write failure in the disabled-write control"
    if mm["counts"][wm.PASS] + mm["counts"][wm.FAIL] < 2:
        return "fewer than two measured mismatch draws"
    if nc["counts"][wm.PASS] + nc["counts"][wm.FAIL] < 2:
        return "fewer than two measured disabled-write draws"
    return None


def yield_measurement(label, clock, mm, nc):
    # With fewer than two voltages KLT can still grade the binary outcomes.
    # Use the same observable and limit for the disabled-write comparison.
    binary = mm["counts"][wm.PASS] < 2
    observable = "far_cell_positive_headroom" if binary else "far_cell_headroom"
    return {
        "name": f"{observable}@{label}/{clock}",
        "unit": "1" if binary else "V",
        **yield_population(mm, binary=binary),
        "limits": {"min": 1 if binary else 0.001},
        "source_corners": [label],
        "negative_control": {
            **yield_population(nc, binary=binary),
            "description": "observer write gates disabled after preset",
        },
    }


def check_campaign(plan, requests, nominal):
    """Verify the coverage claim and the complete batch-set request inventory."""
    if not plan["points"]:
        raise ValueError("campaign has no points")
    points = set()
    for label, clock in plan["points"]:
        if (label, clock) not in nominal:
            raise ValueError(f"unknown campaign point {label} {clock}")
        if (label, clock) in points:
            raise ValueError(f"duplicate campaign point {label} {clock}")
        points.add((label, clock))

    selection = plan["selection"]
    if selection == "nominal":
        selected = set(mc.points_from_rows(nominal))
        if points != selected:
            raise ValueError(f"nominal selection changed: missing {sorted(selected - points)}, "
                             f"no longer selected {sorted(points - selected)}; restage from the current reports")
    elif selection not in ("explicit", "unrecorded"):
        raise ValueError(f"unknown campaign selection {selection!r}")

    block = plan.get("block")
    expected = {f"{mc.request_stem(label, clock, kind, None if block is None else index)}.json"
                for label, clock in points for kind in mc.KINDS
                for index in range(len(mc.blocks(plan["counts"][kind], block)))}
    staged = {path.name for path in requests.glob("*.json")}
    if staged != expected:
        raise ValueError(f"staged requests differ from campaign: missing {sorted(expected - staged)}, "
                         f"unexpected {sorted(staged - expected)}")


def reduce_campaign(stage, reports, nominal_reports):
    plan = json.loads((stage / "campaign.json").read_text())
    plan.setdefault("selection", "unrecorded")  # Stages created before selection tracking.
    nominal_hashes = {}
    nominal = wm.fold(nominal_reports, batch_only=True, report_hashes=nominal_hashes)
    check_campaign(plan, stage / "requests", nominal)
    cards = mc.devices()
    points, measurements = [], []
    include_shas = {}  # One digest per include across every population of this reduction.
    digests = {}  # One digest per collected job output.
    overlay_text = None
    block = plan.get("block")
    for label, clock in plan["points"]:
        row = nominal[label, clock]
        pair = row["pair"]
        anchor = summarize(row, nominal=True)
        populations = {}
        tag = wp.variant_tag(*pair)
        for kind in mc.KINDS:
            staged = mc.population_requests(label, clock, pair, kind, plan["counts"][kind], plan["seed"],
                                            plan["testbench_from_requests"], block, cards=cards)
            draws, report_shas = [], {}
            for index, (stem, req) in enumerate(staged.items()):
                if json.loads((stage / "requests" / f"{stem}.json").read_text()) != req:
                    raise ValueError(f"{stem}: staged request differs from the campaign")
                if overlay_text is None:
                    overlay_text = read_overlay(include_shas)
                rows, report_shas[stem] = read_block(
                    find_report(reports, stem), label, pair, tag, req, include_shas=include_shas,
                    overlay_text=overlay_text, digests=digests, block=None if block is None else index)
                draws += rows
            # One population from its independently seeded blocks, tallied once. Unsplit, it is
            # one request: its draws carry no block and the population a single digest.
            populations[kind] = population_record(draws, report_shas if block is not None else report_shas[stem])

        mm, nc = populations["mm"], populations["nc"]
        anchored = controls_match_nominal(populations["ctrl"]["draws"], anchor)
        # A qualified FAIL is a measured failure to write at the baseline floor.
        degraded = nc["counts"][wm.FAIL] > 0
        reason = yield_unavailable_reason(anchored, degraded, mm, nc)
        measurement = None
        if reason is None:
            measurement = yield_measurement(label, clock, mm, nc)
            measurements.append(measurement)
        points.append({"corner": label, "clock": clock, "high_low_ns": pair, "nominal": anchor,
                       "controls_match_nominal": anchored, "disabled_write_failed": degraded,
                       "yield_measurement": measurement["name"] if measurement else None,
                       "yield_unavailable_reason": reason, "populations": populations})
    return {"campaign": plan, "nominal_report_sha256": nominal_hashes, "points": points}, {"measurements": measurements}


KIND_NAMES = {"mm": "mismatch", "ctrl": "mismatch off", "nc": "write disabled"}


def limiting_cases(draw):
    """The cases that set a passing draw's headroom, or the ones that kept it from passing."""
    cases = draw.get("cases", {})
    if "headroom_mv" in draw:
        return [key for key, case in cases.items() if case["headroom_mv"] == draw["headroom_mv"]]
    return [key for key, case in cases.items() if case["status"] != wm.PASS]


def summary(draws, yield_report=None):
    """Markdown tables of the reduction: coverage, `klt yield` figures, and every collected draw."""
    reported = {m["name"]: m for m in (yield_report or {}).get("measurements", [])}
    points = draws["points"]
    out = ["| Corner | Clock | CLK high / low (ns) | Population | Requested | PASS | FAIL | OPEN (not measured) | "
           "Headroom >= min / median / max (V) |", "|---|---|---|---|---|---|---|---|---|"]
    for point in points:
        high, low = point["high_low_ns"]
        for kind, population in point["populations"].items():
            counts = population["counts"]
            values = sorted(d["headroom_mv"] for d in population["draws"] if "headroom_mv" in d)
            spread = "-"
            if values:
                median = (values[(len(values) - 1) // 2] + values[len(values) // 2]) / 2000
                spread = f"{values[0] / 1000:.3f} / {median:.4f} / {values[-1] / 1000:.3f}"
            out.append(f"| `{point['corner']}` | {point['clock']} | {high:g} / {low:g} | {KIND_NAMES[kind]} | "
                       f"{len(population['draws'])} | {counts[wm.PASS]} | {counts[wm.FAIL]} | {counts[wm.OPEN]} | {spread} |")

    out += ["", "| Corner | Clock | Mismatch-off controls match nominal | Disabled write fails | `klt yield` measurement | "
            "Degradation detected |", "|---|---|---|---|---|---|"]
    for point in points:
        name = point["yield_measurement"]
        out.append(f"| `{point['corner']}` | {point['clock']} | {'yes' if point['controls_match_nominal'] else 'no'} | "
                   f"{'yes' if point['disabled_write_failed'] else 'no'} | "
                   f"{f'`{name}`' if name else 'none: ' + point['yield_unavailable_reason']} | "
                   f"{ {True: 'yes', False: 'no', None: '-'}[point.get('negative_control_detected')] } |")

    if reported:
        out += ["", "| `klt yield` measurement | N | Failed | Not measured | Mean (V) | Std dev (V) | Min (V) | "
                "Empirical yield | 95 % interval (Clopper-Pearson) | Cpk (95 % interval) | Sigma to limit | "
                "Sample size | Disabled-write control: N, yield, verdict |", "|" + "---|" * 13]
        for name, m in reported.items():
            dist, cap, control = m.get("distribution") or {}, m.get("capability") or {}, m["negative_control"]
            empirical = m["yield"]["empirical"]
            interval = empirical["confidence_interval"]

            def number(value, digits=4):
                return "-" if value is None else f"{value:.{digits}f}"

            cpk = number(cap.get("cpk"), 2)
            if cap.get("cpk_confidence_interval"):
                cpk += f" ({number(cap['cpk_confidence_interval']['low'], 2)} to {number(cap['cpk_confidence_interval']['high'], 2)})"
            out.append(f"| `{name}` | {m['n']} | {m['failed_unmeasurable']} | {m['errored']} | {number(dist.get('mean'))} | "
                       f"{number(dist.get('stddev'))} | {number(dist.get('min'), 3)} | {number(empirical['estimate'])} | "
                       f"{number(interval['low'])} to {number(interval['high'])} | {cpk} | "
                       f"{number(cap.get('sigma_to_spec'), 1)} | {m['sample_size']['verdict']} | "
                       f"{control['n']}, {number(control['yield']['empirical']['estimate'])}, {control['verdict']} |")

    out += ["", "| Corner | Clock | Population | Block | Sample | klt seed | Mismatch seed | Verdict | Headroom >= (V) | "
            "Limiting or failed writes | Macro readback | Job |", "|" + "---|" * 12]
    for point in points:
        for kind, population in point["populations"].items():
            for draw in population["draws"]:
                if "job_id" not in draw:
                    continue
                headroom = f"{draw['headroom_mv'] / 1000:.3f}" if "headroom_mv" in draw else "-"
                out.append(f"| `{point['corner']}` | {point['clock']} | {KIND_NAMES[kind]} | {draw.get('block', '-')} | "
                           f"{draw['sample_index']} | {draw['seed']} | {draw['mismatch_seed']} | {draw['status']} | "
                           f"{headroom} | {', '.join(limiting_cases(draw)) or '-'} | {draw.get('readback_status') or '-'} | "
                           f"`{draw['job_id'][-20:]}` |")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", type=Path)
    ap.add_argument("reports", type=Path, help="batch-set output directory, or collected repo-script groups")
    ap.add_argument("--nominal", nargs="+", type=Path, required=True, help="corrected nominal fleet reports")
    ap.add_argument("--out", type=Path, required=True, help="new output directory")
    ap.add_argument("--klt", default="klt", help="klt executable with the yield extra")
    args = ap.parse_args()
    try:
        draws, samples = reduce_campaign(args.stage, args.reports, args.nominal)
        if args.out.exists():
            raise ValueError(f"output already exists: {args.out}")
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=args.out.parent) as tmp:
            ready = Path(tmp) / "results"
            ready.mkdir()
            verdicts, yield_report = {}, None
            if samples["measurements"]:
                from mint_records import run_klt_yield
                klt = shutil.which(args.klt)
                if klt is None:
                    raise ValueError(f"cannot find klt yield executable {args.klt}")
                staged = Path(tmp) / "samples/samples.json"
                staged.parent.mkdir()
                staged.write_text(json.dumps(samples, indent=2) + "\n", encoding="utf-8")
                json_report, text_report = run_klt_yield(str(Path(klt).resolve()), staged)
                (ready / "samples").mkdir()
                staged.rename(ready / "samples" / staged.name)
                (ready / "yield-reports").mkdir()
                (ready / "yield-reports/yield.json").write_text(json_report)
                (ready / "yield-reports/yield.txt").write_text(text_report)
                yield_report = json.loads(json_report)
                verdicts = {m["name"]: m["negative_control"]["degradation_detected"]
                            for m in yield_report["measurements"]}
            for point in draws["points"]:
                point["negative_control_detected"] = verdicts.get(point["yield_measurement"])
            with (ready / "draws.json").open("w") as handle:
                json.dump(draws, handle, indent=2)
                handle.write("\n")
            (ready / "summary.md").write_text("\n".join(summary(draws, yield_report)) + "\n")
            ready.rename(args.out)
    except (ValueError, OSError, KeyError, ImportError) as exc:
        ap.exit(1, f"{exc}\n")
    complete = draws["campaign"]["selection"] != "unrecorded"
    if not complete:
        print("Stage predates selection tracking. Coverage is unverified.")
    for point in draws["points"]:
        counts = {kind: pop["counts"] for kind, pop in point["populations"].items()}
        print(point["corner"], point["clock"], counts, "nominal control", point["controls_match_nominal"],
              "yield detected degradation", point["negative_control_detected"])
        if point["yield_unavailable_reason"]:
            print("  Yield unavailable:", point["yield_unavailable_reason"])
        complete &= (point["controls_match_nominal"] and point["negative_control_detected"] is True and
                     all(c[wm.OPEN] == 0 for c in counts.values()))
    return 0 if complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
