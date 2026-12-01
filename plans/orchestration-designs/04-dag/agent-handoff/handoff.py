"""Dispatch a fixed build → verify graph to two independent Codex sessions."""

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

from codex_worker import call_agent

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dag

REPO = Path(__file__).resolve().parents[4]
TARGET = Path("plans/orchestration-designs/04-dag/agent-handoff/waiting.py")
RUN_ID = "handoff"
TEST = "python3 -B -m unittest -v test_waiting"
BUILD = ("Create only waiting.py beside test_waiting.py. It is a Python standard library CLI that reads a DAG status "
         "JSON object on stdin and prints a JSON array containing only waiting steps as "
         "{nodeId, attempt}, sorted by nodeId. Use the existing test_waiting.py contract. "
         "Write the file using a tool, leave it unstaged. The coordinator will commit. "
         "Do not change tests, delegate, push, publish or access external services.")
VERIFY = ("You are the independent verification agent in a fresh checkout. Inspect waiting.py, "
          "check that it satisfies the waiting-report contract, and run exactly the following "
          f"as a standalone tool command from your initial working directory: {TEST}. Keep the working "
          "directory there. Report the result and any defect. Leave the working tree clean. "
          "Do not edit files, delegate, push, publish or access external services.")


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *map(str, args)], check=True,
                          capture_output=True, text=True, timeout=60).stdout.rstrip("\n")


def checkout(source, sha, dest):
    git(dest.parent, "clone", "--quiet", "--no-checkout", "--no-hardlinks", source, dest)
    git(dest, "checkout", "--quiet", "--detach", sha)
    git(dest, "remote", "remove", "origin")
    if git(dest, "rev-parse", "HEAD") != sha or git(dest, "status", "--porcelain"):
        raise ValueError("checkout does not match the clean requested commit")


def plan(base):
    if not isinstance(base, str) or not re.fullmatch(r"[a-f0-9]{40}", base):
        raise ValueError("expected full base commit SHA")
    nodes = (dag.Node("build", (), ("codex", "build")), dag.Node("verify", ("build",), ("codex", "verify")))
    # Bind the execution protocol as well as the pinned source to a resumable run.
    fingerprint = hashlib.sha256(base.encode())
    for module in (Path(__file__), Path(__file__).with_name("codex_worker.py"), Path(dag.__file__)):
        fingerprint.update(module.read_bytes())
    return dag.Plan(nodes, ("build", "verify"), fingerprint.hexdigest())


def check_delivery(repo, base, commit):
    if not isinstance(commit, str) or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("invalid delivery SHA")
    if git(repo, "show", "-s", "--format=%P", commit) != base:
        raise ValueError("delivery parent differs from pinned base")
    if git(repo, "diff", "--no-renames", "--name-status", base, commit) != f"A\t{TARGET}":
        raise ValueError("delivery must add only the waiting-report CLI")
    if not git(repo, "ls-tree", commit, "--", TARGET).startswith("100644 blob "):
        raise ValueError("delivery must be a regular source file")


def read_receipt(state, role, attempt, base):
    record = json.loads(dag.receipt_path(state, role, attempt).read_text())
    if (record["base"], record["runId"], record["nodeId"], record["result"]) != (
            base, RUN_ID, role, "succeeded") or type(record["attempt"]) is not int or record["attempt"] != attempt:
        raise ValueError("receipt does not match run, node and attempt")
    if not isinstance(record["agent"]["session"], str) or not record["agent"]["session"]:
        raise ValueError("missing agent session")
    check_delivery(state / role, base, record["commit"])
    if role == "verify":
        build = read_receipt(state, "build", 1, base)
        if record["commit"] != build["commit"] or record["agent"]["session"] == build["agent"]["session"]:
            raise ValueError("verifier must independently check the delivered commit")
        if record["agent"].get("test_command") != TEST or record["clean_before"] is not True:
            raise ValueError("verifier is missing clean-checkout test evidence")
    return record


def perform(state, role, attempt, base):
    checkout_dir = state / role
    if role == "build":
        checkout(REPO, base, checkout_dir)
        agent = call_agent(checkout_dir / TARGET.parent, role, BUILD, state)
        if git(checkout_dir, "rev-parse", "HEAD") != base:
            raise ValueError("builder changed HEAD")
        if git(checkout_dir, "status", "--porcelain", "--untracked-files=all") != f"?? {TARGET}":
            raise ValueError("expected only the new waiting-report CLI")
        if not (checkout_dir / TARGET).is_file() or (checkout_dir / TARGET).is_symlink():
            raise ValueError("builder did not deliver a regular source file")
        git(checkout_dir, "add", "--", TARGET)
        git(checkout_dir, "-c", "user.name=Codex", "-c", "user.email=codex@users.noreply.github.com",
            "commit", "-qm", "Add CLI for listing DAG steps awaiting confirmation")
        commit = git(checkout_dir, "rev-parse", "HEAD")
    else:
        build = read_receipt(state, "build", 1, base)
        commit = build["commit"]
        checkout(state / "build", commit, checkout_dir)
        agent = call_agent(checkout_dir / TARGET.parent, role, VERIFY, state)
        if git(checkout_dir, "rev-parse", "HEAD") != commit or git(checkout_dir, "status", "--porcelain"):
            raise ValueError("verifier checkout changed")
    check_delivery(checkout_dir, base, commit)
    record = dict(runId=RUN_ID, nodeId=role, attempt=attempt, result="succeeded", base=base,
                  commit=commit, clean_before=True, agent=agent)
    dag.write_json(dag.receipt_path(state, role, attempt), record)


RECEIPT_ERRORS = (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, RuntimeError)


def reconcile(db, state, role, attempt, base):
    try:
        read_receipt(state, role, attempt, base)
    except RECEIPT_ERRORS as exc:
        dag.finish(db, RUN_ID, role, attempt, "waiting", str(exc))
    else:
        dag.finish(db, RUN_ID, role, attempt, "succeeded")


def execute(state, base=None, *, interrupt_after_build=False):
    state = state.resolve()
    fresh = base is not None
    if fresh:
        graph = plan(base)
        if git(REPO, "rev-parse", "--verify", base + "^{commit}") != base:
            raise ValueError("missing base commit")
        if git(REPO, "ls-tree", base, "--", TARGET):
            raise ValueError("the base already contains the delivery target")
        if not git(REPO, "ls-tree", base, "--", TARGET.with_name("test_waiting.py")).startswith("100644 blob "):
            raise ValueError("the base is missing test_waiting.py")
        state.mkdir(mode=0o700, parents=True, exist_ok=False)
    with dag.coordinator(state), closing(dag.connect(state, fresh)) as db:
        if fresh:
            dag.initialize(db, RUN_ID, graph, "dag")
            dag.write_json(state / "base.json", base)
        else:
            base = json.loads((state / "base.json").read_text())
            graph = plan(base)
            row = db.execute("SELECT graphHash FROM run WHERE id=?", (RUN_ID,)).fetchone()
            if row != (graph.graphHash,):
                raise ValueError("run version mismatch")
        for role, attempt in db.execute("SELECT nodeId,attempt FROM step WHERE runId=? AND state='running'",
                                        (RUN_ID,)).fetchall():
            reconcile(db, state, role, attempt, base)
        while work := dag.claim(db, RUN_ID, graph, "dag"):
            node, attempt = work
            try:
                perform(state, node.id, attempt, base)
            except RECEIPT_ERRORS as exc:
                dag.finish(db, RUN_ID, node.id, attempt, "waiting", str(exc))
                break
            if interrupt_after_build and node.id == "build":
                os.kill(os.getpid(), signal.SIGKILL)
            reconcile(db, state, node.id, attempt, base)
        return dag.status(db, RUN_ID)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path, help="private run directory (new for --base, existing to resume)")
    parser.add_argument("--base", help="full base SHA containing test_waiting.py and no waiting.py")
    parser.add_argument("--interrupt-after-build", action="store_true", help="SIGKILL after the build receipt")
    args = parser.parse_args()
    result = execute(args.state, args.base, interrupt_after_build=args.interrupt_after_build)
    print(json.dumps(result, indent=2))
    sys.exit(0 if all(row["state"] == "succeeded" for row in result["steps"].values()) else 2)
