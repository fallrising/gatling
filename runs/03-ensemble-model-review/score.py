"""Recompute the paired outcome offline from the recorded ballots."""
import json
from pathlib import Path
import sys

CASES = {"lease": ("P3", "P2"), "publish": ("P1", "P3"), "dag": ("P2", "P1")}
IDS = {"P1", "P2", "P3"}


def ballot(receipt):
    if receipt is None or receipt["status"] != "received":
        return None
    text = receipt["result"]
    if not isinstance(text, str):
        return None
    text = text.strip()
    if text.startswith("```json\n") and text.endswith("\n```"):
        text = text[8:-4]
    try:
        vote = json.loads(text)
        ranking, eligible = vote["rank"], vote["eligible"]
        valid = (isinstance(ranking, list) and len(ranking) == 3 and set(ranking) == IDS and
                 isinstance(eligible, list) and len(set(eligible)) == len(eligible) and
                 set(eligible) <= IDS and isinstance(vote["reason"], str) and vote["reason"].strip())
        return vote if valid else None
    except (ValueError, KeyError, TypeError):
        return None


def decide(votes):
    if any(v is None for v in votes):
        return None
    common = IDS.intersection(*(v["eligible"] for v in votes))
    if len(common) < 2:
        return None
    points = {p: sum(2-v["rank"].index(p) for v in votes) for p in common}
    winners = [p for p in common if points[p] == max(points.values())]
    return winners[0] if len(winners) == 1 else None


def summarize(directory):
    arms = {}
    for name, reviewers in [("single", ["R1"]), ("double", ["R1", "R2"])]:
        selections = {}
        attempts = 0
        costs, durations = [], []
        for case in CASES:
            votes = []
            for reviewer in reviewers:
                path = directory / f"{case}-{reviewer}.json"
                receipt = json.loads(path.read_text()) if path.is_file() else None
                if receipt:
                    if (receipt["case"], receipt["reviewer"]) != (case, reviewer):
                        raise ValueError(f"mislabeled receipt {path}")
                    attempts += 1
                    costs.append(receipt.get("api_equivalent_usd"))
                    durations.append(receipt.get("seconds"))
                votes.append(ballot(receipt))
            selections[case] = decide(votes)
        arms[name] = dict(selections=selections, correct=sum(v == CASES[k][0] for k,v in selections.items()),
                          hard_violations=sum(v == CASES[k][1] for k,v in selections.items()),
                          pending=sum(v is None for v in selections.values()), attempts=attempts,
                          seconds=round(sum(durations), 3) if None not in durations else None,
                          api_equivalent_usd=round(sum(costs), 8) if None not in costs else None)
    return arms


if __name__ == "__main__":
    print(json.dumps(summarize(Path(sys.argv[1])), indent=2))
