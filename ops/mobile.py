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


def reconcile(host, issue, state, queue, *, routes=None, legacy=True, accept=True, development=False):
    endpoint = f"repos/fallrising/gatling/issues/{issue}/comments"
    items = thread(endpoint)
    seen = {item["body"].split("\n", 1)[0]: item for item in items}
    outbox = state / "outbox"
    sent = state / "sent"
    for folder in [outbox, sent]:
        folder.mkdir(parents=True, exist_ok=True)
    for item in items if accept else ():
        if item.get("updated_at") != item.get("created_at"):
            continue
        key = f"mobile-{item['id']}"
        if development and item["body"].startswith("develop "):
            import package
            try:
                package.admit(issue, host, item)
            except ValueError as exc:
                dispatch.publish(state, outbox / key, f"BLOCKED · {exc}")
        if item["body"] == f"status {host}" and not (outbox / key).exists():
            dispatch.publish(state, outbox / key, service_status())
        if item["body"] == f"verify {host}":
            if routes is not None:
                dispatch.publish(routes, routes / key, issue)
                if json.loads((routes / key).read_text()) != issue:
                    raise ValueError("dispatch source mismatch")
            dispatch.enqueue(queue, {"id": key, "kind": dispatch.KIND, "sha": dispatch.worker.SHA})
    for path in (queue / "receipts").iterdir():
        binding = routes / path.name if routes is not None else None
        if binding and binding.exists():
            if json.loads(binding.read_text()) != issue:
                continue
        elif not legacy:
            continue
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


def discover(host):
    label = "gatling:" + host
    numbers = set()
    for page in range(1, sys.maxsize):
        batch = gh(f"repos/fallrising/gatling/issues?state=open&labels=gatling%3A{host}&per_page=100&page={page}")
        for item in batch:
            if ("pull_request" not in item and item["state"] == "open" and not item["locked"]
                    and item["user"]["login"] == "fallrising" and label in {x["name"] for x in item["labels"]}):
                numbers.add(item["number"])
        if len(batch) < 100:
            return numbers


def tick(host, fixed, dynamic):
    routes = STATE / (host + "-routes")
    routes.mkdir(parents=True, exist_ok=True, mode=0o700)
    errors = []
    try:
        active = discover(host) if dynamic else set()
    except (OSError, subprocess.CalledProcessError) as exc:
        active = set()
        errors.append(f"discovery: {type(exc).__name__}")
    pending = set()
    for binding in routes.iterdir():
        if not binding.name.startswith("mobile-"):
            continue
        number = json.loads(binding.read_text())
        # A durable binding is the admission record, including after a crash
        # between source publication and queue publication.
        if not (dispatch.ROOT / "receipts" / binding.name).exists():
            dispatch.enqueue(dispatch.ROOT, {"id": binding.name, "kind": dispatch.KIND, "sha": dispatch.worker.SHA})
        sent = STATE / f"{host}-{number}" / "sent" / ("job-" + binding.name)
        if not sent.exists():
            pending.add(number)
    for instance in STATE.glob(f"{host}-*"):
        suffix = instance.name[len(host) + 1:]
        if suffix.isdecimal() and any(not (instance / "sent" / p.name).exists()
                                      for p in (instance / "outbox").glob("*")):
            pending.add(int(suffix))
    for issue in sorted(active | pending | {fixed}):
        instance = STATE / f"{host}-{issue}"
        instance.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (instance / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                reconcile(host, issue, instance, dispatch.ROOT, routes=routes,
                          legacy=issue == fixed, accept=issue == fixed or issue in active,
                          development=issue in active and os.getenv("GATLING_DEVELOPMENT") == "1")
            except (OSError, subprocess.CalledProcessError) as exc:
                errors.append(f"issue {issue}: {type(exc).__name__}")
    if errors:
        raise RuntimeError(", ".join(errors))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("host")
    parser.add_argument("issue", type=int)
    parser.add_argument("--discover", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9-]{1,40}", args.host) or args.issue <= 0:
        parser.error("invalid host or issue")
    tick(args.host, args.issue, args.discover)
