"""Replay eight paired two-day traces. Run directly to emit the measurements."""
import hashlib
import json
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter_ns

from actor_room import Room, encode


# Each day repeats the same finite pattern. Count includes every derived letter.
TRACES = [
    ("single-build", 1, ("build",)),
    ("single-review", 1, ("review",)),
    ("alternating", 4, ("build", "review")),
    ("build-burst", 500, ("build",)),
    ("review-burst", 128, ("review",)),
    ("mixed-burst", 250, ("review", "build", "build")),
    ("forward", 8, ("report",)),
    ("mixed-forward", 180, ("build", "report", "review")),
]


class MeasuredRoom(Room):
    measuring = False

    def checkpoint(self, point):
        if self.measuring and point == "after_commit":
            self.elapsed_us = (perf_counter_ns() - self.started) / 1000
            self.measuring = False


def replay(path, trace, unload):
    name, count, pattern = trace
    now = 0
    room = MeasuredRoom(path, name, clock=lambda: now, unload=unload)
    samples = []
    expected = {"build": 0, "review": 0}
    try:
        for day in range(2):
            now = day * 86400
            for index in range(count):
                op = pattern[index % len(pattern)]
                msg_id = f"{day}-{index}"
                if day == 1 and index == 0:
                    room.started = perf_counter_ns()
                    room.measuring = True
                if op == "report":
                    room.send("build", msg_id, "report", [{"to": "review", "amount": 1}])
                    expected["build"] += 1
                    expected["review"] += 1
                else:
                    room.send(op, msg_id, "add", 1)
                    expected[op] += 1
                if index == 0:
                    room.drain()
            room.drain()
            now += 1
            room.turn()
            samples.append(len(room.resident))
        state = dict(room.db.execute("SELECT actor,value FROM state"))
        mail = [tuple(row) for row in room.db.execute(
            "SELECT actor,seq,msg_id,body,reply FROM mail ORDER BY actor,seq"
        )]
        assert state == expected and len(mail) == sum(expected.values()) <= 1000
        assert all(row[-1] == '"ok"' for row in mail)
        return dict(state=state, messages=len(mail), mail_sha256=hashlib.sha256(
            encode(mail).encode()).hexdigest(), idle_residents=samples,
            next_day_first_commit_us=room.elapsed_us)
    finally:
        room.close()


def compare():
    traces = {}
    with tempfile.TemporaryDirectory() as tmp:
        for index, trace in enumerate(TRACES):
            arms = {}
            for unload in ((False, True) if index % 2 == 0 else (True, False)):
                arm = "unload" if unload else "retain"
                path = Path(tmp) / f"{index}-{arm}.db"
                arms[arm] = replay(path, trace, unload)
            for key in ("state", "messages", "mail_sha256"):
                assert arms["retain"][key] == arms["unload"][key]
            traces[trace[0]] = arms
    summary = {}
    for arm in ("retain", "unload"):
        results = [r[arm] for r in traces.values()]
        summary[arm] = dict(
            messages=sum(r["messages"] for r in results),
            idle_resident_samples=sum(sum(r["idle_residents"]) for r in results),
            sample_count=2 * len(results),
            median_next_day_first_commit_us=median(r["next_day_first_commit_us"] for r in results),
        )
    return dict(traces=traces, summary=summary)


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
