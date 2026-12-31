"""Write the routed wrapper run record. Invoke from the repository root."""

import hashlib
import json
import sys
from pathlib import Path

from scripts.check_artifact_manifests import sha256_of
from views.route.check_route import RECORD_FILES, REPORT


def main() -> None:
    route_dir, top, run_dir, klt_release, lateral, route_s, drc_s = sys.argv[1:]

    reports = Path(route_dir) / "reports"
    report_bytes = (reports / f"{top}.place-and-route.json").read_bytes()
    report = json.loads(report_bytes)
    report_sha256 = hashlib.sha256(report_bytes).hexdigest()
    record = {
        "issue": 855,
        "klt_release": klt_release,
        "klt_version": report["provenance"]["klt_version"],
        "openroad_version": report["engine_version"],
        "pdk": report["provenance"]["pdk"]["name"],
        "pdk_version": report["provenance"]["pdk"]["version"],
        "threads": report["environment"]["threads"],
        "wall_time_s": {
            "place_and_route": float(route_s),
            "drc": float(drc_s),
        },
        "inputs": {path: sha256_of(Path(path)) for path in RECORD_FILES["inputs"]},
        "outputs": {
            path: report_sha256 if path == REPORT else sha256_of(Path(path))
            for path in RECORD_FILES["outputs"]
        },
        # Measured by lateral_clearance.py on the merged GDS the DRC report
        # grades: how far the neighbours' N-well reaches past the macro's outline
        # and how far the macro's own N-well and diffusion stay inside it.
        "lateral_clearance": json.loads(Path(lateral).read_text(encoding="utf-8")),
        # Not committed: the merged stream the DRC report grades.
        "merged_gds_sha256": {"place_and_route": sha256_of(Path(run_dir) / f"{top}.gds")},
    }
    path = reports / f"{top}.run.json"
    with path.open("w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
