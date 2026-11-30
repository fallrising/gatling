"""Single-host queue for the approved Gatling verification workload."""
import argparse
import fcntl
import hashlib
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


LEGACY_LAUNCHER = "10965bc4980c534d97a013b97e9542f3e950378c258732cd0fdc57b82df9d28b"


def launcher_hash():
    return hashlib.sha256(Path(worker.__file__).read_bytes()).hexdigest()


def verifier_ticket(key):
    return {"id": key, "kind": KIND, "sha": worker.SHA, "launcher_sha256": launcher_hash()}


def validate_identity(job):
    if (not isinstance(job, dict) or set(job) not in ({"id", "kind", "sha"}, {"id", "kind", "sha", "launcher_sha256"})
            or not isinstance(job["id"], str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", job["id"])
            or job["kind"] != KIND or not isinstance(job["sha"], str) or not re.fullmatch("[0-9a-f]{40}", job["sha"])
            or not isinstance(job.get("launcher_sha256", ""), str)
            or ("launcher_sha256" in job and not re.fullmatch("[0-9a-f]{64}", job["launcher_sha256"]))):
        raise ValueError("invalid verifier ticket")


def validate(job):
    validate_identity(job)
    if job["sha"] != worker.SHA or job.get("launcher_sha256", LEGACY_LAUNCHER) != launcher_hash():
        raise ValueError("verifier version mismatch")


def enqueue(root, job, validator=validate):
    validator(job)
    key = job["id"]
    ticket = root / "jobs" / key
    publish(root, ticket, job)
    if json.loads(ticket.read_text()) != job:
        raise ValueError("dispatch ID already bound to another job")
    if not (root / "receipts" / key).exists():
        publish(root, root / "pending" / key, job)


def process_item(root, item, execute):
    key = item.name
    receipt = root / "receipts" / key
    if receipt.exists():
        return
    record = {"job": {"id": key}, "started": None}
    if execute is None:
        record.update(executed_sha=None, launcher_sha256=None)
    try:
        job = json.loads((root / "jobs" / key).read_text())
        if not isinstance(job, dict) or job.get("id") != key:
            raise ValueError("invalid original ticket")
        record["job"] = job
        if json.loads(item.read_text()) != job:
            raise ValueError("pending record differs from original ticket")
        started = root / "started" / key
        if started.exists():
            record["started"] = json.loads(started.read_text())["at"]
            raise ValueError("previous execution outcome unknown")
        if execute is None:
            validate(job)
        stamp = {"at": now()}
        if execute is None:
            stamp["launcher_sha256"] = launcher_hash()
        publish(root, started, stamp)
        record["started"] = stamp["at"]
        if execute is None:
            record["launcher_sha256"] = stamp["launcher_sha256"]
            result = worker.execute()
            observed = re.search(r"^head ([0-9a-f]{40})$", result, re.MULTILINE)
            record["executed_sha"] = observed[1] if observed else None
            if record["executed_sha"] != job["sha"]:
                raise ValueError("executed checkout not verified")
        else:
            result = execute(job)
    except Exception as exc:
        # Store diagnostic categories, never subprocess output or job contents in the reason.
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        result = "BLOCKED: " + reason
    record.update(finished=now(), result=result)
    publish(root, receipt, record)


def drain(root, execute=None):
    with (root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        while True:
            pending = sorted((root / "pending").iterdir())
            if not pending:
                return
            for item in pending:
                process_item(root, item, execute)
                if item.is_dir() and not item.is_symlink():
                    bad = root / "invalid"
                    bad.mkdir(exist_ok=True, mode=0o700)
                    item.rename(bad / item.name)
                else:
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
