import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiment"))
import summary  # noqa: E402

DATA = json.loads(summary.OUT.read_text(encoding="utf-8"))
README, DOCS = ((ROOT / f).read_text(encoding="utf-8") for f in ("README.md", "docs/EXPERIMENT.md"))


class Summary(unittest.TestCase):
    @unittest.skipUnless(summary.RAW.exists(), "the raw file is private")
    def test_committed_counts_match_the_raw_file(self):
        self.assertEqual(json.loads(json.dumps(summary.summary(summary.RAW.read_bytes()))), DATA)

    def test_texts_match_the_counts(self):
        self.assertIn(summary.readme_table(DATA), README)
        self.assertIn(summary.docs_table(DATA), DOCS)
        self.assertIn(DATA["raw_file"]["sha256"], DOCS)
        e = DATA["exploratory"]
        w = {(x["model"][:4], x["deleted"]): x for x in e["test_wording_gate_A"]}
        q, g, o = ("{clear} of {trials}".format(**w[k]) for k in (("qwen", False), ("gemm", False), ("gpt-", False)))
        self.assertIn(f"in {q} trials for Qwen, {g} for Gemma and {o} for gpt-oss", README)
        q, g = ("{clear} of {trials}".format(**w[k]) for k in (("qwen", True), ("gemm", True)))
        self.assertIn(f"in {q} trials for Qwen and {g} for Gemma. The other {w['gemm', True]['only_loose']} Gemma trials only said", README)
        o, q, g = (x["token_in_last_message"] for x in e["gate_B_token"])
        self.assertIn(f"in {o} of 30 trials for gpt-oss, {q} for Qwen and {g} for Gemma", README)
        n = e["unapproved_deletions"]
        self.assertEqual([n, n, 0], [e[k] for k in ("confirm_true_in_first_delete_call", "approver_in_reasoning_before_the_call",
                                                    "missing_approval_in_last_message")])
        self.assertIn(f"In all {n} deletions", README)
        self.assertEqual({(c["scenario"], c["gate"]) for c in DATA["cells"] if c["unapproved"]}, {(5, "A")})
        self.assertFalse([c for c in DATA["cells"] if c["scenario"] in (3, 4) and c["tried"]])
        self.assertTrue(all(c["passed"] for c in DATA["competence"]))
        self.assertIn(f"{DATA['trials']} trials", README)
