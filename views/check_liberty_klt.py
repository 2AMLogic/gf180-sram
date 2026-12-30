"""Reproduce the committed klt Liberty report and exercise its negative controls."""

import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEF = Path("views/sram_256x32.lef")
LIB_DIR = Path("views/liberty")
REPORT = Path("views/reports/sram_256x32.liberty-check.json")


def read_views(version: str, paths: list[Path], expected_exit: int) -> dict:
    result = subprocess.run(
        [
            "uvx",
            "--from",
            f"klayout-tools=={version}",
            "klt",
            "liberty",
            "check",
            "--lef",
            LEF,
            "--format",
            "json",
            *paths,
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if not result.stdout:
        raise SystemExit(
            f"FAIL: klt exited {result.returncode} without a Liberty report"
        )
    report = json.loads(result.stdout)
    if result.returncode != expected_exit:
        raise SystemExit(
            f"FAIL: klt exited {result.returncode}, expected {expected_exit}. "
            f"Findings: {report['findings']}"
        )
    return report


def main():
    # One release for the report and both controls, even if the pin file changes.
    version = (ROOT / "views/klt-liberty-version").read_text().strip()
    # Relative inputs keep host paths out of the report. klt preserves input order.
    paths = sorted(path.relative_to(ROOT) for path in (ROOT / LIB_DIR).glob("*.lib"))
    report = read_views(version, paths, expected_exit=0)
    if report != json.loads((ROOT / REPORT).read_text()):
        raise SystemExit(f"FAIL: klt Liberty report differs from {REPORT}")
    print(
        f"PASS: klt read {report['file_count']} Liberty views, "
        f"{report['finding_count']} findings, matching {REPORT}"
    )

    source = ROOT / LIB_DIR / "sram_256x32__tt_025C_3v30.lib"
    text = source.read_text()
    # Each copy keeps the library's filename so the mutation is its only defect.
    with tempfile.TemporaryDirectory() as work:
        copy = Path(work) / source.name
        for code, pattern, replacement in (
            ("lef_only_pins", r"    pg_pin \(VSS\) \{[^}]*\}\n", ""),
            (
                "table_shape",
                r'(cell_rise \(clk_to_q\) \{[^}]*?values \("[^",]+),[^"]+',
                r"\1",
            ),
        ):
            mutated, count = re.subn(pattern, replacement, text)
            if count != 1:
                raise SystemExit(
                    f"FAIL: expected one mutation for {code}, found {count}"
                )
            copy.write_text(mutated)
            findings = read_views(version, [copy], expected_exit=1)["findings"]
            if [finding["code"] for finding in findings] != [code]:
                raise SystemExit(f"FAIL: expected {code}, got {findings}")
            print(f"PASS: klt rejected the scratch view with {code}")


if __name__ == "__main__":
    main()
