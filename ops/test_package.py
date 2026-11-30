import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import package

PKG = {"repo": "fallrising/gatling", "version": 1, "kind": "python-function", "issue": 73,
       "source_sha": "0" * 40, "entrypoint": "answer", "spec": "cases/example.md",
       "acceptance": "runs/example/acceptance.json"}


class PackageTest(unittest.TestCase):
    def test_bounds(self):
        for key, value in (("repo", "other/repo"), ("spec", "cases/../a.md"), ("issue", True),
                           ("version", True), ("source_sha", "main"), ("entrypoint", "a()"),
                           ("acceptance", "ops/script.py"), ("shell", "date")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                package.validate(dict(PKG, **{key: value}))

    def test_approval_and_retry(self):
        key = package.digest(PKG)
        comment = dict(id=1, user={"login": "fallrising"}, author_association="OWNER", body="develop hzv " + key,
                       created_at="t", updated_at="t")
        item = dict(user=comment["user"], state="open", locked=False, labels=[{"name": "gatling:hzv"}],
                    body=json.dumps(PKG))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package.dispatch.initialize(root)
            with patch.object(package, "api", return_value=item):
                package.admit(73, "hzv", comment, root)
                package.admit(73, "hzv", comment, root)
                self.assertEqual([p.name for p in (root / "jobs").iterdir()], [key])
                with self.assertRaises(ValueError):
                    package.admit(74, "hzv", comment, root)
            for change in ({"id": 2, "updated_at": "t2"}, {"id": 3, "author_association": "MEMBER"}):
                with self.assertRaises(ValueError):
                    package.admit(73, "hzv", dict(comment, **change), root)

    def test_replay_persisted_decision_without_github_or_comment(self):
        key = package.digest(PKG)
        item = dict(user={"login": "fallrising"}, state="open", locked=False,
                    labels=[{"name": "gatling:hzv"}], body=json.dumps(PKG))
        comment = dict(id=41, user={"login": "fallrising", "id": 42}, author_association="OWNER",
                       body="develop hzv " + key, created_at="t", updated_at="t")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package.dispatch.initialize(root)
            with patch.object(package, "api", return_value=item), patch.object(
                    package.dispatch, "enqueue", side_effect=OSError("crash after decision")):
                with self.assertRaises(OSError):
                    package.admit(73, "hzv", comment, root)
            with patch.object(package, "api", side_effect=AssertionError("deleted comment")):
                package.maintenance(root)
                decision = json.loads((root / "decisions/41").read_text())
                self.assertEqual(decision["status"], "accepted")
                self.assertEqual(decision["user_id"], 42)
                self.assertRegex(decision["launcher_sha"], "^[0-9a-f]{40}$")
                self.assertTrue(decision["url"].endswith("#issuecomment-41"))
                self.assertTrue((root / "pending" / key).exists())
            bad = dict(comment, id=43)
            with patch.object(package, "api", return_value=dict(item, body="{}")):
                with self.assertRaises(ValueError):
                    package.admit(73, "hzv", bad, root)
            with patch.object(package, "api", side_effect=AssertionError("already rejected")):
                with self.assertRaises(ValueError):
                    package.admit(73, "hzv", bad, root)
            self.assertEqual(json.loads((root / "decisions/43").read_text())["status"], "rejected")

    def test_blocked_receipt_lost_ack_and_retry(self):
        key = package.digest(PKG)
        job = {"id": key, "package": PKG}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package.dispatch.initialize(root)
            package.dispatch.publish(root, root / "receipts" / key, {"job": job, "result": "BLOCKED: OSError"})
            stored = []
            def fake_api(p, tail, *fields):
                if fields:
                    stored.append({"id": 200, "html_url": "url", "user": {"login": "fallrising"},
                                   "body": fields[1][5:]})
                    raise OSError("lost acknowledgement")
                return stored[0]
            with patch.object(package, "api", side_effect=fake_api), patch.object(
                    package.deliver, "output", side_effect=lambda *args: "\n".join(map(json.dumps, stored))):
                # Another damaged local record cannot starve this outbound receipt.
                (root / "decisions").mkdir()
                broken = root / "decisions/3"
                broken.write_text("{")
                with self.assertRaises(ValueError):
                    package.maintenance(root)
                with self.assertRaises(ValueError):
                    package.maintenance(root)
                self.assertTrue((root / "reported" / key).is_file())
                broken.unlink()
                package.maintenance(root)
                package.maintenance(root)
            self.assertEqual(len(stored), 1)
            self.assertIn("workspace not-created", stored[0]["body"])
            self.assertTrue((root / "reported" / key).is_file())

    def test_delivery_provenance_preserves_legacy_receipt(self):
        key = package.digest(PKG)
        job = {"id": key, "package": PKG}
        head = "f" * 40
        owner_url = "https://github.com/fallrising/gatling/issues/73#issuecomment-41"
        with tempfile.TemporaryDirectory() as tmp, patch.object(package, "STATE", Path(tmp)):
            for new_job in [False, True]:
                calls = []
                if new_job:
                    package.publish_local(Path(tmp), "executions", key, {"approval": owner_url})
                pr = {"state": "open", "head": {"sha": head, "repo": {"full_name": PKG["repo"]}},
                      "html_url": "https://example.invalid/47"}
                def api(p, tail, *args):
                    return [pr] if "body" in pr else []
                def create(*args):
                    pr["body"] = args[-1]
                def comment(p, marker, body):
                    calls.append(body)
                    return "receipt-url"
                with patch.object(package.workspace, "git", return_value=head + "\trefs/heads/work"), patch.object(
                        package, "api", side_effect=api), patch.object(package.deliver, "output", side_effect=create
                        ), patch.object(package, "publish_comment", side_effect=comment):
                    package.publish_result(job, head)
                self.assertEqual(owner_url in pr["body"], new_job)
                self.assertEqual(owner_url in calls[0], new_job)
