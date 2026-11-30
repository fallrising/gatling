"""Run a trusted foreground job in a new managed worktree and record its disposition."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import signal
import time
import subprocess
import tempfile


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, timeout=120).strip()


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


def finish_cleanup(repo, receipt, record):
    """Revalidate a recorded successful build; never remove an ambiguous workspace."""
    src = receipt.parent / "src"
    if (record.get("status") != "cleanup_pending" or Path(record["workspace"]) != src
            or record["attempt"] != receipt.parent.name or record.get("exit_code") != 0
            or record.get("changes") != [] or record.get("reasons") != []
            or not re.fullmatch("[0-9a-f]{40}", record.get("head", ""))):
        raise ValueError("unverified cleanup intent")
    remote = git(repo, "ls-remote", "--heads", "origin", "refs/heads/" + record["branch"])
    # Transport errors are retryable. Changed evidence is held for operator inspection.
    reasons = []
    if not remote or remote != record.get("remote") or remote.split()[0] != record["head"]:
        reasons.append("delivered head unconfirmed")
    if src.is_symlink() or src.parent.is_symlink():
        reasons.append("workspace path changed")
    elif src.exists():
        if (not (src / ".git").is_file() or (src / ".git").is_symlink()
                or git(src, "rev-parse", "--absolute-git-dir") != record["registration"]
                or Path(git(src, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
                != Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
                or git(src, "rev-parse", "HEAD") != record["head"]):
            reasons.append("workspace registration or head changed")
        elif git(src, "status", "--porcelain=v1", "--ignored", "--untracked-files=all",
                 "--ignore-submodules=none"):
            reasons.append("workspace contains changes or ignored files")
    else:
        entries = git(repo, "worktree", "list", "--porcelain", "-z").split("\x00")
        if ("worktree " + str(src.resolve()) in entries or Path(record["registration"]).exists()
                or Path(record["registration"]).is_symlink()):
            reasons.append("missing workspace still registered")
    if reasons:
        record.update(status="held", reasons=reasons)
    else:
        if src.exists():
            git(repo, "worktree", "remove", str(src))
        record["status"] = "removed"
    save(receipt, record)
    return record


def run(repo, root, job, source, branch, argv, timeout=None):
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
            timed_out = False
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                # The un-reaped session leader reserves its PID through escalation.
                for sig in (signal.SIGTERM, signal.SIGKILL):
                    try:
                        os.killpg(proc.pid, sig)
                    except ProcessLookupError:
                        break
                    except PermissionError:
                        # Darwin may reject a second group signal to a zombie.
                        # A restricted supervisor can still terminate its own child.
                        if proc.poll() is None:
                            proc.kill()
                        break
                    if sig == signal.SIGTERM:
                        time.sleep(1)
                code = proc.wait(timeout=10)
        reasons = ["workspace deadline exceeded"] if timed_out else []
        if code:
            reasons.append("command failed")
        try:
            os.killpg(proc.pid, 0)
            reasons.append("process group still active")
        except ProcessLookupError:
            pass
        except PermissionError:
            reasons.append("unable to confirm process group exit")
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
            # Keep the durable intent through a remove/write acknowledgement gap.
            finish_cleanup(repo, receipt, dict(record))
            record = json.loads(receipt.read_text())
    except Exception as exc:
        if record.get("status") == "cleanup_pending":
            raise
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
