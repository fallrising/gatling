import fcntl
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import package
from test_package import PKG


class PassRecovery(unittest.TestCase):
    def test_adopt_after_lost_get_without_writes_or_regeneration(self):
        key = package.digest(PKG)
        job = {"id": key, "package": PKG}
        head = "a" * 40
        branch, _ = package.target(PKG)
        issue_url = f"https://github.com/{PKG['repo']}/issues/{PKG['issue']}"
        approval = issue_url + "#issuecomment-41"
        comments, prs = [], []
        visible = True
        fail_get = True

        def cli(*args):
            if args[:3] == ("gh", "pr", "create"):
                prs.append({"state": "open", "head": {"sha": head, "repo": {"full_name": PKG["repo"]}},
                            "body": args[-1], "html_url": "https://github.com/fallrising/gatling/pull/1"})
                return ""
            self.assertEqual(args[:3], ("gh", "api", "--paginate"))
            return "\n".join(map(json.dumps, comments)) if visible else ""

        def api(p, path, *args):
            nonlocal fail_get
            if path.startswith("pulls?"):
                return prs
            if args:
                comments.append({"id": 42, "html_url": issue_url + "#issuecomment-42",
                                 "body": args[-1][5:], "user": {"login": "fallrising"}})
            elif fail_get:
                fail_get = False
                raise subprocess.TimeoutExpired("gh", 90)
            return comments[-1]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package.dispatch.initialize(root)
            package.dispatch.enqueue(root, job, package.validate_job)
            package.publish_local(root, "approvals", key, {"comment_id": 41, "url": approval})
            workspace = root / "workspaces" / key
            workspace.mkdir(parents=True)
            (workspace / "receipt.json").write_text(json.dumps(dict(status="removed", source=PKG["source_sha"],
                                                                    branch=branch, attempt=key, head=head)))
            with patch.object(package, "api", side_effect=api), patch.object(package.deliver, "output", side_effect=cli), patch.object(
                    package.workspace, "git", return_value=head + "\trefs/heads/" + branch), patch.object(
                    package, "verify_acceptance", return_value=approval) as verify, patch.object(package, "execute") as execute:
                package.dispatch.drain(root, lambda ticket: package.publish_result(ticket, head, root=root))
                saved = (root / "receipts" / key).read_bytes()
                self.assertEqual(json.loads(saved)["result"], "BLOCKED: TimeoutExpired")
                self.assertIn("交付待對帳", package.repeat_reply(root, job, "hzv"))
                with (root / "worker.lock").open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    package.maintenance(root)
                    self.assertEqual(verify.call_count, 1)
                visible = False
                package.maintenance(root)
                self.assertFalse((root / "reconciled" / key).exists())
                visible = True
                # An inconsistent public receipt requires operator inspection.
                original = comments[0]["body"]
                comments[0]["body"] += " changed"
                with self.assertRaises(ValueError):
                    package.maintenance(root)
                quarantine = root / "quarantine" / ("receipts-" + key)
                details = json.loads(quarantine.read_text())
                self.assertEqual(details["stage"], "delivery_readback")
                self.assertEqual(details["reason"], "receipt readback mismatch")
                comments[0]["body"] = original
                quarantine.unlink()  # Operator clears the isolated fixture after inspection.
                package.maintenance(root)
                package.maintenance(root)
                self.assertEqual(verify.call_args.args, (job, head, root))
                self.assertEqual(len(prs), 1)
                self.assertEqual(len(comments), 1)
                self.assertTrue(json.loads((root / "reconciled" / key).read_text())["result"].endswith(comments[0]["html_url"]))
                self.assertEqual(saved, (root / "receipts" / key).read_bytes())
                self.assertFalse((root / "pending" / key).exists())
                execute.assert_not_called()
