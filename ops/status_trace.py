"""Read public evidence for one status command on a Gatling source issue."""
import argparse
from datetime import datetime, timezone
import json
import re
import subprocess

from grok_ack import OWNER, REPO


def observe(issue, host, comments, command_id=None):
    base = f"https://github.com/{REPO}/issues/{issue}#issuecomment-"
    rows = [c for c in comments if c["user"]["login"] == OWNER and c["html_url"] == base + str(c["id"])]
    commands = [c for c in rows if c["body"] == f"status {host}" and c["created_at"] == c["updated_at"]
                and (command_id is None or command_id == c["id"])]
    trace = dict(issue=issue, host=host, commands=[c["html_url"] for c in commands], receipts=[],
                 checked_at=datetime.now(timezone.utc).isoformat())
    if len(commands) != 1:
        trace["stage"] = "command_not_observed" if not commands else "select_command_id"
        return trace
    command = commands[0]
    marker = f"Gatling {host} / mobile-{command['id']}"
    matches = [c for c in rows if c["id"] > command["id"] and c["body"].splitlines()[:1] == [marker]]
    trace["receipts"] = [c["html_url"] for c in matches]
    if len(matches) != 1:
        trace["stage"] = "awaiting_receipt" if not matches else "conflicting_receipts"
        return trace
    receipt = matches[0]
    lines = receipt["body"].splitlines()
    properties = {}
    if receipt["created_at"] == receipt["updated_at"] and lines[1:2] == [""]:
        for line in lines[2:]:
            key, sep, value = line.partition("=")
            if not sep or key in properties or not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
                break
            properties[key] = value
        else:
            if set(properties) == {"Result", "ActiveState", "SubState"}:
                trace.update(stage="receipt_observed", service=properties)
                return trace
    trace["stage"] = "invalid_receipt"
    return trace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("issue", type=int)
    p.add_argument("host")
    p.add_argument("--command-id", type=int)
    args = p.parse_args()
    if args.issue <= 0 or not re.fullmatch("[a-z0-9-]{1,40}", args.host) or (
            args.command_id is not None and args.command_id <= 0):
        p.error("invalid issue, host or comment number")
    endpoint = f"repos/{REPO}/issues/{args.issue}"
    info = json.loads(subprocess.check_output(["gh", "api", endpoint], text=True, timeout=30))
    if "pull_request" in info or info["user"]["login"] != OWNER:
        p.error("expected a Gatling owner issue")
    data = subprocess.check_output(["gh", "api", "--paginate", endpoint + "/comments?per_page=100",
                                    "--jq", ".[] | @json"], text=True, timeout=90)
    trace = observe(args.issue, args.host, [json.loads(s) for s in data.splitlines()], args.command_id)
    trace["issue_snapshot"] = dict(state=info["state"], locked=info["locked"],
                                   host_label_present=f"gatling:{args.host}" in {x["name"] for x in info["labels"]})
    print(json.dumps(trace))


if __name__ == "__main__":
    main()
