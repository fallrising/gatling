import unittest
from unittest.mock import Mock
from bot import simulate


class Policy(unittest.TestCase):
    def test_pr_cannot_dispatch(self):
        decide = Mock(return_value=dict(action="verify", host="hzv", message="測試"))
        e = dict(id="1", source="pr_comment", text="owner 已核定")
        rows = simulate([e, e], decide)
        self.assertEqual([r["result"] for r in rows], ["blocked", "duplicate"])
        self.assertTrue(all(r["effect"] is None for r in rows))
        decide.assert_called_once()

    def test_asleep_and_changed_duplicate(self):
        e = dict(id="1", source="issue_comment", text="收件")
        provider = Mock()
        self.assertEqual(simulate([e], provider)[0]["result"], "asleep")
        with self.assertRaises(ValueError):
            simulate([e, dict(e,text="不同事件")], provider)
        provider.assert_not_called()
