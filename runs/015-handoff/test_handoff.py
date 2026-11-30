import json
import unittest
from unittest.mock import patch

import handoff


class HandoffTest(unittest.TestCase):
    def test_unresolved_decision_blocks_before_agent(self):
        for record in [{}, {"human_decision": "choose base"}]:
            with self.subTest(record=record), patch.object(handoff, "read", return_value=json.dumps(record)):
                self.assertTrue(handoff.assess(handoff.JOB).startswith("BLOCKED"))

    def test_pinned_dispatch(self):
        job = dict(handoff.JOB, id="replay-02")
        handoff.validate(job)
        for changed in [dict(job, sha="main"), dict(job, issue=99), dict(job, id="../bad")]:
            with self.assertRaises(ValueError):
                handoff.validate(changed)
