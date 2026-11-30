import copy
import unittest

from recovery import OWNER, REPO, receipt, select


class RecoveryTest(unittest.TestCase):
    def test_exact_delivery(self):
        job = {"branch": "lab/test", "sha": "a" * 40}
        pr = {"head": {"repo": {"full_name": REPO}, "ref": job["branch"], "sha": job["sha"]},
              "base": {"ref": "main"}, "draft": True, "state": "open", "body": "Refs #31"}
        self.assertEqual(select([pr], job, 31), pr)
        for path, value in [
            (("head", "repo", "full_name"), "other/gatling"), (("head", "sha"), "b" * 40),
            (("base", "ref"), "other"), (("draft",), False), (("state",), "closed"),
            (("body",), "Refs #310"),
        ]:
            changed = copy.deepcopy(pr)
            node = changed
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                select([changed], job, 31)
        with self.assertRaises(ValueError):
            select([pr, pr], job, 31)

    def test_receipt_identity(self):
        marker = "<!-- job -->"
        body = marker + "\ncontent"
        comment = {"user": {"login": OWNER}, "html_url": "original", "body": body}
        self.assertIsNone(receipt([dict(comment, user={"login": "other"})], marker, body))
        self.assertEqual(receipt([comment], marker, body), "original")
        for rows in [[comment, comment], [dict(comment, body=body + "!")]]:
            with self.assertRaises(ValueError):
                receipt(rows, marker, body)
