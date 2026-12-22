import http.client
import json
import random
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from audit import label
from audit.label import CONTROL, allocate


class Label(unittest.TestCase):
    def test_page_saves_valid_answers_only(self):
        item = {"id": "r#f:1:t", "tool": "t", "description": "", "url": "", "code": "a\x1b[2J", "helpers": [], "params": [{"name": "by", "description": ""}]}
        good = [{"id": item["id"], "labels": [["P", "by"]], "person": True}, {"id": item["id"], "labels": [], "person": None},
                {"id": item["id"], "labels": ["u"], "person": None}]
        bad = [{**good[0], "person": None}, {**good[0], "labels": [["X", "by"]]}, {**good[0], "labels": [["P", "other"]]},
               {**good[1], "id": "unknown"}, {**good[1], "extra": 1}, {**good[0], "labels": [[]]}, [], None]
        with tempfile.TemporaryDirectory() as d:
            items, labels = Path(d, "items.jsonl"), Path(d, "labels.jsonl")
            items.write_text(json.dumps(item) + "\n", encoding="utf-8")
            with mock.patch.multiple(label, ITEMS=items, LABELS=labels):
                srv = label.server()
                threading.Thread(target=srv.serve_forever, daemon=True).start()

                def ask(method, path, row=None, **headers):
                    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
                    c.request(method, path, json.dumps(row), {"Content-Type": "application/json", **headers})
                    r = c.getresponse()
                    return r.status, r.read()
                try:
                    self.assertEqual([ask("POST", "/label", r)[0] for r in good], [200] * 3)
                    self.assertEqual([ask("POST", "/label", r)[0] for r in bad], [400] * len(bad))
                    foreign = [{"Origin": "https://evil.example"}, {"Host": f"evil.example:{srv.server_port}"}, {"Content-Type": "text/plain"}]
                    self.assertEqual([ask("POST", "/label", good[0], **h)[0] for h in foreign], [403] * 3)
                    self.assertEqual(ask("GET", "/items", Host="evil.example")[0], 403)
                    got = json.loads(ask("GET", "/items")[1])
                    self.assertEqual((got["answers"], got["items"][0]["code"]), ({item["id"]: good[2]}, "a?[2J"))
                    self.assertEqual(len(labels.read_text(encoding="utf-8").splitlines()), 3)
                finally:
                    srv.shutdown()
                    srv.server_close()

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
