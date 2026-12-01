import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from economy import AGENTS, Economy, scenario
from experiment import BASE, CACHE, HAND, experiment, freeze
from journal import canonical, digest, journal, lookup_receipt, recover
from simulation import Engine, FrozenRuntime, metrics, response_key


def records(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


class SimulationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_paired_runs_and_clock_localization(self):
        root = self.root / "trial"
        report = experiment(root)
        self.assertEqual(report["ac1"]["status"], "MATCH")
        self.assertEqual((root / "baseline/events.jsonl").read_bytes(),
                         (root / "repeat/events.jsonl").read_bytes())
        diff = report["ac2"]
        self.assertEqual(diff["status"], "REPRODUCIBILITY_BROKEN")
        self.assertNotEqual(*diff["hashes"])
        for entry in diff["first_difference"]:
            self.assertEqual((entry["tick"], entry["agent_id"]), (2, 0))
            file_line, function = entry["source"].split()
            file, line = file_line.split(":")
            self.assertEqual(function, "clock_units")
            self.assertIn("return clock // 100",
                          Path(__file__).with_name(file).read_text().splitlines()[int(line) - 1])
        for clock, qty in [(100, 1), (200, 2)]:
            event, = [e for e in records(root / str(clock) / "events.jsonl")
                      if (e["tick"], e["agent_id"], e["action"]) == (2, 0, "trade")]
            self.assertEqual(event["payload"]["units"], qty)
        for arm, expected in (("baseline", 5), ("paired", 6), ("swapped", 5)):
            self.assertEqual((report[arm]["fulfilled"], report[arm]["due"]), (expected, 10))
            self.assertEqual(len(report[arm]["agents"]), 10)

    def test_hand_count_and_replay_preserve_balances(self):
        fixture = scenario(hand_count=True)
        path = self.root / "with-replay"
        runtime = FrozenRuntime(CACHE)
        Engine(path, runtime, fixture).run(42, HAND, 1)
        events = records(path / "events.jsonl")
        self.assertEqual((metrics(path)["fulfilled"], metrics(path)["due"]), (7, 10))
        self.assertEqual(sum(e["action"] == "trade" for e in events), 7)
        reasons = [e["payload"]["reason"] for e in events if e["action"] == "rejected"]
        self.assertCountEqual(reasons, ["insufficient stock or funds"] * 3 + ["replayed receipt"])
        economy = Economy(fixture)
        for event in events:
            if event["action"] == "trade":
                p = event["payload"]
                action = {k: p[k] for k in ("receipt", "order", "units")}
                kind, _ = economy.settle(1, event["agent_id"], dict(action, action="trade"), 1)
                self.assertEqual(kind, "trade")
        before = canonical([economy.accounts, economy.filled])
        kind, reason = economy.settle(1, 0, {"action": "trade", "order": 0, "receipt": "0-1",
                                             "units": 1}, 2)
        self.assertEqual((kind, reason["reason"]), ("rejected", "replayed receipt"))
        self.assertEqual(before, canonical([economy.accounts, economy.filled]))
        self.assertEqual(sum(a["points"] for a in economy.accounts), 80)
        economy.check()

    def test_versioned_misses_emit_no_partial_tick(self):
        cache = json.loads(CACHE.read_bytes())
        path = self.root / "original"
        Engine(path, FrozenRuntime(CACHE)).run(42, BASE, 2)
        events = records(path / "events.jsonl")
        fixture = scenario()
        view = Economy(fixture).view(1, events[0]["tick_seed"], 0)
        key = response_key(view, "fixed")
        self.assertIn(key, cache)
        original = self.root / "single.cache"
        original.write_bytes(canonical({key: cache[key]}))
        for name, rules in [("changed_rules", "orders-2"), ("changed_view", "orders-1")]:
            altered = scenario()
            if name == "changed_view":
                altered["accounts"][0]["raw"] += 1
            changed = Economy(altered).view(1, view["tick_seed"], 0)
            missing = response_key(changed, "fixed", rules)
            self.assertNotEqual(key, missing)
            with self.assertRaisesRegex(LookupError, missing):
                Engine(self.root / name, FrozenRuntime(original, rules_version=rules), altered
                       ).run(42, BASE, 2)
            self.assertEqual((self.root / name / "events.jsonl").read_bytes(), b"")
        # Remove a late decision from tick two after tick one can commit.
        class Capture(FrozenRuntime):
            def decide(self, view, model_id):
                if view["tick"] == 2 and view["agent_id"] == 9:
                    self.last_key = response_key(view, model_id)
                return super().decide(view, model_id)
        capture = Capture(CACHE)
        Engine(self.root / "capture", capture).run(42, BASE, 2)
        del cache[capture.last_key]
        original.write_bytes(canonical(cache))
        with self.assertRaisesRegex(LookupError, capture.last_key):
            Engine(self.root / "miss", FrozenRuntime(original)).run(42, BASE, 2)
        self.assertEqual(records(self.root / "miss/events.jsonl"), [e for e in events if e["tick"] == 1])

    def test_nonconverging_stops_at_cap(self):
        class Idle:
            def decide(self, view, model_id):
                return [{"action": "wait"}], ["idle-rule"]
        root = self.root / "cap"
        result = Engine(root, Idle()).run(42, BASE, 1001)
        events = records(root / "events.jsonl")
        self.assertEqual((result["ticks"], result["status"]), (1000, "TICK_LIMIT"))
        self.assertEqual(sum(e["action"] == "wait" for e in events), 10000)
        self.assertEqual(events[-1]["tick"], 1000)
        self.assertEqual(result["sha256"], digest((root / "events.jsonl").read_bytes()))

    def test_opening_views_and_illegal_actions(self):
        class Policy:
            def decide(self, view, model_id):
                if view["agent_id"] == 0:
                    view["accounts"][0]["points"] = -100
                    return [{"action": "gather"}, {"action": "process"}, {"action": "gather"}], ["test"] * 3
                if view["agent_id"] == 1:
                    self.observed = view["accounts"][0]
                return [None], ["test"]
        policy = Policy()
        Engine(self.root, policy).run(42, dict(reversed(list(BASE.items()))), 1)
        events = records(self.root / "events.jsonl")
        self.assertEqual(policy.observed, scenario()["accounts"][0])
        self.assertEqual([e["agent_id"] for e in events], [0, 0, 0, *range(1, 10)])
        self.assertEqual([e["action"] for e in events[:3]], ["gather", "rejected", "rejected"])
        self.assertEqual(events[2]["payload"]["reason"], "quota")

    def test_outbox_recovers_exact_prefix_and_fails_closed(self):
        path = self.root / "run"
        engine = Engine(path, FrozenRuntime(CACHE))
        expected = engine.run(42, BASE, 2)["sha256"]
        events = path / "events.jsonl"
        full = events.read_bytes()
        events.write_bytes(full[:17])
        (path / "sources.jsonl").unlink()
        self.assertEqual(recover(path), expected)
        self.assertEqual(recover(path), expected)
        self.assertEqual(events.read_bytes(), full)
        self.assertEqual(len(records(path / "sources.jsonl")), len(records(events)))
        with self.assertRaises(FileExistsError):
            engine.run(42, BASE, 2)
        with journal(path, fresh=False), self.assertRaises(BlockingIOError):
            recover(path)
        events.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            recover(path)
        with self.assertRaisesRegex(LookupError, "UNKNOWN_RECEIPT"):
            lookup_receipt(self.root, expected)
        (self.root / expected).write_bytes(canonical({"sha256": expected}))
        self.assertEqual(lookup_receipt(self.root, expected), expected)

    def test_process_exit_after_first_tick_commit(self):
        path = self.root / "interrupted"
        program = """
import os
import sys
from experiment import BASE, CACHE
from simulation import FrozenRuntime, Engine

class Interrupted(FrozenRuntime):
    def decide(self, view, model_id):
        if view["tick"] == 2:
            os._exit(37)
        return super().decide(view, model_id)

Engine(sys.argv[1], Interrupted(CACHE)).run(42, BASE, 2)
"""
        child = subprocess.run([sys.executable, "-B", "-c", program, str(path)],
                               cwd=Path(__file__).parent)
        self.assertEqual(child.returncode, 37)
        expected = Engine(self.root / "one-tick", FrozenRuntime(CACHE)).run(42, BASE, 1)
        self.assertEqual(recover(path), expected["sha256"])

    def test_fixture_regenerates_byte_for_byte(self):
        new = self.root / "responses.cache"
        freeze(new)
        self.assertEqual(CACHE.read_bytes(), new.read_bytes())


if __name__ == "__main__":
    unittest.main()
