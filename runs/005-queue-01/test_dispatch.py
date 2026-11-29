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

    @patch.object(dispatch.worker, "execute", return_value="PASS")
    def test_two_distinct_and_duplicate(self, execute):
        for key in ("alpha", "beta", "alpha"):
            dispatch.enqueue(self.root, dict(self.job, id=key))
        dispatch.drain(self.root)
        dispatch.enqueue(self.root, dict(self.job, id="beta"))
        dispatch.drain(self.root)
        self.assertEqual(execute.call_count, 2)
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
