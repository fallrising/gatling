"""Include the deployed checkout's owner-facing rule, even for isolated Codex sessions."""
from pathlib import Path

RULES = Path(__file__).resolve().parents[1] / "AGENTS.md"


def receiver_prompt(task):
    text = RULES.read_text(encoding="utf-8")
    start = "<!-- receiver-approval:start -->"
    end = "<!-- receiver-approval:end -->"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("missing or ambiguous receiver approval rule in AGENTS.md")
    before, _, _ = text.partition(end)
    rule = before.partition(start)[2].strip()
    if not rule:
        raise ValueError("empty or misplaced receiver approval rule in AGENTS.md")
    return rule + "\n\n" + task
