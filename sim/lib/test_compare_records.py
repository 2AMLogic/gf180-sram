#!/usr/bin/env python3
"""Offline tests for sim/pex/write-margin/compare_records.py (#810).

No ngspice, no PDK, no fleet. The comparator runs unmodified, exactly as
`generate.sh` invokes it (`python3 sim/pex/write-margin/compare_records.py
<schematic-id> <extracted-id>`), from a scratch overlay of its own tree:
byte copies of the script and of the `sim/lib` modules under test, the
committed per-corner logs linked in, and a `.git` marker that makes the
overlay the repository the script resolves. Its delta table lands in the
overlay, so the committed evidence it is compared with is never rewritten.

Why these tests exist. #153 put the comparator on the signoff renderer's
`CORNER_ORDER` so it could not drift from the ratified corner matrix, and
#337 routed its repository-root lookup through the renderer as well. Both
are things `render_signoff_table.py` does not own -- it takes them from
`corner_matrix` and `repo_root` -- and importing it runs its signoff claim
classification check, which raises at import when a family sits in neither
family set. A signoff mistake there therefore stopped PEX delta generation
before the comparator read a single log. #810 has the comparator call the
two owners directly. These tests pin both halves of that: every committed
delta table is still reproduced byte for byte, and a tree without the
renderer reproduces it too.

Run: python3 sim/lib/test_compare_records.py   (or via `npm run test`)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))

from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
EXPERIMENT = "sim/pex/write-margin"
COMPARATOR = f"{EXPERIMENT}/compare_records.py"

HELPERS = ("corner_matrix.py", "repo_root.py")


def committed_tables() -> list[tuple[str, str, Path]]:
    """(schematic-id, extracted-id, path) for every committed delta table:
    `<schematic-id>_vs_<extracted-id>.md` under the experiment's delta/."""
    tables = []
    for path in sorted((REPO / EXPERIMENT / "delta").glob("*_vs_*.md")):
        schematic_id, extracted_id = path.stem.split("_vs_")
        tables.append((schematic_id, extracted_id, path))
    return tables


def expected_stdout(committed: Path) -> str:
    """The comparator's two summary lines for a delta table -- the path it
    wrote, relative to the repository, then its OPEN-corner count -- read
    off the committed table, which is that same run's output."""
    rows = [
        line
        for line in committed.read_text(encoding="utf-8").splitlines()
        if line.endswith(("| pass |", "| error |"))
    ]
    open_count = sum(line.endswith("| error |") for line in rows)
    return (
        f"Wrote {EXPERIMENT}/delta/{committed.name}\n"
        f"{open_count} OPEN corner(s) out of {len(rows)}\n"
    )


class CommittedDeltaTest(unittest.TestCase):
    def setUp(self):
        self.tables = committed_tables()
        self.assertTrue(
            self.tables, f"no committed delta table under {EXPERIMENT}/delta/"
        )

    def overlay(self, modules: list[Path]) -> Path:
        """A scratch repository laid out like this one, holding only what a
        comparator run needs: byte copies of the comparator and of
        `modules` under sim/lib, the committed corner logs linked in, and a
        `.git` marker -- so the overlay is the root the script resolves and
        where its delta table lands."""
        root = Path(tempfile.mkdtemp(prefix="compare-records."))
        self.addCleanup(shutil.rmtree, root, True)
        (root / ".git").mkdir()
        (root / "sim" / "lib").mkdir(parents=True)
        (root / EXPERIMENT).mkdir(parents=True)
        shutil.copyfile(REPO / COMPARATOR, root / COMPARATOR)
        for module in modules:
            shutil.copyfile(module, root / "sim" / "lib" / module.name)
        (root / EXPERIMENT / "corners").symlink_to(REPO / EXPERIMENT / "corners")
        return root

    def assert_reproduces(
        self, modules: list[Path], schematic_id: str, extracted_id: str, committed: Path
    ) -> None:
        """Run the comparator from an overlay holding byte copies of itself
        and of `modules`, and require the delta table it writes there to be
        the committed one, the committed tree being left as it was."""
        untouched = (committed.stat().st_mtime_ns, committed.read_bytes())
        root = self.overlay(modules)
        run = subprocess.run(
            [sys.executable, "-I", str(root / COMPARATOR), schematic_id, extracted_id],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, expected_stdout(committed))
        delta = root / EXPERIMENT / "delta" / committed.name
        self.assertEqual(delta.read_bytes(), committed.read_bytes())
        self.assertEqual(
            (committed.stat().st_mtime_ns, committed.read_bytes()),
            untouched,
            "the run rewrote committed evidence",
        )

    def test_committed_tables_are_reproduced_from_the_committed_logs(self):
        """With this tree's whole sim/lib beside it, the comparator still
        writes each committed delta table, byte for byte, from the corner
        logs beside it."""
        for schematic_id, extracted_id, committed in self.tables:
            with self.subTest(table=committed.name):
                self.assert_reproduces(
                    sorted(LIB.glob("*.py")),
                    schematic_id,
                    extracted_id,
                    committed,
                )

    def test_committed_tables_need_nothing_from_sim_lib_but_the_two_owners(self):
        """With only corner_matrix.py and repo_root.py in sim/lib -- the
        renderer absent, which fails the `import` statement the same way its
        classification check does -- every committed delta table is still
        produced, unchanged."""
        for schematic_id, extracted_id, committed in self.tables:
            with self.subTest(table=committed.name):
                self.assert_reproduces(
                    [LIB / name for name in HELPERS],
                    schematic_id,
                    extracted_id,
                    committed,
                )


if __name__ == "__main__":
    unittest.main()
