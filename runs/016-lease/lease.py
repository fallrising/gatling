"""One SQLite authority for the experiment's leases and harmless effects."""
import argparse
import json
from pathlib import Path
import sqlite3
from contextlib import closing

SCHEMA = """
CREATE TABLE IF NOT EXISTS lease(job TEXT PRIMARY KEY, owner TEXT, token INTEGER NOT NULL,
                                 claimed_at INTEGER NOT NULL, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS effect(job TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS receipt(job TEXT PRIMARY KEY, value TEXT NOT NULL, token INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS event(seq INTEGER PRIMARY KEY, job TEXT, at INTEGER, owner TEXT,
                                 token INTEGER, action TEXT, accepted INTEGER, expires_at INTEGER);
"""


def initialize(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)


def apply(path, job, owner, action, token=None, ttl=30, value=None):
    """Serialize every decision and its audit event under the same write lock."""
    if action not in {"claim", "renew", "release", "effect", "reconcile"} or ttl <= 0:
        raise ValueError("unsupported operation or TTL")
    if action == "effect" and not isinstance(value, str):
        raise ValueError("effect needs a string value")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()[0]
        row = db.execute("SELECT owner,token,expires_at FROM lease WHERE job=?", (job,)).fetchone()
        expires = row[2] if row else None
        done = db.execute("SELECT value,token FROM receipt WHERE job=?", (job,)).fetchone()
        live = row is not None and row[0] is not None and expires > now
        accepted = live and row[:2] == (owner, token) and not done
        if action == "claim":
            accepted = not live and not done
            if accepted:
                token = row[1] + 1 if row else 1
                expires = now + ttl
                db.execute("INSERT OR REPLACE INTO lease VALUES (?,?,?,?,?)", (job, owner, token, now, expires))
        elif action == "renew" and accepted:
            expires = now + ttl
            db.execute("UPDATE lease SET expires_at=? WHERE job=?", (expires, job))
        elif action == "release" and accepted:
            expires = now
            db.execute("UPDATE lease SET owner=NULL, expires_at=? WHERE job=?", (now, job))
        elif action == "effect" and accepted:
            db.execute("INSERT OR IGNORE INTO effect VALUES (?,?)", (job, value))
            accepted = db.execute("SELECT value FROM effect WHERE job=?", (job,)).fetchone() == (value,)
        elif action == "reconcile" and live and row[:2] == (owner, token):
            effect = db.execute("SELECT value FROM effect WHERE job=?", (job,)).fetchone()
            accepted = effect is not None and (done is None or done == (effect[0], token))
            if accepted and not done:
                db.execute("INSERT INTO receipt VALUES (?,?,?)", (job, effect[0], token))
        db.execute("INSERT INTO event(job,at,owner,token,action,accepted,expires_at) VALUES (?,?,?,?,?,?,?)",
                   (job, now, owner, token, action, int(bool(accepted)), expires))
        return {"accepted": bool(accepted), "token": token, "at": now, "expires_at": expires}


def inspect(path, job):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")  # One snapshot across all four console reads.
        db.row_factory = sqlite3.Row
        return {table: [dict(row) for row in db.execute(f"SELECT * FROM {table} WHERE job=? ORDER BY rowid", (job,))]
                for table in ("lease", "effect", "receipt", "event")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read a job's lease, effects, receipt and event timeline")
    parser.add_argument("database")
    parser.add_argument("job")
    args = parser.parse_args()
    print(json.dumps(inspect(args.database, args.job), indent=2))
