"""Rebuild both local trial arms from one snapshot. Run with a fresh output directory."""
import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from blackboard import Blackboard
from moderator import grade, interview
from mock_receiver import recover  # Retain the original in-process replay entry point.


def synthetic_repo(root, name, filename, content):
    path = root / name
    path.mkdir(parents=True)
    env = dict(os.environ, GIT_AUTHOR_DATE="2000-01-01T00:00:00Z",
               GIT_COMMITTER_DATE="2000-01-01T00:00:00Z",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=path, env=env, text=True).strip()
    git("init", "--quiet", "--initial-branch=main", "--object-format=sha1")
    (path / filename).write_bytes(content)
    git("add", filename)
    git("commit", "--quiet", "-m", "Fixed trial snapshot")
    return git("rev-parse", "HEAD")


def prepare(root, sender_times=None):
    root.mkdir(exist_ok=True, parents=True)
    if any(root.iterdir()):
        raise ValueError("use an empty trial directory")
    frontend = synthetic_repo(root, "frontend", "view.txt", b"api=v2\n")
    api = synthetic_repo(root, "api", "version.txt", b"v2\n")
    manifest = f"frontend {frontend}\napi {api}\n".encode()
    answer = {"revision": "r2", "candidate": hashlib.sha256(manifest).hexdigest(),
              "todo": "Run the v2 contract check.", "question": "Keep v1 for one release?",
              "accepted": False}
    (root / "answer.json").write_text(json.dumps(answer, indent=2))
    board = Blackboard(root / "authority.sqlite", clock=lambda: 1000)
    board.create("REQ-A", "r2", "Coordinate frontend and api")
    worker = board.worker("A")
    generation = worker.claim("REQ-A", "r2", 60)
    worker.append("REQ-A", "r2", generation, "Pin API v2.")
    digest = worker.submit("REQ-A", "r2", generation, "S1", manifest)
    start = time.monotonic()
    worker.handoff("REQ-A", "r2", generation, summary="Both revisions pinned.",
                   decision="Check the contract before review.", refs=[digest],
                   todo=answer["todo"], question=answer["question"], effect=("review", "local review receipt"))
    handoff_seconds = time.monotonic() - start
    start = time.monotonic()
    shared = board.project(root / "shared", "REQ-A")
    shared_seconds = time.monotonic() - start
    start = time.monotonic()
    with board.transaction(write=False) as db:
        snapshot = board._snapshot(db, "REQ-A")
    baseline = root / "baseline"
    baseline.mkdir()
    artifacts = baseline / "artifacts"
    artifacts.mkdir()
    (artifacts / digest).write_bytes(manifest)
    (artifacts / digest).chmod(0o444)
    for name, keys in (("frontend", ("ticket", "decision", "artifact", "submission")),
                       ("api", ("handoff", "outbox", "acceptance"))):
        (baseline / f"{name}.json").write_text(json.dumps({key: snapshot[key] for key in keys}, indent=2))
    baseline_seconds = time.monotonic() - start
    if sender_times is not None:
        for arm, packet_seconds in (("baseline", baseline_seconds), ("shared", shared_seconds)):
            sender_times[arm] = {"handoff_seconds": handoff_seconds, "packet_seconds": packet_seconds,
                                 "total_seconds": handoff_seconds + packet_seconds}
    return {"baseline": sorted(baseline.glob("*.json")), "shared": [shared]}


def measure(root):
    sender_times = {}
    arms = prepare(root, sender_times)
    results = {}
    for arm, paths in arms.items():
        results[arm] = asyncio.run(interview(paths))
        results[arm]["sender"] = sender_times[arm]
    expected = json.loads((root / "answer.json").read_text())
    for result in results.values():
        grade(result, expected)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="retain the two arms and answer key here")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        result = measure(args.output or Path(temp))
    if args.output:
        (args.output / "report.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if all(row["correct"] and row["within_600s"] for row in result.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
