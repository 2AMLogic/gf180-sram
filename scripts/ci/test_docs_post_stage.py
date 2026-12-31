"""Check that the Guide post-stage hook rejects bad or unreadable staged work logs."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


HOOK = Path(__file__).resolve().parents[2] / ".loom" / "docs-post-stage.sh"
MAINTENANCE_ROW = "- **PR #1**: docs: Guide document maintenance update\n"


class DocsPostStageTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        # Keep the caller's Git settings out of the fixture repository.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "--quiet")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, check=True,
            capture_output=True, text=True,
        ).stdout.strip()

    def stage_log(self, text: str) -> None:
        (self.repo / "WORK_LOG.md").write_text(text, encoding="utf-8")
        self.git("add", "WORK_LOG.md")

    def run_hook(self, **env: str) -> int:
        return subprocess.run(
            ["bash", str(HOOK)], cwd=self.repo, env={**self.env, **env},
            capture_output=True,
        ).returncode

    def test_accepts_ordinary_row(self) -> None:
        self.stage_log("- **PR #2**: fix: something else\n")
        self.assertEqual(self.run_hook(), 0)

    def test_rejects_maintenance_row(self) -> None:
        self.stage_log(MAINTENANCE_ROW)
        self.assertEqual(self.run_hook(), 1)

    def test_ignores_external_diff(self) -> None:
        self.stage_log(MAINTENANCE_ROW)
        self.assertEqual(self.run_hook(GIT_EXTERNAL_DIFF="false"), 1)

    def test_rejects_maintenance_row_in_binary_marked_log(self) -> None:
        (self.repo / ".gitattributes").write_text("WORK_LOG.md -diff\n", encoding="utf-8")
        self.stage_log(MAINTENANCE_ROW)
        self.assertEqual(self.run_hook(), 1)

    def test_fails_when_diff_cannot_be_read(self) -> None:
        self.stage_log(MAINTENANCE_ROW)
        blob = self.git("rev-parse", ":WORK_LOG.md")
        (self.repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        # Otherwise Git reads the matching working-tree copy instead of the object.
        (self.repo / "WORK_LOG.md").write_text("changed\n", encoding="utf-8")
        self.assertNotEqual(self.run_hook(), 0)


if __name__ == "__main__":
    unittest.main()
