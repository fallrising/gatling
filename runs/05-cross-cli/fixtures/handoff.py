"""Both offline executors consume the same versioned handoff format."""
import hashlib
import json
import re
from pathlib import Path


def apply(packet_path):
    packet_path = Path(packet_path)
    packet = json.loads(packet_path.read_text())

    def artifact(name):
        data = (packet_path.parent / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != packet["artifacts"][name]["sha256"]:
            raise ValueError(f"{name} digest mismatch")
        return data

    payload = json.loads(artifact("plan.json"))
    source = artifact("counter.py").decode("utf-8")
    for edit in payload["plan"]:
        if edit["path"] != "counter.py" or edit["path"] not in packet["writable_paths"]:
            raise ValueError(f"outside writable scope: {edit['path']}")
        if not all(edit[k].isidentifier() for k in ("from", "to")):
            raise ValueError("fixture requires an identifier rename")
        source, n = re.subn(r"\b" + re.escape(edit["from"]) + r"\b", edit["to"], source)
        if not n:
            raise ValueError(f"missing identifier: {edit['from']}")
    Path("counter.py").write_text(source, encoding="utf-8")
    return {"received": payload, "base": packet["base"], "spec_version": packet["spec_version"],
            "output_sha256": hashlib.sha256(source.encode()).hexdigest()}
