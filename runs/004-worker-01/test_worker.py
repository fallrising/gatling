from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import worker


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state"
        self.bodies = []
        for name, effect in (("comments", lambda: self.bodies), ("post", self.bodies.append),
                             ("execute", lambda: "PASS")):
            mock = patch.object(worker, name, side_effect=effect)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def test_approval_required(self):
        self.bodies.append("please run")
        self.assertFalse(worker.tick(self.state))
        self.execute.assert_not_called()

    def test_duplicate(self):
        self.bodies.append(worker.ORDER)
        self.assertTrue(worker.tick(self.state))
        self.assertTrue(worker.tick(self.state))
        self.execute.assert_called_once()

    def test_receipt_retry(self):
        self.bodies.append(worker.ORDER)
        self.post.side_effect = [None, OSError(), None]
        with self.assertRaises(OSError):
            worker.tick(self.state)
        worker.tick(self.state)
        self.execute.assert_called_once()
        self.assertIn("PASS", self.post.call_args.args[0])

    def test_interrupted(self):
        self.bodies.extend([worker.ORDER, worker.CLAIM])
        worker.tick(self.state)
        self.execute.assert_not_called()
        self.assertIn("BLOCKED", self.bodies[-1])


class Comments(unittest.TestCase):
    def test_reads_second_page_on_older_gh(self):
        import json
        from subprocess import CompletedProcess

        pages = [[{"user": {"login": "other"}, "body": worker.ORDER}] * 100,
                 [{"user": {"login": "fallrising"}, "body": "a\nb"}]]
        with patch.object(worker, "command", side_effect=[
            CompletedProcess([], 0, json.dumps(page)) for page in pages
        ]) as api:
            self.assertEqual(worker.comments(), ["a\nb"])
        self.assertEqual([call.args[0] for call in api.call_args_list], [
            ["gh", "api", f"{worker.THREAD}?per_page=100&page={page}"] for page in (1, 2)
        ])
