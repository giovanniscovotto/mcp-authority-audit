import unittest

from audit.label import CONTROL, parse


class Label(unittest.TestCase):
    def test_parse(self):
        self.assertEqual([parse(a, 3) for a in ("n", "u", "p 3 c 2", "t1", "p 4", "p", "x", "n p 1", "")],
                         [[], ["u"], [["P", 3], ["C", 2]], [["T", 1]], None, None, None, None, None])

    def test_terminal_escapes_are_removed(self):
        self.assertEqual(CONTROL.sub("?", "a\x1b[2Jb\u202ec\n\td"), "a?[2Jb?c\n\td")


if __name__ == "__main__":
    unittest.main()
