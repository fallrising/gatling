import json
import subprocess
import sys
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

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(Path(swarm.__file__)), str(self.root), *args],
            text=True, capture_output=True,
        )

    def test_shared_path_with_missing_peer_stays_pending(self):
        for mode in ("flat", "tree"):
            for label, args, expected in [
                ("budget", ["--budget", "10"], []),
                ("crash", ["--crash", "t5"], ["t2", "t3", "t6", "t7"]),
            ]:
                with self.subTest(mode=mode, label=label):
                    self.root = self.root.parent / f"{mode}-{label}"
                    self.assertEqual(self.cli("--mode", mode, "--conflict", *args).returncode, 0)
                    report = swarm.read(self.root / "results/integration-report.json")
                    self.assertEqual([r["task_id"] for r in report["done"]], expected)
                    self.assertIn("t1", report["pending"])
                    self.assertIn("t4", report["pending"])
                    self.assertEqual(report["held_paths"], {swarm.SHARED: ["t5"]})
                    self.assertTrue((self.root / "candidates/t1/patch.json").is_file())
                    tree = swarm.read(self.root / "results/assembled.json")
                    self.assertEqual(tree[swarm.SHARED], {"version": 1})
                    self.assertEqual(self.cli("--resume-integration").returncode, 0)
                    replay = swarm.read(self.root / "results/integration-report.json")
                    self.assertEqual(replay["done"], report["done"])

    def test_edited_candidate_cannot_bypass_an_existing_outbox_id(self):
        for state in ("confirmed", "unknown"):
            with self.subTest(state=state):
                self.root = self.root.parent / state
                self.assertEqual(self.cli().returncode, 0)
                results = self.root / "results"
                report_path = results / "integration-report.json"
                record = swarm.read(report_path)["done"][0]
                receipt = results / (record["submit_id"] + ".json")
                candidate = self.root / record["patch_path"]
                original = swarm.read(candidate)
                if state == "unknown":
                    receipt.unlink()
                swarm.write(candidate, {k: v | {"revision": 2} for k, v in original.items()})
                replay = self.cli("--resume-integration")
                self.assertEqual(replay.returncode, 1)
                report = swarm.read(report_path)
                self.assertEqual(report["changed_submit_ids"], [record["submit_id"]])
                self.assertEqual(report["status"], "export_unknown" if state == "unknown" else "candidate_changed")
                self.assertEqual(report["pending"], ["t1"] if state == "unknown" else [])
                self.assertEqual(len(report["done"]), 7 if state == "unknown" else 8)
                self.assertEqual(report["unknown_submit_id"], record["submit_id"] if state == "unknown" else None)
                self.assertEqual(len(list((self.root / "outbox").glob("*.json"))), 8)
                swarm.write(candidate, original)
                if state == "unknown":
                    swarm.write(receipt, record)
                self.assertEqual(self.cli("--resume-integration").returncode, 0)
                self.assertEqual(len(swarm.read(report_path)["done"]), 8)

    def test_invalid_candidate_refreshes_report_from_receipts(self):
        for label, broken, missing_receipt in (
            ("truncated", "{", True),
            ("absent", None, False),
            ("wrong_paths", "{}", False),
            ("wrong_shape", '{"repo-1/package.json": null}', False),
        ):
            with self.subTest(label=label):
                self.root = self.root.parent / label
                self.assertEqual(self.cli().returncode, 0)
                results = self.root / "results"
                report_path = results / "integration-report.json"
                done = swarm.read(report_path)["done"]
                record = done[0]
                candidate = self.root / record["patch_path"]
                original = candidate.read_bytes()
                assembled = (results / "assembled.json").read_bytes()
                outbox = self.root / "outbox"
                intents = {p.name: p.read_bytes() for p in outbox.iterdir()}
                receipt = results / (record["submit_id"] + ".json")
                if missing_receipt:
                    receipt.unlink()
                if broken is None:
                    candidate.unlink()
                else:
                    candidate.write_text(broken)

                replay = self.cli("--resume-integration")
                self.assertEqual(replay.returncode, 1)
                report = swarm.read(report_path)
                self.assertEqual(report["status"], "export_unknown" if missing_receipt else "candidate_invalid")
                self.assertIn("t1", report["candidate_errors"])
                self.assertIsNone(report["global_fixture"])
                self.assertEqual(report["unknown_submit_id"], record["submit_id"] if missing_receipt else None)
                self.assertEqual(report["done"], done[1:] if missing_receipt else done)
                self.assertEqual(report["pending"], ["t1"] if missing_receipt else [])
                self.assertEqual({p.name: p.read_bytes() for p in outbox.iterdir()}, intents)
                self.assertEqual((results / "assembled.json").read_bytes(), assembled)
                self.assertEqual(receipt.exists(), not missing_receipt)

                candidate.write_bytes(original)
                if missing_receipt:
                    self.assertEqual(self.cli("--resume-integration").returncode, 1)
                    self.assertEqual(swarm.read(report_path)["status"], "export_unknown")
                    swarm.write(receipt, record)
                self.assertEqual(self.cli("--resume-integration").returncode, 0)
                self.assertEqual(swarm.read(report_path)["done"], done)

    def test_invalid_graph_rejected_before_launch(self):
        self.tasks[0]["deps"] = ["t4"]
        with self.assertRaisesRegex(ValueError, "dependency"):
            swarm.run(self.root, self.tasks)
        self.assertFalse(self.root.exists())


if __name__ == "__main__":
    unittest.main()
