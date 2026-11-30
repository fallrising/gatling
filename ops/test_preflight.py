import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import package


class Preview(unittest.TestCase):
    def test_pinned_inputs_without_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            cases = repo / "cases"
            cases.mkdir()
            (cases / "x.md").write_text("Return zero.")
            (cases / "x.json").write_text('{"version":1,"entrypoint":"x","cases":[{"args":[],"expected":0}]}')
            git = package.workspace.git
            git(repo, "add", ".")
            git(repo, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "fixture")
            sha = git(repo, "rev-parse", "HEAD")
            p = dict(version=1, kind="python-function", repo=package.AUTHORIZED_REPO, issue=10,
                     source_sha=sha, spec="cases/x.md", acceptance="cases/x.json", entrypoint="x")
            (cases / "x.json").write_text("broken working tree")
            with patch.object(package, "ROOT", repo), patch.object(package, "verify_source", return_value=sha):
                self.assertEqual(package.preflight(p)["cases"], 1)
                self.assertEqual(package.preflight(p)["package"], package.digest(p))
                with self.assertRaisesRegex(ValueError, "cases/missing.md"):
                    package.preflight(dict(p, spec="cases/missing.md"))
                with self.assertRaises(ValueError):
                    package.preflight(dict(p, entrypoint="wrong"))

    def test_comment_identity_replay_and_transient_failure(self):
        import mobile
        owner = dict(body="preflight hzv", user={"login": "fallrising"}, author_association="OWNER",
                     created_at="t", updated_at="t")
        comments = [dict(owner, id=1, updated_at="later"), dict(owner, id=2, author_association="MEMBER"),
                    dict(owner, id=3, body="preflight hzd"), dict(owner, id=4)]
        with tempfile.TemporaryDirectory() as tmp:
            state, queue = Path(tmp)/"mobile", Path(tmp)/"queue"
            mobile.dispatch.initialize(queue)
            with patch.object(mobile, "thread", return_value=comments), patch.object(
                    package, "mobile_preflight", side_effect=[OSError("offline"), "ready"]) as preview, patch.object(
                    mobile, "gh", return_value={"html_url":"receipt"}) as post:
                mobile.reconcile("hzv", 73, state, queue, development=False)
                with self.assertRaises(OSError):
                    mobile.reconcile("hzv", 73, state, queue, development=True)
                for _ in range(2):
                    mobile.reconcile("hzv", 73, state, queue, development=True)
                self.assertEqual(preview.call_count, 2)
                preview.assert_called_with(73, "hzv")
                post.assert_called_once()
                self.assertEqual([x.name for x in (state/"sent").iterdir()], ["mobile-4"])
                self.assertFalse(any((queue/"jobs").iterdir()))
