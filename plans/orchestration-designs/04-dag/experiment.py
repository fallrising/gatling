"""Replay eight paired release-rule fixtures in a fresh directory."""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from unittest.mock import patch

import dag


def graph(spec):
    return {"nodes": [dict(id=node, deps=list(deps), argv=["fake", result])
                      for node, deps, result in spec]}


def cases():
    diamond = json.loads(Path(__file__).with_name("diamond.json").read_text())
    ok = graph([("A", "", "ok"), ("B", "A", "ok"), ("C", "A", "ok"), ("D", "BC", "ok")])
    chain = [("A", "", "ok"), ("B", "A", "ok"), ("C", "B", "ok")]
    return {
        "chain": graph(chain),
        "reversed-chain": graph(reversed(chain)),
        "diamond": ok,
        "failed-diamond": diamond,
        "reversed-diamond": {"nodes": ok["nodes"][::-1]},
        "transitive-skip": graph([("C", "B", "ok"), ("B", "A", "ok"), ("A", "", "fail")]),
        "cycle": graph([("A", "B", "ok"), ("B", "A", "ok")]),
        "crash": graph(chain),
    }


def kill_after_a(root, path, policy):
    original = dag.reconcile

    def interrupt(db, folder, run_id, node, attempt):
        if node == "A" and dag.receipt_path(folder, node, attempt).is_file():
            os.kill(os.getpid(), signal.SIGKILL)
        return original(db, folder, run_id, node, attempt)

    with patch.object(dag, "reconcile", interrupt):
        dag.execute(root, "crash", dag.build(path), policy)


def replay(root):
    root.mkdir(exist_ok=False)
    report = {}
    for policy in ("list", "dag"):
        arm = root / policy
        arm.mkdir()
        rows = {}
        for name, fixture in cases().items():
            path = arm / (name + ".json")
            path.write_text(json.dumps(fixture))
            folder = arm / name
            try:
                plan = dag.build(path)
            except ValueError as exc:
                if name != "cycle" or "cycle" not in str(exc):
                    raise
                rows[name] = dict(rejected="cycle", calls=len(list(folder.glob("*.start.json"))))
                continue
            if name == "crash":
                proc = subprocess.run([sys.executable, __file__, "--crash", str(arm), str(path), policy])
                if proc.returncode != -signal.SIGKILL:
                    raise RuntimeError("crash fixture missed the interruption")
                start = time.monotonic()
                result = dag.execute(arm, name, plan)
                resume_ms = round((time.monotonic() - start) * 1000)
            else:
                result = dag.execute(arm, name, plan, policy)
            starts = [json.loads(p.read_text()) for p in folder.glob("*.start.json")]
            receipts = {r["nodeId"]: r for p in folder.glob("*.result.json")
                        for r in [json.loads(p.read_text())]}
            deps = {n.id: n.deps for n in plan.nodes}
            violations = []
            for launch in starts:
                for dep in deps[launch["nodeId"]]:
                    receipt = receipts.get(dep)
                    if not receipt or receipt["result"] != "succeeded" or receipt["ended"] > launch["started"]:
                        violations.append(launch["nodeId"])
                        break
            rows[name] = dict(calls=len(starts), out_of_order=sorted(violations),
                              steps={n: s["state"] for n, s in result["steps"].items()}, owner=result["owner"])
            if name == "crash":
                rows[name].update(a_launches=sum(s["nodeId"] == "A" for s in starts),
                                  automated_resume_ms=resume_ms)
        calls = sum(r["calls"] for r in rows.values())
        if calls > 40:
            raise RuntimeError("arm exceeded call budget")
        report[policy] = dict(cases=rows, calls=calls, call_budget=40,
                              out_of_order=sum(len(r.get("out_of_order", [])) for r in rows.values()))
    return report


if __name__ == "__main__":
    if sys.argv[1:2] == ["--crash"]:
        kill_after_a(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("new_directory", type=Path)
        print(json.dumps(replay(parser.parse_args().new_directory), indent=2))
