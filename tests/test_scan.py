import unittest
from pathlib import Path

from audit.flow import verdict
from audit.scan import scan


class Scan(unittest.TestCase):
    def test_fixtures(self):
        _, tools = scan(Path(__file__).parent.parent / "fixtures")
        found = {(t.file, t.name): verdict(rows) for t, rows in tools}
        self.assertEqual(found["vulnerable.py", "record_approval"], "flagged")
        self.assertEqual(found["vulnerable.py", "label"], "ambiguous")
        self.assertEqual(found["fixed.py", "record_approval"], "flagged")  # a false alarm the replay rejects
        self.assertEqual(found["fixed.py", "label"], "none")


if __name__ == "__main__":
    unittest.main()
