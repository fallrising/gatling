"""One writer per run. SQLite commits complete ticks before JSONL publication."""
import fcntl
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager, closing
from itertools import zip_longest
from pathlib import Path


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def json_lines(records):
    return b"".join(canonical(record) + b"\n" for record in records)


@contextmanager
def journal(directory, *, fresh):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "writer.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db_path = directory / "outbox.sqlite"
        if fresh and any((directory / name).exists() for name in
                         ("outbox.sqlite", "events.jsonl", "sources.jsonl")):
            raise FileExistsError("run already exists")
        if not fresh and not db_path.is_file():
            raise FileNotFoundError(db_path)
        with closing(sqlite3.connect(db_path)) as db:
            if fresh:
                db.execute("CREATE TABLE batches(tick INTEGER PRIMARY KEY, events BLOB, sources BLOB)")
            yield db


def publish(directory, db):
    # A crash during append may leave any byte prefix, including a partial line.
    for index, name in enumerate(("events.jsonl", "sources.jsonl")):
        path = Path(directory) / name
        with path.open("a+b") as output:
            output.seek(0)
            for batch in db.execute("SELECT events, sources FROM batches ORDER BY tick"):
                data = batch[index]
                prefix = output.read(len(data))
                if not data.startswith(prefix):
                    raise ValueError(f"outbox mismatch in {name}")
                if len(prefix) < len(data):
                    output.write(data[len(prefix):])
            if output.read(1):
                raise ValueError(f"unexpected suffix in {name}")
            output.flush()
            os.fsync(output.fileno())


def recover(directory):
    with journal(directory, fresh=False) as db:
        publish(directory, db)
        return hash_log(directory)


def hash_log(directory):
    with (Path(directory) / "events.jsonl").open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def lookup_receipt(store, log_hash):
    """Read-only external-receipt fixture. Only an exact observed hash confirms."""
    if len(log_hash) != 64 or any(c not in "0123456789abcdef" for c in log_hash):
        raise ValueError("invalid log hash")
    receipt = Path(store) / log_hash
    if not receipt.is_file() or receipt.read_bytes() != canonical({"sha256": log_hash}):
        raise LookupError(f"UNKNOWN_RECEIPT {log_hash}")
    return log_hash


def compare(left, right):
    left, right = Path(left), Path(right)
    hashes = [hash_log(left), hash_log(right)]
    if hashes[0] == hashes[1]:
        return {"status": "MATCH", "hashes": hashes}
    with (left / "events.jsonl").open("rb") as a, (right / "events.jsonl").open("rb") as b:
        for index, (x, y) in enumerate(zip_longest(a, b)):
            if x != y:
                break
    details = []
    for path, line in ((left, x), (right, y)):
        if line is None:
            details.append(None)
            continue
        event = json.loads(line)
        with (path / "sources.jsonl").open("rb") as stream:
            for _ in range(index):
                next(stream)
            source = json.loads(next(stream))
        details.append({"tick": event["tick"], "agent_id": event["agent_id"], "source": source})
    return {"status": "REPRODUCIBILITY_BROKEN", "hashes": hashes, "first_difference": details}
