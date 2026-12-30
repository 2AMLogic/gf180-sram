"""Reduce staged far-cell mismatch reports into per-draw outcomes and a klt yield sample set."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import margin_mc as mc
from margin_mc import wm, wp


def expected_samples(request):
    """Replay klt's draw generator for this single-PVT, mismatch-only request."""
    from klayout_tools import sim_injected
    from klayout_tools.sim_monte_carlo import derive_mc_seed

    spec = request["monte_carlo"]
    declarations, scale = sim_injected.validate(spec)
    resolved = sim_injected.resolve(declarations, [(wm.TB_DIR / mc.OVERLAY).read_text()])
    proc = derive_mc_seed(spec["seed"], "process", 0, "fixed")
    for index in range(spec["n"]):
        mismatch = derive_mc_seed(spec["seed"], "mismatch", 0, index)
        draws = sim_injected.draw(resolved, mismatch, scale)
        # These are the fields klt publishes in corners[].monte_carlo.injected.
        injected = [{k: v for k, v in draw.items() if k not in ("param", "scale")} for draw in draws]
        yield {"sample_index": index, "seed": derive_mc_seed(spec["seed"], "rndseed", proc, mismatch) or 1,
               "mismatch_seed": mismatch, "process_seed": proc, "injected": injected}


def summarize(row):
    """Keep the actual case verdicts and the lower bounds at publication precision."""
    cases = {}
    for key, case in row["cases"].items():
        result = {"status": case["status"], "why": case["why"], "floor": case["floor"]}
        if case["status"] == wm.PASS:
            result["headroom_mv"] = int(case["headroom"] // wm.MILLIVOLT)
        cases[key] = result
    result = {"status": row["status"], "why": row["why"], "cases": cases}
    if row["status"] == wm.PASS:
        result["headroom_mv"] = min(c["headroom_mv"] for c in cases.values())
    return result


def population_record(draws, report_sha256):
    counts = dict.fromkeys((wm.PASS, wm.FAIL, wm.OPEN), 0)
    for draw in draws:
        counts[draw["status"]] += 1
    return {"report_sha256": report_sha256, "draws": draws, "counts": counts}


def read_population(path, label, pair, tag, req):
    expected = list(expected_samples(req))
    draws = [{**{k: v for k, v in sample.items() if k != "injected"},
              "status": wm.OPEN, "why": "not collected"} for sample in expected]
    if not path.exists():
        return population_record(draws, None)

    raw = path.read_bytes()
    report = json.loads(raw, parse_float=Decimal)
    deck = mc.deck_name(tag)
    if Path(str((report.get("netlist") or {}).get("path"))).name != deck:
        raise ValueError(f"{path}: expected {deck}")
    wp.verify_netlist(report, deck, extra_includes=(wm.deck_name(tag), mc.OVERLAY, wm.ROW_DUT))
    env = report["environment"]
    jobs = wm.verify_request(report, deck, req, batch_only=True)
    spec = req["monte_carlo"]
    for key in ("seed", "n", "vary", "injected_scale"):
        if (env.get("monte_carlo") or {}).get(key) != spec[key]:
            raise ValueError(f"{path}: environment.monte_carlo.{key} differs from the request")

    unit, = req["corners"]["units"]
    enabled = unit["params"]["wmwrite"]
    ids = {f"{label}/params:wmwrite={enabled}/mc{i}": i for i in range(len(expected))}
    seen = set()
    for corner in report["corners"]:
        cid = corner.get("corner_id")
        if cid not in ids or cid in seen:
            raise ValueError(f"{path}: unexpected or repeated corner {cid}")
        seen.add(cid)
        index = ids[cid]
        result = draws[index]
        if reason := wm.unrun_reason(corner):
            result["why"] = reason
            continue
        if (corner.get("process") != unit["process"]["name"] or corner.get("supply_v") !=
                json.loads(json.dumps(unit["supply_v"]), parse_float=Decimal)
                or corner.get("temperature_c") != unit["temperature_c"] or corner.get("params") != unit["params"]
                or any(corner.get(k) for k in ("nodeset", "initial_conditions", "options", "analysis_args"))):
            raise ValueError(f"{path}: reported axes or simulation overrides differ for {cid}")
        # Compare decimal readings with the exact JSON representation of klt's floats.
        want = json.loads(json.dumps(expected[index]), parse_float=Decimal)
        if corner.get("monte_carlo") != want:
            raise ValueError(f"{path}: seed or injected device draw differs for {cid}")
        result["job_id"] = jobs[cid]
        if corner.get("status") == "pass":
            values = wm.measurement_values(corner)
            if values.get("write_enabled") != enabled:
                result["why"] = "applied observer write-enable differs from the request or is missing"
                continue
            # ngspice prints these .meas results to six significant digits.
            # A zero mismatch-off coefficient must read exactly zero.
            if not all(values.get(mc.coefficient_probe(x)) is not None and
                       math.isclose(values[mc.coefficient_probe(x)], float(x["relative_delta"]), rel_tol=5e-6)
                       for x in want["injected"]):
                result["why"] = "measured observer coefficients differ from the replayed device draw or are missing"
                continue
        result.update(summarize(wm.grade(corner, *pair)))
    return population_record(draws, hashlib.sha256(raw).hexdigest())


def controls_match_nominal(controls, nominal):
    """All controls must repeat at publication precision and agree with nominal."""
    if nominal["status"] == wm.OPEN or not controls:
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


def yield_population(population):
    return {
        "samples": [d["headroom_mv"] / 1000 for d in population["draws"] if d["status"] == wm.PASS],
        "failed_unmeasurable": population["counts"][wm.FAIL],
        "errored": population["counts"][wm.OPEN],
    }


def yield_unavailable_reason(anchored, degraded, mm, nc):
    if not anchored:
        return "mismatch-off controls did not reproduce the nominal result"
    if not degraded:
        return "no measured baseline write failure in the disabled-write control"
    # KLT fits a distribution to numerical mismatch samples. Its negative
    # control only evaluates empirical yield, so measured failures count there.
    if mm["counts"][wm.PASS] < 2:
        return "fewer than two numerical mismatch samples"
    if nc["counts"][wm.PASS] + nc["counts"][wm.FAIL] < 2:
        return "fewer than two measured disabled-write draws"
    return None


def reduce_campaign(stage, reports, nominal_reports):
    plan = json.loads((stage / "campaign.json").read_text())
    nominal, nominal_hashes = wm.fold_with_hashes(nominal_reports, batch_only=True)
    points, measurements = [], []
    seen = set()
    for label, clock in plan["points"]:
        if (label, clock) in seen:
            raise ValueError(f"duplicate campaign point {label} {clock}")
        seen.add((label, clock))
        row = nominal[label, clock]
        anchor = summarize(row)
        populations = {}
        for kind in mc.KINDS:
            tag, req = mc.make_request(label, clock, kind, plan["counts"][kind], plan["seed"],
                                       plan["testbench_from_requests"])
            stem = mc.request_stem(label, clock, kind)
            if json.loads((stage / "requests" / f"{stem}.json").read_text()) != req:
                raise ValueError(f"{stem}: staged request differs from the campaign")
            populations[kind] = read_population(reports / stem / "report.json", label, row["pair"], tag, req)

        mm, nc = populations["mm"], populations["nc"]
        anchored = controls_match_nominal(populations["ctrl"]["draws"], anchor)
        degraded = any(c["why"] == "test cell not written by the actual waveforms"
                       for d in nc["draws"] for c in d.get("cases", {}).values())
        reason = yield_unavailable_reason(anchored, degraded, mm, nc)
        points.append({"corner": label, "clock": clock, "high_low_ns": row["pair"], "nominal": anchor,
                       "controls_match_nominal": anchored, "disabled_write_failed": degraded,
                       "yield_unavailable_reason": reason, "populations": populations})
        if reason is None:
            measurements.append({"name": f"far_cell_headroom@{label}/{clock}", "unit": "V", **yield_population(mm),
                                 "limits": {"min": 0.001}, "source_corners": [label],
                                 "negative_control": {**yield_population(nc),
                                                      "description": "observer write gates disabled after preset"}})
    return {"campaign": plan, "nominal_report_sha256": nominal_hashes, "points": points}, {"measurements": measurements}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", type=Path)
    ap.add_argument("reports", type=Path, help="batch-set output directory")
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
            verdicts = {}
            if samples["measurements"]:
                from mint_records import run_klt_yield
                payload = json.dumps(samples, indent=2) + "\n"
                (ready / "samples").mkdir()
                (ready / "samples/samples.json").write_text(payload)
                klt = shutil.which(args.klt)
                if klt is None:
                    raise ValueError(f"cannot find klt yield executable {args.klt}")
                js, txt = run_klt_yield(str(Path(klt).resolve()), "samples.json", payload)
                (ready / "yield-reports").mkdir()
                (ready / "yield-reports/yield.json").write_text(js.stdout)
                (ready / "yield-reports/yield.txt").write_text(txt.stdout)
                verdicts = {m["name"]: m["negative_control"]["degradation_detected"]
                            for m in json.loads(js.stdout)["measurements"]}
            for point in draws["points"]:
                name = f"far_cell_headroom@{point['corner']}/{point['clock']}"
                point["negative_control_detected"] = verdicts.get(name)
            (ready / "draws.json").write_text(json.dumps(draws, indent=2) + "\n")
            ready.rename(args.out)
    except (ValueError, OSError, KeyError, ImportError) as exc:
        ap.exit(1, f"{exc}\n")
    complete = True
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
