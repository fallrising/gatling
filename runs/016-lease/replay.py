"""Exercise a paused worker against a second process using one authority."""
import argparse
import json
import multiprocessing
from pathlib import Path
import time

from lease import apply, initialize, inspect

JOB = "handoff"


def paused_worker(path, channel):
    claim = apply(path, JOB, "A", "claim", ttl=2)
    channel.send(claim)
    if not channel.poll(30) or channel.recv() != "resume":
        return
    results = {action: apply(path, JOB, "A", action, claim["token"], value="stale")["accepted"]
               for action in ("renew", "release", "effect", "reconcile")}
    channel.send(results)


def receive(channel):
    if not channel.poll(10):
        raise TimeoutError("worker response")
    return channel.recv()


def replay(path):
    # Exclusive creation prevents resetting or contaminating a previous run.
    Path(path).touch(exist_ok=False)
    initialize(path)
    parent, child = multiprocessing.Pipe()
    worker = multiprocessing.Process(target=paused_worker, args=(path, child))
    worker.start()
    try:
        first = receive(parent)
        assert first["accepted"]
        assert not apply(path, JOB, "B", "claim")["accepted"]
        time.sleep(max(0, first["expires_at"] - time.time()) + 0.1)
        second = apply(path, JOB, "B", "claim")
        assert second["accepted"] and second["token"] > first["token"]
        parent.send("resume")
        rejected = receive(parent)
        assert not any(rejected.values())
        token = second["token"]
        assert not apply(path, JOB, "B", "release", first["token"])["accepted"]
        assert apply(path, JOB, "B", "effect", token, value="verified")["accepted"]
        assert not inspect(path, JOB)["receipt"]
        for _ in range(2):
            assert apply(path, JOB, "B", "reconcile", token)["accepted"]
        assert not apply(path, JOB, "C", "claim")["accepted"]
        state = inspect(path, JOB)
        assert state["effect"] == [{"job": JOB, "value": "verified"}]
        assert state["receipt"] == [{"job": JOB, "token": token, "value": "verified"}]
        return dict(claims=[first, second], stale_accepted=rejected, effects=1, receipts=1)
    finally:
        worker.join(1)
        if worker.is_alive():
            worker.terminate()
            worker.join()
        parent.close()
        child.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_database")
    args = parser.parse_args()
    if not __debug__:
        parser.error("run verification with Python assertions enabled")
    print(json.dumps(replay(args.new_database)))
