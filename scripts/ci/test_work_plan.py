"""Check the generated work plan's counts, PR queue order and proposal annotations."""

import re
import sys
import unittest
from pathlib import Path


PLAN_PATH = Path(__file__).resolve().parents[2] / "WORK_PLAN.md"


class WorkPlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        plan = PLAN_PATH.read_text(encoding="utf-8")
        parts = re.split(r"^<!-- guide:plan-body:(start|end) -->$", plan, flags=re.M)
        if parts[1::2] != ["start", "end"]:
            raise ValueError("Expected one ordered pair of work plan markers")
        cls.plan = parts[2]

    def section(self, heading: str) -> str:
        marker = f"\n## {heading}\n"
        self.assertEqual(self.plan.count(marker), 1, f"Expected one {heading} heading")
        return self.plan.split(marker, 1)[1].split("\n## ", 1)[0]

    def test_listed_issues_match_balance(self) -> None:
        balance = self.section("Backlog Balance")
        for heading, bucket in (
            ("Operator Attention: Merge-Risk-Hold Pileup", "Operator merge-risk holds"),
            ("Very Important", "Very important"),
            ("Important", "Important"),
            ("Ready", "Ready (`loom:issue`, net of holds/building/open-linked-PRs)"),
            ("In Progress", "In Progress (`loom:building`)"),
            ("PRs Awaiting Review", "PRs awaiting review"),
            ("Approved (Awaiting Merge)", "Approved PRs awaiting merge"),
            ("Proposed", "Curated"),
            ("Proposed (Architect / Hermit)", "Architect / Hermit proposals"),
            ("Epics", "Active epics"),
        ):
            with self.subTest(heading=heading):
                section = self.section(heading)
                issues = re.findall(r"^- \*\*#(\d+)\*\*:", section, re.M)
                self.assertEqual(len(issues), len(set(issues)), "Repeated issue number")
                self.assertEqual("_None._" in section.splitlines(), not issues)
                counts = re.findall(rf"^\| {re.escape(bucket)} \| (\d+) \|$", balance, re.M)
                self.assertEqual(counts, [str(len(issues))], f"{bucket} count differs from list")

    def test_pr_queues_match_renderer_order(self) -> None:
        for heading in ("PRs Awaiting Review", "Approved (Awaiting Merge)"):
            with self.subTest(heading=heading):
                rows = re.findall(r"^- \*\*#(\d+)\*\*:", self.section(heading), re.M)
                numbers = [int(n) for n in rows]
                self.assertEqual(numbers, sorted(numbers))

    def test_proposals_identify_their_source(self) -> None:
        for heading, sources in (
            ("Proposed", (" *(curated)*",)),
            ("Proposed (Architect / Hermit)", (" *(architect)*", " *(hermit)*")),
        ):
            section = self.section(heading)
            for row in section.splitlines():
                if row.startswith("- **#"):
                    with self.subTest(heading=heading, row=row):
                        self.assertTrue(row.removesuffix(" *(held)*").endswith(sources))


if __name__ == "__main__":
    if "--stdin" in sys.argv:
        # The Guide hook supplies the exact blob it staged.
        PLAN_PATH = Path("/dev/stdin")
        sys.argv.remove("--stdin")
    unittest.main()
