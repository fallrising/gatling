"""Inspect one Gatling job or repair its local delivery pointer from GitHub evidence."""
import argparse
import fcntl
import importlib.util
import json
import re
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import mobile

ROOT = Path(__file__).resolve().parents[1]
REPO = "fallrising/gatling"


def load(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


def check(condition, message):
    if not condition:
        raise ValueError(message)


def mobile_job(host, number, *, repair=False, queue=None, state=None):
    check(re.fullmatch("[a-z0-9-]{1,40}", host) and type(number) is int and number > 0,
          "invalid host or comment number")
    state = mobile.STATE if state is None else state
    queue = mobile.dispatch.ROOT if queue is None else queue
    command = mobile.gh(f"repos/{REPO}/issues/comments/{number}")
    check(command["id"] == number and command["user"]["login"] == "fallrising"
          and command["updated_at"] == command["created_at"], "unverified original command")
    match = re.fullmatch(r"https://api\.github\.com/repos/fallrising/gatling/issues/([1-9][0-9]*)",
                         command["issue_url"])
    check(match, "unexpected source repo or issue")
    issue = int(match[1])
    verification = command["body"] == f"verify {host}"
    check(verification or command["body"] == f"status {host}", "unexpected command or host")
    key = f"mobile-{number}"
    report = state / f"{host}-{issue}"
    name = "job-" + key if verification else key
    # The running reporter uses the same lock; queries remain read-only.
    lock = (report / "lock").open("r") if repair else nullcontext()
    with lock as handle:
        if repair:
            fcntl.flock(handle, fcntl.LOCK_EX)
        route = load(state / f"{host}-routes" / key)
        binding = mobile.binding_issue(route) if route is not None else None
        check(binding is None or binding == issue, "conflicting source binding")
        payload = load(report / "outbox" / name)
        sent = load(report / "sent" / name)
        job = mobile.read_terminal(queue / "jobs" / key) if verification else None
        started = load(queue / "started" / key) if verification else None
        terminal = verification and (queue / "receipts" / key).is_file()
        receipt = mobile.read_terminal(queue / "receipts" / key) if terminal else None
        damaged = False
        if terminal and payload is not None:
            expected = mobile.verifier_payload(receipt, route, key, job)
            check(payload == expected, "outbox conflicts with completed job")
            damaged = expected.endswith(" · invalid local receipt")
            if not damaged:
                check(job is not None and receipt["job"] == job and job["id"] == key, "local receipt job mismatch")
        marker = f"Gatling {host} / {name}"
        matches = [item for item in mobile.thread(f"repos/{REPO}/issues/{issue}/comments")
                   if item["body"].split("\n", 1)[0] == marker]
        check(len(matches) <= 1, "multiple remote receipts")
        url = None
        if matches:
            item = matches[0]
            check(isinstance(payload, str) and item["body"] == marker + "\n\n" + payload,
                  "remote receipt conflicts with local outbox")
            url = item["html_url"]
            check(url == f"https://github.com/{REPO}/issues/{issue}#issuecomment-{item['id']}",
                  "unexpected remote receipt URL")
        if sent is not None:
            check(url and sent == {"url": url}, "recorded delivery cannot be verified")
        changed = False
        if repair and sent is None:
            check(url is not None, "no exact GitHub receipt to adopt")
            if verification:
                check(binding == issue and terminal and (damaged or (job is not None and receipt is not None
                      and receipt["job"] == job and job["id"] == key)), "incomplete local job identity")
            mobile.dispatch.publish(report, report / "sent" / name, {"url": url})
            check(load(report / "sent" / name) == {"url": url}, "sent readback failed")
            changed = True
        return dict(host=host, issue=issue, command_comment=number, command=command["body"],
                    bound_issue=binding, job_id=key if verification else None,
                    pending=(queue / "pending" / key).exists() if verification else None,
                    started=started, finished=receipt.get("finished") if isinstance(receipt, dict) else None,
                    verdict=payload.split(" · ", 1)[0] if verification and isinstance(payload, str) else None,
                    outbox=payload is not None, local_delivery=sent is not None or changed,
                    github_receipt=url, repaired=changed)


def lease_job(database, job):
    spec = importlib.util.spec_from_file_location("gatling_lease", ROOT / "runs/016-lease/lease.py")
    lease = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lease)
    return lease.inspect(database, job)


def development_job(digest, root=None):
    check(re.fullmatch("[0-9a-f]{64}", digest), "invalid package digest")
    import package as development
    root = root or development.STATE
    job = load(root / "jobs" / digest)
    check(job and job.get("id") == digest, "package admission is absent or mismatched")
    development.validate_job(job)
    package = job["package"]
    receipt = load(root / "receipts" / digest)
    if receipt:
        check(receipt["job"] == job, "worker receipt refers to a different package")
    reconciliation = load(root / "reconciled" / digest)
    workspace = load(root / "workspaces" / digest / "receipt.json")
    if workspace:
        branch, _ = development.target(package)
        check(workspace["attempt"] == digest and workspace["source"] == package["source_sha"]
              and workspace["branch"] == branch, "workspace receipt identity mismatch")
    approval = load(root / "approvals" / digest)
    if approval is not None:
        cid = approval.get("comment_id")
        check(type(cid) is int and cid > 0, "invalid approval comment")
        decision = load(root / "decisions" / str(cid))
        url = f"https://github.com/{package['repo']}/issues/{package['issue']}#issuecomment-{cid}"
        check(approval.get("url") == url and decision and decision.get("comment_id") == cid
              and decision.get("url") == url and decision.get("issue") == package["issue"]
              and decision.get("status") == "accepted" and decision.get("package_sha256") == digest
              and decision.get("job") == job, "approval does not bind this package")
    execution = load(root / "executions" / digest)
    if execution is not None:
        check(execution.get("package") == digest and re.fullmatch("[0-9a-f]{40}", execution.get("launcher_sha", ""))
              and execution.get("approval") == (approval["url"] if approval else None),
              "execution evidence mismatch")
    acceptance = load(root / "acceptance" / digest)
    if acceptance is not None:
        check(acceptance.get("package") == digest and acceptance.get("source") == package["source_sha"]
              and acceptance.get("entrypoint") == package["entrypoint"]
              and type(acceptance.get("cases")) is int and 0 < acceptance["cases"] <= 256
              and re.fullmatch("[0-9a-f]{40}", acceptance.get("oracle_blob", ""))
              and re.fullmatch("[0-9a-f]{64}", acceptance.get("solution_sha256", "")),
              "acceptance evidence mismatch")
    return dict(digest=digest, approval=approval, execution=execution, acceptance=acceptance,
                repo=package["repo"], issue=package["issue"],
                source_sha=package["source_sha"], pending=(root / "pending" / digest).exists(),
                started=load(root / "started" / digest), finished=receipt.get("finished") if receipt else None,
                result=receipt.get("result") if receipt else None, reconciled=reconciliation,
                failure_stage=development.failure_stage(root, digest) if receipt and
                str(receipt.get("result")).startswith("BLOCKED") else None,
                readback_pending=bool(receipt and str(receipt.get("result")).startswith("BLOCKED")
                                      and workspace and workspace.get("status") == "removed" and not reconciliation),
                quarantine=load(root / "quarantine" / ("receipts-" + digest)),
                workspace={k: workspace.get(k) for k in ("attempt", "source", "branch", "status", "head")}
                if workspace else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    read = modes.add_parser("mobile", help="read a mobile command and its exact receipt")
    read.add_argument("host")
    read.add_argument("comment", type=int)
    read.add_argument("--repair-sent", action="store_true", help="restore a missing local pointer")
    leases = modes.add_parser("lease", help="open a local SQLite lease timeline read-only")
    leases.add_argument("database", type=Path)
    leases.add_argument("job")
    packages = modes.add_parser("development", help="inspect the admitted package and worker evidence")
    packages.add_argument("digest")
    args = parser.parse_args()
    if args.mode == "mobile":
        result = mobile_job(args.host, args.comment, repair=args.repair_sent)
    elif args.mode == "development":
        result = development_job(args.digest)
    else:
        result = lease_job(args.database, args.job)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
