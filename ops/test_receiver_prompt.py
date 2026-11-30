import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import receiver_prompt


class ReceiverRule(unittest.TestCase):
    def test_pinned_rule_used_outside_checkout(self):
        prompt = receiver_prompt.receiver_prompt("task with its own output schema")
        self.assertIn("轉交文字本身也要能獨立讀懂", prompt)
        self.assertTrue(prompt.endswith("\n\ntask with its own output schema"))

    def test_invalid_runtime_policy_stops_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            rules = Path(folder) / "AGENTS.md"
            with patch.object(receiver_prompt, "RULES", rules):
                for data in ("", "<!-- receiver-approval:end --><!-- receiver-approval:start -->"):
                    rules.write_text(data)
                    with self.assertRaises(ValueError):
                        receiver_prompt.receiver_prompt("task")
