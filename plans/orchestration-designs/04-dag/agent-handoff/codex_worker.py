"""Local Codex CLI adapter for the fixed build and verify experiment."""

import json
import os
import re
import shlex
import signal
import subprocess
from pathlib import Path


MODEL = "gpt-6.2-sol"
TEST_COMMAND = "python3 -B -m unittest -v test_waiting"
SANDBOXES = {"build": "workspace-write", "verify": "read-only"}
SHELLS = {"bash", "dash", "sh", "zsh"}
MAX_EVENT_SIZE = 2 * 1024 * 1024
MAX_EVENTS_SIZE = 16 * 1024 * 1024


def _test_command_matches(command, cwd: Path) -> bool:
    if not isinstance(command, str) or "\n" in command or "\r" in command:
        return False
    try:
        words = shlex.split(command)
        if (
            len(words) == 3
            and Path(words[0]).name in SHELLS
            and words[1] in {"-c", "-lc"}
        ):
            words = shlex.split(words[2])
    except ValueError:
        return False
    if words[:1] == ["cd"] and words[2:3] == ["&&"]:
        if Path(words[1]) not in {cwd, Path(".")}:
            return False
        words = words[3:]
    return words == TEST_COMMAND.split()


def _attestation(events_path: Path, role: str, cwd: Path) -> dict:
    session = None
    completed = False
    passed_test = False
    total_size = 0
    with events_path.open("rb") as events:
        while line := events.readline(MAX_EVENT_SIZE + 1):
            total_size += len(line)
            if len(line) > MAX_EVENT_SIZE or total_size > MAX_EVENTS_SIZE:
                raise RuntimeError(f"Codex {role} event metadata exceeded its size limit")
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                raise RuntimeError(f"Codex {role} emitted invalid JSONL") from None
            if not isinstance(event, dict):
                raise RuntimeError(f"Codex {role} emitted an invalid event")
            event_type = event.get("type")
            if event_type in ("turn.failed", "error"):
                raise RuntimeError(f"Codex {role} reported a turn error")
            if event_type == "thread.started":
                identifier = event.get("thread_id")
                if (
                    not isinstance(identifier, str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", identifier)
                    or session not in (None, identifier)
                ):
                    raise RuntimeError(f"Codex {role} emitted an invalid thread identifier")
                session = identifier
            if event_type == "turn.completed":
                completed = True
            item = event.get("item")
            if event_type != "item.completed" or not isinstance(item, dict):
                continue
            if item.get("type") == "error":
                raise RuntimeError(f"Codex {role} reported an item error")
            if (
                role == "verify"
                and item.get("type") == "command_execution"
                and _test_command_matches(item.get("command"), cwd)
            ):
                exit_code = item.get("exit_code")
                if (
                    item.get("status") != "completed"
                    or type(exit_code) is not int
                    or exit_code != 0
                ):
                    raise RuntimeError("Codex verify reported a failed test command")
                passed_test = True
    if session is None or not completed:
        raise RuntimeError(f"Codex {role} did not emit a thread ID and a completed turn")
    if role == "verify" and not passed_test:
        raise RuntimeError("Codex verify did not report the successful required test command")
    evidence = {"session": session, "model": MODEL}
    if passed_test:
        evidence["test_command"] = TEST_COMMAND
    return evidence


def _open_raw(path: Path):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(descriptor, "wb")


def call_agent(cwd: Path, role: str, prompt: str, evidence_dir: Path) -> dict:
    """Run one bounded Codex turn and retain its raw events and stderr locally."""
    if role not in SANDBOXES:
        raise ValueError("Codex role must be build or verify")
    cwd = cwd.resolve()
    events_path = evidence_dir / f"{role}.events.jsonl"
    stderr_path = evidence_dir / f"{role}.stderr.log"
    argv = [
        # Kill the process group even if a descendant ignores SIGTERM.
        "timeout", "--signal=KILL", "-k", "5s", "180s",
        "codex", "-a", "never", "--no-daemon",
        "--disable", "multi_agent", "--disable", "multi_agent_v2",
        "--disable", "apps", "--disable", "plugins", "--disable", "hooks",
        "-c", "mcp_servers.cloudflare-api.enabled=false",
        "-c", 'web_search="disabled"',
        "exec", "--ephemeral", "--model", MODEL,
        "--sandbox", SANDBOXES[role], "--json", "-C", str(cwd), "-",
    ]
    try:
        evidence_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with _open_raw(events_path) as events, _open_raw(stderr_path) as stderr:
            with subprocess.Popen(
                argv,
                cwd=cwd,
                stdin=subprocess.PIPE,
                stdout=events,
                stderr=stderr,
                start_new_session=True,
            ) as process:
                try:
                    process.communicate(prompt.encode("utf-8"))
                except BaseException:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
    except OSError:
        raise RuntimeError(f"Codex {role} could not launch or write its local evidence") from None
    if process.returncode in (124, 137, -signal.SIGKILL):
        raise RuntimeError(f"Codex {role} exceeded the 180-second host deadline")
    if process.returncode != 0:
        raise RuntimeError(f"Codex {role} exited with status {process.returncode}")
    try:
        return _attestation(events_path, role, cwd)
    except OSError:
        raise RuntimeError(f"Codex {role} could not read its local events") from None
