import asyncio
import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import claude_trial
from moderator import grade, interview
from replay import measure, prepare


class ModeratedHandoffTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "trial"

    def test_both_fresh_receivers_answer_all_five_and_record_costs(self):
        reports = measure(self.root)
        for arm, count in (("baseline", 2), ("shared", 1)):
            result = reports[arm]
            self.assertTrue(result["correct"], result)
            self.assertEqual(result["fields_correct"], dict.fromkeys(
                ["revision", "candidate", "todo", "question", "accepted", "handoff_status"], True))
            self.assertIs(result["response"]["accepted"], False)
            self.assertEqual(result["files_read"], count)
            self.assertGreater(result["elapsed_seconds"], 0)
            self.assertLess(result["elapsed_seconds"], 600)
            self.assertEqual(result["clarifications"], [])
            sender = result["sender"]
            self.assertGreater(sender["handoff_seconds"], 0)
            self.assertGreater(sender["packet_seconds"], 0)
            self.assertEqual(sender["total_seconds"], sender["handoff_seconds"] + sender["packet_seconds"])

    def test_private_grading_key_is_not_an_input_to_either_receiver(self):
        def changed_key(root, timings, scenario, checkpoint):
            arms = prepare(root, timings, scenario, checkpoint)
            key = root / "answer.json"
            expected = json.loads(key.read_text())
            expected["revision"] = "grader-only-value"
            key.write_text(json.dumps(expected))
            return arms

        with patch("replay.prepare", side_effect=changed_key):
            results = measure(self.root)
        for result in results.values():
            self.assertEqual(result["response"]["revision"], "r2")
            self.assertFalse(result["fields_correct"]["revision"])
            self.assertFalse(result["correct"])

    def test_claude_receiver_sends_one_packet_and_handles_clarification(self):
        arms = prepare(self.root)
        answer = {"revision": "from receiver"}
        events = iter([{"clarify": "Which candidate?"}, {"answer": answer}])

        def invoke(command, **kwargs):
            self.assertEqual(command[command.index("--tools") + 1], "")
            self.assertIn("--no-session-persistence", command)
            payload = json.loads(kwargs["input"])
            self.assertEqual(set(payload), {"packet", "clarifications"})
            self.assertEqual(set(payload["packet"]), {"api.json", "frontend.json"} | {
                "artifacts/" + entry.name for entry in (arms["baseline"][0].parent / "artifacts").iterdir()
            })
            self.assertEqual(list(Path(kwargs["cwd"]).iterdir()), [])
            self.assertGreater(kwargs["timeout"], 0)
            event = next(events)
            self.assertEqual(len(payload["clarifications"]), int("answer" in event))
            envelope = {"is_error": False, "result": json.dumps(event)}
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(envelope), stderr="")

        with patch("claude_trial.subprocess.run", side_effect=invoke):
            result = claude_trial.receive(arms["baseline"], "haiku")
        self.assertEqual(result["response"], answer)
        self.assertEqual(result["clarification_count"], 1)
        self.assertEqual(result["status"], "answered")

    def test_pairs_alternate_actual_calls_and_keep_failed_answers(self):
        mock = measure(self.root)
        (self.root / "report.json").write_text(json.dumps(mock))
        expected = json.loads((self.root / "answer.json").read_text())
        observed = []
        def receiver(paths, model):
            arm = "baseline" if len(paths) == 2 else "shared"
            observed.append(arm)
            answer = dict(expected)
            if len(observed) == 3:
                answer["accepted"] = True
            return {"response": answer, "status": "answered", "limit_seconds": 600,
                    "elapsed_seconds": 4 if arm == "baseline" else 3}
        with patch("claude_trial.receive", side_effect=receiver):
            pairs = claude_trial.measure_pairs(self.root, "offline", 2)
        self.assertEqual(observed, ["baseline", "shared", "shared", "baseline"])
        self.assertEqual([p["order"] for p in pairs], [observed[:2], observed[2:]])
        self.assertEqual([p["shared_minus_baseline_seconds"] for p in pairs], [-1, -1])
        self.assertTrue(pairs[0]["results"]["shared"]["correct"])
        self.assertFalse(pairs[1]["results"]["shared"]["correct"])

    def test_only_assigned_packet_delivered_to_each_receiver(self):
        arms = prepare(self.root)
        probe = self.root.parent / "probe.py"
        probe.write_text("import json, os, sys\nfrom pathlib import Path\n"
                         "print(json.dumps({'answer': {'names': sorted(os.listdir()), "
                         "'argc': len(sys.argv), 'cwd': str(Path.cwd())}}))")
        for arm, paths in arms.items():
            reply = asyncio.run(interview(paths, receiver=probe))["response"]
            self.assertEqual(reply["names"], sorted(["artifacts", *(p.name for p in paths)]))
            self.assertEqual(reply["argc"], 1)
            self.assertNotIn(self.root, Path(reply["cwd"]).parents)

    def test_clarification_and_current_candidate_acceptance(self):
        shared = prepare(self.root)["shared"]
        packet = json.loads(shared[0].read_text())
        current = packet["submission"][0]
        packet["submission"].insert(0, dict(current, id="older"))
        older = {"submission": "older", "digest": current["digest"], "reviewer": "owner"}
        packet["acceptance"] = [older]
        shared[0].chmod(0o644)
        for accepted in (False, True):
            if accepted:
                packet["acceptance"].append(dict(older, submission=current["id"]))
            shared[0].write_text(json.dumps(packet))
            reply = asyncio.run(interview(shared))
            self.assertEqual(reply["status"], "answered")
            self.assertIs(reply["response"]["accepted"], accepted)
            self.assertEqual(reply["clarification_count"], 1)
            self.assertTrue(reply["clarifications"][0]["reply"])

    def test_wrong_missing_or_mistyped_answer_fails_per_field(self):
        expected = {"revision": "r3", "candidate": "correct", "accepted": False}
        result = {"status": "answered", "response": {"revision": "r3", "accepted": 0},
                  "elapsed_seconds": 1, "limit_seconds": 600}
        grade(result, expected)
        self.assertFalse(result["correct"])
        self.assertEqual(result["fields_correct"], {"revision": True, "candidate": False, "accepted": False})
        result["response"]["candidate"] = "wrong"
        grade(result, expected)
        self.assertFalse(result["fields_correct"]["candidate"])

    def test_timeout_and_malformed_reply_are_reported(self):
        paths = prepare(self.root)["baseline"]
        agent = self.root.parent / "receiver.py"
        for code, limit, status in [("import time; time.sleep(20)", 0.1, "timeout"),
                                    ("print('invalid JSON')", 10, "receiver_error")]:
            agent.write_text(code)
            result = asyncio.run(interview(paths, receiver=agent, limit=limit))
            grade(result, json.loads((self.root / "answer.json").read_text()))
            self.assertEqual(result["status"], status)
            self.assertFalse(result["correct"])
            self.assertFalse(any(result["fields_correct"].values()))
