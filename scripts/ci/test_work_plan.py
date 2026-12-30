"""Check the generated work plan against its own backlog summary."""

import re
import unittest
from pathlib import Path


class WorkPlanTest(unittest.TestCase):
    def test_in_progress_count_matches_list(self) -> None:
        path = Path(__file__).resolve().parents[2] / "WORK_PLAN.md"
        plan = path.read_text(encoding="utf-8")
        in_progress = plan.split("\n## In Progress\n", 1)[1].split("\n## ", 1)[0]
        balance = plan.split("\n## Backlog Balance\n", 1)[1]
        listed = re.findall(r"^- \*\*#\d+\*\*:", in_progress, re.M)
        count = re.search(
            r"^\| In Progress \(`loom:building`\) \| (\d+) \|$",
            balance,
            re.M,
        )
        self.assertIsNotNone(count, "Missing In Progress count in Backlog Balance")
        self.assertEqual(len(listed), int(count[1]), "In Progress count differs from the summary")


if __name__ == "__main__":
    unittest.main()
