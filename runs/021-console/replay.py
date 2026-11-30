"""Inject only a lost local sent pointer in a disposable copy of a real verify job."""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops"))
import console


def replay(host, number):
    original = console.mobile_job(host, number)
    if not original["local_delivery"] or original["command"] != f"verify {host}":
        raise ValueError("expected a verified, already delivered verification job")
    key = original["job_id"]
    folder = f"{host}-{original['issue']}"
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp)
        state = copy / "mobile"
        queue = copy / "queue"
        console.mobile.dispatch.initialize(queue)
        report = state / folder
        for name in ("outbox", "sent"):
            (report / name).mkdir(parents=True)
        (report / "lock").touch()
        routes = f"{host}-routes"
        (state / routes).mkdir()
        for record in [Path(routes) / key, Path(folder) / "outbox" / ("job-" + key)]:
            shutil.copyfile(console.mobile.STATE / record, state / record)
        for group in ("jobs", "started", "receipts"):
            shutil.copyfile(console.mobile.dispatch.ROOT / group / key, queue / group / key)
        for expected in (True, False):
            observed = console.mobile_job(host, number, repair=True, state=state, queue=queue)
            if observed["repaired"] != expected or observed["github_receipt"] != original["github_receipt"]:
                raise RuntimeError("compensation readback mismatch")
    print("PASS", original["github_receipt"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("comment", type=int)
    args = parser.parse_args()
    replay(args.host, args.comment)
