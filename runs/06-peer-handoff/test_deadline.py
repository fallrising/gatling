"""Deadline regressions outside the fixed route comparison."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiment import Experiment, Pending
from peer import MEMBERS, Proposal


class DeadlineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.now = 0
        self.exp = self.open()
        self.proposal = Proposal(self.exp.topic, 1, "alpha", "beta", "users-v2.1")
        for sender in MEMBERS:
            self.exp.send(sender, 1, "vote_ack", self.proposal)
            self.exp.deliver(sender, 1, lambda msg, recipient: recipient.recv(msg))

    def open(self):
        return Experiment(self.directory, clock=lambda: self.now)

    def test_deadline_crossed_while_reading_durable_votes(self):
        holder = self.exp.peers["alpha"]
        read = holder.certificate

        def delayed_read(proposal):
            cert = read(proposal)
            self.now = 30
            return cert

        self.now = 29
        with patch.object(holder, "certificate", delayed_read):
            with self.assertRaisesRegex(Pending, "deadline"):
                self.exp.finalize("alpha", self.proposal)
        state = self.open().summary()
        self.assertEqual((state["holder"], state["status"], state["certificate_digest"]),
                         ("alpha", "undecided", None))
        with self.assertRaises(Pending):
            self.exp.handoff(1)

    def test_rejected_operation_latches_deadline_across_restart_and_clock_rollback(self):
        self.now = 30
        with self.assertRaisesRegex(Pending, "deadline"):
            self.exp.finalize("alpha", self.proposal)
        self.now = 28
        recovered = self.open()
        with self.assertRaisesRegex(Pending, "deadline"):
            recovered.finalize("alpha", self.proposal)
        self.assertEqual(recovered.summary()["holder"], "alpha")

    def test_observed_timeout_summary_survives_clock_rollback(self):
        self.now = 30
        self.assertEqual(self.exp.summary()["reason"], "deadline")
        self.now = 25
        recovered = self.open()
        with self.assertRaisesRegex(Pending, "deadline"):
            recovered.close_and_reopen("owner", 1)
        self.assertEqual(recovered.summary()["reason"], "deadline")

    def test_sender_vote_and_intent_roll_back_if_preparation_crosses_deadline(self):
        self.exp.close_and_reopen("owner", 1)
        p = Proposal(self.exp.topic, 2, "alpha", "beta", "users-v2.2")
        peer = self.exp.peers["alpha"]
        store = peer.store_outgoing

        def delayed_store(db, seq, kind, proposal):
            message = store(db, seq, kind, proposal)
            self.now = 30
            return message

        self.now = 29
        with patch.object(peer, "store_outgoing", delayed_store):
            with self.assertRaisesRegex(Pending, "deadline"):
                self.exp.send("alpha", 2, "vote_ack", p)
        self.now = 28
        recovered = self.open()
        self.assertIsNone(recovered.peers["alpha"].outgoing(2))
        state = recovered.summary()
        self.assertIsNone(state["votes"]["alpha"])
        self.assertEqual(state["reason"], "deadline")

    def test_pre_deadline_handoff_remains_effective_when_read_after_deadline(self):
        self.now = 29
        self.assertTrue(self.exp.finalize("alpha", self.proposal))
        original = self.exp.summary()
        self.now = 31
        recovered = self.open()
        self.assertFalse(recovered.finalize("alpha", self.proposal))
        self.assertEqual(recovered.summary(), original)
        self.assertIn(original["certificate_digest"], recovered.handoff(1))
