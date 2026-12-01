"""Collect the frozen votes, skipping completed slots. Never retry a used slot."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
MODEL = "claude-haiku-4-5-20251001"


def collect(destination):
    packets = json.loads((HERE / "packets.json").read_text())
    instruction = (HERE / "instruction.txt").read_text().strip()
    if len(packets) != 3:
        raise ValueError("this pilot has exactly three cases")
    destination.mkdir(mode=0o700, exist_ok=True)
    env = os.environ | {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                        "CLAUDE_CODE_MAX_RETRIES": "0", "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "1024"}
    cmd = ["claude", "-p", "--model", MODEL, "--safe-mode", "--tools", "",
           "--strict-mcp-config", "--no-session-persistence", "--max-turns", "1",
           "--max-budget-usd", "0.80", "--output-format", "json", "--system-prompt", instruction]
    for case, packet in packets.items():
        for reviewer in ("R1", "R2"):
            path = destination / f"{case}-{reviewer}.json"
            receipt = {"case": case, "reviewer": reviewer, "requested_model": MODEL,
                       "attempted": True, "status": "started"}
            try:
                with path.open("x") as slot:
                    slot.write(json.dumps(receipt) + "\n")
            except FileExistsError:
                if json.loads(path.read_text()).get("status") == "received":
                    continue
                raise RuntimeError(f"unresolved prior attempt: {path.name}")
            started = time.monotonic()
            with tempfile.TemporaryDirectory() as work:
                try:
                    proc = subprocess.run(cmd, input=json.dumps(packet), text=True, capture_output=True,
                                          cwd=work, env=env, timeout=120)
                    result = json.loads(proc.stdout)
                    receipt.update(exit_code=proc.returncode, result=result.get("result"),
                                   usage=result.get("usage"), model_usage=result.get("modelUsage"),
                                   api_equivalent_usd=result.get("total_cost_usd"),
                                   turns=result.get("num_turns"), subtype=result.get("subtype"))
                    ok = (proc.returncode == 0 and not result.get("is_error") and
                          set(result.get("modelUsage") or {}) == {MODEL} and result.get("subtype") == "success")
                    receipt["status"] = "received" if ok else "provider_error"
                except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                    receipt.update(status="collection_error", error=type(exc).__name__)
            receipt["seconds"] = round(time.monotonic() - started, 3)
            path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
            print(case, reviewer, receipt["status"], receipt["seconds"], flush=True)
            if receipt["status"] != "received":
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(collect(Path(sys.argv[1])))
