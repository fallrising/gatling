"""Public CLI contract for the development agent's single-file change."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


def run_cli(steps):
    status = json.dumps({"steps": steps, "owner": None})
    return subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("waiting.py"))],
                          input=status, capture_output=True, text=True, timeout=5)


class WaitingReportTest(unittest.TestCase):
    def test_only_waiting_sorted_with_attempt(self):
        def step(state, attempt):
            return dict(state=state, attempt=attempt, detail=None)
        result = run_cli({"Z": step("waiting", 2), "D": step("skipped", 0),
                          "A": step("waiting", 1), "B": step("running", 1)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [{"nodeId": "A", "attempt": 1},
                                                    {"nodeId": "Z", "attempt": 2}])

    def test_no_waits(self):
        result = run_cli({"done": {"state": "succeeded", "attempt": 1}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [])


if __name__ == "__main__":
    unittest.main()
