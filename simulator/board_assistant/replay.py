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

    with closing(store.connect(path)) as db:
        times = db.execute("""SELECT h.entity AS key,h.at AS source_time,r.state,d.created,a.at,p.confirmed,p.permalink
            FROM history h LEFT JOIN requests r ON r.key=h.entity
            LEFT JOIN drafts d ON d.key=r.key AND d.generation=r.generation
            LEFT JOIN approvals a ON a.key=d.key AND a.generation=d.generation
            LEFT JOIN publications p ON p.key=r.key
            WHERE h.kind='comment' AND json_extract(h.data,'$.author')='developer' ORDER BY h.entity""").fetchall()
        latency = []
        for r in times:
            latency.append(
                {
                    "key": json.loads(r["key"]),
                    "mention_to_draft": elapsed(r["source_time"], r["created"]),
                    "draft_to_approval": elapsed(r["created"], r["at"]),
                    "approval_to_readback": elapsed(r["at"], r["confirmed"]),
                    "permalink": r["permalink"],
                }
            )
        return {
            "observed_until": 180,
            "latency": latency,
            "metrics": dict(db.execute("SELECT * FROM metrics")),
            "private_counts": store.summary(db)["counts"],
            "human_approvals": db.execute("SELECT count(*) FROM approvals").fetchone()[0],
            "reservations": db.execute("SELECT count(*) FROM publications").fetchone()[0],
            "public_replies": db.execute("SELECT count(*) FROM replies").fetchone()[0],
            "unknown_requests": [r["key"] for r in times if r["state"] != "answered"],
        }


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
