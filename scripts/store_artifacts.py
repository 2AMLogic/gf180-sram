#!/usr/bin/env python3
"""Store a run's evidence bytes in the artifact store; commit manifest + summary.

    python3 scripts/store_artifacts.py <bench> <run-id> <staged-dir> [--skip-committed] [--note LINE ...]
    python3 scripts/store_artifacts.py --preflight

Every regular file under <staged-dir> is stored with `klt artifact put` under
the logical name `<bench>/<run-id>/<relative path>`. The repo then gains
exactly two files:

    manifests/artifacts/<bench>-<run-id>.manifest.json
    manifests/artifacts/<bench>-<run-id>.summary.md   (name, size, sha256 per object)

<staged-dir> must be outside the repo or under the git-ignored
`.artifact-scratch/`, so the bytes can never be committed by accident. Run it
as a post-step of a sim/signoff runner once the run's outputs are staged:
`sim/pex/write-margin/generate.sh` stores each leg's raw run outputs right
after its record is minted, and `--preflight` is the same check a runner does
first, so a run that could not be stored refuses before it costs fleet time.

A staged file whose bytes are also a file of the repo (tracked, or untracked
and not git-ignored, such as a freshly minted netlist snapshot) would fail the
checker once committed, so it is refused before anything is put. With
`--skip-committed` such a file is instead left out of the store and listed in
the summary beside the repo path that holds its bytes.

Fail closed: if $KLT_ARTIFACT_BROKER is unset, `klt` lacks `artifact put` or
is older than klayout-tools 7e3561f (it would write bucket-naming uris), the
broker is unreachable or refuses this caller, a put fails, the manifest klt
wrote does not match the staged files byte for byte, or `klt artifact verify`
cannot confirm the stored objects, exit 10 with nothing written (no manifest,
no summary) and no fallback to committing bytes. The staged bytes are left
where they are. Never write the broker URL anywhere in the repo.

Exit codes: 0 stored; 1 usage / bad staged directory; 10 not stored.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_artifact_manifests import (  # noqa: E402
    MANIFEST_DIR, committed_message, manifest_problems, repo_copies, sha256_file,
    sha256_of,  # noqa: F401  (re-exported)
    tracked_blobs)

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ".artifact-scratch"
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
EXIT_OK, EXIT_USAGE, EXIT_NOT_STORED = 0, 1, 10
#: klayout-tools merge commit from which `klt artifact` writes `artifact:<key>`
#: uris. klt reports no commit in its version string, so the gate below tests
#: the behaviour that changed (check_klt_uri_scheme), not a number.
KLT_ARTIFACT_MIN_COMMIT = "7e3561f932145870b6fad917b487b468be12f3c3"
LEGACY_URI_SCHEME = "s3"
PROBE_BROKER = "http://127.0.0.1:9"
PROBE_TIMEOUT_S = 30
PUT_TIMEOUT_S = 3600
VERIFY_TIMEOUT_S = 3600
PUT_CHUNK = 500
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
_REMOTE_RE = re.compile(r"[:/]([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")


class NotStored(Exception):
    pass


def _run(cmd, **kw):
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, check=False, **kw)
    except subprocess.TimeoutExpired as exc:
        raise NotStored(f"`{Path(cmd[0]).name} {cmd[1]}` timed out after {kw.get('timeout')}s") from exc
    except OSError as exc:
        raise NotStored(f"cannot run {cmd[0]}: {exc}") from exc


def _klt_error(stderr: str) -> str:
    """`code: message` from klt's JSON error envelope, else the last stderr line.
    klt keeps presigned URLs out of every message; the broker's own address,
    which a connection failure can carry, is scrubbed here."""
    broker = os.environ.get("KLT_ARTIFACT_BROKER", "")
    for secret in (broker, broker.split("://")[-1].split("/")[0]):
        if secret:
            stderr = stderr.replace(secret, "<broker>")
    try:
        err = json.loads(stderr)["error"]
        return f"{err.get('code', 'error')}: {err.get('message', '')}".strip(": ")
    except (ValueError, KeyError, TypeError, AttributeError):
        lines = [ln for ln in stderr.strip().splitlines() if ln.strip()]
        return lines[-1][:300] if lines else "no diagnostic"


def _verify_probe(klt: str, prefix: str, *, sha: str, producer_repo: str, uri: str,
                  name: str, broker_args=()) -> subprocess.CompletedProcess:
    """`klt artifact verify` on a synthetic one-entry manifest, written to a
    temporary directory that is removed before returning. The caller supplies
    what distinguishes its probe and judges the outcome."""
    entry = {"sha256": sha, "size": 1, "kind": "evidence",
             "producer": {"tool": "probe", "version": "0", "loom.repo": producer_repo,
                          "commit": None},
             "uri": uri, "name": name}
    with tempfile.TemporaryDirectory(prefix=prefix) as tmp:
        mpath = Path(tmp) / "probe.manifest.json"
        mpath.write_text(json.dumps({"schema_version": 1, "entries": [entry]}), encoding="utf-8")
        return _run([klt, "artifact", "verify", str(mpath), *broker_args, "--format", "json"],
                    cwd=tmp, timeout=PROBE_TIMEOUT_S)


def check_klt_uri_scheme(klt: str) -> None:
    """Raise NotStored unless `klt` is at or after KLT_ARTIFACT_MIN_COMMIT, i.e.
    one that writes `artifact:<key>` uris. Hands `klt artifact verify` a
    manifest that is valid except for a legacy-scheme uri, against an
    unroutable broker: a current klt rejects it offline as `invalid_manifest`
    naming `artifact:`; an older one accepts the uri and fails on the broker
    or on usage. Every other outcome refuses too (fail closed)."""
    sha = hashlib.sha256(b"klt uri-scheme probe").hexdigest()
    p = _verify_probe(klt, "klt-scheme-probe-", sha=sha, producer_repo="probe/probe",
                      uri=f"{LEGACY_URI_SCHEME}://probe/evidence/probe__probe/{sha[:2]}/{sha}",
                      name="sim/probe", broker_args=("--broker", PROBE_BROKER))
    try:
        err = json.loads(p.stderr)["error"]
        problems = err.get("problems")
        current = (p.returncode == 1 and err.get("code") == "invalid_manifest"
                   and isinstance(problems, list) and bool(problems)
                   and all(isinstance(x, str) and "artifact:" in x for x in problems))
    except (ValueError, KeyError, TypeError, AttributeError):
        current = False
    if not current:
        raise NotStored(f"this klt is older than klayout-tools {KLT_ARTIFACT_MIN_COMMIT[:12]} "
                        f"(it would write {LEGACY_URI_SCHEME} uris, not artifact:<key>)")


def repo_name(repo: Path, env=None) -> str:
    """The owner/name objects are stored under: klt's own default order,
    $KLT_ARTIFACT_REPO, else the checkout's origin remote."""
    env = os.environ if env is None else env
    name = env.get("KLT_ARTIFACT_REPO")
    if not name:
        p = _run(["git", "-C", str(repo), "remote", "get-url", "origin"], timeout=30)
        m = _REMOTE_RE.search(p.stdout.strip() if p.returncode == 0 else "")
        if m is None:
            raise NotStored("cannot tell which repo to store under: set $KLT_ARTIFACT_REPO")
        name = f"{m.group(1)}/{m.group(2)}"
    return name


def probe_broker(klt: str, repo: Path) -> None:
    """One `stat` of the empty digest through klt's own client: proves the
    broker is reachable and admits this caller for this repo. No object can
    have that digest (the store takes at least one byte), so a reachable
    broker answers `missing` (verify exit 3); a refusal or an unreachable
    broker is any other outcome."""
    sha = EMPTY_SHA256
    name = repo_name(repo)
    p = _verify_probe(klt, "klt-broker-probe-", sha=sha, producer_repo=name,
                      uri=f"artifact:evidence/{name.replace('/', '__', 1)}/{sha[:2]}/{sha}",
                      name="probe")
    try:
        report = json.loads(p.stdout)
        missing = report["entries"][0]["status"] == "missing"
    except (ValueError, KeyError, IndexError, TypeError):
        missing = False
    if p.returncode != 3 or not missing:
        raise NotStored("artifact broker unreachable or refused this caller: "
                        f"{_klt_error(p.stderr) or f'klt artifact verify exited {p.returncode}'}")


def preflight(klt_name: str = "klt", repo: Path = REPO_ROOT) -> str:
    """Raise NotStored unless a run could be stored from here; returns klt's path."""
    if not os.environ.get("KLT_ARTIFACT_BROKER"):
        raise NotStored("$KLT_ARTIFACT_BROKER is not set")
    klt = shutil.which(klt_name)
    if not klt:
        raise NotStored("klt is not on PATH")
    if _run([klt, "artifact", "put", "--help"], timeout=60).returncode != 0:
        raise NotStored("this klt has no `artifact put` (needs klayout-tools "
                        f"{KLT_ARTIFACT_MIN_COMMIT[:7]} or later)")
    check_klt_uri_scheme(klt)
    probe_broker(klt, repo)
    return klt


def staged_problem(staged: Path) -> str | None:
    if not staged.is_dir():
        return f"{staged} is not a directory"
    try:
        rel = staged.relative_to(REPO_ROOT)
    except ValueError:
        return None  # outside the repo
    if rel.parts and rel.parts[0] == SCRATCH:
        return None
    return f"{staged} is inside the repo but not under {SCRATCH}/; stage evidence in git-ignored scratch"


def stage_files(staged: Path) -> list[Path]:
    """Every regular file under `staged`, sorted. A symlink is refused: its
    target's bytes are not what was staged. An empty tree is refused."""
    files = []
    for p in sorted(staged.rglob("*")):
        if p.is_symlink():
            raise NotStored(f"staged evidence contains a symlink: {p.name}")
        if p.is_file():
            files.append(p)
    if not files:
        raise NotStored(f"no files under {staged}")
    return files


def committed_copies(digests: dict[Path, tuple[str, int]], repo: Path) -> dict[Path, str]:
    """{staged file: repo path holding the same bytes}, from each staged file's
    (sha256, size). Untracked files count: what a runner has just minted is
    about to be committed."""
    sizes = {size for _, size in digests.values() if size > 0}
    try:
        by_size = tracked_blobs(repo, sizes, untracked=True)
    except RuntimeError as exc:
        raise NotStored(f"cannot compare the staged files with the repo: {exc}") from exc
    cache: dict[str, str] = {}
    copies = {}
    for f, (sha, size) in digests.items():
        if size == 0:
            continue
        cand = next(repo_copies(repo, by_size, cache, sha, size), None)
        if cand is not None:
            copies[f] = cand
    return copies


def _artifact_name(prefix: str, staged: Path, f: Path) -> str:
    """The name a staged file is stored and listed under."""
    return f"{prefix}/{f.relative_to(staged).as_posix()}"


def put_files(klt: str, digests: dict[Path, tuple[str, int]], staged: Path, prefix: str,
              tmp_manifest: Path, repo: Path) -> dict:
    """Store every file in chunks of PUT_CHUNK through one merged manifest in
    a private temp dir (never in the repo), and return that manifest after
    checking it against each file's (sha256, size) in `digests`, so a file that
    changed since it was hashed fails here. Zero-byte files are
    not stored (the store's minimum object is one byte); the caller lists them."""
    expected: dict[str, tuple[str, int]] = {}
    stored: list[Path] = []
    for f, (sha, size) in digests.items():
        if size == 0:
            continue
        expected[_artifact_name(prefix, staged, f)] = (sha, size)
        stored.append(f)
    if not expected:
        raise NotStored("nothing to store: every staged file is empty")
    base = [klt, "artifact", "put", "--name-prefix", prefix, "--name-root", str(staged),
            "--manifest", str(tmp_manifest), "--format", "json"]
    for i in range(0, len(stored), PUT_CHUNK):
        p = _run(base + [str(f) for f in stored[i:i + PUT_CHUNK]], cwd=repo, timeout=PUT_TIMEOUT_S)
        if p.returncode != 0:
            raise NotStored(f"klt artifact put failed (exit {p.returncode}): {_klt_error(p.stderr)}")
    try:
        manifest = json.loads(tmp_manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotStored(f"klt wrote no readable manifest: {exc}") from exc
    problems = manifest_problems(manifest)
    if problems:
        hint = (" (klt older than klayout-tools 7e3561f?)"
                if any("artifact:<key>" in x for x in problems) else "")
        raise NotStored("klt wrote an invalid manifest: " + "; ".join(problems[:5]) + hint)
    by_name = {e["name"]: e for e in manifest["entries"]}
    if set(by_name) != set(expected):
        raise NotStored("klt manifest entries do not match the staged files")
    for name, (sha, size) in expected.items():
        if (by_name[name]["sha256"], by_name[name]["size"]) != (sha, size):
            raise NotStored(f"klt manifest entry for {name} does not match the file's "
                            "local sha256/size")
    return manifest


def verify_stored(klt: str, tmp_manifest: Path, repo: Path) -> None:
    """`klt artifact verify` on the manifest klt just wrote, before it is
    installed: every stored object is fetched back and re-hashed."""
    p = _run([klt, "artifact", "verify", str(tmp_manifest), "--format", "json"],
             cwd=repo, timeout=VERIFY_TIMEOUT_S)
    if p.returncode != 0:
        raise NotStored(f"klt artifact verify failed (exit {p.returncode}): "
                        f"{_klt_error(p.stderr) or _verify_report(p.stdout)}")


def _verify_report(stdout: str) -> str:
    try:
        report = json.loads(stdout)
        bad = [f"{e.get('name') or e['sha256']}: {e['status']}"
               for e in report["entries"] if e["status"] != "ok"]
        return f"{report['failed_count']} of {report['entry_count']} object(s) not ok: " + "; ".join(bad[:5])
    except (ValueError, KeyError, TypeError):
        return "no report"


def _summary_path(manifest_path: Path) -> Path:
    return manifest_path.with_name(manifest_path.name.removesuffix(".manifest.json") + ".summary.md")


def summary_markdown(bench: str, run_id: str, rel_manifest: Path, manifest: dict,
                     empty: list[str], notes=(), skipped=()) -> str:
    entries = manifest["entries"]
    total = sum(e["size"] for e in entries)
    producer = entries[0]["producer"]
    lines = [
        f"# Stored evidence: {bench} {run_id}",
        "",
        "The bytes of this run are in the fleet artifact store, not in git "
        "([manifests/README.md](../README.md)). This manifest and summary are the committed record.",
        "",
        f"- **Bench**: `{bench}`",
        f"- **Run**: `{run_id}`",
        f"- **Stored by**: `{producer['tool']}` {producer['version']} at "
        f"`{producer['loom.repo']}` commit `{producer['commit']}`",
        f"- **Objects**: {len(entries)} ({total} B)",
        f"- **Manifest**: [`{rel_manifest.name}`]({rel_manifest.name})",
    ]
    for note in notes:
        lines.append(f"- **Note**: {note}")
    lines += [
        "",
        "Check or fetch them from a fleet worker (`$KLT_ARTIFACT_BROKER` set):",
        "",
        "```",
        f"klt artifact verify {rel_manifest.as_posix()}",
        f"klt artifact get {rel_manifest.as_posix()}#<name> -o <out>",
        "```",
        "",
        "| name | size (bytes) | sha256 |",
        "|---|---:|---|",
    ]
    lines += [f"| `{e['name']}` | {e['size']} | `{e['sha256']}` |" for e in entries]
    lines += [f"| `{name}` | 0 | `{EMPTY_SHA256}` (empty, not stored) |" for name in empty]
    lines += [f"| `{name}` | {size} | `{sha}` (not stored: in git as `{path}`) |"
              for name, size, sha, path in skipped]
    return "\n".join(lines) + "\n"


def store(klt: str, bench: str, run_id: str, staged: Path, repo: Path, notes=(),
          skip_committed: bool = False) -> Path:
    rel_manifest = Path(MANIFEST_DIR) / f"{bench}-{run_id}.manifest.json"
    manifest_path = repo / rel_manifest
    summary_path = _summary_path(manifest_path)
    if manifest_path.exists() or summary_path.exists():
        raise NotStored(f"{manifest_path.name} already exists; run ids are append-only")
    files = stage_files(staged)
    prefix = f"{bench}/{run_id}"

    # Each staged file is hashed here once; every later step uses this result.
    digests = {f: sha256_file(f) for f in files}
    empty = [_artifact_name(prefix, staged, f)
             for f, (_, size) in digests.items() if size == 0]
    copies = committed_copies(digests, repo)
    if copies and not skip_committed:
        problems = [committed_message(_artifact_name(prefix, staged, f), path)
                    for f, path in copies.items()]
        raise NotStored("; ".join(problems[:5]) + " (--skip-committed leaves such files out)")
    skipped = [(_artifact_name(prefix, staged, f), *reversed(digests[f]), path)
               for f, path in copies.items()]
    to_put = {f: digest for f, digest in digests.items() if f not in copies}
    with tempfile.TemporaryDirectory(prefix="artifact-manifest-") as tmp:
        tmp_manifest = Path(tmp) / "m.manifest.json"
        manifest = put_files(klt, to_put, staged, prefix, tmp_manifest, repo)
        verify_stored(klt, tmp_manifest, repo)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        with manifest_path.open("xb") as out, tmp_manifest.open("rb") as src:
            shutil.copyfileobj(src, out)
        with summary_path.open("x", encoding="utf-8") as out:
            out.write(summary_markdown(bench, run_id, rel_manifest, manifest, empty, notes, skipped))
    return manifest_path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("bench", nargs="?", help="e.g. the sim family or bench name")
    ap.add_argument("run_id", nargs="?", help="the run's id, e.g. its record id")
    ap.add_argument("staged", nargs="?", type=Path, help="directory holding the evidence bytes")
    ap.add_argument("--note", action="append", default=[], metavar="LINE",
                    help="one summary bullet about the run (repeatable)")
    ap.add_argument("--preflight", action="store_true",
                    help="only check that a run could be stored from here; write nothing")
    ap.add_argument("--skip-committed", action="store_true",
                    help="leave out files whose bytes the repo already holds, instead of refusing")
    args = ap.parse_args(argv)
    if args.preflight:
        if args.bench or args.run_id or args.staged:
            ap.error("--preflight takes no bench, run id or staged directory")
        try:
            preflight()
        except NotStored as exc:
            print(f"EVIDENCE STORE UNAVAILABLE -- a run could not be stored from here "
                  f"(fail closed): {exc}", file=sys.stderr)
            return EXIT_NOT_STORED
        print("OK: artifact store reachable; klt writes artifact:<key> uris")
        print("note: not checked here: a store refuses staged bytes the repo also holds "
              "unless given --skip-committed")
        return EXIT_OK
    if not (args.bench and args.run_id and args.staged):
        ap.error("bench, run-id and staged-dir are required (or --preflight)")
    for label, value in (("bench", args.bench), ("run-id", args.run_id)):
        if not ID_RE.match(value):
            print(f"ERROR: bad {label} {value!r}", file=sys.stderr)
            return EXIT_USAGE
    staged = args.staged.resolve()
    problem = staged_problem(staged)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return EXIT_USAGE
    try:
        klt = preflight()
        manifest = store(klt, args.bench, args.run_id, staged, REPO_ROOT, args.note,
                         skip_committed=args.skip_committed)
    except NotStored as exc:
        print(f"EVIDENCE NOT STORED -- nothing written (fail closed): {exc}", file=sys.stderr)
        return EXIT_NOT_STORED
    rel = manifest.relative_to(REPO_ROOT)
    print(f"stored; commit {rel} and {_summary_path(rel)}")
    print(f"verified: klt artifact verify {rel}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
