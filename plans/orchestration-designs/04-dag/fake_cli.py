"""Synthetic local CLI. Each attempt writes its own launch evidence and receipt."""

import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import time


def write_json(path, record):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        json.dump(record, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def main():
    folder, run_id, node, generation, program, action = sys.argv[1:]
    attempt = int(generation)
    prefix = Path(folder) / f"{node}.{attempt}"
    record = dict(runId=run_id, nodeId=node, attempt=attempt)
    if program != "fake" or action not in ("ok", "fail", "timeout"):
        return 2
    # Bound even an orphaned fixture after scheduler death.
    signal.alarm(5)
    write_json(Path(f"{prefix}.start.json"), dict(record, started=time.monotonic_ns(), pid=os.getpid()))
    if action == "timeout":
        time.sleep(10)
    result = "succeeded" if action == "ok" else "failed"
    write_json(Path(f"{prefix}.result.json"), dict(record, result=result, ended=time.monotonic_ns()))
    return int(result == "failed")


if __name__ == "__main__":
    sys.exit(main())
