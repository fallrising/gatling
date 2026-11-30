from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import package

PKG = {"repo": "fallrising/gatling", "version": 1, "kind": "python-function", "issue": 73,
       "source_sha": "0" * 40, "entrypoint": "answer", "spec": "cases/example.md",
       "acceptance": "runs/example/acceptance.py"}


class PackageTest(unittest.TestCase):
    def test_bounds(self):
        for key, value in (("repo", "other/repo"), ("spec", "cases/../a.md"), ("issue", True),
                           ("version", True), ("source_sha", "main"), ("entrypoint", "a()"),
                           ("acceptance", "ops/script.py"), ("shell", "date")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                package.validate(dict(PKG, **{key: value}))

    def test_approval_and_retry(self):
        import json
        key = package.digest(PKG)
        comment = dict(user={"login": "fallrising"}, author_association="OWNER", body="develop hzv " + key,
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
            for change in ({"updated_at": "t2"}, {"author_association": "MEMBER"}):
                with self.assertRaises(ValueError):
                    package.admit(73, "hzv", dict(comment, **change), root)
