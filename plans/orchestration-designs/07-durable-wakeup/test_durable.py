import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest.mock import patch

import durable
from durable import Receiver, accept, database, init, run, stage, wake
from replay import compare


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        init(self.root)
        wake(self.root, "e", "t")

    def rows(self, db, sql):
        with database(self.root / db) as conn:
            return [tuple(row) for row in conn.execute(sql)]

    def ticket(self):
        return self.rows("local", "SELECT rev,checkpoint,status FROM ticket")[0]

    def calls(self):
        return [op for op, in self.rows("receiver", "SELECT operation FROM call ORDER BY rowid")]

    def cli(self, command, *args):
        process = subprocess.run([sys.executable, durable.__file__, command, "--", str(self.root), *args],
                                 text=True, capture_output=True, timeout=8)
        self.assertEqual(process.returncode, 0, process.stderr)
        return process.stdout.strip()

    def test_reader_contention_cannot_erase_manual_hold(self):
        self.assertEqual(self.cli("run", "e", "kill_before_send"), "killed")
        with database(self.root / "local") as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT rev FROM ticket").fetchall()
            self.assertEqual(self.cli("run", "e", "lost_unknown"), "busy")
            calls_while_busy = self.calls()
        # Later delivery encounters the same receiver fault with the lock released.
        after_unlock = self.cli("run", "e", "lost_unknown")
        replay = self.cli("run", "e")
        self.assertEqual((calls_while_busy, after_unlock, replay), ([], "manual", "manual"))
        self.assertEqual(self.ticket(), (1, "e", "manual"))
        self.assertEqual(self.calls(), ["lookup", "apply", "lookup"])
        self.assertEqual(self.rows("receiver", "SELECT key FROM effect"), [("t:e:0",)])
        self.assertEqual(self.cli("accept", "t", "1", "owner"), "refused")

    def test_cli_replays_option_like_event_id(self):
        self.assertEqual(self.cli("wake", "--help", "ci"), "queued")
        self.assertEqual(self.cli("run", "--help", "kill_before_send"), "killed")
        self.assertEqual(self.cli("wake", "--help", "ci"), "duplicate")
        self.assertEqual(self.cli("run", "--help"), "confirmed")
        self.assertEqual(self.rows("receiver", "SELECT key FROM effect"), [("ci:--help:0",)])

    def test_ac1_kill_and_restart(self):
        self.assertEqual(run(self.root, "e", "kill_before_send"), "killed")
        self.assertEqual(self.ticket(), (1, "e", "waiting_effect"))
        self.assertEqual(self.rows("local", "SELECT key,status FROM outbox"), [("t:e:0", "pending")])
        self.assertEqual(self.calls(), [])
        self.assertEqual(wake(self.root, "e", "t"), "duplicate")
        self.assertEqual(run(self.root, "e"), "confirmed")
        self.assertEqual(run(self.root, "e"), "confirmed")
        self.assertEqual(self.ticket(), (1, "e", "confirmed"))
        self.assertEqual(self.rows("receiver", "SELECT key FROM effect"), [("t:e:0",)])
        self.assertEqual(self.calls(), ["lookup", "apply"])
        self.assertEqual(self.rows("local", "SELECT * FROM acceptance"), [])

    def test_ac2_unknown_after_apply_survives_replay(self):
        self.assertEqual(run(self.root, "e", "lost_unknown"), "manual")
        self.assertEqual(run(self.root, "e"), "manual")
        self.assertEqual(accept(self.root, "t", 1, "KC"), "refused")
        self.assertEqual(self.ticket(), (1, "e", "manual"))
        self.assertEqual(self.rows("local", "SELECT status FROM outbox"), [("manual",)])
        self.assertEqual(self.rows("local", "SELECT * FROM acceptance"), [])
        self.assertEqual(self.rows("receiver", "SELECT key FROM effect"), [("t:e:0",)])
        self.assertEqual(self.calls(), ["lookup", "apply", "lookup"])

    def test_reconcile_kill_after_receiver_commit(self):
        self.assertEqual(run(self.root, "e", "kill_after_apply"), "killed")
        self.assertEqual(run(self.root, "e"), "confirmed")
        self.assertEqual(self.calls(), ["lookup", "apply", "lookup"])

    def test_lookup_unknown_blocks_send_and_later_events(self):
        self.assertEqual(run(self.root, "e", "lookup_down"), "manual")
        wake(self.root, "later", "t")
        self.assertEqual(run(self.root, "later"), "blocked")
        self.assertEqual(self.calls(), ["lookup"])
        self.assertEqual(self.rows("local", "SELECT consumed FROM inbox WHERE eventId='later'"), [(0,)])

    def test_lost_reply_and_revision_scoped_acceptance(self):
        self.assertEqual(run(self.root, "e", "lost_reply"), "confirmed")
        self.assertEqual(self.calls(), ["lookup", "apply", "lookup"])
        self.assertEqual(accept(self.root, "t", 0, "KC"), "refused")
        self.assertEqual(accept(self.root, "t", 1, "KC"), "accepted")
        self.assertEqual(accept(self.root, "t", 1, "KC"), "accepted")
        self.assertEqual(accept(self.root, "t", 1, "other"), "refused")
        wake(self.root, "next", "t")
        self.assertEqual(run(self.root, "next"), "confirmed")
        self.assertEqual(self.ticket(), (2, "next", "confirmed"))
        payload, = self.rows("receiver", "SELECT payload FROM effect WHERE key='t:next:0'")[0]
        self.assertEqual(json.loads(payload)["previous_checkpoint"], "e")
        self.assertEqual(self.rows("local", "SELECT * FROM acceptance"), [("t", 1, "KC")])

    def test_stale_worker_exits_without_consuming_its_event(self):
        wake(self.root, "winner", "t")
        real_tx = durable.transaction

        @contextmanager
        def competing_commit(conn):
            with patch.object(durable, "transaction", real_tx), database(self.root / "local") as rival:
                self.assertEqual(stage(rival, "winner")[0], "pending")
            with real_tx(conn):
                yield

        with patch.object(durable, "transaction", competing_commit), database(self.root / "local") as conn:
            self.assertEqual(stage(conn, "e"), ("conflict", None))
        self.assertEqual(self.rows("local", "SELECT consumed FROM inbox WHERE eventId='e'"), [(0,)])
        self.assertEqual(self.ticket(), (1, "winner", "waiting_effect"))
        self.assertEqual(self.calls(), [])

    def test_concurrent_replays(self):
        with ThreadPoolExecutor(4) as pool:
            outcomes = list(pool.map(lambda _: run(self.root, "e"), range(4)))
        self.assertIn("confirmed", outcomes)
        self.assertEqual(self.calls(), ["lookup", "apply"])
        self.assertEqual(self.ticket(), (1, "e", "confirmed"))

    def test_receiver_idempotence_and_payload_mismatch(self):
        receiver = Receiver(self.root / "receiver", "none")
        for _ in range(2):
            self.assertEqual(receiver.apply("t:e:0", "other"), "other")
        self.assertEqual(run(self.root, "e"), "manual")
        self.assertEqual(self.rows("receiver", "SELECT payload FROM effect"), [("other",)])
        self.assertEqual(self.calls(), ["apply", "apply", "lookup"])

    def test_outbox_failure_rolls_back_checkpoint_and_consumption(self):
        with database(self.root / "local") as conn:
            conn.execute("""CREATE TRIGGER broken BEFORE INSERT ON outbox
                            BEGIN SELECT RAISE(ABORT, 'injected'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                stage(conn, "e")
        self.assertEqual(self.ticket(), (0, None, "waiting_event"))
        self.assertEqual(self.rows("local", "SELECT consumed FROM inbox"), [(0,)])

    def test_empty_and_conflicting_delivery(self):
        self.assertEqual(run(self.root, "missing"), "empty")
        with self.assertRaises(ValueError):
            wake(self.root, "e", "different")
        self.assertEqual(self.ticket(), (0, None, "waiting_event"))

    def test_five_second_watchdog_reaps_stopped_worker(self):
        popen = durable.subprocess.Popen
        children = []

        def stopped_child(*args, **kwargs):
            child = popen(*args, **kwargs)
            os.kill(child.pid, signal.SIGSTOP)
            children.append(child)
            return child

        start = time.monotonic()
        with patch.object(durable.subprocess, "Popen", stopped_child):
            self.assertEqual(run(self.root, "e"), "timeout")
        self.assertLess(time.monotonic() - start, 6)
        self.assertEqual(children[0].returncode, -signal.SIGKILL)
        self.assertEqual(self.ticket(), (0, None, "waiting_event"))


class ComparisonTest(unittest.TestCase):
    def test_only_wakeup_changes(self):
        poll, enqueue = compare().values()
        for result in (poll, enqueue):
            self.assertLessEqual(result["runs"], 40)
            self.assertEqual(result["processed"], 10)
            self.assertEqual(result["status"], {"confirmed": 8, "manual": 2})
            self.assertEqual((result["effects"], result["sends"], result["accepted"]), (9, 9, 0))
        self.assertEqual([r[1:] for r in poll["receipts"]], [r[1:] for r in enqueue["receipts"]])
        self.assertEqual((poll["empty"], enqueue["empty"]), (25, 0))
        self.assertLess(enqueue["median_minutes"], poll["median_minutes"])


if __name__ == "__main__":
    unittest.main()
