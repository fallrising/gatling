import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import package

deliver = package.deliver


@unittest.skipUnless(shutil.which("bwrap"), "requires Linux bubblewrap")
class GeneratedTestLimits(unittest.TestCase):
    def test_effective_limits_and_legacy_entry_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            probe = ("import resource as r, json; print(json.dumps([r.getrlimit(k) for k in "
                     "(r.RLIMIT_AS, r.RLIMIT_CPU, r.RLIMIT_NPROC, r.RLIMIT_FSIZE)]))")
            caps = [deliver.TEST_ADDRESS_SPACE, deliver.TEST_CPU_SECONDS, 1, deliver.TEST_OUTPUT_BYTES + 1]
            self.assertEqual(json.loads(deliver.sandbox(folder, "-c", probe)), [[n, n] for n in caps])
            shutil.copy(package.ROOT / "deliveries/46/4119f81b4503c942/solution.py", folder)
            shutil.copy(package.ROOT / "runs/012-development/acceptance.py", folder)
            self.assertIn("83 C002", deliver.sandbox(folder, "acceptance.py"))

    def test_queue_continues_after_bounded_failures(self):
        bodies = {
            "01-output": "import os; os.write(1, b'a'*640); os.write(2, b'b'*640)",
            "02-memory": "bytearray(40 * 1024 * 1024)",
            "03-process": "import subprocess; subprocess.run(['/usr/bin/true'], check=True)",
            "04-wall": "import time; time.sleep(5)",
            "05-cpu": "import time\nwhile time.process_time() < 3: pass",
            "06-normal": "self.assertEqual(2 + 2, 4)",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            queue = root / "queue"
            package.dispatch.initialize(queue)
            for key, body in bodies.items():
                folder = root / key
                folder.mkdir()
                lines = "\n".join("        " + line for line in body.splitlines())
                (folder / "test_solution.py").write_text(
                    "import unittest\nclass Generated(unittest.TestCase):\n    def test_case(self):\n" + lines + "\n")
                package.dispatch.enqueue(queue, {"id": key}, lambda job: None)

            def execute(job):
                wall = 1 if job["id"] == "04-wall" else 8
                with patch.object(deliver, "TEST_WALL_SECONDS", wall):
                    deliver.sandbox(root / job["id"], "-c", deliver.UNITTEST)
                return "PASS"

            with patch.object(deliver, "TEST_OUTPUT_BYTES", 1024), patch.object(deliver, "TEST_CPU_SECONDS", 1), patch.object(
                    deliver, "TEST_ADDRESS_SPACE", 32 * 1024 * 1024):
                package.dispatch.drain(queue, execute)
            results = {key: json.loads((queue / "receipts" / key).read_text())["result"] for key in bodies}
            self.assertEqual(results, {
                "01-output": "BLOCKED: sandbox output limit exceeded",
                "02-memory": "BLOCKED: CalledProcessError",
                "03-process": "BLOCKED: CalledProcessError",
                "04-wall": "BLOCKED: TimeoutExpired",
                "05-cpu": "BLOCKED: CalledProcessError",
                "06-normal": "PASS",
            })
            self.assertFalse(any((queue / "pending").iterdir()))
