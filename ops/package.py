"""Trusted admission and delivery for version 1 pure-Python work packages."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runs/005-queue-01"))
sys.path.insert(0, str(ROOT / "runs/012-development"))
import dispatch
import deliver
import workspace

STATE = Path.home() / ".local/state/gatling/development"
AUTHORIZED_REPO = "fallrising/gatling"
FIELDS = {"version", "kind", "repo", "issue", "source_sha", "spec", "acceptance", "entrypoint"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(package):
    check(isinstance(package, dict) and set(package) == FIELDS, "unexpected package fields")
    check(type(package["version"]) is int and package["version"] == 1, "unsupported version")
    check(package["kind"] == "python-function" and package["repo"] == AUTHORIZED_REPO, "unsupported workload")
    check(type(package["issue"]) is int and 0 < package["issue"] < 2**31, "invalid issue")
    for field, pattern in (
        ("source_sha", r"[a-f0-9]{40}"),
        ("entrypoint", r"[a-z][a-z0-9_]{0,63}"),
        ("spec", r"cases/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.md"),
        ("acceptance", r"runs/[a-zA-Z0-9_-]+/acceptance\.py"),
    ):
        check(isinstance(package[field], str) and len(package[field]) <= 256
              and re.fullmatch(pattern, package[field]), f"invalid {field}")


def digest(package):
    validate(package)
    return hashlib.sha256(json.dumps(package, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_job(job):
    check(set(job) == {"id", "package"}, "invalid job")
    expected = digest(job["package"])
    check(job["id"] == expected, "job ID mismatch")


def api(package, tail, *args):
    return json.loads(deliver.output("gh", "api", f"repos/{package['repo']}/{tail}", *args))


def admit(issue, host, comment, root=STATE):
    match = re.fullmatch(r"develop ([a-z0-9-]{1,40}) ([0-9a-f]{64})", comment["body"])
    if not match or match[1] != host:
        return
    check(comment["user"]["login"] == "fallrising" and comment.get("author_association") == "OWNER"
          and comment["updated_at"] == comment["created_at"], "invalid approval identity")
    if (root / "jobs" / match[2]).exists():
        job = json.loads((root / "jobs" / match[2]).read_text())
        validate_job(job)
        check(job["package"]["issue"] == issue, "approval replayed on another issue")
        dispatch.enqueue(root, job, validate_job)
        return
    item = api({"repo": AUTHORIZED_REPO}, f"issues/{issue}")
    check(item["user"]["login"] == "fallrising" and item["state"] == "open" and not item["locked"]
          and "pull_request" not in item
          and {label["name"] for label in item["labels"] if label["name"].startswith("gatling:")} == {"gatling:" + host},
          "invalid development issue")
    check(isinstance(item["body"], str) and len(item["body"]) <= 8192, "invalid issue body")
    package = json.loads(item["body"])
    check(digest(package) == match[2] and package["issue"] == issue, "approval does not bind this package")
    dispatch.enqueue(root, {"id": match[2], "package": package}, validate_job)


def blob(repo, source, name):
    entry = workspace.git(repo, "ls-tree", source, "--", name).split("\t")
    check(len(entry) == 2 and entry[1] == name and entry[0].startswith("100644 blob "), "expected regular file")
    oid = entry[0].split()[2]
    check(int(workspace.git(repo, "cat-file", "-s", oid)) <= 128 * 1024, "input too large")
    return workspace.git(repo, "cat-file", "blob", oid)


def target(package):
    key = digest(package)
    return f"jobs/develop-{package['issue']}-{key[:16]}", Path("deliveries") / str(package["issue"]) / key[:16]


def build(job_path):
    job = json.loads(Path(job_path).read_text())
    validate_job(job)
    p = job["package"]
    source = p["source_sha"]
    cwd = Path.cwd()
    check(workspace.git(cwd, "rev-parse", "HEAD") == source, "workspace SHA mismatch")
    branch, dest = target(p)
    check(not any(path.is_symlink() for path in (*dest.parents, dest)), "symlinked destination")
    check(not dest.exists(), "delivery already present")
    check(not workspace.git(cwd, "ls-remote", "--heads", "origin", "refs/heads/" + branch), "branch already present")
    spec = blob(cwd, source, p["spec"])
    oracle = blob(cwd, source, p["acceptance"])
    with tempfile.TemporaryDirectory() as temp:
        case = Path(temp)
        prompt = (spec + f"\nImplement solution.py exporting {p['entrypoint']} exactly as specified. "
                  "Return solution.py and test_solution.py. Write unittest tests that import from solution. "
                  "Only Python standard library. No tools or delegation.")
        deliver.generate(prompt=prompt, destination=case)
        (case / "acceptance.py").write_text(oracle + "\n")
        for args in [("-c", deliver.UNITTEST), ("acceptance.py",)]:
            print(deliver.sandbox(case, *args), flush=True)
        dest.mkdir(parents=True)
        for name in deliver.FILES:
            (dest / name).write_bytes((case / name).read_bytes())
    paths = sorted(str(dest / name) for name in deliver.FILES)
    workspace.git(cwd, "add", "--", *paths)
    check(workspace.git(cwd, "diff", "--cached", "--name-only").splitlines() == paths, "staged paths mismatch")
    workspace.git(cwd, "-c", "user.name=Codex", "-c", "user.email=codex@localhost", "commit",
                  "-m", f"Deliver issue #{p['issue']} at package {job['id'][:16]}")
    workspace.git(cwd, "push", "origin", f"HEAD:refs/heads/{branch}")


def execute(job):
    validate_job(job)
    p = job["package"]
    job_dir = STATE / "jobs" / job["id"]
    branch, _ = target(p)
    check(workspace.git(ROOT, "remote", "get-url", "origin") in {
        "git@github.com:" + p["repo"] + ".git", "https://github.com/" + p["repo"] + ".git"},
          "source repo mismatch")
    workspace.git(ROOT, "fetch", "--quiet", "origin", "refs/heads/main")
    subprocess.run(["git", "merge-base", "--is-ancestor", p["source_sha"], "FETCH_HEAD"], cwd=ROOT, check=True)
    record = workspace.run(ROOT, STATE / "workspaces", job["id"], p["source_sha"], branch,
                           [sys.executable, "-B", str(Path(__file__).resolve()), "build", str(job_dir)])
    check(record["status"] == "removed", "build held: see workspace receipt")
    head = record["head"]
    return publish_result(job, head)


def publish_result(job, head):
    p = job["package"]
    branch, _ = target(p)
    check(re.fullmatch("[a-f0-9]{40}", head), "invalid delivered head")
    check(workspace.git(ROOT, "ls-remote", "--heads", "origin", "refs/heads/" + branch).split()[:1] == [head],
          "remote branch moved")
    prs = api(p, f"pulls?state=all&base=main&head=fallrising:{branch}")
    check(len(prs) <= 1, "ambiguous delivery PRs")
    if not prs:
        deliver.output("gh", "pr", "create", "-R", p["repo"], "--draft", "--base", "main", "--head", branch,
                       "--title", f"Deliver #{p['issue']} · {p['entrypoint']}",
                       "--body", f"Refs #{p['issue']}\nPackage {job['id']}\nSource {p['source_sha']}\nHead {head}")
        prs = api(p, f"pulls?state=all&base=main&head=fallrising:{branch}")
    check(len(prs) == 1, "missing PR after readback")
    pr = prs[0]
    check(pr["head"]["sha"] == head and pr["head"]["repo"]["full_name"] == p["repo"]
          and (pr["state"] == "open" or pr.get("merged_at"))
          and f"Package {job['id']}" in (pr["body"] or "").splitlines(), "PR readback mismatch")
    marker = "Gatling development " + job["id"]
    body = f"{marker}\nPASS · {head}\n{pr['html_url']}"
    endpoint = f"repos/{p['repo']}/issues/{p['issue']}/comments"
    lines = deliver.output("gh", "api", "--paginate", endpoint, "--jq", ".[] | @json").splitlines()
    existing = [c for c in map(json.loads, lines) if c["user"]["login"] == "fallrising"
                and marker in c["body"].splitlines()]
    check(len(existing) <= 1, "ambiguous delivery receipts")
    item = existing[0] if existing else api(p, f"issues/{p['issue']}/comments", "-f", "body=" + body)
    check(api(p, f"issues/comments/{item['id']}")["body"] == body, "receipt readback mismatch")
    return f"PASS {head} {pr['html_url']} {item['html_url']}"


def reconcile(key):
    check(isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key), "invalid package ID")
    with (STATE / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        job = json.loads((STATE / "jobs" / key).read_text())
        validate_job(job)
        check(job["id"] == key, "wrong package record")
        branch, _ = target(job["package"])
        record = json.loads((STATE / "workspaces" / key / "receipt.json").read_text())
        check(record["status"] == "removed" and record["source"] == job["package"]["source_sha"]
              and record["branch"] == branch and record["attempt"] == key, "delivery record requires inspection")
        result = publish_result(job, record["head"])
        dispatch.publish(STATE, STATE / "receipts" / key, {"job": job, "result": result, "finished": dispatch.now()})
        # Preserve any earlier BLOCKED receipt and record the compensation separately.
        folder = STATE / "reconciled"
        folder.mkdir(exist_ok=True)
        dispatch.publish(STATE, folder / key, {"result": result, "finished": dispatch.now()})
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "digest", "drain", "build", "reconcile"])
    parser.add_argument("file", nargs="?")
    args = parser.parse_args()
    if args.action == "digest":
        print(digest(json.loads(Path(args.file).read_text())))
    elif args.action == "build":
        build(args.file)
    elif args.action == "reconcile":
        print(reconcile(args.file))
    else:
        dispatch.initialize(STATE)
        if args.action == "drain":
            dispatch.drain(STATE, execute)
