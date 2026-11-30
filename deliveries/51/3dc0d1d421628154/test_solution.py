"""執行方式為 python -m unittest -v。依要求未使用工具，測試尚未執行。"""

import unittest

from solution import committed_fetch


class CommittedFetchTests(unittest.TestCase):
    def test_acceptance_cases_preserve_input(self):
        cases = [
            (["a", "b", "c"], 2, 0, {"records": ["a", "b"], "next_offset": 2}),
            (["a", "b", "c"], 2, 1, {"records": ["b"], "next_offset": 2}),
            (["a", "b", "changed"], 2, 1, {"records": ["b"], "next_offset": 2}),
            (["a", "b", "c"], 2, 2, {"records": [], "next_offset": 2}),
            (["a", "b", "c"], 1, 2, "OFFSET_OUT_OF_RANGE"),
            (["a"], 1, -1, "OFFSET_OUT_OF_RANGE"),
            ([], 0, 0, {"records": [], "next_offset": 0}),
        ]
        for local, hw, offset, expected in cases:
            with self.subTest(local=local, hw=hw, offset=offset):
                original = local.copy()
                self.assertEqual(committed_fetch(local, hw, offset), expected)
                self.assertEqual(local, original)

    def test_returned_records_are_independent_of_input(self):
        local = ["a", "b"]
        result = committed_fetch(local, 2, 0)
        result["records"].append("c")
        self.assertEqual(local, ["a", "b"])


if __name__ == "__main__":
    unittest.main()
