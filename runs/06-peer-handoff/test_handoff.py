import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from experiment import Experiment, Pending
from peer import MEMBERS, Proposal, digest, transaction
from replay import compare


def direct(msg, recipient):
    return recipient.recv(msg)


class HandoffTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.now = 0
        self.restart()
        self.proposal = Proposal("/v2/users", 1, "alpha", "beta", "users-v2.1")
        self.other = replace(self.proposal, version="users-v2.2")

    def restart(self):
        self.exp = Experiment(self.directory, clock=lambda: self.now)
        self.alpha, self.beta = (self.exp.peers[name] for name in MEMBERS)

    def send(self, seq, kind="proposal", sender="alpha", proposal=None):
        return self.exp.send(sender, seq, kind, proposal or self.proposal)

    def delivery(self, seq, sender="alpha"):
        return self.exp.deliver(sender, seq, direct)

    def seed(self):
        for seq in range(1, 7):
            self.send(seq)
            self.delivery(seq)

    def applied(self):
        with transaction(self.beta.path) as db:
            seqs = [row[0] for row in db.execute("SELECT seq FROM revisions ORDER BY rowid")]
            high = db.execute("SELECT high FROM cursor WHERE sender='alpha'").fetchone()[0]
        return seqs, high

    def test_ac1_three_deliveries_of_seven(self):
        self.seed()
        self.send(7)
        for _ in range(3):
            self.assertEqual(self.delivery(7), "applied")
            self.restart()
        self.assertEqual(self.applied(), (list(range(1, 8)), 7))

    def test_ac1_gap_duplicate_and_conflict(self):
        self.seed()
        seven = self.send(7)
        eight = self.send(8, proposal=self.other)
        self.assertEqual(self.delivery(8), "buffered")
        self.assertEqual(self.applied(), (list(range(1, 7)), 6))
        self.restart()
        conflict = type(seven).make("alpha", 8, "proposal", self.proposal)
        self.assertEqual(self.beta.recv(conflict), "quarantined")
        for _ in range(3):
            self.delivery(7)
        self.assertEqual(self.applied(), (list(range(1, 9)), 8))
        self.assertEqual(self.beta.receipt(eight), "applied")
        self.assertEqual(self.beta.receipt(conflict), "quarantined")
        self.assertEqual(self.beta.receipt(seven), "applied")
        with self.assertRaises(ValueError):
            self.send(8)
        with self.assertRaises(ValueError):
            self.beta.recv(replace(seven, seq=9, payload_digest="corrupt"))
        self.assertEqual(self.applied()[1], 8)

    def test_ac2_split_reconnect_owner_rollover(self):
        self.send(1, "vote_ack")
        self.send(1, "vote_ack", "beta", self.other)
        for peer in (self.alpha, self.beta):
            self.assertIsNone(peer.certificate(self.proposal))
        self.delivery(1)
        self.delivery(1, "beta")
        self.restart()
        with self.assertRaises(ValueError):
            self.send(2, "vote_ack", "beta")
        for p in (self.proposal, self.other):
            for peer in (self.alpha, self.beta):
                self.assertIsNone(peer.certificate(p))
            with self.assertRaises(Pending):
                self.exp.finalize("alpha", p)
        self.assertEqual(self.exp.summary()["holder"], "alpha")
        with self.assertRaises(PermissionError):
            self.exp.close_and_reopen("alpha", 1)
        self.exp.close_and_reopen("owner", 1)
        with self.assertRaises(ValueError):
            self.exp.close_and_reopen("owner", 1)
        p = replace(self.proposal, epoch=2)
        for member in MEMBERS:
            self.send(2, "vote_ack", member, p)
            self.delivery(2, member)
        with self.assertRaises(ValueError):
            self.exp.finalize("alpha", self.proposal)
        self.assertTrue(self.exp.finalize("alpha", p))
        with transaction(self.exp.register) as db:
            self.assertEqual(db.execute("SELECT status FROM epochs ORDER BY epoch").fetchall(),
                             [("closed",), ("effective",)])
        with self.assertRaises(Pending):
            self.exp.handoff(1)

    def test_ac2_durable_consensus_only_outgoing_holder_can_finalize_once(self):
        self.send(1, "vote_ack")
        self.send(1, "vote_ack", "beta")
        self.delivery(1)
        self.delivery(1, "beta")
        self.restart()
        cert = self.alpha.certificate(self.proposal)
        self.assertEqual(cert, self.beta.certificate(self.proposal))
        with self.assertRaises(PermissionError):
            self.exp.finalize("beta", self.proposal)
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(lambda _: self.exp.finalize("alpha", self.proposal), range(2)))
        self.assertCountEqual(outcomes, [True, False])
        doc = self.exp.handoff(1)
        self.restart()
        self.assertEqual(self.exp.summary()["certificate_digest"], digest(cert))
        self.assertFalse(self.exp.finalize("alpha", self.proposal))
        self.assertEqual(self.exp.summary()["holder"], "beta")
        self.exp.close_and_reopen("owner", 1)
        self.assertEqual(self.exp.handoff(1), doc)
        self.assertIn(digest(cert), doc)

    def test_general_receipt_is_not_a_vote(self):
        self.send(1)
        self.delivery(1)
        self.send(1, "vote_ack", "beta")
        self.delivery(1, "beta")
        with self.assertRaises(Pending):
            self.exp.finalize("alpha", self.proposal)
        self.assertEqual(self.exp.summary()["status"], "undecided")

    def test_response_loss_recovers_by_lookup_without_resend(self):
        def lose_response(msg, peer):
            peer.recv(msg)
            raise ConnectionError
        self.send(1)
        with self.assertRaises(ConnectionError):
            self.exp.deliver("alpha", 1, lose_response)
        self.restart()
        self.assertEqual(self.exp.summary()["awaiting"], ["alpha", 1])
        self.assertEqual(self.exp.reconcile(), "applied")
        self.assertEqual(self.exp.summary()["attempts"], 1)
        self.assertEqual(self.applied(), ([1], 1))

    def test_unknown_receipt_stops_until_confirmed(self):
        msg = self.send(1)
        with self.assertRaises(Pending):
            self.exp.deliver("alpha", 1, lambda m, r: None)
        self.restart()
        for op in (self.exp.reconcile, lambda: self.delivery(1), lambda: self.send(2)):
            with self.assertRaises(Pending):
                op()
        self.assertEqual(self.exp.summary()["attempts"], 1)
        self.beta.recv(msg)  # Delayed arrival of the outstanding attempt.
        self.assertEqual(self.exp.reconcile(), "applied")

    def test_vote_and_send_intent_rollback_together(self):
        with transaction(self.alpha.path) as db:
            db.execute("CREATE TRIGGER fail BEFORE INSERT ON outbox BEGIN SELECT RAISE(ABORT,'fault'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.send(1, "vote_ack")
        with transaction(self.alpha.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM votes").fetchone()[0], 0)
            db.execute("DROP TRIGGER fail")
        with transaction(self.exp.register) as db:
            self.assertEqual(db.execute("SELECT intents FROM topic").fetchone()[0], 0)
        self.send(1, "vote_ack", proposal=self.other)
        self.assertIsNotNone(self.alpha.outgoing(1))

    def test_receive_transaction_rolls_back_and_reconciles(self):
        self.send(1, "vote_ack")
        with transaction(self.beta.path) as db:
            db.execute("CREATE TRIGGER fail BEFORE UPDATE ON cursor BEGIN SELECT RAISE(ABORT,'fault'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.delivery(1)
        with transaction(self.beta.path) as db:
            for table in ("inbox", "cursor", "votes"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0], 0)
            db.execute("DROP TRIGGER fail")
        with self.assertRaises(Pending):
            self.exp.reconcile()
        self.beta.recv(self.alpha.outgoing(1))
        self.assertEqual(self.exp.reconcile(), "applied")

    def test_message_cap_survives_restart_and_counts_replays(self):
        self.send(1)
        for _ in range(32):
            self.delivery(1)
        self.restart()
        with self.assertRaisesRegex(Pending, "message limit"):
            self.delivery(1)
        state = self.exp.summary()
        self.assertEqual((state["attempts"], state["status"], state["holder"]), (32, "undecided", "alpha"))

    def test_partition_cannot_queue_unbounded_outbox(self):
        for seq in range(1, 17):
            for member in MEMBERS:
                self.send(seq, sender=member)
        self.restart()
        with self.assertRaisesRegex(Pending, "outbox limit"):
            self.send(17)
        self.assertEqual(self.send(16), self.alpha.outgoing(16))

    def test_time_cap_stops_even_matching_votes(self):
        for member in MEMBERS:
            self.send(1, "vote_ack", member)
            self.delivery(1, member)
        self.now = 30
        self.restart()
        with self.assertRaisesRegex(Pending, "deadline"):
            self.exp.finalize("alpha", self.proposal)
        self.assertEqual(self.exp.summary()["status"], "undecided")

    def test_same_fixture_both_routes(self):
        directory = self.directory / "comparison"
        report = compare(directory)
        for case in ("agreement", "split"):
            a, b = [report[r]["cases"][case] for r in ("direct", "mediated")]
            self.assertEqual(a["state"], b["state"])
            self.assertEqual([x["digest"] for x in a["arrivals"]], [x["digest"] for x in b["arrivals"]])
            for data, latency in [(a, 1), (b, 2)]:
                self.assertEqual([x["arrival_ms"]-x["sent_ms"] for x in data["arrivals"]], [latency]*4)
            self.assertEqual(a["state"]["holder"], "beta" if case == "agreement" else "alpha")
        self.assertEqual([report[r]["intermediary_forwards"] for r in ("direct", "mediated")], [0, 8])
        for route in report.values():
            self.assertEqual(route["undecided"], 1)
        docs = [(directory / r / "agreement/handoff.md").read_bytes() for r in report]
        self.assertEqual(docs[0], docs[1])
        self.assertFalse((directory / "direct/split/handoff.md").exists())
