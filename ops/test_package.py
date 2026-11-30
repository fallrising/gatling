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

    def test_stale_digest_requires_a_fresh_comment_even_if_body_is_restored(self):
        old = package.digest(PKG)
        changed = dict(PKG, source_sha="1" * 40)
        new = package.digest(changed)
        item = dict(user={"login": "fallrising"}, state="open", locked=False,
                    labels=[{"name": "gatling:hzv"}], body=json.dumps(changed))
        cmd = dict(id=1, user=item["user"], author_association="OWNER", created_at="t", updated_at="t",
                   body="develop hzv " + old)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package.dispatch.initialize(root)
            with patch.object(package, "api", return_value=item):
                with self.assertRaises(ValueError) as rejected:
                    package.admit(73, "hzv", cmd, root)
                reason = str(rejected.exception)
                for value in (old, new, changed["source_sha"], changed["spec"], changed["entrypoint"],
                              changed["acceptance"], "#issuecomment-1", "preflight", "Draft PR"):
                    self.assertIn(value, reason)
                item["body"] = json.dumps(PKG)
                with self.assertRaises(ValueError) as repeated:
                    package.admit(73, "hzv", cmd, root)
                self.assertEqual(str(repeated.exception), reason)
                self.assertFalse(list((root / "jobs").iterdir()))
                item["body"] = json.dumps(changed)
                package.admit(73, "hzv", dict(cmd, id=2, body="develop hzv " + new), root)
                self.assertEqual([f.name for f in (root / "pending").iterdir()], [new])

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
                package.maintenance(root)
                self.assertTrue((root / "quarantine/decisions-3").is_file())
                self.assertTrue((root / "reported" / key).is_file())
                broken.unlink()
                package.maintenance(root)
                package.maintenance(root)
            self.assertEqual(len(stored), 1)
            self.assertIn("workspace not-created", stored[0]["body"])
            self.assertTrue((root / "reported" / key).is_file())

    def test_legacy_readback_only(self):
        job = {"id": package.digest(PKG), "package": PKG}
        head = "f" * 40
        marker = "Gatling development " + job["id"]
        pr = {"state": "open", "head": {"sha": head, "repo": {"full_name": PKG["repo"]}}, "html_url": "pr-url",
              "body": f"Refs #73\nPackage {job['id']}\nSource {PKG['source_sha']}\nHead {head}"}
        body = f"{marker}\nPASS · {head}\npr-url"
        comment = {"user": {"login": "fallrising"}, "id": 1, "body": body, "html_url": "comment-url"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(package, "STATE", Path(tmp)):
            record = {"job": job, "result": f"PASS {head} pr-url comment-url"}
            package.publish_local(Path(tmp), "receipts", job["id"], record)
            for pr_list, listing, ok in [([], "", False), ([pr], "", False), ([pr], json.dumps(comment), True)]:
                def read_only_api(p, tail, *fields):
                    self.assertFalse(fields)
                    return pr_list if tail.startswith("pulls?") else comment
                def read_only_cli(*args):
                    self.assertEqual(args[:3], ("gh", "api", "--paginate"))
                    return listing
                with patch.object(package.workspace, "git", return_value=head + "\trefs/heads/work"), patch.object(
                        package, "api", side_effect=read_only_api), patch.object(package.deliver, "output",
                        side_effect=read_only_cli):
                    if ok:
                        self.assertEqual(package.publish_result(job, head), record["result"])
                    else:
                        with self.assertRaises(ValueError):
                            package.publish_result(job, head)

    def test_delivery_requires_matching_approval_and_committed_solution(self):
        import hashlib
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, state = root / "repo", root / "state"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            state.mkdir()
            profile_path = repo / PKG["acceptance"]
            profile_path.parent.mkdir(parents=True)
            profile_path.write_text(json.dumps({"version": 1, "entrypoint": "answer",
                                                "cases": [{"args": [], "expected": 1}]}))
            def commit():
                package.workspace.git(repo, "add", ".")
                package.workspace.git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost",
                                      "commit", "-m", "test")
                return package.workspace.git(repo, "rev-parse", "HEAD")
            source = commit()
            p = dict(PKG, source_sha=source)
            key = package.digest(p)
            job = {"id": key, "package": p}
            branch, folder = package.target(p)
            dest = repo / folder
            dest.mkdir(parents=True)
            text = "def answer(): return 1\n"
            (dest / "solution.py").write_text(text)
            (dest / "test_solution.py").write_text("# fixture\n")
            head = commit()
            origin = root / "remote"
            subprocess.run(["git", "init", "--bare", "-q", str(origin)], check=True)
            package.workspace.git(repo, "remote", "add", "origin", str(origin))
            package.workspace.git(repo, "push", "origin", "HEAD:refs/heads/" + branch)
            url = "https://github.com/fallrising/gatling/issues/73#issuecomment-41"
            with patch.object(package, "ROOT", repo), patch.object(package, "STATE", state):
                with self.assertRaisesRegex(ValueError, "missing durable approval"):
                    package.execute(job)
                package.publish_local(state, "approvals", key, {"comment_id": 41, "url": url})
                package.publish_local(state, "decisions", "41",
                                      {"status": "accepted", "job": job, "comment_id": 41, "url": url, "issue": 73,
                                       "login": "fallrising", "association": "OWNER", "created_at": "t", "updated_at": "t",
                                       "package_sha256": key, "launcher_sha": source})
                package.publish_local(state, "executions", key, {"package": key, "approval": url, "launcher_sha": source})
                with patch.object(package, "api", side_effect=AssertionError("unexpected GitHub operation")):
                    with self.assertRaisesRegex(ValueError, "missing independent acceptance"):
                        package.publish_result(job, head)
                evidence = {"package": key, "source": source, "oracle_blob": package.blob_id(repo,source,p["acceptance"]),
                            "entrypoint": "answer", "cases": 1, "solution_sha256": hashlib.sha256(text.encode()).hexdigest()}
                package.publish_local(state, "acceptance", key, evidence)
                self.assertEqual(package.verify_acceptance(job, head), url)
                for field in evidence:
                    (state/"acceptance"/key).write_text(json.dumps(dict(evidence, **{field: "wrong"})))
                    with patch.object(package, "api", side_effect=AssertionError("unexpected GitHub operation")):
                        with self.subTest(field=field), self.assertRaisesRegex(ValueError, "acceptance binding mismatch"):
                            package.publish_result(job, head)
