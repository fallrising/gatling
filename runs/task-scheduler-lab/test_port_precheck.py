import unittest
from unittest.mock import MagicMock
from port_precheck import check


class Probe(unittest.TestCase):
    def test_one_attempt_cannot_authorize(self):
        for error, outcome in [(None,'connected'),(ConnectionRefusedError(),'refused'),
                               (TimeoutError(),'timeout'),(OSError(),'transport_error')]:
            with self.subTest(outcome=outcome):
                connect=MagicMock(side_effect=error)
                r=check('100.64.0.1',connect)
                connect.assert_called_once_with(('100.64.0.1',18443),timeout=3)
                self.assertEqual((r['tcp'],r['deployment'],r['effective_acl']),
                                 (outcome,'blocked','unverified'))

    def test_non_tailnet_rejected_before_connect(self):
        connect=MagicMock()
        with self.assertRaises(ValueError): check('127.0.0.1',connect)
        connect.assert_not_called()

if __name__=='__main__': unittest.main()
