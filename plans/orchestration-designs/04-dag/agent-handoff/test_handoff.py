"""Offline regression tests for the two-agent handoff."""

from contextlib import closing
import json
import multiprocessing
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import handoff


class HandoffTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.state = self.root / "state"
        self.call_log = self.root / "calls.jsonl"

        self.git(self.repo, "init", "--quiet")
        test_file = (self.repo / handoff.TARGET).with_name("test_waiting.py")
        test_file.parent.mkdir(parents=True)
        test_file.write_text(
            "import unittest\n"
            f"from {handoff.TARGET.stem} import MARKER\n"
            "\n"
            "class WaitingTest(unittest.TestCase):\n"
            "    def test_build_marker(self):\n"
            "        self.assertEqual(MARKER, 'builder delivery')\n"
        )
        self.git(self.repo, "add", ".")
        self.git(self.repo, "-c", "user.name=Fixture", "-c",
                 "user.email=fixture@example.invalid", "commit", "-qm", "Base")
        self.base = self.git(self.repo, "rev-parse", "HEAD")

        agent_patch = patch.multiple(handoff, REPO=self.repo, call_agent=self.call_agent)
        agent_patch.start()
        self.addCleanup(agent_patch.stop)

    @staticmethod
    def git(cwd, *args):
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def call_agent(self, cwd, role, prompt, evidence_dir):
        cwd = Path(cwd)
        head = self.git(cwd, "rev-parse", "HEAD")
        dirty = self.git(cwd, "status", "--porcelain")
        with self.call_log.open("a") as log:
            log.write(json.dumps(dict(role=role, cwd=str(cwd), head=head, dirty=dirty)) + "\n")

        result = dict(session=f"{role}-session", model="offline")
        if role == "build":
            (cwd / handoff.TARGET.name).write_text("MARKER = 'builder delivery'\n")
        elif role == "verify":
            self.assertEqual(dirty, "")
            self.assertEqual(self.git(cwd, "rev-parse", "HEAD^"), self.base)
            self.assertEqual(self.git(cwd, "diff", "--name-only", self.base, head), str(handoff.TARGET))
            tests = subprocess.run(
                [sys.executable, "-B", "-m", "unittest", "-v", "test_waiting"],
                cwd=cwd,
                capture_output=True,
                text=True,
            )
            self.assertEqual(tests.returncode, 0, tests.stderr)
            result["test_command"] = "python3 -B -m unittest -v test_waiting"
        else:
            self.fail(f"unexpected agent role {role!r}")
        return result

    def calls(self):
        return [json.loads(line) for line in self.call_log.read_text().splitlines()]

    def kill_after_build(self):
        process = multiprocessing.get_context("fork").Process(
            target=handoff.execute,
            args=(self.state, self.base),
            kwargs={"interrupt_after_build": True},
        )
        process.start()
        try:
            process.join(timeout=15)
            self.assertEqual(process.exitcode, -signal.SIGKILL)
        finally:
            if process.is_alive():
                process.kill()
                process.join()
            process.close()

        self.assertEqual([call["role"] for call in self.calls()], ["build"])
        receipt = self.state / "build.1.result.json"
        self.assertEqual(json.loads(receipt.read_text())["result"], "succeeded")
        with closing(handoff.dag.connect(self.state)) as db:
            status = handoff.dag.status(db, "handoff")
        self.assertEqual(status["steps"]["build"]["state"], "running")
        self.assertEqual(status["steps"]["verify"]["state"], "pending")
        return receipt

    def assert_completed_once(self, status):
        self.assertIsNone(status["owner"])
        self.assertEqual(
            {name: (step["state"], step["attempt"]) for name, step in status["steps"].items()},
            {"build": ("succeeded", 1), "verify": ("succeeded", 1)},
        )
        self.assertEqual([call["role"] for call in self.calls()], ["build", "verify"])
        build, verify = self.calls()
        self.assertNotEqual(build["cwd"], verify["cwd"])
        self.assertEqual(build["head"], self.base)
        self.assertEqual(build["dirty"], "")
        self.assertEqual(verify["dirty"], "")
        build_receipt = json.loads((self.state / "build.1.result.json").read_text())
        verify_receipt = json.loads((self.state / "verify.1.result.json").read_text())
        self.assertEqual(verify["head"], build_receipt["commit"])
        self.assertEqual(verify_receipt["commit"], build_receipt["commit"])
        self.assertNotEqual(verify_receipt["agent"]["session"], build_receipt["agent"]["session"])
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

        self.assertEqual(handoff.execute(self.state), status)
        self.assertEqual(self.calls(), [build, verify])

    def test_existing_delivery_rejected_before_agent_launch(self):
        (self.repo / handoff.TARGET).write_text("already delivered")
        self.git(self.repo, "add", ".")
        self.git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "Already delivered")
        with self.assertRaisesRegex(ValueError, "already contains"):
            handoff.execute(self.state, self.git(self.repo, "rev-parse", "HEAD"))
        self.assertFalse(self.state.exists())
        self.assertFalse(self.call_log.exists())

    def test_clean_verifier_and_completed_resume(self):
        self.assert_completed_once(handoff.execute(self.state, self.base))

    def test_resume_after_real_kill_reuses_build(self):
        self.kill_after_build()
        self.assert_completed_once(handoff.execute(self.state))

    def assert_no_verify_after_damaged_receipt(self):
        status = handoff.execute(self.state)
        self.assertIn(status["steps"]["build"]["state"], ("waiting", "failed"))
        self.assertEqual(status["steps"]["build"]["attempt"], 1)
        self.assertEqual(status["steps"]["verify"]["attempt"], 0)
        self.assertEqual([call["role"] for call in self.calls()], ["build"])
        self.assertIsNone(status["owner"])

    def test_missing_build_receipt_blocks_verify(self):
        self.kill_after_build().unlink()
        self.assert_no_verify_after_damaged_receipt()

    def test_corrupt_build_receipt_blocks_verify(self):
        self.kill_after_build().write_text("{")
        self.assert_no_verify_after_damaged_receipt()


if __name__ == "__main__":
    unittest.main()
