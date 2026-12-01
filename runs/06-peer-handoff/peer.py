"""Two trusted local peers. A positive vote and an ordinary delivery receipt are distinct."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass

MEMBERS = ("alpha", "beta")
CONDITION = "both epoch members durably acknowledge this version"


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


@contextmanager
def transaction(path):
    db = sqlite3.connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()  # Rolls back an interrupted transaction.


@dataclass(frozen=True)
class Proposal:
    topic: str
    epoch: int
    previous: str
    successor: str
    version: str
    condition: str = CONDITION

    def __post_init__(self):
        if (not isinstance(self.topic, str) or not self.topic or not isinstance(self.version, str)
                or not self.version or type(self.epoch) is not int or self.epoch < 1
                or {self.previous, self.successor} != set(MEMBERS) or self.condition != CONDITION):
            raise ValueError("invalid proposal or unsupported activation condition")

    @property
    def key(self):
        return digest(asdict(self))


@dataclass(frozen=True)
class Message:
    topic: str
    epoch: int
    sender: str
    seq: int
    proposal_digest: str
    type: str
    payload_digest: str
    payload: dict

    @classmethod
    def make(cls, sender, seq, kind, proposal):
        payload = asdict(proposal)
        return cls(proposal.topic, proposal.epoch, sender, seq, proposal.key, kind,
                   digest(payload), payload)

    def validate(self):
        proposal = Proposal(**self.payload)
        if (self.sender not in MEMBERS or type(self.seq) is not int or self.seq < 1
                or type(self.epoch) is not int or self.type not in ("proposal", "vote_ack")
                or self != Message.make(self.sender, self.seq, self.type, proposal)):
            raise ValueError("invalid envelope")


class Peer:
    def __init__(self, directory, name):
        if name not in MEMBERS:
            raise ValueError("unknown member")
        self.name = name
        self.path = directory / (name + ".sqlite")
        with transaction(self.path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS outbox(seq INTEGER PRIMARY KEY, topic NOT NULL, wire TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS inbox(sender, seq INTEGER, wire TEXT NOT NULL,
                    result TEXT NOT NULL, PRIMARY KEY(sender,seq));
                CREATE TABLE IF NOT EXISTS cursor(sender PRIMARY KEY, high INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS revisions(sender, seq INTEGER, topic, epoch INTEGER,
                    version, proposal_digest);
                CREATE TABLE IF NOT EXISTS votes(topic, epoch INTEGER, sender, proposal, receipt,
                    PRIMARY KEY(topic,epoch,sender));
                CREATE TABLE IF NOT EXISTS quarantine(sender, seq INTEGER, wire, reason,
                    PRIMARY KEY(sender,seq,wire));
            """)

    @staticmethod
    def _vote(db, msg):
        key = (msg.topic, msg.epoch, msg.sender)
        old = db.execute("SELECT proposal FROM votes WHERE topic=? AND epoch=? AND sender=?", key).fetchone()
        if old:
            return old[0] == msg.proposal_digest
        db.execute("INSERT INTO votes VALUES(?,?,?,?,?)",
                   (*key, msg.proposal_digest, encode(asdict(msg))))
        return True

    def send(self, seq, kind, proposal):
        with transaction(self.path) as db:
            return self.store_outgoing(db, seq, kind, proposal)

    def store_outgoing(self, db, seq, kind, proposal):
        """Use the peer DB in its own transaction or attached to the run budget."""
        msg = Message.make(self.name, seq, kind, proposal)
        msg.validate()
        wire = encode(asdict(msg))
        old = db.execute("SELECT wire FROM outbox WHERE seq=?", (seq,)).fetchone()
        if old and old[0] != wire:
            raise ValueError("outbox key already used")
        if kind == "vote_ack":
            if not self._vote(db, msg):
                raise ValueError("already voted for another proposal in this epoch")
            # A retried vote must use its original receipt and outbox key.
            receipt, = db.execute("SELECT receipt FROM votes WHERE topic=? AND epoch=? AND sender=?",
                                  (proposal.topic, proposal.epoch, self.name)).fetchone()
            if receipt != wire:
                raise ValueError("use the original vote sequence")
        db.execute("INSERT OR IGNORE INTO outbox VALUES(?,?,?)", (seq, msg.topic, wire))
        return msg

    def outgoing(self, seq):
        with transaction(self.path) as db:
            row = db.execute("SELECT wire FROM outbox WHERE seq=?", (seq,)).fetchone()
        return Message(**json.loads(row[0])) if row else None

    def recv(self, msg):
        if msg.sender not in MEMBERS or msg.sender == self.name:
            raise ValueError("unexpected sender")
        wire = encode(asdict(msg))
        with transaction(self.path) as db:
            old = db.execute("SELECT wire,result FROM inbox WHERE sender=? AND seq=?",
                             (msg.sender, msg.seq)).fetchone()
            if old:
                if old[0] == wire:
                    return old[1]
                db.execute("INSERT OR IGNORE INTO quarantine VALUES(?,?,?,?)",
                           (msg.sender, msg.seq, wire, "conflicting key"))
                return "quarantined"
            msg.validate()
            db.execute("INSERT INTO inbox VALUES(?,?,?,'buffered')", (msg.sender, msg.seq, wire))
            db.execute("INSERT OR IGNORE INTO cursor VALUES(?,0)", (msg.sender,))
            high, = db.execute("SELECT high FROM cursor WHERE sender=?", (msg.sender,)).fetchone()
            while True:
                row = db.execute("SELECT wire FROM inbox WHERE sender=? AND seq=?", (msg.sender, high+1)).fetchone()
                if not row:
                    break
                high += 1
                item = Message(**json.loads(row[0]))
                result = "applied"
                if item.type == "vote_ack" and not self._vote(db, item):
                    result = "quarantined"
                    db.execute("INSERT OR IGNORE INTO quarantine VALUES(?,?,?,?)",
                               (item.sender, high, row[0], "conflicting vote"))
                if item.type == "proposal":
                    db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?)",
                               (item.sender, high, item.topic, item.epoch,
                                item.payload["version"], item.proposal_digest))
                db.execute("UPDATE inbox SET result=? WHERE sender=? AND seq=?", (result, msg.sender, high))
            db.execute("UPDATE cursor SET high=? WHERE sender=?", (high, msg.sender))
            return db.execute("SELECT result FROM inbox WHERE sender=? AND seq=?", (msg.sender, msg.seq)).fetchone()[0]

    def receipt(self, msg):
        """Read-only reconciliation by stable key and original contents."""
        wire = encode(asdict(msg))
        with transaction(self.path) as db:
            key = (msg.sender, msg.seq, wire)
            if db.execute("SELECT 1 FROM quarantine WHERE sender=? AND seq=? AND wire=?", key).fetchone():
                return "quarantined"
            row = db.execute("SELECT result FROM inbox WHERE sender=? AND seq=? AND wire=?", key).fetchone()
        return row[0] if row else None

    def certificate(self, proposal):
        with transaction(self.path) as db:
            rows = db.execute("SELECT sender,receipt FROM votes WHERE topic=? AND epoch=? AND proposal=? "
                              "ORDER BY sender", (proposal.topic, proposal.epoch, proposal.key)).fetchall()
        if [name for name, _ in rows] == list(MEMBERS):
            return {"proposal": asdict(proposal), "proposal_digest": proposal.key,
                    "acks": [json.loads(receipt) for _, receipt in rows]}
        return None
