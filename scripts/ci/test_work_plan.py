"""Check the generated work plan's counts and proposal annotations."""

import re
import unittest
from pathlib import Path


PLAN_PATH = Path(__file__).resolve().parents[2] / "WORK_PLAN.md"


class WorkPlanTest(unittest.TestCase):
    def test_in_progress_count_matches_list(self) -> None:
        plan = PLAN_PATH.read_text(encoding="utf-8")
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

    def test_proposals_identify_their_source(self) -> None:
        plan = PLAN_PATH.read_text(encoding="utf-8")
        for heading, sources in (
            ("Proposed", (" *(curated)*",)),
            ("Proposed (Architect / Hermit)", (" *(architect)*", " *(hermit)*")),
        ):
            section = plan.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]
            for row in section.splitlines():
                if row.startswith("- **#"):
                    with self.subTest(heading=heading, row=row):
                        self.assertTrue(row.removesuffix(" *(held)*").endswith(sources))


if __name__ == "__main__":
    unittest.main()
