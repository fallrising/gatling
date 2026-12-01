"""Bound the complete POSIX subprocess group, including pipes inherited by children."""
import os
import selectors
import signal
import subprocess
import time
from dataclasses import dataclass


@dataclass
class Capture:
    exit_code: int
    process_exit: int
    stdout: bytes
    stderr: bytes
    reason: str | None


def capture(argv, cwd, deadline, limits):
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    reason = None
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=True)
    with proc, proc.stdout, proc.stderr, selectors.DefaultSelector() as selector:
        try:
            for name in buffers:
                selector.register(getattr(proc, name), selectors.EVENT_READ, name)
            while selector.get_map() and not reason:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, 0)
                for key, _ in selector.select(remaining):
                    name = key.data
                    room = limits[name] - len(buffers[name])
                    block = os.read(key.fd, min(8192, room + 1))
                    if not block:
                        selector.unregister(key.fileobj)
                        continue
                    buffers[name].extend(block[:room])
                    if len(block) > room:
                        reason = f"{name} limit exceeded"
                        break
            if not reason:
                proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            reason = "timeout"
        finally:
            # Descendants may keep running even after their parent exits.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
    code = proc.returncode if reason is None else (124 if reason == "timeout" else 125)
    return Capture(code, proc.returncode, bytes(buffers["stdout"]), bytes(buffers["stderr"]), reason)
