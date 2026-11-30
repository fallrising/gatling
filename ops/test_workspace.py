from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import workspace


class Closeout(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = root / "origin.git"
            subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
            repo = root / "repo"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            workspace.git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost",
                          "commit", "--allow-empty", "-m", "baseline")
            head = workspace.git(repo, "rev-parse", "HEAD")
            workspace.git(repo, "remote", "add", "origin", str(remote))
            workspace.git(repo, "push", "origin", "HEAD:refs/heads/main")
            examples = [
                ("clean", "pass", "main", "removed"),
                ("dirty", "open('repro','w').write('keep')", "main", "held"),
                ("failed", "raise SystemExit(2)", "main", "held"),
                ("missing", "pass", "unpublished", "held"),
            ]
            for key, code, branch, status in examples:
                result = workspace.run(repo, root/"runs", key, head, branch, [sys.executable, "-c", code])
                self.assertEqual(result["status"], status)
                self.assertEqual(Path(result["workspace"]).exists(), status == "held")
            deadline = workspace.run(repo, root/"runs", "slow", head, "main",
                                     [sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.05)
            self.assertEqual(deadline["status"], "held")
            self.assertIn("workspace deadline exceeded", deadline["reasons"])
            self.assertEqual((root/"runs/dirty/src/repro").read_text(), "keep")
            with self.assertRaises(FileExistsError):
                workspace.run(repo, root/"runs", "dirty", head, "main", ["true"])

    def test_cleanup_after_interruption(self):
        import json
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            workspace.git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost",
                          "commit", "--allow-empty", "-m", "base")
            head = workspace.git(repo, "rev-parse", "HEAD")
            remote = root / "origin"
            subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
            workspace.git(repo, "remote", "add", "origin", str(remote))
            workspace.git(repo, "push", "origin", "HEAD:refs/heads/main")
            for stage in ["before", "after", "dirty"]:
                receipt = root / stage / "receipt.json"
                with patch.object(workspace, "finish_cleanup", side_effect=OSError("simulated crash")):
                    with self.assertRaises(OSError):
                        workspace.run(repo, root, stage, head, "main", [sys.executable, "-c", "pass"])
                record = json.loads(receipt.read_text())
                self.assertEqual(record["status"], "cleanup_pending")
                src = Path(record["workspace"])
                if stage == "after":
                    workspace.git(repo, "worktree", "remove", str(src))
                if stage == "dirty":
                    (src / "operator-note").write_text("preserve")
                restored = workspace.finish_cleanup(repo, receipt, record)
                self.assertEqual(restored["status"], "held" if stage == "dirty" else "removed")
                self.assertEqual(src.exists(), stage == "dirty")
