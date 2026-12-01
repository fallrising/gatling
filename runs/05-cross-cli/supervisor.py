"""Run a two-step offline comparison in a new directory (POSIX, Python 3.10+)."""
import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

from capture import capture

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def raw(data):
    return data.decode("utf-8", errors="surrogateescape")


def finite_number(token):
    number = float(token)
    if not math.isfinite(number):
        raise ValueError(f"non-finite JSON number: {token}")
    return number


def normalize(step, response, parser):
    result = dict(cli_id=step["cli_id"], step_id=step["step_id"], exit_code=response.exit_code,
                  stdout_raw=raw(response.stdout), stderr_raw=raw(response.stderr),
                  payload=None, status="error")
    try:
        payload = json.loads(response.stdout.decode("utf-8"), parse_constant=finite_number,
                             parse_float=finite_number)
        if parser == "json-result-envelope":
            if not isinstance(payload, dict) or "result" not in payload:
                raise ValueError("missing result envelope")
            payload = payload["result"]
        elif parser != "json-object":
            raise ValueError(f"unknown stdout parser {parser}")
        if not isinstance(payload, dict):
            raise ValueError("expected an object payload")
        keys = payload.pop("effect_keys", [])
        if not isinstance(keys, list) or not all(isinstance(k, str) and k for k in keys):
            raise ValueError("invalid effect_keys")
        if step["step_id"] == "plan" and not isinstance(payload.get("plan"), list):
            raise ValueError("missing plan array")
        if keys:
            result["effect_keys"] = keys
        result["payload"] = payload
        if response.exit_code == 0:
            result["status"] = "success"
    except (ValueError, RecursionError) as exc:
        result["parse_detail"] = str(exc)
        if response.exit_code == 0:
            result["status"] = "parse_error"
    return result


class Supervisor:
    def __init__(self, out, config, task):
        self.config = config
        self.steps = config["steps"]
        self.out = out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.position = 0
        self.effects = []
        self.packet_digest = None
        self.reason = None
        write(self.out / "task.json", task)
        write(self.out / "effects.json", {})
        (self.out / "run_log.ndjson").touch()
        self.state("ready")
        if (not self.steps or len(self.steps) > config["max_steps"]
                or [s["step_id"] for s in self.steps] != ["plan", "apply"]):
            self.block("invalid step sequence or maximum step count exceeded")
        elif (not math.isfinite(config["timeout_seconds"]) or config["timeout_seconds"] <= 0
              or type(config["stream_limit_bytes"]) is not int or config["stream_limit_bytes"] <= 0):
            self.block("invalid execution budget")

    def state(self, status):
        current = self.steps[self.position]["step_id"] if self.position < len(self.steps) else None
        write(self.out / "supervisor_state.json",
              {"status": status, "current_step": current, "completed_steps": self.position,
               "reason": self.reason})

    def block(self, reason):
        self.reason = reason
        self.state("blocked")

    def check_effects(self):
        registry = read(self.out / "effects.json")
        if not isinstance(registry, dict):
            raise ValueError("invalid effect registry")
        for key in self.effects:
            if registry.get(key) != "confirmed":
                raise ValueError(f"unknown effect_key: {key}")

    def pack(self, payload):
        bundle = self.out / "handoff"
        bundle.mkdir()
        artifact = bundle / "plan.json"
        write(artifact, payload)
        packet = {k: self.config[k] for k in
                  ("task_id", "attempt_id", "base", "spec_version", "writable_paths", "open_questions")}
        packet["artifacts"] = {"plan.json": {"sha256": digest(artifact), "summary": "Normalized plan payload"}}
        snapshot = bundle / "counter.py"
        snapshot.write_bytes((ROOT / "fixtures/counter.py").read_bytes())
        packet["artifacts"]["counter.py"] = {"sha256": digest(snapshot), "summary": "Source fixture at base"}
        manifest = bundle / "handoff.json"
        write(manifest, packet)
        self.packet_digest = digest(manifest)

    def execute(self, step):
        cli_id = step["cli_id"]
        adapter = read(ROOT / "adapters" / f"{cli_id}.yaml")
        if adapter["cli_id"] != cli_id or step["version"] not in adapter["versions"]:
            raise ValueError(f"unregistered capability: {cli_id} {step['version']}")
        cap = adapter["versions"][step["version"]]
        args = cap["inputs"][step["step_id"]]
        cmd = [sys.executable, "-B", str(ROOT / "fixtures" / cap["executable"])]
        cwd = self.out / step["step_id"]
        cwd.mkdir()
        deadline = time.monotonic() + self.config["timeout_seconds"]
        limits = dict.fromkeys(("stdout", "stderr"), self.config["stream_limit_bytes"])
        probe = capture(cmd + cap["version_args"], cwd, deadline, limits)
        journal = {"version_probe": {"stdout_raw": raw(probe.stdout), "stderr_raw": raw(probe.stderr),
                                     "exit_code": probe.exit_code, "process_exit": probe.process_exit}}
        if probe.exit_code or raw(probe.stdout).strip() != step["version"]:
            response = probe
            result = dict(cli_id=cli_id, step_id=step["step_id"], exit_code=probe.exit_code,
                          stdout_raw=raw(probe.stdout), stderr_raw=raw(probe.stderr),
                          status="error", payload=None)
            reason = probe.reason or f"{cli_id}: expected version {step['version']}, got {raw(probe.stdout).strip()!r}"
        else:
            limits["stdout"] -= len(probe.stdout)
            limits["stderr"] -= len(probe.stderr)
            input_path = self.out / "task.json" if self.position == 0 else self.out / "handoff/handoff.json"
            command_args = [arg.format(input=input_path, sha256=self.packet_digest) for arg in args]
            response = capture(cmd + command_args, cwd, deadline, limits)
            result = normalize(step, response, cap["stdout"])
            reason = response.reason
        journal.update(process_exit=response.process_exit, reason=reason, normalized=result)
        with (self.out / "run_log.ndjson").open("a", encoding="utf-8") as log:
            log.write(json.dumps(journal) + "\n")
        return result, reason

    def invoke(self, step_id):
        if self.reason or self.position >= len(self.steps):
            return
        step = self.steps[self.position]
        if step_id != step["step_id"]:
            self.block(f"expected step {step['step_id']}, got {step_id}")
            return
        self.state("running")
        try:
            self.check_effects()
            result, reason = self.execute(step)
            if result["status"] != "success":
                message = reason or f"{step_id}: {result['status']} (exit {result['exit_code']})"
                if step_id == "apply" and result["stderr_raw"].strip():
                    message += " — " + result["stderr_raw"].strip().splitlines()[-1]
                self.block(message)
                return
            self.effects.extend(result.get("effect_keys", []))
            if self.position == 0:
                self.pack(result["payload"])
            else:
                self.check_effects()
            self.position += 1
            self.state("complete" if self.position == len(self.steps) else "ready")
        except (ValueError, OSError, KeyError) as exc:
            self.block(str(exc))

    def aggregate(self):
        state = read(self.out / "supervisor_state.json")
        status = {"blocked": "error", "complete": "success"}.get(state["status"], "pending")
        return {"status": status, **{k: state[k] for k in ("current_step", "completed_steps", "reason")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new run directory")
    parser.add_argument("--arm", choices=("baseline", "trial"), default="trial")
    parser.add_argument("--task", type=Path, default=ROOT / "fixtures/task.json")
    args = parser.parse_args()
    config = read(ROOT / "orchestrator.json")
    if args.arm == "baseline":
        config["steps"][1]["cli_id"] = "planner"
    try:
        supervisor = Supervisor(args.out, config, read(args.task))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    for step in config["steps"]:
        supervisor.invoke(step["step_id"])
    summary = supervisor.aggregate()
    print(json.dumps(summary))
    return int(summary["status"] != "success")


if __name__ == "__main__":
    sys.exit(main())
