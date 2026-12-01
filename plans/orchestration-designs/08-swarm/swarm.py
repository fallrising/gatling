"""Offline, tick-driven swarm experiment. Uses only Python's standard library."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import fcntl
import hashlib
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from time import perf_counter_ns


VERSION = "4.17.21"
WORK_UNITS = 6  # Executable worker loop bound, independent of the planner estimate.
SHARED = "shared/interface.json"


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(value, tmp, indent=2, sort_keys=True)
        tmp.write("\n")
    Path(tmp.name).replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def module_plan(tasks, owner):
    return [dict(task, owner=owner, path=f"{task['repo']}/package.json") for task in tasks]


def schedule(tasks, mode="tree", conflict=False):
    """Expand module assignments and order leaves deterministically by dependency."""
    if mode not in {"tree", "flat"} or not tasks:
        raise ValueError("expected tasks and a flat or tree planner")
    ids = set()
    for task in tasks:
        if any(not re.fullmatch(r"[a-zA-Z0-9_-]+", task[k]) for k in ("task_id", "repo")):
            raise ValueError("IDs must be simple names")
        if task["task_id"] in ids or not isinstance(task["deps"], list):
            raise ValueError("duplicate task or invalid dependency list")
        ids.add(task["task_id"])
    repos = sorted({t["repo"] for t in tasks})
    split = (len(repos) + 1) // 2
    groups = {"module-a": repos[:split], "module-b": repos[split:]}
    if mode == "tree":
        leaves = [leaf for owner, group in groups.items()
                  for leaf in module_plan([t for t in tasks if t["repo"] in group], owner)]
    else:
        leaves = module_plan(tasks, "root")
    by_id = {t["task_id"]: t for t in leaves}
    base = {t["path"]: {"lodash": "4.17.20"} for t in leaves}
    base[SHARED] = {"version": 1}
    if conflict:
        if not all(groups.values()):
            raise ValueError("conflict fixture needs two modules")
        for version, group in enumerate(groups.values(), start=2):
            next(t for t in leaves if t["repo"] in group)["requires"] = version

    ordered = []
    visited = set()
    owners = {}
    while len(ordered) < len(tasks):
        task = next((by_id[t["task_id"]] for t in tasks
                     if t["task_id"] not in visited and set(t["deps"]) <= visited), None)
        if task is None:
            raise ValueError("cyclic or missing dependency")
        ordered.append(task)
        visited.add(task["task_id"])
        for path in touched(task):
            path_owners = owners.setdefault(path, [])
            if task["owner"] not in path_owners:
                path_owners.append(task["owner"])
    return dict(mode=mode, contract_version=1, base_digest=digest(base),
                path_owner=owners, tasks=ordered, base=base)


def touched(task):
    return {task["path"], SHARED} if "requires" in task else {task["path"]}


def fixture(tree, tasks):
    """Check all submitted consumers against the same materialized interface."""
    for task in tasks:
        package = tree[task["path"]]
        if package.get("lodash") != VERSION:
            return False
        if "requires" in task and not (
            package.get("requires") == task["requires"] == tree[SHARED].get("version")
        ):
            return False
    return True


@dataclass
class TokenMeter:
    limit: int
    reserved: int = 0
    used: int = 0

    def reserve(self):
        # The coordinator alone owns this check-and-reserve before assigning a slot.
        if self.limit - self.reserved - self.used < WORK_UNITS:
            return False
        self.reserved += WORK_UNITS
        return True

    def consume(self):
        self.reserved -= 1
        self.used += 1

    def release(self, units):
        self.reserved -= units


def worker_tick(root, plan, task, units, crash):
    if task["task_id"] == crash and units == WORK_UNITS // 2:
        raise RuntimeError("injected worker crash")
    if units < WORK_UNITS:
        return
    package = {"lodash": VERSION}
    patch = {task["path"]: package}
    if "requires" in task:
        package["requires"] = task["requires"]
        patch[SHARED] = {"version": task["requires"]}
    if not fixture(plan["base"] | patch, [task]):
        raise ValueError("local fixture failed")
    write(root / "candidates" / task["task_id"] / "patch.json", patch)


def run_pool(root, plan, budget=100, cap=3, crash=None):
    if not 1 <= cap <= 3 or budget < 0:
        raise ValueError("expected 1..3 slots and a nonnegative budget")
    meter = TokenMeter(budget)
    active, completed, failed = {}, set(), {}
    tasks = plan["tasks"]
    samples = []
    stopped_at = None
    with ThreadPoolExecutor(max_workers=cap) as pool:
        while True:
            busy = set().union(*(touched(t) for t in tasks if t["task_id"] in active))
            for task in tasks:
                key = task["task_id"]
                if len(active) == cap or stopped_at is not None:
                    break
                if key in active or key in completed or key in failed:
                    continue
                if not set(task["deps"]) <= completed or touched(task) & busy:
                    continue
                if not meter.reserve():
                    # In-flight reservations can still return unused units after a crash.
                    if not active:
                        stopped_at = len(samples)
                    break
                active[key] = 0
                busy.update(touched(task))
            samples.append(list(active))
            if not active:
                break
            futures = {}
            for task in tasks:
                key = task["task_id"]
                if key in active:
                    active[key] += 1
                    meter.consume()
                    futures[key] = pool.submit(worker_tick, root, plan, task, active[key], crash)
            for key, future in futures.items():
                try:
                    future.result()
                except Exception as exc:
                    failed[key] = str(exc)
                    meter.release(WORK_UNITS - active.pop(key))
                else:
                    if active[key] == WORK_UNITS:
                        completed.add(key)
                        del active[key]
    return dict(completed=sorted(completed), failed=failed, stopped_at=stopped_at,
                budget=vars(meter), active_by_tick=samples)


def confirmed(root, record):
    name = record["submit_id"] + ".json"
    try:
        return read(root / "outbox" / name) == record and read(root / "results" / name) == record
    except (OSError, ValueError):
        return False


def export(root, record):
    """Local stand-in for an external service. Lookup and send share a stable ID."""
    receipt = root / "results" / (record["submit_id"] + ".json")
    entry = root / "outbox" / receipt.name
    try:
        if entry.exists():
            return confirmed(root, record)
        write(entry, record)
        if not receipt.exists():
            write(receipt, record)
        return read(receipt) == record
    except (OSError, ValueError):
        # A lost response is safe only when the service confirms the exact submission.
        return confirmed(root, record)


def read_outbox(root):
    """Snapshot every existing intent and its receipt before reading candidates."""
    outbox = {}
    for entry in sorted((root / "outbox").glob("*.json")):
        submit_id = entry.stem
        outbox[submit_id] = None
        try:
            intent = read(entry)
            receipt = read(root / "results" / entry.name)
        except (OSError, ValueError):
            continue
        if isinstance(intent, dict) and intent.get("submit_id") == submit_id and intent == receipt:
            outbox[submit_id] = intent
    return outbox


def eligible_candidates(plan, completed):
    # A missing writer holds a contested path. Its descendants must also wait.
    held = {}
    ready = []
    eligible_ids = set()
    writer_counts = Counter(path for task in plan["tasks"] for path in touched(task))
    for task in plan["tasks"]:
        if task["task_id"] not in completed:
            for path in touched(task):
                if writer_counts[path] > 1:
                    held.setdefault(path, []).append(task["task_id"])
    for task in plan["tasks"]:  # topological order
        if (task["task_id"] in completed and not touched(task).intersection(held)
                and eligible_ids.issuperset(task["deps"])):
            ready.append(task)
            eligible_ids.add(task["task_id"])
    return ready, held


def integrate(root):
    """A single integrator owns the report and outbox, including during recovery."""
    with (root / "integration.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _integrate(root)


def _integrate(root):
    start = perf_counter_ns()
    plan, pool = read(root / "schedule.json"), read(root / "pool.json")
    tree = dict(plan["base"])
    if digest(tree) != plan["base_digest"]:
        raise ValueError("base digest mismatch")
    ready, held = eligible_candidates(plan, set(pool["completed"]))
    outbox = read_outbox(root)
    records, writers, patches = {}, {}, {}
    candidate_errors = {}
    for task in ready:
        key = task["task_id"]
        path = f"candidates/{key}/patch.json"
        try:
            patch = read(root / path)
            if not isinstance(patch, dict) or set(patch) != touched(task):
                raise ValueError("expected a patch for the assigned paths")
            if not all(isinstance(value, dict) for value in patch.values()):
                raise ValueError("expected a JSON object at each patch path")
        except (OSError, ValueError) as exc:
            candidate_errors[key] = str(exc)
            continue
        patches[key] = patch
        tree.update(patch)
        for changed in patch:
            writers.setdefault(changed, []).append(key)
        submit_id = digest([plan["base_digest"], plan["contract_version"], key, patch])
        records[submit_id] = dict(task_id=key, submit_id=submit_id, patch_path=path,
                                  tokens_used=WORK_UNITS, accepted=None)
    passed = None if candidate_errors else fixture(tree, ready)
    conflicts = []
    rework = 0
    if passed is False:
        mark = perf_counter_ns()
        # Try each writer's interface on the assembled tree to identify which
        # consumers a serialized resolution would break. Keep both candidates.
        for path, keys in writers.items():
            if len(keys) < 2:
                continue
            alternatives = {}
            for key in keys:
                trial = tree | {path: patches[key][path]}
                alternatives[key] = [t["task_id"] for t in ready if not fixture(trial, [t])]
            conflicts.append(dict(path=path, tasks=keys, owners=plan["path_owner"][path],
                                  incompatible_consumers_by_writer=alternatives))
        rework = perf_counter_ns() - mark
    # A previous matching intent/receipt remains evidence of its original send.
    receipts = {sid: intent for sid, intent in outbox.items()
                if intent is not None and records.get(sid, intent) == intent}
    unknown = next((sid for sid in outbox if sid not in receipts), None)
    # An unreadable candidate cannot establish a different submission identity.
    changed = [] if candidate_errors else sorted(outbox.keys() - records.keys())
    if unknown is not None:
        status = "export_unknown"
    elif candidate_errors:
        status = "candidate_invalid"
    elif changed:
        status = "candidate_changed"
    elif not passed:
        status = "conflict"
    else:
        status = "complete"
        for submit_id, record in records.items():
            if submit_id in receipts:
                continue
            if not export(root, record):
                unknown = submit_id
                status = "export_unknown"
                break
            receipts[submit_id] = record
    task_order = {t["task_id"]: index for index, t in enumerate(plan["tasks"])}
    done = sorted(receipts.values(), key=lambda r: task_order.get(r["task_id"], len(task_order)))
    submitted = {r["task_id"] for r in done}
    pending = [t["task_id"] for t in plan["tasks"] if t["task_id"] not in submitted]
    if pending and status == "complete":
        status = "partial"
    report = dict(status=status, done=done, pending=pending, failed=pool["failed"],
                  budget=pool["budget"], stopped_at=pool["stopped_at"], conflicts=conflicts,
                  global_fixture=passed, held_paths=held, unknown_submit_id=unknown,
                  changed_submit_ids=changed,
                  timings_ns=dict(planning=plan["planning_ns"],
                                  integration=perf_counter_ns() - start - rework,
                                  conflict_rework=rework))
    if candidate_errors:
        report["candidate_errors"] = candidate_errors
    elif not changed:
        write(root / "results" / "assembled.json", tree)
    write(root / "results" / "integration-report.json", report)
    return report


def run(root, tasks, mode="tree", budget=100, conflict=False, crash=None):
    start = perf_counter_ns()
    plan = schedule(tasks, mode, conflict)
    plan["planning_ns"] = perf_counter_ns() - start
    root.mkdir(parents=True, exist_ok=False)
    write(root / "schedule.json", plan)
    write(root / "acceptance.json", {})
    write(root / "pool.json", run_pool(root, plan, budget, crash=crash))
    return integrate(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tasks", type=Path, default=Path(__file__).with_name("tasks.jsonl"))
    parser.add_argument("--mode", choices=["flat", "tree"], default="tree")
    parser.add_argument("--budget", type=int, default=100)
    parser.add_argument("--conflict", action="store_true")
    parser.add_argument("--crash", metavar="TASK_ID")
    parser.add_argument("--resume-integration", action="store_true")
    args = parser.parse_args()
    if args.resume_integration:
        report = integrate(args.output)
    else:
        tasks = [json.loads(line) for line in args.tasks.read_text().splitlines() if line.strip()]
        report = run(args.output, tasks, args.mode, args.budget, args.conflict, args.crash)
    print(json.dumps({k: report[k] for k in ("status", "pending", "budget", "failed")}))
    return int(report["status"] in {"conflict", "export_unknown", "candidate_changed", "candidate_invalid"})


if __name__ == "__main__":
    raise SystemExit(main())
