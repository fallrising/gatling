"""Run from a trusted checkout with gh authenticated as the repository owner."""
import argparse
import json
import os
import re
import subprocess

REPO = "fallrising/gatling"
OWNER = REPO.split("/")[0]


def gh(*args):
    return subprocess.check_output(["gh", *map(str, args)], text=True).strip()


def pages(endpoint):
    data = gh("api", "--paginate", f"repos/{REPO}/{endpoint}", "--jq", ".[] | @json")
    return [json.loads(line) for line in data.splitlines()]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def select(pulls, job, issue):
    candidates = [p for p in pulls if p["head"]["repo"]
                  and p["head"]["repo"]["full_name"] == REPO
                  and p["head"]["ref"] == job["branch"]
                  and p["base"]["ref"] == "main"]
    require(len(candidates) == 1, "expected a single original PR")
    pr = candidates[0]
    require(pr["state"] == "open" and pr["draft"], "PR is no longer an open draft")
    require(pr["head"]["sha"] == job["sha"], "delivery SHA changed")
    require(f"Refs #{issue}" in (pr["body"] or "").splitlines(), "issue link mismatch")
    return pr


def receipt(comments, marker, body):
    matches = [c for c in comments if c["user"]["login"] == OWNER
               and marker in c["body"].splitlines()]
    require(len(matches) <= 1, "duplicate receipts")
    if matches:
        require(matches[0]["body"] == body, "conflicting receipt")
        return matches[0]["html_url"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["publish-interrupt", "publish-receipt-interrupt", "recover"])
    parser.add_argument("issue", type=int)
    args = parser.parse_args()
    issue = args.issue
    item = json.loads(gh("api", f"repos/{REPO}/issues/{issue}"))
    require(item["user"]["login"] == OWNER and "pull_request" not in item, "invalid dispatch")
    job = json.loads(item["body"])
    require(job["kind"] == "gatling-recovery-v1" and
            re.fullmatch(r"lab/[a-zA-Z0-9_-]+", job["branch"]) and
            re.fullmatch("[0-9a-f]{40}", job["sha"]), "invalid job")
    require(gh("api", "user", "--jq", ".login") == OWNER, "wrong account")
    branch = job["branch"]
    endpoint = f"pulls?state=all&base=main&head={OWNER}:{branch}"
    if args.mode.startswith("publish-"):
        require(not pages(endpoint), "branch already used")
        require(gh("api", f"repos/{REPO}/git/ref/heads/{branch}", "--jq", ".object.sha")
                == job["sha"], "branch moved")
        gh("pr", "create", "-R", REPO, "--head", branch, "--base", "main", "--draft",
           "--title", f"Experiment delivery · {branch}", "--body", f"Refs #{issue}")
        if args.mode == "publish-interrupt":
            os._exit(75)

    pr = select(pages(endpoint), job, issue)
    marker = f"<!-- gatling-recovery-v1 issue={issue} -->"
    body = f"{marker}\nDraft PR {pr['html_url']}\nDelivery commit {job['sha']}"
    endpoint = f"issues/{issue}/comments"
    existing = receipt(pages(endpoint), marker, body)
    if args.mode == "publish-receipt-interrupt":
        require(not existing, "expected a new receipt")
    if not existing:
        gh("api", f"repos/{REPO}/{endpoint}", "-f", f"body={body}")
        if args.mode == "publish-receipt-interrupt":
            os._exit(75)
    url = receipt(pages(endpoint), marker, body)
    require(url, "missing receipt after readback")
    print("existing" if existing else "posted", url)


if __name__ == "__main__":
    main()
