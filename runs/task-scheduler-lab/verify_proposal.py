"""Offline consistency verification; exported receipts are not cryptographic attestations."""
import json
from pathlib import Path
import sys
from proposal_bridge import task_id,product,sha


def verify(root):
    p=json.loads((root/'approved.json').read_text());record=json.loads((root/'receipt.json').read_text())
    data=(root/'checklist.txt').read_bytes();receipt=record['receipt']
    expected={'task':task_id(p),'repo':p['repo'],'pr':p['pr'],'head':p['head'],'result':'PASS',
              'artifact_sha256':sha(data),'artifact_ref':'fixture:sha256:'+sha(data)}
    if (any(receipt.get(k)!=v for k,v in expected.items()) or product(p)!=data or
            record['board']!='sqlite fixture, not GitHub' or record['pr']!=p['pr'] or
            record['java_tasks']!=1 or record['valid_public_receipts']!=1 or receipt['generation']!=2 or
            record['latest_unapproved_head']==receipt['head'] or not record['events'].startswith('succeeded ') or
            ':2:worker-dev-peer:running->publishing' not in record['events']):raise ValueError('inconsistent proposal evidence')
    print('PASS pinned revision, task hash, checklist bytes, receipt and accepted generation agree')

if __name__=='__main__':verify(Path(sys.argv[1]))
