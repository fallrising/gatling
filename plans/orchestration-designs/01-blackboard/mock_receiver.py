"""Fresh local receiver. Its working directory contains the assigned packet."""
import json
from pathlib import Path


def recover(paths, clarify=None):
    records = {}
    for path in paths:
        records.update(json.loads(path.read_text()))
    ticket = records["ticket"]
    answer = {"revision": ticket["spec_rev"], "candidate": None, "todo": None, "question": None,
              "accepted": None, "handoff_status": "awaiting_submission"}
    if ticket["current_submission"] is None:
        return answer
    if clarify and len(records["submission"]) > 1:
        clarify("Which submission should I report when the packet contains several?")
    candidate = next(row for row in records["submission"] if row["id"] == ticket["current_submission"])
    digest = candidate["digest"]
    accepted = any(row["submission"] == candidate["id"] and row["digest"] == digest
                   for row in records["acceptance"])
    answer.update(candidate=digest, accepted=accepted, handoff_status="awaiting_handoff")
    # Older projections recorded only the revision and artifact references.
    unique_digest = sum(row["rev"] == candidate["rev"] and row["digest"] == digest
                        for row in records["submission"]) == 1
    for handoff in reversed(records["handoff"]):
        if handoff["rev"] != candidate["rev"] or digest not in handoff["refs"]:
            continue
        if "submission_id" in handoff:
            matches = handoff["submission_id"] == candidate["id"]
        else:
            matches = unique_digest
        if matches:
            answer.update(todo=handoff["todo"], question=handoff["question"], handoff_status="ready")
            break
    return answer


def clarify(question):
    print(json.dumps({"clarify": question}), flush=True)
    reply = json.loads(input())
    if not reply.get("guidance"):
        raise ValueError("missing moderator reply")


if __name__ == "__main__":
    print(json.dumps({"answer": recover(sorted(Path.cwd().glob("*.json")), clarify)}), flush=True)
