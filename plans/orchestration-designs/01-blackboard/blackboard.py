"""Local coordination service. Only the trusted experiment driver opens the database."""
import hashlib
import json
import math
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile


class Refused(ValueError):
    """The exception text is a stable refusal code."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS ticket (
    id TEXT PRIMARY KEY, spec_rev TEXT NOT NULL, goal TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open', holder TEXT, generation INTEGER NOT NULL DEFAULT 0,
    lease_until REAL, current_submission TEXT
);
CREATE TABLE IF NOT EXISTS revision (ticket TEXT REFERENCES ticket, rev TEXT, PRIMARY KEY (ticket, rev));
CREATE TABLE IF NOT EXISTS decision (
    ticket TEXT REFERENCES ticket, rev TEXT, generation INTEGER, author TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS artifact (
    ticket TEXT REFERENCES ticket, rev TEXT, author TEXT, digest TEXT, content BLOB NOT NULL,
    PRIMARY KEY (ticket, rev, author, digest)
);
CREATE TABLE IF NOT EXISTS submission (
    id TEXT PRIMARY KEY, ticket TEXT REFERENCES ticket, rev TEXT, author TEXT, digest TEXT,
    FOREIGN KEY (ticket, rev, author, digest) REFERENCES artifact
);
CREATE TABLE IF NOT EXISTS handoff (
    ticket TEXT REFERENCES ticket, rev TEXT, generation INTEGER, author TEXT,
    summary TEXT, refs TEXT, todo TEXT, question TEXT
);
CREATE TABLE IF NOT EXISTS handoff_candidate (
    ticket TEXT REFERENCES ticket, generation INTEGER, submission_id TEXT REFERENCES submission,
    PRIMARY KEY (ticket, generation)
);
CREATE TABLE IF NOT EXISTS acceptance (
    submission TEXT PRIMARY KEY REFERENCES submission, digest TEXT, reviewer TEXT
);
CREATE TABLE IF NOT EXISTS outbox (
    ticket TEXT REFERENCES ticket, rev TEXT, effect_key TEXT, payload TEXT, state TEXT,
    PRIMARY KEY (ticket, rev, effect_key)
);
"""


def _publish(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(content)
            tmp.flush()
            os.fchmod(tmp.fileno(), 0o444)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


class Blackboard:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        with self.transaction() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self, write=True):
        db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        finally:
            db.close()  # Rolls back an interrupted write.

    def create(self, ticket, rev, goal):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", ticket):
            raise Refused("bad_ticket_id")
        with self.transaction() as db:
            db.execute("INSERT INTO ticket(id,spec_rev,goal) VALUES (?,?,?)", (ticket, rev, goal))

    def revise(self, ticket, rev, new_rev):
        with self.transaction() as db:
            self.ticket(db, ticket, rev)
            if new_rev == rev or db.execute(
                "SELECT 1 FROM revision WHERE ticket=? AND rev=?", (ticket, new_rev)
            ).fetchone():
                raise Refused("revision_reused")
            db.execute("INSERT INTO revision VALUES (?,?)", (ticket, rev))
            db.execute("""UPDATE ticket SET spec_rev=?, state='open', holder=NULL,
                          lease_until=NULL, current_submission=NULL WHERE id=?""", (new_rev, ticket))

    @staticmethod
    def ticket(db, ticket, rev):
        row = db.execute("SELECT * FROM ticket WHERE id=?", (ticket,)).fetchone()
        if row is None:
            raise Refused("unknown_ticket")
        if rev != row["spec_rev"]:
            raise Refused("wrong_revision")
        return row

    def worker(self, identity):
        # The trusted local driver supplies identities once when wiring the actors.
        if not identity:
            raise Refused("missing_identity")
        return Worker(self, identity)

    def reviewer(self, identity):
        if not identity:
            raise Refused("missing_identity")
        return Reviewer(self, identity)

    @staticmethod
    def _snapshot(db, ticket):
        row = db.execute("SELECT * FROM ticket WHERE id=?", (ticket,)).fetchone()
        if row is None:
            raise Refused("unknown_ticket")
        result = {"ticket": dict(row)}
        for table in ("decision", "artifact", "submission", "handoff", "outbox"):
            columns = "rev, author, digest" if table == "artifact" else "*"
            rows = db.execute(f"SELECT {columns} FROM {table} WHERE ticket=? ORDER BY rowid", (ticket,))
            result[table] = [dict(entry) for entry in rows]
        bindings = dict(db.execute("SELECT generation, submission_id FROM handoff_candidate WHERE ticket=?",
                                   (ticket,)))
        for handoff in result["handoff"]:
            if handoff["generation"] in bindings:
                handoff["submission_id"] = bindings[handoff["generation"]]
            handoff["refs"] = json.loads(handoff["refs"])
        result["acceptance"] = [dict(entry) for entry in db.execute(
            """SELECT a.* FROM acceptance a JOIN submission s ON a.submission=s.id
               WHERE s.ticket=? ORDER BY a.rowid""", (ticket,)
        )]
        return result

    def project(self, root, ticket):
        """Refresh one read-only projection on request, serializing concurrent refreshes."""
        with self.transaction() as db:
            snapshot = self._snapshot(db, ticket)
            directory = Path(root) / ticket
            directory.mkdir(parents=True, exist_ok=True)
            artifacts = directory / "artifacts"
            artifacts.mkdir(exist_ok=True)
            for entry in db.execute("SELECT digest, content FROM artifact WHERE ticket=?", (ticket,)):
                _publish(artifacts / entry["digest"], entry["content"])
            dest = directory / "ticket.json"
            _publish(dest, (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode())
        return dest

    def dispatch(self, ticket, rev, key, substitute):
        """Reserve once before calling the local substitute. Recover by lookup only."""
        with self.transaction() as db:
            self.ticket(db, ticket, rev)
            args = (ticket, rev, key)
            row = db.execute("SELECT * FROM outbox WHERE ticket=? AND rev=? AND effect_key=?", args).fetchone()
            if row is None:
                raise Refused("unknown_effect")
            if row["state"] == "done":
                return "done"
            fresh = row["state"] == "queued"
            db.execute("UPDATE outbox SET state='pending_confirmation' WHERE ticket=? AND rev=? AND effect_key=?", args)
        confirmed = substitute.apply(args, row["payload"]) if fresh else substitute.lookup(args)
        if confirmed is True:
            with self.transaction() as db:
                db.execute("UPDATE outbox SET state='done' WHERE ticket=? AND rev=? AND effect_key=?", args)
            return "done"
        return "pending_confirmation"


class Worker:
    def __init__(self, service, identity):
        self._service = service
        self._identity = identity

    def claim(self, ticket, rev, ttl):
        if type(ttl) not in (int, float) or not math.isfinite(ttl) or ttl <= 0:
            raise Refused("bad_ttl")
        with self._service.transaction() as db:
            row = self._service.ticket(db, ticket, rev)
            now = self._service.clock()
            if row["state"] == "accepted":
                raise Refused("closed")
            if row["holder"] is not None and row["lease_until"] > now:
                raise Refused("busy")
            generation = row["generation"] + 1
            db.execute("""UPDATE ticket SET generation=?, holder=?, lease_until=?, state='working'
                          WHERE id=?""", (generation, self._identity, now + ttl, ticket))
            return generation

    @contextmanager
    def _write(self, ticket, rev, generation):
        with self._service.transaction() as db:
            row = self._service.ticket(db, ticket, rev)
            if (row["holder"] != self._identity or type(generation) is not int
                    or row["generation"] != generation):
                raise Refused("fenced")
            if row["lease_until"] <= self._service.clock():
                raise Refused("expired")
            yield db

    def append(self, ticket, rev, generation, note):
        with self._write(ticket, rev, generation) as db:
            db.execute("INSERT INTO decision VALUES (?,?,?,?,?)",
                       (ticket, rev, generation, self._identity, note))

    def submit(self, ticket, rev, generation, submission_id, content):
        digest = hashlib.sha256(content).hexdigest()
        with self._write(ticket, rev, generation) as db:
            existing = db.execute("SELECT * FROM submission WHERE id=?", (submission_id,)).fetchone()
            binding = (submission_id, ticket, rev, self._identity, digest)
            if existing is not None:
                if tuple(existing) != binding:
                    raise Refused("submission_conflict")
                return digest
            db.execute("INSERT OR IGNORE INTO artifact VALUES (?,?,?,?,?)",
                       (ticket, rev, self._identity, digest, content))
            db.execute("INSERT INTO submission VALUES (?,?,?,?,?)", binding)
            db.execute("UPDATE ticket SET current_submission=? WHERE id=?", (submission_id, ticket))
        return digest

    def handoff(self, ticket, rev, generation, *, summary, decision, refs, todo, question, effect=None):
        with self._write(ticket, rev, generation) as db:
            db.execute("INSERT INTO decision VALUES (?,?,?,?,?)",
                       (ticket, rev, generation, self._identity, decision))
            for digest in refs:
                if not db.execute("SELECT 1 FROM artifact WHERE ticket=? AND rev=? AND digest=?",
                                  (ticket, rev, digest)).fetchone():
                    raise Refused("unknown_artifact")
            db.execute("INSERT INTO handoff VALUES (?,?,?,?,?,?,?,?)",
                       (ticket, rev, generation, self._identity, summary, json.dumps(refs), todo, question))
            db.execute("""INSERT INTO handoff_candidate
                          SELECT id, generation, current_submission FROM ticket WHERE id=?""", (ticket,))
            if effect is not None:
                key, payload = effect
                args = (ticket, rev, key)
                existing = db.execute("SELECT payload FROM outbox WHERE ticket=? AND rev=? AND effect_key=?", args).fetchone()
                if existing and existing["payload"] != payload:
                    raise Refused("effect_conflict")
                db.execute("INSERT OR IGNORE INTO outbox VALUES (?,?,?,?,'queued')", (*args, payload))
            db.execute("UPDATE ticket SET state='handed_off', holder=NULL, lease_until=NULL WHERE id=?", (ticket,))


class Reviewer:
    def __init__(self, service, identity):
        self._service = service
        self._identity = identity

    def accept(self, ticket, rev, submission_id, digest):
        with self._service.transaction() as db:
            row = self._service.ticket(db, ticket, rev)
            candidate = db.execute("SELECT * FROM submission WHERE id=? AND ticket=? AND rev=?",
                                   (submission_id, ticket, rev)).fetchone()
            if (not candidate or row["current_submission"] != submission_id or candidate["digest"] != digest):
                raise Refused("stale_candidate")
            if self._identity == candidate["author"]:
                raise Refused("self_review")
            db.execute("INSERT OR IGNORE INTO acceptance VALUES (?,?,?)", (submission_id, digest, self._identity))
            db.execute("UPDATE ticket SET state='accepted', holder=NULL, lease_until=NULL WHERE id=?", (ticket,))
