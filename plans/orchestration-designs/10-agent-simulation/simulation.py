"""Offline agent runtime, authoritative tick loop and receipt-based accounting."""
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from economy import AGENTS, Economy, scenario
from journal import canonical, digest, hash_log, journal, json_lines, publish

SIM_VERSION = "economy-1"
RULES_VERSION = "orders-1"
MODEL_CONFIG = {"temperature_milli": 0}
PROMPT = "Choose up to two actions for this opening view."
TICK_LIMIT = 1000


def response_key(view, model_id, rules_version=RULES_VERSION):
    return digest(canonical({"sim_version": SIM_VERSION, "rules_version": rules_version,
                             "model_id": model_id, "model_config": MODEL_CONFIG,
                             "view_digest": digest(canonical(view)),
                             "prompt_digest": digest(PROMPT.encode("utf-8"))}))


def clock_units(clock):
    return clock // 100


class FrozenRuntime:
    def __init__(self, path, *, rules_version=RULES_VERSION, fault_clock=None):
        self.responses = json.loads(Path(path).read_bytes())
        self.rules_version = rules_version
        self.fault_clock = fault_clock

    def decide(self, view, model_id):
        key = response_key(view, model_id, self.rules_version)
        response = self.responses.get(key)
        if response is None:
            raise LookupError(f"CACHE_MISS {key}")
        if not isinstance(response, list):
            raise ValueError(f"INVALID_RESPONSE {key}")
        actions = deepcopy(response)
        sources = [model_id] * len(actions)
        if self.fault_clock is not None and view["tick"] == 2 and view["agent_id"] == 0:
            for i, action in enumerate(actions):
                if isinstance(action, dict) and action.get("action") == "trade":
                    action["units"] = clock_units(self.fault_clock)
                    sources[i] = f"simulation.py:{clock_units.__code__.co_firstlineno + 1} clock_units"
        return actions, sources


class Engine:
    def __init__(self, directory, runtime, fixture=None):
        self.directory = Path(directory)
        self.runtime = runtime
        self.fixture = scenario() if fixture is None else fixture

    def run(self, seed, agents, ticks):
        if set(agents) != set(AGENTS) or type(ticks) is not int or ticks < 0 or type(seed) is not int:
            raise ValueError("expected ten agent seats, integer seed and nonnegative integer ticks")
        economy = Economy(self.fixture)
        with journal(self.directory, fresh=True) as db:
            try:
                for tick in range(1, min(ticks, TICK_LIMIT) + 1):
                    tick_seed = int(digest(canonical([seed, tick]))[:16], 16)
                    decisions = []
                    # Each policy gets an isolated copy of the same opening state.
                    for agent in AGENTS:
                        view = economy.view(tick, tick_seed, agent)
                        actions, sources = self.runtime.decide(view, agents[agent])
                        if not isinstance(actions, list) or len(actions) != len(sources):
                            raise ValueError("invalid response envelope")
                        decisions.extend((agent, n, action, source) for n, (action, source)
                                         in enumerate(zip(actions, sources), 1))
                    events, trace = [], []

                    def record(agent, kind, payload, source):
                        events.append({"tick": tick, "tick_seed": tick_seed, "agent_id": agent,
                                       "action": kind, "payload": payload})
                        trace.append(source)

                    for agent, action_no, proposal, source in decisions:
                        kind, payload = economy.settle(tick, agent, proposal, action_no)
                        record(agent, kind, dict(payload, action_no=action_no), source)
                    economy.check()
                    for i, order in enumerate(economy.orders):
                        if order["due"] == tick:
                            record(order["buyer"], "due", {"order": i, "units": order["units"]},
                                   "engine:deadline")
                    with db:
                        db.execute("INSERT INTO batches VALUES (?, ?, ?)",
                                   (tick, json_lines(events), json_lines(trace)))
            finally:
                publish(self.directory, db)
        return {"ticks": min(ticks, TICK_LIMIT), "status": "TICK_LIMIT" if ticks >= TICK_LIMIT
                else "COMPLETED", "sha256": self.hash_log()}

    def hash_log(self):
        return hash_log(self.directory)


def metrics(directory):
    work = {str(agent): {"gather": 0, "process": 0, "trade": 0, "wait": 0,
                         "invalid": 0, "fulfilled": 0, "due": 0} for agent in AGENTS}
    delivered = Counter()
    with (Path(directory) / "events.jsonl").open(encoding="utf-8") as events:
        for line in events:
            event = json.loads(line)
            agent = work[str(event["agent_id"])]
            action, payload = event["action"], event["payload"]
            if action == "due":
                agent["due"] += 1
                agent["fulfilled"] += int(delivered[payload["order"]] == payload["units"])
            elif action == "rejected":
                agent["invalid"] += 1
            else:
                agent[action] += 1
                if action == "trade":
                    delivered[payload["order"]] += payload["units"]
    return {"agents": work, **{k: sum(a[k] for a in work.values())
                               for k in ("fulfilled", "due", "invalid")}}
