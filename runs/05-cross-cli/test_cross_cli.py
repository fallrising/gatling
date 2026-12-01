import json
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from capture import Capture, capture
from supervisor import ROOT, Supervisor, normalize, read, write


class Experiment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = read(ROOT / "orchestrator.json")
        self.task = read(ROOT / "fixtures/task.json")

    def start(self, name="trial"):
        return Supervisor(self.root / name, self.config, self.task)

    def journal(self, run):
        records = [json.loads(line) for line in (run.out / "run_log.ndjson").read_text().splitlines()]
        schema = read(ROOT / "schema/cli_result.v1.json")
        for record in records:
            result = record["normalized"]
            self.assertLessEqual(set(schema["required"]), result.keys())
            self.assertLessEqual(result.keys(), schema["properties"].keys())
            self.assertIn(result["status"], schema["properties"]["status"]["enum"])
        return records

    def test_ac2_ac3_controlled_switch(self):
        packages = []
        outputs = []
        for name, cli in (("baseline", "planner"), ("trial", "refactor")):
            self.config["steps"][1]["cli_id"] = cli
            run = self.start(name)
            run.invoke("plan")
            self.assertEqual(run.aggregate()["status"], "pending")
            bundle = run.out / "handoff"
            packages.append({p.name: p.read_bytes() for p in bundle.iterdir()})
            run.invoke("apply")
            self.assertEqual(run.aggregate()["status"], "success")
            first, second = self.journal(run)
            self.assertEqual(second["version_probe"]["stdout_raw"], "1.0\n")
            a, b = first["normalized"], second["normalized"]
            self.assertEqual((a["status"], b["status"], b["cli_id"]), ("success", "success", cli))
            self.assertEqual(a["stderr_raw"], "")
            self.assertEqual(read(bundle / "plan.json"), a["payload"])
            self.assertEqual(b["payload"]["received"], a["payload"])
            self.assertEqual(b["payload"]["base"], self.config["base"])
            self.assertEqual(b["payload"]["spec_version"], self.config["spec_version"])
            outputs.append((run.out / "apply/counter.py").read_text())
        self.assertFalse(read(ROOT / "adapters/refactor.yaml")["versions"]["1.0"]["resume"])
        self.assertEqual(packages[0], packages[1])
        self.assertEqual(outputs, ["def increment(total):\n    return total + 1\n"] * 2)

    def failed_plan(self):
        run = self.start()
        run.invoke("plan")
        run.invoke("apply")
        self.assertEqual(run.aggregate()["status"], "error")
        self.assertEqual(read(run.out / "supervisor_state.json")["status"], "blocked")
        self.assertFalse((run.out / "apply").exists())
        [record] = self.journal(run)
        return record

    def test_ac1_nonzero_partial(self):
        self.task["fixture"] = "partial"
        record = self.failed_plan()
        result = record["normalized"]
        self.assertEqual((record["process_exit"], result["exit_code"], result["status"]), (1, 1, "error"))
        self.assertEqual(result["stderr_raw"], "planner: incomplete plan\n保留原文\n")
        self.assertEqual(result["stdout_raw"], '{"plan":')
        self.assertIsNone(result["payload"])
        self.assertTrue(result["parse_detail"])

    def test_zero_empty(self):
        self.task["fixture"] = "empty"
        result = self.failed_plan()["normalized"]
        self.assertEqual((result["status"], result["exit_code"]), ("parse_error", 0))

    def test_parseable_nonzero_stays_error(self):
        response = Capture(1, 1, b'{"plan":[]}', b'diagnostic', None)
        result = normalize(self.config["steps"][0], response, "json-object")
        self.assertEqual((result["status"], result["payload"]), ("error", {"plan": []}))

    def test_envelope_required(self):
        response = Capture(0, 0, b'{"received":{}}', b'', None)
        result = normalize(self.config["steps"][1], response, "json-result-envelope")
        self.assertEqual(result["status"], "parse_error")

    def test_ac3_missing_artifact(self):
        for artifact in ("counter.py", "plan.json", "handoff.json"):
            with self.subTest(artifact=artifact):
                run = self.start(artifact)
                run.invoke("plan")
                (run.out / "handoff" / artifact).unlink()
                run.invoke("apply")
                self.assertIn(artifact, run.aggregate()["reason"])
                self.assertEqual(run.aggregate()["status"], "error")
                self.assertIn(artifact, self.journal(run)[-1]["normalized"]["stderr_raw"])
                self.assertFalse((run.out / "apply/counter.py").exists())

    def test_tampering_blocks(self):
        for file in ("handoff.json", "plan.json"):
            with self.subTest(file=file):
                run = self.start(file)
                run.invoke("plan")
                write(run.out / "handoff" / file, {})
                run.invoke("apply")
                self.assertIn(f"{file} digest mismatch", run.aggregate()["reason"])

    def test_effect_checked_immediately_before_next_step(self):
        self.task["effect_keys"] = ["edit:1"]
        for confirmed in (True, False):
            with self.subTest(confirmed=confirmed):
                run = self.start(str(confirmed))
                write(run.out / "effects.json", {"edit:1": "confirmed"})
                run.invoke("plan")
                if not confirmed:
                    write(run.out / "effects.json", {})
                run.invoke("apply")
                self.assertEqual((run.out / "apply").exists(), confirmed)
                self.assertEqual(run.aggregate()["status"], "success" if confirmed else "error")
                if not confirmed:
                    self.assertIn("edit:1", run.aggregate()["reason"])

    def test_timeout(self):
        self.config["timeout_seconds"] = 0.5
        self.task["fixture"] = "slow"
        record = self.failed_plan()
        self.assertEqual(record["reason"], "timeout")
        self.assertEqual(record["normalized"]["exit_code"], 124)
        self.assertEqual(record["normalized"]["stderr_raw"], "planner waiting\n")

    def test_stream_caps(self):
        for stream in ("stdout", "stderr"):
            with self.subTest(stream=stream):
                self.task["fixture"] = f"large_{stream}"
                run = self.start(stream)
                run.invoke("plan")
                [record] = self.journal(run)
                result = record["normalized"]
                used = record["version_probe"][f"{stream}_raw"] + result[f"{stream}_raw"]
                self.assertEqual(len(used.encode()), 65536)
                self.assertEqual((record["reason"], result["exit_code"]), (f"{stream} limit exceeded", 125))
                self.assertEqual(run.aggregate()["status"], "error")

    def test_exact_limit_is_valid(self):
        result = capture([sys.executable, "-c", "print('x' * 3)"], self.root, time.monotonic() + 5,
                         {"stdout": 4, "stderr": 4})
        self.assertEqual((result.stdout, result.exit_code), (b"xxx\n", 0))

    def test_max_steps(self):
        self.config["max_steps"] = 1
        run = self.start()
        run.invoke("plan")
        self.assertIn("maximum step count", run.aggregate()["reason"])
        self.assertEqual(self.journal(run), [])

    def test_unknown_version(self):
        self.config["steps"][1]["version"] = "2"
        run = self.start()
        run.invoke("plan")
        run.invoke("apply")
        self.assertIn("unregistered capability", run.aggregate()["reason"])
        self.assertFalse((run.out / "apply").exists())

    def test_installed_version_mismatch(self):
        run = self.start()
        run.invoke("plan")
        with patch("supervisor.capture", return_value=Capture(0, 0, b"1.1\n", b"", None)) as probe:
            run.invoke("apply")
        self.assertEqual(probe.call_count, 1)
        self.assertEqual(probe.call_args.args[0][-1], "--version")
        self.assertIn("expected version 1.0", run.aggregate()["reason"])
        self.assertEqual(self.journal(run)[1]["normalized"]["status"], "error")
        self.assertFalse((run.out / "apply/counter.py").exists())

    def test_edit_outside_declared_scope(self):
        self.task["path"] = "other.py"
        run = self.start()
        run.invoke("plan")
        run.invoke("apply")
        self.assertEqual(run.aggregate()["status"], "error")
        self.assertIn("outside writable scope", self.journal(run)[1]["normalized"]["stderr_raw"])
        self.assertEqual(list((run.out / "apply").iterdir()), [])

    def cli(self, name, arm="trial"):
        task_path = self.root / "task.json"
        write(task_path, self.task)
        out = self.root / name
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "supervisor.py"),
                               "--arm", arm, "--out", str(out), "--task", str(task_path)],
                              capture_output=True, text=True, timeout=15)
        return out, proc.returncode, json.loads(proc.stdout)

    def test_nonfinite_json_stops_before_handoff(self):
        self.task["fixture"] = "nonfinite"
        out, code, summary = self.cli("nonfinite")
        self.assertEqual((code, summary["status"]), (1, "error"))
        result = json.loads((out / "run_log.ndjson").read_text())["normalized"]
        self.assertEqual((result["status"], result["exit_code"]), ("parse_error", 0))
        self.assertIn("NaN", result["stdout_raw"])
        self.assertIsNone(result["payload"])
        self.assertFalse((out / "handoff").exists())
        self.assertFalse((out / "apply").exists())

    def test_keyword_rename_cannot_succeed(self):
        self.task["to"] = "class"
        for arm in ("baseline", "trial"):
            with self.subTest(arm=arm):
                out, code, summary = self.cli(arm, arm)
                self.assertEqual((code, summary["status"], summary["current_step"]), (1, "error", "apply"))
                self.assertFalse((out / "apply/counter.py").exists())

    def test_missing_source_preserves_receiver_diagnostic(self):
        run = self.start()
        run.invoke("plan")
        (run.out / "handoff/counter.py").unlink()
        run.invoke("apply")
        records = self.journal(run)
        self.assertEqual(len(records), 2)
        receiver = records[-1]
        self.assertEqual(receiver["version_probe"]["stdout_raw"], "1.0\n")
        result = receiver["normalized"]
        self.assertEqual((result["cli_id"], result["status"]), ("refactor", "error"))
        self.assertIn("counter.py", run.aggregate()["reason"])
        self.assertFalse((run.out / "apply/counter.py").exists())

    def test_refuse_to_reuse_run(self):
        self.start()
        with self.assertRaises(FileExistsError):
            self.start()


if __name__ == "__main__":
    unittest.main()
