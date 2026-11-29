import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mobile


class Delivery(unittest.TestCase):
    def test_offline_and_lost_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            queue = root / "queue"
            mobile.dispatch.initialize(queue)
            (queue / "receipts" / "one").write_text(json.dumps({
                "job": {"sha":"fixed"}, "result":"PASS\nprivate details", "finished":"now"}))
            posted = []
            def send(*args):
                posted.append({"id": 12, "body":args[-1][5:], "html_url":"receipt"})
                raise OSError("ack lost")
            state = root / "report"
            with patch.object(mobile, "thread", side_effect=[[], [], posted]), patch.object(
                    mobile, "gh", side_effect=[OSError("offline")]):
                with self.assertRaises(OSError):
                    mobile.reconcile("hzv", 17, state, queue)
                with patch.object(mobile, "gh", side_effect=send):
                    with self.assertRaises(OSError):
                        mobile.reconcile("hzv", 17, state, queue)
                mobile.reconcile("hzv", 17, state, queue)
            self.assertEqual(len(posted), 1)
            self.assertNotIn("private", posted[0]["body"])
            self.assertTrue((state / "sent/job-one").exists())
