"""Fresh local receiver. Its working directory contains the assigned packet."""
import json
from pathlib import Path


def recover(paths, clarify=None):
    records = {}
    for path in paths:
        records.update(json.loads(path.read_text()))
    ticket = records["ticket"]
    if clarify and len(records["submission"]) > 1:
        clarify("Which submission should I report when the packet contains several?")
    candidate = next(row for row in records["submission"] if row["id"] == ticket["current_submission"])
    handoff = next(row for row in reversed(records["handoff"]) if row["rev"] == ticket["spec_rev"])
    accepted = any(row["submission"] == candidate["id"] and row["digest"] == candidate["digest"]
                   for row in records["acceptance"])
    return {"revision": ticket["spec_rev"], "candidate": candidate["digest"],
            "todo": handoff["todo"], "question": handoff["question"], "accepted": accepted}


def clarify(question):
    print(json.dumps({"clarify": question}), flush=True)
    reply = json.loads(input())
    if not reply.get("guidance"):
        raise ValueError("missing moderator reply")


if __name__ == "__main__":
    print(json.dumps({"answer": recover(sorted(Path.cwd().glob("*.json")), clarify)}), flush=True)
