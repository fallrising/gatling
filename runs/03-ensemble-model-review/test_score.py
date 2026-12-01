import json
import unittest

from score import ballot, decide


class Votes(unittest.TestCase):
    def setUp(self):
        self.vote = dict(rank=["P1", "P2", "P3"], eligible=["P1", "P2"], reason="fixture")

    def test_format_and_duplicates(self):
        self.assertEqual(self.vote, ballot(dict(status="received", result="```json\n"+json.dumps(self.vote)+"\n```")))
        duplicate = dict(self.vote, rank=["P1", "P1", "P2"])
        self.assertIsNone(ballot(dict(status="received", result=json.dumps(duplicate))))

    def test_pair(self):
        self.assertEqual(decide([self.vote]), "P1")
        self.assertEqual(decide([self.vote, self.vote]), "P1")
        self.assertIsNone(decide([self.vote, dict(self.vote, rank=["P2", "P1", "P3"])]))
        self.assertIsNone(decide([self.vote, dict(self.vote, eligible=["P1"])]))
        self.assertIsNone(decide([self.vote, None]))
