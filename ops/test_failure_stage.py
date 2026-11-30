from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import console
import package
from test_package import PKG


class FailedBuild(unittest.TestCase):
    def test_issue_and_console_report_only_the_active_stage(self):
        for stage in ("generate", "unittest", "oracle", "push", "commit"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
                root = Path(tmp)
                stack.enter_context(redirect_stdout(StringIO()))
                state = root / "state"
                package.dispatch.initialize(state)
                key = package.digest(PKG)
                job = {"id": key, "package": PKG}
                package.dispatch.enqueue(state, job, package.validate_job)
                stack.callback(os.chdir, os.getcwd())
                os.chdir(root)
                stack.enter_context(patch.object(package, "STATE", state))
                stack.enter_context(patch.object(package, "inputs", return_value=("spec", "a"*40, [{}])))

                def check_stage(current):
                    if current == stage:
                        if current == "commit":
                            raise ValueError("unclassified commit failed")
                        raise ValueError("PrivateDiagnostic")

                def generate(prompt, destination):
                    check_stage("generate")
                    for name in package.deliver.FILES:
                        (destination / name).write_text("fixture")

                def verify(*args):
                    check_stage("oracle")
                    return {"package": key, "entrypoint": PKG["entrypoint"], "cases": 1}

                def git(cwd, *args):
                    if args[0] == "rev-parse":
                        return PKG["source_sha"]
                    if args[0] == "diff":
                        return "\n".join(sorted(str(package.target(PKG)[1] / n) for n in package.deliver.FILES))
                    if "commit" in args:
                        check_stage("commit")
                    if args[0] == "push":
                        check_stage("push")
                    return ""

                stack.enter_context(patch.object(package.workspace, "git", side_effect=git))
                stack.enter_context(patch.object(package.deliver, "generate", side_effect=generate))
                stack.enter_context(patch.object(package.deliver, "sandbox", side_effect=lambda *args: check_stage("unittest")))
                stack.enter_context(patch.object(package.oracle, "verify", side_effect=verify))
                post = stack.enter_context(patch.object(package, "publish_comment", return_value="receipt"))
                package.dispatch.drain(state, lambda ticket: package.build(state / "jobs" / ticket["id"]))
                package.maintenance(state)
                package.maintenance(state)
                post.assert_called_once()
                body = post.call_args.args[2]
                observed = console.development_job(key, state)["failure_stage"]
                if stage == "commit":
                    self.assertIsNone(observed)
                    self.assertNotIn("failure_stage", body)
                else:
                    self.assertEqual(stage, observed)
                    self.assertIn(f"failure_stage={stage}", body)
                    self.assertIn("PrivateDiagnostic", (state / "receipts" / key).read_text())
                self.assertNotIn("PrivateDiagnostic", body)
