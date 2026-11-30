import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import oracle
import package

ROOT = Path(__file__).resolve().parents[1]
C002 = dict(version=1, kind="python-function", repo="fallrising/gatling", issue=46,
            source_sha="3f79ddd8fa4e2f0f077d37dc781886c7d7cfcc16",
            spec="cases/C002-mkfk-committed-fetch.md", acceptance="runs/012-development/acceptance.py",
            entrypoint="committed_fetch")


def job(profile):
    return {"id": package.digest(profile), "package": profile}


def other():
    p = dict(C002, entrypoint="twice", acceptance="cases/twice.json")
    text = json.dumps({"version": 1, "entrypoint": "twice", "cases": [{"args": [4], "expected": 8}]})
    return p, oracle.select(p, "fixture", text)


class HostOracle(unittest.TestCase):
    def test_historical_profile_is_bound_to_original_oracle_and_api(self):
        self.assertEqual(job(C002)["id"], "4119f81b4503c942185f875a4cf17b783081137684402a1907b082a2fe5f9f29")
        self.assertEqual(len(oracle.select(C002, oracle.C002_BLOB, "")), 83)
        for p, blob in [(dict(C002, entrypoint="different"), oracle.C002_BLOB), (C002, "different")]:
            with self.assertRaises(ValueError):
                oracle.select(p, blob, "")

    def test_profile_count_identity_and_comparison(self):
        p, cases = other()
        for changes in [dict(entrypoint="other"), dict(cases=[]), dict(cases=cases * 257)]:
            profile = dict(version=1, entrypoint="twice", cases=cases)
            profile.update(changes)
            with self.assertRaises(ValueError):
                oracle.select(p, "fixture", json.dumps(profile))
        for reply in [None, {}, {"after": [4]}, {"value": 8, "after": []}, {"value": 8.0, "after": [4]}]:
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                oracle.verify(".", job(p), cases, lambda *args: reply)
        with self.assertRaises(ValueError):
            oracle.verify(".", dict(job(p), id="0" * 64), cases)


@unittest.skipUnless(shutil.which("bwrap"), "requires Linux bubblewrap")
class SandboxedCandidate(unittest.TestCase):
    def run_submission(self, code, p, cases):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "solution.py").write_text(code)
            return oracle.verify(folder, job(p), cases)

    def test_original_delivery_and_second_api(self):
        code = (ROOT / "deliveries/46/4119f81b4503c942/solution.py").read_text()
        self.assertEqual(self.run_submission(code, C002, oracle.c002_cases())["cases"], 83)
        p, cases = other()
        self.assertEqual(self.run_submission("def twice(x): return 2*x", p, cases)["cases"], 1)

    def test_exit_zero_truncated_reply_wrong_api_and_mutation(self):
        p, cases = other()
        for code in ["raise SystemExit(0)", "print('{', end=''); raise SystemExit(0)",
                     "def other(x): return x", "def twice(x): return 0"]:
            with self.subTest(code=code), self.assertRaises((ValueError, subprocess.CalledProcessError)):
                self.run_submission(code, p, cases)
        with self.assertRaises(ValueError):
            self.run_submission("def twice(x): x.clear(); return 8", p, [{"args": [[4]], "expected": 8}])
