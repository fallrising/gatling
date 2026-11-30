from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest

from approval import replay, step


class Approval(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(Path(__file__).with_name("approval-cases.json").read_text())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "ledger"
        self.plan = self.spec["plan"]
        self.comment, self.claim = self.spec["cases"][0]["events"]
        self.send({"type": "proposal", "plan": self.plan})

    def send(self, event):
        return step(self.db, event, self.spec["policy"])

    def test_four_scenarios(self):
        self.assertTrue(all(row["passed"] for row in replay(self.spec)))

    def test_wrong_thread_and_scope(self):
        self.assertEqual(self.send(dict(self.comment, pr=43))["decision"], "wrong_thread")
        self.assertEqual(self.send(dict(self.comment, body="核定 op-42"))["decision"], "wrong_operation")
        new = self.send({"type":"proposal", "plan":dict(self.plan, host="hzd")})["operation"]
        self.assertEqual(self.send(dict(self.comment, body="核定 " + new))["decision"], "outside_scope")

    def test_stale_after_restore(self):
        self.send(self.comment)
        self.send({"type":"proposal", "plan":dict(self.plan, host="hzd")})
        self.send({"type":"proposal", "plan":self.plan})
        self.assertEqual(self.send(self.claim)["decision"], "superseded")

    def test_concurrent_consumers(self):
        self.send(self.comment)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(self.send, [self.claim, self.claim]))
        self.assertCountEqual([row["decision"] for row in results], ["simulated_claim","already_claimed"])
