#!/usr/bin/env python3
"""sim/lib/mint_sim_envelope.py -- mint the T1 item-5 corner-verification
evidence envelope from the committed append-only corner records.

Issue #128 (T1 item 5, "Full corner verification vs a ratified spec"): the
27-corner PVT sweep exists, passed, and is committed as five append-only
records under sim/*/records/ (per corner: raw measured values), with the
derived sim/signoff-summary.md rendering the per-corner PASS/FAIL rollup --
but none of it was ever minted as a `klt sim` JSON envelope, the only
evidence kind `klt signoff`'s tier-verdict mode accepts for this item.
The sweep cannot simply be *re-run* under `klt sim`: the verb's measurement
contract is ngspice `.meas` cards over a bare circuit body
(docs/cli/sim.md, "Request"), and this block's three binding methodologies
are not expressible as `.meas` cards -- read/hold SNM is a
butterfly-square fit over two independently swept VTC curves
(`sim/lib/snm_extract.py --pair`, Issue #26's two-half-cell derivation)
and write margin is a write-trip bisection search inside the testbench's
own `.control` block (`sim/write-margin/testbench/tb_write_margin.spice`).
Re-running those measurements under `klt sim` would mean abandoning the
ratified methodology, not "minting from records". Per issue #128 this
script therefore *mints* the envelope from the committed records instead:
it transcribes every per-corner value verbatim from the five records (the
same parsing `sim/lib/render_signoff_table.py` already does), applies the
same verdict rule, and stamps the result with the shape `klt signoff`'s
tier-verdict mode recognizes as a `klt sim` envelope
(`measurements[]` + `corner_count`, docs/design-evidence-tiers.md item 5).

Honesty contract, load-bearing, all in the output's `mint` block:

- The envelope **discloses that it was minted, not run**: no `klt_version`
  appears in its provenance (a live `klt sim` report would carry one), and
  the mint block names this renderer, the exact five records each value
  was transcribed from (by committed path + sha256), the verdict rule, and
  why the sweep was not hosted by `klt sim` itself.
- It is a **pure derivation** (like sim/signoff-summary.md and
  measurements/characterization-report.md): reading only committed records,
  running no simulation, embedding no timestamp, and emitting byte-identical
  output for identical inputs -- so CI can (and does, as check 6 in
  scripts/ci/check_evidence_format.py) require the committed envelope to
  match this renderer exactly, the same freshness enforcement checks 4/5
  apply to the other two derivations.
- Its `provenance.input.content_hash` pins the **record aggregate** (the
  sha256 of the five record files' bytes concatenated in this script's
  fixed order) so the signoff manifest can cite it with a content hash the
  grader verifies inside the envelope -- the same pin discipline items
  3/4/7's citations use for their own inputs. Each selected record is read
  once, by the claim selector that recognizes its Claim line (#675, #729):
  the selection, its bytes and the parsed values all come from the one
  `load_evidence()` `sim/lib/render_signoff_table.py` resolves for the
  signoff summary and `measurements/generate_report.py` (#669), so a
  record's own digest, the aggregate and the transcribed values cannot
  come from different versions of one path.

Verdict rule, per `spec/sram.md`'s "### Signoff definition" (the same rule
`sim/lib/render_signoff_table.py` applies):

- read SNM, hold SNM, write margin (write trip voltage): PASS iff the
  recorded value is strictly `> 0` V, at all 27 corners;
- read/write access time: the spec only requires these be *recorded*, so
  a measured value contributes a `reported` measurement (with the slowest
  -- binding -- corner recorded as its worst case), never a failure;
- a corner with no valid measurement (`OPEN` in the record) renders the
  whole envelope `errored` -- it never silently drops. The OPEN row stays
  in `corners[]` and its family's measurement carries `status: error`;
  that measurement still reports its binding case over the corners that
  were measured, and omits it only when the whole family is OPEN.

Both reports -- this envelope and measurements/characterization-report.md
-- take a family's binding case from the one selector
`render_signoff_table.binding_corner()` (issue #647): the minimum for a
bounded row, the maximum for a recorded access time, the first ratified
corner on a tie, and no binding case when nothing was measured.

A measured bounded value's verdict is that module's
`render_signoff_table.verdict_threshold()`, lowercased for the JSON, and
the limit it is verdicted against is the one `BOUNDED_LIMIT_MIN` this
envelope also reports as `limits.min` and measures both of its margins
from (issue #824), so one comparison backs the Markdown rollups, the
characterization report and this envelope. A missing measurement never
reaches the verdict: it stays the envelope's own error.

Usage:
    python3 sim/lib/mint_sim_envelope.py [repo-root] > sim/signoff-sim-envelope.json

Output: the minted envelope as JSON on stdout.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corner_matrix import corner_id, corners  # noqa: E402 (path-injected sibling import)
from render_signoff_table import (  # noqa: E402 (path-injected sibling import)
    BOUNDED_FAMILIES,
    BOUNDED_LIMIT_MIN,
    CORNER_ORDER,
    RECORD_CLAIMS,
    binding_corner,
    load_evidence,
    verdict_threshold,
)
from repo_root import find_repo_root  # noqa: E402

# The five append-only corner records, in RECORD_CLAIMS order (the single
# owner in render_signoff_table.py, #479): the aggregate input hash
# concatenates the five files' bytes in that order, so the pin is a
# deterministic function of exactly these files. The envelope's
# measurement names are the records' own RESULT keys, and which rows the
# Signoff definition bounds comes from BOUNDED_FAMILIES -- neither is
# restated here.


def main() -> int:
    repo_root = Path(sys.argv[1]) if len(sys.argv) > 1 else find_repo_root(Path(__file__))

    # One read per selected record (#675, #729): the shared loader's claim
    # selector reads each record to recognize its Claim line, and those
    # bytes feed its digest, the aggregate pin and the parsed values, so a
    # record replaced under this run cannot leave the Claim check and any
    # of them disagreeing.
    selected, per_row_values = load_evidence(repo_root)

    records: list[dict[str, str]] = []
    # The aggregate input pin: sha256 over the five record files' bytes,
    # concatenated in RECORD_CLAIMS order -- a deterministic function of
    # exactly the files whose values the envelope transcribes.
    aggregate = hashlib.sha256()
    for record in selected.values():
        records.append(
            {
                "file": record.path.relative_to(repo_root).as_posix(),
                "sha256": hashlib.sha256(record.data).hexdigest(),
            }
        )
        aggregate.update(record.data)
    aggregate_hash = f"sha256:{aggregate.hexdigest()}"

    measurements_rollup: list[dict[str, object]] = []
    corner_rows: list[dict[str, object]] = []
    errored = 0

    for process, temp_c, vdd in corners():
        cid = corner_id(process, temp_c, vdd)
        corner_measurements: list[dict[str, object]] = []
        corner_status = "pass"
        for family, (_sub, _claim, key, unit) in RECORD_CLAIMS.items():
            value = per_row_values[family].get(cid)
            entry: dict[str, object] = {"name": key, "unit": unit}
            if value is None:
                # A corner with no valid measurement for this row: an OPEN
                # record result renders this corner errored, never dropped.
                entry.update({"value": None, "status": "error"})
                corner_status = "error"
                errored += 1
            elif family in BOUNDED_FAMILIES:
                status = verdict_threshold(value).lower()
                entry.update(
                    {
                        "value": value,
                        "status": status,
                        "margin": value - BOUNDED_LIMIT_MIN,
                    }
                )
                if status == "fail" and corner_status != "error":
                    corner_status = "fail"
            else:
                # spec/sram.md only requires access times be recorded: a
                # measured value is reported, never compared against a
                # threshold (the same rule render_signoff_table.py applies).
                entry.update({"value": value, "status": "reported"})
            corner_measurements.append(entry)
        corner_rows.append(
            {
                "corner_id": cid,
                "process": process,
                "supply_v": {"vdd": float(vdd)},
                "temperature_c": float(temp_c),
                "status": corner_status,
                "measurements": corner_measurements,
                "diagnostics": [],
                "artifacts": {
                    "log": None,
                    "raw": None,
                    "waveform": None,
                    "deck": None,
                },
            }
        )

    failed = sum(1 for c in corner_rows if c["status"] == "fail")
    status = "error" if errored else ("fail" if failed else "pass")

    for family, (_sub, _claim, key, unit) in RECORD_CLAIMS.items():
        values = per_row_values[family]
        row_open = any(values.get(cid) is None for cid in CORNER_ORDER)
        binding = binding_corner(values, family in BOUNDED_FAMILIES)
        measurement: dict[str, object] = {
            "name": key,
            "unit": unit,
        }
        if family in BOUNDED_FAMILIES:
            measurement["limits"] = {"min": BOUNDED_LIMIT_MIN}
            if binding is None:
                # The whole family is OPEN: no measured corner binds.
                measurement["status"] = "error"
            else:
                binding_id, binding_value = binding
                measurement["worst_case"] = {
                    "corner_id": binding_id,
                    "value": binding_value,
                    "margin": binding_value - BOUNDED_LIMIT_MIN,
                }
                measurement["status"] = (
                    "error" if row_open else verdict_threshold(binding_value).lower()
                )
        else:
            measurement["status"] = "error" if row_open else "reported"
            if binding is not None:
                # For a recorded-only row the *slowest* corner is the binding
                # one -- the corner an access-time spec limit would bind first.
                measurement["slowest_case"] = {
                    "corner_id": binding[0],
                    "value": binding[1],
                }
            measurement["note"] = (
                "spec/sram.md requires this row be recorded, not bounded -- "
                "no pass/fail verdict applies; the slowest corner is "
                "recorded as the binding case"
            )
        measurements_rollup.append(measurement)

    envelope: dict[str, object] = {
        "schema_version": 3,
        "status": status,
        "corner_count": len(corner_rows),
        "passed": sum(1 for c in corner_rows if c["status"] == "pass"),
        "failed": failed,
        "errored": errored,
        "metrics": {
            "sim__corner__count": len(corner_rows),
            "sim__corner__passed_count": sum(
                1 for c in corner_rows if c["status"] == "pass"
            ),
            "sim__corner__failed_count": failed,
            "sim__corner__errored_count": errored,
        },
        "mint": {
            "minted_by": "sim/lib/mint_sim_envelope.py",
            "disclosure": (
                "Minted from the committed append-only corner records below, "
                "NOT produced by a live `klt sim` ngspice sweep. This block's "
                "three binding methodologies are not expressible as ngspice "
                ".meas cards over a bare circuit body (read/hold SNM is a "
                "butterfly-square fit over two independently swept VTC "
                "curves, sim/lib/snm_extract.py --pair; write margin is a "
                "write-trip bisection inside the testbench's own .control "
                "block), so no `klt sim` request can host them; the "
                "committed records were swept by the since-retired "
                "sim/lib/run_corner_sweep.sh launcher (#230 deck-mode "
                "cutover). Every value below is transcribed verbatim from "
                "the named records; re-run those methodologies under a "
                "future `klt sim` able to host them and retire this mint."
            ),
            "verdict_rule": (
                "spec/sram.md '### Signoff definition' -- the same rule "
                "sim/lib/render_signoff_table.py applies: read SNM, hold SNM, "
                "and write margin PASS iff strictly > 0 V at all 27 corners; "
                "read/write access time are recorded only, never bounded."
            ),
            "recorded_from": records,
        },
        "provenance": {
            "input": {"content_hash": aggregate_hash, "role": "corner-records"},
            "note": (
                "no klt_version here on purpose: no klt invocation produced "
                "this envelope (see the mint block); the input pin is the "
                "sha256 of the five record files' bytes concatenated in "
                "mint.recorded_from order"
            ),
        },
        "measurements": measurements_rollup,
        "corners": corner_rows,
    }

    json.dump(envelope, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
