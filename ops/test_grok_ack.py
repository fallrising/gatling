import json
import unittest
from pathlib import Path

from board_live import observe, review_evidence, sha256

from grok_ack import REPO, inspect

BASE = "https://github.com/fallrising/gatling/pull/13#issuecomment-"
TRIGGER = 100
PROBE = "pr-01"


def comment(number, body, author="fallrising"):
    return {"id": number, "body": body, "html_url": BASE + str(number), "user": {"login": author},
            "created_at": "2026-11-30T00:05:00Z"}


class PublicReply(unittest.TestCase):
    def setUp(self):
        self.original = comment(TRIGGER, f"PR 收件觀察 `{PROBE}`")
        self.body = ("Grok Bot 收件確認\n- 識別碼：`pr-01`\n- 觸發留言：" + BASE + "100\n"
                     "- 事件類型：pr-comment\n- 實際喚醒來源：無法判定\n- 觀測時間：08:05 UTC+8")

    def query(self, *more):
        return inspect([self.original, *more], 13, TRIGGER, PROBE)

    def test_publication_and_ambiguous_reply(self):
        self.assertEqual(self.query()["public_status"], "not_observed")
        result = self.query(comment(101, self.body))
        self.assertEqual(result["replies"][0]["reported_wake"], "無法判定")
        self.assertEqual(result["public_status"], "public_reply_observed")
        self.assertEqual(self.query(comment(101, self.body), comment(103, self.body))["public_status"],
                         "multiple_public_replies")

    def test_correlate_only_matching_owner_id_and_permalink(self):
        for item in [comment(101, self.body, "other"), comment(101, self.body.replace("pr-01", "pr-010")),
                     comment(101, self.body.replace(BASE+"100", BASE+"1001")), comment(99, self.body),
                     comment(101, "轉貼\n" + self.body)]:
            self.assertEqual(self.query(item)["public_status"], "not_observed")
        with self.assertRaises(ValueError):
            inspect([self.original], 13, TRIGGER, "pr-0")

    def test_observed_short_wake_label(self):
        short = self.body.replace("實際喚醒來源", "喚醒來源")
        self.assertEqual(self.query(comment(101, short))["replies"][0]["reported_wake"], "無法判定")
        both = short + "\n- 實際喚醒來源：其他"
        self.assertEqual(self.query(comment(101, both))["public_status"], "incomplete_public_reply")

    def test_incomplete_is_not_full_receipt(self):
        self.assertEqual(self.query(comment(101, self.body.rsplit("\n", 1)[0]))["public_status"],
                         "incomplete_public_reply")


class BoardLive(unittest.TestCase):
    def setUp(self):
        self.thread = f"https://github.com/{REPO}/pull/129"
        self.origin = self.thread + "#issuecomment-50"
        self.trigger = self.comment(50, "/ask-grok AC2 board-129")
        self.request = {
            "repo": REPO,
            "request_key": [17, "pr", 129, 50],
            "head": "a" * 40,
            "probe": "board-129",
            "trigger_updated_at": self.trigger["updated_at"],
            "trigger_sha256": sha256(self.trigger["body"]),
            "sdd": self.thread + "/sdd#L47",
            "evidence": self.thread + "/target.json",
        }
        self.pr = {
            "number": 129,
            "head": {"sha": "a" * 40},
            "base": {"repo": {"id": 17}},
            "html_url": self.thread,
        }
        self.body = "\n".join(
            [
                "Grok Bot 協調回覆",
                "識別碼：board-129",
                "觸發留言：" + self.origin,
                "事件類型：pr-comment",
                "實際喚醒來源：未知",
                "觀測時間：16:30 UTC+8",
                "AC2 的六項離線專測在 " + self.request["head"] + " 通過。",
                "[SDD](" + self.request["sdd"] + ") [專測](" + self.request["evidence"] + ")",
            ]
        )
        self.approval = {
            "origin": self.origin,
            "destination": self.thread,
            "head": self.request["head"],
            "trigger_sha256": self.request["trigger_sha256"],
            "cards_approved": 1,
            "approved_body_sha256": sha256(self.body),
            "ac2_scope_reviewed": True,
        }

    def comment(self, number, body):
        return {
            "id": number,
            "html_url": self.thread + "#issuecomment-" + str(number),
            "user": {"login": "fallrising"},
            "created_at": "2026-12-03T08:30:00Z",
            "updated_at": "2026-12-03T08:30:00Z",
            "body": body,
        }

    def check(self, *replies, approval=None):
        return observe(self.request, [self.trigger, *replies], self.pr, approval)

    def test_pinned_ac2_evidence(self):
        run = Path(__file__).resolve().parents[1] / "runs/grok-board-assistant-live"
        request = json.loads((run / "request.json").read_text())
        receipt = json.loads((run / "ac2-receipt.json").read_text())
        self.assertEqual(review_evidence(request, "| AC2 |", receipt)["tests_passed"], 6)
        for incomplete in (
            {**receipt, "head": "b" * 40},
            {**receipt, "output": ["OK"]},
            {**receipt, "sdd": ""},
            {**receipt, "exit_code": 1},
        ):
            with self.assertRaises(ValueError):
                review_evidence(request, "| AC2 |", incomplete)

    def test_exact_owner_attestation_and_public_observation(self):
        reply = self.comment(51, self.body)
        self.assertEqual(self.check()["status"], "awaiting_public_reply")
        self.assertEqual(self.check(reply)["status"], "awaiting_owner_receipt")
        result = self.check(reply, approval=self.approval)
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(result["public_reply"], reply["html_url"])
        self.assertEqual(result["platform_submission_count"], "unknown")

    def test_changed_approval_or_public_body(self):
        for field in self.approval:
            with self.subTest(field=field):
                self.assertEqual(
                    self.check(self.comment(51, self.body), approval={**self.approval, field: None})[
                        "status"
                    ],
                    "needs_recheck",
                )
        self.assertEqual(
            self.check(self.comment(51, self.body + " edited"), approval=self.approval)["status"],
            "needs_recheck",
        )

    def test_wrong_version_or_source_thread(self):
        self.pr["head"]["sha"] = "b" * 40
        self.assertEqual(
            self.check(self.comment(51, self.body), approval=self.approval)["status"], "needs_recheck"
        )
        self.pr["head"]["sha"] = self.request["head"]
        self.trigger["updated_at"] = "2026-12-03T09:00:00Z"
        self.assertEqual(self.check()["status"], "needs_recheck")
        self.trigger["updated_at"] = self.request["trigger_updated_at"]
        self.trigger["body"] += "?"
        self.assertEqual(self.check()["status"], "needs_recheck")

    def test_ambiguity_acknowledgement_and_missing_evidence(self):
        reply = self.comment(51, self.body)
        ack = self.comment(52, self.body.replace("協調回覆", "收件確認"))
        self.assertEqual(self.check(ack)["status"], "needs_recheck")
        self.assertEqual(self.check(reply, ack, approval=self.approval)["status"], "needs_recheck")
        self.assertEqual(
            self.check(reply, self.comment(53, self.body), approval=self.approval)["status"], "needs_recheck"
        )
        for field in ("evidence", "sdd", "head"):
            changed = self.body.replace(self.request[field], self.request[field] + "a")
            self.assertEqual(self.check(self.comment(51, changed))["status"], "needs_recheck")
        anonymous = self.comment(54, self.body)
        anonymous["user"]["login"] = "other"
        self.assertEqual(self.check(anonymous)["status"], "awaiting_public_reply")
        wrong = self.comment(55, self.body)
        wrong["html_url"] = wrong["html_url"].replace("/129", "/130")
        self.assertEqual(self.check(wrong)["status"], "awaiting_public_reply")
