import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from review_gate import initialize, submit


class ReviewGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.database = self.root / "gate.sqlite"
        initialize(self.database)
        self.adapter = self.root / "adapter"
        self.adapter.write_text("""#!/usr/bin/env python3
import json, sys, time
from pathlib import Path
root = Path(__file__).parent
cards = root / 'cards'
request = json.load(sys.stdin)
assert request['origin'].endswith('/pull/86#issuecomment-123') and request['probe'] == 'test'
if sys.argv[1] == 'submit':
    time.sleep(.08)
    with cards.open('a') as stream:
        print('card-1', file=stream)
    if (root / 'lost').exists():
        sys.exit(3)
else:
    print(json.dumps(cards.read_text().splitlines() if cards.exists() else []))
""")
        self.adapter.chmod(0o700)
        self.cmd = [sys.executable, str(Path(__file__).with_name("review_gate.py")),
                    "--database", str(self.database), "submit", "--adapter", str(self.adapter),
                    "86", "123", "test"]

    def run_cli(self):
        return subprocess.run(self.cmd, capture_output=True, text=True)

    def test_parallel_and_replay(self):
        workers = [subprocess.Popen(self.cmd, stdout=subprocess.PIPE, text=True) for _ in range(2)]
        for worker in workers:
            result = json.loads(worker.communicate(timeout=20)[0])
            self.assertIn(result["status"], ("submitted", "awaiting_readback"))
        for _ in range(3):
            self.assertEqual(json.loads(self.run_cli().stdout), {"status": "submitted", "card": "card-1"})
        self.assertEqual((self.root / "cards").read_text().splitlines(), ["card-1"])

    def test_lost_response_then_restart(self):
        (self.root / "lost").touch()
        self.assertEqual(self.run_cli().returncode, 1)
        self.assertEqual(json.loads(self.run_cli().stdout)["card"], "card-1")
        self.assertEqual((self.root / "cards").read_text().splitlines(), ["card-1"])

    def test_preexisting_duplicate_cards(self):
        (self.root / "cards").write_text("a\nb\n")
        self.assertEqual(json.loads(self.run_cli().stdout)["status"], "conflict")

    def test_interruption_before_external_write(self):
        def interrupted(action, request):
            if action == "lookup":
                return []
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            submit(self.database, 86, 123, "test", interrupted)
        self.assertEqual(json.loads(self.run_cli().stdout)["status"], "awaiting_readback")
        self.assertFalse((self.root / "cards").exists())
