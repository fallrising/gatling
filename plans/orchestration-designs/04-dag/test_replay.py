import copy
import json
from pathlib import Path
import tempfile
import unittest

import experiment


REFERENCE = Path(__file__).resolve().parents[3] / "runs" / "04-dag" / "comparison.json"


class ReplayTest(unittest.TestCase):
    maxDiff = None

    def without_resume_times(self, report, source):
        report = copy.deepcopy(report)
        for policy in ("list", "dag"):
            path = f"{policy}.cases.crash.automated_resume_ms"
            try:
                crash = report[policy]["cases"]["crash"]
                value = crash["automated_resume_ms"]
            except (KeyError, TypeError) as exc:
                self.fail(f"{source}: cannot read {path} ({exc})")
            self.assertTrue(
                type(value) is int and value >= 0,
                f"{source}: {path} must be a nonnegative integer, got {value!r}",
            )
            del crash["automated_resume_ms"]
        return report

    def test_replay_matches_checked_in_comparison(self):
        expected = json.loads(REFERENCE.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            actual = experiment.replay(Path(tmp) / "replay")

        # JSON serialization preserves type differences such as true versus 1.
        self.assertMultiLineEqual(
            json.dumps(self.without_resume_times(expected, str(REFERENCE)), indent=2, sort_keys=True),
            json.dumps(self.without_resume_times(actual, "replay"), indent=2, sort_keys=True),
            "Checked-in comparison differs from the replay report.",
        )
