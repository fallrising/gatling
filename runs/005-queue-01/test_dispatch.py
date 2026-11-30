import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dispatch


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        dispatch.initialize(self.root)
        self.job = dict(id="sample", kind=dispatch.KIND, sha=dispatch.worker.SHA)

    @patch.object(dispatch.worker, "execute", return_value="PASS\nhead " + dispatch.worker.SHA)
    def test_two_distinct_and_duplicate(self, execute):
        for key in ("alpha", "beta", "alpha"):
            dispatch.enqueue(self.root, dict(self.job, id=key))
        dispatch.drain(self.root)
        dispatch.enqueue(self.root, dict(self.job, id="beta"))
        dispatch.drain(self.root)
        self.assertEqual(execute.call_count, 2)
        self.assertEqual(json.loads((self.root / "receipts/alpha").read_text())["executed_sha"], dispatch.worker.SHA)
        self.assertEqual(len(list((self.root / "receipts").iterdir())), 2)

    @patch.object(dispatch.worker, "execute")
    def test_orphan_claim(self, execute):
        dispatch.enqueue(self.root, self.job)
        dispatch.publish(self.root, self.root / "started/sample", {"at": "interrupted"})
        dispatch.drain(self.root)
        self.assertIn("BLOCKED", (self.root / "receipts/sample").read_text())
        execute.assert_not_called()

    def test_reject_unknown_workload(self):
        with self.assertRaises(ValueError):
            dispatch.enqueue(self.root, dict(self.job, kind="shell"))

    def test_upgrade_blocks_before_claim_and_records_actual_checkout(self):
        old = dispatch.verifier_ticket("old")
        dispatch.enqueue(self.root, old)
        other = "a" * 40
        with patch.object(dispatch.worker, "SHA", other), patch.object(
                dispatch.worker, "execute", return_value="PASS\nhead " + other) as run:
            dispatch.enqueue(self.root, dispatch.verifier_ticket("new"))
            dispatch.drain(self.root)
        self.assertFalse((self.root / "started/old").exists())
        blocked = json.loads((self.root / "receipts/old").read_text())
        self.assertEqual(blocked["result"], "BLOCKED: verifier version mismatch")
        self.assertIsNone(blocked["executed_sha"])
        receipt = json.loads((self.root / "receipts/new").read_text())
        self.assertEqual(receipt["executed_sha"], other)
        self.assertEqual(receipt["launcher_sha256"], dispatch.launcher_hash())
        run.assert_called_once()

    def test_corrupt_pending_does_not_starve_custom_executor(self):
        dispatch.enqueue(self.root, {"id": "z", "payload": "custom"}, lambda job: None)
        dispatch.enqueue(self.root, self.job)
        (self.root / "pending/sample").write_text("{")
        dispatch.drain(self.root, execute=lambda job: "PASS " + job["payload"])
        broken = json.loads((self.root / "receipts/sample").read_text())
        good = json.loads((self.root / "receipts/z").read_text())
        self.assertTrue(broken["result"].startswith("BLOCKED"))
        self.assertFalse((self.root / "started/sample").exists())
        self.assertEqual(good["result"], "PASS custom")

    def test_changed_launcher_and_unverified_head(self):
        dispatch.enqueue(self.root, dispatch.verifier_ticket("old"))
        with patch.object(dispatch, "launcher_hash", return_value="0" * 64):
            dispatch.drain(self.root)
        self.assertFalse((self.root / "started/old").exists())
        dispatch.enqueue(self.root, self.job)
        with patch.object(dispatch.worker, "execute", return_value="PASS\nhead " + "0" * 40):
            dispatch.drain(self.root)
        receipt = json.loads((self.root / "receipts/sample").read_text())
        self.assertEqual(receipt["executed_sha"], "0" * 40)
        self.assertTrue(receipt["result"].startswith("BLOCKED"))
