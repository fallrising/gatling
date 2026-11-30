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


class Routing(unittest.TestCase):
    def test_discovery_filters_and_pagination(self):
        ok = dict(number=80, state="open", locked=False, user={"login": "fallrising"},
                  labels=[{"name": "gatling:hzv"}, {"name": "gatling:hzd"}])
        rejected = [dict(ok, number=81, pull_request={}), dict(ok, number=82, labels=[]),
                    dict(ok, number=83, user={"login": "other"}), dict(ok, number=84, locked=True)]
        with patch.object(mobile, "gh", side_effect=[[ok] * 100, rejected]) as api:
            self.assertEqual(mobile.discover("hzv"), {80})
            self.assertEqual(api.call_count, 2)

    def test_receipt_routing_after_label_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            queue, routes = root / "queue", root / "routes"
            routes.mkdir()
            mobile.dispatch.initialize(queue)
            comment = {"id": 42, "body": "verify hzv"}
            sent = []
            def post(url, flag, body):
                sent.append((url, body))
                return {"html_url": "receipt"}
            with patch.object(mobile, "thread", return_value=[comment]), patch.object(mobile, "gh", side_effect=post):
                mobile.reconcile("hzv", 80, root / "80", queue, routes=routes, legacy=False)
                for name in ["mobile-42", "historical"]:
                    (queue / "receipts" / name).write_text(json.dumps({
                        "job": {"sha": "fixed"}, "result": "PASS", "finished": "now"}))
                for number in [17, 81, 80]:
                    mobile.reconcile("hzv", number, root / str(number), queue, routes=routes,
                                     legacy=number == 17, accept=False)
            self.assertEqual(len(sent), 2)
            self.assertIn("issues/17/", sent[0][0])
            self.assertIn("job-historical", sent[0][1])
            self.assertIn("issues/80/", sent[1][0])
            self.assertIn("job-mobile-42", sent[1][1])

    def test_upgrade_and_bad_records_allow_another_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state, queue = root / "state", root / "queue"
            routes = state / "hzv-routes"
            routes.mkdir(parents=True)
            mobile.dispatch.initialize(queue)
            old = mobile.dispatch.verifier_ticket("mobile-1")
            mobile.dispatch.enqueue(queue, old)
            (routes / "mobile-1").write_text("17")  # legacy source format
            (queue / "receipts/mobile-1").write_text(json.dumps({
                "job": old, "result": "PASS", "finished": "earlier"}))
            (queue / "receipts/bad").write_text('{"result":""}')
            (routes / "mobile-99").write_text("{")
            posted = []
            def comments(endpoint):
                number = 1 if "/17/" in endpoint else 2
                return [{"id": number, "body": "verify hzv"}]
            def send(endpoint, flag, body):
                posted.append((endpoint, body))
                return {"html_url": "receipt"}
            with patch.object(mobile, "STATE", state), patch.object(mobile.dispatch, "ROOT", queue), patch.object(
                    mobile.dispatch.worker, "SHA", "b" * 40), patch.object(mobile, "thread", side_effect=comments), patch.object(
                    mobile, "gh", side_effect=send), patch.object(mobile, "discover", return_value={88}):
                with self.assertRaises(RuntimeError):
                    mobile.tick("hzv", 17, True)
            self.assertEqual(json.loads((queue / "jobs/mobile-1").read_text()), old)
            self.assertEqual(json.loads((queue / "jobs/mobile-2").read_text())["sha"], "b" * 40)
            self.assertEqual(json.loads((routes / "mobile-2").read_text())["issue"], 88)
            self.assertTrue((routes / "blocked/mobile-99").is_file())
            self.assertTrue((state / "hzv-17/blocked/receipt-bad").is_file())
            self.assertEqual(len(posted), 1)
            self.assertIn(old["sha"], posted[0][1])

    def test_legacy_missing_ticket_cannot_invent_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            queue = Path(tmp)
            mobile.dispatch.initialize(queue)
            with self.assertRaisesRegex(ValueError, "no original"):
                mobile.wake_verifier(queue, "mobile-1", 17)
            self.assertFalse((queue / "jobs/mobile-1").exists())
