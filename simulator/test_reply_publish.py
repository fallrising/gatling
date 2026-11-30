from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import tempfile
import threading
import unittest

from reply_publish import publish_approved


def crash_after_post(database, sink, trigger, body):
    def post(pr, approved):
        sink.write_text(json.dumps(dict(trigger, id=11, html_url=trigger["html_url"].rsplit("-", 1)[0] + "-11", body=approved)))
        os._exit(17)
    publish_approved(database, 76, 10, "probe-1", body, lambda pr: [trigger], post)


class RepeatClick(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "replies.sqlite"
        self.base = "https://github.com/fallrising/gatling/pull/76#issuecomment-"
        self.comments = [self.comment(10, "read back probe-1")]
        self.body = ("Grok Bot 協調回覆\n識別碼：probe-1\n觸發留言：" + self.base +
                     "10\n事件類型：pr-comment\n實際喚醒來源：fixture\n觀測時間：00:10 UTC+8\n任務完成")
        self.calls = 0

    def comment(self, cid, body):
        return dict(id=cid, html_url=self.base+str(cid), body=body,
                    user={"login":"fallrising"}, created_at="fixture")

    def post(self, pr, body):
        self.calls += 1
        self.comments.append(self.comment(10+self.calls, body))

    def click(self, body=None, post=None, read=None):
        return publish_approved(self.db, 76, 10, "probe-1", body or self.body,
                                read or (lambda pr: list(self.comments)), post or self.post)

    def test_three_concurrent_clicks_different_drafts_and_restart(self):
        barrier = threading.Barrier(3)
        def confirm(n):
            barrier.wait(timeout=5)
            return self.click(self.body+str(n))
        with ThreadPoolExecutor(3) as pool:
            replies = list(pool.map(confirm, range(3)))
        self.assertEqual(self.calls, 1)
        self.assertTrue(all(r["status"] in {"posted","awaiting_readback"} for r in replies))
        for _ in range(3):
            self.assertEqual(self.click(), {"status":"posted", "url":self.base+"11"})
        self.assertEqual(self.calls, 1)

    def test_lost_ack_and_delayed_visibility(self):
        def post(pr, body):
            self.post(pr, body)
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            self.click(post=post)
        self.assertEqual(self.click(read=lambda pr: self.comments[:1])["status"], "awaiting_readback")
        self.assertEqual(self.click()["url"], self.base+"11")
        self.assertEqual(self.calls, 1)

    def test_stop_after_claim_before_post(self):
        def offline(pr):
            raise OSError()
        with self.assertRaises(OSError):
            self.click(read=offline)
        self.assertEqual(self.click()["status"], "awaiting_readback")
        self.assertEqual(self.calls, 0)

    def test_preexisting_conflicting_replies_and_wrong_trigger(self):
        self.comments.extend(self.comment(i,self.body) for i in (11,12,13))
        self.assertEqual(self.click()["status"], "conflict")
        with self.assertRaises(ValueError):
            self.click(body=self.body.replace(self.base+"10",self.base+"20"))
        self.assertEqual(self.calls, 0)

    def test_fresh_process_recovers_visible_post_after_writer_exits(self):
        sink = self.db.parent / "posted.json"
        worker = multiprocessing.get_context("spawn").Process(
            target=crash_after_post, args=(self.db, sink, self.comments[0], self.body))
        worker.start()
        worker.join(timeout=10)
        if worker.is_alive():
            worker.kill()
            worker.join()
            self.fail("writer did not exit")
        self.assertEqual(worker.exitcode, 17)
        self.comments.append(json.loads(sink.read_text()))
        self.assertEqual(self.click(), {"status": "posted", "url": self.base+"11"})
        self.assertEqual(self.calls, 0)
