"""One local CI-failure reminder per durable event. Python standard library only."""
import argparse
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager

RUN_SECONDS = 5
LOCAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS ticket(
    id TEXT PRIMARY KEY, rev INTEGER NOT NULL, checkpoint TEXT, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inbox(
    eventId TEXT PRIMARY KEY, ticketId TEXT NOT NULL REFERENCES ticket(id), consumed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS outbox(
    key TEXT PRIMARY KEY, eventId TEXT UNIQUE NOT NULL REFERENCES inbox(eventId),
    payload TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS acceptance(
    ticketId TEXT NOT NULL REFERENCES ticket(id), rev INTEGER NOT NULL, owner TEXT NOT NULL,
    PRIMARY KEY(ticketId, rev));
"""
RECEIVER_SCHEMA = """
CREATE TABLE IF NOT EXISTS effect(key TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS call(key TEXT NOT NULL, operation TEXT NOT NULL);
"""


@contextmanager
def database(path):
    conn = sqlite3.connect(path, isolation_level=None, timeout=0.25)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn, *, exclusive=False):
    conn.execute("BEGIN EXCLUSIVE" if exclusive else "BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def init(root):
    root.mkdir(exist_ok=True, parents=True)
    for name, schema in (("local", LOCAL_SCHEMA), ("receiver", RECEIVER_SCHEMA)):
        with database(root / name) as conn:
            conn.executescript(schema)


def wake(root, event, ticket):
    if any(not value or ":" in value for value in (event, ticket)):
        raise ValueError("ticket and event IDs must be nonempty and cannot contain ':'")
    with database(root / "local") as conn, transaction(conn):
        prior = conn.execute("SELECT ticketId FROM inbox WHERE eventId=?", (event,)).fetchone()
        if prior:
            if prior[0] != ticket:
                raise ValueError("event ID already belongs to another ticket")
            return "duplicate"
        conn.execute("INSERT OR IGNORE INTO ticket VALUES (?, 0, NULL, 'waiting_event')", (ticket,))
        conn.execute("INSERT INTO inbox VALUES (?, ?, 0)", (event, ticket))
    return "queued"


class Receiver:
    def __init__(self, path, fault):
        self.path = path
        self.fault = fault

    def lookup(self, key, *, after_send=False):
        with database(self.path) as conn, transaction(conn):
            conn.execute("INSERT INTO call VALUES (?, 'lookup')", (key,))
            row = conn.execute("SELECT payload FROM effect WHERE key=?", (key,)).fetchone()
        if self.fault == "lookup_down" or (after_send and self.fault == "lost_unknown"):
            raise ConnectionError("lookup unavailable")
        return row[0] if row else None

    def apply(self, key, payload):
        with database(self.path) as conn, transaction(conn):
            conn.execute("INSERT INTO call VALUES (?, 'apply')", (key,))
            conn.execute("INSERT OR IGNORE INTO effect VALUES (?, ?)", (key, payload))
            applied = conn.execute("SELECT payload FROM effect WHERE key=?", (key,)).fetchone()[0]
        if self.fault == "kill_after_apply":
            os.kill(os.getpid(), signal.SIGKILL)
        if self.fault in ("lost_unknown", "lost_reply"):
            raise ConnectionError("reply lost after commit")
        return applied


def stage(conn, event):
    row = conn.execute("""
        SELECT i.ticketId, i.consumed, t.rev, t.checkpoint, t.status, o.key, o.status AS effect_status
        FROM inbox i JOIN ticket t ON t.id=i.ticketId LEFT JOIN outbox o ON o.eventId=i.eventId
        WHERE i.eventId=?""", (event,)).fetchone()
    if not row:
        return "empty", None
    if row["consumed"]:
        return row["effect_status"], row["key"]
    if row["status"] in ("waiting_effect", "manual"):
        return "blocked", None
    ticket, rev = row["ticketId"], row["rev"]
    key = f"{ticket}:{event}:0"
    payload = json.dumps({"kind": "ci_failure_reminder", "ticket": ticket, "event": event,
                          "previous_checkpoint": row["checkpoint"]},
                         sort_keys=True)
    with transaction(conn):
        written = conn.execute("""
            UPDATE ticket SET rev=rev+1, checkpoint=?, status='waiting_effect'
            WHERE id=? AND rev=?""", (event, ticket, rev))
        if not written.rowcount:
            return "conflict", None
        conn.execute("UPDATE inbox SET consumed=1 WHERE eventId=?", (event,))
        conn.execute("INSERT INTO outbox VALUES (?, ?, ?, 'pending')", (key, event, payload))
    return "pending", key


def dispatch(conn, event, key, receiver):
    # Obtain the lock needed for local commit before making a receiver call.
    # A concurrent reader could otherwise block committing a manual hold.
    with transaction(conn, exclusive=True):
        ticket, payload, status = conn.execute("""
            SELECT i.ticketId, o.payload, o.status FROM inbox i JOIN outbox o ON o.eventId=i.eventId
            WHERE i.eventId=? AND o.key=?""", (event, key)).fetchone()
        if status != "pending":
            return status
        try:
            actual = receiver.lookup(key)
            if actual is None:
                try:
                    actual = receiver.apply(key, payload)
                except (ConnectionError, sqlite3.Error):
                    actual = receiver.lookup(key, after_send=True)
            status = "confirmed" if actual == payload else "manual"
        except (ConnectionError, sqlite3.Error):
            status = "manual"
        conn.execute("UPDATE outbox SET status=? WHERE key=?", (status, key))
        conn.execute("UPDATE ticket SET status=? WHERE id=?", (status, ticket))
    return status


def worker(root, event, fault):
    with database(root / "local") as conn:
        status, key = stage(conn, event)
        if status != "pending":
            return status
        if fault == "kill_before_send":
            os.kill(os.getpid(), signal.SIGKILL)
        return dispatch(conn, event, key, Receiver(root / "receiver", fault))


def run(root, event, fault="none"):
    """Supervise a disposable worker. A timeout or crash never triggers an inline retry."""
    deadline = time.monotonic() + RUN_SECONDS
    with subprocess.Popen([sys.executable, __file__, "_worker", "--", str(root), event, fault],
                          stdout=subprocess.PIPE, text=True) as child:
        try:
            output, _ = child.communicate(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            return "timeout"
        if child.returncode == -signal.SIGKILL:
            return "killed"
        if child.returncode:
            raise RuntimeError(f"worker exited {child.returncode}")
        return output.strip()


def accept(root, ticket, rev, owner):
    if not owner.strip():
        raise ValueError("owner required")
    with database(root / "local") as conn, transaction(conn):
        result = conn.execute("""
            INSERT OR IGNORE INTO acceptance SELECT id, rev, ? FROM ticket
            WHERE id=? AND rev=? AND status='confirmed'""", (owner, ticket, rev))
        if result.rowcount:
            return "accepted"
        prior = conn.execute("SELECT owner FROM acceptance WHERE ticketId=? AND rev=?",
                             (ticket, rev)).fetchone()
        return "accepted" if prior and prior[0] == owner else "refused"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "wake", "run", "_worker", "accept"):
        sub = commands.add_parser(name)
        sub.add_argument("root", type=Path)
        if name in ("wake", "run", "_worker"):
            sub.add_argument("event")
        if name in ("wake", "accept"):
            sub.add_argument("ticket")
        if name in ("run", "_worker"):
            sub.add_argument("fault", nargs="?", default="none", choices=(
                "none", "kill_before_send", "kill_after_apply", "lost_reply", "lost_unknown", "lookup_down"))
        if name == "accept":
            sub.add_argument("rev", type=int)
            sub.add_argument("owner")
    args = parser.parse_args()
    if args.command == "init":
        init(args.root)
    elif args.command == "wake":
        print(wake(args.root, args.event, args.ticket))
    elif args.command == "accept":
        print(accept(args.root, args.ticket, args.rev, args.owner))
    elif args.command == "run":
        print(run(args.root, args.event, args.fault))
    else:
        try:
            print(worker(args.root, args.event, args.fault))
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", None) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            print("busy")


if __name__ == "__main__":
    main()
