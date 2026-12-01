"""Rebuild both local trial arms from one snapshot. Run with a fresh output directory."""
import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from blackboard import Blackboard
from moderator import grade_trial, interview
from mock_receiver import recover  # Retain the original in-process replay entry point.


@dataclass(frozen=True)
class Stage:
    revision: str
    api_content: bytes
    todo: str
    question: str
    accepted: bool


INITIAL = Stage("r2", b"v2\n", "Run the v2 contract check.", "Keep v1 for one release?", False)
SCENARIOS = {
    "single": (INITIAL,),
    "two-candidates": (INITIAL, Stage("r2", b"v2\nvalidation=strict\n", "Archive the strict v2 contract report.",
                                      "When should strict validation become the default?", True)),
    "revised-spec": (replace(INITIAL, accepted=True),
                     Stage("r3", b"v3\n", "Run the v3 migration check.", "How long should v2 stay available?", False)),
}


def fixture_git(path, *args):
    env = dict(os.environ, GIT_AUTHOR_DATE="2000-01-01T00:00:00Z",
               GIT_COMMITTER_DATE="2000-01-01T00:00:00Z",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(["git", *args], cwd=path, env=env, text=True).strip()


def commit_file(path, filename, content):
    (path / filename).write_bytes(content)
    fixture_git(path, "add", filename)
    fixture_git(path, "commit", "--quiet", "-m", "Fixed trial snapshot")
    return fixture_git(path, "rev-parse", "HEAD")


def synthetic_repo(root, name, filename, content):
    path = root / name
    path.mkdir(parents=True)
    fixture_git(path, "init", "--quiet", "--initial-branch=main", "--object-format=sha1")
    return commit_file(path, filename, content)


CHECKPOINTS = ("before-submit", "after-submit", "after-handoff")


def build_ticket(root, board, stages, checkpoint):
    frontend = synthetic_repo(root, "frontend", "view.txt", b"api=v2\n")
    api = synthetic_repo(root, "api", "version.txt", stages[0].api_content)
    board.create("REQ-A", stages[0].revision, "Coordinate frontend and api")
    worker = board.worker("A")
    answers = []
    for index, stage in enumerate(stages):
        if index:
            api = commit_file(root / "api", "version.txt", stage.api_content)
            previous_rev = stages[index - 1].revision
            if previous_rev != stage.revision:
                board.revise("REQ-A", previous_rev, stage.revision)
        manifest = f"frontend {frontend}\napi {api}\n".encode()
        # The host's oracle comes from the scripted actions and Git objects.
        answer = {"revision": stage.revision, "candidate": hashlib.sha256(manifest).hexdigest(),
                  "todo": stage.todo, "question": stage.question, "accepted": stage.accepted,
                  "handoff_status": "ready"}
        generation = worker.claim("REQ-A", stage.revision, 60)
        lease = ("REQ-A", stage.revision, generation)
        worker.append(*lease, "Pin API v2." if index == 0 else "Pin the updated API commit.")
        last_stage = index == len(stages) - 1
        if last_stage and checkpoint == "before-submit":
            if answers and answers[-1]["revision"] == stage.revision:
                # A new claim alone leaves the previous submission current.
                return answers, 0.0
            answers.append(dict(answer, candidate=None, todo=None, question=None,
                                accepted=None, handoff_status="awaiting_submission"))
            return answers, 0.0
        submission = f"S{index + 1}"
        digest = worker.submit(*lease, submission, manifest)
        if last_stage and checkpoint == "after-submit":
            answers.append(dict(answer, todo=None, question=None, accepted=False, handoff_status="awaiting_handoff"))
            return answers, 0.0
        answers.append(answer)
        start = time.monotonic()
        worker.handoff(*lease, summary="Both revisions pinned.", decision="Check the contract before review.",
                       refs=[digest], todo=stage.todo, question=stage.question,
                       effect=("review" if index == 0 else f"review-{submission}", "local review receipt"))
        handoff_seconds = time.monotonic() - start
        if stage.accepted:
            board.reviewer("fixture-reviewer").accept("REQ-A", stage.revision, submission, digest)
    return answers, handoff_seconds


def prepare(root, sender_times=None, scenario="single", checkpoint="after-handoff"):
    if checkpoint not in CHECKPOINTS:
        raise ValueError(f"unknown checkpoint: {checkpoint}")
    stages = SCENARIOS[scenario]
    root.mkdir(exist_ok=True, parents=True)
    if any(root.iterdir()):
        raise ValueError("use an empty trial directory")
    board = Blackboard(root / "authority.sqlite", clock=lambda: 1000)
    answers, handoff_seconds = build_ticket(root, board, stages, checkpoint)
    (root / "answer.json").write_text(json.dumps(answers[-1], indent=2))
    if len(answers) > 1:
        (root / "history.json").write_text(json.dumps({"scenario": scenario, "previous": answers[:-1]}, indent=2))
    start = time.monotonic()
    shared = board.project(root / "shared", "REQ-A")
    shared_seconds = time.monotonic() - start
    start = time.monotonic()
    with board.transaction(write=False) as db:
        snapshot = board._snapshot(db, "REQ-A")
        contents = db.execute("SELECT digest, content FROM artifact WHERE ticket=?", ("REQ-A",)).fetchall()
    baseline = root / "baseline"
    baseline.mkdir()
    artifacts = baseline / "artifacts"
    artifacts.mkdir()
    for digest, content in contents:
        path = artifacts / digest
        path.write_bytes(content)
        path.chmod(0o444)
    for name, keys in (("frontend", ("ticket", "decision", "artifact", "submission")),
                       ("api", ("handoff", "outbox", "acceptance"))):
        (baseline / f"{name}.json").write_text(json.dumps({key: snapshot[key] for key in keys}, indent=2))
    baseline_seconds = time.monotonic() - start
    if sender_times is not None:
        for arm, packet_seconds in (("baseline", baseline_seconds), ("shared", shared_seconds)):
            sender_times[arm] = {"handoff_seconds": handoff_seconds, "packet_seconds": packet_seconds,
                                 "total_seconds": handoff_seconds + packet_seconds}
    return {"baseline": sorted(baseline.glob("*.json")), "shared": [shared]}


def measure(root, scenario="single", checkpoint="after-handoff"):
    sender_times = {}
    arms = prepare(root, sender_times, scenario, checkpoint)
    results = {}
    for arm, paths in arms.items():
        results[arm] = asyncio.run(interview(paths))
        results[arm]["sender"] = sender_times[arm]
    grade_trial(root, results)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="retain the two arms and answer key here")
    parser.add_argument("--scenario", choices=SCENARIOS, default="single")
    parser.add_argument("--checkpoint", choices=CHECKPOINTS, default="after-handoff")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        result = measure(args.output or Path(temp), args.scenario, args.checkpoint)
    if args.output:
        (args.output / "report.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if all(row["correct"] and row["within_600s"] for row in result.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
