"""One local SQLite room. Only the host holds the database and routes messages."""
from __future__ import annotations

import json
import sqlite3
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Condition


ACTORS = ("build", "review")
LIMIT = 1000


class MailboxFull(Exception):
    pass


class Stopped(Exception):
    pass


class Conflict(Exception):
    def __init__(self, actor):
        self.actor = actor
        super().__init__("same message ID has different content")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class Result:
    value: int
    reply: str | int = "ok"
    outgoing: tuple = ()


def handle(identity, value, kind, payload):
    """Fixed synthetic instructions. Identity and value come from the host."""
    if kind == "add" and type(payload) is int:
        return Result(value + payload)
    if kind in ("read", "write"):
        if payload["target"] != identity:
            return Result(value, "denied")
        if kind == "read":
            return Result(value, value)
        if type(payload["value"]) is int:
            return Result(payload["value"])
    if kind == "report":
        # A report advances the source counter and forwards one or more increments.
        outgoing = tuple((item["to"], "add", item["amount"]) for item in payload)
        if all(to in ACTORS and type(amount) is int for to, _, amount in outgoing):
            return Result(value + 1, outgoing=outgoing)
    raise ValueError("invalid instruction")


SCHEMA = """
CREATE TABLE IF NOT EXISTS room(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS state(
    actor TEXT PRIMARY KEY, last_seq INTEGER NOT NULL DEFAULT 0,
    value INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
    stopped TEXT
);
CREATE TABLE IF NOT EXISTS mail(
    actor TEXT NOT NULL, seq INTEGER NOT NULL, msg_id TEXT NOT NULL, body TEXT NOT NULL,
    reply TEXT, PRIMARY KEY(actor, seq), UNIQUE(actor, msg_id)
);
CREATE TABLE IF NOT EXISTS acceptance(
    actor TEXT NOT NULL, last_seq INTEGER NOT NULL, owner TEXT NOT NULL,
    PRIMARY KEY(actor, last_seq, owner)
);
"""


class Room:
    """One scheduling host per room file. Producers may call send concurrently."""

    def __init__(self, path, room_id, *, unload=True, clock=time.monotonic):
        self.room_id = room_id
        self.clock = clock
        self.unload = unload
        self.changed = Condition()
        self.ready = deque()
        self.resident = {}  # actor -> (committed cursor, value)
        self.idle_since = {}
        self.closing = False
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.executescript(SCHEMA)
            with self.transaction():
                stored = self.db.execute("SELECT id FROM room").fetchone()
                if stored is None:
                    self.db.execute("INSERT INTO room VALUES (?)", (room_id,))
                    self.db.executemany("INSERT INTO state(actor) VALUES (?)", [(a,) for a in ACTORS])
                elif stored["id"] != room_id:
                    raise ValueError("room identity mismatch")
            for actor in ACTORS:
                if self.pending(actor):
                    self.schedule(actor)
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def close(self):
        with self.changed:
            self.closing = True
            self.changed.notify_all()
            self.db.close()

    def schedule(self, actor):
        self.idle_since.pop(actor, None)
        if actor not in self.ready:
            self.ready.append(actor)

    def pending(self, actor):
        return self.db.execute("""
            SELECT 1 FROM state JOIN mail USING(actor)
            WHERE actor=? AND stopped IS NULL AND seq=last_seq+1
        """, (actor,)).fetchone() is not None

    def enqueue(self, actor, msg_id, body):
        row = self.db.execute("SELECT * FROM state WHERE actor=?", (actor,)).fetchone()
        if row is None:
            raise ValueError("unknown destination")
        existing = self.db.execute("SELECT seq,body FROM mail WHERE actor=? AND msg_id=?",
                                   (actor, msg_id)).fetchone()
        if existing:
            if existing["body"] != body:
                raise Conflict(actor)
            return existing["seq"]
        if row["stopped"]:
            raise Stopped(actor)
        tail = self.db.execute("SELECT MAX(seq) FROM mail WHERE actor=?", (actor,)).fetchone()[0] or 0
        if tail - row["last_seq"] >= LIMIT:
            raise MailboxFull(actor)
        self.db.execute("INSERT INTO mail(actor,seq,msg_id,body) VALUES (?,?,?,?)",
                        (actor, tail + 1, msg_id, body))
        return tail + 1

    def send(self, to, msg_id, kind, payload):
        if not isinstance(msg_id, str) or not msg_id:
            raise ValueError("expected nonempty message ID")
        with self.changed:
            self.expire()
            with self.transaction():
                try:
                    seq = self.enqueue(to, encode(["external", msg_id]), encode([kind, payload]))
                except Conflict as error:
                    self.stop_actor(error.actor, str(error))
                    seq = None
            if seq is None:
                raise Conflict(to)
            if self.pending(to):
                self.schedule(to)
                self.changed.notify()
            return seq

    def stop_actor(self, actor, reason):
        self.db.execute("UPDATE state SET stopped=? WHERE actor=?", (reason, actor))

    def accept(self, actor, last_seq, owner):
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner required")
        with self.changed, self.transaction():
            cursor = self.db.execute("SELECT last_seq FROM state WHERE actor=?", (actor,)).fetchone()
            if cursor is None or cursor[0] != last_seq:
                raise ValueError("expected current committed cursor")
            self.db.execute("INSERT OR IGNORE INTO acceptance VALUES (?,?,?)", (actor, last_seq, owner))

    def checkpoint(self, point):
        """Overridden only by process-death tests."""

    def deliver(self, actor):
        destinations = []
        with self.transaction():
            row = self.db.execute("""
                SELECT state.last_seq,mail.seq,mail.body,mail.msg_id
                FROM state JOIN mail USING(actor)
                WHERE actor=? AND stopped IS NULL AND seq=last_seq+1
            """, (actor,)).fetchone()
            if row is None:
                return False
            if actor in self.resident:
                last_seq, value = self.resident[actor]
            else:
                last_seq, value = self.db.execute(
                    "SELECT last_seq,value FROM state WHERE actor=?", (actor,)
                ).fetchone()
            if last_seq != row["last_seq"]:
                raise RuntimeError("resident cursor diverged")
            # Roll back all sends before recording a failed attempt.
            self.db.execute("SAVEPOINT attempt")
            try:
                result = handle(actor, value, *json.loads(row["body"]))
                if result.outgoing:
                    self.expire()
                updated = self.db.execute("""
                    UPDATE state SET last_seq=?,value=?,failures=0 WHERE actor=? AND last_seq=?
                """, (row["seq"], result.value, actor, last_seq))
                if updated.rowcount != 1:
                    raise RuntimeError("stale cursor")
                for i, (to, kind, payload) in enumerate(result.outgoing):
                    msg_id = encode([self.room_id, actor, row["msg_id"], i])
                    self.enqueue(to, msg_id, encode([kind, payload]))
                    destinations.append(to)
                self.db.execute("UPDATE mail SET reply=? WHERE actor=? AND seq=?",
                                (encode(result.reply), actor, row["seq"]))
            except (ValueError, KeyError, TypeError, OverflowError, MailboxFull, Stopped, Conflict) as error:
                self.db.execute("ROLLBACK TO attempt")
                if isinstance(error, Conflict):
                    self.stop_actor(error.actor, str(error))
                    self.stop_actor(actor, str(error))
                self.db.execute("""
                    UPDATE state SET failures=failures+1,
                    stopped=COALESCE(stopped, CASE WHEN failures+1>=3 THEN 'three failures' END)
                    WHERE actor=?
                """, (actor,))
                return False
            self.checkpoint("before_commit")
        self.checkpoint("after_commit")
        self.resident[actor] = (row["seq"], result.value)
        for to in destinations:
            if self.pending(to):
                self.schedule(to)
        return True

    def expire(self):
        for actor, start in list(self.idle_since.items()):
            if self.clock() - start >= 1:
                if self.pending(actor):
                    self.schedule(actor)
                else:
                    self.resident.pop(actor, None)
                    del self.idle_since[actor]

    def turn(self):
        """Run one bounded turn. A single scheduler calls turn or serve."""
        with self.changed:
            if self.closing:
                return False
            self.expire()
            if not self.ready:
                return False
            actor = self.ready.popleft()
            deadline = self.clock() + 2
        for _ in range(100):
            with self.changed:
                if self.closing:
                    return False
                if self.clock() >= deadline or not self.deliver(actor):
                    break
        with self.changed:
            if self.closing:
                return False
            # Arrivals during this turn may already have queued this actor.
            # Yield behind every other actor that became ready during the turn.
            if actor in self.ready:
                self.ready.remove(actor)
            if self.pending(actor):
                self.schedule(actor)
            elif self.unload and actor in self.resident:
                self.idle_since[actor] = self.clock()
        return True

    def serve(self):
        while True:
            if self.turn():
                continue
            with self.changed:
                if self.closing:
                    return
                if not self.ready:
                    timeout = None
                    if self.idle_since:
                        timeout = max(0, min(self.idle_since.values()) + 1 - self.clock())
                    self.changed.wait(timeout)

    def drain(self):
        while self.turn():
            pass
