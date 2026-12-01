import json
import sys
import time
from pathlib import Path

from handoff import apply


def plan(path):
    task = json.loads(Path(path).read_text())
    fault = task.get("fixture")
    if fault == "partial":
        sys.stderr.write("planner: incomplete plan\n保留原文\n")
        sys.stdout.write('{"plan":')
        sys.exit(1)
    if fault == "nonfinite":
        print('{"plan": [], "score": NaN}')
        sys.exit(0)
    if fault == "empty":
        sys.exit(0)
    if fault == "slow":
        print("planner waiting", file=sys.stderr, flush=True)
        time.sleep(10)
    if fault in ("large_stdout", "large_stderr"):
        stream = sys.stdout if fault == "large_stdout" else sys.stderr
        stream.write("x" * 70000)
    result = {"plan": [{"path": task["path"], "from": task["from"], "to": task["to"]}]}
    if "effect_keys" in task:
        result["effect_keys"] = task["effect_keys"]
    return result


if sys.argv[1:] == ["--version"]:
    print("1.0")
elif sys.argv[1] == "plan":
    print(json.dumps(plan(sys.argv[2])))
elif sys.argv[1] == "apply":
    print(json.dumps(apply(sys.argv[2], sys.argv[3])))
else:
    sys.exit(2)
