import random
import unittest

from audit.label import CONTROL, allocate, parse


class Label(unittest.TestCase):
    def test_parse(self):
        self.assertEqual([parse(a, 3) for a in ("n", "u", "p 3 c 2", "t1", "p 4", "p", "x", "n p 1", "")],
                         [[], ["u"], [["P", 3], ["C", 2]], [["T", 1]], None, None, None, None, None])

    def test_probabilities_are_exact(self):
        sizes = {"a": 1, "b": 3, "c": 50, "d": 10}
        take, p = allocate(sizes, 9, random.Random(1))  # round 1 takes 4, round 2 takes 3 more, 2 left for b, c, d
        self.assertEqual((sum(take.values()), take["a"], p["a"]), (9, 1, 1.0))
        self.assertAlmostEqual(p["c"], (2 + 2 / 3) / 50)
        n = [allocate(sizes, 9, random.Random(i))[0]["c"] for i in range(3000)]
        self.assertAlmostEqual(sum(n) / len(n) / 50, p["c"], places=2)
        self.assertEqual(allocate({"a": 2}, 9, random.Random(1)), ({"a": 2}, {"a": 1.0}))

    def test_terminal_escapes_are_removed(self):
        self.assertEqual(CONTROL.sub("?", "a\x1b[2Jb\u202ec\n\td"), "a?[2Jb?c\n\td")


if __name__ == "__main__":
    unittest.main()
