"""Local bounded DAG experiment (POSIX, Python standard library)."""

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
import graphlib
import hashlib
import json
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys

from fake_cli import write_json

LIMIT = 2
TIMEOUT = 5
FAKE_CLI = Path(__file__).with_name("fake_cli.py").resolve()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError(f"invalid identifier: {value!r}")
    return value


@dataclass(frozen=True)
class Node:
    id: str
    deps: tuple
    argv: tuple


@dataclass(frozen=True)
class Plan:
    nodes: tuple
    order: tuple
    graphHash: str


def build(path):
    graph = json.loads(Path(path).read_text())
    if not isinstance(graph, dict) or set(graph) != {"nodes"}:
        raise ValueError("graph must contain nodes")
    raw = graph["nodes"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 12:
        raise ValueError("graph needs 1..12 nodes")
    nodes = []
    for row in raw:
        if not isinstance(row, dict) or set(row) != {"id", "deps", "argv"}:
            raise ValueError("expected id, deps and argv")
        node_id = identifier(row["id"])
        deps, argv = row["deps"], row["argv"]
        if not isinstance(deps, list):
            raise ValueError("deps must be an array")
        deps = sorted(identifier(dep) for dep in deps)
        if len(set(deps)) != len(deps):
            raise ValueError(f"duplicate dependency on {node_id}")
        if not isinstance(argv, list) or len(argv) != 2 or argv[0] != "fake" or argv[1] not in ("ok", "fail", "timeout"):
            raise ValueError("argv must be [fake, ok|fail|timeout]")
        nodes.append(Node(node_id, tuple(deps), tuple(argv)))
    ids = {node.id for node in nodes}
    if len(ids) != len(nodes):
        raise ValueError("duplicate node id")
    if any(set(node.deps) - ids for node in nodes):
        raise ValueError("unknown dependency")
    try:
        order = tuple(graphlib.TopologicalSorter({n.id: n.deps for n in nodes}).static_order())
    except graphlib.CycleError as exc:
        raise ValueError(f"cycle: {exc.args[1]}") from exc
    canonical = json.dumps([vars(n) for n in nodes], sort_keys=True, separators=(",", ":"))
    return Plan(tuple(nodes), order, hashlib.sha256(canonical.encode()).hexdigest())


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


@contextmanager
def coordinator(folder):
    # Children keep this lock alive if the coordinator dies during a call.
    with (folder / "coordinator.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("coordinator busy") from exc
        yield lock.fileno()


def connect(folder, create=False):
    mode = "rwc" if create else "rw"
    url = (folder / "state.sqlite").resolve().as_uri() + "?mode=" + mode
    return sqlite3.connect(url, uri=True, isolation_level=None)


def initialize(db, run_id, plan, policy):
    with transaction(db):
        db.execute("CREATE TABLE IF NOT EXISTS run(id TEXT PRIMARY KEY, graphHash TEXT, policy TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS step(runId TEXT, nodeId TEXT, state TEXT,
                   attempt INTEGER, detail TEXT, PRIMARY KEY(runId,nodeId))""")
        db.execute("CREATE TABLE IF NOT EXISTS accept(runId TEXT PRIMARY KEY, owner TEXT)")
        if db.execute("SELECT 1 FROM run").fetchone():
            raise ValueError("existing run: use resume")
        db.execute("INSERT INTO run VALUES(?,?,?)", (run_id, plan.graphHash, policy))
        db.executemany("INSERT INTO step VALUES(?,?,'pending',0,NULL)",
                       [(run_id, n.id) for n in plan.nodes])


def states(db, run_id):
    return {node: state for node, state in db.execute(
        "SELECT nodeId,state FROM step WHERE runId=?", (run_id,))}


def claim(db, run_id, plan, policy):
    with transaction(db):
        current = states(db, run_id)
        can_launch = "waiting" not in current.values() and list(current.values()).count("running") < LIMIT
        by_id = {node.id: node for node in plan.nodes}
        order = plan.order if policy == "dag" else by_id
        for node_id in order:
            node = by_id[node_id]
            if policy == "list" and current[node.id] == "running":
                return None
            if current[node.id] != "pending":
                continue
            deps = [current[dep] for dep in node.deps]
            if policy == "dag" and any(state in ("failed", "skipped") for state in deps):
                db.execute("UPDATE step SET state='skipped' WHERE runId=? AND nodeId=? AND state='pending'",
                           (run_id, node.id))
                current[node.id] = "skipped"
                continue
            if not can_launch or (policy == "dag" and any(state != "succeeded" for state in deps)):
                continue
            attempt = db.execute("""UPDATE step SET state='running', attempt=attempt+1, detail=NULL
                WHERE runId=? AND nodeId=? AND state='pending' RETURNING attempt""",
                                 (run_id, node.id)).fetchone()
            if attempt:
                return node, attempt[0]
        return None


def finish(db, run_id, node_id, attempt, result, detail=None):
    if result not in ("succeeded", "failed", "waiting"):
        raise ValueError("invalid result")
    return db.execute("""UPDATE step SET state=?,detail=?
        WHERE runId=? AND nodeId=? AND attempt=? AND state='running'""",
                      (result, detail, run_id, node_id, attempt)).rowcount == 1


def receipt_path(folder, node_id, attempt):
    return folder / f"{node_id}.{attempt}.result.json"


def reconcile(db, folder, run_id, node_id, attempt):
    try:
        record = json.loads(receipt_path(folder, node_id, attempt).read_text())
        if type(record["attempt"]) is not int or (record["runId"], record["nodeId"], record["attempt"]) != (run_id, node_id, attempt):
            raise ValueError("receipt identity mismatch")
        if record["result"] not in ("succeeded", "failed", "timeout"):
            raise ValueError("invalid receipt result")
        result = record["result"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return finish(db, run_id, node_id, attempt, "waiting", str(exc))
    if result == "timeout":
        return finish(db, run_id, node_id, attempt, "waiting", "timeout")
    return finish(db, run_id, node_id, attempt, result)


def invoke(folder, run_id, node, attempt, lock_fd):
    args = [sys.executable, str(FAKE_CLI), str(folder), run_id, node.id, str(attempt), *node.argv]
    try:
        process = subprocess.run(args, timeout=TIMEOUT, pass_fds=(lock_fd,), check=False)
        if process.returncode != -signal.SIGALRM:
            return
    except subprocess.TimeoutExpired:
        pass  # subprocess.run has killed and reaped the child.
    write_json(receipt_path(folder, node.id, attempt), dict(
        runId=run_id, nodeId=node.id, attempt=attempt, result="timeout"))


def execute(root, run_id, plan, policy=None):
    folder = root / identifier(run_id)
    if policy is not None:
        if policy not in ("list", "dag"):
            raise ValueError("unknown release rule")
        folder.mkdir(parents=True, exist_ok=True)
    with coordinator(folder) as lock_fd, closing(connect(folder, policy is not None)) as db:
        if policy is not None:
            initialize(db, run_id, plan, policy)
        version = db.execute("SELECT graphHash,policy FROM run WHERE id=?", (run_id,)).fetchone()
        if not version or version[0] != plan.graphHash:
            raise ValueError("graphHash mismatch")
        for node_id, attempt in db.execute(
                "SELECT nodeId,attempt FROM step WHERE runId=? AND state='running'", (run_id,)).fetchall():
            reconcile(db, folder, run_id, node_id, attempt)
        active = {}
        with ThreadPoolExecutor(max_workers=LIMIT) as workers:
            while True:
                while len(active) < LIMIT:
                    work = claim(db, run_id, plan, version[1])
                    if work is None:
                        break
                    node, attempt = work
                    task = workers.submit(invoke, folder, run_id, node, attempt, lock_fd)
                    active[task] = (node.id, attempt)
                if not active:
                    break
                completed, _ = wait(active, return_when=FIRST_COMPLETED)
                for task in completed:
                    task.result()
                    node_id, attempt = active.pop(task)
                    reconcile(db, folder, run_id, node_id, attempt)
        return status(db, run_id)


def status(db, run_id):
    steps = db.execute("SELECT nodeId,state,attempt,detail FROM step WHERE runId=? ORDER BY nodeId", (run_id,))
    owner = db.execute("SELECT owner FROM accept WHERE runId=?", (run_id,)).fetchone()
    return dict(steps={n: dict(state=s, attempt=a, detail=d) for n, s, a, d in steps},
                owner=owner[0] if owner else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("build", "run", "resume", "status", "accept", "confirm"):
        command = commands.add_parser(name)
        if name in ("build", "run", "resume"):
            command.add_argument("graph", type=Path)
        if name != "build":
            command.add_argument("root", type=Path)
            command.add_argument("run_id", type=identifier)
        if name == "run":
            command.add_argument("--policy", choices=("dag", "list"), default="dag")
        if name == "accept":
            command.add_argument("owner", type=identifier)
        if name == "confirm":
            command.add_argument("node", type=identifier)
            command.add_argument("attempt", type=int)
            command.add_argument("decision", choices=("succeeded", "failed", "retry"))
    args = parser.parse_args()
    if args.action == "build":
        plan = build(args.graph)
        result = dict(graphHash=plan.graphHash, order=plan.order, nodes=[vars(n) for n in plan.nodes])
    elif args.action in ("run", "resume"):
        result = execute(args.root, args.run_id, build(args.graph), getattr(args, "policy", None))
    else:
        folder = args.root / args.run_id
        with closing(connect(folder)) as db:
            if args.action != "status":
                with coordinator(folder), transaction(db):
                    if args.action == "confirm":
                        state = "pending" if args.decision == "retry" else args.decision
                        changed = db.execute("""UPDATE step SET state=?,detail='manual confirmation'
                            WHERE runId=? AND nodeId=? AND attempt=? AND state='waiting'""",
                                             (state, args.run_id, args.node, args.attempt)).rowcount
                        if not changed:
                            raise ValueError("no matching waiting attempt")
                    else:
                        current = set(states(db, args.run_id).values())
                        if not current or current - {"succeeded", "failed", "skipped"}:
                            raise ValueError("run has unfinished steps")
                        previous = db.execute("SELECT owner FROM accept WHERE runId=?", (args.run_id,)).fetchone()
                        if previous and previous[0] != args.owner:
                            raise ValueError("run already accepted by another owner")
                        db.execute("INSERT OR IGNORE INTO accept VALUES(?,?)", (args.run_id, args.owner))
            result = status(db, args.run_id)
    print(json.dumps(result, ensure_ascii=False))
    if args.action in ("run", "resume") and any(s["state"] != "succeeded" for s in result["steps"].values()):
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, sqlite3.Error, OSError) as exc:
        sys.exit(str(exc))
