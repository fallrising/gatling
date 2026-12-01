"""Run from simulator/ with python3 -m board_assistant.replay."""

import argparse
import json
import multiprocessing
import tempfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path

from . import coordinator, intake, publication, store


def source_start(db):
    store.initialize(db)
    store.seed(db)


def ask(db, issue, at):
    return store.comment(db, 17, issue, "issue", issue, 53, "/ask-grok 核對 AC2", at)


def invoke(path, function, args, kwargs):
    with closing(store.connect(path)) as db:
        return function(db, *args, **kwargs)


def replay(path, events):
    # Each role owns an OS process. Both workers may contend for any available request.
    with ExitStack() as stack:

        def role():
            pool = stack.enter_context(
                ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn"))
            )
            return lambda fn, *args, **kw: pool.submit(invoke, path, fn, args, kw)

        source, receiver, publisher = role(), role(), role()
        workers = [role(), role()]
        source(source_start).result()
        receiver(intake.scan, 0).result()

        def run_workers(start):
            pending = [w(coordinator.claim, start) for w in workers]
            jobs = [f.result() for f in pending]
            for w, job in zip(workers, jobs):
                if job:
                    w(coordinator.finish, job, start + 2).result()

        first = source(ask, 101, 10).result()
        if events:
            receiver(intake.deliver, first, 11, verified=True).result()
            run_workers(11)
        source(ask, 102, 20).result()  # delivery deliberately lost
        receiver(intake.scan, 60).result()
        run_workers(61)  # fixed scan cost: one simulated second
        for issue in (101, 102):
            key = store.encode([17, "issue", issue, 53])
            draft = publisher(publication.review, key).result()
            if draft and publisher(publication.approve, draft, 90).result():
                publisher(publication.publish, key, 91).result()
        receiver(intake.scan, 120, full=True).result()
        run_workers(121)

        return publisher(observe_terminal, 180).result()


def observe_terminal(db, now):
    """At the scheduled deadline, look up publications without granting another submission."""
    for row in db.execute("SELECT key FROM publications ORDER BY key").fetchall():
        publication.readback(db, row["key"], now)
    with store.transaction(db):
        store.count(db, "source_reads")
        sources = db.execute(f"""SELECT h.* FROM ({store.LATEST_HISTORY}) h JOIN configured c USING(card)
            WHERE h.kind='comment' ORDER BY h.entity""").fetchall()
        latency, unknown = [], []
        public_replies = 0
        for row in sources:
            if json.loads(row["data"])["author"] == "board-bot":
                public_replies += 1
                continue
            card = store.read_card(db, row["card"])
            if not intake.eligible(db, row, card):
                continue
            r = db.execute(
                """SELECT r.state,d.created,d.digest,a.at,p.confirmed,p.permalink
                FROM requests r LEFT JOIN publications p USING(key)
                LEFT JOIN drafts d ON d.key=r.key AND d.generation=coalesce(p.generation,r.generation)
                LEFT JOIN approvals a ON a.key=d.key AND a.generation=d.generation WHERE r.key=?""",
                (row["entity"],),
            ).fetchone()
            state = r["state"] if r else "unseen"
            if state != "answered":
                unknown.append(row["entity"])
            latency.append(
                {
                    "key": json.loads(row["entity"]),
                    "state": state,
                    "draft_digest": r["digest"] if r else None,
                    "mention_to_draft": elapsed(row["at"], r["created"]) if r else None,
                    "draft_to_approval": elapsed(r["created"], r["at"]) if r else None,
                    "approval_to_readback": elapsed(r["at"], r["confirmed"]) if r else None,
                    "permalink": r["permalink"] if r else None,
                }
            )
        result = {
            "observed_until": now,
            "latency": latency,
            "metrics": dict(db.execute("SELECT * FROM metrics")),
            "private_counts": store.summary(db)["counts"],
            "human_approvals": db.execute("SELECT count(*) FROM approvals").fetchone()[0],
            "reservations": db.execute("SELECT count(*) FROM publications").fetchone()[0],
            "public_replies": public_replies,
            "unknown_requests": unknown,
        }
        db.execute(
            "CREATE TABLE IF NOT EXISTS replay_observations(at INTEGER PRIMARY KEY, result TEXT NOT NULL)"
        )
        db.execute("INSERT INTO replay_observations VALUES (?,?)", (now, store.encode(result)))
        return result


def elapsed(start, end):
    return None if start is None or end is None else end - start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, help="retain the two new fixture databases here")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        directory = args.directory or Path(temp)
        directory.mkdir(exist_ok=True, parents=True)
        results = {
            arm: replay(directory / (arm + ".sqlite"), events)
            for arm, events in (("poll", False), ("poll_and_event", True))
        }
        print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
