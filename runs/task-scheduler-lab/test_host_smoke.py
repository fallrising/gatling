"""Runner build exercises the procedure, not the Debian candidate identity."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import host_smoke


class Acceptance(unittest.TestCase):
    def test_wrong_bytes_rejected_before_unpack(self):
        with tempfile.NamedTemporaryFile() as f, patch('tarfile.open',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'digest mismatch'): host_smoke.check(f.name)

    def test_ci_fixture(self):
        with open(archive,'rb') as f: checksum=hashlib.file_digest(f,'sha256').hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.object(tempfile,'tempdir',tmp), patch.object(host_smoke,'CANDIDATE',checksum):
            host_smoke.check(archive)
            self.assertEqual(list(Path(tmp).iterdir()),[])

if __name__=='__main__':
    archive=sys.argv.pop(1); unittest.main()
