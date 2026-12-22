import unittest
from unittest import mock

from audit import score


def rated(labels, person=None):
    return {"labels": labels, "person": person}


CLAIM, OTHER = rated([["C", "ok"]], True), rated([["P", "by"]], False)


def row(id, stratum, p, opus, gemini, repo=None, split="test", person=True, cls="C"):
    verdict = {"flagged": "flagged", "candidate": "ambiguous"}.get(stratum, "none")
    a = score.agreed(opus, gemini)
    return {"id": id, "repo": repo or id, "split": split, "stratum": stratum, "p": p, "verdict": verdict, "name_match": stratum in ("flagged", "candidate"),
            "opus": opus, "gemini": gemini, "agreed": a, "opus_labels": [], "gemini_labels": [], "shared": [(cls, "x")] if a == "claim" else [], "person": person}


@mock.patch.object(score, "DRAWS", 2000)
class Score(unittest.TestCase):
    def test_family(self):
        self.assertEqual(score.family([{"i": CLAIM}, {"i": CLAIM}, {"i": rated([])}], "i"), {"answer": "claim", "labels": [("C", "ok")], "person": True})
        self.assertEqual(score.family([{"i": CLAIM}, {"i": OTHER}, {"i": rated([])}], "i")["answer"], "u")
        self.assertEqual(score.family([{"i": CLAIM}, {}, {}], "i")["answer"], "claim")
        self.assertEqual(score.family([{"j": CLAIM}, {}, {}], "i")["answer"], "u")
        self.assertEqual([score.agreed(*x) for x in (("claim", "claim"), ("none", "none"), ("u", "u"), ("claim", "none"))], ["claim", "none", "u", "u"])

    def test_estimate_by_hand(self):
        """Population of 2 + 2 flagged, 10 ambiguous, 100 other tools. Claims by weight: 2, 10 and 0."""
        rows = [row("a", "flagged", 0.5, "claim", "claim"), row("b", "flagged", 0.5, "none", "none"), row("c", "candidate", 0.1, "claim", "claim"),
                row("d", "rest", 0.02, "none", "none"), row("e", "rest", 0.02, "none", "claim")]
        got = score.estimate(rows, "agreed")
        self.assertEqual(got["flow"]["precision"][0], 0.5)
        self.assertEqual(got["flow"]["recall"][0], round(2 / 12, 4))
        self.assertEqual(got["regex"]["recall"][0], 1)
        self.assertLess(got["regex"]["recall"][1], 0.6)  # 1 clean item for 50 tools does not show that nothing was missed
        self.assertEqual(got["all tools"]["prevalence"][0], round(12 / 64, 4))
        self.assertEqual((got["items"], got["flow"]["items"], got["flow"]["claims"]), (4, 2, 1))
        self.assertEqual(score.estimate(rows, "agreed", "claim")["all tools"]["prevalence"][0], round(62 / 114, 4))
        self.assertEqual(score.estimate(rows, "agreed", "none")["regex"]["recall"][0], 1)
        for k in ("precision", "recall"):
            v, low, high = got["flow"][k]
            self.assertTrue(0 <= low <= v <= high <= 1)

    def test_items_from_1_server_count_as_1(self):
        many = [row(f"i{n}", "flagged", 1.0, "claim", "claim", repo=f"r{n}") for n in range(20)]
        one = [{**r, "repo": "r"} for r in many]
        self.assertLess(score.estimate(one, "agreed")["flow"]["precision"][1], score.estimate(many, "agreed")["flow"]["precision"][1] - 0.2)

    def test_report_and_empty_cells(self):
        out = score.report([row("a", "rest", 0.5, "none", "none"), row("b", "rest", 0.5, "none", "claim")])
        self.assertIsNone(out["settled only"]["agreed"]["flow"]["precision"])
        self.assertIsNone(out["settled only"]["agreed"]["regex"]["recall"])
        self.assertEqual(out["disputed"]["weighted_share"], 0.5)

    def test_replay_order(self):
        rows = [row("c1", "flagged", 1, "claim", "claim", repo="r1"), row("c2", "flagged", 1, "claim", "claim", repo="r1"), row("c3", "rest", 1, "claim", "claim", person=False),
                row("p", "rest", 1, "claim", "claim", cls="P", split="dev"), row("n", "rest", 1, "none", "none"), row("d", "rest", 1, "claim", "none")]
        got = score.replay_order(rows)
        self.assertEqual([(r["repo"], r["turn"]) for r in got], [("r1", "C"), ("p", "P"), ("c3", "C")])


if __name__ == "__main__":
    unittest.main()
