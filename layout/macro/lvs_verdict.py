#!/usr/bin/env python3
"""Read one macro LVS report and say whether its verdict is the one wanted.

``layout/macro/lvs.sh`` runs ``klt lvs`` twice -- the intact macro, then with
``--cut`` the negative control -- and this is what turns each raw report into
the one PASS line, or a FAIL. The status alone is not enough on either side:

* the intact compare must be ``match`` with no error, must compare every
  peripheral device and every declared pin (``--devices``, ``--pins``), must
  bind the committed GDS by its sha256 (``environment.layout_sha256``; a
  report over a scratch copy binds the copy), and must rest on net pairs klt
  derived itself (``derived_net_anchors``) -- without them this macro's
  compare reaches no verdict (klayout-tools#5310);
* the cut compare must be ``mismatch`` with exactly one refused top-level pin
  anchor (``--refused``), naming the cut net: that refusal is the broken wire,
  seen. The devices and pins are all still there, so their counts must not
  move: only the compare's answer may;
* either way the layout must have been extracted exactly once, as the
  ``--progress`` log counts it. The net pairs are derived inside the compare,
  so a second extraction means a caller is feeding them by hand again.

    python3 layout/macro/lvs_verdict.py RAW.json PROGRESS.log match LABEL \
        --gds layout/macro/sram_256x32.gds --devices 4476 --pins 109
    python3 layout/macro/lvs_verdict.py RAW.json PROGRESS.log mismatch LABEL \
        --refused CLK --devices 4476 --pins 109

Prints the PASS line. Exits 1 with a FAIL line on stderr otherwise. Stdlib
only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

EXTRACTION_STARTED = re.compile(r"^klt extract: extract_layout started", re.MULTILINE)


class Fail(Exception):
    pass


def refused_pins(report: dict) -> list[str]:
    """The top-level pins whose anchor the comparer refused, in report order."""
    return [m["details"]["anchored_top_level_pin"] for m in report["mismatches"]
            if m["category"] == "hints.rejected"
            and "anchored_top_level_pin" in (m["details"] or {})]


def check(report: dict, progress: str, wanted: str, label: str, gds: str | None,
          refused: str | None, devices: int | None, pins: int | None) -> str:
    """The PASS line for ``report``, or :class:`Fail` saying what is wrong."""
    counts = report["counts"]
    summary = (f"devices {counts['devices']['layout']}/{counts['devices']['reference']}, "
               f"nets {counts['nets']['layout']}/{counts['nets']['reference']}, "
               f"pins {counts['pins']['layout']}/{counts['pins']['reference']}, "
               f"errors {report['error_count']}")

    def want_count(kind: str, expected: int | None) -> None:
        layout, reference = counts[kind]["layout"], counts[kind]["reference"]
        if layout != reference or (expected is not None and layout != expected):
            raise Fail(f"{label}: {kind} {layout}/{reference} per side"
                       + (f", want {expected}" if expected is not None else ", want equal"))

    if report["status"] != wanted:
        raise Fail(f"{label}: `status: {report['status']}`, want `{wanted}` ({summary})")
    extractions = len(EXTRACTION_STARTED.findall(progress))
    if extractions != 1:
        raise Fail(f"{label}: {extractions} layout extractions, want exactly 1")
    want_count("devices", devices)
    want_count("pins", pins)
    anchors = report.get("derived_net_anchors") or {}
    if not anchors.get("enabled") or not anchors.get("pair_count"):
        raise Fail(f"{label}: klt derived no net pairs (options.derive_net_anchors)")
    errors = report["category_error_counts"]
    detail = f", {', '.join(f'{k} {v}' for k, v in sorted(errors.items()))}" if errors else ""
    if wanted == "match":
        if report["error_count"]:
            raise Fail(f"{label}: `status: match` with {report['error_count']} error(s) ({detail})")
        if counts["nets"]["layout"] != counts["nets"]["reference"]:
            raise Fail(f"{label}: nets {counts['nets']['layout']}/{counts['nets']['reference']}, "
                       "want equal")
        bound = report["environment"]["layout_sha256"]
        if gds is None or bound != hashlib.sha256(Path(gds).read_bytes()).hexdigest():
            raise Fail(f"{label}: the report binds layout sha256 {bound}, not {gds}")
        detail += (f", {anchors['pair_count']} net pairs derived in {anchors['rounds']} rounds"
                   f" (+{anchors['skipped_occupied_count']} pinned by name), "
                   f"layout sha256 {bound[:12]}")
    else:
        rejected = refused_pins(report)
        if not refused or rejected != [refused]:
            raise Fail(f"{label}: refused pin anchors {rejected}, want exactly [{refused!r}]")
        if not report["error_count"]:
            raise Fail(f"{label}: `status: mismatch` with no error entry")
    return f"PASS: {label}: `status: {report['status']}` -- {summary}{detail}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("raw", help="the klt lvs --format json report")
    ap.add_argument("progress", help="the run's --progress log (stderr)")
    ap.add_argument("wanted", choices=("match", "mismatch"))
    ap.add_argument("label")
    ap.add_argument("--gds", help="the committed GDS the match must bind by sha256")
    ap.add_argument("--refused", help="the top-level pin whose anchor the mismatch must refuse")
    ap.add_argument("--devices", type=int, help="devices per side the counts must show")
    ap.add_argument("--pins", type=int, help="pins per side the counts must show")
    args = ap.parse_args()
    report = json.loads(Path(args.raw).read_text(encoding="utf-8"))
    progress = Path(args.progress).read_text(encoding="utf-8")
    try:
        print(check(report, progress, args.wanted, args.label, args.gds, args.refused,
                    args.devices, args.pins))
    except Fail as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
