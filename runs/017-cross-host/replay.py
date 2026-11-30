"""Two SSH workers and two independent stdio sessions to the same 016 authority."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import hashlib
import json
from pathlib import Path
import re
import select
import shlex
import subprocess
import time

HERE = Path(__file__).resolve().parent
PEER = (HERE / "replay_peer.py").read_text()
DIGEST = hashlib.sha256((HERE.parent / "016-lease/lease.py").read_bytes()).hexdigest()


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


@contextmanager
def session(host, *args):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", host):
        raise ValueError("invalid SSH alias")
    proc = subprocess.Popen(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
         shlex.join(["python3", "-Buc", PEER, *args])],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
    )
    try:
        yield proc
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()


def read(proc):
    check(select.select([proc.stdout], [], [], 15)[0], "peer timed out")
    line = proc.stdout.readline()
    check(line, "peer disconnected")
    return json.loads(line)


def send(proc, value):
    proc.stdin.write(json.dumps(value) + "\n")
    proc.stdin.flush()


def request(worker, authority, action, first=False):
    send(worker, action)
    payload = read(worker)
    if first:
        payload["first"] = True
    send(authority, payload)
    result = read(authority)
    send(worker, result)
    return read(worker)


def run(authority_host, worker_hosts, attempt):
    with session(authority_host, "authority", attempt, "--initialize", DIGEST) as proc:
        database = read(proc)["database"]
    with ExitStack() as stack:
        pairs = []
        machines = []
        for host in worker_hosts:
            worker = stack.enter_context(session(host, "worker"))
            authority = stack.enter_context(session(authority_host, "authority", attempt, host, DIGEST))
            machines.append(read(worker)["machine"])
            check(read(authority)["ready"], "authority unavailable")
            pairs.append((worker, authority))
        check(len(set(machines)) == 2, "the two aliases resolved to the same worker")
        with ThreadPoolExecutor(2) as pool:
            pending = [pool.submit(request, *pair, "claim", True) for pair in pairs]
            claims = [future.result() for future in pending]
        check(sum(c["accepted"] for c in claims) == 1, "expected one winning claim")
        first = next(i for i, c in enumerate(claims) if c["accepted"])
        other = 1 - first
        check(claims[other]["at"] < claims[first]["expires_at"], "second claim missed contention window")
        time.sleep(3.2)
        takeover = request(*pairs[other], "claim")
        check(takeover["accepted"] and takeover["token"] > claims[first]["token"], "takeover failed")
        for action in ("renew", "release", "effect", "reconcile"):
            check(not request(*pairs[first], action)["accepted"], f"stale {action} accepted")
        for action in ("effect", "reconcile", "reconcile"):
            check(request(*pairs[other], action)["accepted"], f"current {action} rejected")
    with session(authority_host, "authority", attempt, "--inspect", DIGEST) as proc:
        state = read(proc)
    check(state["effect"] == [{"job": attempt, "value": "active"}], "unexpected effect")
    check(state["receipt"] == [{"job": attempt, "value": "active", "token": takeover["token"]}],
          "unexpected receipt")
    return dict(database=database, distinct_workers=len(set(machines)), workers=worker_hosts,
                first=worker_hosts[first], successor=worker_hosts[other], initial_claims=claims,
                takeover=takeover, rejected=["renew", "release", "effect", "reconcile"],
                effects=len(state["effect"]), receipts=len(state["receipt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authority", required=True)
    parser.add_argument("--workers", nargs=2, required=True)
    parser.add_argument("--attempt", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.authority, args.workers, args.attempt)))
