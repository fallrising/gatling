"""Print the waiting steps from a DAG status object read on stdin."""

import json
import sys


def main():
    status = json.load(sys.stdin)
    waiting = [
        {"nodeId": node_id, "attempt": step["attempt"]}
        for node_id, step in sorted(status["steps"].items())
        if step["state"] == "waiting"
    ]
    print(json.dumps(waiting))


if __name__ == "__main__":
    main()
