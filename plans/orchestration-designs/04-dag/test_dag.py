import concurrent.futures
from contextlib import closing
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import dag
from experiment import cases, graph


class DagTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "graph.json"
        self.folder = self.root / "demo"

    def compile(self, data):
        self.path.write_text(json.dumps(data))
        return dag.build(self.path)

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, dag.__file__, *map(str, args)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, expected, proc.stderr or proc.stdout)
        return json.loads(proc.stdout) if proc.stdout else proc.stderr

    def initialize(self, plan):
        self.folder.mkdir()
        with closing(dag.connect(self.folder, True)) as db:
            dag.initialize(db, "demo", plan, "dag")

    def test_ac1_cycle_starts_nothing(self):
        self.path.write_text(json.dumps(cases()["cycle"]))
        self.assertIn("cycle", self.cli("run", self.path, self.root, "demo", expected=1))
        self.assertFalse(self.folder.exists())
        self.assertFalse(list(self.root.rglob("*.start.json")))

    def test_compiler_contract_and_hash(self):
        node = dict(id="A", deps=[], argv=["fake", "ok"])
        self.assertEqual(len(self.compile({"nodes": [dict(node, id=str(i)) for i in range(12)]}).nodes), 12)
        for nodes in ([], [node]*13, [node, node], [dict(node, id="../A")],
                      [dict(node, deps=["B"])], [dict(node, deps="")], [dict(node, deps=["A", "A"])],
                      [dict(node, argv=[])], [dict(node, argv=["sh", "-c"])], [dict(node, argv="fake")]):
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                self.compile(dict(nodes=nodes))
        data = cases()["diamond"]
        plan = self.compile(data)
        data["nodes"][-1]["deps"].reverse()
        self.assertEqual(plan.graphHash, self.compile(data).graphHash)
        data["nodes"][0]["argv"][1] = "fail"
        self.assertNotEqual(plan.graphHash, self.compile(data).graphHash)

    def test_ac2_diamond(self):
        self.compile(cases()["failed-diamond"])
        result = self.cli("run", self.path, self.root, "demo", expected=2)
        self.assertEqual({n: s["state"] for n, s in result["steps"].items()},
                         dict(A="succeeded", B="failed", C="succeeded", D="skipped"))
        self.assertEqual(sorted(p.name for p in self.folder.glob("*.start.json")),
                         ["A.1.start.json", "B.1.start.json", "C.1.start.json"])

        self.assertIsNone(result["owner"])
        for _ in range(2):
            self.assertEqual(self.cli("accept", self.root, "demo", "reviewer")["owner"], "reviewer")
        self.cli("accept", self.root, "demo", "other", expected=1)

    def test_skip_propagates_in_reverse_input_order(self):
        plan = self.compile(cases()["transitive-skip"])
        result = dag.execute(self.root, "demo", plan, "dag")
        self.assertEqual([s["state"] for s in result["steps"].values()], ["failed", "skipped", "skipped"])

    def test_ac3_real_kill_after_receipt(self):
        self.compile(cases()["crash"])
        proc = subprocess.run([sys.executable, str(Path(dag.__file__).with_name("experiment.py")),
                               "--crash", self.root, self.path, "dag"])
        self.assertEqual(proc.returncode, -signal.SIGKILL)
        folder = self.root / "crash"
        self.assertEqual(json.loads((folder / "A.1.result.json").read_text())["result"], "succeeded")
        self.assertEqual(self.cli("status", self.root, "crash")["steps"]["A"]["state"], "running")
        for _ in range(2):
            run = self.cli("resume", self.path, self.root, "crash")
            self.assertTrue(all(s["state"] == "succeeded" for s in run["steps"].values()))
            self.assertIsNone(run["owner"])
        self.assertEqual(len(list(folder.glob("A.*.start.json"))), 1)
        self.assertEqual(self.cli("accept", self.root, "crash", "human")["owner"], "human")

    def test_hash_mismatch_preserves_interrupted_run(self):
        plan = self.compile(cases()["chain"])
        self.initialize(plan)
        with closing(dag.connect(self.folder)) as db:
            dag.claim(db, "demo", plan, "dag")
        self.compile(cases()["diamond"])
        self.assertIn("graphHash", self.cli("resume", self.path, self.root, "demo", expected=1))
        status = self.cli("status", self.root, "demo")
        self.assertEqual(status["steps"]["A"]["state"], "running")
        self.assertFalse(list(self.folder.glob("*.start.json")))

    def test_missing_receipt_and_fenced_manual_retry(self):
        plan = self.compile(cases()["chain"])
        self.initialize(plan)
        with closing(dag.connect(self.folder)) as db:
            dag.claim(db, "demo", plan, "dag")
            result = dag.execute(self.root, "demo", plan)
            self.assertEqual(result["steps"]["A"]["state"], "waiting")
            self.assertFalse(list(self.folder.glob("*.start.json")))
            self.cli("accept", self.root, "demo", "human", expected=1)
            self.cli("confirm", self.root, "demo", "A", 9, "retry", expected=1)
            self.cli("confirm", self.root, "demo", "A", 1, "retry")
            _, attempt = dag.claim(db, "demo", plan, "dag")
            self.assertEqual(attempt, 2)
            self.assertFalse(dag.finish(db, "demo", "A", 1, "failed"))
            # A receipt from an older generation cannot stand in for generation 2.
            path = dag.receipt_path(self.folder, "A", 2)
            path.write_text(json.dumps(dict(runId="demo", nodeId="A", attempt=1, result="succeeded")))
            run = dag.execute(self.root, "demo", plan)
            self.assertEqual(run["steps"]["A"]["state"], "waiting")

    def test_atomic_claims_under_contention(self):
        plan = self.compile(graph([(node, "", "ok") for node in "ABCDEF"]))
        self.initialize(plan)
        barrier = threading.Barrier(6)

        def compete(_):
            with closing(dag.connect(self.folder)) as db:
                barrier.wait(timeout=5)
                return dag.claim(db, "demo", plan, "dag")

        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            wins = [work for work in pool.map(compete, range(6)) if work]
        self.assertEqual(len(wins), 2)
        self.assertEqual(len({n.id for n, _ in wins}), 2)

    def test_concurrent_workers_and_coordinator_lock(self):
        plan = self.compile(graph([(node, "", "ok") for node in "AB"]))
        barrier = threading.Barrier(2)
        original = dag.invoke

        def overlap(*args):
            barrier.wait(timeout=5)
            with self.assertRaisesRegex(ValueError, "busy"):
                dag.execute(self.root, "demo", plan)
            original(*args)

        with patch.object(dag, "invoke", overlap):
            run = dag.execute(self.root, "demo", plan, "dag")
        self.assertTrue(all(s["state"] == "succeeded" for s in run["steps"].values()))

    def test_failure_propagates_while_another_confirmation_is_pending(self):
        self.compile(graph([("A", "", "timeout"), ("B", "", "timeout"),
                            ("C", "AB", "ok"), ("D", "C", "ok"), ("E", "", "ok")]))
        run = self.cli("run", self.path, self.root, "demo", expected=2)
        self.assertEqual([run["steps"][n]["state"] for n in "AB"], ["waiting", "waiting"])

        self.cli("confirm", self.root, "demo", "A", 1, "failed")
        run = self.cli("resume", self.path, self.root, "demo", expected=2)
        self.assertEqual({n: s["state"] for n, s in run["steps"].items()},
                         dict(A="failed", B="waiting", C="skipped", D="skipped", E="pending"))
        self.assertEqual(sorted(p.name for p in self.folder.glob("*.start.json")),
                         ["A.1.start.json", "B.1.start.json"])

        self.cli("confirm", self.root, "demo", "B", 1, "succeeded")
        run = self.cli("resume", self.path, self.root, "demo", expected=2)
        self.assertEqual(run["steps"]["E"]["state"], "succeeded")
        self.assertEqual(sorted(p.name for p in self.folder.glob("*.start.json")),
                         ["A.1.start.json", "B.1.start.json", "E.1.start.json"])
        self.assertIsNone(run["owner"])

    def test_timeout_stops_until_confirmation(self):
        plan = self.compile(graph([("A", "", "timeout"), ("B", "A", "ok")]))
        run = dag.execute(self.root, "demo", plan, "dag")
        self.assertEqual(run["steps"]["A"], dict(state="waiting", attempt=1, detail="timeout"))
        pid = json.loads((self.folder / "A.1.start.json").read_text())["pid"]
        self.assertFalse(Path(f"/proc/{pid}").exists())
        self.cli("resume", self.path, self.root, "demo", expected=2)
        self.assertEqual(len(list(self.folder.glob("*.start.json"))), 1)
        self.cli("confirm", self.root, "demo", "A", 1, "failed")
        run = self.cli("resume", self.path, self.root, "demo", expected=2)
        self.assertEqual(run["steps"]["B"]["state"], "skipped")
