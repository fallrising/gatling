"""Offline checks for the CLI event evidence used to release the verification step."""

import json
from pathlib import Path
import tempfile
import unittest

from codex_worker import TEST_COMMAND, _attestation


class AgentEvidenceTest(unittest.TestCase):
    def attest(self, command, exit_code, *, extra=()):
        with tempfile.TemporaryDirectory() as folder:
            cwd = Path(folder)
            events = [{"type": "thread.started", "thread_id": "test-session"},
                      {"type": "item.completed", "item": {"type": "command_execution",
                       "command": command, "status": "completed", "exit_code": exit_code}},
                      *extra, {"type": "turn.completed"}]
            path = cwd / "events.jsonl"
            path.write_text("\n".join(map(json.dumps, events)))
            return _attestation(path, "verify", cwd)

    def test_successful_standalone_test_command(self):
        result = self.attest(f"/bin/bash -lc '{TEST_COMMAND}'", 0)
        self.assertEqual(result["test_command"], TEST_COMMAND)

    def test_false_success_rejected(self):
        for command, code in [(TEST_COMMAND, 1), (TEST_COMMAND, False),
                              ("echo " + TEST_COMMAND, 0), (TEST_COMMAND + " || true", 0)]:
            with self.subTest(command=command, code=code), self.assertRaises(RuntimeError):
                self.attest(command, code)
        with self.assertRaises(RuntimeError):
            self.attest(TEST_COMMAND, 0, extra=[{"type": "turn.failed"}])
