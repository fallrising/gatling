from contextlib import ExitStack
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mobile
import package
from test_package import PKG


class IssueDecoderFailure(unittest.TestCase):
    def test_reject_once_and_continue_the_same_tick(self):
        good = dict(PKG, issue=74)
        key = package.digest(good)
        invalid_body = "decoder fixture"
        owner = {"login": "fallrising"}
        comment = dict(user=owner, author_association="OWNER", created_at="t", updated_at="t")
        threads = {
            73: [dict(comment, id=41, body="develop hzv " + "0" * 64)],
            74: [dict(comment, id=42, body="develop hzv " + key)],
        }
        bodies = {73: invalid_body, 74: json.dumps(good)}

        def issue_api(_repo, endpoint):
            return dict(user=owner, state="open", locked=False, labels=[{"name": "gatling:hzv"}],
                        body=bodies[int(endpoint.split("/")[-1])])

        loads = json.loads

        def decode(body):
            if body == invalid_body:
                raise RecursionError("fixture-only diagnostic")
            return loads(body)

        posts = []
        def post(endpoint, flag, field):
            issue = int(endpoint.split("/")[-2])
            url = f"https://github.com/fallrising/gatling/issues/{issue}#issuecomment-101"
            reply = dict(comment, id=101, html_url=url, body=field.removeprefix("body="))
            threads[issue].append(reply)
            posts.append((issue, reply["body"]))
            return reply

        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp)
            dev, queue = root / "development", root / "queue"
            package.dispatch.initialize(dev)
            package.dispatch.initialize(queue)
            stack.enter_context(patch.dict(mobile.os.environ, GATLING_DEVELOPMENT="1"))
            stack.enter_context(patch.object(mobile, "STATE", root / "mobile"))
            stack.enter_context(patch.object(mobile.dispatch, "ROOT", queue))
            stack.enter_context(patch.object(mobile, "discover", return_value=set(threads)))
            stack.enter_context(patch.object(mobile, "thread", side_effect=lambda ep: list(threads[int(ep.split("/")[-2])])))
            stack.enter_context(patch.object(mobile, "gh", side_effect=post))
            stack.enter_context(patch.object(package, "api", side_effect=issue_api))
            stack.enter_context(patch.object(package, "admit", partial(package.admit, root=dev)))
            maintenance = stack.enter_context(patch.object(package, "maintenance", wraps=partial(package.maintenance, dev)))
            stack.enter_context(patch.object(package.json, "loads", side_effect=decode))
            mobile.tick("hzv", 73, True)
            maintenance.assert_called_once()
            self.assertEqual(json.loads((dev / "decisions/41").read_text())["status"], "rejected")
            self.assertEqual(json.loads((dev / "decisions/42").read_text())["status"], "accepted")
            self.assertEqual([p.name for p in (dev / "pending").iterdir()], [key])
            bodies[73] = json.dumps(PKG)
            mobile.tick("hzv", 73, True)
            self.assertEqual(maintenance.call_count, 2)
            self.assertEqual(len(posts), 1)
            issue, body = posts[0]
            self.assertEqual(issue, 73)
            for token in ("BLOCKED", "JSON", "preflight hzv"):
                self.assertIn(token, body)
            self.assertNotIn(invalid_body, body)
            self.assertNotIn("fixture-only diagnostic", body)
            self.assertEqual([p.name for p in (dev / "jobs").iterdir()], [key])
