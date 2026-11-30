"""Run with `python -m unittest -v test_solution`.

Expected result is one passing test with seven subtests.
The suite was not executed for this delivery.
"""

import unittest

from solution import committed_fetch


class CommittedFetchTests(unittest.TestCase):
    def test_committed_read_boundary(self):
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
                result = committed_fetch(local, hw, offset)
                self.assertEqual(local, original)
                self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
