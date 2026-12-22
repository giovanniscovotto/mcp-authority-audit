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


    def test_collect_fails_a_batch_with_a_foreign_call_or_a_partial_read(self):
        def transcript(name, lines, *extra):
            file = str(Path(d, "in", name, "items.txt"))
            use = [{"type": "tool_use", "name": "Read", "input": {"file_path": file}}, *extra, {"type": "tool_use", "name": "SubagentHandback", "input": {"message": "[]"}}]
            result = {"type": "tool_result", "content": "\n".join(f"{n}\tx" for n in range(1, lines + 1))}
            rows = [{"message": {"role": "user", "content": f"Read the file {file}"}}, {"message": {"role": "assistant", "model": "m", "content": use}},
                    {"message": {"role": "user", "content": [result]}}]
            Path(d, "t", f"{name}.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")

        with tempfile.TemporaryDirectory() as d, mock.patch.object(rate, "RATINGS", Path(d, "ratings")):
            Path(d, "t").mkdir()
            for n in range(1, 4):
                Path(d, "in", f"run1-batch0{n}").mkdir(parents=True)
                Path(d, "in", f"run1-batch0{n}", "items.txt").write_text("a\nb\nc\n", encoding="utf-8")
            transcript("run1-batch01", 4)
            transcript("run1-batch02", 4, {"type": "tool_use", "name": "Read", "input": {"file_path": "C:/other.txt"}})
            transcript("run1-batch03", 2)
            rate.collect("opus", Path(d, "in"), Path(d, "t"))
            saved = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(d, "ratings", "opus").iterdir())]
            self.assertEqual([(x["failure"], x["reply"]) for x in saved], [(None, "[]"), ("other tool call", ""), ("file not read completely", "")])

    def test_gemini_runner(self):
        """Batch 1 is fine, batch 2 used a tool, batch 3 hits the quota. Run 2 is not started."""
        sent = []

        def fake(args, input, cwd, **_):
            self.assertIn("--sandbox", args)
            self.assertFalse(any("skip-permissions" in a for a in args))
            self.assertIn("read_file(*)", json.loads(args[args.index("--settings") + 1])["permissions"]["deny"])
            self.assertEqual(list(Path(cwd).iterdir()), [])
            sent.append(json.loads(input)["message"]["content"])
            out = [{"event": "init", "init": {"model": "model-x"}}]
            if len(sent) == 2:
                out.append({"event": "step_update", "step_update": {"step_type": "tool", "tool_name": "search_web"}})
            out.append({"event": "result", "result": {"status": "SUCCESS", "response": json.dumps([row()])} if len(sent) < 3 else {"status": "ERROR", "error": "quota"}})
            return mock.Mock(returncode=0 if len(sent) < 3 else 1, stdout="\n".join(map(json.dumps, out)), stderr="")

        with tempfile.TemporaryDirectory() as d, mock.patch.object(rate, "RATINGS", Path(d, "ratings")), \
                mock.patch.object(rate.subprocess, "run", fake), mock.patch.object(rate.shutil, "which", lambda *a, **k: "agy"):
            for n in ("run1-batch01", "run1-batch02", "run1-batch03", "run2-batch01"):
                Path(d, "in", n).mkdir(parents=True)
                Path(d, "in", n, "items.txt").write_text(f"{n} \u00e6\n===== ITEM i0000000a =====\n", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "quota"):
                rate.gemini(Path(d, "in"), "model-x", 1)
            self.assertEqual([x.split()[:2] for x in sent], [[f"run1-batch0{n}", "\u00e6"] for n in (1, 2, 3)])
            saved = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(d, "ratings", "gemini").glob("run*.json"))]
            self.assertEqual([(x["name"], x["failure"], len(x["tool_events"]), bool(x["reply"]), x["model"]) for x in saved],
                             [("run1-batch01", None, 0, True, "model-x"), ("run1-batch02", "tool event", 1, False, "model-x")])
            self.assertEqual(len(list(Path(d, "ratings", "gemini").glob("error-run1-batch03*"))), 1)


if __name__ == "__main__":
    unittest.main()
