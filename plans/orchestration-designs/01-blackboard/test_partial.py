import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from blackboard import Blackboard
from mock_receiver import recover
from moderator import grade
from replay import measure


class PartialHandoffTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.board = Blackboard(self.root / "state")
        self.board.create("REQ", "r1", "test")
        self.worker = self.board.worker("A")

    def snapshot(self):
        return [self.board.project(self.root, "REQ")]

    def submit(self, revision, generation, sid, content):
        return self.worker.submit("REQ", revision, generation, sid, content)

    def handoff(self, rev, gen, digest, text):
        self.worker.handoff("REQ", rev, gen, summary=text, decision=text, refs=[digest],
                            todo=text, question=text + "?")

    def test_same_revision_does_not_inherit_handoff_even_when_digest_repeats(self):
        gen = self.worker.claim("REQ", "r1", 60)
        digest = self.submit("r1", gen, "S1", b"one")
        self.handoff("r1", gen, digest, "first")
        gen = self.worker.claim("REQ", "r1", 60)
        self.submit("r1", gen, "S2", b"one")
        pending = recover(self.snapshot())
        self.assertIsNone(pending["todo"])
        self.assertIsNone(pending["question"])
        self.assertEqual(pending["handoff_status"], "awaiting_handoff")
        self.handoff("r1", gen, digest, "second")
        self.assertEqual(recover(self.snapshot())["todo"], "second")

    def test_revision_before_submission_and_before_handoff(self):
        gen = self.worker.claim("REQ", "r1", 60)
        digest = self.submit("r1", gen, "S1", b"old")
        self.handoff("r1", gen, digest, "old")
        self.board.revise("REQ", "r1", "r2")
        self.assertEqual(recover(self.snapshot()), {
            "handoff_status": "awaiting_submission", "revision": "r2", "candidate": None,
            "todo": None, "question": None, "accepted": None})
        gen = self.worker.claim("REQ", "r2", 60)
        digest = self.submit("r2", gen, "S2", b"new")
        self.assertEqual(recover(self.snapshot()), {
            "handoff_status": "awaiting_handoff", "revision": "r2", "candidate": digest,
            "todo": None, "question": None, "accepted": False})
        self.handoff("r2", gen, digest, "new")
        ready = recover(self.snapshot())
        self.assertEqual((ready["handoff_status"], ready["todo"], ready["question"]), ("ready", "new", "new?"))

    def test_legacy_handoff_requires_unambiguous_revision_and_digest(self):
        gen = self.worker.claim("REQ", "r1", 60)
        digest = self.submit("r1", gen, "S1", b"one")
        self.handoff("r1", gen, digest, "first")
        # Simulate the schema written by the previous release, then reopen it.
        with self.board.transaction() as db:
            db.execute("DROP TABLE handoff_candidate")
        self.board = Blackboard(self.root / "state")
        self.assertNotIn("submission_id", json.loads(self.snapshot()[0].read_text())["handoff"][0])
        self.assertEqual(recover(self.snapshot())["todo"], "first")
        self.worker = self.board.worker("B")
        gen = self.worker.claim("REQ", "r1", 60)
        self.submit("r1", gen, "S2", b"one")
        self.assertEqual(recover(self.snapshot())["handoff_status"], "awaiting_handoff")
        self.handoff("r1", gen, digest, "second")
        self.assertEqual(recover(self.snapshot())["todo"], "second")

    def test_both_arms_at_each_checkpoint(self):
        expected = {
            "two-candidates": [("ready", "S1"), ("awaiting_handoff", "S2"), ("ready", "S2")],
            "revised-spec": [("awaiting_submission", None), ("awaiting_handoff", "S2"), ("ready", "S2")],
        }
        for scenario, states in expected.items():
            for checkpoint, (status, submission) in zip(("before-submit", "after-submit", "after-handoff"), states):
                with self.subTest(scenario=scenario, checkpoint=checkpoint):
                    root = self.root / scenario / checkpoint
                    results = measure(root, scenario, checkpoint)
                    packet = json.loads((root / "shared/REQ-A/ticket.json").read_text())
                    self.assertEqual(packet["ticket"]["current_submission"], submission)
                    for result in results.values():
                        self.assertTrue(result["correct"], result)
                        self.assertEqual(result["response"]["handoff_status"], status)
                        if status != "ready":
                            self.assertIsNone(result["response"]["todo"])
                            self.assertIsNone(result["response"]["question"])

    def test_missing_field_is_not_an_explicit_null(self):
        result = dict(response={}, status="answered", elapsed_seconds=1, limit_seconds=600)
        grade(result, {"candidate": None})
        self.assertFalse(result["correct"])
