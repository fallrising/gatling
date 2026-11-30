"""Offline PR approval experiment. Receipts represent simulated effects only."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def publish(db, plan):
    content = canonical(plan)
    current = db.execute("SELECT revision, id, content FROM plans ORDER BY revision DESC LIMIT 1").fetchone()
    if current and current[2] == content:
        return current[1]
    revision = current[0] + 1 if current else 1
    digest = hashlib.sha256(f"{revision}:{content}".encode()).hexdigest()
    op = "op-" + digest[:16]
    db.execute("INSERT INTO plans VALUES (?, ?, ?, NULL)", (revision, op, content))
    return op


def step(db_path, event, policy):
    db = sqlite3.connect(db_path)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS plans (revision INTEGER PRIMARY KEY, id TEXT UNIQUE, content TEXT, approved_by INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, content TEXT)")
            if event["type"] == "proposal":
                return {"decision": "published", "operation": publish(db, event["plan"])}
            op, content, approved = db.execute(
                "SELECT id, content, approved_by FROM plans ORDER BY revision DESC LIMIT 1").fetchone()
            plan = json.loads(content)
            result = {"operation": op}
            if event["type"] == "comment":
                if event["actor_id"] != policy["owner_id"]:
                    decision = "unauthorized_actor"
                elif (event["repo"], event["pr"]) != (plan["repo"], plan["pr"]):
                    decision = "wrong_thread"
                elif event["body"] != f"核定 {op}":
                    decision = "wrong_operation"
                elif [plan["host"], plan["action"], plan["service"]] not in policy["allow"]:
                    decision = "outside_scope"
                elif approved is not None:
                    decision = "already_approved"
                else:
                    db.execute("UPDATE plans SET approved_by=? WHERE id=?", (event["comment_id"], op))
                    decision = "approved"
            elif event["type"] == "claim":
                result["requested"] = event["operation"]
                if event["operation"] != op:
                    decision = "superseded"
                elif approved is None:
                    decision = "missing_approval"
                elif db.execute("SELECT 1 FROM receipts WHERE id=?", (op,)).fetchone():
                    decision = "already_claimed"
                else:
                    receipt = {"operation": op, "approved_comment": approved,
                               "actor_id": policy["owner_id"], "simulated_effect": plan}
                    db.execute("INSERT INTO receipts VALUES (?, ?)", (op, canonical(receipt)))
                    result["receipt"] = receipt
                    decision = "simulated_claim"
            else:
                raise ValueError(f"unknown event: {event['type']}")
            return dict(result, decision=decision)
    finally:
        db.close()


def replay(spec):
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for index, case in enumerate(spec["cases"]):
            rows = []
            db = Path(tmp) / f"{index}.db"
            for event in [{"type": "proposal", "plan": spec["plan"]}, *case["events"]]:
                result = step(db, event, spec["policy"])
                rows.append({"input": event, "result": result})
            claims = sum("receipt" in row["result"] for row in rows)
            decisions = [row["result"]["decision"] for row in rows]
            results.append({"case": case["name"], "events": rows, "claims": claims,
                            "passed": claims == case["claims"] and decisions == case["decisions"]})
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", type=Path, default=Path(__file__).with_name("approval-cases.json"))
    parser.add_argument("--record", type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    results = replay(json.loads(args.scenario.read_text()))
    for case in results:
        print(f"{case['case']}: claims={case['claims']} passed={case['passed']}")
    if args.record:
        with args.record.open("x") as out:
            json.dump(results, out, indent=2, ensure_ascii=False)
            out.write("\n")
    matches = not args.compare or results == json.loads(args.compare.read_text())
    raise SystemExit(0 if matches and all(case["passed"] for case in results) else 1)
