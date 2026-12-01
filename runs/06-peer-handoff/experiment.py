"""Offline run controller and single holder register for one contract topic."""
import json
import time
from contextlib import contextmanager
from pathlib import Path

from peer import MEMBERS, Peer, digest, encode, transaction


class Pending(Exception):
    """The owner can inspect summary() and reconcile an uncertain delivery."""


class DeadlineReached(Pending):
    """This topic has exhausted its time budget."""


class Experiment:
    def __init__(self, directory, topic="/v2/users", clock=time.time):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.topic = topic
        self.peers = {name: Peer(directory, name) for name in MEMBERS}
        self.register = directory / "register.sqlite"
        with transaction(self.register) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS topic(id PRIMARY KEY, holder, epoch INTEGER,
                    started REAL, attempts INTEGER, intents INTEGER, waiting_sender, waiting_seq INTEGER);
                CREATE TABLE IF NOT EXISTS expired_topics(topic PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS epochs(topic, epoch INTEGER, members, previous,
                    status, certificate, PRIMARY KEY(topic,epoch));
            """)
        with transaction(self.register) as db:
            db.execute("INSERT OR IGNORE INTO topic VALUES(?,?,1,?,0,0,NULL,NULL)", (topic, "alpha", clock()))
            db.execute("INSERT OR IGNORE INTO epochs VALUES(?,1,?,?,'open',NULL)",
                       (topic, encode(MEMBERS), "alpha"))

    def _expired(self, db):
        started, recorded = db.execute(
            "SELECT t.started, e.topic IS NOT NULL FROM topic t "
            "LEFT JOIN expired_topics e ON e.topic=t.id WHERE t.id=?",
            (self.topic,)).fetchone()
        return recorded or self.clock() - started >= 30

    def _record_deadline(self, db):
        db.execute("INSERT OR IGNORE INTO expired_topics VALUES(?)", (self.topic,))

    @contextmanager
    def _operation(self):
        # Keep the stop decision even if the operation that discovered it rolls back.
        with transaction(self.register) as db:
            db.execute("SAVEPOINT work")
            try:
                yield db
            except DeadlineReached:
                db.execute("ROLLBACK TO work")
                self._record_deadline(db)
            else:
                return
        raise DeadlineReached("deadline")

    def _check_deadline(self, db):
        if self._expired(db):
            raise DeadlineReached("deadline")

    def _state(self, db):
        holder, epoch, attempts, sender, seq = db.execute(
            "SELECT holder,epoch,attempts,waiting_sender,waiting_seq FROM topic WHERE id=?",
            (self.topic,)).fetchone()
        reason = None
        if attempts >= 32:
            reason = "message limit"
        elif sender is not None:
            reason = "awaiting receipt"
        return dict(holder=holder, epoch=epoch, attempts=attempts, reason=reason,
                    awaiting=[sender, seq] if sender is not None else None)

    def summary(self):
        with transaction(self.register) as db:
            state = self._state(db)
            if self._expired(db):
                self._record_deadline(db)
                state["reason"] = "deadline"
            status, cert = db.execute("SELECT status,certificate FROM epochs WHERE topic=? AND epoch=?",
                                      (self.topic, state["epoch"])).fetchone()
            votes = {}
            for name, peer in self.peers.items():
                with transaction(peer.path) as local:
                    vote = local.execute("SELECT proposal FROM votes WHERE topic=? AND epoch=? AND sender=?",
                                         (self.topic, state["epoch"], name)).fetchone()
                    votes[name] = vote[0] if vote else None
        if status == "effective":
            state["reason"] = "awaiting receipt" if state["awaiting"] else None
        elif not state["reason"] and None not in votes.values() and len(set(votes.values())) > 1:
            state["reason"] = "split votes"
        return dict(state, votes=votes, status=status if status == "effective" else "undecided",
                    certificate_digest=digest(json.loads(cert)) if cert else None)

    def _require_available(self, db):
        self._check_deadline(db)
        state = self._state(db)
        if state["reason"]:
            raise Pending(state["reason"])
        return state

    def _require_open(self, db, proposal):
        state = self._require_available(db)
        if (proposal.topic, proposal.epoch, proposal.previous) != (self.topic, state["epoch"], state["holder"]):
            raise ValueError("proposal does not match the current epoch and holder")
        members, status = db.execute("SELECT members,status FROM epochs WHERE topic=? AND epoch=?",
                                     (self.topic, proposal.epoch)).fetchone()
        if status != "open":
            raise ValueError("epoch has ended")
        return json.loads(members)

    def send(self, sender, seq, kind, proposal):
        with self._operation() as db:
            members = self._require_open(db, proposal)
            if sender not in members:
                raise ValueError("not an epoch member")
            # SQLite's rollback journal commits the budget, vote and outbox together.
            # Only the sender database is attached, even while the other peer is offline.
            peer = self.peers[sender]
            db.execute("ATTACH DATABASE ? AS peer", (str(peer.path),))
            if not db.execute("SELECT 1 FROM peer.outbox WHERE seq=?", (seq,)).fetchone():
                reserved = db.execute("UPDATE topic SET intents=intents+1 WHERE id=? AND intents<32",
                                      (self.topic,)).rowcount
                if not reserved:
                    raise Pending("outbox limit")
            msg = peer.store_outgoing(db, seq, kind, proposal)
            self._check_deadline(db)
            return msg

    def _recipient(self, sender):
        return self.peers["beta" if sender == "alpha" else "alpha"]

    def deliver(self, sender, seq, transport):
        """transport(message, recipient) can forward, drop or lose the response."""
        msg = self.peers[sender].outgoing(seq)
        if msg is None or msg.topic != self.topic:
            raise ValueError("missing outgoing message for this topic")
        with self._operation() as db:
            self._require_available(db)
            db.execute("UPDATE topic SET attempts=attempts+1,waiting_sender=?,waiting_seq=? WHERE id=?",
                       (sender, seq, self.topic))
            self._check_deadline(db)
        # Persist an uncertain attempt before crossing the transport boundary.
        transport(msg, self._recipient(sender))
        return self._confirm(sender, seq)

    def reconcile(self):
        with transaction(self.register) as db:
            waiting = self._state(db)["awaiting"]
            if not waiting:
                return None
        return self._confirm(*waiting)

    def _confirm(self, sender, seq):
        with transaction(self.register) as db:
            msg = self.peers[sender].outgoing(seq)
            result = self._recipient(sender).receipt(msg)
            if result is None:
                raise Pending("awaiting receipt")
            db.execute("UPDATE topic SET waiting_sender=NULL,waiting_seq=NULL "
                       "WHERE id=? AND waiting_sender=? AND waiting_seq=?", (self.topic, sender, seq))
            return result

    def close_and_reopen(self, actor, expected_epoch):
        if actor != "owner":
            raise PermissionError("only the owner can close an epoch")
        with self._operation() as db:
            state = self._require_available(db)
            if state["epoch"] != expected_epoch:
                raise ValueError("stale epoch")
            db.execute("UPDATE epochs SET status='closed' WHERE topic=? AND epoch=? AND status='open'",
                       (self.topic, expected_epoch))
            db.execute("INSERT INTO epochs VALUES(?,?,?,?,'open',NULL)",
                       (self.topic, expected_epoch+1, encode(MEMBERS), state["holder"]))
            db.execute("UPDATE topic SET epoch=epoch+1 WHERE id=?", (self.topic,))
            self._check_deadline(db)

    def finalize(self, actor, proposal):
        """Return True only for the winning conditional register update."""
        if actor != proposal.previous or proposal.topic != self.topic:
            raise PermissionError("only the outgoing holder can activate this topic")
        with self._operation() as db:
            row = db.execute("SELECT certificate FROM epochs WHERE topic=? AND epoch=?",
                             (self.topic, proposal.epoch)).fetchone()
            if row and row[0] and json.loads(row[0])["proposal_digest"] == proposal.key:
                return False
            members = self._require_open(db, proposal)
            cert = self.peers[actor].certificate(proposal)
            if cert is None or [ack["sender"] for ack in cert["acks"]] != members:
                raise Pending("missing matching votes")
            changed = db.execute("UPDATE topic SET holder=? WHERE id=? AND epoch=? AND holder=?",
                                 (proposal.successor, self.topic, proposal.epoch, actor)).rowcount
            if changed != 1:
                raise ValueError("holder changed")
            db.execute("UPDATE epochs SET status='effective',certificate=? WHERE topic=? AND epoch=?",
                       (encode(cert), self.topic, proposal.epoch))
            self._check_deadline(db)
            return True

    def handoff(self, epoch):
        """Both peers read the same finalized record, including after owner rollover."""
        with transaction(self.register) as db:
            row = db.execute("SELECT certificate FROM epochs WHERE topic=? AND epoch=?",
                             (self.topic, epoch)).fetchone()
        if not row or not row[0]:
            raise Pending("no effective certificate")
        cert = json.loads(row[0])
        p = cert["proposal"]
        lines = [f"# Handoff for {p['topic']}", "", f"Epoch {epoch} · {p['previous']} → {p['successor']}",
                 "", f"Work version: {p['version']}", f"Effective condition: {p['condition']}",
                 f"Proposal SHA-256: {cert['proposal_digest']}", f"Certificate SHA-256: {digest(cert)}",
                 "", "## Durable votes", ""]
        for ack in cert["acks"]:
            lines.append(f"- {ack['sender']} (seq {ack['seq']}) · receipt SHA-256 {digest(ack)}")
        return "\n".join(lines) + "\n"
