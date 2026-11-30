import unittest

from grok_ack import delivery_readback, inspect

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

    def test_incomplete_is_not_full_receipt(self):
        self.assertEqual(self.query(comment(101, self.body.rsplit("\n", 1)[0]))["public_status"],
                         "incomplete_public_reply")

    def test_delivery_evidence_requires_one_correlated_coordination_reply(self):
        issue = "https://github.com/fallrising/gatling/issues/66#issuecomment-"
        outcome = dict(issue=66, approval=issue+"1", receipt=issue+"2",
                       delivery_pr="https://github.com/fallrising/gatling/pull/67")

        def read(*replies):
            return delivery_readback([self.original, *replies], self.query(*replies), outcome)

        self.assertEqual(read()["status"], "awaiting_unique_reply")
        links = f"\n[批准]({outcome['approval']})、收據 {outcome['receipt']}。交付 {outcome['delivery_pr']}"
        self.assertEqual(read(comment(101, self.body + links))["status"], "ack_only")
        full = self.body.replace("收件確認", "協調回覆") + links
        self.assertEqual(read(comment(101, full))["status"], "ready_for_content_review")
        self.assertEqual(read(comment(101, full + "0"))["missing"], ["delivery_pr"])
        self.assertEqual(read(comment(101, full), comment(102, full))["status"], "awaiting_unique_reply")
