"""Stdio endpoints for the bounded 017 SSH replay. No listener or installation."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def send(obj):
    print(json.dumps(obj), flush=True)


def worker():
    machine = hashlib.sha256(Path("/etc/machine-id").read_bytes().strip()).hexdigest()
    send({"machine": machine})
    token = None
    for line in sys.stdin:
        action = json.loads(line)
        request = {"action": action, "token": token}
        if action == "effect":
            request["value"] = subprocess.check_output(
                ["systemctl", "--user", "is-active", "gatling-005.path"], text=True, timeout=5
            ).strip()
        send(request)
        response = json.loads(input())
        if action == "claim" and response["accepted"]:
            token = response["token"]
        send(response)


def authority(attempt, owner, digest):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", attempt):
        raise ValueError("invalid attempt")
    home = Path.home()
    path = home / ".local/share/gatling/016/runs/016-lease/lease.py"
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("016 implementation mismatch")
    sys.path.insert(0, str(path.parent))
    import lease

    state = home / ".local/state/gatling/017"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = state / (attempt + ".sqlite")
    if owner == "--initialize":
        db.touch(mode=0o600, exist_ok=False)
        lease.initialize(db)
        send({"database": str(db)})
        return
    if owner == "--inspect":
        send(lease.inspect(db, attempt))
        return
    if not db.is_file():
        raise FileNotFoundError(db)
    send({"ready": True})
    for line in sys.stdin:
        request = json.loads(line)
        ttl = 3 if request.pop("first", False) else 30
        result = lease.apply(db, attempt, owner, ttl=ttl, **request)
        send(result)


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        worker()
    else:
        authority(*sys.argv[2:])
