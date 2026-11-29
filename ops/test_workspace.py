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
            self.assertEqual((root/"runs/dirty/src/repro").read_text(), "keep")
            with self.assertRaises(FileExistsError):
                workspace.run(repo, root/"runs", "dirty", head, "main", ["true"])
