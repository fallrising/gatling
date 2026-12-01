"""Run both synthetic arms and export rebuildable protocol records."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from supervisor import Supervisor, Reviewer, encode, transaction


# One immutable workload for both arms. Cost is synthetic worker steps.
FIXTURES = (
    ("inventory", "列出 X 的直接依賴", "deps.json", 200, [(200, {"deps": ["cache", "db"]})]),
    ("patch", "回報 patch 影響的呼叫端", "callers.json", 300, [(300, {"callers": ["cli", "api"]})]),
    ("summary", "摘要需回歸測試的入口", "summary.json", 500, [
        (250, {"entrypoints": ["cli"]}), (250, {"entrypoints": ["api", "cli"]})]),
)

# A separate reviewer fixture owns the oracle and reads the queued artifact.
RUBRIC = {"inventory": ("deps", ["cache", "db"]), "patch": ("callers", ["api", "cli"]),
          "summary": ("entrypoints", ["api", "cli"])}


def judge(candidate):
    key, required = RUBRIC[candidate["acceptance_ref"]]
    output = candidate["output"]
    if not isinstance(output, dict):
        return "fail", f"輸出應為 JSON 物件，並以 {key} 欄位提供字串陣列"
    values = output.get(key)
    if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
        return "fail", f"{key} 應為字串陣列"
    if sorted(values) == required:
        return "pass", f"{key} 符合清單"
    return "fail", f"{key} 預期 {required}，實得 {values}"


def write_view(path, content):
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as tmp:
        tmp.write(content)
    Path(tmp.name).replace(path)


def export(path):
    """Serialize exports against other writers. Rerun after an interrupted export."""
    dest = path.parent
    with transaction(path) as db:
        nodes = [dict(r) for r in db.execute("SELECT * FROM nodes ORDER BY rowid")]
        root = dict(nodes[0], max_depth=db.execute("SELECT max_depth FROM config").fetchone()[0])
        events = [dict(request_id=r["request_id"], **json.loads(r["payload"]), **json.loads(r["result"]))
                  for r in db.execute("SELECT * FROM delegates ORDER BY rowid")]
        reviews = [dict(r) for r in db.execute("SELECT * FROM reviews ORDER BY id")]
        write_view(dest / "supervisor_root.json", encode(root) + "\n")
        write_view(dest / "task_tree.ndjson", "".join(encode(n) + "\n" for n in nodes))
        write_view(dest / "delegate_log.ndjson", "".join(encode(e) + "\n" for e in events))
        write_view(dest / "review_queue.json", encode(reviews) + "\n")
        for r in db.execute("SELECT c.rowid,c.*,j.node,j.worker,j.brief,j.writable_scope,j.base,"
                            "j.expected_output,j.acceptance_ref FROM candidates c JOIN jobs j ON j.id=c.job"):
            out = dict(r, output=json.loads(r["output"]))
            filename = f"candidate-{out.pop('rowid')}.json"
            write_view(dest / "worker_outbox" / filename, encode(out) + "\n")


def run_arm(directory, delegated):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "state.sqlite"
    control = Supervisor.initialize(path)
    reviewer = Reviewer(path)
    workers = {}
    for job, brief, target, budget, _ in FIXTURES:
        task, actor = "root", "single-worker"
        if delegated:
            task = control.create_subtask(job, budget, job, control.inspect()["version"])["task_id"]
            actor = f"worker-{job}"
        workers[job] = control.assign(task, job, actor, brief=brief, writable_scope=target,
                                      base="module-x@fixture-1", expected_output=target, acceptance_ref=job)
    results = []
    for job, _, _, _, outputs in FIXTURES:
        worker = workers[job]
        for revision, (cost, output) in enumerate(outputs, 1):
            worker.run_worker(revision, output, cost)
            receipt = control.queue_review(job, revision)
            candidate = reviewer.candidate(receipt)
            verdict, notes = judge(candidate)
            reviewer.submit_review(receipt, verdict, notes)
            if verdict == "pass":
                control.accept(receipt)
            results.append(dict(job=job, revision=revision, steps=cost, verdict=verdict, notes=notes,
                                candidate_sha256=hashlib.sha256(encode(candidate).encode()).hexdigest()))
            if verdict == "pass":
                break
    control.finish_root()
    export(path)
    accepted = sum(r["verdict"] == "pass" for r in results)
    steps = sum(r["steps"] for r in results)
    return dict(first_pass=sum(r["verdict"] == "pass" and r["revision"] == 1 for r in results),
                jobs=len(FIXTURES), accepted=accepted, rework=sum(r["revision"] > 1 for r in results),
                steps=steps, steps_per_accept=steps / accepted if accepted else None,
                reviews=len(results), root_state=control.inspect()["state"], attempts=results)


def compare(directory):
    arms = {name: run_arm(directory / name, flag) for name, flag in (("baseline", False), ("bounded", True))}
    write_view(directory / "comparison.json", json.dumps(arms, indent=2, ensure_ascii=False) + "\n")
    return arms


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--compare", type=Path, help="directory for a fresh pair of runs")
    mode.add_argument("--export", type=Path, help="existing state.sqlite to re-export")
    args = parser.parse_args()
    if args.export:
        if not args.export.is_file():
            parser.error("state.sqlite does not exist")
        export(args.export)
    else:
        for name, result in compare(args.compare).items():
            print(name, encode({k: v for k, v in result.items() if k != "attempts"}))
