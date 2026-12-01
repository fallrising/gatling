"""Reproduce the paired runs or explicitly author the synthetic response fixture."""
import argparse
import json
import tempfile
from pathlib import Path

from economy import AGENTS, scenario
from journal import canonical, compare, hash_log, lookup_receipt, recover
from simulation import Engine, FrozenRuntime, metrics, response_key

HERE = Path(__file__).resolve().parent
CACHE = HERE / "responses.cache"
BASE = dict.fromkeys(AGENTS, "fixed")
ARMS = {"baseline": BASE, "paired": {**BASE, 0: "early", 5: "batch"},
        "swapped": {**BASE, 0: "batch", 5: "early"}}
HAND = dict.fromkeys(AGENTS, "hand-count")


def offer(view, units):
    agent, tick = view["agent_id"], view["tick"]
    return {"action": "trade", "order": agent, "units": units, "receipt": f"{agent}-{tick}"}


class FixtureAuthor:
    """Used only by the explicit freeze command. Production replay has no fallback."""
    def __init__(self):
        self.responses = {}

    def decide(self, view, model):
        agent, tick = view["agent_id"], view["tick"]
        job = {"action": "gather" if agent < 5 else "process"}
        if model == "hand-count":
            actions = [offer(view, 1)] * (2 if agent == 0 else 1)
        elif tick == 1:
            if model == "early":
                actions = [job, offer(view, 1)]
            elif model == "batch":
                actions = [job, job]
            else:
                actions = [job]
        else:
            actions = [offer(view, 2 - view["filled"][agent])]
        self.responses[response_key(view, model)] = actions
        return actions, [model] * len(actions)


def freeze(path):
    author = FixtureAuthor()
    with tempfile.TemporaryDirectory() as tmp:
        for name, seats in ARMS.items():
            Engine(Path(tmp) / name, author).run(42, seats, 2)
        Engine(Path(tmp) / "hand", author, scenario(hand_count=True)).run(42, HAND, 1)
    path.write_bytes(canonical(author.responses) + b"\n")


def experiment(root, cache=CACHE):
    root.mkdir(parents=True, exist_ok=False)
    summary = {}
    for name, seats in ARMS.items():
        path = root / name
        result = Engine(path, FrozenRuntime(cache)).run(42, seats, 2)
        summary[name] = {**result, **metrics(path)}
    Engine(root / "repeat", FrozenRuntime(cache)).run(42, BASE, 2)
    summary["ac1"] = compare(root / "baseline", root / "repeat")
    for clock in (100, 200):
        Engine(root / str(clock), FrozenRuntime(cache, fault_clock=clock)).run(42, BASE, 2)
    summary["ac2"] = compare(root / "100", root / "200")
    Engine(root / "hand", FrozenRuntime(cache), scenario(hand_count=True)).run(42, HAND, 1)
    summary["ac3"] = metrics(root / "hand")
    (root / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "freeze", "recover", "receipt"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--store", type=Path, help="directory containing external hash receipts")
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.path)
    elif args.command == "recover":
        print(recover(args.path))
    elif args.command == "receipt":
        if args.store is None:
            parser.error("receipt requires --store")
        # Live runs may have committed ticks still waiting for JSONL publication.
        # Exported evidence directories contain only the published JSONL files.
        live = any((args.path / name).exists() for name in ("writer.lock", "outbox.sqlite"))
        log_hash = recover(args.path) if live else hash_log(args.path)
        print(lookup_receipt(args.store, log_hash))
    else:
        results = experiment(args.path)
        for arm in ARMS:
            print(arm, results[arm]["fulfilled"], "/", results[arm]["due"], results[arm]["sha256"])
        print(args.path / "comparison.json")
