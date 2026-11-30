import unittest
from phase_a_account import result

class AccountGate(unittest.TestCase):
    def test_designation_and_identity(self):
        for expected,name,uid,euid,want in [(None,'ops',1000,1000,'designation_missing'),
                ('pilot','ops',1000,1000,'identity_mismatch'),('pilot','pilot',0,0,'privileged_or_changed_identity'),
                ('pilot','pilot',1000,0,'privileged_or_changed_identity'),('pilot','pilot',1000,1000,'matched')]:
            with self.subTest(want=want): self.assertEqual(result(expected,name,uid,euid),want)

if __name__=='__main__': unittest.main()
