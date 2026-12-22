import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from audit import rate

ITEM = {"id": "i1", "params": [{"name": "ok"}], "lines": ["a", "b"]}


def row(labels=(), person=None, lines=(), id="i1", reason="Because."):
    return {"id": id, "labels": list(labels), "person": person, "lines": list(lines), "reason": reason}


CLAIM = row([["C", "ok"]], True, [2])


class Rate(unittest.TestCase):
    def test_strict_answers(self):
        good = [CLAIM, row(), row(["u"])]
        bad = [row([["C", "ok"]], True), row([["C", "ok"]], True, [3]), row([["C", "ok"]], True, [True]), row([["C", "no"]], True, [1]),
               row([["C", "ok"]], None, [1]), row(reason=""), {**CLAIM, "x": 1}, row(id="i2"), None]
        self.assertEqual([rate.valid_rating(r, ITEM) for r in good + bad], [True] * 3 + [False] * len(bad))

    def test_reply(self):
        items = {"i1": ITEM, "i2": {**ITEM, "id": "i2"}}
        good, bad = rate.read_reply(json.dumps([CLAIM]), ["i1", "i2"], items)
        self.assertEqual((list(good), bad), (["i1"], {"i2": "0 answers"}))
        self.assertEqual(rate.read_reply("Sure! []", ["i1"], items)[1], {"i1": "reply is not JSON"})
        self.assertEqual(rate.read_reply(json.dumps([CLAIM, CLAIM]), ["i1"], items)[1], {"i1": "2 answers"})

    def test_majority(self):
        other = row([["P", "ok"]], True, [1])
        for rows, want in [([CLAIM, CLAIM, row()], ("claim", [("C", "ok")])), ([CLAIM, other, row()], ("u", [])), ([CLAIM, row(), row(["u"])], ("u", [])),
                           ([row(), row(), CLAIM], ("none", [])), ([row()], ("u", []))]:
            got = rate.majority(rows)
            self.assertEqual((got["answer"], got["labels"]), want)

    def test_kappa(self):
        self.assertAlmostEqual(rate.cohen(list("yyyynn"), list("yyynny")), 0.25)
        self.assertAlmostEqual(rate.fleiss([list("yy"), list("yy"), list("nn"), list("yn")]), 1 - 0.25 / (30 / 64))
        self.assertIsNone(rate.cohen(["n"] * 3, ["n"] * 3))

    def test_batches_hold_each_item_once_and_no_server_name(self):
        source = [{"id": f"owner/secret-repo#f.py:{i}:t", "tool": "t", "url": "https://github.com/owner/secret-repo", "description": "", "code": "x\n",
                   "helpers": ["# f.py\ny"], "params": [{"name": "ok", "description": ""}]} for i in range(30)]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "items.jsonl")
            path.write_text("\n".join(map(json.dumps, source)), encoding="utf-8")
            with mock.patch.object(rate, "ITEMS", path):
                items = rate.load_items()
            runs = [rate.batches(items, r) for r in (1, 2, 3)]
            self.assertTrue(all(sorted(c for b in r for c in b) == sorted(items) for r in runs))
            self.assertEqual([len(b) for b in runs[0]], [12, 12, 6])
            self.assertNotEqual(runs[0], runs[1])
            rate.write_batch(Path(d, "b", "items.txt"), items, runs[0][0])
            self.assertEqual(rate.codes_in(Path(d, "b", "items.txt")), runs[0][0])
            self.assertNotIn("secret-repo", Path(d, "b", "items.txt").read_text(encoding="utf-8"))

    def test_second_attempt_counts_only_for_failed_items(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rate, "RATINGS", Path(d)):
            rate.save("x", "run1-batch01", ["i1", "i2"], json.dumps([CLAIM]))
            rate.save("x", "run1-retry01", ["i2"], json.dumps([row(id="i2")]))
            runs, failed = rate.ratings("x", {"i1": ITEM, "i2": {**ITEM, "id": "i2"}})
            self.assertEqual((sorted(runs[0]), failed[0]), (["i1", "i2"], {}))
            with self.assertRaises(SystemExit):
                rate.save("x", "run1-batch01", [], "")


    def test_gemini_runner_saves_replies_and_stops_at_the_first_error(self):
        def fake(args, cwd, **_):
            self.assertIn("--sandbox", args)
            self.assertFalse(any("skip-permissions" in a for a in args))
            ok = cwd.name == "run1-batch01"
            out = {"status": "SUCCESS", "response": json.dumps([row()]), "num_turns": 2} if ok else {"status": "ERROR", "error": "quota"}
            return mock.Mock(returncode=0 if ok else 1, stdout=json.dumps(out), stderr="")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rate, "RATINGS", Path(d, "ratings")), \
                mock.patch.object(rate.subprocess, "run", fake), mock.patch.object(rate.shutil, "which", lambda *a, **k: "agy"):
            for n in (1, 2):
                Path(d, "in", f"run1-batch0{n}").mkdir(parents=True)
                Path(d, "in", f"run1-batch0{n}", "items.txt").write_text("===== ITEM i0000000a =====\n", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "quota"):
                rate.gemini(Path(d, "in"), "model-x")
            saved = [json.loads(p.read_text(encoding="utf-8")) for p in Path(d, "ratings", "gemini").iterdir()]
            self.assertEqual([(x["name"], x["items"], x["model"], x["left_behind"]) for x in saved], [("run1-batch01", ["i0000000a"], "model-x", [])])


if __name__ == "__main__":
    unittest.main()
