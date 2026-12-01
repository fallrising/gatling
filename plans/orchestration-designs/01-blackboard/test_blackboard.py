import hashlib
import json
import subprocess
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from blackboard import Blackboard, Refused
from replay import prepare, recover


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "board.sqlite"
        self.now = 10
        self.board = Blackboard(self.path, lambda: self.now)
        self.board.create("REQ", "r1", "cross-repo change")
        self.a = self.board.worker("A")
        self.b = self.board.worker("B")
        self.review = self.board.reviewer("owner")
        self.args = ("REQ", "r1")
        self.handoff = dict(summary="pinned", decision="use v2", refs=[], todo="test",
                            question="release?", effect=("review", "REQ"))

    def snapshot(self):
        return json.loads(self.board.project(self.root, "REQ").read_text())

    def test_ac1_synchronized_claim(self):
        gate = threading.Barrier(2)
        def compete(worker):
            gate.wait(timeout=5)
            try:
                return worker.claim(*self.args, 5)
            except Refused as exc:
                return str(exc)
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(compete, [self.a, self.b]))
        self.assertCountEqual(result, [1, "busy"])
        ticket = self.snapshot()["ticket"]
        self.assertEqual(ticket["holder"], ["A", "B"][result.index(1)])
        self.assertEqual(ticket["generation"], 1)

    def test_ac2_rejected_writes_preserve_every_record(self):
        old = self.a.claim(*self.args, 5)
        self.now += 5
        with self.assertRaisesRegex(Refused, "expired"):
            self.a.submit(*self.args, old, "S", b"v1")
        current = self.b.claim(*self.args, 5)
        before = self.snapshot()
        for worker, generation in [(self.a, old), (self.a, current + 1),
                                   (self.a, current), (self.b, current + 1)]:
            for write in [lambda: worker.append(*self.args, generation, "x"),
                          lambda: worker.submit(*self.args, generation, "S", b"stale"),
                          lambda: worker.handoff(*self.args, generation, **self.handoff)]:
                with self.assertRaisesRegex(Refused, "fenced"):
                    write()
        self.assertEqual(self.snapshot(), before)

    def test_ac3_cold_reader_and_baseline_parity(self):
        arms = prepare(self.root / "trial")
        expected = json.loads((self.root / "trial/answer.json").read_text())
        baseline = {}
        for path in arms["baseline"]:
            baseline.update(json.loads(path.read_text()))
        shared = json.loads(arms["shared"][0].read_text())
        self.assertEqual(baseline, shared)
        self.assertEqual(arms["shared"][0].stat().st_mode & 0o222, 0)
        self.assertIsNone(shared["ticket"]["holder"])
        self.assertEqual(shared["acceptance"], [])
        self.assertEqual(shared["handoff"][0]["refs"], [expected["candidate"]])
        manifest = arms["shared"][0].parent / "artifacts" / expected["candidate"]
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(), expected["candidate"])
        self.assertEqual(manifest.stat().st_mode & 0o222, 0)
        for paths in arms.values():
            self.assertEqual(recover(paths), expected)

    def test_submission_replay_and_independent_acceptance(self):
        gen = self.a.claim(*self.args, 5)
        first = self.a.submit(*self.args, gen, "S", b"one")
        second = self.a.submit(*self.args, gen, "T", b"two")
        before = self.snapshot()
        self.assertEqual(self.a.submit(*self.args, gen, "S", b"one"), first)
        with self.assertRaisesRegex(Refused, "submission_conflict"):
            self.a.submit(*self.args, gen, "S", b"two")
        for sid, digest in [("S", first), ("T", first)]:
            with self.assertRaisesRegex(Refused, "stale_candidate"):
                self.review.accept(*self.args, sid, digest)
        with self.assertRaisesRegex(Refused, "self_review"):
            self.board.reviewer("A").accept(*self.args, "T", second)
        self.assertEqual(self.snapshot(), before)
        self.review.accept(*self.args, "T", second)
        self.review.accept(*self.args, "T", second)
        self.assertEqual(len(self.snapshot()["acceptance"]), 1)
        with self.assertRaisesRegex(Refused, "closed"):
            self.b.claim(*self.args, 5)

    def test_revision_invalidates_candidate_and_lease(self):
        gen = self.a.claim(*self.args, 5)
        digest = self.a.submit(*self.args, gen, "S", b"one")
        self.board.revise(*self.args, "r2")
        with self.assertRaisesRegex(Refused, "wrong_revision"):
            self.a.append(*self.args, gen, "late")
        with self.assertRaisesRegex(Refused, "wrong_revision"):
            self.review.accept(*self.args, "S", digest)
        with self.assertRaisesRegex(Refused, "stale_candidate"):
            self.review.accept("REQ", "r2", "S", digest)
        with self.assertRaisesRegex(Refused, "revision_reused"):
            self.board.revise("REQ", "r2", "r1")
        new_gen = self.b.claim("REQ", "r2", 5)
        with self.assertRaisesRegex(Refused, "submission_conflict"):
            self.b.submit("REQ", "r2", new_gen, "S", b"one")

    def test_handoff_rollback_on_invalid_reference(self):
        gen = self.a.claim(*self.args, 5)
        before = self.snapshot()
        with self.assertRaisesRegex(Refused, "unknown_artifact"):
            self.a.handoff(*self.args, gen, **dict(self.handoff, refs=["bad"]))
        self.assertEqual(self.snapshot(), before)

    def test_process_exit_mid_handoff_rolls_back(self):
        self.a.claim(*self.args, 5)
        before = self.snapshot()
        code = """
import os, sys
from blackboard import Blackboard
b = Blackboard(sys.argv[1], lambda: 10)
original = b.transaction
from contextlib import contextmanager
@contextmanager
def interrupted():
    with original() as db:
        db.set_trace_callback(lambda sql: os._exit(23) if sql.startswith('UPDATE ticket') else None)
        yield db
b.transaction = interrupted
b.worker('A').handoff('REQ', 'r1', 1, summary='x', decision='y', refs=[], todo='z',
                      question='?', effect=('review', 'x'))
"""
        result = subprocess.run([sys.executable, "-B", "-c", code, self.path], cwd=Path(__file__).parent)
        self.assertEqual(result.returncode, 23)
        self.assertEqual(self.snapshot(), before)

    def test_lost_effect_reply_never_resends(self):
        class Substitute:
            calls = 0
            known = False
            def apply(self, key, payload):
                self.calls += 1
                raise TimeoutError("reply lost")
            def lookup(self, key):
                return self.known
        gen = self.a.claim(*self.args, 5)
        self.a.handoff(*self.args, gen, **self.handoff)
        sub = Substitute()
        with self.assertRaises(TimeoutError):
            self.board.dispatch(*self.args, "review", sub)
        self.assertEqual(self.snapshot()["outbox"][0]["state"], "pending_confirmation")
        self.assertEqual(self.board.dispatch(*self.args, "review", sub), "pending_confirmation")
        sub.known = True
        self.assertEqual(self.board.dispatch(*self.args, "review", sub), "done")
        self.assertEqual(self.board.dispatch(*self.args, "review", sub), "done")
        self.assertEqual(sub.calls, 1)


if __name__ == "__main__":
    unittest.main()
