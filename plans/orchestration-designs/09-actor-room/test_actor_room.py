import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from actor_room import Conflict, MailboxFull, Room, Stopped, encode


class ActorRoomTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "room.db"
        self.now = 0
        self.open_room()

    def open_room(self):
        self.room = Room(self.path, "R", clock=lambda: self.now)
        self.addCleanup(self.room.close)

    def state(self, actor):
        return tuple(self.room.db.execute(
            "SELECT last_seq,value,failures,stopped FROM state WHERE actor=?", (actor,)
        ).fetchone())

    def test_ac1_ordered_concurrent_batches_across_unload(self):
        def send(i):
            return self.room.send("build", str(i), "add", 1)
        with ThreadPoolExecutor(12) as pool:
            first = list(pool.map(send, range(500)))
            self.room.drain()
            self.assertEqual(self.room.resident["build"], (500, 500))
            self.now = 1
            self.room.turn()
            self.assertNotIn("build", self.room.resident)
            second = list(pool.map(send, range(500, 1000)))
        self.room.drain()
        self.assertEqual(sorted(first), list(range(1, 501)))
        self.assertEqual(sorted(second), list(range(501, 1001)))
        self.assertEqual(self.state("build"), (1000, 1000, 0, None))
        self.assertEqual(self.room.db.execute("SELECT COUNT(*) FROM mail WHERE reply IS NOT NULL").fetchone()[0], 1000)

    def test_ac2_bound_identity_and_acceptance(self):
        self.room.send("build", "init", "add", 7)
        self.room.send("review", "1", "read", {"target": "build", "identity": "build"})
        self.room.send("review", "2", "write", {"target": "build", "value": 99})
        self.room.send("review", "3", "write", {"target": "review", "value": 8})
        self.room.send("review", "4", "read", {"target": "review"})
        self.room.drain()
        replies = self.room.db.execute("SELECT reply FROM mail WHERE actor='review' ORDER BY seq")
        self.assertEqual([json.loads(r[0]) for r in replies], ["denied", "denied", "ok", 8])
        self.assertEqual(self.state("build"), (1, 7, 0, None))
        with self.assertRaises(ValueError):
            self.room.accept("build", 2, "owner")
        self.room.accept("build", 1, "owner")
        self.room.accept("build", 1, "owner")
        self.assertEqual([tuple(r) for r in self.room.db.execute("SELECT * FROM acceptance")],
                         [("build", 1, "owner")])
        self.assertEqual(self.state("build"), (1, 7, 0, None))

    def test_capacity_duplicates_and_fair_turn(self):
        for i in range(1000):
            self.room.send("build", str(i), "add", 1)
        self.assertEqual(self.room.send("build", "0", "add", 1), 1)
        with self.assertRaises(MailboxFull):
            self.room.send("build", "overflow", "add", 1)
        self.room.send("review", "other", "add", 1)
        self.room.turn()
        self.assertEqual(self.state("build")[:2], (100, 100))
        self.room.turn()
        self.assertEqual(self.state("review")[:2], (1, 1))
        self.assertEqual(self.room.send("build", "overflow", "add", 1), 1001)

    def test_turn_time_budget(self):
        def tick():
            self.now += .5
            return self.now
        self.room.clock = tick
        for i in range(12):
            self.room.send("build", str(i), "add", 1)
        self.room.turn()
        self.assertEqual(self.state("build")[:2], (4, 4))

    def test_duplicate_conflict_stops_only_affected_mailbox(self):
        self.room.send("build", "x", "add", 1)
        with self.assertRaises(Conflict):
            self.room.send("build", "x", "add", 2)
        with self.assertRaises(Stopped):
            self.room.send("build", "new", "add", 1)
        self.room.send("review", "x", "add", 3)
        self.room.drain()
        self.assertEqual(self.state("build")[:2], (0, 0))
        self.assertEqual(self.state("review")[:2], (1, 3))

    def test_failure_count_persists_and_blocks_next_message(self):
        self.room.send("review", "bad", "unknown", None)
        self.room.send("review", "next", "add", 9)
        self.room.turn()
        self.assertEqual(self.state("review"), (0, 0, 1, None))
        self.room.close()
        self.open_room()
        self.room.drain()
        self.assertEqual(self.state("review"), (0, 0, 3, "three failures"))

    def test_full_destination_rolls_back_then_retries(self):
        self.room.send("build", "r", "report", [{"to": "review", "amount": 2}] * 2)
        for i in range(999):
            self.room.send("review", str(i), "add", 1)
        self.room.turn()
        self.assertEqual(self.state("build"), (0, 0, 1, None))
        self.assertEqual(self.room.db.execute(
            "SELECT count(*) FROM mail WHERE actor='review'"
        ).fetchone()[0], 999)
        self.room.drain()
        self.assertEqual(self.state("build"), (1, 1, 0, None))
        self.assertEqual(self.state("review"), (1001, 1003, 0, None))

    def test_partial_fanout_rolled_back_on_conflict(self):
        self.room.send("build", "r", "report", [{"to": "review", "amount": 1}] * 2)
        source = encode(["external", "r"])
        self.room.enqueue("review", encode(["R", "build", source, 1]), encode(["add", 9]))
        self.room.drain()
        self.assertEqual(self.state("build")[:2], (0, 0))
        self.assertTrue(self.state("review")[3])
        self.assertEqual(self.room.db.execute("SELECT count(*) FROM mail WHERE actor='review'").fetchone()[0], 1)

    def crash_window(self, point):
        self.room.send("build", "r", "report", [{"to": "review", "amount": 7}])
        self.room.close()
        result = subprocess.run([sys.executable, __file__, str(self.path), point], timeout=10)
        self.assertEqual(result.returncode, 77)
        self.open_room()
        committed = int(point == "after_commit")
        self.assertEqual(self.state("build")[:2], (committed, committed))
        self.assertEqual(self.state("review")[:2], (0, 0))
        count = "SELECT count(*) FROM mail WHERE actor='review'"
        self.assertEqual(self.room.db.execute(count).fetchone()[0], committed)
        self.room.send("build", "r", "report", [{"to": "review", "amount": 7}])
        self.room.drain()
        self.assertEqual(self.state("build")[:2], (1, 1))
        self.assertEqual(self.state("review")[:2], (1, 7))
        self.assertEqual(self.room.db.execute(count).fetchone()[0], 1)

    def test_process_death_before_commit(self):
        self.crash_window("before_commit")

    def test_process_death_after_commit_before_wake(self):
        self.crash_window("after_commit")

    def test_live_scheduler_wakes_and_unloads(self):
        self.room.clock = time.monotonic
        def wait_until(predicate):
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                with self.room.changed:
                    if predicate():
                        return
                time.sleep(.005)
            self.fail("scheduler deadline expired")
        worker = threading.Thread(target=self.room.serve, daemon=True)
        worker.start()
        try:
            self.room.send("build", "one", "add", 1)
            wait_until(lambda: self.room.resident.get("build") == (1, 1))
            wait_until(lambda: not self.room.resident)
            self.room.send("build", "two", "add", 1)
            wait_until(lambda: self.room.resident.get("build") == (2, 2))
        finally:
            self.room.close()
            worker.join(2)
        self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[2] in ("before_commit", "after_commit"):
        class CrashRoom(Room):
            def checkpoint(self, point):
                if point == sys.argv[2]:
                    os._exit(77)
        CrashRoom(sys.argv[1], "R").drain()
    else:
        unittest.main()
