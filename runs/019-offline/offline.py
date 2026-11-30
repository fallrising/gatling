"""Detached two-host takeover of a fixed read-only check. One local ticket per issue."""
import argparse
from contextlib import closing
import fcntl
import json
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys

RUNS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RUNS / "016-lease"), str(RUNS / "005-queue-01")]
import lease
from dispatch import publish

ROOT = Path.home() / ".local/state/gatling/019"
REPO = "fallrising/gatling"
OWNER = "fallrising"
START = "gatling 019 start"
REQUEST = "gatling 019 claim de-1"


def gh(*args):
    return subprocess.check_output(["gh", "api", *args], text=True, timeout=25)


class Mailbox:
    def __init__(self, issue):
        self.endpoint = f"repos/{REPO}/issues/{issue}/comments"
        lines = gh("--paginate", self.endpoint, "--jq",
                   '.[] | select(.user.login=="fallrising" and .created_at==.updated_at) | .body | @json')
        self.bodies = {json.loads(line) for line in lines.splitlines()}

    def send(self, body):
        if body not in self.bodies:
            gh(self.endpoint, "-f", "body=" + body)
            self.bodies.add(body)


def grant(token):
    return f"gatling 019 grant de-1 {token}"


def result(token):
    return f"gatling 019 result de-1 {token} active"


def end(token):
    return f"gatling 019 receipt de-1 {token} active"


def authority(folder, job, mail):
    db = folder / "authority.sqlite"
    lease.initialize(db)
    state = lease.inspect(db, job)
    if state["receipt"]:
        token = state["receipt"][0]["token"]
        mail.send(end(token))
        return {"receipt_token": token}
    if not state["lease"]:
        # Inject the planned fault: the first claimant exits before doing work.
        lease.apply(db, job, "hzv", "claim", ttl=12)
        os._exit(75)
    row = state["lease"][0]
    if REQUEST not in mail.bodies:
        return
    with closing(sqlite3.connect(db)) as conn:
        now = conn.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()[0]
    if row["expires_at"] <= now:
        lease.apply(db, job, "de-1", "claim", ttl=180)
        return
    if row["owner"] != "de-1":
        return
    token = row["token"]
    mail.send(grant(token))
    if result(token) not in mail.bodies:
        return
    if lease.apply(db, job, "de-1", "effect", token, value="active")["accepted"]:
        lease.apply(db, job, "de-1", "reconcile", token)


def successor(folder, job, mail):
    mail.send(REQUEST)
    grants = [int(match[1]) for body in mail.bodies
              if (match := re.fullmatch(r"gatling 019 grant de-1 ([1-9][0-9]{0,10})", body))]
    if not grants:
        return
    token = max(grants)
    if end(token) in mail.bodies:
        return {"receipt_token": token}
    if result(token) not in mail.bodies:
        subprocess.run(["systemctl", "--user", "is-active", "--quiet", "gatling-005.path"],
                       check=True, timeout=5)
        mail.send(result(token))


def tick(folder):
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (folder / "finished.json").exists():
            return
        job = json.loads((folder / "ticket.json").read_text())
        mail = Mailbox(job["issue"])
        if START not in mail.bodies:
            return
        handler = authority if job["role"] == "authority" else successor
        done = handler(folder, folder.name, mail)
        if done:
            publish(folder, folder / "finished.json", done)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    queue = subs.add_parser("enqueue")
    queue.add_argument("role", choices=["authority", "successor"])
    queue.add_argument("issue", type=int)
    subs.add_parser("tick")
    args = parser.parse_args()
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.action == "enqueue":
        if args.issue < 1:
            parser.error("positive issue required")
        item = json.loads(gh(f"repos/{REPO}/issues/{args.issue}"))
        if "pull_request" in item or item["state"] != "open" or item["user"]["login"] != OWNER:
            raise ValueError("expected open owner work issue")
        folder = ROOT / str(args.issue)
        folder.mkdir(mode=0o700, exist_ok=True)
        ticket = {"issue": args.issue, "role": args.role}
        publish(folder, folder / "ticket.json", ticket)
        if json.loads((folder / "ticket.json").read_text()) != ticket:
            raise ValueError("issue already bound")
        return
    failed = False
    for ticket in sorted(ROOT.glob("*/ticket.json")):
        try:
            tick(ticket.parent)
        except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
            print(f"issue {ticket.parent.name}: {type(exc).__name__}", file=sys.stderr)
            failed = True
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
