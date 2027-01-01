#!/usr/bin/env python3
"""Write a klt report into the repository without this host's paths (#109, #340).

    commit_report.py commit RAW OUT --root ROOT --work WORK [--drop FIELD ...]
        [--set FIELD=VALUE ...] [--set-format FIELD=TEMPLATE ...]
        [--print TEMPLATE] [--allow-prefix PREFIX ...]

In this order:

1. `--drop` removes top-level fields, such as the bulk `devices` array.
2. ROOT/ and WORK/ are cut out of every string at any depth. No field is named
   here, so a field that klt adds later is covered too.
3. `--set` and then `--set-format` write top-level fields. A template is a
   `str.format` string over the report's own fields.
4. `klt env-provenance lint-envelope` checks the result. OUT is written only if
   no absolute path is left.
5. `--print` prints a summary line from a template.

A run that is refused at any step leaves OUT as it was. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LINT = ("klt", "env-provenance", "lint-envelope")
KLT_VERSION_FILE = Path(__file__).resolve().parents[2] / "signoff" / "klt-version"


def scrub(node, prefixes):
    """`node` with every prefix cut out of its strings. Containers are edited in place."""
    if isinstance(node, str):
        for prefix in prefixes:
            if node == prefix:
                return "."
            node = node.replace(prefix + "/", "")
    elif isinstance(node, (dict, list)):
        for key, value in node.items() if isinstance(node, dict) else enumerate(node):
            node[key] = scrub(value, prefixes)
    return node


def render(option, template, report):
    try:
        return template.format(**report)
    except Exception as exc:  # str.format raises many types on a bad template
        sys.exit(f"FATAL: {option} template {template!r} does not fit the report: {exc!r}. Nothing was written.")


def lint(text, raw, allow_prefix):
    """Exit unless klt finds no absolute path in `text`. Messages name RAW, which outlives this run."""
    if shutil.which("klt") is None:
        sys.exit(
            f"FATAL: klt is required on PATH to check {raw}. Nothing was written.\n"
            f'  pip install "klayout-tools=={KLT_VERSION_FILE.read_text().strip()}"'
        )
    allow = [arg for prefix in allow_prefix for arg in ("--allow-prefix", prefix)]
    with tempfile.NamedTemporaryFile("w", suffix=".json") as staged:
        staged.write(text)
        staged.flush()
        proc = subprocess.run([*LINT, "--format", "json", *allow, staged.name], capture_output=True, text=True)
    if proc.returncode == 3:  # findings: name the fields, never the leaking text
        fields = [finding["field"] for file in json.loads(proc.stdout)["files"] for finding in file["findings"]]
        sys.exit(
            f"FATAL: absolute host path in field(s) {', '.join(fields)} of {raw}. Nothing was written.\n"
            f"  To see it: {' '.join(LINT)} {raw}\n"
            "  Pass klt a path under the checkout or the scratch directory, replace the field\n"
            "  with --set, or allow a machine-wide install location with --allow-prefix."
        )
    if proc.returncode:
        sys.exit(f"FATAL: klt exited {proc.returncode} while checking {raw}. Nothing was written.\n{proc.stderr}")


def assignment(text):
    field, equals, value = text.partition("=")
    if not equals or not field.isidentifier():
        raise argparse.ArgumentTypeError(f"expected a top-level FIELD=VALUE, got {text!r}")
    return field, value


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["commit"])
    parser.add_argument("raw")
    parser.add_argument("out")
    parser.add_argument("--root", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--drop", action="append", default=[])
    parser.add_argument("--set", action="append", default=[], type=assignment)
    parser.add_argument("--set-format", action="append", default=[], type=assignment)
    parser.add_argument("--print", default="")
    parser.add_argument("--allow-prefix", action="append", default=[])
    args = parser.parse_args()

    report = json.loads(Path(args.raw).read_text())
    for field in args.drop:
        report.pop(field, None)
    # A tool may report the resolved form of either directory. Longest first,
    # so that a WORK inside ROOT goes as a whole. An empty ROOT or WORK, or "/",
    # is no prefix: it would cut "/" out of every string, and the check below
    # would then find no absolute path.
    forms = [form.rstrip("/") for path in (args.work, args.root) if path for form in (path, os.path.realpath(path))]
    scrub(report, sorted(filter(None, dict.fromkeys(forms)), key=len, reverse=True))
    report.update(args.set)
    for field, template in args.set_format:
        report[field] = render(f"--set-format {field}", template, report)
    summary = render("--print", args.print, report)

    text = json.dumps(report, indent=2) + "\n"
    lint(text, args.raw, args.allow_prefix)
    Path(args.out).write_text(text)
    if summary:
        print(summary)


if __name__ == "__main__":
    main()
