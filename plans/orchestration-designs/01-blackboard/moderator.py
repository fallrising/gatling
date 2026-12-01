"""Run a trusted mock in a fresh packet directory and grade after both arms finish."""
import asyncio
import json
import shutil
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory


MOCK = Path(__file__).with_name("mock_receiver.py").resolve()
GUIDANCE = "Use ticket.current_submission and its matching digest. Use only your assigned records."


async def interview(paths, *, receiver=MOCK, limit=600):
    with TemporaryDirectory(prefix="blackboard-receiver-") as directory:
        for path in paths:
            shutil.copyfile(path, Path(directory) / path.name)
        shutil.copytree(paths[0].parent / "artifacts", Path(directory) / "artifacts")
        result = {"agent": "mock", "limit_seconds": limit, "files_read": len(paths),
                  "clarifications": [], "response": None}
        start = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-B", str(receiver), cwd=directory, env={},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)

        async def collect():
            async for line in proc.stdout:
                event = json.loads(line)
                if not isinstance(event, dict) or result["response"] is not None:
                    raise ValueError("unexpected event")
                if set(event) == {"clarify"} and isinstance(event["clarify"], str) and event["clarify"].strip():
                    result["clarifications"].append({"request": event["clarify"], "reply": GUIDANCE})
                    proc.stdin.write((json.dumps({"guidance": GUIDANCE}) + "\n").encode())
                    await proc.stdin.drain()
                elif set(event) == {"answer"} and isinstance(event["answer"], dict):
                    result["response"] = event["answer"]
                else:
                    raise ValueError("invalid event")
            return "answered" if await proc.wait() == 0 and result["response"] is not None else "receiver_error"

        try:
            result["status"] = await asyncio.wait_for(collect(), limit - (time.monotonic() - start))
        except asyncio.TimeoutError:
            result["status"] = "timeout"
        except (ValueError, OSError):
            result["status"] = "receiver_error"
        finally:
            elapsed = time.monotonic() - start
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            await proc.wait()
            proc.stdin.close()
        result.update(elapsed_seconds=elapsed, within_600s=elapsed <= 600,
                      clarification_count=len(result["clarifications"]))
        return result


def grade(result, expected):
    answer = result["response"] or {}
    result["fields_correct"] = {
        key: key in answer and type(answer[key]) is type(value) and answer[key] == value
        for key, value in expected.items()
    }
    result["correct"] = (result["status"] == "answered"
                         and result["elapsed_seconds"] <= result["limit_seconds"]
                         and all(result["fields_correct"].values()))


def grade_trial(trial, results):
    expected = json.loads((trial / "answer.json").read_text())
    history_file = trial / "history.json"
    history = json.loads(history_file.read_text()) if history_file.is_file() else None
    for result in results.values():
        grade(result, expected)
        if history:
            answer = result["response"] or {}
            result["scenario"] = history["scenario"]
            result["stale_fields"] = [
                key for key, correct in result["fields_correct"].items()
                if not correct and key in answer and any(
                    key in old and type(answer[key]) is type(old[key]) and answer[key] == old[key]
                    for old in history["previous"]
                )
            ]
