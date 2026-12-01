"""Replay the same two virtual days with a fixed poll clock or arrival-triggered runs."""
from collections import Counter, deque
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from durable import database, init, run, wake

DAYS_MINUTES = 2 * 24 * 60
MAX_RUNS = 40
HERE = Path(__file__).parent


def replay(root, traces, source):
    init(root)
    arrivals = sorted((minute, trace["event"], trace["ticket"], trace["fault"] if i == 0 else "none")
                      for trace in traces for i, minute in enumerate(trace["arrivals"]))
    if source == "poll":
        triggers = range(72, DAYS_MINUTES + 1, 72)
    elif source == "enqueue":
        triggers = [arrival[0] for arrival in arrivals]
    else:
        raise ValueError(source)

    pending = deque(arrivals)
    ready = deque()
    outcomes = Counter()
    latency = {}
    receipts = []
    first = {trace["event"]: trace["arrivals"][0] for trace in traces}
    for minute in triggers:
        if sum(outcomes.values()) >= MAX_RUNS:
            raise RuntimeError("run budget exhausted")
        while pending and pending[0][0] <= minute:
            _, event, ticket, fault = pending.popleft()
            wake(root, event, ticket)
            ready.append((event, fault))
        event, fault = ready.popleft() if ready else ("", "none")
        outcome = run(root, event, fault)
        outcomes[outcome] += 1
        if event:
            receipts.append([minute, event, outcome])
            with database(root / "local") as conn:
                consumed = conn.execute("SELECT consumed FROM inbox WHERE eventId=?", (event,)).fetchone()[0]
            if consumed:
                latency.setdefault(event, minute - first[event])
    if ready or pending:
        raise RuntimeError("unprocessed deliveries at end of schedule")
    with database(root / "receiver") as conn:
        effects = conn.execute("SELECT count(*) FROM effect").fetchone()[0]
        applies = conn.execute("SELECT count(*) FROM call WHERE operation='apply'").fetchone()[0]
    with database(root / "local") as conn:
        states = dict(conn.execute("SELECT status, count(*) FROM ticket GROUP BY status"))
        accepts = conn.execute("SELECT count(*) FROM acceptance").fetchone()[0]
    return dict(runs=sum(outcomes.values()), empty=outcomes["empty"], status=states, effects=effects,
                sends=applies, accepted=accepts, processed=len(latency), latency_minutes=latency,
                median_minutes=median(latency.values()), max_minutes=max(latency.values()), receipts=receipts)


def compare():
    traces = json.loads((HERE / "traces.json").read_text())
    with TemporaryDirectory() as tmp:
        return {source: replay(Path(tmp) / source, traces, source) for source in ("poll", "enqueue")}


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
