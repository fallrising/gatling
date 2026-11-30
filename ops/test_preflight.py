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
