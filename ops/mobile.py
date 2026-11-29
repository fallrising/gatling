"""Reconcile the host operations issue with the existing Gatling queue."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runs/005-queue-01"))
import dispatch

STATE = Path.home() / ".local/state/gatling/mobile"


def gh(*args):
    return json.loads(subprocess.check_output(["gh", "api", *args], text=True))


def thread(endpoint):
    items = []
    for page in range(1, sys.maxsize):
        batch = gh(f"{endpoint}?per_page=100&page={page}")
        items.extend(item for item in batch if item["user"]["login"] == "fallrising")
        if len(batch) < 100:
            return items


def service_status():
    return subprocess.check_output(["systemctl", "--user", "show", "gatling-005.path",
                                    "-p", "ActiveState", "-p", "SubState", "-p", "Result"],
                                   text=True).strip()


def reconcile(host, issue, state, queue):
    endpoint = f"repos/fallrising/gatling/issues/{issue}/comments"
    items = thread(endpoint)
    seen = {item["body"].split("\n", 1)[0]: item for item in items}
    outbox = state / "outbox"
    sent = state / "sent"
    for folder in [outbox, sent]:
        folder.mkdir(parents=True, exist_ok=True)
    for item in items:
        key = f"mobile-{item['id']}"
        if item["body"] == f"status {host}" and not (outbox / key).exists():
            dispatch.publish(state, outbox / key, service_status())
        if item["body"] == f"verify {host}":
            dispatch.enqueue(queue, {"id": key, "kind": dispatch.KIND, "sha": dispatch.worker.SHA})
    for path in (queue / "receipts").iterdir():
        key = "job-" + path.name
        if not (outbox / key).exists():
            receipt = json.loads(path.read_text())
            first = receipt["result"].splitlines()[0]
            verdict = first if first in {"PASS", "FAIL"} else "BLOCKED"
            dispatch.publish(state, outbox / key,
                             f"{verdict} · {receipt['job']['sha']} · {receipt['finished']}")
    for path in sorted(outbox.iterdir()):
        if (sent / path.name).exists():
            continue
        marker = f"Gatling {host} / {path.name}"
        body = marker + "\n\n" + json.loads(path.read_text())
        item = seen.get(marker)
        if item is None or item["body"] != body:
            item = gh(endpoint, "-f", "body=" + body)
        dispatch.publish(state, sent / path.name, {"url": item["html_url"]})


if __name__ == "__main__":
    host, issue = sys.argv[1:]
    if not re.fullmatch("[a-z0-9-]{1,40}", host) or not issue.isdecimal():
        sys.exit("invalid host or issue")
    instance = STATE / f"{host}-{issue}"
    instance.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (instance / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        reconcile(host, issue, instance, dispatch.ROOT)
