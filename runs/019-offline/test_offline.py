import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import offline


class MemoryMailbox:
    def __init__(self):
        self.bodies = set()

    def send(self, body):
        self.bodies.add(body)


class DetachedTakeover(unittest.TestCase):
    def test_old_generation_and_repeated_receipt(self):
        job = "123"
        mail = MemoryMailbox()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            db = folder / "authority.sqlite"
            with patch.object(offline.os, "_exit", side_effect=SystemExit(75)), self.assertRaises(SystemExit):
                offline.authority(folder, job, mail, inject_fault=True)
            mail.send(offline.REQUEST)
            with sqlite3.connect(db) as conn:
                conn.execute("UPDATE lease SET expires_at=0")
            offline.authority(folder, job, mail)
            offline.authority(folder, job, mail)
            self.assertIn(offline.grant(2), mail.bodies)
            mail.send(offline.result(1))
            offline.authority(folder, job, mail)
            self.assertFalse(offline.lease.inspect(db, job)["effect"])
            with patch.object(offline.subprocess, "run") as check:
                offline.successor(folder, job, mail)
                offline.successor(folder, job, mail)
                check.assert_called_once()
            offline.authority(folder, job, mail)
            for _ in range(2):
                self.assertEqual(offline.authority(folder, job, mail), {"receipt_token": 2})
            self.assertEqual(offline.successor(folder, job, mail), {"receipt_token": 2})
            state = offline.lease.inspect(db, job)
            self.assertEqual(len(state["effect"]), 1)
            self.assertEqual(len(state["receipt"]), 1)

    def test_successor_grants_are_bounded_without_fault_injection(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            db = folder / "authority.sqlite"
            mail = MemoryMailbox()
            mail.send(offline.REQUEST)
            for expected in (1, 2):
                offline.authority(folder, "job", mail)
                offline.authority(folder, "job", mail)
                self.assertIn(offline.grant(expected), mail.bodies)
                with sqlite3.connect(db) as conn:
                    conn.execute("UPDATE lease SET expires_at=0")
            for _ in range(2):
                self.assertEqual(offline.authority(folder, "job", mail)["status"], "BLOCKED")
            self.assertEqual(offline.successor(folder, "job", mail), {"status": "BLOCKED"})
            state = offline.lease.inspect(db, "job")
            self.assertEqual(state["lease"][0]["token"], 2)
            self.assertFalse(state["receipt"])
