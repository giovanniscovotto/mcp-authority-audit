import unittest

from audit.run import group_copies, without_copies


def tool(name, params, tree="x"):
    return {"tool": name, "params": params, "tree": tree}


class Copies(unittest.TestCase):
    def test_rules(self):
        a = {"repo": "a", "copy_of": None, "tools": [tool("wipe-db", ["x", "y"], "1"), tool("wipe_db", ["x", "y", "z"], "2"),
                                                     tool("wipe_db", ["q"], "3"), tool("list", [], "4"), tool("list", [], "5")]}
        b = {"repo": "b", "copy_of": None, "tools": [tool("wipe_db", ["x", "y"], "1"), tool("wipe_db", ["x", "y"], "9"), tool("list", [], None)]}
        c = {"repo": "c", "copy_of": "a", "tools": [tool("new", [], "7")]}
        group_copies([a, b, c])
        self.assertEqual([t["group"] for t in a["tools"]], ["a#0", "a#0", "a#2", "a#3", "a#3"])
        self.assertEqual([t["group"] for t in b["tools"]], ["a#0", "b#1", "b#2"])
        self.assertEqual([(s["repo"], len(s["tools"])) for s in without_copies([a, b, c])], [("a", 3), ("b", 2)])


if __name__ == "__main__":
    unittest.main()
