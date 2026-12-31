"""Check the raw-byte SHA-256 pins refreshed by signoff/regenerate.sh step 1.

The full klt signoff job grades the set digests, single-source wrappers and
manifest. This offline gate checks the individual members of the three sets.
"""

import json
import os
import sys
from pathlib import Path

# Resolved from this file, not the cwd: the tree being checked may be another root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_artifact_manifests import sha256_of  # noqa: E402  (path-injected import)

WRAPPERS = {
    "repo-hygiene.signoff.json": 10,
    "design/design.signoff.json": 1,
    "sim/testbenches.signoff.json": 9,
}


def reject_constant(token: str):
    raise ValueError(f"invalid JSON constant {token}")


def read_members(wrapper: str) -> list[dict]:
    with open(wrapper, encoding="utf-8-sig") as source:
        document = json.load(source, parse_constant=reject_constant)
    members = document["provenance"]["input"]["paths"]
    if not isinstance(members, list) or not members:
        raise ValueError("provenance.input.paths must be a non-empty array")
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("each member must be an object")
        for field in ("path", "content_hash"):
            value = member.get(field)
            if not isinstance(value, str) or "\0" in value:
                raise ValueError(f"member {field} must be a NUL-free string")
            # json.load accepts escaped lone surrogates, which cannot be
            # represented in a UTF-8 path or drift diagnostic.
            value.encode("utf-8")
    return members


def error(message: str) -> int:
    print(f"check-signoff-pins: {message}", file=sys.stderr)
    return 2


def main() -> int:
    total = 0
    violations = 0
    for wrapper, item in WRAPPERS.items():
        if not os.path.isfile(wrapper):
            return error(f"wrapper not found under {Path.cwd()}: {wrapper}")
        try:
            members = read_members(wrapper)
        except OSError as exc:
            return error(f"cannot read wrapper {wrapper}: {exc}")
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            return error(f"malformed wrapper {wrapper}: {exc}")

        total += len(members)
        for member in members:
            path = member["path"]
            pin = f"{path} is content-hash-pinned by {wrapper} (T1 item {item})"
            if not os.path.isfile(path):
                print(f"check-signoff-pins: MISSING: {pin} and is not a regular file in the working tree")
                violations += 1
                continue
            try:
                actual = "sha256:" + sha256_of(Path(path))
            except OSError as exc:
                return error(f"cannot read {path} to hash it: {exc}")
            expected = member["content_hash"]
            if actual != expected:
                print(
                    f"check-signoff-pins: STALE: {pin} and has changed: "
                    f"pinned {expected[:19]}…, working tree {actual[:19]}…"
                )
                violations += 1

    if violations:
        print(f"check-signoff-pins: FAILED — {violations} of {total} pinned members drifted")
        print("check-signoff-pins: fix — run ./signoff/regenerate.sh and commit everything it refreshes")
        print("check-signoff-pins:       (the wrapper pins, signoff/block-manifest.json "
              "and signoff/signoff-report.json) in this PR.")
        print("check-signoff-pins:       Restore a MISSING member, or drop it from its "
              "wrapper's provenance.input.paths before regenerating.")
        return 1

    print(f"check-signoff-pins: {len(WRAPPERS)} wrappers, {total} pinned members match the working tree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
