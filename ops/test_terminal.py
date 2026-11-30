import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import console
import mobile
import package


class TerminalOutcomeTest(unittest.TestCase):
    def test_005_malformed_job_reports_only_to_bound_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            queue, routes = root / "005", root / "hzv-routes"
            routes.mkdir()
            mobile.dispatch.initialize(queue)
            key = "mobile-81"
            ticket = mobile.dispatch.verifier_ticket(key)
            (routes / key).write_text(json.dumps({"issue": 80, "job": ticket}))
            (queue / "jobs" / key).write_text("{")
            (queue / "receipts" / key).write_text(json.dumps({"job": {"id": key}, "result": "BLOCKED: ValueError"}))
            report = root / "hzv-80"
            posts = []
            def post(endpoint, flag, body):
                self.assertIn("/issues/80/comments", endpoint)
                posts.append({"id": 82, "body": body[5:], "html_url": "https://github.com/fallrising/gatling/issues/80#issuecomment-82"})
                return posts[-1]
            with patch.object(mobile, "thread", return_value=[]), patch.object(mobile, "gh", side_effect=post):
                for issue in [17, 80, 80]:
                    mobile.reconcile("hzv", issue, root / f"hzv-{issue}", queue, routes=routes, legacy=issue == 17)
            self.assertEqual(len(posts), 1)
            self.assertIn("BLOCKED · " + ticket["sha"], posts[0]["body"])
            (report / "lock").touch()
            (report / "sent" / ("job-" + key)).unlink()
            command = dict(id=81, issue_url="https://api.github.com/repos/fallrising/gatling/issues/80",
                           user={"login": "fallrising"}, created_at="t", updated_at="t", body="verify hzv")
            with patch.object(mobile, "gh", return_value=command), patch.object(mobile, "thread", return_value=posts):
                self.assertTrue(console.mobile_job("hzv", 81, repair=True, queue=queue, state=root)["repaired"])
            self.assertIn("unknown SHA", mobile.verifier_payload({}, 80, key, None))
            with self.assertRaises(ValueError):
                mobile.verifier_payload({}, None, key, None)

    def test_development_uses_accepted_decision_or_quarantines_once(self):
        p = dict(version=1, kind="python-function", repo="fallrising/gatling", issue=82, source_sha="a"*40,
                 spec="cases/one.md", acceptance="cases/check.json", entrypoint="build")
        key = package.digest(p)
        job = {"id": key, "package": p}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package.dispatch.initialize(root)
            (root / "decisions").mkdir()
            decision = dict(status="accepted", package_sha256=key, job=job, comment_id=4, issue=82,
                            login="fallrising", association="OWNER",
                            url="https://github.com/fallrising/gatling/issues/82#issuecomment-4")
            (root / "decisions/4").write_text(json.dumps(decision))
            (root / "receipts" / key).write_text(json.dumps({"job": {"id": key}, "result": "BLOCKED: ValueError"}))
            (root / "receipts/unbound").write_text("{")
            with patch.object(package, "publish_comment", return_value="receipt") as publish:
                with self.assertRaises(ValueError):
                    package.maintenance(root)
                package.maintenance(root)
                publish.assert_called_once()
                self.assertEqual(publish.call_args.args[0], p)
                self.assertIn("BLOCKED: inspect local receipt", publish.call_args.args[2])
            self.assertTrue((root / "quarantine/receipts-unbound").exists())
