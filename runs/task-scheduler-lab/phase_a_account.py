"""Read-only account gate. The expected account must come from owner/operator policy, not `whoami`."""
import json
import os
import pwd
import sys


def result(expected, actual, uid, euid):
    if not expected: return 'designation_missing'
    if not uid or uid != euid: return 'privileged_or_changed_identity'
    if expected != actual: return 'identity_mismatch'
    return 'matched'


if __name__ == '__main__':
    uid=os.getuid()
    state=result(sys.argv[1] if len(sys.argv)==2 else None,pwd.getpwuid(uid).pw_name,uid,os.geteuid())
    print(json.dumps({'account_gate':state}))
    sys.exit(0 if state=='matched' else 2)
