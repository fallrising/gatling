import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from collect import collect, MODEL


class Collection(unittest.TestCase):
    def test_completed_slots_are_never_resampled(self):
        reply = json.dumps(dict(result="vote", modelUsage={MODEL: {}}, num_turns=2, subtype="success"))
        with tempfile.TemporaryDirectory() as tmp, patch("collect.subprocess.run") as invoke:
            invoke.return_value.stdout = reply
            invoke.return_value.returncode = 0
            directory = Path(tmp) / "receipts"
            self.assertEqual(collect(directory), 0)
            self.assertEqual(collect(directory), 0)
            self.assertEqual(invoke.call_count, 6)

    def test_unresolved_slot_stops_before_a_call(self):
        with tempfile.TemporaryDirectory() as tmp, patch("collect.subprocess.run") as invoke:
            directory = Path(tmp)
            (directory / "lease-R1.json").write_text('{"status":"started"}')
            with self.assertRaises(RuntimeError):
                collect(directory)
            invoke.assert_not_called()
