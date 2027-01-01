#!/usr/bin/env python3
"""Unit tests for scripts/check_artifact_manifests.py and store_artifacts.py.

Run: python3 scripts/ci/test_check_artifact_manifests.py   (or via `npm test`)
Never contacts a broker.
"""

import contextlib
import errno
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import check_artifact_manifests as chk  # noqa: E402
import store_artifacts as store  # noqa: E402

BLOB = b"stored object bytes\n"
SHA = hashlib.sha256(BLOB).hexdigest()


def entry(**over):
    e = {
        "sha256": SHA,
        "size": len(BLOB),
        "kind": "evidence",
        "name": "bench/run1/out.raw",
        "producer": {"tool": "klt", "version": "1", "loom.repo": "o/r", "commit": None},
        "uri": f"artifact:evidence/o__r/{SHA}",
    }
    e.update(over)
    return e


class Repo:
    def __init__(self, tmp):
        self.root = Path(tmp)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def manifest(self, entries, name="b-run1.manifest.json"):
        d = self.root / "manifests" / "artifacts"
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(json.dumps({"schema_version": 1, "entries": entries}))

    def track(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        subprocess.run(["git", "-C", str(self.root), "add", "-f", rel], check=True)


class HashTests(unittest.TestCase):
    def test_digest_and_count_match_hashlib_across_the_chunk_boundary(self):
        with tempfile.TemporaryDirectory() as t:
            for size in (0, 1, 1 << 20, (1 << 20) + 3):
                with self.subTest(size=size):
                    p = Path(t) / "f.bin"
                    data = os.urandom(size)
                    p.write_bytes(data)
                    self.assertEqual(chk.sha256_file(p), (hashlib.sha256(data).hexdigest(), size))
                    self.assertEqual(chk.sha256_of(p), hashlib.sha256(data).hexdigest())

    def test_storage_reads_through_the_checker(self):
        self.assertIs(store.sha256_file, chk.sha256_file)
        self.assertIs(store.sha256_of, chk.sha256_of)

    def test_unreadable_file_raises_from_both_names(self):
        with tempfile.TemporaryDirectory() as t:
            missing = Path(t) / "missing.bin"
            for fn in (chk.sha256_file, chk.sha256_of):
                with self.subTest(fn=fn.__name__):
                    with self.assertRaises(FileNotFoundError):
                        fn(missing)


class TrackedBlobsTests(unittest.TestCase):
    def test_ordered_candidates_in_both_listing_modes(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            for rel in ("a-copy", "b-copy", "deleted", "parent/child", "now-directory",
                        "live-link", "dangling-link", "manifests/artifacts/excluded"):
                r.track(rel, BLOB)
            r.track("short", b"x")
            (r.root / "deleted").unlink()
            (r.root / "parent/child").unlink()
            (r.root / "parent").rmdir()
            (r.root / "parent").write_bytes(b"")
            (r.root / "now-directory").unlink()
            (r.root / "now-directory").mkdir()
            for link, target in (("live-link", "a-copy"), ("dangling-link", "deleted")):
                (r.root / link).unlink()
                (r.root / link).symlink_to(target)
            (r.root / ".git/info/exclude").write_text("ignored\n")
            (r.root / "ignored").write_bytes(BLOB)
            (r.root / "untracked").write_bytes(BLOB)
            (r.root / "untracked-short").write_bytes(b"xx")

            sizes = {0, len(BLOB)}
            # Request their sizes too, so only the file-type check excludes them.
            for rel in ("live-link", "dangling-link", "now-directory"):
                sizes.add((r.root / rel).lstat().st_size)
            self.assertEqual(list(chk.tracked_blobs(r.root, sizes).items()),
                             [(len(BLOB), ["a-copy", "b-copy"])])
            self.assertEqual(list(chk.tracked_blobs(r.root, sizes, untracked=True).items()),
                             [(0, ["parent"]), (len(BLOB), ["untracked", "a-copy", "b-copy"])])
            for untracked in (False, True):
                with self.subTest(untracked=untracked):
                    self.assertEqual(chk.tracked_blobs(r.root, set(), untracked=untracked), {})

    def test_metadata_io_error_propagates(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.track("candidate", BLOB)
            error = OSError(errno.EIO, "I/O error")
            with mock.patch.object(Path, "lstat", side_effect=error):
                with self.assertRaises(OSError) as raised:
                    chk.tracked_blobs(r.root, set())
            self.assertIs(raised.exception, error)


class CheckTests(unittest.TestCase):
    def test_good_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry()])
            self.assertEqual(chk.check(r.root), 0)

    def test_empty_dir_ok(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(chk.check(Repo(t).root), 0)

    def test_non_artifact_uri(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry(uri=f"https://example.invalid/{SHA}")])
            self.assertEqual(chk.check(r.root), 1)

    def test_s3_string_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry(uri="s3://bucket/key")])
            self.assertEqual(chk.check(r.root), 1)
            r.manifest([entry(name="bench/s3://x")])
            self.assertEqual(chk.check(r.root), 1)

    def test_committed_duplicate_of_stored_object(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry()])
            r.track("sim/bench/copy.dat", BLOB)
            self.assertEqual(chk.check(r.root), 1)

    def test_same_size_different_bytes_ok(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry()])
            r.track("sim/bench/other.dat", b"x" * len(BLOB))
            self.assertEqual(chk.check(r.root), 0)

    def test_key_must_end_in_sha(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry(uri="artifact:evidence/o__r/" + "0" * 64)])
            self.assertEqual(chk.check(r.root), 1)

    def test_unknown_field_and_duplicate_name(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry(extra=1)])
            self.assertEqual(chk.check(r.root), 1)
            r.manifest([entry(), entry()])
            self.assertEqual(chk.check(r.root), 1)

    def test_stray_file_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            r = Repo(t)
            r.manifest([entry()])
            (r.root / "manifests/artifacts/notes.txt").write_text("x")
            self.assertEqual(chk.check(r.root), 1)


class WriterFailClosedTests(unittest.TestCase):
    def test_broker_unset(self):
        env = {k: v for k, v in os.environ.items() if k != "KLT_ARTIFACT_BROKER"}
        old = os.environ
        os.environ = env
        try:
            with self.assertRaises(store.NotStored):
                store.preflight()
        finally:
            os.environ = old

    def test_klt_missing_or_without_artifact(self):
        with tempfile.TemporaryDirectory() as t:
            fake = Path(t) / "klt"
            fake.write_text("#!/bin/sh\nexit 2\n")
            fake.chmod(0o755)
            old = dict(os.environ)
            os.environ["KLT_ARTIFACT_BROKER"] = "http://127.0.0.1:1"
            try:
                os.environ["PATH"] = t
                with self.assertRaises(store.NotStored):
                    store.preflight()
                fake.unlink()
                with self.assertRaises(store.NotStored):
                    store.preflight()
            finally:
                os.environ.clear()
                os.environ.update(old)

    def test_unreachable_broker_writes_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t) / "repo"
            staged = Path(t) / "staged"
            staged.mkdir()
            (staged / "a.raw").write_bytes(BLOB)
            fake = Path(t) / "klt"
            fake.write_text("#!/bin/sh\necho 'broker unreachable' >&2\nexit 1\n")
            fake.chmod(0o755)
            with self.assertRaises(store.NotStored):
                store.store(str(fake), "b", "run1", staged, repo)
            self.assertFalse((repo / "manifests").exists())

    def test_scratch_policy(self):
        self.assertIsNotNone(store.staged_problem(store.REPO_ROOT / "sim"))
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(store.staged_problem(Path(t)))


# A stand-in for a current klt: `artifact put` writes a real manifest for the
# files it is given, the uri-scheme probe is refused offline as a current klt
# refuses it, and `verify` answers as FAKE_KLT_VERIFY says ("ok", "missing" or
# "refused"). FAKE_KLT_PUT_LIE=1 makes put record a size that is not the
# file's. Never opens a socket.
FAKE_KLT = '''#!{python}
import hashlib
import json
import os
import sys

argv = sys.argv[1:]
mode = os.environ.get("FAKE_KLT_VERIFY", "ok")

if argv[:2] == ["artifact", "verify"]:
    if "--broker" in argv:
        error = {"schema_version": 1, "error": {"command": "artifact verify",
                 "code": "invalid_manifest",
                 "problems": ["uri is not artifact:<key>"]}}
        sys.stderr.write(json.dumps(error))
        sys.exit(1)
    with open(argv[2]) as fh:
        manifest = json.load(fh)
    if mode == "refused":
        sys.stderr.write(json.dumps({"schema_version": 1, "error": {
            "code": "broker_refused", "message": "not_granted"}}))
        sys.exit(1)
    entries = []
    for e in manifest["entries"]:
        if e.get("name") == "probe" or mode == "missing":
            status = "missing"
        else:
            status = "ok"
        entries.append({"sha256": e["sha256"], "name": e.get("name"), "size": e["size"],
                         "status": status})
    failed = sum(e["status"] != "ok" for e in entries)
    print(json.dumps({"schema_version": 1, "status": "failed" if failed else "ok",
                      "entry_count": len(entries), "failed_count": failed,
                      "entries": entries}))
    sys.exit(3 if failed else 0)

if argv[1] != "put":
    sys.exit(2)
flag, i = {}, 2
files = []
while i < len(argv):
    a = argv[i]
    if a == "--help":
        sys.exit(0)
    if a.startswith("--"):
        flag[a] = argv[i + 1]
        i += 2
    else:
        files.append(a)
        i += 1
manifest = {"schema_version": 1, "entries": []}
try:
    with open(flag["--manifest"]) as fh:
        manifest = json.load(fh)
except (OSError, ValueError):
    pass
root = os.path.realpath(flag["--name-root"])
for f in files:
    with open(f, "rb") as fh:
        data = fh.read()
    sha = hashlib.sha256(data).hexdigest()
    rel = os.path.relpath(os.path.realpath(f), root)
    entry = {"sha256": sha, "size": len(data) + int(os.environ.get("FAKE_KLT_PUT_LIE", "0")),
              "kind": "evidence",
              "producer": {"tool": "klt", "version": "0", "loom.repo": "o/r", "commit": None},
              "uri": "artifact:evidence/o__r/%s/%s" % (sha[:2], sha),
              "name": "%s/%s" % (flag["--name-prefix"], rel)}
    manifest["entries"] = [e for e in manifest["entries"]
                           if (e["sha256"], e.get("name")) != (sha, entry["name"])]
    manifest["entries"].append(entry)
with open(flag["--manifest"], "w") as fh:
    json.dump(manifest, fh, indent=2)
print(json.dumps({"schema_version": 1, "status": "stored"}))
'''


class WriterTests(unittest.TestCase):
    """store_artifacts.py against a fake klt: no broker is contacted."""

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.klt = tmp / "klt"
        self.klt.write_text(FAKE_KLT.replace("{python}", sys.executable))
        self.klt.chmod(0o755)
        self.repo = tmp / "repo"
        self.staged = tmp / "staged" / "run"
        (self.staged / "out").mkdir(parents=True)
        (self.staged / "report.json").write_bytes(b'{"status": "pass"}\n')
        (self.staged / "out" / "stderr.bin").write_bytes(b"")
        env = {"PATH": os.environ.get("PATH", ""), "KLT_ARTIFACT_BROKER": "http://127.0.0.1:1",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
               "HOME": str(tmp)}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.make_git_repo(self.repo, "https://github.com/o/r.git")

    @staticmethod
    def make_git_repo(repo, url):
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", url], check=True)

    def store(self, verify="ok", put_lie=False, **kw):
        env = {k: v for k, v in os.environ.items() if not k.startswith("FAKE_KLT_")}
        env["FAKE_KLT_VERIFY"] = verify
        if put_lie:
            env["FAKE_KLT_PUT_LIE"] = "1"
        with mock.patch.dict(os.environ, env, clear=True):
            return store.store(str(self.klt), "bench", "run1", self.staged, self.repo, **kw)

    def test_preflight_passes_for_a_current_klt(self):
        self.assertEqual(store.preflight(str(self.klt), self.repo), str(self.klt))

    def test_older_klt_is_refused_before_the_broker(self):
        with mock.patch.object(store, "check_klt_uri_scheme",
                               side_effect=store.NotStored("older")) as gate, \
             mock.patch.object(store, "probe_broker") as probe:
            with self.assertRaises(store.NotStored):
                store.preflight(str(self.klt), self.repo)
        gate.assert_called_once()
        probe.assert_not_called()

    def test_scheme_gate_refuses_a_klt_that_accepts_a_legacy_uri(self):
        old = self.klt.with_name("klt-old")
        old.write_text("#!/bin/sh\nexit 1\n")
        old.chmod(0o755)
        with self.assertRaisesRegex(store.NotStored, "older than klayout-tools 7e3561f"):
            store.check_klt_uri_scheme(str(old))
        store.check_klt_uri_scheme(str(self.klt))

    def test_broker_probe_fails_closed_on_refusal(self):
        with mock.patch.dict(os.environ, {"FAKE_KLT_VERIFY": "refused"}):
            with self.assertRaisesRegex(store.NotStored, "unreachable or refused"):
                store.probe_broker(str(self.klt), self.repo)

    def test_repo_name_from_env_or_origin(self):
        urls = ["https://github.com/2AMLogic/gf180-sram.git", "git@github.com:2AMLogic/gf180-sram.git",
                "ssh://git@github.com/2AMLogic/gf180-sram"]
        for n, url in enumerate(urls):
            with self.subTest(url=url):
                repo = self.staged.parent / f"remote-{n}"
                self.make_git_repo(repo, url)
                self.assertEqual(store.repo_name(repo), "2AMLogic/gf180-sram")
        self.assertEqual(store.repo_name(self.repo, {"KLT_ARTIFACT_REPO": "a/b"}), "a/b")

    def test_store_installs_a_checked_manifest_and_summary(self):
        mpath = self.store(notes=["a re-run of the committed request"])
        self.assertEqual(mpath.name, "bench-run1.manifest.json")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(chk.check(self.repo), 0)
        # exit 0 alone also means "found no manifests": require it was counted
        self.assertIn("OK: 1 manifest(s), 1 entry ", out.getvalue())
        summary = mpath.with_name("bench-run1.summary.md").read_text()
        rel = mpath.relative_to(self.repo).as_posix()
        self.assertIn(f"klt artifact verify {rel}\n", summary)
        self.assertIn(f"klt artifact get {rel}#<name> -o <out>\n", summary)
        self.assertIn("| `bench/run1/report.json` | 19 |", summary)
        self.assertIn("| `bench/run1/out/stderr.bin` | 0 |", summary)  # empty: listed, not stored
        self.assertIn("a re-run of the committed request", summary)
        self.assertNotIn(str(self.staged), summary)  # no host path
        manifest = json.loads(mpath.read_text())
        self.assertEqual([e["name"] for e in manifest["entries"]], ["bench/run1/report.json"])
        self.assertNotIn(str(self.staged), mpath.read_text())

    def test_cli_reports_published_files_for_dotted_ids(self):
        bench, run_id = "bench.manifest.json", "run.manifest.json.retry"
        out = io.StringIO()
        with mock.patch.object(store, "REPO_ROOT", self.repo), \
             mock.patch.object(store, "preflight", return_value=str(self.klt)), \
             contextlib.redirect_stdout(out):
            self.assertEqual(store.main([bench, run_id, str(self.staged)]), 0)

        stem = f"manifests/artifacts/{bench}-{run_id}"
        manifest, summary = f"{stem}.manifest.json", f"{stem}.summary.md"
        self.assertIn(f"stored; commit {manifest} and {summary}", out.getvalue().splitlines())
        self.assertTrue((self.repo / manifest).is_file())
        content = (self.repo / summary).read_text()
        name = Path(manifest).name
        self.assertIn(f"[`{name}`]({name})", content)
        self.assertIn(f"klt artifact verify {manifest}\n", content)
        self.assertIn(f"klt artifact get {manifest}#<name> -o <out>\n", content)

    def test_verify_failure_installs_nothing(self):
        with self.assertRaisesRegex(store.NotStored, "verify failed"):
            self.store(verify="missing")
        self.assertFalse((self.repo / "manifests").exists())

    def test_manifest_that_disagrees_with_the_files_installs_nothing(self):
        with self.assertRaisesRegex(store.NotStored, "does not match the file's"):
            self.store(put_lie=True)
        self.assertFalse((self.repo / "manifests").exists())

    def test_each_staged_file_is_hashed_once(self):
        (self.staged / "deck.spice").write_bytes(BLOB)
        (self.repo / "deck.spice").write_bytes(BLOB)
        with mock.patch.object(store, "sha256_file", wraps=store.sha256_file) as hashed:
            self.store(skip_committed=True)
        self.assertEqual(sorted(c.args[0] for c in hashed.call_args_list),
                         store.stage_files(self.staged))

    def test_file_changed_after_the_duplicate_scan_installs_nothing(self):
        real_put = store.put_files

        def change_then_put(*args):
            (self.staged / "report.json").write_bytes(b'{"status": "fail"}\n')  # same size
            return real_put(*args)

        with mock.patch.object(store, "put_files", change_then_put):
            with self.assertRaisesRegex(store.NotStored, "does not match the file's"):
                self.store()
        self.assertFalse((self.repo / "manifests").exists())

    def test_symlink_and_existing_run_id_refused(self):
        (self.staged / "link").symlink_to(self.staged / "report.json")
        with self.assertRaisesRegex(store.NotStored, "symlink"):
            self.store()
        (self.staged / "link").unlink()
        self.store()
        with self.assertRaisesRegex(store.NotStored, "append-only"):
            self.store()

    def test_bytes_the_repo_holds_are_refused_before_the_put(self):
        # untracked counts: a just-minted snapshot is about to be committed
        (self.repo / "snapshot.spice").write_bytes(b'{"status": "pass"}\n')
        with mock.patch.object(store, "put_files") as put:
            with self.assertRaisesRegex(store.NotStored, "also committed as snapshot.spice"):
                self.store()
        put.assert_not_called()
        self.assertFalse((self.repo / "manifests").exists())

    def test_skip_committed_stores_the_rest_and_passes_the_checker(self):
        (self.staged / "deck.spice").write_bytes(BLOB)
        (self.repo / "deck.spice").write_bytes(BLOB)
        subprocess.run(["git", "-C", str(self.repo), "add", "deck.spice"], check=True)
        mpath = self.store(skip_committed=True)
        manifest = json.loads(mpath.read_text())
        self.assertEqual([e["name"] for e in manifest["entries"]], ["bench/run1/report.json"])
        self.assertIn(f"`{SHA}` (not stored: in git as `deck.spice`)",
                      mpath.with_name("bench-run1.summary.md").read_text())
        self.assertEqual(chk.check(self.repo), 0)

    def test_broker_address_is_scrubbed_from_errors(self):
        message = store._klt_error("cannot connect to 127.0.0.1:1 (http://127.0.0.1:1)")
        self.assertNotIn("127.0.0.1", message)

    def test_every_file_empty_is_not_stored(self):
        shutil.rmtree(self.staged / "out")
        (self.staged / "report.json").write_bytes(b"")
        with self.assertRaisesRegex(store.NotStored, "every staged file is empty"):
            self.store()
        self.assertFalse((self.repo / "manifests").exists())


if __name__ == "__main__":
    unittest.main()
