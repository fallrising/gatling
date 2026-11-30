import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mobile
import package
from test_package import PKG


class RepeatApproval(unittest.TestCase):
    def test_repeat_reply_survives_replay_and_preserves_state(self):
        key = package.digest(PKG)
        issue = PKG["issue"]
        url = f"https://github.com/{package.AUTHORIZED_REPO}/issues/{issue}"
        first = dict(id=41, user={"login": "fallrising"}, author_association="OWNER",
                     created_at="t", updated_at="t", body="develop hzv " + key)
        again = dict(first, id=42)
        item = dict(user=first["user"], state="open", locked=False,
                    labels=[{"name": "gatling:hzv"}], body=json.dumps(PKG))
        job = {"id": key, "package": PKG}
        for stage in ("pending", "interrupted", "PASS", "BLOCKED", "legacy", "reconciled"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                package.dispatch.initialize(root)
                with patch.object(package, "api", return_value=item):
                    if stage != "legacy":
                        package.admit(issue, "hzv", first, root)
                    success = "PASS " + "a"*40 + " https://github.com/fallrising/gatling/pull/1 " + url + "#issuecomment-50"
                    if stage == "interrupted":
                        for group in ("pending", "jobs", "approvals"):
                            (root/group/key).unlink()
                    if stage not in {"pending", "interrupted"}:
                        result = "BLOCKED: OSError" if stage in {"BLOCKED", "reconciled"} else success
                        package.publish_local(root, "receipts", key, {"job": job, "result": result})
                        (root/"pending"/key).unlink(missing_ok=True)
                    if stage == "reconciled":
                        package.publish_local(root, "reconciled", key, {"result": success})
                    def snapshot():
                        return {p.relative_to(root): p.read_bytes() for d in ("jobs","pending","started","approvals",
                                "executions","receipts","reconciled") for p in (root/d).glob("*")}
                    before = snapshot()
                    real_admit = package.admit
                    with patch.object(mobile, "thread", return_value=[again]), patch.object(
                            package, "admit", side_effect=lambda i,h,c: real_admit(i,h,c,root)), patch.object(
                            mobile, "gh", return_value={"html_url":url}) as post:
                        for _ in range(2):
                            mobile.reconcile("hzv", issue, root/"mobile", root, legacy=False, development=True)
                        post.assert_called_once()
                        body = post.call_args.args[-1]
                        self.assertIn({"pending":"處理中","interrupted":"處理中","BLOCKED":"BLOCKED"}.get(stage,"PASS"),body)
                        self.assertIn(key,body)
                        if stage != "legacy":
                            self.assertIn(url+"#issuecomment-41",body)
                    self.assertEqual(before,snapshot())
                    self.assertEqual(json.loads((root/"decisions/42").read_text())["status"], "duplicate")
