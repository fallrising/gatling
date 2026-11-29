"""Run a trusted foreground job in a new managed worktree and record its disposition."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def save(path, record):
    record["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as file:
        json.dump(record, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    os.replace(file.name, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def run(repo, root, job, source, branch, argv):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", job):
        raise ValueError("invalid attempt ID")
    if not re.fullmatch("[0-9a-f]{40}", source) or not argv:
        raise ValueError("full source SHA and foreground command required")
    git(repo, "check-ref-format", "refs/heads/" + branch)
    attempt = root / job
    attempt.mkdir(mode=0o700, parents=True, exist_ok=False)
    src = attempt / "src"
    receipt = attempt / "receipt.json"
    record = dict(attempt=job, source=source, branch=branch, workspace=str(src), status="starting")
    save(receipt, record)
    try:
        git(repo, "worktree", "add", "--detach", str(src), source)
        registration = git(src, "rev-parse", "--absolute-git-dir")
        record.update(status="running", registration=registration)
        save(receipt, record)
        with (attempt / "output.log").open("wb") as log:
            proc = subprocess.Popen(argv, cwd=src, stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True)
            code = proc.wait()
        reasons = []
        if code:
            reasons.append("command failed")
        try:
            os.killpg(proc.pid, 0)
            reasons.append("process group still active")
        except ProcessLookupError:
            pass
        if src.is_symlink() or git(src, "rev-parse", "--absolute-git-dir") != registration:
            raise ValueError("workspace registration changed")
        head = git(src, "rev-parse", "HEAD")
        remote = git(repo, "ls-remote", "--heads", "origin", "refs/heads/" + branch)
        changes = git(src, "status", "--porcelain=v1", "--ignored", "--untracked-files=all",
                      "--ignore-submodules=none")
        if not remote or remote.split()[0] != head:
            reasons.append("delivered head unconfirmed")
        if changes:
            reasons.append("workspace contains changes or ignored files")
        record.update(status="held" if reasons else "cleanup_pending", head=head,
                      exit_code=code, remote=remote, changes=changes.splitlines(), reasons=reasons)
        save(receipt, record)
        if not reasons:
            git(repo, "worktree", "remove", str(src))
            record.update(status="removed")
            save(receipt, record)
    except Exception as exc:
        record.update(status="held", error=str(exc))
        save(receipt, record)
        raise
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt")
    parser.add_argument("source")
    parser.add_argument("remote_branch")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    state = Path.home() / ".local/state/gatling/workspaces"
    result = run(Path.cwd(), state, args.attempt, args.source, args.remote_branch, args.command)
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["status"] == "removed" else 1)
