"""Reconcile the host operations issue with the existing Gatling queue."""
from contextlib import contextmanager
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
    return json.loads(subprocess.check_output(["gh", "api", *args], text=True, timeout=45))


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


def binding_issue(binding):
    number = binding.get("issue") if isinstance(binding, dict) else binding
    if type(number) is not int or number < 1:
        raise ValueError("invalid source issue")
    return number


def wake_verifier(queue, key, binding):
    if (queue / "receipts" / key).exists():
        return
    if isinstance(binding, dict):
        ticket = binding["job"]
    else:
        original = queue / "jobs" / key
        if not original.exists():
            raise ValueError("legacy source binding has no original verifier ticket")
        ticket = json.loads(original.read_text())
    dispatch.validate_identity(ticket)
    if ticket["id"] != key:
        raise ValueError("verifier ticket ID conflict")
    # Admission accepts the pinned identity. The execution host checks its
    # installed version immediately before it claims or starts the work.
    dispatch.enqueue(queue, ticket, dispatch.validate_identity)


def admit_verify(queue, routes, key, issue):
    original = queue / "jobs" / key
    if routes is None:
        if original.exists():
            wake_verifier(queue, key, issue)
        else:
            dispatch.enqueue(queue, dispatch.verifier_ticket(key))
        return
    path = routes / key
    if not path.exists():
        if (queue / "receipts" / key).exists():
            # The historical GitHub command proves its issue, not its checkout.
            dispatch.publish(routes, path, issue)
        else:
            ticket = json.loads(original.read_text()) if original.exists() else dispatch.verifier_ticket(key)
            dispatch.validate_identity(ticket)
            dispatch.publish(routes, path, {"issue": issue, "job": ticket})
    binding = json.loads(path.read_text())
    if binding_issue(binding) != issue:
        raise ValueError("dispatch source mismatch")
    wake_verifier(queue, key, binding)


def read_terminal(path):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return None


def damaged_payload(binding, key, original):
    if binding is None:
        raise ValueError("damaged receipt has no source binding")
    binding_issue(binding)
    ticket = binding.get("job") if isinstance(binding, dict) else original
    sha = "unknown SHA"
    try:
        dispatch.validate_identity(ticket)
        if ticket["id"] == key:
            sha = ticket["sha"]
    except ValueError:
        pass
    return f"BLOCKED · {sha} · invalid local receipt"


def verifier_payload(receipt, binding, key, original):
    try:
        job = receipt["job"]
        if (not isinstance(receipt["result"], str) or not receipt["result"].strip()
                or not isinstance(receipt["finished"], str) or not receipt["finished"]
                or not isinstance(job.get("sha"), str) or not job["sha"]
                or (original is not None and original != job)
                or (isinstance(binding, dict) and binding.get("job") != job)):
            raise ValueError("inconsistent local receipt")
        first = receipt["result"].splitlines()[0]
        verdict = first if first in {"PASS", "FAIL"} else "BLOCKED"
        return f"{verdict} · {job['sha']} · {receipt['finished']}"
    except (TypeError, KeyError, ValueError, AttributeError):
        return damaged_payload(binding, key, original)


@contextmanager
def isolate_record(state, key, errors):
    try:
        yield
    except (OSError, ValueError, TypeError, IndexError, KeyError, subprocess.SubprocessError) as exc:
        errors.append((key, exc))
        if isinstance(exc, (ValueError, TypeError, IndexError, KeyError)):
            blocked = state / "blocked"
            blocked.mkdir(exist_ok=True)
            dispatch.publish(state, blocked / key, {"status": "BLOCKED", "error": type(exc).__name__})


def reconcile(host, issue, state, queue, *, routes=None, legacy=True, accept=True, development=False):
    errors = []
    endpoint = f"repos/fallrising/gatling/issues/{issue}/comments"
    items = thread(endpoint)
    seen = {}
    for comment in items:
        if isinstance(comment.get("body"), str):
            seen.setdefault(comment["body"].split("\n", 1)[0], []).append(comment)
    outbox = state / "outbox"
    sent = state / "sent"
    for folder in [outbox, sent]:
        folder.mkdir(parents=True, exist_ok=True)
    for item in items if accept else ():
        key = f"mobile-{item['id']}"
        if (state / "blocked" / key).exists():
            continue
        with isolate_record(state, key, errors):
            if not isinstance(item.get("body"), str):
                raise ValueError("invalid comment body")
            if development and item["body"].startswith("develop "):
                import package
                try:
                    reply = package.admit(issue, host, item)
                    if reply and not (outbox / key).exists():
                        dispatch.publish(state, outbox / key, reply)
                except ValueError as exc:
                    dispatch.publish(state, outbox / key, f"BLOCKED · {exc}")
            if item.get("updated_at") != item.get("created_at"):
                continue
            if (development and item["body"] == f"preflight {host}"
                    and item["user"]["login"] == "fallrising" and item.get("author_association") == "OWNER"
                    and item.get("created_at") and not (outbox / key).exists()):
                import package
                dispatch.publish(state, outbox / key, package.mobile_preflight(issue, host))
            if item["body"] == f"status {host}" and not (outbox / key).exists():
                dispatch.publish(state, outbox / key, service_status())
            if item["body"] == f"verify {host}":
                admit_verify(queue, routes, key, issue)
    for path in (queue / "receipts").iterdir():
        if (state / "blocked" / ("receipt-" + path.name)).exists():
            continue
        with isolate_record(state, "receipt-" + path.name, errors):
            binding = routes / path.name if routes is not None else None
            record = None
            if binding and binding.exists():
                record = json.loads(binding.read_text())
                if binding_issue(record) != issue:
                    continue
            elif not legacy:
                continue
            key = "job-" + path.name
            if not (outbox / key).exists():
                payload = verifier_payload(read_terminal(path), record, path.name,
                                           read_terminal(queue / "jobs" / path.name))
                dispatch.publish(state, outbox / key, payload)
    for path in sorted(outbox.iterdir()):
        if (sent / path.name).exists() or (state / "blocked" / ("outbox-" + path.name)).exists():
            continue
        with isolate_record(state, "outbox-" + path.name, errors):
            marker = f"Gatling {host} / {path.name}"
            body = marker + "\n\n" + json.loads(path.read_text())
            matches = seen.get(marker, [])
            if len(matches) > 1:
                raise ValueError("ambiguous remote receipt")
            item = matches[0] if matches else None
            if item is not None and item["body"] != body:
                raise ValueError("existing receipt conflicts with outbox")
            if item is None:
                item = gh(endpoint, "-f", "body=" + body)
            dispatch.publish(state, sent / path.name, {"url": item["html_url"]})
    if errors:
        raise errors[0][1]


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
    except (OSError, ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        active = set()
        errors.append(f"discovery: {type(exc).__name__}")
    pending = set()
    for binding in routes.iterdir():
        if not binding.name.startswith("mobile-") or (routes / "blocked" / binding.name).exists():
            continue
        isolated = []
        with isolate_record(routes, binding.name, isolated):
            record = json.loads(binding.read_text())
            number = binding_issue(record)
            wake_verifier(dispatch.ROOT, binding.name, record)
            sent = STATE / f"{host}-{number}" / "sent" / ("job-" + binding.name)
            if not sent.exists():
                pending.add(number)
        errors.extend(f"{key}: {type(exc).__name__}" for key, exc in isolated)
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
            except (OSError, ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError) as exc:
                errors.append(f"issue {issue}: {type(exc).__name__}")
    if os.getenv("GATLING_DEVELOPMENT") == "1":
        import package
        try:
            package.maintenance()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            errors.append(f"development: {type(exc).__name__}")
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
