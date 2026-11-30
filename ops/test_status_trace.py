import unittest

from status_trace import observe


def row(i, body):
    return dict(id=i, html_url=f"https://github.com/fallrising/gatling/issues/49#issuecomment-{i}",
                user=dict(login="fallrising"), body=body, created_at="t", updated_at="t")


class Trace(unittest.TestCase):
    def setUp(self):
        self.command = row(10, "status hzv")
        self.body = "Gatling hzv / mobile-10\n\nResult=success\nActiveState=active\nSubState=waiting"
        self.receipt = row(11, self.body)

    def test_source_and_command_identity(self):
        bad = [dict(self.command, updated_at="later"), dict(self.command, user={"login": "other"}),
               dict(self.command, html_url=self.command["html_url"].replace("/49#", "/48#"))]
        self.assertEqual(observe(49, "hzv", bad)["stage"], "command_not_observed")
        rows = [self.command, self.receipt, row(12, "status hzv")]
        self.assertEqual(observe(49, "hzv", rows)["stage"], "select_command_id")
        self.assertEqual(observe(49, "hzv", rows, 12)["stage"], "awaiting_receipt")
        self.assertEqual(observe(49, "hzv", rows, 10)["service"]["SubState"], "waiting")

    def test_bad_or_ambiguous_receipts(self):
        for reply in [dict(self.receipt, updated_at="later"), row(11, self.body+"\nResult=success")]:
            self.assertEqual(observe(49, "hzv", [self.command, reply])["stage"], "invalid_receipt")
        self.assertEqual(observe(49, "hzv", [self.command, self.receipt, row(12, self.body)])["stage"],
                         "conflicting_receipts")
        self.assertEqual(observe(49, "hzv", [self.command, row(11, self.body.replace("mobile-10","mobile-100"))])
                         ["stage"], "awaiting_receipt")
