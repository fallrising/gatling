import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from moderator import grade_trial
from replay import measure


class HistoricalHandoffTest(unittest.TestCase):
    def check_scenario(self, scenario, revisions, accepted_id):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            reports = measure(root, scenario)
            shared_dir = root / "shared" / "REQ-A"
            shared = json.loads((shared_dir / "ticket.json").read_text())
            baseline = {}
            for record in (root / "baseline").glob("*.json"):
                baseline.update(json.loads(record.read_text()))
            self.assertEqual(shared, baseline)
            self.assertEqual([s["rev"] for s in shared["submission"]], revisions)
            self.assertEqual([h["rev"] for h in shared["handoff"]], revisions)
            self.assertEqual([s["id"] for s in shared["submission"]], ["S1", "S2"])
            self.assertEqual(shared["ticket"]["current_submission"], "S2")
            self.assertEqual([a["submission"] for a in shared["acceptance"]], [accepted_id])
            digests = {s["digest"] for s in shared["submission"]}
            self.assertEqual(len(digests), 2)
            for packet in (root / "baseline", shared_dir):
                self.assertEqual({p.name for p in (packet / "artifacts").iterdir()}, digests)
                for digest in digests:
                    content = (packet / "artifacts" / digest).read_bytes()
                    self.assertEqual(hashlib.sha256(content).hexdigest(), digest)
            current = json.loads((root / "answer.json").read_text())
            old = json.loads((root / "history.json").read_text())["previous"][0]
            self.assertEqual(current["revision"], revisions[-1])
            self.assertIs(current["accepted"], accepted_id == "S2")
            for field in ("candidate", "todo", "question", "accepted"):
                self.assertNotEqual(old[field], current[field])
            for result in reports.values():
                self.assertTrue(result["correct"], result)
                self.assertEqual(result["response"], current)
                self.assertEqual(result["stale_fields"], [])
                self.assertEqual(result["clarification_count"], 1)

            # Feed the exact previous answer to the same grader as both receivers.
            wrong = dict(reports["shared"], response=old)
            grade_trial(root, {"old": wrong})
            self.assertFalse(wrong["correct"])
            self.assertCountEqual(wrong["stale_fields"], [k for k in current if old[k] != current[k]])

            mixed = dict(reports["baseline"], response=dict(current, todo=old["todo"], question="unrelated"))
            grade_trial(root, {"mixed": mixed})
            self.assertEqual(mixed["stale_fields"], ["todo"])
            self.assertFalse(mixed["fields_correct"]["question"])

    def test_two_candidates_same_revision_current_is_accepted(self):
        self.check_scenario("two-candidates", ["r2", "r2"], "S2")

    def test_old_accepted_revision_and_new_unaccepted_handoff(self):
        self.check_scenario("revised-spec", ["r2", "r3"], "S1")
