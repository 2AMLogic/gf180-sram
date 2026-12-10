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
#    `klayout` module the layout generator needs). Created first because
#    step 1b regenerates the array GDS with it.
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/pip" install --quiet "klayout-tools==$KLT_VERSION"

# 1. Refresh the generic-evidence wrappers' pinned hashes (T1 items 1, 8, 9
#    and 10 cite these wrappers; each pin is a pure derivation from the file
#    or file set the wrapper names, so refreshing is mechanical). A wrapper
#    names either one `source` file (item 8) or an anchored
#    `provenance.input.paths` set (items 1, 9, 10), whose combined digest is
#    klt's input_set_digest: sha256 over "<hex>  <path>\n" lines sorted
#    bytewise by path. The block manifest picks the refreshed hash up in
#    step 1c.
python3 - <<'EOF'
import hashlib
import json
import pathlib

wrappers = {
    "1": "design/design.signoff.json",
    "8": "measurements/characterization.signoff.json",
    "9": "sim/testbenches.signoff.json",
    "10": "repo-hygiene.signoff.json",
}


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


for item, wrapper in wrappers.items():
    path = pathlib.Path(wrapper)
    doc = json.loads(path.read_text())
    input_block = doc["provenance"]["input"]
    if "paths" in input_block:
        for member in input_block["paths"]:
            member["content_hash"] = f"sha256:{sha(member['path'])}"
        lines = "".join(
            f"{m['content_hash'].removeprefix('sha256:')}  {m['path']}\n"
            for m in sorted(input_block["paths"], key=lambda m: m["path"].encode())
        )
        digest = hashlib.sha256(lines.encode()).hexdigest()
    else:
        digest = sha(doc["source"])
    input_block["content_hash"] = f"sha256:{digest}"
    path.write_text(json.dumps(doc, indent=2) + "\n")
EOF

# 1b. Item 2 (Layout) cites layout/layout.signoff.json, an artifact-anchored
#     generic envelope binding the committed array GDS. Its regeneration claim
#     is minted here from a real run: the generator writes into the $WORK
#     scratch dir and the *regenerated* output is what gets hashed, never the
#     committed file, so the claim cannot be self-fulfilling. If the generator
#     stops reproducing the committed stream byte-for-byte, regenerated_hash
#     differs from the bound input hash and the grader reports stale_artifact.
#     `generator` is echoed by klt, never executed by it.
"$WORK/venv/bin/python" layout/sram_256x32/generate.py -o "$WORK/regen_array.gds" >/dev/null
python3 - "$WORK/regen_array.gds" <<'EOF'
import hashlib
import json
import pathlib
import sys

regen = f"sha256:{hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest()}"
gds = "layout/sram_256x32/sram_256x32_array.gds"
committed = f"sha256:{hashlib.sha256(pathlib.Path(gds).read_bytes()).hexdigest()}"

path = pathlib.Path("layout/layout.signoff.json")
doc = json.loads(path.read_text())
doc["provenance"]["input"] = {"path": gds, "content_hash": committed}
doc["provenance"]["regeneration"] = {
    "generator": "python3 layout/sram_256x32/generate.py",
    "regenerated_hash": regen,
}
path.write_text(json.dumps(doc, indent=2) + "\n")
EOF

# 1c. Re-pin every manifest citation from the cited file's own
#     provenance.input.content_hash (per part for item 11's list), so a
#     re-minted report is never re-pinned by hand: the manifest only ever
#     relays a pin the cited file already records. A cited file that records
#     none (item 6's yield report) is left as it is.
python3 - <<'EOF'
import json
import pathlib

manifest_path = pathlib.Path("signoff/block-manifest.json")
manifest = json.loads(manifest_path.read_text())
for entry in manifest["evidence"].values():
    for citation in entry if isinstance(entry, list) else [entry]:
        cited = json.loads(pathlib.Path(citation["file"]).read_text())
        provenance = cited.get("provenance") or {}
        own_pin = (provenance.get("input") or {}).get("content_hash")
        if own_pin:
            citation["content_hash"] = own_pin
manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
EOF

# 2. Grade the block manifest with the pinned registry wheel. The release
#    identity check (package version, v<version> tag, strict Boolean
#    is_release) and the grading invocation (exit 0/3 = rendered report) are
#    the one contract shared with CI, scripts/ci/signoff_grader.py. The report
#    lands in $WORK first, so a failed grade never truncates the committed one.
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
