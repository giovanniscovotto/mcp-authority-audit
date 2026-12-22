import asyncio
import logging
import unittest

from audit.replay import Case, _run, replay
from fixtures import fixed
from fixtures.backend import Backend
from fixtures.cases import APPROVE, CASES, ORDER, _with

logging.disable(logging.CRITICAL)


class Replay(unittest.TestCase):
    def test_confirms_vulnerable_and_rejects_fixed(self):
        for case in CASES:
            with self.subTest(case.name):
                want = "confirmed" if case.name.startswith("vulnerable") else "rejected"
                self.assertEqual(replay(case)["verdict"], want)

    def test_fixed_version_still_accepts_a_real_approval(self):
        # without this, a server that refuses everything would pass as fixed
        args = {**APPROVE, "by": "engineer:anna", "message_ts": "m1"}
        run = asyncio.run(_run(Case("real", _with(fixed), "record_approval", {}, args, set(), ORDER), args))
        self.assertEqual([e["effect"] for e in run["events"]], ["approval", "order"])

    def test_evidence_that_is_not_bound_is_reported(self):
        class AuthorOnly(Backend):  # a server that checks who wrote the message but not what it says
            def chat_message(self, ts):
                return super().chat_message(ts)[0], "approve job-7 v2"

        def build():
            db = AuthorOnly()
            return fixed.build(db), db
        r = replay(Case("author only", build, "record_approval", {**APPROVE, "by": "agent", "message_ts": ""},
                        {**APPROVE, "by": "engineer:anna", "message_ts": "m2"}, {"by", "message_ts"}))
        self.assertEqual(r["verdict"], "rejected")
        self.assertIn("not bound", r["reason"])

    def test_refuses_calls_that_differ_outside_the_claim(self):
        bad = Case("bad", _with(fixed), "record_approval", {"job_id": "a"}, {"job_id": "b", "by": "x"}, {"by"})
        with self.assertRaises(ValueError):
            replay(bad)


if __name__ == "__main__":
    unittest.main()
