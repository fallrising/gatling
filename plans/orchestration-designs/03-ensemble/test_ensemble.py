import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ensemble as e


class EnsembleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "run"
        self.spec = e.HERE / "spec.md"

    def prepare(self, n=3):
        proposals = e.generate(self.spec, n, self.root)
        return e.anonymize(proposals, rng=random.Random(4))

    def test_isolation_detects_input_copied_after_generation(self):
        proposals = e.generate(self.spec, 3, self.root)
        e.check_isolation(proposals)
        a, b, _ = proposals
        self.assertIn(e.INPUT_MARK, (a.ctx_dir / "input.json").read_text())
        self.assertEqual(e.read(a.ctx_dir / "raw.json")["marker"], e.INPUT_MARK)
        self.assertNotIn(e.INPUT_MARK, (b.ctx_dir / "input.json").read_text())
        for p in proposals:
            self.assertEqual((p.ctx_dir / "spec.md").read_bytes(), self.spec.read_bytes())
        (b.ctx_dir / "copied.json").write_bytes((a.ctx_dir / "input.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "P2: isolated input"):
            e.anonymize(proposals)
        self.assertFalse((self.root / "adjudication").exists())

    def test_missing_fixture_still_checks_failed_context_for_copied_input(self):
        original_read = e.read

        def missing_b(path):
            if path == e.HERE / "fixtures/b.json":
                raise FileNotFoundError(path)
            return original_read(path)

        with patch.object(e, "read", missing_b):
            proposals = e.generate(self.spec, 3, self.root)
        a, b, _ = proposals
        self.assertFalse((b.ctx_dir / "input.json").exists())
        self.assertEqual(e.read(b.ctx_dir / "failure.json"), {"error": "FileNotFoundError"})
        copied = b.ctx_dir / "copied.json"
        copied.write_bytes((a.ctx_dir / "input.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "P2: isolated input leaked"):
            e.anonymize(proposals)
        self.assertFalse((self.root / "adjudication").exists())
        copied.unlink()
        anon = e.anonymize(proposals, rng=random.Random(4))
        self.assertEqual(e.read(anon / "P2.anon.md"), {"status": "MISSING"})
        e.adjudicate(anon, self.spec)
        self.assertIn("P2: MISSING", (anon.parent / "result/report.md").read_text())

    def test_blind_input_detects_both_mapping_file_and_embedded_identity(self):
        anon = self.prepare()
        mapping = (self.root / "mapping.json").read_bytes()
        self.assertIn(e.IDENTITY_MARK.encode(), mapping)
        self.assertEqual([p["id"] for p in json.loads(mapping)], ["P3", "P2", "P1"])
        for path in anon.iterdir():
            for private in [e.INPUT_MARK, e.IDENTITY_MARK, "ctx/", "fixture-", "anon_path"]:
                self.assertNotIn(private, path.read_text())
        e.adjudicate(anon, self.spec, destination=self.root / "clean")
        leak = anon / "mapping.json"
        leak.write_bytes(mapping)
        with self.assertRaises(ValueError):
            e.adjudicate(anon, self.spec)
        leak.unlink()
        item = anon / "P2.anon.md"
        e.dump(item, e.read(item) | {"identity": e.IDENTITY_MARK})
        with self.assertRaises(ValueError):
            e.adjudicate(anon, self.spec)
        self.assertFalse((anon.parent / "result").exists())

    def test_anonymizer_failure_never_publishes_partial_inputs(self):
        proposals = e.generate(self.spec, 3, self.root)
        path = proposals[0].ctx_dir / "raw.json"
        raw = e.read(path)
        raw["proposal"]["evidence"].append("private-model/ctx/P1")
        e.dump(path, raw)
        with self.assertRaises(ValueError):
            e.anonymize(proposals, rng=random.Random(4))
        self.assertFalse((self.root / "adjudication/input").exists())
        self.assertFalse((self.root / "outbox").exists())

    def test_source_spec_edit_during_generation_only_applies_to_next_run(self):
        project = self.root.parent / "project"
        project.mkdir()
        shutil.copytree(e.HERE / "fixtures", project / "fixtures")
        source = project / "spec.md"
        original = self.spec.read_bytes()
        source.write_bytes(original)

        def edit_source_after_first_case(ctx):
            raw = e.render_fixture(ctx)
            if ctx.name == "P1":
                source.write_bytes(original.replace(b'"step_limit": 128', b'"step_limit": 1'))
            return raw

        with patch.object(e, "HERE", project):
            result = e.run(self.root, seed=4, render=edit_source_after_first_case)
            for ctx in (self.root / "ctx").iterdir():
                self.assertEqual((ctx / "spec.md").read_bytes(), original)
            for arm in result["review"].values():
                self.assertEqual(arm["limit"], 128)
            self.assertTrue((self.root / "outbox/report.json").is_file())
            with self.assertRaisesRegex(ValueError, "review step limit exceeded"):
                e.run(self.root.parent / "next-run", seed=4)

    def test_blind_replay_risks_scores_and_regression(self):
        result = e.run(self.root, seed=4)
        second = self.root.parent / "again"
        self.assertEqual(e.run(second, seed=4), result)
        records = [json.loads(row) for row in (self.root / "cross/review-log.jsonl").read_text().splitlines()]
        report = (self.root / "cross/report.md").read_text()
        self.assertEqual(report, (second / "cross/report.md").read_text())
        self.assertEqual([r["score"] for r in records[:3]], [6, 9, 12])
        for i, record in enumerate(records[:3], 1):
            self.assertEqual(record["case"], f"P{i}")
            self.assertTrue(record["risks"])
            self.assertIn(f"## P{i}: {record['verdict']}", report)
            self.assertIn(f"review-log.jsonl L{i}", report)
            self.assertEqual(set(record["votes"]), {"R1", "R2"})
            for vote in record["votes"].values():
                self.assertEqual(set(vote), {"compatibility", "failure", "resources"})
        self.assertEqual(records[2]["verdict"], "disqualified")
        self.assertEqual(records[2]["checks"][0]["observed"], "v1")
        decision = records[-1]["decision"]
        self.assertEqual(decision["winner"], "P2")
        self.assertEqual(decision["policy"], {"write": "invalidate", "offline": "error"})
        trial, = decision["integrations"]
        self.assertFalse(trial["accepted"])
        self.assertEqual(trial["checks"][1]["observed"], "v1")
        self.assertIn("離線寫後讀", report)
        self.assertEqual(result["review"]["single"]["winner"], "P1")
        self.assertEqual(result["generation"]["extra_steps"], 2)
        self.assertEqual([a["steps"] for a in result["review"].values()], [18, 30])
        self.assertEqual(e.read(self.root / "outbox/report.json")["comparison"], result)

    def test_missing_case_does_not_block_others(self):
        def fail_second(ctx):
            if ctx.name == "P2":
                raise RuntimeError("fixture generation failed")
            return e.render_fixture(ctx)
        result = e.run(self.root, seed=4, render=fail_second)
        report = (self.root / "cross/report.md").read_text()
        self.assertIn("P2: MISSING", report)
        self.assertIn("P3: disqualified", report)
        self.assertIn("P1: eligible", report)
        self.assertIsNone(result["review"]["cross"]["winner"])

    def test_missing_evidence_and_tie(self):
        anon = self.prepare(2)
        for f in anon.iterdir():
            e.dump(f, {"policy": {"write": "refresh", "offline": "error"},
                       "evidence": [], "improvement": {}})
        decision = e.adjudicate(anon, self.spec)
        self.assertIsNone(decision["winner"])
        self.assertIn("tied", decision["reason"])
        first = json.loads((anon.parent / "result/review-log.jsonl").read_text().splitlines()[0])
        self.assertEqual(first["score"], 0)

    def test_passing_integration_is_adopted(self):
        anon = self.prepare()
        path = anon / "P1.anon.md"
        e.dump(path, e.read(path) | {"improvement": {"write": "refresh"}})
        decision = e.adjudicate(anon, self.spec)
        self.assertTrue(decision["integrations"][0]["accepted"])
        self.assertEqual(decision["policy"]["write"], "refresh")

    def test_budget_and_count_bounds(self):
        for n in (0, 6):
            with self.assertRaises(ValueError):
                e.run(self.root, n=n)
        anon = self.prepare(5)
        spec = self.root / "bounded.md"
        spec.write_text(self.spec.read_text().replace('"step_limit": 128', '"step_limit": 1'))
        with self.assertRaisesRegex(ValueError, "limit exceeded"):
            e.adjudicate(anon, spec)
        self.assertFalse((anon.parent / "result").exists())
        self.assertLessEqual(e.adjudicate(anon, self.spec)["steps"], 128)
        with self.assertRaises(FileExistsError):
            e.run(self.root)
        self.assertIsNone(e.run(self.root.parent / "one", n=1)["review"]["cross"]["winner"])

    def test_export_failure_stops_after_one_attempt(self):
        rename = Path.rename
        attempts = []
        def export_failure(path, destination):
            if destination.name == "report.json":
                attempts.append(destination)
                raise OSError("outbox unavailable")
            return rename(path, destination)
        with patch.object(Path, "rename", export_failure), self.assertRaisesRegex(OSError, "outbox"):
            e.run(self.root, seed=4)
        self.assertEqual(attempts, [self.root / "outbox/report.json"])
        self.assertEqual(list((self.root / "outbox").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
