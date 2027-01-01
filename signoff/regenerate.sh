#!/usr/bin/env bash
# Regenerate signoff/signoff-report.json -- the committed `klt signoff
# --manifest` tier-verdict report this repo treats as the verdict of record
# for its T1 checklist state (issue #125).
#
# Run from the repo root:
#     ./signoff/regenerate.sh
#
# Grader distribution discipline (load-bearing): this script grades with a
# throwaway venv + the *pip registry wheel* of the pinned klayout-tools
# version, NOT the `klt` already on PATH. An `uv tool install
# git+https://github.com/2AMLogic/klayout-tools` snapshot and the PyPI wheel
# of the same version string are NOT the same code -- observed live for
# 0.5.0: the git-tag snapshot predated the checklist's eleventh item
# ("Power delivery (structural)") and its grading rules, while the PyPI
# 0.5.0 wheel rendered all 11 item rows only from a vendored `--tiers-doc`
# copy of the checklist, with grading rules that predated item 11. The
# active pin is 0.8.0, whose released wheel bundles the eleven-item
# checklist and item 11's grading rules itself, so no `--tiers-doc` is
# passed and the report's `source_doc` is the bundled checklist. Grading
# with the same distribution CI grades with (.github/workflows/ci.yml
# `signoff` job) is what makes the committed report byte-reproducible.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

KLT_VERSION="$(cat "$ROOT/signoff/klt-version")"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# 0. The grading venv (the pinned registry wheel, which also brings the
#    `klayout` module the layout generators need). Created first because
#    step 1 takes the set digest from it and step 1b regenerates the array and
#    macro GDS with it.
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/pip" install --quiet "klayout-tools==$KLT_VERSION"

# 1. Refresh the generic-evidence wrappers' pinned hashes (T1 items 1, 8, 9
#    and 10 cite these wrappers; each pin is a pure derivation from the file
#    or file set the wrapper names, so refreshing is mechanical). A wrapper
#    names either one `source` file (item 8) or an anchored
#    `provenance.input.paths` set (items 1, 9, 10), whose combined digest
#    comes from the pinned wheel's own input_set_digest, the function its
#    grader checks the pin with. The block manifest picks the refreshed hash
#    up in step 1c.
"$WORK/venv/bin/python" - <<'EOF'
import json
import pathlib
import sys

from klayout_tools.signoff import input_set_digest

sys.path.insert(0, "scripts")  # cwd is the repo root
from check_artifact_manifests import sha256_of

wrappers = {
    "1": "design/design.signoff.json",
    "8": "measurements/characterization.signoff.json",
    "9": "sim/testbenches.signoff.json",
    "10": "repo-hygiene.signoff.json",
}


for item, wrapper in wrappers.items():
    path = pathlib.Path(wrapper)
    doc = json.loads(path.read_text())
    input_block = doc["provenance"]["input"]
    if "paths" in input_block:
        for member in input_block["paths"]:
            member["content_hash"] = f"sha256:{sha256_of(pathlib.Path(member['path']))}"
        digest = input_set_digest((m["path"], m["content_hash"]) for m in input_block["paths"])
    else:
        digest = f"sha256:{sha256_of(pathlib.Path(doc['source']))}"
    input_block["content_hash"] = digest
    path.write_text(json.dumps(doc, indent=2) + "\n")
EOF

# 1b. Item 2 (Layout) cites layout/macro/layout.signoff.json, an
#     artifact-anchored generic envelope binding the committed macro GDS
#     (issue #946 re-based the verdict of record on the assembled macro:
#     spec/t1-verdict-scope-decision.md). Its regeneration claim is minted
#     here from a real run: the generator writes into the $WORK scratch dir
#     (through its own -o) and the *regenerated* output is what gets hashed,
#     never the committed file, so the claim cannot be self-fulfilling. If
#     the generator stops reproducing the committed stream byte-for-byte,
#     regenerated_hash differs from the bound input hash and the grader
#     reports stale_artifact. `generator` is echoed by klt, never executed
#     by it.
#     The array envelope layout/layout.signoff.json (issue #284) is no longer
#     cited by the manifest; its claim is still minted the same way, so the
#     file stays a true record of the array generator it names.
"$WORK/venv/bin/python" layout/sram_256x32/generate.py -o "$WORK/regen_array.gds" >/dev/null
"$WORK/venv/bin/python" layout/macro/generate.py -o "$WORK/regen_macro.gds" >/dev/null
python3 - "$WORK" <<'EOF'
import json
import pathlib
import sys

sys.path.insert(0, "scripts")  # cwd is the repo root
from check_artifact_manifests import sha256_of

work = pathlib.Path(sys.argv[1])


# envelope -> (bound GDS, generator command, scratch output of the run above)
envelopes = {
    "layout/macro/layout.signoff.json": (
        "layout/macro/sram_256x32.gds",
        "python3 layout/macro/generate.py",
        "regen_macro.gds",
    ),
    "layout/layout.signoff.json": (
        "layout/sram_256x32/sram_256x32_array.gds",
        "python3 layout/sram_256x32/generate.py",
        "regen_array.gds",
    ),
}
for envelope, (gds, generator, regen_name) in envelopes.items():
    path = pathlib.Path(envelope)
    doc = json.loads(path.read_text())
    doc["provenance"]["input"] = {"path": gds, "content_hash": f"sha256:{sha256_of(pathlib.Path(gds))}"}
    doc["provenance"]["regeneration"] = {
        "generator": generator,
        "regenerated_hash": f"sha256:{sha256_of(work / regen_name)}",
    }
    path.write_text(json.dumps(doc, indent=2) + "\n")
EOF

# 1c. Re-pin every manifest citation from the cited file's own
#     provenance.input.content_hash (per part for item 11's list), so a
#     re-minted report is never re-pinned by hand: the manifest only ever
#     relays a pin the cited file already records. A cited file that records
#     none (item 6's yield report) is left as it is. Each file is read once,
#     so every citation of it gets the same pin.
python3 - <<'EOF'
import functools
import json
import pathlib


@functools.cache
def input_pin(file):
    cited = json.loads(pathlib.Path(file).read_text())
    provenance = cited.get("provenance") or {}
    return (provenance.get("input") or {}).get("content_hash")


manifest_path = pathlib.Path("signoff/block-manifest.json")
manifest = json.loads(manifest_path.read_text())
for entry in manifest["evidence"].values():
    for citation in entry if isinstance(entry, list) else [entry]:
        own_pin = input_pin(citation["file"])
        if own_pin:
            citation["content_hash"] = own_pin
manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
EOF

# 2. Grade the block manifest with the pinned registry wheel. The release
#    identity check (package version, v<version> tag, strict Boolean
#    is_release) and the grading invocation (exit 0/3 = rendered report) are
#    the one contract shared with CI, scripts/ci/signoff_grader.py. The report
#    lands in $WORK first, so a failed grade never truncates the committed one.
#    That contract also refuses a `met` item whose cited DRC, LVS, ERC or PEX
#    report was made from a different input than the committed one: nothing
#    above runs those checks, so steps 1b and 1c alone would re-pin a changed
#    layout onto reports of the old one (issue #2601). Regenerate the reports
#    the message names, then run this script again.
python3 "$ROOT/scripts/ci/signoff_grader.py" --klt "$WORK/venv/bin/klt" \
    > "$WORK/signoff-report.json"
mv "$WORK/signoff-report.json" signoff/signoff-report.json

python3 - "$KLT_VERSION" <<'EOF'
import json
import sys

report = json.load(open("signoff/signoff-report.json"))
print(f"graded with klayout-tools=={sys.argv[1]} (PyPI registry wheel)")
print(f"{report['block']}: kind={report['kind']} tier={report['tier']} "
      f"T1 {report['t1_met_count']}/{report['t1_item_count']} items met")
for item in report["items"]:
    if item["tier"] == "T1":
        marker = "MET  " if item["status"] == "met" else "UNMET"
        print(f"  [{marker}] #{item['id']:<2} {item['title']}"
              f"{'' if item['status'] == 'met' else ' -- ' + str(item['reason'])}")
EOF
