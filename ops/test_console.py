import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import console


class MobileConsoleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.report = self.root / "hzv-39"
        self.queue = self.root / "queue"
        for folder in ["outbox", "sent"]:
            (self.report / folder).mkdir(parents=True)
        (self.report / "lock").touch()
        (self.root / "hzv-routes").mkdir()
        (self.root / "hzv-routes/mobile-44").write_text("39")
        console.mobile.dispatch.initialize(self.queue)
        job = {"id": "mobile-44", "sha": "fixed"}
        (self.queue / "jobs/mobile-44").write_text(json.dumps(job))
        (self.queue / "receipts/mobile-44").write_text(json.dumps(
            {"result": "PASS\nprivate detail", "job": job, "finished": "now"}))
        self.payload = "PASS · fixed · now"
        (self.report / "outbox/job-mobile-44").write_text(json.dumps(self.payload))
        self.command = {"id": 44, "user": {"login": "fallrising"}, "updated_at": "t", "created_at": "t",
                        "issue_url": "https://api.github.com/repos/fallrising/gatling/issues/39",
                        "body": "verify hzv"}
        self.item = {"id": 55, "body": "Gatling hzv / job-mobile-44\n\n" + self.payload,
                     "html_url": "https://github.com/fallrising/gatling/issues/39#issuecomment-55"}
        self.items = [self.item]
        for call in (patch.object(console.mobile, "gh", return_value=self.command),
                     patch.object(console.mobile, "thread", side_effect=lambda _: self.items)):
            call.start()
            self.addCleanup(call.stop)

    def invoke(self, repair=False):
        return console.mobile_job("hzv", 44, repair=repair, queue=self.queue, state=self.root)

    def test_loss_of_sent_pointer_and_idempotent_repair(self):
        self.assertFalse(self.invoke()["local_delivery"])
        self.assertTrue(self.invoke(True)["repaired"])
        self.assertFalse(self.invoke(True)["repaired"])
        self.assertEqual(self.invoke()["github_receipt"], self.item["html_url"])

    def test_conflicting_or_absent_remote_evidence(self):
        for items in [[], [self.item, self.item], [dict(self.item, body=self.item["body"] + "!")]]:
            self.items = items
            with self.subTest(items=items), self.assertRaises(ValueError):
                self.invoke(True)
            self.assertFalse((self.report / "sent/job-mobile-44").exists())

    def test_broken_binding_and_changed_local_outbox(self):
        (self.root / "hzv-routes/mobile-44").write_text("17")
        with self.assertRaises(ValueError):
            self.invoke(True)
        (self.root / "hzv-routes/mobile-44").write_text("39")
        (self.report / "outbox/job-mobile-44").write_text('"other"')
        with self.assertRaises(ValueError):
            self.invoke(True)


class PackageConsoleTest(unittest.TestCase):
    def test_package_cannot_adopt_another_workspaces_receipt(self):
        import package
        p = {"version": 1, "kind": "python-function", "repo": "fallrising/gatling",
             "issue": 46, "source_sha": "a" * 40, "spec": "cases/spec.md",
             "acceptance": "runs/frozen/acceptance.py", "entrypoint": "build"}
        key = package.digest(p)
        branch, _ = package.target(p)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "jobs").mkdir()
            (root / "jobs" / key).write_text(json.dumps({"id": key, "package": p}))
            folder = root / "workspaces" / key
            folder.mkdir(parents=True)
            record = dict(attempt=key, source=p["source_sha"], branch=branch, status="removed", head="b"*40)
            path = folder / "receipt.json"
            path.write_text(json.dumps(record))
            self.assertEqual(console.development_job(key, root)["workspace"]["head"], record["head"])
            path.write_text(json.dumps(dict(record, branch="different")))
            with self.assertRaises(ValueError):
                console.development_job(key, root)

    def test_package_provenance_and_legacy_absence(self):
        import package
        p = dict(version=1, kind="python-function", repo="fallrising/gatling", issue=46, source_sha="a"*40,
                 spec="cases/spec.md", acceptance="cases/test.json", entrypoint="build")
        key = package.digest(p)
        job = {"id": key, "package": p}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(folder, name, value):
                (root / folder).mkdir(exist_ok=True)
                (root / folder / name).write_text(json.dumps(value))
            write("jobs", key, job)
            result = console.development_job(key, root)
            self.assertTrue(all(result[k] is None for k in ("approval", "execution", "acceptance")))
            url = "https://github.com/fallrising/gatling/issues/46#issuecomment-55"
            decision = dict(comment_id=55, url=url, issue=46, status="accepted", package_sha256=key, job=job)
            execution = dict(package=key, launcher_sha="b"*40, approval=url)
            evidence = dict(package=key, source="a"*40, entrypoint="build", cases=2, oracle_blob="d"*40,
                            solution_sha256="e"*64)
            write("approvals", key, dict(comment_id=55, url=url))
            write("decisions", "55", decision)
            write("executions", key, execution)
            write("acceptance", key, evidence)
            self.assertEqual(console.development_job(key, root)["acceptance"], evidence)
            for folder, name, record, field in [("decisions", "55", decision, "package_sha256"),
                                                ("executions", key, execution, "package"),
                                                ("acceptance", key, evidence, "package")]:
                write(folder, name, dict(record, **{field: "0"*64}))
                with self.subTest(folder=folder), self.assertRaises(ValueError):
                    console.development_job(key, root)
                write(folder, name, record)
