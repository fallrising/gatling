"""Local supervisor protocol. Hand only the assigned role handle to each fixture."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3


SCHEMA = """
CREATE TABLE config(max_depth INTEGER NOT NULL);
CREATE TABLE nodes(
    id TEXT PRIMARY KEY, parent_id TEXT REFERENCES nodes, depth INTEGER NOT NULL,
    budget_tokens INTEGER NOT NULL, spent INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'open',
    acceptance_ref TEXT
);
CREATE TABLE delegates(
    request_id TEXT PRIMARY KEY, payload TEXT NOT NULL, result TEXT NOT NULL
);
CREATE TABLE jobs(
    id TEXT PRIMARY KEY, node TEXT NOT NULL REFERENCES nodes, worker TEXT NOT NULL,
    brief TEXT NOT NULL, writable_scope TEXT NOT NULL, base TEXT NOT NULL,
    expected_output TEXT NOT NULL, acceptance_ref TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0, accepted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE candidates(
    job TEXT NOT NULL REFERENCES jobs, revision INTEGER NOT NULL,
    output TEXT NOT NULL, cost INTEGER NOT NULL, PRIMARY KEY(job, revision)
);
CREATE TABLE reviews(
    id INTEGER PRIMARY KEY, job TEXT NOT NULL, revision INTEGER NOT NULL,
    verdict TEXT, notes TEXT, UNIQUE(job, revision),
    FOREIGN KEY(job, revision) REFERENCES candidates
);
"""


class ProtocolError(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise ProtocolError(code)


def positive(n):
    return type(n) is int and n > 0


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


@contextmanager
def transaction(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()  # An exception rolls back every write in the transaction.


def node(db, task):
    row = db.execute("SELECT * FROM nodes WHERE id=?", (task,)).fetchone()
    require(row, "UNKNOWN_TASK")
    return row


def available(db, row):
    reserved, = db.execute("SELECT coalesce(sum(budget_tokens),0) FROM nodes WHERE parent_id=?",
                           (row["id"],)).fetchone()
    return row["budget_tokens"] - row["spent"] - reserved


def delegate(path, parent, request_id, budget, acceptance_ref, expected_version, prompt):
    require(isinstance(request_id, str) and request_id and positive(budget)
            and acceptance_ref, "INVALID_REQUEST")
    payload = encode(dict(parent_id=parent, budget=budget, acceptance_ref=acceptance_ref, prompt=prompt))
    with transaction(path) as db:
        prior = db.execute("SELECT * FROM delegates WHERE request_id=?", (request_id,)).fetchone()
        if prior:
            require(prior["payload"] == payload, "REQUEST_CONFLICT")
            return json.loads(prior["result"])
        row = node(db, parent)
        depth = row["depth"] + 1
        limit, = db.execute("SELECT max_depth FROM config").fetchone()
        result = {"depth": depth}
        if depth > limit:
            result["error"] = "DEPTH_EXCEEDED"
        elif row["state"] == "closed":
            result["error"] = "TASK_CLOSED"
        elif row["version"] != expected_version:
            # Retryable conflict. The caller must reread the parent.
            raise ProtocolError("VERSION_CONFLICT")
        elif budget > available(db, row):
            result["error"] = "BUDGET_EXCEEDED"
        else:
            task = "task-" + request_id
            db.execute("INSERT INTO nodes(id,parent_id,depth,budget_tokens,acceptance_ref) VALUES(?,?,?,?,?)",
                       (task, parent, depth, budget, acceptance_ref))
            db.execute("UPDATE nodes SET version=version+1 WHERE id=?", (parent,))
            result["task_id"] = task
        db.execute("INSERT INTO delegates VALUES(?,?,?)", (request_id, payload, encode(result)))
        return result


class Supervisor:
    def __init__(self, path):
        self.path = Path(path)

    @classmethod
    def initialize(cls, path, budget=1000, max_depth=2):
        require(positive(budget) and type(max_depth) is int and max_depth >= 0, "INVALID_LIMIT")
        with transaction(path) as db:
            for statement in SCHEMA.strip().split(";"):
                if statement.strip():
                    db.execute(statement)
            db.execute("INSERT INTO config VALUES(?)", (max_depth,))
            db.execute("INSERT INTO nodes(id,depth,budget_tokens) VALUES('root',0,?)", (budget,))
        return cls(path)

    def inspect(self, task="root"):
        with transaction(self.path) as db:
            row = node(db, task)
            return dict(row, remaining=available(db, row))

    def create_subtask(self, request_id, budget, acceptance_ref, expected_version):
        return delegate(self.path, "root", request_id, budget, acceptance_ref, expected_version, "")

    def assign(self, task, job, worker, *, brief, writable_scope, base, expected_output, acceptance_ref):
        require(worker not in ("supervisor", "reviewer") and
                all(isinstance(v, str) and v.strip() for v in
                    (job, worker, brief, writable_scope, base, expected_output, acceptance_ref)), "INVALID_BRIEF")
        with transaction(self.path) as db:
            row = node(db, task)
            require(row["state"] != "closed", "TASK_CLOSED")
            require(task == "root" or row["acceptance_ref"] == acceptance_ref, "WRONG_ACCEPTANCE")
            db.execute("INSERT INTO jobs(id,node,worker,brief,writable_scope,base,expected_output,acceptance_ref)"
                       " VALUES(?,?,?,?,?,?,?,?)",
                       (job, task, worker, brief, writable_scope, base, expected_output, acceptance_ref))
        return Worker(self.path, job, worker)

    def queue_review(self, job, revision):
        with transaction(self.path) as db:
            require(db.execute("SELECT 1 FROM jobs WHERE id=? AND revision=? AND revision>0",
                               (job, revision)).fetchone(), "STALE_CANDIDATE")
            db.execute("INSERT INTO reviews(job,revision) VALUES(?,?) ON CONFLICT(job,revision) DO NOTHING",
                       (job, revision))
            return db.execute("SELECT id FROM reviews WHERE job=? AND revision=?", (job, revision)).fetchone()[0]

    def accept(self, review_id):
        with transaction(self.path) as db:
            review = db.execute("SELECT r.*, j.node, j.revision AS current FROM reviews r JOIN jobs j"
                                " ON r.job=j.id WHERE r.id=?", (review_id,)).fetchone()
            require(review, "UNKNOWN_REVIEW")
            require(review["revision"] == review["current"], "STALE_CANDIDATE")
            require(review["verdict"] == "pass", "REVIEW_NOT_PASSED")
            db.execute("UPDATE jobs SET accepted=1 WHERE id=?", (review["job"],))
            task = review["node"]
            while task != "root" and ready(db, task):
                db.execute("UPDATE nodes SET state='closed' WHERE id=?", (task,))
                task = node(db, task)["parent_id"]

    def finish_root(self):
        with transaction(self.path) as db:
            require(ready(db, "root"), "WORK_OPEN")
            db.execute("UPDATE nodes SET state='closed' WHERE id='root'")


def ready(db, task):
    jobs = db.execute("SELECT accepted FROM jobs WHERE node=?", (task,)).fetchall()
    children = db.execute("SELECT state FROM nodes WHERE parent_id=?", (task,)).fetchall()
    has_work = bool(jobs or (task == "root" and children))
    return has_work and all(j[0] for j in jobs) and all(c[0] == "closed" for c in children)


class Worker:
    def __init__(self, path, job, actor):
        self.path, self.job, self.actor = path, job, actor

    def _assignment(self, db):
        row = db.execute("SELECT * FROM jobs WHERE id=? AND worker=?", (self.job, self.actor)).fetchone()
        require(row, "NOT_ASSIGNED")
        return row

    def assignment(self):
        with transaction(self.path) as db:
            return dict(self._assignment(db))

    def request_delegate(self, prompt, *, request_id, budget, acceptance_ref, expected_version):
        task = self.assignment()["node"]
        require(task != "root", "SUPERVISOR_ONLY")
        return delegate(self.path, task, request_id, budget, acceptance_ref, expected_version, prompt)

    def run_worker(self, revision, output, cost):
        require(positive(revision) and positive(cost), "INVALID_SUBMISSION")
        content = encode(output)
        with transaction(self.path) as db:
            job = self._assignment(db)
            prior = db.execute("SELECT output,cost FROM candidates WHERE job=? AND revision=?",
                               (self.job, revision)).fetchone()
            if prior:
                require(tuple(prior) == (content, cost), "REVISION_CONFLICT")
                return revision
            row = node(db, job["node"])
            require(not job["accepted"] and row["state"] != "closed", "TASK_CLOSED")
            require(revision == job["revision"] + 1, "REVISION_CONFLICT")
            require(cost <= available(db, row), "BUDGET_EXCEEDED")
            db.execute("UPDATE nodes SET spent=spent+?,version=version+1 WHERE id=?", (cost, row["id"]))
            db.execute("INSERT INTO candidates VALUES(?,?,?,?)", (self.job, revision, content, cost))
            db.execute("UPDATE jobs SET revision=? WHERE id=?", (revision, self.job))
            if row["id"] != "root":
                refresh_state(db, row["id"])
        return revision


def refresh_state(db, task):
    failed = db.execute("SELECT 1 FROM jobs j JOIN reviews r ON j.id=r.job AND j.revision=r.revision"
                        " WHERE j.node=? AND r.verdict='fail'", (task,)).fetchone()
    db.execute("UPDATE nodes SET state=? WHERE id=?", ("needs_work" if failed else "open", task))


class Reviewer:
    def __init__(self, path):
        self.path = path

    def candidate(self, review_id):
        with transaction(self.path) as db:
            row = db.execute("SELECT r.job,r.revision,j.acceptance_ref,c.output FROM reviews r JOIN jobs j"
                             " ON j.id=r.job JOIN candidates c ON c.job=r.job AND c.revision=r.revision"
                             " WHERE r.id=?", (review_id,)).fetchone()
            require(row, "UNKNOWN_REVIEW")
            return dict(row, output=json.loads(row["output"]))

    def submit_review(self, review_id, verdict, notes):
        require(verdict in ("pass", "fail") and isinstance(notes, str) and notes.strip(), "INVALID_REVIEW")
        with transaction(self.path) as db:
            row = db.execute("SELECT r.*,j.revision AS current,j.node FROM reviews r JOIN jobs j"
                             " ON j.id=r.job WHERE r.id=?", (review_id,)).fetchone()
            require(row, "UNKNOWN_REVIEW")
            if row["verdict"] is not None:
                require((verdict, notes) == (row["verdict"], row["notes"]), "REVIEW_CONFLICT")
                return
            require(row["current"] == row["revision"], "STALE_CANDIDATE")
            db.execute("UPDATE reviews SET verdict=?,notes=? WHERE id=?", (verdict, notes, review_id))
            if row["node"] != "root":
                refresh_state(db, row["node"])
