"""Single-host queue for the approved Gatling verification workload."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "004-worker-01"))
import worker

ROOT = Path.home() / ".local/state/gatling/005"
KIND = "verify-handoff"


def now():
    return datetime.now(timezone.utc).isoformat()


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(root, path, data):
    # Hard-link a fully written file; first writer wins, including after retries.
    with tempfile.NamedTemporaryFile(dir=root, mode="w") as tmp:
        json.dump(data, tmp, ensure_ascii=False)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
        sync_dir(path.parent)


def initialize(root):
    for name in ("jobs", "pending", "started", "receipts"):
        (root / name).mkdir(parents=True, exist_ok=True, mode=0o700)
    sync_dir(root)


def validate(job):
    if (not isinstance(job, dict) or set(job) != {"id", "kind", "sha"}
            or not isinstance(job["id"], str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", job["id"])
            or job["kind"] != KIND or job["sha"] != worker.SHA):
        raise ValueError("invalid dispatch or unsupported workload")


def enqueue(root, job, validator=validate):
    validator(job)
    key = job["id"]
    ticket = root / "jobs" / key
    publish(root, ticket, job)
    if json.loads(ticket.read_text()) != job:
        raise ValueError("dispatch ID already bound to another job")
    if not (root / "receipts" / key).exists():
        publish(root, root / "pending" / key, job)


def drain(root, execute=None):
    with (root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        while True:
            pending = sorted((root / "pending").iterdir())
            if not pending:
                return
            for item in pending:
                receipt = root / "receipts" / item.name
                if not receipt.exists():
                    job = json.loads(item.read_text())
                    started = root / "started" / item.name
                    if started.exists():
                        result = "BLOCKED: previous execution outcome unknown"
                    else:
                        publish(root, started, {"at": now()})
                        try:
                            result = worker.execute() if execute is None else execute(job)
                        except Exception as exc:
                            result = "BLOCKED: " + type(exc).__name__
                    publish(root, receipt, {"job": job, "started": json.loads(started.read_text())["at"],
                                            "finished": now(), "result": result})
                item.unlink()
                sync_dir(item.parent)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["enqueue", "drain", "init"])
    action = parser.parse_args().action
    initialize(ROOT)
    if action == "enqueue":
        payload = sys.stdin.buffer.read(2049)
        if len(payload) > 2048:
            sys.exit("dispatch too large")
        enqueue(ROOT, json.loads(payload))
    elif action == "drain":
        drain(ROOT)
