import runpy
import unittest
from pathlib import Path

DOCS = Path(__file__).parent.parent / "docs"


class Charts(unittest.TestCase):
    def test_committed_graphs_match_the_results(self):
        for name, svg in runpy.run_path(str(DOCS / "charts.py"))["charts"]().items():
            self.assertEqual((DOCS / name).read_text(encoding="utf-8"), svg, name)
