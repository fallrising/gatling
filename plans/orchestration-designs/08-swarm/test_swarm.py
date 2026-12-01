import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import swarm


class SwarmTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "run"
        path = Path(__file__).with_name("tasks.jsonl")
        self.tasks = [json.loads(line) for line in path.read_text().splitlines()]

    def test_controlled_flat_and_tree(self):
        results = []
        for mode in ("flat", "tree"):
            root = self.root / mode
            report = swarm.run(root, self.tasks, mode)
            results.append(report["done"])
            self.assertEqual(report["status"], "complete")
            self.assertEqual(len({r["submit_id"] for r in report["done"]}), 8)
            self.assertTrue(all(r["accepted"] is None for r in report["done"]))
            self.assertEqual(swarm.read(root / "acceptance.json"), {})
            self.assertEqual(report["budget"], dict(limit=100, reserved=0, used=48))
            schedule = swarm.read(root / "schedule.json")
            owners = {t["owner"] for t in schedule["tasks"]}
            self.assertEqual(len(owners), 2 if mode == "tree" else 1)
            samples = swarm.read(root / "pool.json")["active_by_tick"]
            self.assertEqual(max(map(len, samples)), 3)
            for task in self.tasks:
                ticks = [i for i, sample in enumerate(samples) if task["task_id"] in sample]
                self.assertEqual(len(ticks), 6)
                for dep in task["deps"]:
                    self.assertLess(max(i for i, s in enumerate(samples) if dep in s), min(ticks))
        self.assertEqual(*results)

    def test_ten_percent_outputs_partial_results(self):
        report = swarm.run(self.root, self.tasks, budget=10)
        self.assertEqual(report["status"], "partial")
        self.assertEqual([r["task_id"] for r in report["done"]], ["t1"])
        self.assertEqual(report["pending"], [t["task_id"] for t in self.tasks[1:]])
        self.assertEqual(report["budget"]["used"], 6)
        self.assertIsNotNone(report["stopped_at"])
        self.assertEqual(report, swarm.read(self.root / "results/integration-report.json"))
        for r in report["done"]:
            self.assertEqual(r, swarm.read(self.root / "results" / (r["submit_id"] + ".json")))

    def test_estimates_cannot_overdraw_meter(self):
        for task in self.tasks:
            task["est_tokens"] = 0
        for limit in (0, 5, 6, 12, 17, 18, 19, 47, 48):
            report = swarm.run(self.root / str(limit), self.tasks, budget=limit)
            self.assertEqual(len(report["done"]), limit // 6)
            self.assertLessEqual(report["budget"]["used"], limit)
            self.assertEqual(report["budget"]["reserved"], 0)

    def test_crash_releases_unused_reservation_and_blocks_dependants_only(self):
        report = swarm.run(self.root, self.tasks, budget=39, crash="t1")
        self.assertEqual(set(report["failed"]), {"t1"})
        self.assertEqual(report["pending"], ["t1", "t4"])
        self.assertEqual(report["budget"], dict(limit=39, used=39, reserved=0))
        self.assertEqual(len(report["done"]), 6)
        self.assertEqual(report["status"], "partial")

    def test_locally_valid_cross_module_conflict(self):
        report = swarm.run(self.root, self.tasks, conflict=True)
        self.assertFalse(report["global_fixture"])
        self.assertEqual(report["status"], "conflict")
        self.assertEqual(report["done"], [])
        self.assertEqual(len(report["pending"]), 8)
        conflict, = report["conflicts"]
        self.assertEqual(conflict["path"], swarm.SHARED)
        self.assertEqual(conflict["owners"], ["module-a", "module-b"])
        self.assertEqual(conflict["incompatible_consumers_by_writer"], {"t1": ["t5"], "t5": ["t1"]})
        plan = swarm.read(self.root / "schedule.json")
        for task in plan["tasks"]:
            candidate = swarm.read(self.root / "candidates" / task["task_id"] / "patch.json")
            self.assertTrue(swarm.fixture(plan["base"] | candidate, [task]))
        self.assertFalse((self.root / "outbox").exists())

    def test_restart_after_lost_ack_and_unknown_receipt(self):
        original_write = swarm.write

        def lose_response(path, value):
            original_write(path, value)
            if path.parent.name == "results" and "submit_id" in value:
                raise OSError("lost response")

        with patch.object(swarm, "write", lose_response):
            first = swarm.run(self.root, self.tasks)
        self.assertEqual(len(first["done"]), 8)
        swarm.write(self.root / "acceptance.json", {"reviewer": "test"})
        self.assertEqual(swarm.integrate(self.root)["done"], first["done"])
        receipt = self.root / "results" / (first["done"][0]["submit_id"] + ".json")
        receipt.unlink()
        report = swarm.integrate(self.root)
        self.assertEqual(report["status"], "export_unknown")
        self.assertEqual(report["unknown_submit_id"], first["done"][0]["submit_id"])
        self.assertEqual(report["done"], first["done"][1:])
        self.assertFalse(receipt.exists())
        self.assertEqual(swarm.read(self.root / "acceptance.json"), {"reviewer": "test"})

    def test_unknown_first_export_stops_further_sends(self):
        original_write = swarm.write

        def unavailable(path, value):
            if path.parent.name == "results" and "submit_id" in value:
                raise OSError("no receipt")
            original_write(path, value)

        with patch.object(swarm, "write", unavailable):
            first = swarm.run(self.root, self.tasks)
        again = swarm.integrate(self.root)
        for report in (first, again):
            self.assertEqual(report["status"], "export_unknown")
            self.assertEqual(report["done"], [])
            self.assertEqual(len(report["pending"]), 8)
        self.assertEqual(len(list((self.root / "outbox").iterdir())), 1)

    def test_invalid_graph_rejected_before_launch(self):
        self.tasks[0]["deps"] = ["t4"]
        with self.assertRaisesRegex(ValueError, "dependency"):
            swarm.run(self.root, self.tasks)
        self.assertFalse(self.root.exists())


if __name__ == "__main__":
    unittest.main()
